# Kiến trúc hệ thống

```mermaid
flowchart TB
    A[Resident Mobile App] <-->|HTTPS REST| B[PC: FastAPI Backend]
    B <--> DB[(SQLite schema v4)]
    B <--> G[Gateway: Serial / MQTT]
    G <-->|MQTT TLS| I[CoreIoT]
    G <-->|USB Serial JSON Lines| C[Central ESP32-S3 / Node 1]
    D[ST7789 / Adafruit GFX] <--> C
    K[Keypad 4x4] <--> C
    C <-->|ESP-NOW| N[Locker Node ESP32-S3 / Node 2]
    N <--> L1[L01 S: MG90S + MC-38]
    N <--> L2[L02 M: MG90S + MC-38]
```

Backend quyết định quyền, cấp ngăn, giao dịch và hoàn tất. Gateway là module cùng tiến trình FastAPI, một worker sở hữu Serial/state; MQTT callback đẩy yêu cầu vào queue. Central chỉ thu input, hiển thị và chuyển tiếp; Node điều khiển servo/đọc cửa.

## Luồng dữ liệu

Gửi hàng: kiosk → Backend xác minh phòng/SĐT/size → reserve + UNLOCK intent → Node → đặt hàng/chu kỳ cửa/xác nhận → LOCK → hoàn tất khi đủ evidence.

Nhận hàng: App chọn kiện/tạo pickup intent → kiosk gửi phòng/TOTP → Backend xác thực/tạo grant và giao dịch → UNLOCK → lấy hàng/chu kỳ cửa/xác nhận → LOCK → App cập nhật trạng thái.

CoreIoT nhận dữ liệu trạng thái qua Gateway và gọi RPC có kiểm tra tại Backend; không tự sửa SQLite hoặc bỏ qua điều kiện mở tủ. Xem [Gateway](../gateway/README.md) và [Dashboard RPC](../coreiot/DASHBOARD_RPC.md).

## Trạng thái và nguồn

ACK chỉ xác nhận nhận lệnh. COMMAND_RESULT/DOOR_EVENT phải khớp request, transaction, boot và sequence; snapshot không tạo chu kỳ cửa giả. Hoàn tất cần confirmation, OPEN→CLOSED, CLOSED mới và LOCK_APPLIED. Lỗi/reboot không tự replay UNLOCK hoặc giải phóng reservation.

Central qua USB PC; Node có USB riêng; servo dùng nguồn 5V ngoài chung GND với Node. Hai ESP32 giao tiếp radio; [pinout](../hardware/PINOUT.md) là nguồn đấu dây. Cấu hình MAC/channel/khóa nằm trong file local bị ignore.

[Contract](INTERFACES.md), [phạm vi](PROJECT_SPEC.md), [giới hạn kiểm thử](VALIDATION.md).
