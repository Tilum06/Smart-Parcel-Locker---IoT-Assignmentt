#include "protocol.h"
#include <ArduinoJson.h>
#include <cstring>

namespace central {
namespace {
const char* const types[] = {"HELLO", "HELLO_ACK", "HEARTBEAT", "REQUEST",
    "RESPONSE", "COMMAND", "ACK", "COMMAND_RESULT", "DOOR_EVENT", "STATUS",
    "ERROR", "DIAGNOSTIC"};
int type_number(const std::string& s) {
    for (int i = 0; i < 12; ++i) if (s == types[i]) return i;
    return -1;
}
std::string string_value(JsonVariantConst value) {
    if (!value.is<const char*>()) return {};
    JsonString s = value.as<JsonString>();
    return std::string(s.c_str(), s.size());
}
bool identifier(const std::string& s, size_t max, bool empty = false) {
    if (s.empty()) return empty;
    if (s.size() > max) return false;
    for (char c : s) if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
        (c >= '0' && c <= '9') || c == '-' || c == '_')) return false;
    return true;
}
bool one_object(const std::string& s) {
    bool quoted = false, escaped = false, started = false, finished = false;
    int depth = 0;
    for (unsigned char c : s) {
        if (!c) return false;
        if (finished) { if (c != ' ' && c != '\t' && c != '\r') return false; continue; }
        if (quoted) {
            if (escaped) escaped = false;
            else if (c == '\\') escaped = true;
            else if (c == '"') quoted = false;
            else if (c < 32) return false;
        } else {
            if (!started && c != ' ' && c != '\t' && c != '\r') {
                if (c != '{') return false;
                started = true;
            }
            if (c == '"') quoted = true;
            else if (c == '{' || c == '[') ++depth;
            else if (c == '}' || c == ']') { if (--depth == 0) finished = true; }
        }
    }
    return started && finished && !quoted && depth == 0;
}
}  // namespace
bool valid_utf8(const std::string& s) {
    for (size_t i = 0; i < s.size();) {
        const uint8_t c = static_cast<uint8_t>(s[i++]);
        if (c < 0x80) { if (!c) return false; continue; }
        unsigned count; uint32_t value, minimum;
        if (c >= 0xc2 && c <= 0xdf) { count=1; value=c&31; minimum=0x80; }
        else if (c >= 0xe0 && c <= 0xef) { count=2; value=c&15; minimum=0x800; }
        else if (c >= 0xf0 && c <= 0xf4) { count=3; value=c&7; minimum=0x10000; }
        else return false;
        if (i + count > s.size()) return false;
        while (count--) { uint8_t b=static_cast<uint8_t>(s[i++]); if ((b&0xc0)!=0x80) return false; value=(value<<6)|(b&63); }
        if (value < minimum || value > 0x10ffff || (value >= 0xd800 && value <= 0xdfff)) return false;
    }
    return true;
}
bool valid_locker(const std::string& s) { return s == "L01" || s == "L02"; }
bool command_action(const std::string& s) { return s=="UNLOCK" || s=="LOCK" || s=="RECOVER_LOCK" || s=="GET_STATUS" || s=="PING"; }
bool decode_json(const std::string& line, Message& out) {
    if (line.empty() || line.size()>kMaxLine || !valid_utf8(line) || !one_object(line)) return false;
    StaticJsonDocument<2048> d;
    if (deserializeJson(d, line) || !d.is<JsonObject>()) return false;
    if (!d["protocol_version"].is<unsigned>() || d["protocol_version"].as<unsigned>() != 1 ||
        !d["source_node_id"].is<unsigned>() || !d["target_node_id"].is<unsigned>() ||
        !d["sequence"].is<uint32_t>() || !d["sequence"].as<uint32_t>() ||
        !d["payload"].is<JsonObject>()) return false;
    if (d.as<JsonObject>().size()!=10) return false;
    // Reject duplicate envelope/payload keys, including escaped spellings.
    unsigned top_members=0,payload_members=0; int depth=0;
    bool quoted=false,escaped=false;
    for(char c:line) {
        if(quoted) { if(escaped) escaped=false; else if(c=='\\') escaped=true; else if(c=='"') quoted=false; }
        else if(c=='"') quoted=true;
        else if(c=='{' || c=='[') ++depth;
        else if(c=='}' || c==']') --depth;
        else if(c==':') { if(depth==1) ++top_members; if(depth==2) ++payload_members; }
    }
    if(top_members!=10 || payload_members!=d["payload"].as<JsonObject>().size()) return false;
    for(JsonPair pair:d["payload"].as<JsonObject>())
        if(!pair.value().is<const char*>() && !pair.value().is<bool>() && !pair.value().is<uint32_t>()) return false;
    Message m;
    const unsigned src=d["source_node_id"], dst=d["target_node_id"];
    if (src>2 || dst>2 || src==dst) return false;
    m.source=static_cast<uint8_t>(src); m.target=static_cast<uint8_t>(dst);
    m.sequence=d["sequence"]; m.type=string_value(d["message_type"]);
    m.request=string_value(d["request_id"]); m.transaction=string_value(d["transaction_id"]);
    m.locker=string_value(d["locker_id"]); m.boot=string_value(d["boot_id"]);
    if (!d["transaction_id"].is<const char*>() || !d["locker_id"].is<const char*>() ||
        type_number(m.type)<0 || !identifier(m.request,36) || !identifier(m.boot,16) ||
        !identifier(m.transaction,36,true) || (!m.locker.empty() && !valid_locker(m.locker))) return false;
    m.payload.clear();
    serializeJson(d["payload"],m.payload);
    if (m.payload.size()>384) return false;
    out=m; return true;
}
std::string encode_json(const Message& m) {
    StaticJsonDocument<2048> d; StaticJsonDocument<768> payload;
    if (deserializeJson(payload,m.payload) || !payload.is<JsonObject>()) return {};
    d["protocol_version"]=1; d["message_type"]=m.type;
    d["source_node_id"]=m.source; d["target_node_id"]=m.target;
    d["request_id"]=m.request; d["transaction_id"]=m.transaction;
    d["locker_id"]=m.locker; d["boot_id"]=m.boot; d["sequence"]=m.sequence;
    d["payload"]=payload.as<JsonObject>();
    std::string out; serializeJson(d,out);
    if (d.overflowed() || out.size()>kMaxLine) return {};
    return out;
}
std::string field(const Message& m,const char* key) {
    StaticJsonDocument<768> d;
    if (deserializeJson(d,m.payload)) return {};
    return string_value(d[key]);
}
bool flag(const Message& m,const char* key) {
    StaticJsonDocument<768> d;
    if (deserializeJson(d,m.payload)) return false;
    return d[key].is<bool>() && d[key].as<bool>();
}
bool encode_radio(const Message& m,std::vector<uint8_t>& wire) {
    if (m.payload.size()>kMaxRadioPayload || type_number(m.type)<0 || !m.sequence) return false;
    Message check;
    if (!decode_json(encode_json(m),check)) return false;
    wire={'S','P','L',1,m.source,m.target,static_cast<uint8_t>(type_number(m.type))};
    for (int i=0;i<4;++i) wire.push_back(static_cast<uint8_t>(m.sequence>>(8*i)));
    for (const auto* s : {&m.request,&m.transaction,&m.locker,&m.boot,&m.payload}) {
        wire.push_back(static_cast<uint8_t>(s->size()));
        wire.insert(wire.end(),s->begin(),s->end());
    }
    return wire.size()<=250;
}
bool decode_radio(const uint8_t* data,size_t size,Message& out) {
    if (!data || size<16 || size>250 || std::memcmp(data,"SPL",3) || data[3]!=1 || data[6]>=12) return false;
    Message m; m.source=data[4]; m.target=data[5]; m.type=types[data[6]];
    for (int i=0;i<4;++i) m.sequence|=uint32_t(data[7+i])<<(8*i);
    size_t at=11;
    for (auto* s : {&m.request,&m.transaction,&m.locker,&m.boot,&m.payload}) {
        if (at>=size) return false;
        const size_t n=data[at++]; if (at+n>size) return false;
        s->assign(reinterpret_cast<const char*>(data+at),n); at+=n;
    }
    if (at!=size || m.payload.size()>kMaxRadioPayload) return false;
    Message check; if (!decode_json(encode_json(m),check)) return false;
    out=m; return true;
}
void LineReader::tick(uint32_t now) {
    if (!buffer_.empty() && uint32_t(now-started_)>=500) { buffer_.clear(); dropping_=true; }
}
bool LineReader::feed(char c,uint32_t now,std::string& line) {
    tick(now);
    if (c=='\n') {
        if (dropping_) { dropping_=false; buffer_.clear(); return false; }
        if (!buffer_.empty() && buffer_.back()=='\r') buffer_.pop_back();
        line=buffer_; buffer_.clear(); return !line.empty();
    }
    if (dropping_) return false;
    if (buffer_.empty()) started_=now;
    if (buffer_.size()>=kMaxLine) { buffer_.clear(); dropping_=true; return false; }
    buffer_+=c; return false;
}
}  // namespace central
