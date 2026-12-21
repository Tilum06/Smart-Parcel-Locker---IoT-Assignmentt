#include <Arduino.h>
#include <esp_system.h>
#include <memory>
#include "central.h"
#include "display.h"
#include "keypad.h"
#include "serial_comm.h"
#include "espnow.h"
#if __has_include("central.local.h")
#include "central.local.h"
#else
static RadioConfig central_radio_config() { return {}; }
#endif
namespace {
std::unique_ptr<central::Central> controller;
}
void setup() {
    serial_init();
    char boot[17];snprintf(boot,sizeof(boot),"%08lx%08lx",
        static_cast<unsigned long>(esp_random()),static_cast<unsigned long>(esp_random()));
    controller.reset(new central::Central(boot));
    display_init();keypad_init();
    const bool radio=espnow_init(central_radio_config());
    controller->radio_ready(radio);
    controller->diagnostic("ST7789_SPI",display_ready());
    controller->diagnostic("ESP_NOW_PROVISIONED",radio);
    // No mutating radio command is generated at boot. Serial emits JSON only.
}
void loop() {
    const uint32_t now=millis();
    for(const auto& m:serial_poll(now)) controller->gateway(m,now);
    for(const auto& m:espnow_poll()) controller->node(m,now);
    for(const auto& key:keypad_poll(now)) {
        if(key.state==central::KeyState::Press) display_on_key();
        controller->key(key,now);
    }
    controller->tick(now);
    static uint32_t diagnostic_at=0;
    if(now-diagnostic_at>=5000) {
        diagnostic_at=now;const auto s=espnow_stats();
        controller->diagnostic("RADIO_TX="+std::to_string(s.queued)+"/"+std::to_string(s.delivered)+"/"+
            std::to_string(s.undelivered)+" RX="+std::to_string(s.received)+"/"+
            std::to_string(s.accepted)+"/"+std::to_string(s.decoded),true);
    }
    if(controller->take_display_test()) display_test();
    for(const auto& m:controller->take_radio()) if(!espnow_send(m)) controller->transport_failed(m);
    for(const auto& m:controller->take_serial()) serial_send(m);
    serial_flush_nonblocking();
    display_tick(now);display_render(controller->view());
}
