## Cập nhật Central USB MVP

Schema v3 thêm `pickup_intents` và binding parcel của grant. App RESIDENT gọi `POST /api/v1/me/totp/pickup-intent` qua HTTPS với body `{"parcel_id":"<UUID>"}`; trả parcel_id/expires_at/server_time. Intent 120 giây, một kiện/cư dân; chỉ đổi kiện từ chu kỳ 30 giây tiếp theo. Verify Room + TOTP chỉ trả kiện đã chọn, có `selected_parcel_id`; không chọn ở Kiosk như tài liệu lịch sử bên dưới. Selection không tạo UNLOCK; grant vẫn không thể lấy kiện khác. Gateway hiện dùng `central_bridge.py` và trả WAITING_DEVICE khi chưa có Node, không sinh completion. Cách chạy PC xem `gateway/README.md`.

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

Các endpoint enrollment không gửi lệnh mở tủ. Luồng kiosk TOTP và contract tích hợp nằm ở phần dưới.

## Kiosk TOTP pickup MVP

Không đổi schema v2, không thêm dependency. Dùng TOTP/encryption/credential đã có và `services.start_pickup` chung với API legacy. Các endpoint mới chỉ nhận bearer **KIOSK**, kể cả ADMIN/RESIDENT đều bị từ chối. Cấp tài khoản riêng cho mỗi kiosk; không đưa credential KIOSK vào app cư dân. Tất cả endpoint mới yêu cầu HTTPS thật (ASGI/TLS proxy tin cậy); không bypass certificate hoặc tin header client tự khai.

### Contract HTTP

Mutations gửi `Authorization: Bearer <KIOSK_BEARER>` và `X-Request-ID: <UUID mới cho thao tác mới>`. Tất cả response có `Cache-Control: no-store`; validation errors không echo OTP/token. Giữ nguyên request ID và payload khi retry chưa rõ kết quả. ID trùng nhưng payload khác trả 409. Request records bền vững 24 giờ và gắn đúng bearer session đã tạo request.

1. `POST /api/v1/kiosk/totp/verify`

   Body: `{"room_code":"001","totp":"<sáu chữ số từ app>"}`. OTP phải là chuỗi, giữ số 0 đầu. Chỉ nhận bước server hiện tại, 30 giây/HMAC-SHA1; không nhận bước trước/sau. Activation đã dùng bước nào thì bước đó không được dùng lại.

   HTTP 201: `authorization_id`, `authorization_token` (opaque 64 ký tự hex), `expires_at` (Unix giây), `server_time`, `parcels` (danh sách `parcel_id`, `requested_size`, `locker_id`). Chỉ trả kiện của đúng cư dân đã match, `STORED`, deposit hoàn tất, tủ online/OCCUPIED và không có giao dịch active. Nếu nhiều cư dân chung phòng, match TOTP phải duy nhất; nếu có nhiều match thì 409 `ambiguous_resident`, không suy đoán bằng parcel hoặc chọn tài khoản đầu tiên.

2. `POST /api/v1/kiosk/pickups`

   Body: `{"authorization_id":"<UUID>","authorization_token":"<token từ bước 1>","parcel_id":"<một UUID trong danh sách>"}`.

   Kiosk cho cư dân chọn **một** kiện từ danh sách trước khi gửi. Backend kiểm tra lại credential còn ACTIVE, room/ownership và parcel/tủ vẫn đủ điều kiện dưới cùng write lock. Grant chỉ dùng một lần, ràng buộc kiosk/credential/resident/room, TTL **60 giây** để chọn; không thể dùng grant ở kiosk khác hoặc đổi parcel trên retry. HTTP 200 trả `parcel_id`, `transaction_id`, `locker_id`, `status=PICKUP_PENDING`. Tạo UNLOCK intent qua pipeline hiện có, không gửi thành công giả và không đặt `COMPLETED`.

3. `POST /api/v1/kiosk/pickups/{transaction_id}/confirm`

   Body: `{"authorization_id":"<UUID>","authorization_token":"<token từ bước 1>"}`. Chỉ gọi sau khi người dùng thực sự đã lấy hàng và đóng cửa. Kiosk cũng có thể dùng API confirm RESIDENT cũ qua app của đúng cư dân. Confirmation chỉ đặt cờ/LOCK intent khi có bằng chứng CLOSED mới; không thay thế OPEN→CLOSED, đúng boot/sequence/command và LOCK_APPLIED.

4. `GET /api/v1/kiosk/pickups/{transaction_id}`

   Header: `Authorization: Bearer <KIOSK_BEARER>` + `X-Pickup-Token: <authorization_token>` (không đặt token trong URL). HTTP 200 trả `authorization_id`, `transaction_id`, `parcel_id`, `locker_id`, `status` (parcel), `transaction_status`, `confirmed`, `locker_state`, `locker_online`, `completed`. Chỉ hiển thị đã nhận khi `completed=true`. Sau khi grant đã CONSUMED, proof chỉ cho theo dõi/xác nhận **giao dịch đó** kể cả sau TTL chọn; không thể mở kiện thứ hai. Credential bị thu hồi sau khi đã bắt đầu không chặn việc đóng/hoàn tất giao dịch cũ.

### Replay, expiry và lỗi

