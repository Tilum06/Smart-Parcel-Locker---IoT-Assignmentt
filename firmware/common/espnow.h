#pragma once
#include "protocol.h"
struct RadioConfig {
    uint8_t local_id=1, remote_id=2;
    bool enabled=false;
    bool contract_approved=false;
    uint8_t channel=0;
    uint8_t peer[6]{};
    uint8_t pmk[16]{};
    uint8_t lmk[16]{};
};
bool espnow_init(const RadioConfig& config);
bool espnow_send(const central::Message& message);
std::vector<central::Message> espnow_poll();
struct RadioStats {
    uint32_t queued,delivered,undelivered,received,accepted,decoded;
};
RadioStats espnow_stats();
