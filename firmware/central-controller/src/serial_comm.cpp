#include "serial_comm.h"
#include <Arduino.h>
#include <deque>
namespace {
central::LineReader reader;
std::deque<std::string> output;
size_t offset=0;
}
void serial_init() {
    // HWCDC defaults to 256 bytes: handshake fits, Deposit RESPONSE does not.
    // Hold two maximum JSON Lines while the existing display finishes drawing.
    Serial.setRxBufferSize(2*(central::kMaxLine+1));
    Serial.begin(115200); Serial.setTxTimeoutMs(0);
}
std::vector<central::Message> serial_poll(uint32_t now) {
    reader.tick(now); std::vector<central::Message> result;
    for (unsigned budget=0;budget<256 && Serial.available();++budget) {
        const int byte=Serial.read(); if (byte<0) break;
        std::string line;
        if (reader.feed(static_cast<char>(byte),now,line)) {
            central::Message m;
            if (central::decode_json(line,m)) result.push_back(m);
            // Invalid input is discarded without echoing PIN/phone/raw JSON.
        }
    }
    return result;
}
bool serial_send(const central::Message& m) {
    if (output.size()>=16) return false;
    std::string line=central::encode_json(m); if (line.empty()) return false;
    output.push_back(line+"\n"); return true;
}
void serial_flush_nonblocking() {
    if (output.empty() || !Serial) return;
    const int capacity=Serial.availableForWrite(); if(capacity<=0) return;
    const std::string& line=output.front();
    const size_t n=std::min(size_t(capacity),std::min(size_t(256),line.size()-offset));
    offset+=Serial.write(reinterpret_cast<const uint8_t*>(line.data()+offset),n);
    if(offset==line.size()) { output.pop_front(); offset=0; }
}
