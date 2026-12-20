#pragma once
#include "protocol.h"
#include "door_cycle.h"
#include <array>
#include <functional>

namespace locker {
constexpr uint16_t kLockDuty=800, kUnlockDuty=1619;
struct Slot {
    DoorCycle door;
    uint16_t duty=0;
    bool opened=false, awaiting_lock=false;
    bool lock_pending=false;
    uint32_t lock_at=0;
    central::Message context;
};
class Node {
 public:
    using Drive=std::function<bool(unsigned,uint16_t)>;
    Node(std::string boot, Drive drive, bool ready=true):boot_(boot),drive_(drive),ready_(ready) {}
    void sample(unsigned index,bool closed,uint32_t now);
    void command(const central::Message& m,uint32_t now);
    std::vector<central::Message> take();
    const Slot& slot(unsigned i) const { return slots_[i]; }
 private:
    std::string boot_,central_boot_;
    uint32_t sequence_=0,central_sequence_=0;
    uint32_t clock_=0;
    std::array<Slot,2> slots_{};
    std::vector<std::string> ledger_, actions_;
    std::vector<central::Message> out_;
    Drive drive_;
    bool ready_=false;
    void reply(const central::Message& m,const char* type,const std::string& fields);
    void stop(unsigned i,const char* reason);
};
}
