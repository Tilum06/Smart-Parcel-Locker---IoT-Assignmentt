# Kiểm chứng bản quay demo

Đã kiểm tra ở workspace hiện tại:

- Python: `pytest tests/test_filming.py -q` — **8 passed**, gồm chờ xác nhận gửi,
  không tự hoàn tất theo timer và từ chối xác nhận sai giao dịch/ngăn.
- Central host: `run_host_tests.py --filming` — PASS hướng dẫn gửi không có trạng
  thái OPEN/CLOSED → bấm # xác nhận → SUCCESS; nhận bằng keypad, không Node/radio.
- PlatformIO: `central_filming_demo` — build SUCCESS, firmware khoảng 480 KB; chưa upload board.
- Mobile: `npm run typecheck` — PASS; `npm run lint` — 0 errors, 1 warning cũ
  tại `src/state/session-context.tsx` (biến `error` chưa dùng).
- Browser Brave tại `http://localhost:8085/filming`: thấy cư dân 0531, kiện L01,
  trạng thái Chờ nhận. Bấm Lấy mã nhận hàng → thấy 246810.
- Chạy pickup trên server demo localhost: HTTP 200, sau kịch bản parcel COMPLETED,
  L01 AVAILABLE, app thực tế hiện Đã nhận/Nhận hàng thành công và thông báo mới.
- Đã reset sau kiểm thử: khôi phục một kiện STORED ở L01 cho 0531, mã 246810.

Chưa kiểm chứng trên điện thoại hoặc Central vật lý. Chưa nạp firmware demo, chưa
cấu hình token/Device/Dashboard CoreIoT demo; MQTT chưa được xem là đã hoạt động.
Đây là kết quả bản mô phỏng, không phải evidence servo/cảm biến/xác thực thật.
