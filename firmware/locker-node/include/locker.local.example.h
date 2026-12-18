#pragma once
#include "espnow.h"
inline RadioConfig locker_radio_config() {
    RadioConfig c;
    c.channel=6; // Must match on both boards.
    c.local_id=2; c.remote_id=1;
    // Same channel (1..11), PMK/LMK as Central; peer is Central STA MAC.
    // Fill private values, then set enabled=true and contract_approved=true.
    return c;
}
