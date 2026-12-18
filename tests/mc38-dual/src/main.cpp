#include <Arduino.h>
#include "pin_config.h"

namespace {
struct Contact {
    uint8_t pin;
    const char* name;
    int magnetNearLevel;
    int raw;
    int stable;
    uint32_t rawSince;
    uint32_t rawEdges;
    uint32_t stableEdges;
};

Contact contacts[] = {
    {kDoorPins[0], "L01", kMagnetNearLevels[0], HIGH, -1, 0, 0, 0},
    {kDoorPins[1], "L02", kMagnetNearLevels[1], HIGH, -1, 0, 0, 0},
};
uint32_t lastSnapshot = 0;

const char* levelName(int level) {
    if (level < 0) return "UNKNOWN";
    return level == LOW ? "LOW" : "HIGH";
}

const char* stateName(const Contact& contact) {
    if (contact.stable < 0) return "UNKNOWN";
    return contact.stable == contact.magnetNearLevel ? "CLOSED" : "OPEN";
}

void snapshot(uint32_t now) {
    Serial.printf("SNAPSHOT ms=%lu", static_cast<unsigned long>(now));
    for (const auto& contact : contacts) {
        Serial.printf(" %s_raw=%d %s_stable=%s %s_state=%s %s_raw_edges=%lu %s_stable_edges=%lu",
                      contact.name, contact.raw, contact.name, levelName(contact.stable),
                      contact.name, stateName(contact),
                      contact.name, static_cast<unsigned long>(contact.rawEdges),
                      contact.name, static_cast<unsigned long>(contact.stableEdges));
    }
    Serial.println();
}
}  // namespace

void setup() {
    for (auto& contact : contacts) {
        pinMode(contact.pin, INPUT_PULLUP);
        contact.raw = digitalRead(contact.pin);
        contact.rawSince = millis();
    }
    Serial.begin(115200);
    // Bounded wait for USB; sensor polling starts even without a monitor.
    const uint32_t started = millis();
    while (!Serial && millis() - started < 2000) delay(10);
    Serial.println("MC38_DUAL_TEST version=2 L01_GPIO=4 L02_GPIO=1 debounce_ms=40");
    Serial.println("BENCH_RULE magnet_near=OPEN magnet_away=CLOSED; verify electrical polarity");
    for (const auto& contact : contacts) {
        Serial.printf("CONFIG locker=%s near_level=%s\n", contact.name,
                      levelName(contact.magnetNearLevel));
    }
    Serial.println("Move each magnet independently, then both; hold each state >=2s");
}

void loop() {
    const uint32_t now = millis();
    for (auto& contact : contacts) {
        const int reading = digitalRead(contact.pin);
        if (reading != contact.raw) {
            contact.raw = reading;
            contact.rawSince = now;
            ++contact.rawEdges;
        }
        if (contact.stable != contact.raw && now - contact.rawSince >= kDebounceMs) {
            // Initial acquisition is not a physical transition.
            if (contact.stable >= 0) ++contact.stableEdges;
            contact.stable = contact.raw;
            Serial.printf("CONTACT ms=%lu locker=%s gpio=%u level=%s state=%s edges=%lu\n",
                          static_cast<unsigned long>(now), contact.name, contact.pin,
                          levelName(contact.stable),
                          stateName(contact),
                          static_cast<unsigned long>(contact.stableEdges));
        }
    }
    if (now - lastSnapshot >= kSnapshotMs) {
        lastSnapshot = now;
        snapshot(now);
    }
    delay(1);
}
