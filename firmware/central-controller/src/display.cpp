#include "display.h"
#include "central.h"
#include <algorithm>

#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>
#include <Fonts/FreeSans9pt7b.h>
#include <Fonts/FreeSansBold9pt7b.h>
#include <Arduino.h>
#include <SPI.h>

#include "pin_config.h"

#ifndef CENTRAL_TFT_ROTATION
#define CENTRAL_TFT_ROTATION 2
#endif
#ifndef CENTRAL_TFT_INVERT
#define CENTRAL_TFT_INVERT 1
#endif
#ifndef CENTRAL_TFT_SPI_HZ
#define CENTRAL_TFT_SPI_HZ 8000000UL
#endif

static_assert(CENTRAL_TFT_ROTATION >= 0 && CENTRAL_TFT_ROTATION <= 3,
              "ST7789 rotation must be 0, 1, 2 or 3");
static_assert(CENTRAL_TFT_INVERT == 0 || CENTRAL_TFT_INVERT == 1,
              "ST7789 inversion must be 0 or 1");

namespace {
SPIClass display_spi(FSPI);
class LockerDisplay : public Adafruit_ST7789 {
 public:
    using Adafruit_ST7789::Adafruit_ST7789;
 protected:
    // commonInit() calls virtual begin(0). Apply the conservative clock to
    // initialization commands as well as later rendering, not just pixel data.
    void begin(uint32_t freq = 0) override {
        Adafruit_ST77xx::begin(freq ? freq : CENTRAL_TFT_SPI_HZ);
    }
};
LockerDisplay tft(&display_spi, central::pins::kTftCs,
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
    // A watchdog reset restarts the MCU but does not power-cycle the LCD.
    // Give the panel an explicit reset with CS inactive before SPI traffic.
    if (central::pins::kTftCs >= 0) {
        pinMode(central::pins::kTftCs, OUTPUT);
        digitalWrite(central::pins::kTftCs, HIGH);
    }
    pinMode(central::pins::kTftRst, OUTPUT);
    digitalWrite(central::pins::kTftRst, HIGH); delay(20);
    digitalWrite(central::pins::kTftRst, LOW); delay(20);
    digitalWrite(central::pins::kTftRst, HIGH); delay(150);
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
    tft.setSPISpeed(CENTRAL_TFT_SPI_HZ);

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
// UI rendering only; SPI setup and the hardware test card stay unchanged.
void line_text(const std::string& value,int16_t y,uint16_t color=ST77XX_WHITE,bool bold=false) {
    tft.fillRect(12,y,216,20,ST77XX_BLACK);
    const std::string text=value.substr(0,36);
    // Proportional 9pt fonts bridge the gap between the built-in 8px and 16px sizes.
    tft.setFont(bold?&FreeSansBold9pt7b:&FreeSans9pt7b);
    tft.setTextSize(1);
    int16_t x1,y1; uint16_t width,height;
    tft.getTextBounds(text.c_str(),0,0,&x1,&y1,&width,&height);
    if (width<=216 && height<=20) {
        centered_text(text.c_str(),y+(20-height)/2-y1,1,color);
    } else {
        // Keep unusually long messages within the margins.
        tft.setFont(nullptr);
        centered_text(text.c_str(),y+5,1,color);
    }
    tft.setFont(nullptr);
}
void input_text(const std::string& value,int16_t y) {
    tft.fillRect(12,y,216,42,ST77XX_BLACK);
    // 18 size-2 characters fit inside the 12px margins; Room Code allows 20.
    centered_text(value.substr(0,18).c_str(),y+2,2,ST77XX_WHITE);
    if (value.size()>18) centered_text(value.substr(18,18).c_str(),y+23,2,ST77XX_WHITE);
}
uint16_t accent(central::ViewTone tone) {
    if (tone==central::ViewTone::Success) return ST77XX_GREEN;
    if (tone==central::ViewTone::Error) return ST77XX_RED;
    return ST77XX_CYAN;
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
    const bool layout_changed=!view_valid || view.input_line!=previous.input_line;
    if (layout_changed) tft.fillScreen(ST77XX_BLACK);
    const uint16_t color=accent(view.tone);
    if (layout_changed || view.title!=previous.title || view.tone!=previous.tone) {
        line_text(view.title,7,color,true);
        tft.drawFastHLine(12,42,216,color);
    }
    if (layout_changed || view.gateway!=previous.gateway || view.node!=previous.node) {
        tft.fillRect(12,28,216,12,ST77XX_BLACK);
        tft.setTextSize(1); tft.setTextColor(ST77XX_WHITE);
        tft.fillCircle(15,33,2,view.gateway?ST77XX_GREEN:ST77XX_RED);
        tft.setCursor(23,30); tft.print("BACKEND");
        tft.fillCircle(161,33,2,view.node?ST77XX_GREEN:ST77XX_RED);
        tft.setCursor(169,30); tft.print("NODE");
    }
    for (size_t i=0;i<view.lines.size();++i) {
        if (view.input_line>=0 && i==static_cast<size_t>(view.input_line+1)) continue;
        if (layout_changed || view.lines[i]!=previous.lines[i]) {
            const int16_t y=50+21*i;
            if (static_cast<int>(i)==view.input_line) input_text(view.lines[i],y);
            else line_text(view.lines[i],y);
        }
    }
    if (layout_changed || view.footer!=previous.footer) {
        line_text(view.footer,211,ST77XX_CYAN);
    }
    previous=view; view_valid=true;
}
