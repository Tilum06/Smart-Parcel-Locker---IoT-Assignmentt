#ifdef CENTRAL_KEYPAD_GPIO_PROBE
#include <Arduino.h>
#include "pin_config.h"

namespace {
constexpr int pins[] = {
    central::pins::kKeypadRows[0], central::pins::kKeypadRows[1],
    central::pins::kKeypadRows[2], central::pins::kKeypadRows[3],
    central::pins::kKeypadCols[0], central::pins::kKeypadCols[1],
    central::pins::kKeypadCols[2], central::pins::kKeypadCols[3]
};
uint64_t candidate = 0, stable = 0;
uint32_t lastScan = 0, changedAt = 0;
}

void setup() {
    Serial.begin(115200);
    Serial.setTxTimeoutMs(0);
    for (int pin : pins) pinMode(pin, INPUT_PULLUP);
    Serial.println("Keypad GPIO pair probe: press one key at a time.");
}

void loop() {
    const uint32_t now = millis();
    if (uint32_t(now - lastScan) < 20) return;
    lastScan = now;
    uint64_t detected = 0;
    for (unsigned drive = 0; drive < 8; ++drive) {
        // Exactly one output LOW; the other seven remain INPUT_PULLUP.
        digitalWrite(pins[drive], LOW);
        pinMode(pins[drive], OUTPUT);
        digitalWrite(pins[drive], LOW);
        delayMicroseconds(100);
        for (unsigned read = 0; read < 8; ++read) {
            if (read == drive || digitalRead(pins[read]) != LOW) continue;
            const unsigned a = drive < read ? drive : read;
            const unsigned b = drive < read ? read : drive;
            detected |= uint64_t(1) << (a * 8 + b);
        }
        pinMode(pins[drive], INPUT_PULLUP);
        delayMicroseconds(100);
    }
    if (detected != candidate) {
        candidate = detected;
        changedAt = now;
    }
    if (candidate == stable || uint32_t(now - changedAt) < 40) return;
    const uint64_t changed = stable ^ candidate;
    for (unsigned a = 0; a < 8; ++a) {
        for (unsigned b = a + 1; b < 8; ++b) {
            const uint64_t bit = uint64_t(1) << (a * 8 + b);
            if (changed & bit) {
                Serial.printf("%s GPIO%d <-> GPIO%d\n",
                              (candidate & bit) ? "CONNECTED" : "DISCONNECTED",
                              pins[a], pins[b]);
            }
        }
    }
    stable = candidate;
}
#endif
