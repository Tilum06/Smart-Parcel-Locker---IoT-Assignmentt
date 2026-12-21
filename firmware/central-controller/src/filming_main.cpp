#if defined(CENTRAL_FILMING_DEMO)
// Presentation firmware only. This target does not compile ESP-NOW or drive servos.
#include <Arduino.h>
#include <esp_system.h>
#include <memory>
#include "central.h"
#include "display.h"
#include "keypad.h"
#include "serial_comm.h"
#include "filming_view.h"

namespace {
std::unique_ptr<central::Central> controller;
std::string boot;
std::string overlay;
uint32_t overlay_at=0;
}

void setup() {
    serial_init();
    char id[17];snprintf(id,sizeof(id),"%08lx%08lx",
        static_cast<unsigned long>(esp_random()),static_cast<unsigned long>(esp_random()));
    boot=id;
    controller.reset(new central::Central(boot));
    display_init();keypad_init();
    controller->radio_ready(false);
}

void loop() {
    const uint32_t now=millis();
    for(const auto& m:serial_poll(now)) {
        if(m.source==0 && m.target==1 && m.boot==boot && m.type=="DIAGNOSTIC" &&
           central::field(m,"component")=="FILMING_SCENARIO") {
            const auto status=central::field(m,"scenario_status");
            if(status=="RESET") {
                controller.reset(new central::Central(boot));
                controller->radio_ready(false);overlay.clear();
            } else {
                overlay=status;overlay_at=now;
            }
        } else if(m.type!="COMMAND") {
            controller->gateway(m,now);
        }
    }
    for(const auto& key:keypad_poll(now)) {
        if(key.state==central::KeyState::Press) { display_on_key();overlay.clear(); }
        controller->key(key,now);
    }
    controller->tick(now);
    controller->take_radio(); // Discard; no radio implementation is linked in this target.
    controller->take_display_test();
    for(auto m:controller->take_serial()) {
        if(m.type=="HELLO")
            m.payload="{\"firmware\":\"filming-central-v1\",\"candidate_contract\":\"central-v1\",\"filming_demo\":true}";
        serial_send(m);
    }
    serial_flush_nonblocking();
    auto view=filming_view(*controller);
    if(!overlay.empty() && uint32_t(now-overlay_at)<6500) {
        const bool completed=overlay=="PICKUP_COMPLETED" || overlay=="DEPOSIT_COMPLETED";
        view.title=completed?"DEMO SUCCESS":"DEMO SCENARIO";
        view.tone=completed?central::ViewTone::Success:central::ViewTone::Loading;
        view.lines={overlay=="PICKUP_COMPLETED"?"Parcel collected":
            overlay=="DEPOSIT_COMPLETED"?"Parcel deposited":"Scenario in progress",
            "", "Updated from Demo App", "", "Simulated - no servo", "", ""};
        view.footer="Any key to return";
    }
    display_tick(now);display_render(view);
}
#endif
