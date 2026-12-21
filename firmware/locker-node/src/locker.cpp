#include "locker.h"
#include <algorithm>
#include <cstdlib>
namespace locker {
namespace {
const char* doorName(Door d) { return d==Door::Closed?"CLOSED":d==Door::Open?"OPEN":"UNKNOWN"; }
std::string pair(const char* key,const std::string& value) { return std::string("\"")+key+"\":\""+value+"\""; }
}
void Node::reply(const central::Message& m,const char* type,const std::string& fields) {
    if(out_.size()>=16) return;
    central::Message r=m; r.source=2;r.target=1;r.boot=boot_;r.sequence=++sequence_;r.type=type;
    r.payload="{"+pair("central_boot_id",m.boot)+","+fields+",\"uptime_ms\":"+std::to_string(clock_)+"}";
    out_.push_back(r);
}
std::vector<central::Message> Node::take() { std::vector<central::Message> out;out.swap(out_);return out; }
void Node::stop(unsigned i,const char* reason) {
    auto& s=slots_[i];drive_(i,0);s.duty=0;s.door.cancel();s.awaiting_lock=false;s.lock_pending=false;
    if(!s.context.request.empty()) reply(s.context,"ERROR",pair("action",central::field(s.context,"action"))+","+pair("code",reason));
}
void Node::sample(unsigned i,bool closed,uint32_t now) {
    if(i>=slots_.size()) return;
    clock_=now;
    auto& s=slots_[i];const auto before=s.door.stable;s.door.sample(closed,now);
    if(s.duty==kLockDuty && s.door.raw!=Door::Closed) stop(i,"CONTACT_LOST");
    if(s.door.stable!=before && !s.context.request.empty())
        reply(s.context,"DOOR_EVENT",pair("door",doorName(s.door.stable)));
    if(s.door.phase==Phase::WaitOpen && s.door.stable==Door::Open && s.door.raw==Door::Open && now-s.door.changedAt>=DoorCycle::openMs) s.opened=true;
    const auto action=s.door.tick(now);
    if(action==Action::Stop) stop(i,"CYCLE_TIMEOUT");
    // Preserve debounce/open/close timings; final lock needs a Gateway command.
    if(action==Action::Lock) s.awaiting_lock=true;
    if(s.awaiting_lock && now-s.door.startedAt>=DoorCycle::timeoutMs) stop(i,"CYCLE_TIMEOUT");
    // Allow the existing lock PWM to settle; contact loss cuts PWM before result.
    if(s.lock_pending && now-s.lock_at>=500 && s.door.canLock(now)) {
        s.lock_pending=false;
        const auto action=central::field(s.context,"action");
        reply(s.context,"COMMAND_RESULT",pair("action",action)+","+pair("result",action+"_APPLIED")+","+pair("door","CLOSED"));
    }
}
void Node::command(const central::Message& m,uint32_t now) {
    clock_=now;
    using namespace central;
    if(m.source!=1 || m.target!=2 || m.type!="COMMAND" || !valid_locker(m.locker) ||
       m.boot.empty() || field(m,"central_boot_id")!=m.boot || !m.sequence) return;
    const auto action=field(m,"action");
    if(!command_action(action)) return;
    const bool read=action=="GET_STATUS" || action=="PING";
    // Bind only on a read-only challenge. Reset both boards after Central reboot.
    if(central_boot_.empty() && read) central_boot_=m.boot;
    if(m.boot!=central_boot_ || m.sequence<=central_sequence_) return;
    central_sequence_=m.sequence;
    const unsigned i=m.locker=="L01"?0:1;auto& s=slots_[i];
    if(read) {
        reply(m,"ACK",pair("action",action)+","+pair("status","RECEIVED"));
        reply(m,"STATUS",pair("door",doorName(s.door.stable))+","+pair("servo",s.duty==kLockDuty?"LOCK":s.duty==kUnlockDuty?"UNLOCK":"OFF")+
              ",\"ready\":"+(ready_?"true":"false")+",\"closed_ms\":"+(s.door.canLock(now)?"1000":"0"));
        return;
    }
    auto error=[&](const char* code) { reply(m,"ERROR",pair("action",action)+","+pair("code",code)); };
    // Empty transaction identifies Backend-authorized maintenance through Central.
    // Local recovery retains its own transaction and cannot use this exception.
    const bool maintenance=m.transaction.empty();
    if(field(m,"node_boot_id")!=boot_ || (maintenance && action=="RECOVER_LOCK")) return error("BOOT_OR_TRANSACTION");
    const auto deadline=field(m,"deadline_ms");
    if(deadline.empty() || deadline.size()>10 || !std::all_of(deadline.begin(),deadline.end(),[](char c){return c>='0'&&c<='9';})) return error("INVALID_DEADLINE");
    const auto expiry=strtoull(deadline.c_str(),nullptr,10);
    const uint32_t remaining=uint32_t(expiry)-now;
    if(expiry>0xffffffffULL || int32_t(remaining)<0 || remaining>3000) return error("COMMAND_EXPIRED");
    if(!ready_) return error("NOT_READY");
    if(std::find(ledger_.begin(),ledger_.end(),m.request)!=ledger_.end()) return error("DUPLICATE_COMMAND");
    if(ledger_.size()>=64) return error("COMMAND_CAPACITY");
    const auto intent=(maintenance?m.request:m.transaction)+":"+m.locker+":"+action;
    const bool recovery=action=="RECOVER_LOCK";
    if(!recovery && std::find(actions_.begin(),actions_.end(),intent)!=actions_.end()) return error("DUPLICATE_INTENT");
    if(!recovery) actions_.push_back(intent);
    ledger_.push_back(m.request); // Failed/uncertain commands cannot be replayed.
    if(!s.door.canLock(now)) return error("NEED_CLOSED_1S");
    if(recovery) {
        // Close-only recovery never invents a door cycle or ordinary completion.
        s.door.cancel();s.awaiting_lock=false;s.lock_pending=false;
    } else if(action=="UNLOCK") {
        if(s.awaiting_lock || s.lock_pending || s.door.phase!=Phase::Idle) return error("CYCLE_ACTIVE");
        if(!s.door.begin(now)) return error("CYCLE_ACTIVE");
    } else if(!s.awaiting_lock || !s.opened || s.context.transaction!=m.transaction) return error("NEED_DOOR_CYCLE");
    reply(m,"ACK",pair("action",action)+","+pair("status","RECEIVED"));
    const uint16_t duty=action=="UNLOCK"?kUnlockDuty:kLockDuty;
    if(!drive_(i,duty)) { stop(i,"PWM_FAILED");return error("PWM_FAILED"); }
    s.duty=duty;s.context=m;
    if(action=="UNLOCK") s.opened=false;
    else {s.awaiting_lock=false;s.door.cancel();s.lock_pending=true;s.lock_at=now;return;}
    reply(m,"COMMAND_RESULT",pair("action",action)+","+pair("result",action=="UNLOCK"?"UNLOCK_APPLIED":"LOCK_APPLIED")+","+pair("door",doorName(s.door.stable)));
}
}
