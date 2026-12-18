# Central Controller tích hợp — cập nhật 30/11/2026

Repository duy nhất E:/01_Study/project/iot/Assignment, branch feat/central-controller. Bản tích hợp 2.1.0-central tiếp tục source ST7789 local hiện có, thêm keypad/kiosk/JSON Lines/ESP-NOW có provisioning; không sửa Backend/Node/App/common, không apply stash, không commit/push/PR. Bản local trước sửa được bảo toàn trong .pio/central-completion/central-before.zip.

## Chức năng hiện hành

- ST7789 Adafruit GFX giữ đúng pin/rotation/inversion, không BLK GPIO, không thêm LVGL. Chỉ render line/status thay đổi, không fill toàn màn liên tục. Test màu dùng dải 8 dòng không delay loop; card Phase 1 vẫn được giữ.
- Keypad 4×4 đúng R4 D5/GPIO8, scan 5 ms, debounce 25 ms, HOLD 800 ms một lần; multi-key bị khóa tới khi nhả hết. Hardware Test hiện key/state và đếm 16 phím.
- Home 1 Send, 2 Collect, D Diagnostics. Gửi room/phone/size S-M/review; nhận App PIN 6 số, mask UI và Backend xác minh. Không local authorize UNLOCK, không tự allocation hoặc complete DB.
- USB 115200 JSON Lines UTF-8 có buffer/timeout/backpressure; application chỉ in envelope JSON, không trộn debug text. HELLO có firmware/boot fence; heartbeat và các request/response không blocking.
- ESP-NOW encrypted peer, source/target/request/transaction/locker/boot/sequence validation, phân biệt ACK/result/door/status. Không retry mutating command hoặc mở khi reboot. Callback chỉ copy vào queue, xử lý ở loop.
- Radio **mặc định disabled** vì protocol hai đầu còn DRAFT và chưa có cấu hình peer/channel/key được thống nhất. CONTRACT.md là ứng viên tương thích ý nghĩa INTERFACES, không tuyên bố đã thay contract production.

## Tài liệu và kiểm thử

[Contract ứng viên và wire layout](CONTRACT.md), [thao tác phần cứng](HARDWARE_TEST.md), [báo cáo kết quả](CENTRAL_TEST_REPORT.md).

```powershell
$pioCentral = "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe"
& $pioCentral run -d firmware/central-controller -e central_yolo_uno_s3
python firmware/central-controller/tools/run_host_tests.py
```

Thư viện giữ GFX 1.12.6, ST7735/ST7789 1.11.0, BusIO 1.17.4; thêm ArduinoJson 6.21.5. Platform 8.0.0/Arduino-ESP32 3.3.12/USB/4MB/PSRAM off giữ từ Phase 0; chỉ thêm CORE_DEBUG_LEVEL=0 để application log không trộn raw library debug. Không hardcode COM.

## Phụ thuộc và giới hạn

Chưa có adapter Gateway/API PIN mới hoặc Node dùng ứng viên trên branch này. Transaction lỗi không tự hủy/giải phóng; cần Backend/operator reconcile. Chưa có quyền local force-release. Host tests không thay thế test màn hình/keypad/nguồn/radio. Chỉ đánh dấu phần cứng Verified khi có evidence log hoặc người dùng quan sát.

## Hướng dẫn driver Phase 1 được bảo toàn (lịch sử trước tích hợp)

Phần dưới giữ nguyên nội dung local trước đợt này; các mô tả chỉ color test/heartbeat và chưa keypad/ESP-NOW trong phần lịch sử đã được thay bởi phần hiện hành ở trên. Wiring, board profile và nguồn thư viện vẫn là tham chiếu.

---

# Central Controller — MVP v2.1, Phase 1: ST7789

Repository duy nhất: `E:/01_Study/project/iot/Assignment`, branch `feat/central-controller`. Phase 0 base commit: `f42aca392df9316820c79bd56dedbb9f73325804`. Firmware version hiện tại: **2.1.0-phase1**, Node ID **1**. Không tạo thêm worktree/clone.

## Phạm vi đã triển khai

- Giữ Serial startup và heartbeat 1000 ms bằng millis từ Phase 0.
- `display_init()` khởi tạo SPI hardware bằng GPIO tùy chỉnh từ pin_config.h và Adafruit ST7789 240×240.
- `display_test()` chạy một lần trong setup: đỏ → xanh lá → xanh dương → trắng → đen, mỗi màu khoảng 500 ms, sau đó giữ test card trên nền đen.
- Card có SMART PARCEL LOCKER, CENTRAL CONTROLLER, Node ID: 01, Display: ST7789, Resolution: 240x240, năm ô màu và DISPLAY TEST OK. Viền ngoài/ô đen có khung để quan sát clipping. Font GFX mặc định 6×8; dòng size 2 dài nhất 216 px, footer kết thúc ở y=225 trong vùng 240×240. Chữ được căn giữa bằng getTextBounds, tắt wrap.

