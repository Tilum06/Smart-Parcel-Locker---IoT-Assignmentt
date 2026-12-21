#include "central.h"
#include "filming_view.h"
#include <cassert>
#include <iostream>
using namespace central;
int main() {
    Central app("filming0001");app.radio_ready(false);app.take_serial();
    unsigned seq=0;
    auto send=[&](const char* type,const std::string& payload,const std::string& req="hello",const std::string& tx="",const std::string& locker="") {
        Message m;m.source=0;m.target=1;m.boot="filming0001";m.sequence=++seq;
        m.type=type;m.payload=payload;m.request=req;m.transaction=tx;m.locker=locker;
        app.gateway(m,1000+seq);
    };
    send("HELLO_ACK","{\"ready\":true,\"filming_demo\":true}");
    auto keys=[&](const char* text) { for(;*text;++text) app.key({*text,KeyState::Press},1100); };
    auto request=[&]() { std::string id;for(const auto& m:app.take_serial())if(m.type=="REQUEST")id=m.request;assert(!id.empty());return id; };
    keys("A0531#0000000001#A#");const auto deposit=request();
    send("RESPONSE","{\"status\":\"ALLOCATED\"}",deposit,"demo-deposit","L01");
    assert(app.screen()==Screen::Access);
    const auto instructions=filming_view(app);
    assert(instructions.title=="DEMO DEPOSIT");
    assert(instructions.lines[0]=="Locker: L01");
    assert(instructions.lines[1]=="Place parcel inside");
    assert(instructions.footer=="# Confirm deposit");
    for(const auto& line:instructions.lines) {
        assert(line.find("OPEN")==std::string::npos);
        assert(line.find("CLOSED")==std::string::npos);
        assert(line.find("Door:")==std::string::npos);
    }
    keys("#");const auto confirm=request();
    assert(app.screen()==Screen::Closing);
    assert(filming_view(app).lines[0]=="Saving confirmation...");
    send("STATUS","{\"status\":\"COMPLETED\"}",confirm,"demo-deposit","L01");
    assert(app.screen()==Screen::Complete && app.view().lines[0]=="Parcel deposited");
    keys("#B0531#246810#");const auto pickup=request();
    send("RESPONSE","{\"status\":\"AUTHORIZED\",\"app_selected\":true}",pickup,"demo-pickup","L01");
    send("STATUS","{\"status\":\"COMPLETED\"}",pickup,"demo-pickup","L01");
    assert(app.screen()==Screen::Complete && app.view().lines[0]=="Parcel collected");
    app.tick(2000);assert(app.take_radio().empty());
    std::cout<<"PASS filming instructions -> # confirmation -> success, pickup screens, no Node/radio commands\n";
}
