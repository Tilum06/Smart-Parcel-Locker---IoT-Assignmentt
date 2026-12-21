# Resident Mobile App

Expo SDK 58 / React Native, dùng Expo Router. App Live kết nối Backend bằng HTTPS: đăng nhập, enrollment/kích hoạt TOTP, xem kiện/lịch sử/thông báo, chọn kiện STORED và tạo pickup intent. Người nhận nhập phòng/mã sáu số tại kiosk; thiết bị và Backend quyết định kết quả.

```powershell
npm ci
# Cấu hình EXPO_PUBLIC_BACKEND_URL theo .env.example.
npm start
```

URL Backend phải truy cập được từ điện thoại và có chứng chỉ HTTPS được tin cậy. Các biến EXPO_PUBLIC được đóng gói vào App; chỉ đặt URL công khai ở đây. Secret/token Backend và radio không đưa vào cấu hình App.

```powershell
npm run lint
npm run typecheck
npm test
```

Thông báo được cập nhật khi mở ứng dụng, chưa có push notification. Các dữ liệu demo/kiểm thử được giữ để kiểm tra giao diện, không thay dữ liệu Live. Công cụ trình diễn riêng xem [filming](../filming/README.md); không dùng làm bằng chứng thiết bị thật.

[Chạy toàn hệ thống](../DEMO.md), [kết quả kiểm thử](../docs/VALIDATION.md).
