#include <Arduino.h>
#include <esp_system.h>
#include <memory>
#include <WiFi.h>
#include "espnow.h"
#include "locker.h"
#if __has_include("locker.local.h")
#include "locker.local.h"
#else
static RadioConfig locker_radio_config() { RadioConfig c;c.local_id=2;c.remote_id=1;return c; }
#endif
namespace {
// Same numeric GPIOs, PWM and contact polarity as tests/locker-dual.
constexpr uint8_t sensors[]={4,1}, servos[]={7,9};
bool pwm_ready=false,radio_ready=false;
std::unique_ptr<locker::Node> node;
bool drive(unsigned i,uint16_t duty) {
    // Recheck raw MC-38 at the actual point of locking.
    if(!pwm_ready || (duty==locker::kLockDuty && digitalRead(sensors[i])!=LOW)) return false;
    return ledcWrite(servos[i],duty);
}
}
void setup() {
    Serial.begin(115200);
    bool ok=true;
    for(unsigned i=0;i<2;++i) {
        pinMode(sensors[i],INPUT_PULLUP);pinMode(servos[i],OUTPUT);digitalWrite(servos[i],LOW);
        ok=ledcAttachChannel(servos[i],50,14,i) && ok;
        ledcWrite(servos[i],0);
    }
    pwm_ready=ok;
    char boot[17];snprintf(boot,sizeof(boot),"%08lx%08lx",static_cast<unsigned long>(esp_random()),static_cast<unsigned long>(esp_random()));
    node.reset(new locker::Node(boot,drive,pwm_ready));
    radio_ready=espnow_init(locker_radio_config());
    Serial.printf("LOCKER_NODE PWM=%s ESP_NOW=%s boot=%s\n",ok?"READY":"ERROR",radio_ready?"READY":"DISABLED",boot);
    Serial.printf("LOCKER_NODE STA=%s channel=%u\n",WiFi.macAddress().c_str(),locker_radio_config().channel);
}
void loop() {
    const auto now=millis();
    static uint32_t diagnostic_at=0;
    if(Serial && now-diagnostic_at>=3000) {
        diagnostic_at=now;const auto s=espnow_stats();
        Serial.printf("NODE_HEALTH radio=%u pwm=%u tx=%lu/%lu/%lu rx=%lu/%lu/%lu uptime=%lu\n",
            unsigned(radio_ready),unsigned(pwm_ready),static_cast<unsigned long>(s.queued),
            static_cast<unsigned long>(s.delivered),static_cast<unsigned long>(s.undelivered),
            static_cast<unsigned long>(s.received),static_cast<unsigned long>(s.accepted),
            static_cast<unsigned long>(s.decoded),static_cast<unsigned long>(now));
    }
    for(unsigned i=0;i<2;++i) node->sample(i,digitalRead(sensors[i])==LOW,now);
    if(radio_ready) for(const auto& m:espnow_poll()) node->command(m,now);
    for(const auto& m:node->take()) {
        if(!espnow_send(m)) Serial.println("ESP_NOW_SEND_FAILED");
    }
    delay(1);
}
