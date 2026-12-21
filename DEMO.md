# Chạy demo Backend + Gateway

Nạp hai board: dừng Backend/Serial Monitor, chạy `./flash-boards.ps1` (Central
COM10 trước, Node COM5 sau). Cả hai dùng watchdog reset sau upload cho USB
Serial/JTAG. Nếu chỉ reset/nạp Central, reset Node sau đó để ghép phiên boot mới.
Lỗi trước đây đã được kiểm tra trên thiết bị: reset bằng watchdog giúp Node chạy
radio và trả STATUS thật cho cả L01/L02; không dùng lệnh servo để thử kết nối.

Từ thư mục `Assignment`, chạy **một lệnh**:

```powershell
.\run-demo.ps1
```

Cấu hình mặc định: Central **COM10**, API `http://127.0.0.1:8000`, database hiện tại
`backend/data/locker.sqlite3`, Backend/Gateway trong cùng một tiến trình. Không cần
chạy Uvicorn hoặc Gateway ở terminal thứ hai. Dừng bằng Ctrl+C. Nếu một server đang
giữ COM10/port 8000, dừng server đó trước; đóng Serial Monitor/mock_gateway.

## Mỗi lần demo

1. Cấp nguồn Node; cắm Central vào COM10. Firmware đã nạp tự chạy.
2. Chạy lệnh trên. Nếu chưa có biến `COREIOT_ACCESS_TOKEN`, nhập Device Access Token
   của Device Gateway tại prompt ẩn. Token không được ghi vào file hoặc log.
3. Chờ `Application startup complete`. Mở dashboard CoreIoT trên trình duyệt.
4. Chờ dữ liệu thực: Central/Node online và door CLOSED/OPEN. Việc server chạy
   chưa chứng minh phần cứng hoặc MQTT kết nối thành công.
5. Demo giám sát và nút RPC theo [hướng dẫn](coreiot/DASHBOARD_RPC.md).

Lệnh không tự nạp firmware, mở ứng dụng điện thoại, tạo widget/RuleChain hoặc gửi
notification. Các phần này vẫn cần được chuẩn bị trước trên thiết bị/CoreIoT.
Nút quản trị chỉ mở ngăn trống đủ điều kiện; không giải phóng ngăn UNKNOWN hoặc
OCCUPIED bằng cách ghi đè DB. Ngăn giữ MAINTENANCE sau thao tác.

## Dữ liệu và cấu hình được giữ như thế nào

- Dùng **database cũ**, giữ account/password, đơn hàng, lịch sử và các bảng bảo mật.
  Không chuyển qua database demo rỗng. Biến `LOCKER_DB_PATH` cũ bị bỏ qua trong
  launcher để tránh vô tình chạy nhầm file; muốn chọn DB khác phải truyền
  `python -m backend.run_demo --database <path>` rõ ràng.
- Backend hiện hỗ trợ schema **v4**. DB v1/v2/v3 được nâng tiến lên v4 sau backup;
  mọi account, credential và dữ liệu nghiệp vụ cũ được giữ nguyên. Phiên bản mới hơn bị từ chối, không tự hạ schema.
- Trước bước chuẩn bị, SQLite backup được ghi trong `backend/data/backups/` và
  đường dẫn được in ra. Backup bao gồm dữ liệu WAL đã commit.
- Chọn ADMIN/KIOSK hiện có. Nếu thiếu KIOSK, thêm một account dịch vụ Serial với
  mật khẩu ngẫu nhiên không được công bố; không đổi mật khẩu hay ID tài khoản cũ.
  Có thể chỉ định account bằng `LOCKER_COREIOT_ADMIN_ACCOUNT_ID` và `LOCKER_KIOSK_ACCOUNT_ID`.
- Khi DB chưa có credential/request/rate-limit bảo mật, launcher có thể tạo hai
  khóa riêng và lưu ở `.env.demo` (được Git ignore). Giữ file này qua restart.
  Nếu đã có dữ liệu bảo mật, bắt buộc khôi phục cấu hình khóa gốc; không tự tạo
  khóa thay thế, xóa credential hoặc đặt lại replay/rate-limit.
- Khi Backend khởi động, cờ online về false để chờ bằng chứng mới. Gateway không
  phát lại lệnh cũ, không sửa trạng thái ngăn thành AVAILABLE để ép demo.

## Kiểm tra và đổi cổng

Kiểm tra read-only, không hỏi token, không nối phần cứng, không đổi DB:

```powershell
.\run-demo.ps1 -Check
```

Máy khác hoặc COM khác:

```powershell
.\run-demo.ps1 -SerialPort COM7 -Port 8001
```

Gateway mặc định MQTT TLS, host `app.coreiot.io`, port 8883. Cấu hình
`COREIOT_MQTT_HOST`, `COREIOT_MQTT_PORT`, `COREIOT_MQTT_TLS` vẫn được đọc từ môi
trường. Nếu tenant chỉ dùng 1883, cấu hình tường minh theo [Gateway](gateway/README.md).
Mở quyền RPC trên CoreIoT chỉ cho quản trị viên được phép.

## Mobile và nhận hàng

Launcher này khởi động Backend schema v4 và Gateway Serial/MQTT. Các API TOTP v2 được giữ
đầy đủ và vẫn yêu cầu HTTPS. Muốn điện thoại truy cập qua LAN, dùng chứng chỉ đã
được điện thoại tin cậy và bind ra LAN, ví dụ:

```powershell
.\run-demo.ps1 -HostAddress 0.0.0.0 -Certificate secrets/server.pem -PrivateKey secrets/server-key.pem
```

Chứng chỉ phải hợp lệ cho địa chỉ điện thoại truy cập. Không tắt kiểm tra TLS.
Mở Mobile App riêng và trỏ tới Backend đó.

Luồng nhận hàng đã nối trong code:

1. Mobile đăng nhập ở chế độ Live, kích hoạt TOTP nếu chưa có.
2. Chọn đúng kiện STORED → Nhận kiện này. App gọi `POST /api/v1/me/totp/pickup-intent`.
3. Kiosk: B → nhập mã phòng → # → nhập mã 6 số hiện tại từ App → #.
4. Backend kiểm chủ kiện, intent còn hạn, TOTP/chống replay và ngăn đủ điều kiện;
   tạo grant rồi transaction/UNLOCK intent. Gateway trả AUTHORIZED trước khi gửi lệnh.
5. Lấy hàng, giữ cửa mở đủ để cảm biến xác nhận, đóng cửa và nhấn # tại kiosk.
   Gateway chờ CLOSED ổn định ít nhất một giây rồi gửi LOCK; chỉ kết quả thiết bị
   đúng phiên mới hoàn tất giao dịch. App đọc trạng thái thực từ Backend.

Cần nạp lại Central và Node theo source hiện tại. Node/peer MAC/channel/khóa ESP-NOW
phải provision đúng như các file local.example.h, không tự giả lập kết nối.

Mobile có source ở `mobile/`. Lần đầu chạy `npm ci` tại thư mục đó, cấu hình
`EXPO_PUBLIC_BACKEND_URL` theo `.env.example`, rồi `npm start`. Backend URL phải là
HTTPS được điện thoại tin cậy. Không đưa token hoặc khóa Backend vào App.

## Cài dependency khi chuyển máy

```powershell
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r gateway/requirements.txt
```

Nguồn Backend/App/Node được ghép từ các commit hiện có trên `main`; giữ lifecycle
Gateway trong FastAPI và RPC quản trị đang có ở checkout này. Test bằng DB tạm và
transport giả không thay thế minh chứng chạy ESP32/CoreIoT thật.
