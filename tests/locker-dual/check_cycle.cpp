// Host-only checks. PlatformIO builds only src/ for the physical board.
#include "include/door_cycle.h"
#include <assert.h>
#include <stdio.h>

static DoorCycle closedDoor(uint32_t start) {
    DoorCycle d;
    assert(!d.begin(start));
    d.sample(true, start);
    d.sample(true, start + 40);
    assert(d.stable == Door::Closed && !d.canLock(start + 999));
    assert(d.canLock(start + 1000));
    assert(d.tick(start + 1000) == Action::None);
    return d;
}

static void checkCycle(uint32_t start) {
    DoorCycle a = closedDoor(start), b = closedDoor(start);
    assert(a.begin(start + 1000));
    assert(!a.begin(start + 1050));
    assert(a.tick(start + 3000) == Action::None);
    a.sample(false, start + 3100);
    assert(!a.canLock(start + 3100));
    a.sample(false, start + 3139);
    a.sample(true, start + 3140);
    assert(a.tick(start + 4300) == Action::None && a.phase == Phase::WaitOpen);
    a.sample(false, start + 4400);
    a.sample(false, start + 4440);
    assert(a.tick(start + 4899) == Action::None && a.phase == Phase::WaitOpen);
    a.sample(true, start + 4899);
    a.sample(true, start + 4940);
    assert(a.tick(start + 6000) == Action::None && a.phase == Phase::WaitOpen);
    a.sample(false, start + 6100);
    a.sample(false, start + 6140);
    assert(a.tick(start + 6600) == Action::None && a.phase == Phase::WaitClose);
    assert(!a.canLock(start + 6600));
    a.sample(true, start + 6700);
    a.sample(true, start + 6740);
    assert(a.tick(start + 7699) == Action::None);
    // Last-moment reopening, even shorter than debounce, restarts close time.
    a.sample(false, start + 7700);
    assert(a.tick(start + 7700) == Action::None);
    a.sample(true, start + 7710);
    assert(a.tick(start + 8709) == Action::None);
    assert(a.tick(start + 8710) == Action::Lock);
    assert(a.tick(start + 9000) == Action::None);
    assert(b.phase == Phase::Idle && b.tick(start + 9000) == Action::None);
}

int main() {
    checkCycle(0);
    checkCycle(UINT32_MAX - 5000);
    auto d = closedDoor(0);
    assert(d.begin(1000));
    assert(d.tick(61000) == Action::Stop);
    assert(d.begin(62000));
    d.sample(false, 62100);
    d.sample(false, 62200);
    assert(d.tick(62600) == Action::None && d.phase == Phase::WaitClose);
    assert(d.tick(122000) == Action::Stop);
    assert(!d.begin(122000));
    d.sample(true, 123000);
    d.sample(true, 123100);
    assert(d.tick(124000) == Action::None);
    assert(d.begin(125000));
    d.cancel();
    assert(d.tick(126000) == Action::None && d.phase == Phase::Idle);
    puts("PASS door guards, independent cycle, debounce, timeout, stop, rollover");
}