`DISPLAY TEST OK` là nội dung mẫu được yêu cầu, **không phải kết quả tự chẩn đoán phần cứng**. SPI chỉ ghi, MISO=-1: code không đọc ID, không xác minh panel hiện diện hoặc pixel thật. Serial chỉ báo đã gửi pattern và yêu cầu quan sát màn hình. Không có thông báo hardware PASS tự động.

Hai hàm display chỉ được gọi một lần trong setup; loop chỉ in heartbeat, không redraw, không delay dài. Chuỗi màu chặn setup khoảng 2,5 giây cộng thời gian init/vẽ; heartbeat bắt đầu sau test. Không thêm class wrapper, framebuffer, FSM hoặc task FreeRTOS. Chưa có keypad, LVGL, ESP-NOW, kiosk UI, Serial protocol nghiệp vụ hoặc Phase 2. Không điều khiển servo/BLK/LED onboard.

```text
central-controller/
├── platformio.ini
├── .gitignore
├── README.md
├── include/
│   ├── pin_config.h
│   └── display.h
├── src/
│   ├── main.cpp
│   └── display.cpp
├── kiosk/        # Giữ nguyên tài liệu có sẵn
└── webserver/    # Giữ nguyên tài liệu có sẵn
```

## Thư viện và tương thích

Các version được cố định bằng `@version`, không dùng khoảng nâng cấp tự động:

| Thư viện | Version | Vai trò |
|---|---|---|
| Adafruit GFX Library | 1.12.6 | Font, text bounds, hình học |
| Adafruit ST7735 and ST7789 Library | 1.11.0 | ST7789 init/rotation/inversion và vẽ SPI |
| Adafruit BusIO | 1.17.4 | Dependency bắt buộc của GFX, pin để tái lập build |

