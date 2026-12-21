#include "central.h"
#include "locker.h"
#include <cassert>
#include <iostream>
using namespace central;
Message wire(const Message& m) {
    std::vector<uint8_t> bytes;assert(encode_radio(m,bytes));Message out;
    assert(decode_radio(bytes.data(),bytes.size(),out));
    auto truncated=bytes;truncated.pop_back();Message bad;
    assert(!decode_radio(truncated.data(),truncated.size(),bad));
    bytes[3]=9;assert(!decode_radio(bytes.data(),bytes.size(),bad));
    return out;
}
int main() {
    unsigned moves=0;uint16_t duty[2]={};
    locker::Node node("node0001",[&](unsigned i,uint16_t value){duty[i]=value;if(value) ++moves;return true;});
    Central app("central0001");app.radio_ready(true);app.take_serial();
    uint32_t pc=0,gateway_now=0;
    auto gateway=[&](const char* type,const std::string& payload,const std::string& request="gw1",const std::string& tx="",const std::string& id="") {
        Message m;m.source=0;m.target=1;m.type=type;m.boot="central0001";m.sequence=++pc;
        m.request=request;m.transaction=tx;m.locker=id;m.payload=payload;
        Message decoded;assert(decode_json(encode_json(m),decoded));app.gateway(decoded,gateway_now);
    };
    auto drain=[&](uint32_t now) {
        auto out=node.take();for(const auto& m:out) app.node(wire(m),now);return out;
    };
    node.sample(0,true,0);node.sample(1,true,0);
    node.sample(0,true,1500);node.sample(1,true,1500);
    gateway("HELLO_ACK","{\"ready\":true}");
    app.tick(1500);auto commands=app.take_radio();assert(commands.size()==1);
    assert(field(commands[0],"action")=="PING");node.command(wire(commands[0]),1500);
    auto replies=drain(1500);assert(replies.size()==2 && replies[0].type=="ACK" && replies[1].type=="STATUS");
    assert(field(replies[1],"servo")=="OFF" && app.node_online() && moves==0);
    app.take_serial();gateway_now=1600;
    auto keys=[&](const char* text){for(;*text;++text) app.key({*text,KeyState::Press},gateway_now);};
    keys("A1001#0900000000#A#");
    std::string request;
    for(const auto& m:app.take_serial()) if(m.type=="REQUEST") request=m.request;
    assert(!request.empty() && app.take_radio().empty() && moves==0);
    // Keypad requests allocation; even an allocated UI never unlocks by itself.
    gateway("RESPONSE","{\"status\":\"ALLOCATED\"}",request,"tx1","L01");
    assert(app.screen()==Screen::Access && app.take_radio().empty());
    gateway("COMMAND","{\"action\":\"UNLOCK\",\"node_boot_id\":\"stale\"}","stale","tx1","L01");
    assert(app.take_radio().empty());
    gateway("COMMAND","{\"action\":\"UNLOCK\",\"node_boot_id\":\"node0001\",\"deadline_ms\":\"3600\"}","unlock1","tx1","L01");
    commands=app.take_radio();assert(commands.size()==1);const auto unlock=wire(commands[0]);
    node.command(unlock,1600);replies=drain(1600);
    assert(replies.size()==2 && replies[0].type=="ACK" && replies[1].type=="COMMAND_RESULT");
    assert(moves==1 && duty[0]==locker::kUnlockDuty && duty[1]==0);
    bool forwarded=false;for(const auto& m:app.take_serial()) if(m.type=="COMMAND_RESULT") {forwarded=true;assert(m.source==2 && m.target==0);}
    assert(forwarded);
    node.command(unlock,1601);assert(node.take().empty() && moves==1);
    auto duplicate=unlock;duplicate.sequence+=100;node.command(duplicate,1601);
    assert(node.take()[0].type=="ERROR" && moves==1);
    node.sample(0,false,1700);node.sample(0,false,1740);drain(1740);
    node.sample(0,false,2200);node.sample(0,true,2300);node.sample(0,true,2340);drain(2340);
    node.sample(0,true,3300);assert(moves==1); // No auto-lock before Gateway confirmation.
    gateway_now=3300;keys("#");assert(app.screen()==Screen::Closing);
    gateway("COMMAND","{\"action\":\"LOCK\",\"node_boot_id\":\"node0001\",\"deadline_ms\":\"5300\"}","lock1","tx1","L01");
    commands=app.take_radio();assert(commands.size()==1);
    // Restore monotonic Central sequence after the deliberate replay probe.
    commands[0].sequence=unlock.sequence+101;
    node.command(wire(commands[0]),3300);node.sample(0,true,3800);replies=drain(3800);
    assert(replies.size()==2 && field(replies[1],"result")=="LOCK_APPLIED");
    assert(moves==2 && duty[0]==locker::kLockDuty);
    node.sample(0,false,3900);replies=drain(3900);
    assert(duty[0]==0 && replies[0].type=="ERROR" && app.screen()==Screen::Error);
    forwarded=false;for(const auto& m:app.take_serial()) if(m.type=="ERROR" && m.source==2) forwarded=true;
    assert(forwarded); // Async contact-loss error survives after COMMAND_RESULT.
    // Independent L02 read-only status and boot/door guards.
    Message second=unlock;second.sequence+=200;second.request="s2";second.locker="L02";second.transaction="tx2";
    second.payload="{\"action\":\"GET_STATUS\",\"central_boot_id\":\"central0001\"}";
    node.command(wire(second),4000);replies=node.take();assert(replies.size()==2 && replies[1].locker=="L02");wire(replies[1]);
    second.sequence++;second.request="badboot";second.payload="{\"action\":\"UNLOCK\",\"central_boot_id\":\"central0001\",\"node_boot_id\":\"oldnode\"}";
    node.command(wire(second),4000);assert(node.take()[0].type=="ERROR" && moves==2);
    second.sequence++;second.request="u2";second.payload="{\"action\":\"UNLOCK\",\"central_boot_id\":\"central0001\",\"node_boot_id\":\"node0001\",\"deadline_ms\":\"6000\"}";
    node.command(wire(second),4000);replies=node.take();assert(replies.size()==2 && moves==3 && duty[1]==locker::kUnlockDuty);
    second.sequence++;second.request="lock-open";second.payload="{\"action\":\"LOCK\",\"central_boot_id\":\"central0001\",\"node_boot_id\":\"node0001\",\"deadline_ms\":\"6000\"}";
    node.sample(1,false,4100);node.sample(1,false,4140);node.take();
    node.command(wire(second),4140);assert(node.take()[0].type=="ERROR" && moves==3);
    node.sample(1,false,64000);node.take();assert(duty[1]==locker::kUnlockDuty && moves==3);
    node.sample(1,false,303999);assert(node.take().empty() && duty[1]==locker::kUnlockDuty);
    node.sample(1,false,304000);replies=node.take();assert(duty[1]==0 && moves==3);
    assert(replies.size()==1 && field(replies[0],"code")=="CYCLE_TIMEOUT");
    second.sequence++;second.request="recover-open";
    second.payload="{\"action\":\"RECOVER_LOCK\",\"central_boot_id\":\"central0001\",\"node_boot_id\":\"node0001\",\"deadline_ms\":\"306000\"}";
    node.command(wire(second),304000);assert(field(node.take()[0],"code")=="NEED_CLOSED_1S");
    node.sample(1,true,304100);node.sample(1,true,305100);node.take();
    second.sequence++;second.request="recover-closed";
    node.command(wire(second),305100);replies=node.take();assert(replies.size()==1 && replies[0].type=="ACK");
    node.sample(1,true,305599);assert(node.take().empty());
    node.sample(1,true,305600);replies=node.take();assert(replies.size()==1);
    assert(field(replies[0],"result")=="RECOVER_LOCK_APPLIED" && duty[1]==locker::kLockDuty);
    // Recovery still cuts PWM immediately if the contact opens during settling.
    second.sequence++;second.request="recover-again";
    second.payload="{\"action\":\"RECOVER_LOCK\",\"central_boot_id\":\"central0001\",\"node_boot_id\":\"node0001\",\"deadline_ms\":\"308000\"}";
    node.command(wire(second),305700);node.take();node.sample(1,false,305701);
    replies=node.take();assert(duty[1]==0 && field(replies[0],"code")=="CONTACT_LOST");
    // A lost contact during the 500ms lock settling interval must never report LOCK_APPLIED.
    uint16_t settling=0;
    locker::Node guarded("newnode",[&](unsigned,uint16_t value){settling=value;return true;});
    guarded.sample(0,true,0);guarded.sample(0,true,1000);
    Message probe=unlock;probe.sequence=1;probe.request="bind";probe.transaction="";
    probe.payload="{\"action\":\"GET_STATUS\",\"central_boot_id\":\"central0001\"}";
    guarded.command(wire(probe),1000);guarded.take();
    probe.sequence++;probe.request="fresh-unlock";probe.transaction="guardtx";
    probe.payload="{\"action\":\"UNLOCK\",\"central_boot_id\":\"central0001\",\"node_boot_id\":\"newnode\",\"deadline_ms\":\"3200\"}";
    guarded.command(wire(probe),1200);guarded.take();
    guarded.sample(0,false,1300);guarded.sample(0,false,1340);guarded.sample(0,false,1800);
    guarded.sample(0,true,1900);guarded.sample(0,true,1940);guarded.sample(0,true,2900);guarded.take();
    probe.sequence++;probe.request="fresh-lock";
    probe.payload="{\"action\":\"LOCK\",\"central_boot_id\":\"central0001\",\"node_boot_id\":\"newnode\",\"deadline_ms\":\"4900\"}";
    guarded.command(wire(probe),2900);auto settlingAck=guarded.take();assert(settlingAck.size()==1 && settlingAck[0].type=="ACK");
    guarded.sample(0,false,3000);auto lost=guarded.take();assert(settling==0 && lost.size()==1 && lost[0].type=="ERROR");
    // Merge coverage: Backend maintenance uses an empty transaction, independently
    // of local RECOVER_LOCK and without weakening door-cycle or replay checks.
    unsigned maintenance_moves=0;
    locker::Node maintained("adminnode",[&](unsigned,uint16_t){++maintenance_moves;return true;});
    maintained.sample(0,true,0);maintained.sample(0,true,1000);
    Message admin=unlock;admin.sequence=1;admin.request="admin-bind";admin.transaction="";
    admin.payload="{\"action\":\"PING\",\"central_boot_id\":\"central0001\"}";
    maintained.command(wire(admin),1000);maintained.take();
    admin.sequence++;admin.request="admin-unlock";
    admin.payload="{\"action\":\"UNLOCK\",\"central_boot_id\":\"central0001\",\"node_boot_id\":\"adminnode\",\"deadline_ms\":\"3200\"}";
    maintained.command(wire(admin),1200);auto admin_result=maintained.take();
    assert(admin_result.size()==2 && admin_result[1].transaction.empty() && maintenance_moves==1);
    maintained.sample(0,false,1300);maintained.sample(0,false,1340);maintained.sample(0,false,1800);
    maintained.sample(0,true,1900);maintained.sample(0,true,1940);maintained.sample(0,true,2900);maintained.take();
    admin.sequence++;admin.request="admin-lock";
    admin.payload="{\"action\":\"LOCK\",\"central_boot_id\":\"central0001\",\"node_boot_id\":\"adminnode\",\"deadline_ms\":\"4900\"}";
    maintained.command(wire(admin),2900);assert(maintained.take()[0].type=="ACK");
    maintained.sample(0,true,3400);admin_result=maintained.take();
    assert(admin_result.size()==1 && field(admin_result[0],"result")=="LOCK_APPLIED" && maintenance_moves==2);
    admin.sequence++;maintained.command(wire(admin),3401);
    assert(field(maintained.take()[0],"code")=="DUPLICATE_COMMAND" && maintenance_moves==2);
    std::cout<<"PASS ESP-NOW smoke: shared codec, PING/STATUS, L01/L02, USB forwarding, maintenance, replay/boot/door guards, five-minute timeout and recovery/contact loss\n";
}
