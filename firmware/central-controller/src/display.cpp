#include "display.h"
#include "central.h"
#include <algorithm>

#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>
#include <Arduino.h>
#include <SPI.h>

#include "pin_config.h"

#ifndef CENTRAL_TFT_ROTATION
#define CENTRAL_TFT_ROTATION 2
#endif
#ifndef CENTRAL_TFT_INVERT
#define CENTRAL_TFT_INVERT 1
#endif

static_assert(CENTRAL_TFT_ROTATION >= 0 && CENTRAL_TFT_ROTATION <= 3,
              "ST7789 rotation must be 0, 1, 2 or 3");
static_assert(CENTRAL_TFT_INVERT == 0 || CENTRAL_TFT_INVERT == 1,
              "ST7789 inversion must be 0 or 1");

namespace {
SPIClass display_spi(FSPI);
Adafruit_ST7789 tft(&display_spi, central::pins::kTftCs,
                   central::pins::kTftDc, central::pins::kTftRst);
bool spi_ready = false;

void centered_text(const char* text, int16_t y, uint8_t size, uint16_t color) {
    tft.setTextSize(size);
    tft.setTextColor(color);
    int16_t x1, y1;
    uint16_t width, height;
    tft.getTextBounds(text, 0, y, &x1, &y1, &width, &height);
    tft.setCursor((tft.width() - static_cast<int16_t>(width)) / 2 - x1, y);
    tft.print(text);
}
}  // namespace

void display_init() {
    // Start before tft.init(): the library's subsequent begin() retains these
    // GPIOs on Arduino-ESP32 3.3.12 rather than selecting variant defaults.
    spi_ready = display_spi.begin(central::pins::kTftSck,
                                  central::pins::kTftMiso,
                                  central::pins::kTftMosi,
                                  central::pins::kTftCs);
    if (!spi_ready) {
        return;
    }

    // Adafruit applies the rotation-specific offsets for a 240x240 window.
    tft.init(central::pins::kTftWidth, central::pins::kTftHeight, SPI_MODE0);
    tft.setRotation(CENTRAL_TFT_ROTATION);
    tft.invertDisplay(CENTRAL_TFT_INVERT != 0);
    tft.setTextWrap(false);

}


namespace {
bool color_test=false,card_visible=false,view_valid=false;
unsigned color_index=0;
int16_t stripe=0;
uint32_t filled_at=0;
central::View previous;
const uint16_t colors[]={ST77XX_RED,ST77XX_GREEN,ST77XX_BLUE,ST77XX_WHITE,ST77XX_BLACK};
void test_card() {
    tft.fillScreen(ST77XX_BLACK);
    tft.drawRect(0, 0, tft.width(), tft.height(), ST77XX_WHITE);
    // Built-in 6x8 font: the longest size-2 line is 216px wide.
    centered_text("SMART PARCEL LOCKER", 14, 2, ST77XX_WHITE);
    centered_text("CENTRAL CONTROLLER", 40, 2, ST77XX_CYAN);
    centered_text("Node ID: 01", 78, 1, ST77XX_WHITE);
    centered_text("Display: ST7789", 98, 1, ST77XX_WHITE);
    centered_text("Resolution: 240x240", 118, 1, ST77XX_WHITE);

    const char* labels[] = {"R", "G", "B", "W", "K"};
    tft.setTextSize(1);
    tft.setTextColor(ST77XX_WHITE);
    for (uint8_t i = 0; i < 5; ++i) {
        const int16_t x = 14 + i * 44;
        tft.fillRect(x, 146, 36, 28, colors[i]);
        tft.drawRect(x, 146, 36, 28, ST77XX_WHITE);
        tft.setCursor(x + 15, 180);
        tft.print(labels[i]);
    }
    centered_text("DISPLAY TEST OK", 210, 2, ST77XX_GREEN);
}
void line_text(const std::string& value,int16_t y,bool title=false) {
    tft.fillRect(2,y,236,20,ST77XX_BLACK);
    std::string text=value.substr(0,38);
    const uint8_t size=(title || text.size()<=18)?2:1;
    centered_text(text.c_str(),y+2,size,ST77XX_WHITE);
}
}
bool display_ready() { return spi_ready; }
void display_test() {
    if (!spi_ready) return;
    color_index=0;stripe=0;color_test=true;card_visible=false;
}
void display_on_key() { if (card_visible) { card_visible=false;view_valid=false; } }
void display_tick(uint32_t now) {
    if (!spi_ready || !color_test) return;
    if (stripe<central::pins::kTftHeight) {
        const int16_t rows=std::min(8,central::pins::kTftHeight-stripe);
        tft.fillRect(0,stripe,central::pins::kTftWidth,rows,colors[color_index]);
        stripe+=rows;filled_at=now;return;
    }
    if(uint32_t(now-filled_at)<500) return;
    if (++color_index<5) { stripe=0;return; }
    color_test=false;card_visible=true;test_card();view_valid=false;
}
void display_render(const central::View& view) {
    if (!spi_ready || color_test || card_visible) return;
    if (!view_valid) {
        tft.fillScreen(ST77XX_BLACK);
        tft.drawRect(0,0,240,240,ST77XX_WHITE);
    }
    if (!view_valid || view.title!=previous.title) line_text(view.title,2,true);
    if (!view_valid || view.gateway!=previous.gateway || view.node!=previous.node) {
        tft.fillRect(2,24,236,14,ST77XX_BLACK);
        tft.setTextSize(1);tft.setCursor(8,27);
        tft.setTextColor(view.gateway?ST77XX_GREEN:ST77XX_RED);
        tft.print(view.gateway?"BACKEND: ON":"BACKEND: OFF");
        tft.setCursor(134,27);tft.setTextColor(view.node?ST77XX_GREEN:ST77XX_RED);
        tft.print(view.node?"NODE: ON":"NODE: OFF");
    }
    for(size_t i=0;i<view.lines.size();++i)
        if(!view_valid || view.lines[i]!=previous.lines[i]) line_text(view.lines[i],42+22*i);
    if(!view_valid || view.footer!=previous.footer) {
        tft.fillRect(2,214,236,20,ST77XX_BLACK);tft.setTextSize(1);
        tft.setTextColor(ST77XX_CYAN);tft.setCursor(6,220);
        tft.print(view.footer.substr(0,38).c_str());
    }
    previous=view;view_valid=true;
}
