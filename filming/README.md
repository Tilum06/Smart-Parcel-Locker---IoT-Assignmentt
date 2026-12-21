# Kịch bản quay demo — Central, App và CoreIoT

**Bản demo đã ngừng kích hoạt trong app theo yêu cầu khôi phục chế độ thường.**
Source dưới đây được giữ để tham khảo; `EXPO_PUBLIC_FILMING_URL` không còn tự đổi
app sang màn demo. App dùng lại SessionProvider và luồng đăng nhập cư dân. Các bước
quay trong tài liệu này mô tả bản demo trước khi khôi phục, không phải cấu hình đang dùng.

Đây là một bản trình diễn độc lập. Cư dân demo **0531 có sẵn một kiện chờ nhận tại
L01**. Mở app → bấm **Lấy mã nhận hàng** → nhập mã trên Central → báo nhận thành công.
Vẫn có thể quay thêm cảnh gửi hàng qua keypad hoặc console nếu cần.
Các trạng thái servo/cửa/Node trên bản này được mô phỏng. Màn hình mang nhãn DEMO.

## 1. Những phần đã tách

| Thành phần | Bản quay video |
|---|---|
| PC | Package `filming/`, port 8010, state chỉ trong RAM |
| Central | Target PlatformIO `central_filming_demo`, không compile ESP-NOW |
| Node/servo | Không cần bật, không nhận lệnh từ bản demo |
| Mobile | Màn hình riêng khi có `EXPO_PUBLIC_FILMING_URL` |
| Cloud | Device `DEMO_SmartParcelLocker`, Dashboard bản sao dành riêng cho demo |
| Dữ liệu thật | Không đọc SQLite, khóa Backend, tài khoản, credential hay TOTP thật |

Server demo không có `/api/v1/*`. Mã nhận ở đây là mã kịch bản công khai (kiện đầu
`246810`, kiện tiếp theo tăng 1), không phải OTP/TOTP và không mở tủ thật. App không
khởi tạo SessionProvider hoặc đăng nhập Backend khi chạy cấu hình quay demo.

Source production không thêm cờ bỏ xác thực hay bỏ evidence. Lệnh Serial demo chỉ
gồm handshake, heartbeat và trạng thái màn hình; không gửi message COMMAND. Server
từ chối handshake Central nếu firmware không có marker demo. Target Central demo
không nhận COMMAND và không có ESP-NOW/servo implementation.

## 2. Chuẩn bị lần đầu

Từ root repo:

```powershell
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r gateway/requirements.txt
```

Nếu thiếu `.venv`, tạo trước bằng `python -m venv .venv`. Mobile dùng dependencies
hiện có; lần đầu vào `mobile/` chạy `npm ci`.

Dừng Backend/Gateway thật đang giữ COM10 bằng Ctrl+C. Đóng Serial Monitor. Không
chạy đồng thời `run-demo.ps1` hoặc Gateway thật trên cùng COM với bản quay video.
Không cần reset hoặc sửa database thật.

## 3. Nạp Central dành riêng cho quay demo

Central vẫn dùng màn ST7789 và keypad hiện có. Không cần nạp lại Node.

```powershell
.\flash-filming-central.ps1 -SerialPort COM10
```

Sau nạp, tiêu đề Central bắt đầu bằng **DEMO**. Nếu chưa thấy thì kiểm tra đang nạp
đúng board/COM. Không dùng target mặc định `central_yolo_uno_s3` để quay kịch bản này.

Muốn chỉ build, chưa nạp:

```powershell
& "$env:USERPROFILE\.platformio\penv\Scripts\platformio.exe" run -d firmware/central-controller -e central_filming_demo
```

## 4. Chạy PC và App

### PC + Central, chưa cần CoreIoT

```powershell
.\run-filming.ps1 -SerialPort COM10 -HostAddress 0.0.0.0
```

Port mặc định 8010. Mở console **http://127.0.0.1:8010/** trên PC. Console có form
gửi thử, danh sách kiện, mã nhận, thông báo và nút reset kịch bản. Chạy không có
`-SerialPort` nếu chỉ thử trên web/app, không nối Central.

Bind `0.0.0.0` chỉ dùng khi muốn điện thoại trong LAN tin cậy kết nối vào server
mô phỏng. HTTP của bản demo không mang mật khẩu, token hoặc secret Backend. Không
đổi cấu hình HTTPS của app thật. Không công khai server này ra Internet.

### App trên điện thoại

Trong terminal khác, vào `mobile/`. Dùng IP LAN thật của PC, ví dụ thay
`192.168.1.20` bên dưới; điện thoại và PC cùng mạng:

