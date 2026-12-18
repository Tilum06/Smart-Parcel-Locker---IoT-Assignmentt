#pragma once
#include <cstdint>
#include <string>
#include <vector>

namespace central {
constexpr size_t kMaxLine = 768;
constexpr size_t kMaxRadioPayload = 128;
struct Message {
    std::string type, request, transaction, locker, boot, payload = "{}";
    uint8_t source = 1, target = 0;
    uint32_t sequence = 0;
};
bool valid_utf8(const std::string& text);
bool decode_json(const std::string& line, Message& out);
std::string encode_json(const Message& message);
std::string field(const Message& message, const char* name);
bool flag(const Message& message, const char* name);
bool valid_locker(const std::string& locker);
bool command_action(const std::string& action);
bool encode_radio(const Message& message, std::vector<uint8_t>& wire);
bool decode_radio(const uint8_t* data, size_t size, Message& out);

// Bounded framing shared by firmware and host tests. Never parse a suffix of a
// timed-out/oversize line. Resynchronize at LF, not at a random '{'.
class LineReader {
 public:
    bool feed(char byte, uint32_t now, std::string& line);
    void tick(uint32_t now);
 private:
    std::string buffer_;
    uint32_t started_ = 0;
    bool dropping_ = false;
};
}  // namespace central