Đã đối chiếu metadata `architectures=*` và API SPIClass constructor/init/setRotation/invertDisplay tại [GFX 1.12.6](https://github.com/adafruit/Adafruit-GFX-Library/tree/1.12.6), [ST7789 1.11.0](https://github.com/adafruit/Adafruit-ST7735-Library/tree/1.11.0). Build trên Arduino-ESP32 3.3.12 mới là bằng chứng tương thích compile; không coi architectures=* là chứng nhận chạy phần cứng. Chưa dùng LVGL. Dependency resolver đã tải thêm Adafruit seesaw Library 1.7.9 theo metadata hãng; thư viện này không xuất hiện trong dependency graph được compile/link của project. SD/seesaw không được gọi hoặc thêm thành chức năng.

## Đấu dây và cấu hình màn hình

[hardware/PINOUT.md](../../hardware/PINOUT.md) là nguồn bảng đấu chân chính thức. ST7789 dùng nguồn 3.3V/GND theo module; SCK/MOSI/RST/DC/CS và kích thước lấy nguyên constants trong include/pin_config.h. Dùng số GPIO thực, không dùng Dn alias hay SPI pins mặc định của generic board. MISO=-1; không cần nối MISO.

`SPIClass(FSPI)` được begin với các GPIO tùy chỉnh **trước** tft.init; đã kiểm Arduino-ESP32 3.3.12 giữ mapping khi Adafruit gọi begin lần nữa. BLK/BL không có GPIO riêng: code không pinMode/PWM BLK, không tự thay đổi wiring nguồn backlight. Kiểm điện áp/dòng và mạch BLK theo PINOUT trước khi cấp nguồn.

| Tham số | Mặc định | Cách điều chỉnh |
|---|---|---|
| CS | GPIO38 | Module không CS: thêm -DCENTRAL_TFT_CS_GPIO=-1; GPIO38 để dự phòng |
| Rotation | 0 | -DCENTRAL_TFT_ROTATION=0, 1, 2 hoặc 3 |
| Inversion | 1 (bật, theo init Adafruit) | -DCENTRAL_TFT_INVERT=0 để tắt, 1 để bật |
| SPI mode | SPI_MODE0 | Chưa có evidence cần đổi theo module thật |
| Offset | Adafruit tự chọn theo init(240,240) và rotation | Không hardcode thêm offset chưa đo |

Các macro thêm vào `build_flags` trong platformio.ini, **giữ nguyên hai cờ USB CDC Phase 0**. Ví dụ khi module không có CS và cần đổi hướng/tắt inversion:

```ini
    -DCENTRAL_TFT_CS_GPIO=-1
    -DCENTRAL_TFT_ROTATION=2
    -DCENTRAL_TFT_INVERT=0
```

Đây chỉ là ví dụ tuning, không phải giá trị đã Verified. Mặc định Adafruit 1.11.0 cho cửa sổ 240×240 dùng row offset 80 ở rotation 0; các rotation khác có mapping riêng. Offset được driver áp dụng trong setRotation, không cộng thêm 80 vào tọa độ vẽ. API chỉnh col/row start là protected trong version đã chọn: chưa tạo subclass/hack để ép offset khi chưa có module/evidence. Nếu ảnh lệch/cắt: kiểm đúng module, wiring, CS và rotation; lưu ảnh viền bốn cạnh rồi mới quyết định có cần driver/offset riêng. Inversion điều chỉnh đảo màu, không thay thế cấu hình RGB/BGR khi màu đỏ/xanh bị hoán đổi.

## Board definition, flash, PSRAM và USB

| Thiết lập | Lựa chọn Phase 0 |
|---|---|
| PlatformIO Core đã dùng | 6.2.0 |
| Platform | platformio/espressif32@8.0.0 |
| Arduino-ESP32 | 3.3.12, package platformio/framework-arduinoespressif32@4.30312.261024 |
| ESP32-S3 support libraries | platformio/framework-arduinoespressif32-esp32s3-libs@3.3.12 |
| Board base cài sẵn | esp32-s3-devkitc-1, MCU esp32s3, CPU 240 MHz, generic variant esp32s3 |
| Flash profile | Override 4MB, partitions default.csv, app tối đa 1.310.720 byte; DIO 80 MHz |
| PSRAM | Tắt; không định nghĩa BOARD_HAS_PSRAM, không chọn OPI khi chưa xác minh module |
| USB | ARDUINO_USB_MODE=1 (Hardware CDC/JTAG), ARDUINO_USB_CDC_ON_BOOT=1 |
| Serial monitor | 115200; không hardcode upload_port/monitor_port |

Board base mặc định mô tả DevKitC-1-N8 (8MB, không PSRAM), **không phải khẳng định phần cứng Yolo UNO là N8**. Các override flash/partition ở trên thay default 8MB của base. Không có board yolo_uno cài sẵn trong platform đã kiểm; Phase 0 dùng target S3 chung và số GPIO thực. Không dùng board=esp32dev.

Nguồn đã đối chiếu ngày 25/11/2026:

- [OhStem: cài Arduino/Yolo UNO](https://wiki.ohstem.vn/yolo_uno/arduino_yolo_uno/cai_dat) dẫn tới [board package index chính thức](https://raw.githubusercontent.com/AITT-VN/ohstem_arduino_board/main/package_xcon_index.json).
- Đã tải [OhStem Boards 3.1.3](https://github.com/AITT-VN/ohstem_arduino_board/releases/download/v3.1.3/ohstem_esp32-3.1.3.zip) chỉ để đọc boards.txt; kiểm SHA-256 khớp index: `36dd25b33054c173fb7968109651d8725bde7e0407ed18cf9145686ffb38ed7a`. Không cài/đổi framework của hãng vào toolchain.
- boards.txt cho yolo_uno: MCU esp32s3, default flash 4MB, partitions default; có lựa chọn DIO 80MHz, PSRAM disabled/QSPI/OPI và USB Hardware CDC/JTAG + CDC On Boot. Profile Phase 0 chọn 4MB/DIO/PSRAM disabled từ các lựa chọn được hãng hỗ trợ.
- [Trang giới thiệu OhStem](https://docs.ohstem.vn/en/latest/yolo_uno/yolo_uno_khoi_lenh/gioi_thieu_yolo_uno.html) có mô tả flash 16MB và bullet 4MB; [sample PlatformIO do OhStem dẫn tới](https://github.com/AITT-VN/orc_hub_arduino_examples/blob/main/boards/yolo_uno.json) lại chọn 8MB. Vì không có revision/module thực tế, **4MB là profile build bảo thủ được hãng cung cấp, chưa là phép đo dung lượng board**. PSRAM dung lượng/type vẫn chưa xác minh, chưa cần bật cho heartbeat.
- [Sample USB của hãng](https://github.com/AITT-VN/orc_hub_arduino_examples/blob/main/platformio.ini) dùng USB_MODE=1 và CDC_ON_BOOT=1; khớp HWCDC của Arduino-ESP32 đang cài.

Generic variant có default SPI/I2C/LED khác sơ đồ Yolo UNO; không dùng Dn alias, LED_BUILTIN, SPI/Wire mặc định. [PINOUT.md](../../hardware/PINOUT.md) là nguồn pinout duy nhất; include/pin_config.h chỉ chuyển mapping Central thành constants, không gọi pinMode/digitalWrite/SPI.begin. CS mặc định GPIO38; nếu module không có CS, thêm `-DCENTRAL_TFT_CS_GPIO=-1` vào build_flags. Không đổi các giá trị còn lại theo alias.

## Build và kiểm tra — chưa upload

Tại repository root:

```powershell
$pioCentral = "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe"
& $pioCentral run --project-dir firmware/central-controller -e central_yolo_uno_s3
```

Giữ nguyên platform/board/framework/flash/PSRAM/USB từ Phase 0; chỉ thêm lib_deps. Log build Phase 1 nằm trong `.pio/phase1-build.log` (Git ignore). Kết quả thực tế 25/11/2026: **SUCCESS**, exit code 0, 56,88 giây; không có compiler warning/error trong log. RAM **22.576/327.680 byte (6,9%)**, chương trình **347.870/1.310.720 byte (26,5%)**. Đây là build trên Arduino-ESP32 3.3.12, chưa upload/kiểm màn hình thật. Kết quả Phase 0 lịch sử: build lại tại repository gốc SUCCESS, RAM 22.328 byte, chương trình 314.742 byte; không dùng số liệu đó làm kết quả Phase 1.

## Upload và quan sát — người dùng thực hiện

Không tự upload trong lần triển khai. Thay COMx bằng cổng thực, không hardcode COM vào project:

```powershell
$pioCentral = "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe"
& $pioCentral device list
& $pioCentral run --project-dir firmware/central-controller -e central_yolo_uno_s3 -t upload --upload-port COMx
& $pioCentral device monitor --project-dir firmware/central-controller -e central_yolo_uno_s3 --port COMx --baud 115200
```

Mở monitor rồi reset để thấy banner Node 1/version 2.1.0-phase1. Quan sát năm màu lần lượt, mỗi màu khoảng 500 ms; test card giữ cố định, chữ đủ/đúng hướng, viền đủ bốn cạnh, ô đỏ/xanh/trắng/đen đúng màu. Sau startup test, heartbeat tiếp tục khoảng mỗi giây. Đánh dấu hardware PASS chỉ khi có evidence của màn hình thật; text DISPLAY TEST OK và build SUCCESS không đủ.

## Trạng thái xác minh

Chưa upload/kiểm màn hình thật: rotation, inversion, offset, RGB/BGR, chất lượng tín hiệu, reset, nguồn/BLK, CS có/không và timing đều chưa Verified. Profile flash 4MB/PSRAM tắt chỉ là baseline build Phase 0, dung lượng/module thật vẫn cần xác minh. Sai lệch LED GPIO45/GPIO48 không ảnh hưởng Phase 1 vì không dùng LED. Không apply stash Mobile/firmware cũ, không commit/push hoặc làm Phase 2.

Kiến trúc mục tiêu vẫn Central làm UI/bridge; không tự cấp ngăn/quyết định quyền hoặc trực tiếp điều khiển servo. [Kiosk UI](kiosk/README.md), [interfaces](../../docs/INTERFACES.md), [Git workflow](../../docs/GIT_WORKFLOW.md).

## Tổ chức mục tiêu — hai project độc lập

C++ Arduino Framework/PlatformIO; cây dưới đây là định hướng, **không tuyên bố các file đã có**:

```text
firmware/
├── common/
│   ├── protocol.h
│   └── device_config.h
├── central-controller/
│   ├── platformio.ini
│   ├── README.md
│   ├── include/
│   │   └── pin_config.h
│   └── src/
│       ├── main.cpp
│       ├── display.cpp
│       ├── keypad.cpp
│       ├── kiosk.cpp
│       ├── espnow.cpp
│       └── serial_comm.cpp
└── locker-node/
    ├── platformio.ini
    ├── README.md
    ├── include/
    │   └── pin_config.h
    └── src/
        ├── main.cpp
        ├── servo.cpp
        ├── door_sensor.cpp
        ├── locker.cpp
        └── espnow.cpp
```

Giữ code đơn giản/modular; tập trung node/locker ID, số ngăn, GPIO và tham số thiết bị trong config phù hợp, không hardcode số ngăn tại nhiều logic. Cho phép bổ sung node/ngăn qua cấu hình về sau, chưa triển khai mở rộng. Không bắt buộc tạo cây này trong lần sửa tài liệu. Member 1 phụ trách Central/Mobile theo [phân công đề xuất](../../docs/ROADMAP.md); common protocol phải thống nhất trước hai người code độc lập. [Git workflow](../../docs/GIT_WORKFLOW.md).