```powershell
$env:EXPO_PUBLIC_FILMING_URL = 'http://192.168.1.20:8010'
npm start -- --clear
```

Mở app từ Metro/Expo như cách đang dùng của dự án. App mở thẳng màn **Demo quay
video**, không cần tài khoản cư dân thật. `localhost` trên điện thoại là điện thoại,
không phải PC. Thử mở `http://IP-PC:8010/` bằng trình duyệt điện thoại nếu app chưa
kết nối; kiểm tra mạng và firewall cho port 8010 trên mạng riêng theo cấu hình máy.

Các API/màn hình dùng Expo Router SDK 58, đối chiếu
[SDK 58](https://docs.expo.dev/versions/v58.0.0/) và
[Protected routes](https://docs.expo.dev/router/advanced/protected/).

### App trên trình duyệt PC để kiểm tra hoặc quay trước

Chạy server demo với Origin của Metro Web được cho phép:

```powershell
.\run-filming.ps1 -SerialPort COM10 -AllowOrigin 'http://localhost:8085'
```

Terminal trong `mobile/`:

```powershell
$env:EXPO_PUBLIC_FILMING_URL = 'http://127.0.0.1:8010'
npm run web -- --port 8085
```

Mở **http://localhost:8085/filming**. Nếu cần native phone cùng lúc, chạy server
với `-HostAddress 0.0.0.0` và trỏ App về IP PC thay vì 127.0.0.1. Origin của
trình duyệt phải khớp cấu hình `-AllowOrigin` (localhost khác 127.0.0.1).

## 5. Nối CoreIoT mà giữ riêng dữ liệu demo

1. Trên CoreIoT, tạo **Device riêng** tên `DEMO_SmartParcelLocker`.
2. Sao chép/export-import Dashboard hiện tại thành **Smart Parcel Locker — DEMO**.
3. Trong Dashboard bản sao, sửa Entity alias để trỏ duy nhất đến Device demo mới.
   Kiểm tra bảng Entities/Alarms và từng widget không còn lấy Device thật.
4. Thêm card/nhãn cố định **DEMO — trạng thái mô phỏng**. Có thể thêm các cột
   `demo_mode`, `simulated`, `scenario_source` để đối chiếu.
5. Gỡ/ẩn các nút điều khiển RPC trong bản sao: bản này đồng bộ theo kịch bản, không
   nhận RPC mở/khóa từ cloud. Không bấm nút Dashboard thật để điều khiển cảnh demo.
6. Lấy Access Token của **Device demo**. Dừng server filming rồi khởi chạy lại:

```powershell
.\run-filming.ps1 -SerialPort COM10 -HostAddress 0.0.0.0 -MqttDemoDevice DEMO_SmartParcelLocker
```

7. Nhập token demo ở prompt ẩn. Không nhập token vào widget hoặc Git. Server chỉ
   đọc `FILMING_COREIOT_ACCESS_TOKEN` nếu đã đặt, không tự lấy token Gateway thật.
8. Kiểm tra Latest telemetry của Device demo: `demo_mode=true`, `simulated=true`,
   `scenario_source=filming`, các key `l01_*`/`l02_*` cập nhật mỗi khoảng 1 giây.
9. Mở Dashboard **bản demo** trước khi quay. Giữ time window Realtime.

Tên `-MqttDemoDevice` là lời xác nhận của người chạy; token mới là thứ quyết định
Device đích trên broker. Cần kiểm tra đúng Device ở bước 8, không chỉ nhìn tên CLI.
TLS được bật; host/port mặc định app.coreiot.io:8883. Nếu tenant không hỗ trợ endpoint
đó, phần cloud cần xác nhận cấu hình tenant trước; không tự fallback sang không TLS.

Mapping giữ tương thích với bảng hiện tại: `central_online`, `node_online`,
`node2_online`, `l01_online`, `l01_door`, `l01_state`, L02 tương tự, cùng các alias
`*_door_state`, `*_business_state`. Node online và cửa ở đây là trạng thái mô phỏng;
`central_online` phản ánh liên lạc Serial demo. Không publish phòng, điện thoại,
mã nhận hoặc thông tin cư dân lên cloud.

Nếu muốn alarm/notification cloud trong video, sao chép quy tắc sang Device/Profile
demo và giới hạn notification cho người nhận demo. Không dùng alarm demo làm evidence
hoạt động cảm biến thật. Notification trong app được sinh từ cùng state kịch bản;
đây là thông báo trong màn hình demo, chưa phải push notification của hệ điều hành.

## 6. Kịch bản quay đơn giản cho cư dân 0531

### Cảnh 0 — chuẩn bị

- Console bấm **Đặt lại kịch bản**. Central trở về Home demo.
- App có một kiện STORED ở L01 cho 0531; L01 OCCUPIED, L02 AVAILABLE, cửa CLOSED.
- Chờ console báo Central đã nối, CoreIoT đã nối nếu có cấu hình cloud.
- Không cần gửi hàng trước và không cần tạo tài khoản 0531 trong database thật.

### Cảnh 1 — mở app và lấy mã

Mở app demo. Màn hình ghi CƯ DÂN 0531, có sẵn kiện tại L01. Bấm **Lấy mã nhận hàng**
để hiện **246810**. App chỉ hiển thị mã, không cần nhập mã hoặc bấm xác nhận nhận
trong app. Mã này cố định cho kịch bản, không phải TOTP.

### Cảnh 2 — nhập mã tại Central

Trên Central demo ở Home (nếu đang SUCCESS thì bấm # để về Home):

```text
B → 0531 → # → 246810 → #
```

Central chạy cảnh nhận và hiện SUCCESS / Parcel collected. App chuyển kiện thành
“Nhận hàng thành công”, có thông báo mới. Dashboard demo L01 trở về AVAILABLE.
Bạn lấy kiện ra bằng tay theo nhịp video. Mã nhận của kiện khác phải lấy từ App.

### Cảnh 3 — quay lại

Console → Đặt lại kịch bản. Khôi phục kiện chờ nhận tại L01 cho 0531, mã **246810**,
L01 OCCUPIED và L02 AVAILABLE. Không ảnh hưởng database thật. Restart server cũng
khởi tạo đúng kiện này. Không restart Central giữa cảnh; nếu xảy ra, reset console.

### Tùy chọn — quay thêm cảnh gửi hàng

Keypad: `A → 0531 → # → 0000000001 → # → A (S) → #`. Dấu # cuối xác nhận thông tin.
Server chọn ngăn còn trống, Central hiện hướng dẫn **Place parcel inside / Close
the locker door / press # to confirm** cùng mã ngăn được cấp. Không hiện các bước
OPEN/CLOSED hoặc tự báo thành công theo timer.

Đặt hàng vào mô hình, đóng cửa bằng tay, rồi **bấm # thêm một lần khi đã gửi xong**.
Central hiện SUCCESS / Parcel deposited; App mới chuyển kiện thành chờ nhận,
Dashboard demo chuyển ngăn sang OCCUPIED. Nếu kiện mẫu L01 chưa nhận thì kiện gửi
mới vào L02. Mã của kiện mới xem trên App; không luôn là 246810 vì mã đó dành cho
kiện mẫu ban đầu. Nếu gửi bằng form console thay vì keypad, bấm **Đã gửi xong ·
Xác nhận** trên card kiện để hoàn tất cảnh gửi.

Khi cập nhật từ bản demo cũ: dừng server, nạp lại bằng `flash-filming-central.ps1`,
rồi chạy lại server filming. Luồng xác nhận này chỉ có trong bản demo riêng.

## 7. Quay về bản thật

1. Dừng server filming và Metro demo bằng Ctrl+C.
2. Trong terminal Mobile: `Remove-Item Env:EXPO_PUBLIC_FILMING_URL -ErrorAction SilentlyContinue`.
3. Chạy Metro bình thường lại, có thể dùng `npm start -- --clear`.
4. Nạp lại Central target `central_yolo_uno_s3` bằng quy trình firmware thật;
   khởi động Central trước rồi Node để ràng buộc boot/peer đúng.
5. Chạy `run-demo.ps1`/Gateway thật theo cấu hình đang dùng, mở Dashboard Device thật.

File SQLite thật, token thật, tài khoản và khóa bảo mật không bị chế độ quay demo
thay đổi. Firmware trên Central chỉ đổi khi bạn chủ động chạy lệnh upload.

## 8. Kiểm thử

```powershell
.venv\Scripts\python.exe -m pytest tests/test_filming.py -q
.venv\Scripts\python.exe firmware/central-controller/tools/run_host_tests.py --filming
```

Trong `mobile/`: `npm run typecheck`, `npm run lint`. Build PlatformIO như mục 3.
Kiểm thử giả lập không thay thế lần kiểm tra màn hình/USB thật; cloud chỉ được
tính đã nối sau khi Device demo nhận telemetry. Không coi video kịch bản là bằng
chứng hệ thống servo/cảm biến hoặc xác thực thật đã hoàn tất.
