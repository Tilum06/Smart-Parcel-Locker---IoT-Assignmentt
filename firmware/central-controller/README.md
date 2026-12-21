# Central Controller

Yolo UNO ESP32-S3, Node ID 1. Hiển thị ST7789 240×240 bằng Adafruit GFX, nhận keypad 4×4, trao đổi USB Serial JSON Lines với Gateway và ESP-NOW với Locker Node.

## Build và nạp

1. Cài PlatformIO, copy `include/central.local.example.h` thành `include/central.local.h`.
2. Provision peer STA MAC, channel, PMK/LMK khớp Node; chỉ bật radio khi đã cấu hình hai đầu. File local không đưa vào Git.
3. Từ repo root:

```powershell
pio run -d firmware/central-controller -e central_yolo_uno_s3
.\flash-boards.ps1 -CentralPort COM10 -NodePort COM5
```

Target dùng generic `esp32-s3-devkitc-1`, flash 4MB, PSRAM tắt, USB Serial/JTAG và watchdog reset sau upload. Platform/framework/library được pin trong `platformio.ini`; dùng GPIO số từ [PINOUT](../../hardware/PINOUT.md), không suy theo alias board generic.

## Hoạt động

- Kiosk gửi: phòng, SĐT, size S/M và xác nhận.
- Kiosk nhận: phòng và mã TOTP từ App; Backend xác thực trước khi phát lệnh.
- Central chuyển tiếp request/command/evidence; không tự cấp ngăn, xác thực cư dân hoặc điều khiển servo trực tiếp.
- Dùng chung codec/transport với Node ở `firmware/common/`; phân biệt ACK, kết quả servo và trạng thái cửa.
- Sau reset Central, reset Node để ghép boot mới. Lệnh mở không được phát lại tự động.

Giữ các sửa đổi đã có trên main: cửa sổ thao tác 5 phút, bộ đệm USB RX chứa hai dòng JSON tối đa, chẩn đoán phần cứng cục bộ bằng phím C và khóa lại sau lỗi bằng B khi đủ điều kiện cửa. Kết quả chẩn đoán/RECOVER_LOCK không hoàn tất giao dịch Backend. RPC ADMIN đi qua Backend và chỉ được chuyển tiếp khi kiosk ở Home, không có giao dịch hoặc lệnh tác động đang chờ.

[Chạy toàn hệ thống](../../DEMO.md), [contract](CONTRACT.md), [kiểm tra phần cứng](HARDWARE_TEST.md), [host tests](../../tests/README.md). Firmware thường dùng target `central_yolo_uno_s3`; GPIO probe và target trình diễn là công cụ riêng.
