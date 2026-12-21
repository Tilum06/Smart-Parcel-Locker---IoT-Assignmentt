# Smart Parcel Locker · Tủ giao nhận bưu kiện thông minh

**Bài tập lớn Internet of Things · TN01 · Học kỳ 261**<br>
Khoa Khoa học và Kỹ thuật Máy tính, Trường Đại học Bách khoa – ĐHQG TP.HCM<br>
Giảng viên hướng dẫn **TS. Lê Trọng Nhân**

[Video demo của nhóm](https://drive.google.com/file/d/1jkgcywB4pR9etw5HTbQHq_zuvuqzSig8/view?usp=drive_link) · [Tự đánh giá 10/10](#tu-danh-gia) · [Chạy thử](#chay-thu) · [Minh chứng kiểm thử](#minh-chung)

Smart Parcel Locker giúp cư dân chung cư và ký túc xá nhận bưu kiện ngay cả khi vắng mặt lúc giao hàng. Người giao hàng gửi kiện tại tủ. Khi thuận tiện, cư dân chọn đúng kiện trên điện thoại rồi nhập mã xác thực tại tủ để lấy hàng. Quản trị viên theo dõi từng ngăn, nhận cảnh báo và có thể tạm dừng nhận đơn mới từ xa.

Mô hình gồm **hai ngăn L01 (S) và L02 (M)**, hai bo **Yolo UNO ESP32-S3**, một Gateway trên PC, ứng dụng cư dân và Dashboard trên **CoreIOT**. Một Locker Node quản lý cả hai ngăn.

## Một lượt gửi và nhận hàng

1. **Gửi kiện.** Người giao hàng nhấn `A` trên kiosk, nhập mã phòng, số điện thoại cư dân và chọn cỡ kiện. Backend ưu tiên L01 cho kiện S, dùng L02 nếu L01 không khả dụng. Kiện M chỉ được cấp L02.
2. **Cất kiện.** Người giao hàng mở ngăn được cấp, đặt kiện, đóng cửa và nhấn `#`. Khi có đủ xác nhận, sự kiện mở rồi đóng cửa và kết quả khóa đúng giao dịch, Backend ghi nhận kiện `STORED` và ngăn `OCCUPIED`.
3. **Chọn kiện.** Cư dân đăng nhập ứng dụng, chọn kiện muốn lấy và xem mã TOTP sáu chữ số. Yêu cầu nhận gắn với kiện đã chọn trong **120 giây**. Mã TOTP đổi mỗi **30 giây**.
4. **Nhận kiện.** Cư dân nhấn `B` tại kiosk, nhập mã phòng và TOTP. Backend xác thực và cho mở đúng ngăn. Sau khi lấy hàng, cư dân đóng cửa và nhấn `#`. Khi chu kỳ cửa và lệnh khóa hợp lệ, giao dịch chuyển sang `COMPLETED` và ngăn trở lại `AVAILABLE`.

> MC-38 đo trạng thái cửa. `LOCK_APPLIED` xác nhận Locker Node đã phát tín hiệu điều khiển servo. Mô hình hiện chưa có cảm biến xác nhận chốt đã gài hoặc kiện còn trong ngăn. Khi mất kết nối, Gateway đánh dấu trạng thái cửa `UNKNOWN` và không tự phát lại lệnh mở khóa.

## Kiến trúc hệ thống

```mermaid
flowchart LR
    App["Ứng dụng cư dân<br/>Expo · React Native"] <-->|HTTPS| PC["PC · FastAPI + SQLite<br/>Backend và Gateway"]
    Admin["Quản trị viên<br/>Trang /gateway"] <-->|HTTPS| PC
    Cloud["CoreIOT<br/>Dashboard · Rule Chain · Notification"] <-->|MQTT qua TLS| PC
    PC <-->|USB Serial 115200| Central["Central · ID 1<br/>ST7789 và keypad 4×4"]
    Central <-->|ESP-NOW| Node["Locker Node · ID 2"]
    Node <--> L01["L01 · S<br/>MC-38 và MG90S"]
    Node <--> L02["L02 · M<br/>MC-38 và MG90S"]
```

- **[Central](firmware/central-controller/) và [Locker Node](firmware/locker-node/)** dùng Arduino C++ và PlatformIO. Central hiển thị hướng dẫn trên màn hình ST7789 và chuyển lệnh qua ESP-NOW. Locker Node đọc hai tiếp điểm cửa, điều khiển hai chốt và gửi phản hồi theo mã yêu cầu.
- **[Backend](backend/) và [Gateway](gateway/)** chạy trong cùng tiến trình Python. Backend xác thực, cấp ngăn và lưu giao dịch vào SQLite. Gateway nối Central qua USB Serial, phục vụ trang quản trị `/gateway` và đồng bộ dữ liệu với CoreIOT.
- **[Ứng dụng cư dân](mobile/)** dùng TypeScript, React Native và Expo. Ứng dụng truy cập API qua HTTPS để xem kiện, lịch sử, thông báo và tạo yêu cầu nhận hàng.
- **[CoreIOT](coreiot/)** hiển thị dữ liệu trên Dashboard *Smart Parcel Locker*. Rule Chain xử lý sự cố, Notification Center gửi thông báo web đến nhóm vận hành.

<a id="tu-danh-gia"></a>
## Tự đánh giá theo thang điểm bài tập lớn

**Nhóm tự đánh giá 10/10** theo cách tính tại mục 3.4 của đề bài. Bảng dưới đây ghi điểm nhóm đề xuất và phạm vi minh chứng cho từng tiêu chí. Giảng viên quyết định điểm chính thức dựa trên báo cáo, demo và vấn đáp.

| Mã | Tiêu chí | Nội dung đã thực hiện và minh chứng | Tự chấm |
| --- | --- | --- | ---: |
| T06 | Giao tiếp không dây ESP-NOW | Hai bo Yolo UNO đã kết nối. Central và Locker Node trao đổi lệnh, `ACK`, `STATUS` và sự kiện cửa qua [giao thức dùng chung](firmware/common/). | 1,5/1,5 |
| T08 | Gateway hai chiều trên PC | [Gateway Python](gateway/mqtt.py) tổng hợp dữ liệu L01/L02, gửi telemetry và nhận RPC. Log thử với CoreIOT ghi nhận lệnh đọc L01 đi qua Central mô phỏng và trả về `STATUS`. | 1,0/1,0 |
| T10 | Giám sát và điều khiển tại Gateway | [Trang quản trị](gateway/dashboard.html) hiển thị trạng thái từng ngăn, lịch sử sự kiện, cho phép đọc lại cảm biến và tạm dừng hoặc tiếp tục nhận đơn. [Kiểm thử API](backend/tests/test_gateway_monitor.py) xác nhận phân quyền ADMIN. | 1,0/1,0 |
| T11 | Dashboard và điều khiển từ xa | Nhóm tùy chỉnh các widget Entities, Alarms và RPC Button trên CoreIOT. Khi bấm tạm dừng rồi tiếp tục, `intake_enabled` tại PC lần lượt chuyển sang `false` và `true`. | 1,0/1,0 |
| T12 | Rule Chain xử lý sự cố | [SPL Monitoring Compat](coreiot/drafts/spl-monitoring-compat.json) xử lý 8 loại cảnh báo. Trên CoreIOT, cảnh báo mất kết nối Central của thiết bị SIM đã được tạo và gỡ khi phục hồi. | 1,0/1,0 |
| T13 | Gửi thông báo khi vượt ngưỡng | Gateway tính cờ cảnh báo cửa mở quá ngưỡng. Notification Center đã gửi thông báo web đến nhóm `SPL Operators` trong ca mất kết nối Central. [Phạm vi kiểm chứng](#canh-bao) được ghi riêng bên dưới. | 0,5/0,5 |
| T15 | Đồng bộ IoT Gateway trên CoreIOT và PC | [MQTT Gateway API](gateway/downstream.py) đồng bộ hai thiết bị con Central và Node2, nhận thuộc tính dùng chung và đăng ký lại Node2 sau khi phục hồi. Thử trên CoreIOT với hai bo mô phỏng. | 2,0/2,0 |
| | **Tổng công nghệ** | **7 tiêu chí, tối đa 8 điểm** | **8,0/8,0** |
| Báo cáo | Trình bày theo mẫu | Sáu chương gồm giới thiệu, phân tích, hiện thực, đo đạc và thử nghiệm, kết luận và hướng mở rộng, hướng dẫn sử dụng mã nguồn. Có tài liệu tham khảo và minh chứng thử nghiệm. | 2,0/2,0 |
| N05 | Ứng dụng di động thiết kế riêng | [Ứng dụng cư dân](mobile/README.md) hỗ trợ đăng nhập, chọn kiện, quản lý TOTP, theo dõi đơn và tra cứu lịch sử. | 1,0/1,0 |
| | **Điểm bài tập lớn sau khi áp dụng mức trần** | **8 điểm công nghệ + 2 điểm báo cáo + 1 điểm nâng cao, giới hạn ở 10 điểm** | **10/10** |

<a id="minh-chung"></a>
## Minh chứng kiểm thử

Nhóm đã lắp hai cửa, thử cảm biến MC-38 và servo MG90S trên tủ, đồng thời kết nối hai bo qua ESP-NOW. Các log CoreIOT dưới đây thuộc phiên `SmartParcelLocker-SIM`. Phiên này chạy Gateway Python trên PC, kết nối máy chủ CoreIOT qua MQTT/TLS và mô phỏng Central cùng Locker Node để chủ động tạo lỗi.

### Đọc trạng thái từ xa và nhận phản hồi

Sau khi mở L01 trong trình mô phỏng, nhóm gửi RPC `refreshStatus` với `{"locker_id":"L01","wait_for_status":true}`. Trích log Gateway theo thứ tự xử lý của cùng yêu cầu.

```text
CoreIOT read pending locker=L01 rpc=0
Serial TX kind=COMMAND seq=855 ref=2d62778b5b operation=- [payload redacted]
Serial RX kind=STATUS seq=347 ref=2d62778b5b operation=- [payload redacted]
Node STATUS locker=L01 door=OPEN driver_ready=True closed_ms=0 uptime_ms=44700
CoreIOT read locker=L01 rpc=0 result=STATUS
```

**Kết quả.** Hai dòng TX và RX có cùng `ref=2d62778b5b`. Gateway nhận được trạng thái mới `OPEN` của đúng ngăn L01 trước khi kết thúc yêu cầu RPC. L02 vẫn đóng.

### Mất kết nối Node2 và đồng bộ lại cấu hình

Trên CoreIOT, thiết bị cha `SmartParcelLocker-SIM` có hai thiết bị con là `SmartParcelLocker-SIM-Central` và `SmartParcelLocker-SIM-Node2`. Nhóm đặt thuộc tính dùng chung `door_open_limit_s` của Node2 bằng `10`, ngắt Node2 rồi cho kết nối lại.

```text
Node unavailable reason=NODE_OFFLINE locker=L01; no command replay
Node unavailable reason=NODE_OFFLINE locker=L02; no command replay
CoreIOT child connected device=SmartParcelLocker-SIM-Node2
CoreIOT applied door_open_limit_s=10
```

**Kết quả.** Trong lúc Node2 mất kết nối, MQTT và Central vẫn hoạt động. Cả hai cửa chuyển sang `UNKNOWN` và hai cờ `driver_ready` về `false`. Sau khi phục hồi, hai cửa trở lại `CLOSED`, Gateway nhận lại ngưỡng 10 giây và cả hai ngăn sẵn sàng.

<a id="canh-bao"></a>
### Cảnh báo và thông báo trên CoreIOT

[SPL Monitoring Compat](coreiot/drafts/README.md) giám sát Gateway ngừng hoạt động, Central mất kết nối và ba sự cố cho mỗi ngăn gồm mất kết nối, trạng thái `FAULT` và lỗi lệnh quản trị. Rule `SPL New Alarm` dùng mẫu `SPL Alarm Open` để gửi thông báo web cho `SPL Operators`.

- **00:53:19 ngày 22/12/2026** — CoreIOT tạo `SPL_CENTRAL_OFFLINE` mức `Major` cho `SmartParcelLocker-SIM`. Hộp thư nhận thông báo *Smart Parcel Locker - Cảnh báo sự cố*.
- **00:53:49** — Sau khi Central phục hồi, CoreIOT ghi nhận cảnh báo đã được gỡ. Khoảng 30 giây là thời gian cảnh báo tồn tại.

**Phạm vi T13.** Ca thử ngưỡng cửa kiểm tra cờ `l01_alarm` tại Gateway. Thông báo web đã ghi nhận thuộc ca Central mất kết nối. Để xác nhận toàn bộ luồng vượt ngưỡng cửa, cần cấu hình quy tắc tạo cảnh báo từ cờ này và đối chiếu thời điểm `l01_open_s` đạt ngưỡng với Alarm và Inbox của cùng thiết bị.

<a id="chay-thu"></a>
## Chạy thử từ mã nguồn

Các lệnh PowerShell dưới đây chạy từ thư mục gốc của bản tích hợp Gateway. Dùng Python 3.12 cho Backend và Gateway, Node.js 22.18 trở lên cho ứng dụng và kiểm thử Rule Chain.

### 1. Xem dữ liệu Gateway tại máy

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r gateway/requirements.txt
& .\.venv\Scripts\python.exe tests\coreiot\demo_gateway.py
```

Chế độ mặc định dùng SQLite tạm, không cần USB hoặc token. Chương trình in dữ liệu có `simulated=true`, hai cửa `CLOSED` rồi thoát. Dòng `USB_DISCONNECTED` khi kết thúc xuất hiện lúc trình mô phỏng đóng phiên.

### 2. Thử Gateway hai chiều trên CoreIOT

Tạo thiết bị thử `SmartParcelLocker-SIM` trên [CoreIOT](https://app.coreiot.io/), bật **Is gateway** và dùng token riêng của thiết bị này. Chế độ này có thể tạo hai thiết bị con và kích hoạt cảnh báo thử.

```powershell
& .\.venv\Scripts\python.exe tests\coreiot\demo_gateway.py --coreiot
```

Nhập token khi chương trình hỏi. Mở **Entities → Devices → SmartParcelLocker-SIM → Latest telemetry** để đối chiếu mã `sim_probe` mới nhất trước khi tiếp tục.

1. Nhấn `1` hoặc `2` để đổi trạng thái cửa L01 hoặc L02. Nhấn `4` để đối chiếu dữ liệu trên PC và CoreIOT.
2. Trên RPC Button, chọn thiết bị cha, bỏ chọn **Is one way command** và đặt timeout 5.000 ms. Dùng `refreshStatus` với tham số ở phần kiểm thử. Thử `setIntake` với `{"enabled":false}` rồi `{"enabled":true}` để bật lại việc nhận đơn.
3. Trên thiết bị con Node2, mở **Attributes → Shared attributes**. Đặt `door_open_limit_s` kiểu Integer bằng `10`. Mở L01 hơn 10 giây, nhấn `4` và kiểm tra `L01_alarm`.
4. Nhấn `3` để ngắt Node2, chờ hơn 5 giây rồi nhấn `4`. Nhấn `9` để phục hồi, kiểm tra lại và trả ngưỡng về mặc định `60`. Nhấn `0` để thoát.

Để thử riêng T12–T13, dừng phiên Gateway, cấu hình [Rule Chain cho SIM](coreiot/drafts/README.md) và chạy `& .\.venv\Scripts\python.exe tests\coreiot\sim_monitoring.py`. Trong chương trình này, chọn `2` để báo Central mất kết nối. Chờ `SPL_CENTRAL_OFFLINE` xuất hiện trong **Alarms → Alarm list**, sau đó chọn `9` để phục hồi. Kiểm tra **Notification center → Inbox**. [Hướng dẫn đầy đủ các tình huống](tests/coreiot/README.md).

### 3. Chạy với tủ thật và ứng dụng cư dân

- **Phần cứng.** L01 dùng GPIO4 cho MC-38 và GPIO7 cho servo. L02 dùng GPIO1 và GPIO9 tương ứng. Hai servo dùng nguồn 5 V riêng và nối GND chung với Locker Node. Xem [cấu hình Locker Node](firmware/locker-node/README.md).
- **Firmware.** Sao chép [mẫu Central](firmware/central-controller/include/central.local.example.h) và [mẫu Locker Node](firmware/locker-node/include/locker.local.example.h) thành `central.local.h` và `locker.local.h` trong cùng thư mục tương ứng. Cấu hình MAC của bo đối diện, cùng kênh ESP-NOW và cặp khóa PMK/LMK riêng của nhóm. Bật `enabled` và `contract_approved` sau khi ghép cặp. Biên dịch bằng PlatformIO và nạp từng firmware vào đúng bo.
- **Gateway.** Chuẩn bị SQLite, tài khoản KIOSK và ADMIN, khóa ứng dụng và HTTPS theo [hướng dẫn Gateway](gateway/README.md). Trên máy đã cấu hình `gateway.local.json`, chọn cổng USB của Central, đặt `EnableEspNow` thành `true`, đóng Serial Monitor và chạy `.\run-gateway.ps1`. Đăng nhập ADMIN tại `/gateway`. Xem [cấu hình MQTT và Gateway API](coreiot/README.md) để bật CoreIOT.
- **Ứng dụng.** Trong `mobile/`, chạy `npm ci`, sao chép `.env.example` thành `.env`, đặt `EXPO_PUBLIC_BACKEND_URL` bằng địa chỉ HTTPS mà điện thoại truy cập được rồi chạy `npm start`. Chọn **Live Mode** và đăng nhập bằng tài khoản cư dân theo [hướng dẫn kích hoạt TOTP](mobile/README.md).

```powershell
pio run -d firmware/central-controller -e central_yolo_uno_s3
pio run -d firmware/locker-node -e locker_node_s3
```

Hai lệnh trên chỉ biên dịch. Giữ tệp cấu hình cục bộ, token CoreIOT, mật khẩu và khóa ghép cặp ngoài Git.

### 4. Chạy lại kiểm thử cục bộ

```powershell
& .\.venv\Scripts\python.exe -m pytest -q `
  backend/tests/test_coreiot_gateway.py `
  backend/tests/test_gateway_monitor.py `
  backend/tests/test_espnow_gateway_smoke.py `
  backend/tests/test_central_mvp_smoke.py `
  backend/tests/test_serial_gateway.py::test_pyserial_loopback_framing `
  backend/tests/test_serial_gateway.py::test_hardware_app_requires_explicit_configuration `
  backend/tests/test_serial_gateway.py::test_hardware_app_keeps_https_and_stops_worker `
  tests/coreiot/test_sim_monitoring.py

node coreiot/drafts/check-monitoring.mjs --compat
```

Kết quả chạy cục bộ của nhóm lệnh trên gồm **25 ca pytest đạt** và **58 tình huống định tuyến đạt trên 31 node** của Rule Chain. Phạm vi này bao gồm xử lý RPC, mất kết nối, phân quyền, giao dịch và logic cảnh báo với thiết bị mô phỏng.

## Thành viên và phân công

| Thành viên | MSSV | Phần việc chính |
| --- | --- | --- |
| Nguyễn Phúc Vĩnh | 2411001 | Central Controller, màn hình ST7789, keypad, ESP-NOW phía Central và ứng dụng cư dân. |
| Trần Nguyễn Việt Hưng | 2411384 | Locker Node, cơ khí, servo, cảm biến cửa, Gateway PC, CoreIOT, kiểm thử và báo cáo. |

Hai thành viên cùng tích hợp Backend, đối chiếu dữ liệu giữa các thành phần và chuẩn bị demo.
