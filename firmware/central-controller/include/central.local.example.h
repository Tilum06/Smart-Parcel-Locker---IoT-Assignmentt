#pragma once
#include "espnow.h"
// Copy to central.local.h (ignored). Provision only after both endpoints agree
// CONTRACT.md. Do not publish real MAC/key provisioning or secrets.
inline RadioConfig central_radio_config() {
    RadioConfig c;
    c.channel=6; // Must match on both boards.
    c.enabled=false;
    c.contract_approved=false;
    // Set actual agreed channel, peer STA MAC, unique 16-byte PMK and LMK here.
    // No guessed/broadcast peer, no default channel, no plaintext fallback.
    return c;
}
