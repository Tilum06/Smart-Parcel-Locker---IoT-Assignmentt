#pragma once
#include <cstdint>
namespace central { struct View; }
void display_init();
bool display_ready();
void display_test();
void display_tick(uint32_t now);
void display_on_key();
void display_render(const central::View& view);
