#include "central.h"
#include <iostream>
#include <stdexcept>
using namespace central;
#define CHECK(x) do { if (!(x)) throw std::runtime_error(#x); } while(0)

struct Rig {
    Central app{"central1"};
    unsigned pc=0, node=0;
    Message command(const std::string& mode="ADMIN", const std::string& action="UNLOCK",
                    const std::string& request="admin1", const std::string& tx="") {
        Message m; m.type="COMMAND"; m.source=0; m.target=1; m.boot="central1";
        m.sequence=++pc; m.request=request; m.transaction=tx; m.locker="L01";
        m.payload="{\"action\":\""+action+"\",\"node_boot_id\":\"node1\",\"control_mode\":\""+mode+"\"}";
        return m;
    }
    Rig() {
        app.take_serial(); app.radio_ready(true);
        Message hello=command(); hello.type="HELLO_ACK"; hello.payload="{\"ready\":true}";
        app.gateway(hello,0); app.tick(1500);
        auto polls=app.take_radio(); CHECK(polls.size()==1);
        auto status=polls[0]; status.source=2; status.target=1; status.boot="node1";
        status.sequence=++node; status.type="STATUS";
        status.payload="{\"central_boot_id\":\"central1\",\"door\":\"CLOSED\",\"uptime_ms\":1600}";
        app.node(status,1600); app.take_serial();
    }
    Message result(const Message& command, const std::string& type, const std::string& body) {
        auto m=command; m.source=2; m.target=1; m.boot="node1"; m.sequence=++node;
        m.type=type; m.payload=body; return m;
    }
};

int main() {
    try {
        { Rig r; r.app.gateway(r.command(""),1600); CHECK(r.app.take_radio().empty()); }
        { Rig r; r.app.gateway(r.command("ADMIN","UNLOCK","admin1","unexpected-tx"),1600);
          CHECK(r.app.take_radio().empty()); }
        { Rig r; r.app.key({'A',KeyState::Press},1600);
          r.app.gateway(r.command(),1600); CHECK(r.app.take_radio().empty()); }
        { Rig r; r.app.gateway(r.command(),6601); CHECK(r.app.take_radio().empty()); }
        for (const auto& action:{std::string("UNLOCK"),std::string("LOCK")}) {
            Rig r; auto request=r.command("ADMIN",action);
            // Exercise production Serial codec before delivery.
            Message decoded; CHECK(decode_json(encode_json(request),decoded));
            r.app.gateway(decoded,1600);
            auto radio=r.app.take_radio(); CHECK(radio.size()==1);
            CHECK(radio[0].transaction.empty() && field(radio[0],"action")==action);
            CHECK(field(radio[0],"control_mode").empty()); // Node needs no new opcode.
            r.app.gateway(r.command("ADMIN",action,"admin2"),1600);
            CHECK(r.app.take_radio().empty()); // One maintenance actuation at a time.
            r.app.take_serial();
            r.app.node(r.result(radio[0],"ACK","{\"central_boot_id\":\"central1\",\"action\":\""+action+"\",\"status\":\"RECEIVED\"}"),1601);
            auto ack=r.app.take_serial(); CHECK(ack.size()==1 && ack[0].type=="ACK");
            r.app.node(r.result(radio[0],"COMMAND_RESULT","{\"central_boot_id\":\"central1\",\"action\":\""+action+"\",\"result\":\""+action+"_APPLIED\",\"door\":\"CLOSED\",\"uptime_ms\":1600}"),1602);
            auto applied=r.app.take_serial(); CHECK(applied.size()==1 && applied[0].type=="COMMAND_RESULT");
            CHECK(r.app.screen()==Screen::Home);
            r.app.gateway(r.command("ADMIN",action,"admin1"),1603);
            CHECK(r.app.take_radio().empty()); // Duplicate command cannot run again.
        }
        std::cout << "PASS admin command routing, ACK/result correlation, duplicates, idle/boot gates\n";
        return 0;
    } catch(const std::exception& e) { std::cerr << "FAIL " << e.what() << '\n'; return 1; }
}
