#pragma once
#include <cstdint>
#include <vector>
namespace central {
constexpr char kKeys[] = "123A456B789C*0#D";
enum class KeyState { Press, Release, Hold };
struct KeyEvent { char key; KeyState state; };
class KeyFilter {
 public:
    std::vector<KeyEvent> update(uint16_t mask, uint32_t now) {
        std::vector<KeyEvent> events;
        if (mask && (mask & (mask-1))) blocked_=true;
        if (!mask) blocked_=false;
        int next=-1;
        if (!blocked_) for (int i=0;i<16;++i) if (mask & (1u<<i)) next=i;
        if (next!=candidate_) { candidate_=next; changed_=now; }
        if (candidate_!=stable_ && uint32_t(now-changed_)>=25) {
            if (stable_>=0) events.push_back({kKeys[stable_],KeyState::Release});
            stable_=candidate_; held_=false; pressed_=now;
            if (stable_>=0) events.push_back({kKeys[stable_],KeyState::Press});
        }
        if (stable_>=0 && !held_ && uint32_t(now-pressed_)>=800) {
            held_=true; events.push_back({kKeys[stable_],KeyState::Hold});
        }
        return events;
    }
 private:
    int candidate_=-1,stable_=-1;
    uint32_t changed_=0,pressed_=0;
    bool held_=false,blocked_=false;
};
}  // namespace central
