#include "central.h"
#include <cassert>
#include <iostream>
using namespace central;
int main() {
    Central c("central000000001"); c.radio_ready(true); c.take_serial();
    auto key=[&](char k,uint32_t t){ c.key({k,KeyState::Press},t); };
    uint32_t sequence=0;
    auto reply=[&](Message command,const char* type,const std::string& fields,uint32_t now) {
        command.type=type; command.source=2; command.target=1; command.boot="node000000000001";
        command.sequence=++sequence;
        command.payload="{\"central_boot_id\":\"central000000001\","+fields+"}";
        c.node(command,now);
    };
    auto status=[&](uint32_t t,const char* servo) {
        c.tick(t); auto messages=c.take_radio(); assert(messages.size()==1);
        reply(messages[0],"STATUS",std::string("\"door\":\"CLOSED\",\"servo\":\"")+servo+
            "\",\"ready\":true,\"closed_ms\":1000,\"uptime_ms\":"+std::to_string(t),t);
    };
    key('C',0); assert(c.screen()==Screen::Debug);
    key('A',1); assert(c.take_radio().empty()); // No fresh Node status.
    status(1500,"OFF");
    auto serial=c.take_serial(); bool unavailable=false;
    for (const auto& m:serial) if(m.type=="STATUS") unavailable=!flag(m,"ready");
    assert(unavailable); // Backend cannot allocate during manual testing.
    key('B',1510); auto recovery=c.take_radio(); assert(recovery.size()==1);
    assert(field(recovery[0],"action")=="RECOVER_LOCK");
    reply(recovery[0],"COMMAND_RESULT","\"action\":\"RECOVER_LOCK\",\"result\":\"RECOVER_LOCK_APPLIED\",\"door\":\"CLOSED\"",1515);
    key('A',1520); auto commands=c.take_radio(); assert(commands.size()==1);
    const auto unlock=commands[0]; assert(field(unlock,"action")=="UNLOCK");
    assert(!unlock.transaction.empty() && field(unlock,"node_boot_id")=="node000000000001");
    assert(field(unlock,"deadline_ms")=="3520");
    std::vector<uint8_t> packet; assert(encode_radio(unlock,packet));
    reply(unlock,"ACK","\"action\":\"UNLOCK\",\"status\":\"RECEIVED\"",1530);
    key('A',1540); assert(c.take_radio().empty()); // ACK does not finish command.
    reply(unlock,"COMMAND_RESULT","\"action\":\"UNLOCK\",\"result\":\"UNLOCK_APPLIED\"",1550);
    key('*',1560); assert(c.screen()==Screen::Debug);
    key('B',1570); assert(c.take_radio().empty()); // No open/close evidence yet.
    reply(unlock,"DOOR_EVENT","\"door\":\"OPEN\"",1600);
    reply(unlock,"DOOR_EVENT","\"door\":\"CLOSED\"",1700);
    key('B',1710); assert(c.take_radio().empty()); // Needs stable closed snapshot.
    status(2800,"UNLOCK");
    key('B',2810); commands=c.take_radio(); assert(commands.size()==1);
    const auto lock=commands[0]; assert(field(lock,"action")=="LOCK" && lock.transaction==unlock.transaction);
    assert(encode_radio(lock,packet));
    reply(lock,"COMMAND_RESULT","\"action\":\"LOCK\",\"result\":\"LOCK_APPLIED\",\"door\":\"CLOSED\"",3400);
    key('*',3410); assert(c.screen()==Screen::Home);
    key('D',3420); assert(c.screen()==Screen::Diagnostics);
    c.key({'D',KeyState::Hold},4300); assert(c.screen()==Screen::Home);
    key('C',4310); key('A',4320); assert(c.take_radio().empty()); // Stale snapshot rejected.
    for(const auto& m:c.take_serial()) assert(m.type!="REQUEST");
    // Error-screen B can secure the same locker without completing its transaction.
    Central e("error0001"); e.radio_ready(true); e.take_serial();
    uint32_t gw=0,ns=0,gw_now=1500;
    auto gateway=[&](const char* type,const std::string& payload,const std::string& req="gw",const std::string& tx="",const std::string& locker="") {
        Message m; m.source=0;m.target=1;m.boot="error0001";m.sequence=++gw;
        m.type=type;m.payload=payload;m.request=req;m.transaction=tx;m.locker=locker;e.gateway(m,gw_now);
    };
    auto node=[&](Message m,const char* type,const std::string& fields,uint32_t now) {
        m.type=type;m.source=2;m.target=1;m.boot="node0001";m.sequence=++ns;
        m.payload="{\"central_boot_id\":\"error0001\","+fields+"}";e.node(m,now);
    };
    gateway("HELLO_ACK","{\"ready\":true}");
    e.tick(1500);auto reads=e.take_radio();assert(reads.size()==1);
    node(reads[0],"STATUS","\"door\":\"CLOSED\",\"servo\":\"OFF\",\"ready\":true,\"closed_ms\":1000,\"uptime_ms\":1500",1500);
    e.take_serial();for(char k:std::string("A001#0000000001#A#")) e.key({k,KeyState::Press},1600);
    std::string request;for(const auto& m:e.take_serial()) if(m.type=="REQUEST") request=m.request;
    gw_now=1600;
    assert(!request.empty());gateway("RESPONSE","{\"status\":\"ALLOCATED\"}",request,"failed-tx","L01");
    gateway("COMMAND","{\"action\":\"UNLOCK\",\"node_boot_id\":\"node0001\",\"deadline_ms\":\"303600\"}","unlock","failed-tx","L01");
    auto sent=e.take_radio();assert(sent.size()==1);
    node(sent[0],"COMMAND_RESULT","\"action\":\"UNLOCK\",\"result\":\"UNLOCK_APPLIED\"",1600);
    gw_now=301600;gateway("HEARTBEAT","{}");
    node(sent[0],"ERROR","\"action\":\"UNLOCK\",\"code\":\"CYCLE_TIMEOUT\"",301600);
    assert(e.screen()==Screen::Error);
    e.key({'B',KeyState::Press},301600);assert(e.take_radio().empty()); // Old sensor cache rejected.
    e.tick(301600);reads=e.take_radio();assert(reads.size()==1 && reads[0].locker=="L01");
    node(reads[0],"STATUS","\"door\":\"CLOSED\",\"servo\":\"OFF\",\"ready\":true,\"closed_ms\":1000,\"uptime_ms\":301600",301600);
    e.key({'B',KeyState::Press},301610);sent=e.take_radio();assert(sent.size()==1);
    assert(field(sent[0],"action")=="RECOVER_LOCK" && sent[0].transaction=="failed-tx");
    assert(encode_radio(sent[0],packet));
    node(sent[0],"ACK","\"action\":\"RECOVER_LOCK\",\"status\":\"RECEIVED\"",301620);
    assert(e.view().lines[5]=="Relocking; wait for Node");
    node(sent[0],"COMMAND_RESULT","\"action\":\"RECOVER_LOCK\",\"result\":\"RECOVER_LOCK_APPLIED\",\"door\":\"CLOSED\"",302120);
    assert(e.screen()==Screen::Error && e.view().lines[5]=="Servo LOCK; transaction failed");
    for(const auto& m:e.take_serial()) assert(m.type!="REQUEST");
    std::cout<<"PASS Central debug: routing, freshness, radio codec, door cycle, no business requests\n";
}
