// Door debounce/cycle reused from tests/locker-dual; operation window is 5 minutes.
#pragma once
#include <stdint.h>

// A two-wire contact cannot distinguish an open door from a broken wire.
enum class Door { Unknown, Open, Closed };
enum class Phase { Idle, WaitOpen, WaitClose };
enum class Action { None, Lock, Stop };

struct DoorCycle {
    static constexpr uint32_t debounceMs = 40;
    static constexpr uint32_t openMs = 500;
    static constexpr uint32_t closeMs = 1000;
    static constexpr uint32_t timeoutMs = 300000;
    Door raw = Door::Unknown;
    Door stable = Door::Unknown;
    Phase phase = Phase::Idle;
    uint32_t changedAt = 0;
    uint32_t startedAt = 0;

    void sample(bool closed, uint32_t now) {
        const Door reading = closed ? Door::Closed : Door::Open;
        if (reading != raw) {
            raw = reading;
            changedAt = now;
        }
        if (now - changedAt >= debounceMs) stable = raw;
    }

    bool canLock(uint32_t now) const {
        return raw == Door::Closed && stable == Door::Closed &&
               now - changedAt >= closeMs;
    }

    // Only a fresh, explicit unlock of a closed door starts an auto-lock cycle.
    bool begin(uint32_t now) {
        if (phase != Phase::Idle || !canLock(now)) return false;
        phase = Phase::WaitOpen;
        startedAt = now;
        return true;
    }

    void cancel() { phase = Phase::Idle; }

    Action tick(uint32_t now) {
        if (phase == Phase::Idle) return Action::None;
        if (now - startedAt >= timeoutMs) {
            cancel();
            return Action::Stop;
        }
        // Brief contact losses must not turn an unlock into an auto-lock cycle.
        if (phase == Phase::WaitOpen && stable == Door::Open && raw == Door::Open &&
            now - changedAt >= openMs) {
            phase = Phase::WaitClose;
        }
        if (phase == Phase::WaitClose && canLock(now)) {
            cancel();
            return Action::Lock;
        }
        return Action::None;
    }
};
