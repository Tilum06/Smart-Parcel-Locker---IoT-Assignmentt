#pragma once
#include "protocol.h"
void serial_init();
std::vector<central::Message> serial_poll(uint32_t now);
bool serial_send(const central::Message& message);
void serial_flush_nonblocking();
