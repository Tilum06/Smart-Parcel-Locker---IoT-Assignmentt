#include <Arduino.h>
#include "door_cycle.h"

namespace {
// hardware/PINOUT.md, ESP32-S3 GPIO numbers. A/B match the servo_dual bench.
constexpr uint8_t kBoot = 0;
// Confirmed on both fitted latches: position A locks, B releases.
constexpr uint16_t kLockDuty = 800, kUnlockDuty = 1619;
constexpr uint32_t kHz = 50;
constexpr uint8_t kBits = 14;

struct Locker {
    const char* id;
    uint8_t sensor, servo, channel;
    DoorCycle door;
    uint16_t duty = 0;

    Locker(const char* name, uint8_t reed, uint8_t motor, uint8_t ch)
        : id(name), sensor(reed), servo(motor), channel(ch) {}
};

Locker lockers[] = {{"L01", 4, 7, 0}, {"L02", 1, 9, 1}};
bool ready = false;

const char* doorName(Door d) {
    return d == Door::Closed ? "CLOSED" : d == Door::Open ? "OPEN" : "UNKNOWN";
}

void status() {
    Serial.printf("LOCKER_DUAL ready=%d BOOT=UNLOCK_BOTH\n", ready);
    for (const auto& l : lockers) {
        const char* phase = l.door.phase == Phase::WaitOpen ? "WAIT_OPEN" :
                            l.door.phase == Phase::WaitClose ? "WAIT_CLOSE" : "IDLE";
        Serial.printf("%s door=%s raw=%d phase=%s pwm=%u command=%s\n",
                      l.id, doorName(l.door.stable), digitalRead(l.sensor), phase,
                      ready ? static_cast<unsigned>(ledcRead(l.channel)) : 0U,
                      !l.duty ? "OFF" : l.duty == kLockDuty ? "LOCK" : "UNLOCK");
    }
}

void stop(Locker& l, const char* reason) {
    if (ready) ledcWrite(l.channel, 0);
    l.duty = 0;
    l.door.cancel();
    Serial.printf("STOP %s reason=%s PWM_OFF\n", l.id, reason);
}

void updateDoor(Locker& l) {
    const auto before = l.door.stable;
    l.door.sample(digitalRead(l.sensor) == LOW, millis());
    if (l.door.stable != before) {
        Serial.printf("DOOR %s %s\n", l.id, doorName(l.door.stable));
    }
}

void move(Locker& l, bool lock) {
    // Check the live contact again at the point of actuation, including auto-lock.
    updateDoor(l);
    if (!ready) {
        Serial.printf("DENIED %s NOT_READY\n", l.id);
        return;
    }
    if (!l.door.canLock(millis()) || digitalRead(l.sensor) != LOW) {
        Serial.printf("DENIED %s NEED_CLOSED_1S\n", l.id);
        return;
    }
    if (l.door.phase != Phase::Idle) {
        Serial.printf("DENIED %s CYCLE_ACTIVE\n", l.id);
        return;
    }
    if (!lock && !l.door.begin(millis())) return;
    l.duty = lock ? kLockDuty : kUnlockDuty;
    ledcWrite(l.channel, l.duty);
    Serial.printf("COMMAND %s %s duty=%u\n", l.id, lock ? "LOCK" : "UNLOCK", l.duty);
}

void service(Locker& l) {
    updateDoor(l);
    // Cut an existing lock command on the first raw loss of contact.
    if (l.duty == kLockDuty && l.door.raw != Door::Closed) {
        stop(l, "CONTACT_LOST");
        return;
    }
    auto prior = l.door.phase;
    const auto action = l.door.tick(millis());
    if (action == Action::Stop) stop(l, "TIMEOUT");
    if (action == Action::Lock) {
        move(l, true);
        if (l.duty != kLockDuty) stop(l, "CLOSE_INTERRUPTED");
    }
    if (prior == Phase::WaitOpen && l.door.phase == Phase::WaitClose) {
        Serial.printf("CYCLE %s WAIT_CLOSE\n", l.id);
    }
}

void button() {
    static int previous = LOW, stable = LOW;
    static uint32_t changedAt = 0;
    const int raw = digitalRead(kBoot);
    const auto now = millis();
    if (raw != previous) {
        previous = raw;
        changedAt = now;
    }
    if (stable == raw || now - changedAt < DoorCycle::debounceMs) return;
    stable = raw;
    if (stable != LOW) return;
    for (auto& l : lockers) move(l, false);
}

void command(const char* line) {
    if (!strcmp(line, "STATUS")) return status();
    if (!strcmp(line, "STOP")) {
        for (auto& l : lockers) stop(l, "MANUAL");
        return;
    }
    if (!strcmp(line, "HELP")) {
        Serial.println("STATUS | UNLOCK L01 | LOCK L01 | STOP (or use L02)");
        return;
    }
    if (!strcmp(line, "UNLOCK L01")) return move(lockers[0], false);
    if (!strcmp(line, "UNLOCK L02")) return move(lockers[1], false);
    if (!strcmp(line, "LOCK L01")) return move(lockers[0], true);
    if (!strcmp(line, "LOCK L02")) return move(lockers[1], true);
    Serial.println("REJECTED send HELP");
}

void serialInput() {
    static char line[32];
    static size_t used = 0;
    static bool invalid = false;
    static uint32_t lastByte = 0;
    if (!Serial.available()) return;
    const int c = Serial.read();
    const auto now = millis();
    if (used && now - lastByte > 10000) invalid = true;
    lastByte = now;
    if (c == '\n' || c == '\r') {
        line[used] = '\0';
        if (invalid) Serial.println("REJECTED invalid line");
        else if (used) command(line);
        used = 0;
        invalid = false;
    } else if (c < 32 || c > 126 || used >= sizeof(line) - 1) {
        invalid = true;
    } else {
        line[used++] = static_cast<char>(c);
    }
}
}  // namespace

void setup() {
    Serial.begin(115200);
    pinMode(kBoot, INPUT_PULLUP);
    for (auto& l : lockers) {
        pinMode(l.sensor, INPUT_PULLUP);
        pinMode(l.servo, OUTPUT);
        digitalWrite(l.servo, LOW);
    }
    for (auto& l : lockers) {
        if (ledcSetup(l.channel, kHz, kBits) != kHz) {
            Serial.printf("ERROR PWM %s\n", l.id);
            return;
        }
        ledcWrite(l.channel, 0);
        ledcAttachPin(l.servo, l.channel);
    }
    ready = true;
    status();
}

void loop() {
    for (auto& l : lockers) service(l);
    button();
    serialInput();
    delay(1);
}
