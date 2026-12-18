#pragma once

#include <stdint.h>

// Mapping source: hardware/PINOUT.md, Locker Node (Yolo UNO).
constexpr uint8_t kDoorPins[] = {4, 1};  // L01=A3, L02=A0; actual GPIO numbers.
// Bench convention: magnet near = OPEN, magnet away = CLOSED.
// Initial polarity assumption: magnet near pulls input LOW (0).
// Change the corresponding entry to 1 if that sensor reads HIGH when near.
constexpr int kMagnetNearLevels[] = {0, 0};  // L01, L02; verify on real contacts.
constexpr uint32_t kDebounceMs = 40;     // Bench starting point, not calibrated.
constexpr uint32_t kSnapshotMs = 1000;
