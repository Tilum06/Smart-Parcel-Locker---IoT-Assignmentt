#include "central.h"
#include <cassert>
#include <iostream>
#include <functional>
#include <stdexcept>
using namespace central;
#define CHECK(x) do { if(!(x)) throw std::runtime_error(std::string(__FILE__)+":"+std::to_string(__LINE__)+": " #x); } while(0)
struct Lab {
    Central app{"c0010001"}; uint32_t time=1600,pc_seq=0,node_seq=0;
    void deliver_gateway(const Message& m,uint32_t now) {
        Message decoded;CHECK(decode_json(encode_json(m),decoded));
        app.gateway(decoded,now);
    }
    void deliver_node(const Message& m,uint32_t now) {
        std::vector<uint8_t> packet;CHECK(encode_radio(m,packet));Message decoded;
        CHECK(decode_radio(packet.data(),packet.size(),decoded));app.node(decoded,now);
    }
    Message gateway(const char* type,const std::string& payload,const std::string& request="pc1",const std::string& tx="",const std::string& locker="") {
        Message m;m.source=0;m.target=1;m.type=type;m.payload=payload;m.request=request;
        m.transaction=tx;m.locker=locker;m.boot="c0010001";m.sequence=++pc_seq;return m;
    }
    Message node(const Message& cmd,const char* type,const std::string& payload) {
        Message m=cmd;m.source=2;m.target=1;m.boot="node0001";m.sequence=++node_seq;m.type=type;m.payload=payload;return m;
    }
    void connect() {
        for(const auto& m:app.take_radio()) CHECK(field(m,"action")!="UNLOCK");
        app.take_serial();app.radio_ready(true);
        deliver_gateway(gateway("HELLO_ACK","{\"ready\":true}"),0);
        app.tick(1500);const auto commands=app.take_radio();CHECK(commands.size()==1);
        deliver_node(node(commands[0],"STATUS","{\"central_boot_id\":\"c0010001\",\"door\":\"CLOSED\"}"),time);
        CHECK(app.node_online() && app.gateway_online());app.take_serial();
    }
    void press(char key) { app.key({key,KeyState::Press},time); }
    void keys(const std::string& value) { for(char k:value) press(k); }
    Message request() {
        auto messages=app.take_serial();for(auto& m:messages) if(m.type=="REQUEST") return m;
        throw std::runtime_error("Missing request");
    }
    Message deposit(char size='1') { keys(std::string("1001#0000000001#")+size+"#");return request(); }
    Message allocate(bool pickup=false) {
        Message request;
        if(pickup) {keys("2000042#");request=this->request();}
        else request=deposit();
        deliver_gateway(gateway("RESPONSE",pickup?"{\"status\":\"AUTHORIZED\"}":"{\"status\":\"ALLOCATED\"}",request.request,"tx1","L01"),time);
        CHECK(app.screen()==Screen::Access);return request;
    }
    Message command(const char* action,const char* id="cmd1") {
        const auto payload=std::string("{\"action\":\"")+action+"\",\"node_boot_id\":\"node0001\"}";
        deliver_gateway(gateway("COMMAND",payload,id,"tx1","L01"),time);
        auto commands=app.take_radio();CHECK(commands.size()==1);CHECK(field(commands[0],"action")==action);return commands[0];
    }
    void unlock(const Message& c) {
        deliver_node(node(c,"COMMAND_RESULT","{\"central_boot_id\":\"c0010001\",\"action\":\"UNLOCK\",\"result\":\"UNLOCK_APPLIED\"}"),time);
    }
    void doors(const Message& c) {
        deliver_node(node(c,"DOOR_EVENT","{\"central_boot_id\":\"c0010001\",\"door\":\"OPEN\"}"),time);
        deliver_node(node(c,"DOOR_EVENT","{\"central_boot_id\":\"c0010001\",\"door\":\"CLOSED\"}"),time);
    }
};
int main() {
    unsigned passed=0;
    auto test=[&](const char* name,const std::function<void()>& fn){fn();++passed;std::cout<<"PASS "<<name<<"\n";};
    try {
    test("C01 boot/home, no mutating command",[]{Lab l;CHECK(l.app.screen()==Screen::Home);CHECK(l.app.take_radio().empty());CHECK(!l.app.gateway_online());auto boot=l.app.take_serial();CHECK(boot.size()==1);Message decoded;CHECK(decode_json(encode_json(boot[0]),decoded));CHECK(field(decoded,"firmware")=="2.1.0-central");});
    test("C02 all 16 keys, bounce, release, hold once",[]{
        for(unsigned k=0;k<16;++k) {
            KeyFilter f;auto e=f.update(1u<<k,0);CHECK(e.empty());CHECK(f.update(0,5).empty());CHECK(f.update(1u<<k,10).empty());
            e=f.update(1u<<k,35);CHECK(e.size()==1 && e[0].key==kKeys[k] && e[0].state==KeyState::Press);
            e=f.update(1u<<k,835);CHECK(e.size()==1 && e[0].state==KeyState::Hold);CHECK(f.update(1u<<k,900).empty());
            CHECK(f.update(0,1000).empty());e=f.update(0,1025);CHECK(e.size()==1&&e[0].state==KeyState::Release);
        }
    });
    test("C02 multi-key suppression until all released",[]{KeyFilter f;f.update(3,0);CHECK(f.update(3,30).empty());f.update(1,50);CHECK(f.update(1,80).empty());f.update(0,90);f.update(1,100);CHECK(f.update(1,125).size()==1);});
    test("C03 numeric room/phone retains leading zeros",[]{Lab l;l.connect();auto r=l.deposit();CHECK(field(r,"room_code")=="001");CHECK(field(r,"recipient_phone")=="0000000001");});
    test("C04 size S/M only and review",[]{for(char size:{'1','2'}){Lab l;l.connect();auto r=l.deposit(size);CHECK(field(r,"parcel_size")==std::string(size=='1'?"S":"M"));}});
    test("C05 JSON Lines round trip and missing/trailing data rejection",[]{
        Lab l;l.connect();auto r=l.deposit();Message decoded;auto line=encode_json(r);CHECK(decode_json(line,decoded));CHECK(decoded.request==r.request);
        CHECK(!decode_json(line.substr(0,line.size()-1),decoded));CHECK(!decode_json(line+"garbage",decoded));
        CHECK(!decode_json(line+line,decoded));CHECK(!decode_json("[]",decoded));
        CHECK(!decode_json(std::string(800,'x'),decoded));CHECK(!valid_utf8(std::string("\xc0\xaf",2)));
        auto duplicate=line;duplicate.insert(1,"\"protocol_version\":1,");CHECK(!decode_json(duplicate,decoded));
    });
    test("C05 fragmented, oversize and timed-out line resync",[]{
        LineReader f;std::string out;CHECK(!f.feed('{',0,out));f.tick(501);CHECK(!f.feed('}',502,out));CHECK(!f.feed('\n',503,out));
        std::string s="{\"a\":1}\r\n";bool done=false;for(char c:s) done=f.feed(c,504,out);CHECK(done&&out=="{\"a\":1}");
        for(unsigned i=0;i<800;++i) { CHECK(!f.feed('x',600,out)); }
        CHECK(!f.feed('\n',601,out));
        CHECK(!f.feed('{',602,out));CHECK(!f.feed('}',603,out));CHECK(f.feed('\n',604,out));
    });
    test("C06 allocation correlation/source/boot fence",[]{
        Lab l;l.connect();auto r=l.deposit();auto bad=l.gateway("RESPONSE","{\"status\":\"ALLOCATED\"}","wrong","tx1","L01");l.deliver_gateway(bad,l.time);CHECK(l.app.screen()==Screen::Waiting);
        bad.request=r.request;bad.boot="oldboot";l.deliver_gateway(bad,l.time);CHECK(l.app.screen()==Screen::Waiting);
        bad.boot="c0010001";bad.source=2;l.deliver_gateway(bad,l.time);CHECK(l.app.screen()==Screen::Waiting);
        bad.source=0;l.deliver_gateway(bad,l.time);CHECK(l.app.screen()==Screen::Access);CHECK(l.app.take_radio().empty());
    });
    test("C07 authorized forward and duplicate UNLOCK never replayed",[]{
        Lab l;l.connect();l.allocate();auto cmd=l.command("UNLOCK");CHECK(cmd.target==2&&cmd.locker=="L01");
        CHECK(field(cmd,"node_boot_id")=="node0001");
        l.deliver_gateway(l.gateway("COMMAND","{\"action\":\"UNLOCK\",\"node_boot_id\":\"node0001\"}","cmd1","tx1","L01"),l.time);CHECK(l.app.take_radio().empty());
        l.deliver_gateway(l.gateway("COMMAND","{\"action\":\"UNLOCK\",\"node_boot_id\":\"node0001\"}","new-id","tx1","L01"),l.time);CHECK(l.app.take_radio().empty());
    });
    test("C07 ACK RECEIVED is not UNLOCK_APPLIED",[]{
        Lab l;l.connect();l.allocate();auto c=l.command("UNLOCK");l.deliver_node(l.node(c,"ACK","{\"central_boot_id\":\"c0010001\",\"action\":\"UNLOCK\",\"status\":\"RECEIVED\"}"),l.time);
        l.press('#');CHECK(l.app.screen()==Screen::Access);CHECK(l.app.view().lines[2].find("Awaiting")!=std::string::npos);
    });
    test("C08 ordered door events and wrong locker rejection",[]{
        Lab l;l.connect();l.allocate();auto c=l.command("UNLOCK");l.unlock(c);
        auto wrong=l.node(c,"DOOR_EVENT","{\"central_boot_id\":\"c0010001\",\"door\":\"OPEN\"}");wrong.locker="L02";l.deliver_node(wrong,l.time);l.press('#');CHECK(l.app.screen()==Screen::Access);
        l.doors(c);l.press('#');CHECK(l.app.screen()==Screen::Closing);
    });
    test("C09 six-digit App code only forwarded, never verified locally",[]{
        Lab l;l.connect();l.keys("200004#");CHECK(l.app.take_serial().empty());l.keys("2#");auto r=l.request();CHECK(field(r,"pickup_code")=="000042");CHECK(field(r,"operation")=="PICKUP_VERIFY");CHECK(l.app.take_radio().empty());
    });
    test("C10 backend invalid/expired code results",[]{for(const char* code:{"INVALID_CODE","EXPIRED_CODE"}){
        Lab l;l.connect();l.keys("2000042#");auto r=l.request();l.deliver_gateway(l.gateway("RESPONSE",std::string("{\"status\":\"REJECTED\",\"code\":\"")+code+"\"}",r.request),l.time);
        CHECK(l.app.screen()==Screen::Error);CHECK(l.app.take_radio().empty());CHECK(l.app.view().lines[0].find(code==std::string("EXPIRED_CODE")?"expired":"Invalid")!=std::string::npos);
    }});
    test("C11 backend timeout does not unlock",[]{Lab l;l.connect();l.deposit();l.app.tick(6001);CHECK(!l.app.gateway_online());CHECK(l.app.screen()==Screen::Error);for(auto&m:l.app.take_radio())CHECK(field(m,"action")=="GET_STATUS");});
    test("C12 Node offline with backend heartbeat",[]{Lab l;l.connect();l.deposit();l.time=6601;l.deliver_gateway(l.gateway("HEARTBEAT","{}"),l.time);l.app.tick(l.time);CHECK(!l.app.node_online());CHECK(l.app.screen()==Screen::Error);});
    test("C13 reboot rejects old-session commands and results",[]{Lab l;l.connect();l.allocate();auto c=l.command("UNLOCK");Central restarted("newboot1");auto pc=l.gateway("COMMAND","{\"action\":\"UNLOCK\",\"node_boot_id\":\"node0001\"}","cmd1","tx1","L01");restarted.gateway(pc,0);restarted.node(l.node(c,"COMMAND_RESULT","{\"central_boot_id\":\"c0010001\",\"action\":\"UNLOCK\",\"result\":\"UNLOCK_APPLIED\"}"),0);CHECK(restarted.screen()==Screen::Home);CHECK(restarted.take_radio().empty());});
    test("C14 complete deposit/pickup with concurrent heartbeat/status",[]{for(bool pickup:{false,true}){
        Lab l;l.connect();l.allocate(pickup);auto c=l.command("UNLOCK");l.unlock(c);l.doors(c);l.press('#');auto confirm=l.request();auto lock=l.command("LOCK","cmd2");
        l.deliver_node(l.node(lock,"COMMAND_RESULT","{\"central_boot_id\":\"c0010001\",\"action\":\"LOCK\",\"result\":\"LOCK_APPLIED\",\"door\":\"CLOSED\"}"),l.time);
        l.deliver_gateway(l.gateway("HEARTBEAT","{}"),l.time);l.app.tick(l.time);
        l.deliver_gateway(l.gateway("RESPONSE","{\"status\":\"COMPLETED\"}",confirm.request,"tx1","L01"),l.time);CHECK(l.app.screen()==Screen::Complete);
    }});
    test("incomplete evidence cannot complete; timeout never retries",[]{Lab l;l.connect();l.allocate();auto c=l.command("UNLOCK");l.app.tick(4701);CHECK(l.app.screen()==Screen::Error);for(auto&m:l.app.take_radio())CHECK(field(m,"action")=="GET_STATUS");l.deliver_node(l.node(c,"COMMAND_RESULT","{\"central_boot_id\":\"c0010001\",\"action\":\"UNLOCK\",\"result\":\"UNLOCK_APPLIED\"}"),4702);CHECK(l.app.screen()==Screen::Error);});
    test("stale Node snapshot rejects command before next tick",[]{
        Lab l;l.connect();l.allocate();l.time=6601;
        l.deliver_gateway(l.gateway("COMMAND","{\"action\":\"UNLOCK\",\"node_boot_id\":\"node0001\"}","late-command","tx1","L01"),l.time);
        CHECK(l.app.take_radio().empty());l.app.tick(l.time);CHECK(l.app.screen()==Screen::Error);
    });
    test("disconnect invalidates unsent mutating commands",[]{
        Lab l;l.connect();l.allocate();
        l.deliver_gateway(l.gateway("COMMAND","{\"action\":\"UNLOCK\",\"node_boot_id\":\"node0001\"}","queued-command","tx1","L01"),l.time);
        l.app.tick(7001);CHECK(l.app.screen()==Screen::Error);
        for(auto& command:l.app.take_radio()) CHECK(field(command,"action")=="GET_STATUS");
    });
    test("radio serialization round-trip, truncation, mutation and fuzz",[]{
        Lab l;l.connect();l.allocate();auto cmd=l.command("UNLOCK");std::vector<uint8_t>w;CHECK(encode_radio(cmd,w));CHECK(w.size()<=250);Message d;CHECK(decode_radio(w.data(),w.size(),d));CHECK(d.request==cmd.request&&d.payload==cmd.payload);
        for(size_t n=0;n<w.size();++n) { CHECK(!decode_radio(w.data(),n,d)); }
        w[3]=99;CHECK(!decode_radio(w.data(),w.size(),d));
        uint32_t random=1;for(unsigned i=0;i<3000;++i){size_t n=i%251;w.resize(n);for(auto&byte:w){random=random*1664525u+1013904223u;byte=random>>24;}decode_radio(w.data(),w.size(),d);}
    });
    test("debounce and framing across millis wrap",[]{KeyFilter f;f.update(1,0xfffffff0u);CHECK(f.update(1,0x10u).size()==1);LineReader r;std::string s;r.feed('{',0xfffffff0u,s);r.tick(0x200u);CHECK(!r.feed('\n',0x201u,s));});
    std::cout<<"RESULT "<<passed<<" host tests passed; hardware NOT RUN\n";
    } catch(const std::exception& e){std::cerr<<"FAIL "<<e.what()<<"\n";return 1;}
}
