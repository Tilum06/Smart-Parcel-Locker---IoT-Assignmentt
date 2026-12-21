#pragma once
#include "protocol.h"
#include "keypad_logic.h"
#include <array>
#include <vector>
namespace central {
enum class Screen { Home, Room, Phone, Size, Review, Pickup, Waiting,
                    Access, Closing, Complete, Error, Diagnostics, Debug };
enum class ViewTone { Normal, Loading, Success, Error };
struct View {
    std::string title;
    std::array<std::string,7> lines{};
    std::string footer;
    bool gateway=false,node=false;
    int8_t input_line=-1;
    ViewTone tone=ViewTone::Normal;
};
class Central {
 public:
    explicit Central(std::string boot);
    void tick(uint32_t now);
    void key(const KeyEvent& event,uint32_t now);
    void gateway(const Message& message,uint32_t now);
    void node(const Message& message,uint32_t now);
    void radio_ready(bool ready) { radio_ready_=ready; }
    void transport_failed(const Message& message);
    std::vector<Message> take_serial();
    std::vector<Message> take_radio();
    View view() const;
    void diagnostic(const std::string& name,bool ok);
    bool take_display_test();
    const std::string& boot_id() const { return boot_; }
    Screen screen() const { return screen_; }
    bool gateway_online() const { return gateway_online_; }
    bool node_online() const { return node_online_; }
 private:
    struct Pending { Message message; uint32_t since; };
    struct Command { std::string id,transaction,locker,action; };
    std::string boot_,node_boot_,room_,phone_,size_,pin_,request_,transaction_,locker_;
    std::string operation_,flow_request_;
    bool recovery_=false;
    uint32_t activity_at_=0,progress_at_=0;
    std::string door_="UNKNOWN",notice_,last_key_="None",last_event_="None";
    Screen screen_=Screen::Home;
    bool gateway_online_=false,node_online_=false,radio_ready_=false;
    bool pickup_=false,opened_=false,unlocked_=false,locked_=false,confirmed_=false;
    bool display_test_=false;
    uint16_t tested_=0;
    uint32_t sequence_=0,gateway_sequence_=0,node_sequence_=0;
    uint32_t gateway_seen_=0,node_seen_=0,hello_at_=0,heartbeat_at_=0,poll_at_=0,request_at_=0,door_at_=0;
    uint32_t node_uptime_=0,node_timing_at_=0;
    bool node_timing_valid_=false;
    unsigned poll_locker_=0;
    std::vector<Message> serial_,radio_;
    std::vector<Pending> pending_;
    std::vector<Command> ledger_;
    struct DebugSlot {
        std::string door="UNKNOWN",servo="UNKNOWN",transaction,unlock_request,lock_request;
        uint32_t seen=0,uptime=0,closed_ms=0;
        bool ready=false,valid=false,active=false,opened=false,busy=false;
    };
    std::array<DebugSlot,2> debug_{};
    unsigned debug_locker_=0;
    std::string debug_notice_="Waiting for Node status";
    std::string relock_request_,relock_transaction_,relock_locker_,relock_notice_;
    bool relock_busy_=false;
    void relock(uint32_t now);
    void debug_command(bool unlock,uint32_t now);
    std::string id();
    void emit(const char* type,const std::string& payload,const std::string& request="");
    void fail(const std::string& reason);
    void submit(const char* operation,uint32_t now);
    void poll(uint32_t now);
    void clear_input();
};
}  // namespace central
