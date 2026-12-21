# Backend — FastAPI + SQLite

Backend quyết định xác thực, quyền cư dân/kiosk/admin, chọn ngăn và trạng thái giao dịch. Gateway chạy trong FastAPI lifespan; một worker quản lý Serial/MQTT.

Chạy từ root bằng `./run-demo.ps1`; [hướng dẫn cấu hình và dữ liệu](../DEMO.md). Database hiện tại dùng **schema v4**; migration tiến có backup, không hạ schema hoặc reset dữ liệu để trình diễn.

## Module

- `api.py`, `auth.py`: API cư dân, phòng, đơn hàng, quyền truy cập.
- `totp*.py`, `security.py`, `kiosk*.py`: enrollment/kích hoạt TOTP, pickup intent, xác thực và grant cho kiosk; App Live yêu cầu HTTPS.
- `db.py`, `services.py`, `devices.py`, `state.py`: reserve atomic, durable intent, evidence và lifecycle.
- `admin_control.py`: RPC bảo trì ngăn trống có kiểm quyền/điều kiện.
- `reconcile.py`, `manage.py`: khôi phục gửi hàng lỗi sau kiểm tra vật lý; xem [quy trình](../docs/MANUAL_RECONCILE.md).
- `run_demo.py`: launcher Backend/Gateway, giữ dữ liệu hiện tại.
- `demo/`: simulator phát triển riêng, không dùng làm bằng chứng phần cứng.

S ưu tiên L01 rồi L02; M chỉ L02. Không cấp ngăn offline/lỗi/đang dùng/UNKNOWN. Hoàn tất cần confirmation + OPEN→CLOSED đúng phiên + CLOSED còn mới + LOCK_APPLIED đúng lệnh. ACK không đồng nghĩa servo đã chạy; kết quả servo không chứng minh chốt cơ khí đã gài.

## Kiểm thử

```powershell
.venv\Scripts\python.exe -m pytest backend/tests -q
```

Kết quả và các lỗi đã biết: [VALIDATION](../docs/VALIDATION.md). [Tài liệu Phase 1](../docs/BACKEND_PHASE1.md) chỉ mô tả phiên bản lịch sử/API cũ.
