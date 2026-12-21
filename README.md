# Smart Parcel Locker

Hệ thống tủ nhận hàng IoT hai ngăn: **L01 size S, L02 size M**. Central và Locker Node dùng hai Yolo UNO ESP32-S3; Backend/Gateway chạy trên PC; cư dân dùng ứng dụng Expo.

## Chức năng hiện có

- Kiosk gửi hàng: nhập phòng, số điện thoại, chọn S/M; Backend xác minh cư dân và cấp ngăn phù hợp, chống cấp trùng.
- Nhận hàng: cư dân đăng nhập App, chọn kiện, tạo pickup intent và nhập phòng/mã TOTP sáu số tại kiosk. Backend xác thực trước khi phát lệnh mở.
- Locker Node điều khiển MG90S và đọc MC-38 cho hai ngăn; Central hiển thị ST7789 bằng Adafruit GFX, nhận keypad và chuyển tiếp ESP-NOW/USB Serial.
- Backend lưu giao dịch SQLite schema v4; chỉ hoàn tất sau xác nhận, chu kỳ cửa và kết quả khóa tương ứng.
- Gateway gửi telemetry, nhận RPC CoreIoT và thực thi qua các kiểm tra của Backend.

## Chạy dự án

Windows, Python 3.11+, Node.js hỗ trợ Expo SDK 58 và PlatformIO cho firmware. Từ thư mục gốc:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r gateway/requirements.txt
.\run-demo.ps1 -Check
.\run-demo.ps1
```

Mặc định Central COM10, Locker Node COM5, API port 8000. Cấu hình tài khoản/khóa và quy trình chạy đầy đủ ở [DEMO.md](DEMO.md). Không có database, token, chứng chỉ hoặc cấu hình radio riêng trong Git; máy mới phải provision trước khi vận hành.

Mobile chạy riêng:

```powershell
cd mobile
npm ci
# Cấu hình EXPO_PUBLIC_BACKEND_URL theo .env.example: HTTPS điện thoại tin cậy.
npm start
```

Nạp hai board bằng `.\flash-boards.ps1` sau khi tạo các file `*.local.h` từ mẫu và đóng Serial Monitor/Gateway. Chi tiết [Central](firmware/central-controller/README.md), [Locker Node](firmware/locker-node/README.md), [pinout](hardware/PINOUT.md).

## Cấu trúc

| Thư mục | Nội dung |
|---|---|
| `backend/` | API, dữ liệu, xác thực, giao dịch và kiểm thử |
| `gateway/` | Serial, MQTT, telemetry và RPC; cùng tiến trình FastAPI |
| `firmware/` | Central, Locker Node và protocol/transport dùng chung |
| `mobile/` | App cư dân, cấu hình Expo và kiểm thử |
| `coreiot/` | Hướng dẫn Dashboard/RPC/RuleChain |
| `hardware/` | Linh kiện, đấu dây và nguồn |
| `docs/` | Đặc tả, kiến trúc, contract, kiểm thử và báo cáo |
| `filming/` | Công cụ trình diễn giao diện riêng, giữ tách khỏi hệ thống thật |

## Tài liệu bàn giao

- [Phạm vi chức năng](docs/PROJECT_SPEC.md), [kiến trúc](docs/ARCHITECTURE.md), [interfaces](docs/INTERFACES.md).
- [Kiểm thử và giới hạn](docs/VALIDATION.md), [kế hoạch phần cứng](docs/TEST_PLAN.md), [khôi phục ngăn lỗi](docs/MANUAL_RECONCILE.md).
- [CoreIoT](coreiot/README.md) và [quy trình chạy](DEMO.md). Báo cáo và ảnh minh chứng được giữ riêng trên máy, không đưa vào Git.

Luồng chính đã có source. Lần kiểm tra sau merge main: **509 passed, 18 failed / 527 test**, dùng DB tạm và transport giả; chưa phải nghiệm thu toàn bộ phần cứng. Các lỗi kiểm thử, gồm các test adapter legacy giữ từ main, được ghi tại [VALIDATION](docs/VALIDATION.md). Ba target firmware đều build thành công. Push notification, giao diện reconcile, LVGL, OTA và webserver ESP32 chưa triển khai trong bản này. Bản xuất báo cáo trung gian, build/cache, database và secrets được giữ ngoài Git.
