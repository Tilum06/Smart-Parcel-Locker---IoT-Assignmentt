#pragma once
#include "keypad_logic.h"
void keypad_init();
std::vector<central::KeyEvent> keypad_poll(uint32_t now);
