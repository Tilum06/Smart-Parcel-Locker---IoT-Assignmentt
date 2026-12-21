#include "central.h"
#include <ArduinoJson.h>
#include <algorithm>
#include <cstdio>

namespace central {
namespace {
std::string object(std::initializer_list<std::pair<const char*,std::string>> values) {
    StaticJsonDocument<768> d;
    for (const auto& p:values) d[p.first]=p.second;
    std::string text; serializeJson(d,text); return text;
}
bool digits(const std::string& s) {
    return !s.empty() && std::all_of(s.begin(),s.end(),[](char c){return c>='0'&&c<='9';});
}
std::string hello_payload() {
    return "{\"firmware\":\"2.1.0-central\",\"reconcile_required\":true,\"candidate_contract\":\"central-v1\"}";
}
bool door_value(const std::string& s) { return s=="OPEN"||s=="CLOSED"||s=="UNKNOWN"; }
}  // namespace
Central::Central(std::string boot):boot_(boot) {
    emit("HELLO",hello_payload());
}
void Central::diagnostic(const std::string& name,bool ok) { emit("DIAGNOSTIC",object({{"component",name},{"status",ok?"READY":"NOT_READY"}})); }
std::string Central::id() { return boot_+"-"+std::to_string(++sequence_); }
void Central::emit(const char* type,const std::string& payload,const std::string& request) {
    if (serial_.size()>=24) return;
    Message m; m.type=type; m.payload=payload; m.boot=boot_;
    m.request=request.empty()?id():request; m.sequence=++sequence_;
    m.transaction=transaction_; m.locker=locker_; serial_.push_back(m);
}
void Central::clear_input() { room_.clear(); phone_.clear(); pin_.clear(); size_.clear(); }
void Central::fail(const std::string& reason) {
    recovery_=recovery_ || !transaction_.empty() || (!request_.empty() &&
        (operation_=="DEPOSIT" || operation_=="PICKUP_VERIFY" || operation_=="DEPOSIT_CONFIRM" || operation_=="PICKUP_CONFIRM"));
    notice_=reason; screen_=Screen::Error; clear_input();
    radio_.erase(std::remove_if(radio_.begin(),radio_.end(),[](const Message& m) {
        return field(m,"action")!="GET_STATUS";
    }),radio_.end());
}
std::vector<Message> Central::take_serial() { std::vector<Message> result; result.swap(serial_); return result; }
std::vector<Message> Central::take_radio() { std::vector<Message> result; result.swap(radio_); return result; }
bool Central::take_display_test() { bool result=display_test_; display_test_=false; return result; }
void Central::submit(const char* operation,uint32_t now) {
    if (!gateway_online_) { fail("Backend offline"); return; }
    operation_=operation; request_=id(); request_at_=now;
    std::string payload;
    if (operation_=="DEPOSIT") payload=object({{"operation",operation_},{"room_code",room_},
        {"recipient_phone",phone_},{"parcel_size",size_}});
    else if (operation_=="PICKUP_VERIFY") payload=object({{"operation",operation_},
        {"room_code",room_},{"pickup_code",pin_}});
    else payload=object({{"operation",operation_}});
    emit("REQUEST",payload,request_);
    clear_input(); screen_=Screen::Waiting; notice_="Contacting backend...";
}
void Central::key(const KeyEvent& event,uint32_t now) {
    if (screen_==Screen::Diagnostics) {
        last_key_=std::string(1,event.key);
        last_event_=event.state==KeyState::Press?"PRESSED":event.state==KeyState::Release?"RELEASED":"HELD";
        if (event.state==KeyState::Press)
            for (unsigned i=0;i<16;++i) if (kKeys[i]==event.key) tested_|=uint16_t(1u<<i);
        emit("DIAGNOSTIC",object({{"key",last_key_},{"state",last_event_}}));
        if (event.key=='D' && event.state==KeyState::Hold) screen_=Screen::Home;
        if (event.key=='A' && event.state==KeyState::Press) display_test_=true;
        return;
    }
    if (event.state!=KeyState::Press) return;
    activity_at_=now;
    const char k=event.key;
    if (screen_==Screen::Home) {
        if (k=='A'||k=='B') {
            clear_input(); request_.clear(); flow_request_.clear();
            notice_.clear(); recovery_=false; pickup_=k=='B'; screen_=Screen::Room;
        } else if (k=='D') screen_=Screen::Diagnostics;
        return;
    }
    if ((screen_==Screen::Complete || (screen_==Screen::Error&&!recovery_)) && (k=='#'||k=='*')) {
        request_.clear(); screen_=Screen::Home; return;
    }
    if (screen_==Screen::Room || screen_==Screen::Phone || screen_==Screen::Pickup) {
        std::string& text=screen_==Screen::Room?room_:screen_==Screen::Phone?phone_:pin_;
        const size_t maximum=screen_==Screen::Room?20:screen_==Screen::Phone?15:6;
        if (k>='0'&&k<='9'&&text.size()<maximum) { text+=k; notice_.clear(); }
        if (k=='*') {
            notice_.clear();
            if (!text.empty()) text.pop_back();
            else screen_=screen_==Screen::Room?Screen::Home:Screen::Room;
        }
        if (k=='#') {
            if (screen_==Screen::Room && digits(text)) screen_=pickup_?Screen::Pickup:Screen::Phone;
            else if (screen_==Screen::Phone && text.size()>=8) screen_=Screen::Size;
            else if (screen_==Screen::Pickup && text.size()==6) submit("PICKUP_VERIFY",now);
            else notice_="Check input length";
        }
    } else if (screen_==Screen::Size) {
        if (k=='A'||k=='B'||k=='C') { size_=k=='A'?"S":k=='B'?"M":"L"; screen_=Screen::Review; }
        if (k=='*') screen_=Screen::Phone;
    } else if (screen_==Screen::Review) {
        if (k=='#') submit("DEPOSIT",now);
        if (k=='*') screen_=Screen::Size;
    } else if (screen_==Screen::Access && k=='#') {
        confirmed_=true; submit(pickup_?"PICKUP_CONFIRM":"DEPOSIT_CONFIRM",now);
        if (screen_==Screen::Waiting) screen_=Screen::Closing;
    }
}
void Central::poll(uint32_t now) {
    if (!radio_ready_ || uint32_t(now-poll_at_)<1500 || pending_.size()>=4 || radio_.size()>=8) return;
    for (const auto& p:pending_) if (field(p.message,"action")=="GET_STATUS") return;
    poll_at_=now;
    Message m; m.type="COMMAND"; m.source=1; m.target=2; m.boot=boot_; m.request=id();
    m.sequence=++sequence_; m.locker=(poll_locker_++%2)?"L02":"L01";
    m.payload=object({{"action","GET_STATUS"},{"central_boot_id",boot_}});
    pending_.push_back({m,now}); radio_.push_back(m);
}
void Central::tick(uint32_t now) {
    if (gateway_online_ && uint32_t(now-gateway_seen_)>5000) {
        gateway_online_=false;
        if (screen_==Screen::Waiting || screen_==Screen::Closing || !transaction_.empty()) fail("Backend disconnected");
    }
    if (node_online_ && uint32_t(now-node_seen_)>5000) {
        node_online_=false;
    }
    if (!gateway_online_ && uint32_t(now-hello_at_)>=2000) {
        hello_at_=now; emit("HELLO",hello_payload());
    }
    if (gateway_online_ && uint32_t(now-heartbeat_at_)>=1000) {
        heartbeat_at_=now; emit("HEARTBEAT",node_online_?"{\"node_online\":true}":"{\"node_online\":false}");
    }
    if ((screen_==Screen::Waiting || screen_==Screen::Closing) && uint32_t(now-request_at_)>12000) fail("Backend request timeout");
    if (screen_==Screen::Access && uint32_t(now-progress_at_)>120000) fail("Locker progress timeout");
    if ((screen_==Screen::Room || screen_==Screen::Phone || screen_==Screen::Size || screen_==Screen::Review ||
         screen_==Screen::Pickup) &&
        uint32_t(now-activity_at_)>60000) {
        clear_input(); screen_=Screen::Home;
    }
    for (size_t i=0;i<pending_.size();) {
        if (uint32_t(now-pending_[i].since)>3000) {
            const Message m=pending_[i].message;
            emit("ERROR",object({{"code","COMMAND_TIMEOUT"},{"action",field(m,"action")}}),m.request);
            if (field(m,"action")!="GET_STATUS") fail("Command timeout: check locker");
            pending_.erase(pending_.begin()+i);
        } else ++i;
    }
    poll(now);
}
void Central::gateway(const Message& m,uint32_t now) {
    if (m.source!=0 || m.target!=1 || m.boot!=boot_ || m.sequence<=gateway_sequence_) return;
    if (m.type=="HELLO_ACK") {
        if (!flag(m,"ready")) return;
        gateway_sequence_=m.sequence; gateway_seen_=now; gateway_online_=true; return;
    }
    if (!gateway_online_) return;
    if (m.type=="HEARTBEAT") {
        gateway_sequence_=m.sequence; gateway_seen_=now; return;
    }
    if (m.type=="ERROR" && !request_.empty() && m.request==request_ &&
        m.transaction==transaction_ && m.locker==locker_) {
        gateway_sequence_=m.sequence; gateway_seen_=now; fail("Backend request error"); return;
    }
    // Backend status is authoritative; correlation is mandatory even after a timeout.
    if (m.type=="STATUS" || m.type=="ERROR") {
        if (transaction_.empty() || m.transaction!=transaction_ || m.locker!=locker_ ||
            (m.request!=flow_request_ && m.request!=request_)) return;
        const auto status=field(m,"status");
        if (m.type=="ERROR" || status=="ERROR") {
            gateway_sequence_=m.sequence; gateway_seen_=now; fail("Backend transaction error"); return;
        }
        if (status!="UNLOCKING" && status!="UNLOCK_APPLIED" && status!="DOOR_OPEN" &&
            status!="DOOR_CLOSED" && status!="LOCKING" && status!="COMPLETED") return;
        gateway_sequence_=m.sequence; gateway_seen_=now; progress_at_=now;
        if (status=="COMPLETED") {
            request_.clear(); transaction_.clear(); locker_.clear(); recovery_=false;
            screen_=Screen::Complete; return;
        }
        if (screen_==Screen::Error) return; // Recovery needs a terminal backend outcome.
        if (status=="UNLOCKING") notice_="Opening locker...";
        if (status=="UNLOCK_APPLIED") { unlocked_=true; notice_=pickup_?"Take your parcel":"Place your parcel"; }
        if (status=="DOOR_OPEN") { opened_=true; door_="OPEN"; notice_="Close door when done"; door_at_=now; }
        if (status=="DOOR_CLOSED") { door_="CLOSED"; notice_="Press # when finished"; door_at_=now; }
        if (status=="LOCKING") notice_="Securing locker...";
        return;
    }
    if (m.type=="RESPONSE") {
        if (request_.empty() || m.request!=request_ ||
            (screen_!=Screen::Waiting && screen_!=Screen::Closing && screen_!=Screen::Error)) return;
        const std::string status=field(m,"status");
        if (!transaction_.empty() && (m.transaction!=transaction_ || m.locker!=locker_)) return;
        if (status=="REJECTED") {
            gateway_sequence_=m.sequence; gateway_seen_=now;
            // Only a definitive rejection before allocation releases the kiosk session.
            if (transaction_.empty()) { recovery_=false; request_.clear(); }
            const auto code=field(m,"code");
            fail(code=="EXPIRED_CODE"?"TOTP expired":code=="INVALID_CODE"?"Invalid room or TOTP":
                code=="PICKUP_SELECTION_UNSUPPORTED" || code=="NOT_SUPPORTED"?"App-selected pickup not supported":"Request rejected"); return;
        }
        if (status=="COMPLETED") {
            if (transaction_.empty()) return;
            gateway_sequence_=m.sequence; gateway_seen_=now; request_.clear();
            transaction_.clear(); locker_.clear(); recovery_=false; screen_=Screen::Complete; return;
        }
        if (status=="PARCELS" && operation_=="PICKUP_VERIFY") {
            gateway_sequence_=m.sequence; gateway_seen_=now; request_.clear(); recovery_=false;
            fail("App-selected pickup not supported"); return;
        }
        if ((status!="ALLOCATED" || operation_!="DEPOSIT") &&
            (status!="AUTHORIZED" || operation_!="PICKUP_VERIFY")) return;
        if (!transaction_.empty() || m.transaction.empty() || !valid_locker(m.locker)) return;
        if (pickup_ && !flag(m,"app_selected")) {
            gateway_sequence_=m.sequence; gateway_seen_=now;
            fail("App selection not confirmed"); return;
        }
        gateway_sequence_=m.sequence; gateway_seen_=now; progress_at_=now;
        transaction_=m.transaction; locker_=m.locker; flow_request_=request_; request_.clear(); recovery_=false;
        unlocked_=opened_=locked_=confirmed_=false; door_="UNKNOWN";
        screen_=Screen::Access; notice_="Waiting for locker to open"; return;
    }
    if (m.type!="COMMAND") return;
    const std::string action=field(m,"action");
    if (!command_action(action) || !valid_locker(m.locker)) return;
    gateway_sequence_=m.sequence; gateway_seen_=now;
    for (const auto& c:ledger_) if (c.id==m.request) {
        emit("ERROR",object({{"code","DUPLICATE_COMMAND"}}),m.request); return;
    }
    if (ledger_.size()>=64 || pending_.size()>=4 || radio_.size()>=8) {
        emit("ERROR",object({{"code","COMMAND_CAPACITY"}}),m.request); return;
    }
    if (!radio_ready_ || !node_online_ || uint32_t(now-node_seen_)>5000 || field(m,"node_boot_id")!=node_boot_) {
        emit("ERROR",object({{"code","NODE_UNAVAILABLE"}}),m.request); return;
    }
    const bool admin=field(m,"control_mode")=="ADMIN";
    if (admin) {
        // Maintenance commands are authorized/audited by the trusted PC Backend.
        // Never mix them with a kiosk flow, including partially entered input.
        if (screen_!=Screen::Home || !transaction_.empty() || !m.transaction.empty()) {
            emit("ERROR",object({{"code","KIOSK_BUSY"},{"action",action}}),m.request); return;
        }
        for (const auto& p:pending_) if (field(p.message,"action")!="GET_STATUS") {
            emit("ERROR",object({{"code","COMMAND_PENDING"},{"action",action}}),m.request); return;
        }
    } else if (action!="GET_STATUS") {
        if (screen_!=Screen::Access && screen_!=Screen::Closing) return;
        if (m.transaction!=transaction_ || m.locker!=locker_ || transaction_.empty()) return;
        for (const auto& c:ledger_) if (c.transaction==transaction_ && c.action==action) return;
        if (action=="UNLOCK" && (confirmed_ || unlocked_)) return;
        if (action=="LOCK" && (!confirmed_ || !opened_ || door_!="CLOSED" || uint32_t(now-door_at_)>5000)) return;
    }
    Message command=m; command.source=1; command.target=2; command.boot=boot_; command.sequence=++sequence_;
    command.payload=object({{"action",action},{"central_boot_id",boot_},{"node_boot_id",node_boot_}});
    if (action!="GET_STATUS") {
        if (!node_timing_valid_ || uint32_t(now-node_timing_at_)>5000) {
            emit("ERROR",object({{"code","NODE_STATUS_REQUIRED"},{"action",action}}),m.request); return;
        }
        command.payload=object({{"action",action},{"central_boot_id",boot_},{"node_boot_id",node_boot_},
            {"deadline_ms",std::to_string(uint32_t(node_uptime_+uint32_t(now-node_timing_at_)+2000))}});
    }
    ledger_.push_back({m.request,m.transaction,m.locker,action});
    pending_.push_back({command,now}); radio_.push_back(command);
}
void Central::node(const Message& m,uint32_t now) {
    if (m.source!=2 || m.target!=1 || !valid_locker(m.locker) || m.boot.empty() ||
        field(m,"central_boot_id")!=boot_) return;
    auto pending=std::find_if(pending_.begin(),pending_.end(),[&](const Pending& p){
        return p.message.request==m.request && p.message.transaction==m.transaction && p.message.locker==m.locker;
    });
    const bool status=m.type=="STATUS" && pending!=pending_.end() && field(pending->message,"action")=="GET_STATUS";
    if (m.type=="STATUS" && (!status || !door_value(field(m,"door")))) return;
    if (node_boot_!=m.boot) {
        if (!status) return;
        if (!node_boot_.empty() && !transaction_.empty()) fail("Node restarted: recovery needed");
        node_boot_=m.boot; node_sequence_=0; node_timing_valid_=false;
    }
    if (m.sequence<=node_sequence_) return;
    if (m.type=="ACK" || m.type=="COMMAND_RESULT" || m.type=="ERROR") {
        if (pending==pending_.end()) {
            bool correlated=false;
            for (const auto& c:ledger_) if (c.id==m.request && c.transaction==m.transaction &&
                c.locker==m.locker && c.action==field(m,"action")) correlated=true;
            if (m.type!="ERROR" || !correlated) return;
            if (!m.transaction.empty() && m.transaction==transaction_ && m.locker==locker_) fail("Locker command error");
        } else {
        if (field(m,"action")!=field(pending->message,"action")) return;
        if (m.type=="ACK" && field(m,"status")!="RECEIVED") return;
        if (m.type=="COMMAND_RESULT") {
            const auto action=field(m,"action"), result=field(m,"result");
            if ((action=="UNLOCK" && result!="UNLOCK_APPLIED") || (action=="LOCK" && result!="LOCK_APPLIED") || action=="GET_STATUS") return;
            if (action=="LOCK" && field(m,"door")!="CLOSED") return;
            if (m.transaction==transaction_ && m.locker==locker_) {
                if (action=="UNLOCK") { unlocked_=true; notice_=pickup_?"Take parcel, then close door":"Place parcel, then close door"; }
                else locked_=true;
            }
            pending_.erase(pending);
        } else if (m.type=="ERROR") { pending_.erase(pending); fail("Locker command error"); }
        }
        // ACK intentionally leaves the command pending and never marks unlocked.
    } else if (m.type=="DOOR_EVENT") {
        const bool maintenance=m.transaction.empty();
        if (!door_value(field(m,"door"))) return;
        if (!maintenance && (!unlocked_ || m.transaction!=transaction_ || m.locker!=locker_)) return;
        bool correlated=false;
        for (const auto& c:ledger_) if (c.id==m.request && c.transaction==m.transaction && c.locker==m.locker) correlated=true;
        if (!correlated) return;
        const auto door=field(m,"door");
        if (!maintenance) {
            if (confirmed_ && door!="CLOSED") { fail("Door reopened: recovery needed"); locked_=false; }
            door_=door; door_at_=now;
            if (door=="OPEN") opened_=true;
        }
    } else if (status) {
        StaticJsonDocument<384> snapshot;
        if (!deserializeJson(snapshot,m.payload) && snapshot["uptime_ms"].is<uint32_t>()) {
            node_uptime_=snapshot["uptime_ms"].as<uint32_t>(); node_timing_at_=now; node_timing_valid_=true;
        }
        pending_.erase(pending);
        if (m.transaction==transaction_ && m.locker==locker_ && !transaction_.empty()) {
            const auto door=field(m,"door");
            if (confirmed_ && door!="CLOSED") { fail("Door changed: recovery needed"); locked_=false; }
            door_=door; door_at_=now; // Snapshot never invents an OPEN->CLOSED cycle.
        }
    } else return;
    node_sequence_=m.sequence; node_seen_=now; node_online_=true;
    Message copy=m; copy.target=0;
    if (serial_.size()<24) serial_.push_back(copy);
}
void Central::transport_failed(const Message& m) {
    emit("ERROR",object({{"code","RADIO_SEND_FAILED"},{"action",field(m,"action")}}),m.request);
    pending_.erase(std::remove_if(pending_.begin(),pending_.end(),[&](const Pending& p){return p.message.request==m.request;}),pending_.end());
    if (field(m,"action")!="GET_STATUS") fail("Radio send failed: no retry");
}
View Central::view() const {
    View v; v.gateway=gateway_online_; v.node=node_online_;
    v.footer="* Delete / Back    # Next";
    switch(screen_) {
    case Screen::Home: v.title="PARCEL LOCKER"; v.lines={"Welcome","","A = Deposit","B = Pickup","","",""}; v.footer="Choose A or B"; break;
    case Screen::Room: v.title=pickup_?"PICKUP ROOM":"DEPOSIT ROOM"; v.lines={"Enter Room Code","",room_,"",notice_,"",""}; v.input_line=2; break;
    case Screen::Phone: v.title="RECIPIENT PHONE"; v.lines={"Recipient phone (8-15 digits)","",phone_,"",notice_,"",""}; v.input_line=2; break;
    case Screen::Size: v.title="PARCEL SIZE"; v.lines={"A  Small (S)","B  Medium (M)","C  Large (L)","","Choose parcel size","",""}; v.footer="A / B / C Select    * Back"; break;
    case Screen::Review: v.title="CONFIRM DEPOSIT"; v.lines={"Room: "+room_,"Phone: "+phone_,"Size: "+size_,"","Check these details","",""}; v.footer="# Confirm    * Back"; break;
    case Screen::Pickup: v.title="PICKUP TOTP"; v.lines={"Enter 6-digit TOTP","From your Resident App",std::string(pin_.size(),'*'),"",notice_,"",""}; v.input_line=2; break;
    case Screen::Waiting: v.title="PLEASE WAIT"; v.tone=ViewTone::Loading; v.lines={"Sending request...","","This may take a moment","","","",""}; v.footer="Please wait"; break;
    case Screen::Access: v.title=pickup_?"PICK UP PARCEL":"DEPOSIT PARCEL"; v.lines={"Locker: "+locker_,notice_,"Door: "+door_,"",pickup_?"Take the selected parcel":"Place parcel inside","Close door when finished","Press # when finished"}; v.footer="Follow locker instructions"; break;
    case Screen::Closing: v.title="FINALIZING"; v.tone=ViewTone::Loading; v.lines={"Locker: "+locker_,"Securing your locker...","","Please keep the door closed","","",""}; v.footer="Please wait"; break;
    case Screen::Complete: v.title="SUCCESS"; v.tone=ViewTone::Success; v.lines={pickup_?"Parcel collected":"Parcel deposited","","Thank you!","","","",""}; v.footer="# / * Return home"; break;
    case Screen::Error: { v.title="PLEASE CHECK"; v.tone=ViewTone::Error;
        std::string message=notice_;
        if (message=="App selection not confirmed" || message=="App-selected pickup not supported") message="App pickup is not available";
        else if (message=="Backend offline" || message=="Backend disconnected") message="Service unavailable";
        else if (message=="Backend request timeout" || message=="Locker progress timeout") message="Taking too long";
        else if (message=="Backend request error" || message=="Backend transaction error") message="Unable to complete request";
        v.lines={message,"",recovery_?"Please ask for help":"Check details and try again",recovery_?"Do not start again":"","","",""}; v.footer=recovery_?"Please contact staff":"# / * Return home"; break; }
    case Screen::Diagnostics: {
        v.title="HARDWARE TEST"; unsigned count=0; for(unsigned i=0;i<16;++i) if(tested_&(1u<<i)) ++count;
        v.lines={"Key: "+last_key_+"  "+last_event_,"Keys observed: "+std::to_string(count)+"/16","123A  456B  789C  *0#D","A  Start color test","Hold D to return home","Hold: 800ms; debounce: 25ms","No ghost/multi-key input"};
        v.footer="Press each key, hold, then release"; break;
    }
    }
    return v;
}
}  // namespace central
