## Phase 3G: Resident TOTP enrollment API

Các endpoint mới yêu cầu HTTPS và bearer role RESIDENT. TLS có thể kết thúc tại reverse proxy được cấu hình tin cậy ở ASGI server; không tin trực tiếp header `X-Forwarded-Proto` do client gửi. HTTP vào các endpoint TOTP trả 426. API legacy giữ nguyên.

- `GET /api/v1/me/totp`: trạng thái và cấu hình, không có secret hay metadata mã hóa.
- `POST /api/v1/me/totp/enrollments`: body `password`; reauthenticate rồi tạo pending secret mã hóa, hạn 10 phút.
- `POST /api/v1/me/totp/enrollments/{credential_id}/activate`: body `totp` là chuỗi sáu chữ số; cùng account và bearer session tạo enrollment. Ghi nhận bước activation đã dùng.
- `POST /api/v1/me/totp/{credential_id}/revoke`: body `password`, thêm `totp` mới chưa dùng nếu credential ACTIVE. Pending cancellation không cần OTP.

Mutation cần `X-Request-ID` dạng UUID. Với cùng account/session, ID và payload, retry không tạo credential hoặc tiêu thụ bước lần nữa. Retry enrollment chỉ trả lại secret khi credential còn PENDING, chưa hết hạn và password hiện tại vẫn đúng. Request records chỉ lưu metadata và fingerprint HMAC; secret được giải mã lại từ credential, không lưu bản plaintext trong retry cache.

Cấu hình triển khai phải cung cấp các biến môi trường sau, không ghi giá trị key vào repository:

| Biến | Nội dung |
|---|---|
| `LOCKER_TOTP_ENCRYPTION_KEY` | Key AES độc lập, ngẫu nhiên 32 byte, encode Base64 chuẩn có padding |
| `LOCKER_TOTP_ENCRYPTION_KEY_ID` | ID ổn định của key AES |
| `LOCKER_SECURITY_FINGERPRINT_KEY` | Key HMAC riêng, ngẫu nhiên 32 byte, encode Base64 chuẩn có padding |
| `LOCKER_SECURITY_FINGERPRINT_KEY_ID` | ID ổn định của key HMAC |

Giữ key/ID giống nhau giữa các worker và qua restart; chưa hỗ trợ rotation. Thiếu/sai cấu hình cần thiết trả 503, không có fallback secret. Status không cần giải mã; hủy pending có thể xóa secret khi key AES không còn khả dụng, nhưng vẫn cần password đúng và cấu hình HMAC.

Giới hạn bền vững theo account: 5 lần xác thực sai trong 15 phút, chặn 15 phút sau lần sai chạm ngưỡng; trả 429 và `Retry-After` khi bị chặn. Request ID conflict cũng tính là thất bại để tránh dùng retry làm oracle đoán password/OTP. Retry của cùng request thất bại không tăng counter lần nữa. Response TOTP được đặt `Cache-Control: no-store`; lỗi validation không echo input nhạy cảm.

Chưa có kiosk verification, pickup authorization hoặc tích hợp mobile. Các endpoint không gửi lệnh mở tủ và không thay đổi pickup lifecycle.

## Phase 1: source và cách chạy

Backend đã có SQLite migration/seed, auth, API, service allocation, state/evidence và pytest. Xem [BACKEND_PHASE1](../docs/BACKEND_PHASE1.md) để setup Windows, tạo tài khoản/demo, chạy server, Swagger, pytest và contract đầy đủ. Chỉ L01=S/L02=M trên Locker Node 2, Central 1; 2 ESP32-S3. Không có cảm biến chốt. Confirmation + OPEN→CLOSED + CLOSED mới + LOCK_APPLIED đúng command, không lỗi/offline/unknown mới hoàn tất; kết quả servo không chứng minh chốt gài cơ khí. Production mặc định offline, không có API sinh bằng chứng giả. Phần này ưu tiên hơn các cấu hình baseline cũ bên dưới.

---

# Backend — FastAPI + SQLite, v2.0

Backend quản lý cư dân/admin, room_code dạng chuỗi số, số điện thoại, login, giao dịch, reservation và audit. Mapping chỉ có **L01=S, L02=M**, best-fit **S→S/M, M→M**. Không có size L trong MVP. SQLite là nguồn sự thật nghiệp vụ; Gateway Serial/MQTT là module trong cùng Python app, không server độc lập.

UNLOCK intent phải persist trước khi gửi; ACK khác kết quả servo/door cycle. Đơn STORED/COMPLETED yêu cầu confirmation và sự kiện cửa đúng phiên, LOCK khi cửa đã CLOSED và kết quả không lỗi. Không có latch microswitch nên không được báo đã xác minh chốt vật lý. Web App nhận hàng qua login + đúng chủ + mã kiosk 30s, one-use, giới hạn thử, không log secrets/PII.
