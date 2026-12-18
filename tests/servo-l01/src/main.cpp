#include <Arduino.h>

namespace {
struct ServoOutput {
    const char* name;
    uint8_t pin;
    uint8_t channel;
};
// Yolo UNO D4 and D6, per hardware/PINOUT.md.
constexpr ServoOutput kOutputs[] = {
    {"L01", 7, 0},
#ifdef SERVO_DUAL
    {"L02", 9, 1},
#endif
};
constexpr uint8_t kBootPin = 0;  // Onboard BOOT, active low after startup.
constexpr uint32_t kDebounceMs = 40;
constexpr uint8_t kBits = 14;
constexpr uint32_t kHz = 50;
constexpr uint32_t kPeriodUs = 1000000 / kHz;
// BOOT uses raw LEDC counts. The independent serial TEST uses microseconds.
constexpr uint32_t kTicks = 1UL << kBits;
constexpr uint16_t kButtonADuty = 800;
// This L01 moved about 90 degrees between 819 and 1638 ticks.
// Keep A fixed and use that same travel relative to the new origin.
constexpr uint16_t kQuarterTurnTicks = 819;
constexpr uint16_t kButtonBDuty = kButtonADuty + kQuarterTurnTicks;
constexpr uint32_t pulseUs(uint32_t duty) {
    return (duty * kPeriodUs + kTicks / 2) / kTicks;
}
constexpr uint16_t kPulsesUs[] = {1500, 1350, 1500, 1650, 1500};
constexpr size_t kCount = sizeof(kPulsesUs) / sizeof(kPulsesUs[0]);
constexpr uint32_t kTestStepMs = 1000;
constexpr uint32_t kButtonSettleMs = 500;
size_t step = kCount;
uint32_t since = 0;
bool ready = false;
uint16_t heldDuty = 0;  // Zero means no button target is active.
uint32_t presses = 0;

void stop(const char* reason) {
    for (const auto& output : kOutputs) ledcWrite(output.channel, 0);
    heldDuty = 0;
    step = kCount;
    for (const auto& output : kOutputs) {
        Serial.printf("%s %s PWM_OFF\n", reason, output.name);
    }
}

void issueDuty(uint32_t duty) {
    // Update both outputs before doing any USB logging.
    for (const auto& output : kOutputs) ledcWrite(output.channel, duty);
    since = millis();
    for (const auto& output : kOutputs) {
        Serial.printf("COMMAND %s us=%lu duty=%lu\n", output.name,
                      static_cast<unsigned long>(pulseUs(duty)), static_cast<unsigned long>(duty));
    }
}

void issuePulse(uint32_t us) {
    issueDuty((us * kTicks + kPeriodUs / 2) / kPeriodUs);
}

void pollButton() {
    // Require a stable release before the first press, even after a reset.
    static int raw = LOW;
    static int stable = LOW;
    static uint32_t changed = 0;
    const uint32_t now = millis();
    const int sample = digitalRead(kBootPin);
    if (raw != sample) {
        raw = sample;
        changed = now;
    }
    if (raw == stable || now - changed < kDebounceMs) return;
    stable = raw;
    if (stable != LOW || !ready || step < kCount) return;
    if (heldDuty && now - since < kButtonSettleMs) return;

    ++presses;
    heldDuty = presses % 2 ? kButtonADuty : kButtonBDuty;
    // LEDC repeats this absolute target at 50 Hz until the next press or STOP.
    issueDuty(heldDuty);
}

void printStatus() {
    for (const auto& output : kOutputs) {
        if (heldDuty) {
            const auto duty = ledcRead(output.channel);
            Serial.printf("SERVO_%s GPIO=%u HOLD us=%u duty=%lu\n", output.name, output.pin,
                          static_cast<unsigned>(pulseUs(duty)),
                          static_cast<unsigned long>(duty));
        } else {
            Serial.printf("SERVO_%s GPIO=%u %s\n", output.name, output.pin,
                          !ready ? "ERROR" : step == kCount ? "IDLE" : "RUNNING");
        }
    }
}

void command(const char* line) {
    if (strcmp(line, "STATUS") == 0) {
        printStatus();
    } else if (strcmp(line, "BUTTON") == 0) {
        Serial.printf("BOOT GPIO=0 level=%d presses=%lu\n", digitalRead(kBootPin),
                      static_cast<unsigned long>(presses));
        for (const auto& output : kOutputs) {
            Serial.printf("TARGETS %s A_duty=%u B_duty=%u mode=HOLD\n", output.name,
                          static_cast<unsigned>(kButtonADuty), static_cast<unsigned>(kButtonBDuty));
        }
    } else if (strcmp(line, "STOP") == 0 && ready) {
        stop("STOPPED");
    } else if (strcmp(line, "TEST") == 0 && ready && step == kCount && !heldDuty) {
        step = 0;
        issuePulse(kPulsesUs[step]);
    } else {
        Serial.println("REJECTED use STATUS, BUTTON, TEST (idle only), STOP");
    }
}
}  // namespace

void setup() {
    Serial.begin(115200);
    pinMode(kBootPin, INPUT_PULLUP);
    for (const auto& output : kOutputs) {
        pinMode(output.pin, OUTPUT);
        digitalWrite(output.pin, LOW);
    }
    for (const auto& output : kOutputs) {
        if (ledcSetup(output.channel, kHz, kBits) != kHz) {
            Serial.printf("ERROR PWM setup failed %s\n", output.name);
            return;
        }
        ledcWrite(output.channel, 0);
        ledcAttachPin(output.pin, output.channel);
    }
    ready = true;
    printStatus();
}

void loop() {
    pollButton();
    if (step < kCount && millis() - since >= kTestStepMs) {
        if (++step == kCount) {
            stop("DONE");
        } else {
            issuePulse(kPulsesUs[step]);
        }
    }
    static char line[12];
    static size_t used = 0;
    static bool invalid = false;
    if (Serial.available()) {
        const int c = Serial.read();
        if (c == '\r' || c == '\n') {
            line[used] = '\0';
            if (used && !invalid) command(line);
            used = 0;
            invalid = false;
        } else if (c < 32 || c > 126 || used == sizeof(line) - 1) {
            invalid = true;
        } else {
            line[used++] = static_cast<char>(c);
        }
    }
    delay(1);
}
