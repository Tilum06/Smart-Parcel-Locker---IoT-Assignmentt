# Phạm vi chức năng hiện tại

Bản bàn giao giữ các chức năng đã triển khai, không mở rộng thêm tính năng.

## Thiết bị và phần mềm

Hai Yolo UNO ESP32-S3: Central ID 1, Locker Node ID 2. Một Node quản lý L01=S và L02=M; mỗi ngăn dùng MG90S + chốt cơ khí và MC-38 NC. Central dùng ST7789 240×240 với Adafruit GFX và keypad 4×4. PC chạy FastAPI + SQLite schema v4 + Gateway Serial/MQTT. App cư dân dùng Expo/React Native; CoreIoT nhận telemetry/RPC qua PC.

## Gửi hàng

1. Shipper chọn gửi, nhập phòng/SĐT người nhận và size S/M tại kiosk.
2. Backend xác minh cư dân; S ưu tiên L01, có thể nâng lên L02; M chỉ L02. Reserve và UNLOCK intent được lưu atomic.
3. Gateway → Central → Node mở đúng ngăn; Node báo cửa và kết quả servo.
4. Sau đặt hàng, đóng cửa và xác nhận, Backend chỉ hoàn tất khi đủ evidence và LOCK_APPLIED; kiện STORED, ngăn OCCUPIED.

## Nhận hàng

1. Cư dân đăng nhập App Live và kích hoạt TOTP nếu chưa có.
2. Chọn kiện STORED của mình, tạo pickup intent; App hiển thị TOTP sáu số theo chu kỳ 30 giây.
3. Nhập phòng và mã tại kiosk; Backend kiểm chủ kiện, intent, mã, chống replay và điều kiện ngăn.
4. Backend tạo grant/giao dịch/UNLOCK intent; thiết bị mở đúng ngăn.
5. Sau lấy hàng, đóng cửa và xác nhận, hoàn tất khi đủ evidence; giải phóng ngăn và cập nhật App.

Đây là luồng TOTP + pickup intent hiện tại, thay cho đề xuất cũ Backend cấp PIN ngẫu nhiên. Không xác thực nhận hàng offline tại ESP32.

## Vận hành và giới hạn

- Gateway cung cấp telemetry, getStatus và các RPC quản trị có kiểm quyền. CoreIoT không thay SQLite làm nguồn sự thật đơn hàng.
- Lỗi/mất kết nối/reboot giữ giao dịch hoặc ngăn ở trạng thái cần kiểm tra, không tự phát lại UNLOCK hoặc tự giải phóng.
- Khôi phục ngăn lỗi có CLI sau kiểm tra vật lý, chưa có màn hình/API reconcile. Sau reset Central cần reset Node để ghép boot mới.
- App có danh sách kiện, lịch sử và thông báo khi mở ứng dụng; chưa có push notification.
- Không có cảm biến hiện diện kiện hoặc vị trí chốt. LOCK_APPLIED chỉ xác nhận điều khiển servo.
- Size L, thêm node, OTA, webserver ESP32, ứng dụng web quản trị và LVGL nằm ngoài bản bàn giao hiện tại.

Source có sẵn không đồng nghĩa đã nghiệm thu phần cứng. [Kết quả/giới hạn kiểm thử](VALIDATION.md), [kế hoạch nghiệm thu](TEST_PLAN.md).