- `BEGIN IMMEDIATE` bao trùm xác minh + cập nhật `last_accepted_step` + cấp grant. Hai kiosk dùng cùng bước không cấp hai grant. Chọn parcel + consume grant + transaction/UNLOCK intent cũng atomic; lỗi rollback toàn bộ thao tác. Activation và revocation dùng cùng replay counter với kiosk.
- Retry verify chỉ trả lại token khi grant còn ISSUED, chưa hết TTL và credential/room vẫn hợp lệ. Token là HMAC domain riêng của grant UUID ngẫu nhiên + kiosk ID, rederive bằng key HMAC hiện có; chỉ lưu SHA-256 token, không lưu plaintext hoặc thêm kho cipher. Giữ nguyên bốn biến key/ID nêu trên qua worker/restart; không hỗ trợ key rotation trong MVP.
- Room rate limit: 5 lần sai/15 phút, chặn 15 phút. Kiosk: 30 lần sai/15 phút, chặn 15 phút. State SQLite tồn tại qua restart; key là HMAC có purpose riêng, không chứa room/OTP plaintext. Retry lỗi cùng ID/payload không tính lần sai mới; conflict payload có tính. HTTP 429 có `Retry-After`.
- 401: thiếu/sai/hết bearer. 403: `role_forbidden`, `totp_verification_failed`, `totp_replayed`, `invalid_pickup_authorization`, `invalid_kiosk_session` (retry khác login session).
- 409: `ambiguous_resident`, `no_eligible_parcels`, `parcel_not_eligible`, `pickup_authorization_consumed`, `request_id_payload_conflict`, `invalid_state_transition`.
- 410: `pickup_authorization_expired` hoặc `pickup_authorization_unavailable` khi không còn lấy lại được response verify. Xin TOTP ở bước mới, không tự bỏ replay counter.
- 422: request sai định dạng/thiếu UUID request ID. 426: HTTPS required. 503: key/database không sẵn sàng; fail closed. Không log password, OTP, bearer hoặc grant token.
- API legacy `/kiosk-sessions`, `/pickups/{parcel_id}` và `/pickups/{parcel_id}/confirm` giữ nguyên contract. App cư dân mới chỉ đọc TOTP và theo dõi/xác nhận; đã bỏ call bắt đầu pickup/UNLOCK từ app. Client legacy vẫn phải có phiên kiosk một lần như trước.

### Mô phỏng và kiểm thử không cần ESP32

Từ root repository, sau khi cài requirements hiện có:

```powershell
.\.venv\Scripts\python.exe -m backend.demo.totp_pickup --locker L02
.\.venv\Scripts\python.exe -m pytest backend/tests/test_kiosk_totp.py -q
.\.venv\Scripts\python.exe -m pytest -q
```

CLI tạo DB/account/key **tạm** rồi xóa sau khi thoát, gọi API thật bằng TestClient HTTPS scheme, chuyển đồng hồ TOTP mô phỏng qua chu kỳ activation và dùng mock device hiện có. Không in secret/token/OTP. Có thể chọn L01 hoặc L02; kiện còn lại vẫn STORED. Đây là test in-process, **không phải** chứng nhận TLS qua mạng hoặc kiểm thử Android/ESP32 thật. Không có endpoint giả thiết bị mới trong production; simulator HTTP cũ không tự bỏ yêu cầu HTTPS của TOTP.

Để tích hợp ESP32: keypad/LCD thu room code và sáu chữ số; thiết bị kiosk login bằng tài khoản KIOSK qua HTTPS đáng tin cậy, verify, hiển thị danh sách và gửi parcel được chọn. Giữ request ID/payload khi retry, giữ grant token trong phiên kiosk và xóa sau khi xong; không log/lưu OTP. Gateway dùng `dispatch_pending`/`devices.ingest` hiện có, chuyển đúng command ID/transaction ID, boot/sequence và door events; không replay UNLOCK khi restart. Không thay firmware hoặc gateway trong thay đổi này. Không có cảm biến chốt nên LOCK_APPLIED chỉ chứng minh actuation, không xác nhận cơ khí chốt.

## Phase 1: source và cách chạy

Backend đã có SQLite migration/seed, auth, API, service allocation, state/evidence và pytest. Xem [BACKEND_PHASE1](../docs/BACKEND_PHASE1.md) để setup Windows, tạo tài khoản/demo, chạy server, Swagger, pytest và contract đầy đủ. Chỉ L01=S/L02=M trên Locker Node 2, Central 1; 2 ESP32-S3. Không có cảm biến chốt. Confirmation + OPEN→CLOSED + CLOSED mới + LOCK_APPLIED đúng command, không lỗi/offline/unknown mới hoàn tất; kết quả servo không chứng minh chốt gài cơ khí. Production mặc định offline, không có API sinh bằng chứng giả. Phần này ưu tiên hơn các cấu hình baseline cũ bên dưới.

---

# Backend — FastAPI + SQLite, v2.0

Backend quản lý cư dân/admin, room_code dạng chuỗi số, số điện thoại, login, giao dịch, reservation và audit. Mapping chỉ có **L01=S, L02=M**, best-fit **S→S/M, M→M**. Không có size L trong MVP. SQLite là nguồn sự thật nghiệp vụ; Gateway Serial/MQTT là module trong cùng Python app, không server độc lập.

UNLOCK intent phải persist trước khi gửi; ACK khác kết quả servo/door cycle. Đơn STORED/COMPLETED yêu cầu confirmation và sự kiện cửa đúng phiên, LOCK khi cửa đã CLOSED và kết quả không lỗi. Không có latch microswitch nên không được báo đã xác minh chốt vật lý. Web App nhận hàng qua login + đúng chủ + mã kiosk 30s, one-use, giới hạn thử, không log secrets/PII.
