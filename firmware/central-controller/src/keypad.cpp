#include "keypad.h"
#include "pin_config.h"
#include <Arduino.h>
namespace {
central::KeyFilter filter;
uint32_t scanned=0;
}
void keypad_init() {
    for (int row:central::pins::kKeypadRows) pinMode(row,INPUT);
    for (int col:central::pins::kKeypadCols) pinMode(col,INPUT_PULLUP);
}
std::vector<central::KeyEvent> keypad_poll(uint32_t now) {
    if (uint32_t(now-scanned)<5) return {};
    scanned=now; uint16_t mask=0;
    for (unsigned row=0;row<4;++row) {
        const int pin=central::pins::kKeypadRows[row];
        digitalWrite(pin,LOW); pinMode(pin,OUTPUT);
        delayMicroseconds(5);
        for (unsigned col=0;col<4;++col)
            if (digitalRead(central::pins::kKeypadCols[col])==LOW) mask|=uint16_t(1u<<(row*4+col));
        pinMode(pin,INPUT); // Other rows stay high-impedance, never driven HIGH.
    }
    return filter.update(mask,now);
}
