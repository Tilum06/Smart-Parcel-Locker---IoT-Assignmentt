# Nút mở/khóa ngăn trên CoreIoT

Khởi động hiện tại: từ root chạy `./run-demo.ps1` (COM10). Launcher chọn ADMIN/KIOSK
trong database v2 hiện tại, backup trước bước chuẩn bị và hỏi Device Access Token
nếu thiếu. Không cần tạo database demo v1. Xem [DEMO](../DEMO.md).

Đã có RPC `openLocker` và `lockLocker` qua Backend/Gateway. Đây là thao tác
quản trị kiểm tra **ngăn trống**, độc lập với giao dịch gửi/nhận hàng. Test bằng
Serial/MQTT giả và Central host core; chưa xác nhận trên broker/phần cứng thật.

## 1. Chuẩn bị

- Build/nạp lại firmware Central có nhánh `control_mode: ADMIN`. Firmware cũ chỉ
  nhận mở khóa trong phiên kiosk nên sẽ không thực hiện lệnh mới.
- Node cần tương thích central-v1, nhận UNLOCK/LOCK với transaction_id rỗng và trả
  ACK/COMMAND_RESULT đúng request/locker/boot. Source Node hiện có trong
  `firmware/locker-node`, dùng codec chung và deadline từ Central. Cần nạp lại cả hai board.
- Dùng một Backend worker sở hữu COM. Central ở màn hình Home, không có phiên kiosk.
- Ngăn online, cửa CLOSED, state AVAILABLE hoặc MAINTENANCE, không có giao dịch active.
  OCCUPIED/UNKNOWN/FAULT/RESERVED bị chặn. Không sửa DB để giả trạng thái ngăn thật.

Nếu chưa có ADMIN, từ root repo chạy:

```powershell
.venv\Scripts\python.exe -m backend.manage create-account --username coreiot-admin --role ADMIN
```

Lệnh hỏi mật khẩu và in ID. Trong terminal chạy Backend, thêm cấu hình (thay 4 bằng ID thật):

```powershell
$env:LOCKER_COREIOT_ADMIN_ACCOUNT_ID = '4'
```

Giữ cấu hình Serial/MQTT/token theo [hướng dẫn Gateway](../gateway/README.md), rồi
khởi động lại Backend:

```powershell
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

`LOCKER_GATEWAY_AUTO_DISPATCH` không cần đổi cho hai RPC quản trị mới.
Bỏ trống ADMIN_ACCOUNT_ID để tắt tính năng.

Đây là tài khoản local được **ủy quyền cho kênh RPC CoreIoT**, không xác thực người
bấm nút bằng mật khẩu local. MQTT không cung cấp danh tính người bấm. Trên CoreIoT
phải giới hạn quyền gửi RPC đến Device cho quản trị viên; ẩn nút đơn thuần chưa đủ.
Không đưa password/token vào tham số widget.

## 2. Thêm widget trên dashboard

1. Edit dashboard → Add widget → Control widgets → widget có nút gửi RPC.
2. Target device/alias: Device Gateway đang gửi dữ liệu cho bảng Entities.
3. Cấu hình từng nút theo bảng dưới. Dùng two-way RPC, timeout 5000 ms;
   tắt one-way và persistent RPC nếu widget có các lựa chọn này.
4. Add/Apply → Save dashboard → thử ở chế độ xem.

| Nhãn nút | Method | Parameters JSON |
|---|---|---|
| Mở L01 | `openLocker` | `{"locker_id":"L01"}` |
| Mở L02 | `openLocker` | `{"locker_id":"L02"}` |
| Khóa L01 | `lockLocker` | `{"locker_id":"L01"}` |
| Khóa L02 | `lockLocker` | `{"locker_id":"L02"}` |

Nếu Parameters là hàm JavaScript, ví dụ nút Mở L01:

```javascript
return { locker_id: "L01" };
```

Toàn bộ request của nút Mở L01, để đối chiếu:

```json
{"method":"openLocker","params":{"locker_id":"L01"}}
```

## 3. Kết quả và trạng thái

Backend kiểm tra ADMIN/trạng thái, chuyển ngăn sang MAINTENANCE và commit intent
trước khi gửi Serial. Chỉ COMMAND_RESULT đúng lệnh trả UNLOCK_APPLIED/LOCK_APPLIED
mới tạo phản hồi RPC `ok: true, applied: true`. ACK không phải thành công.

```json
{"ok":true,"locker_id":"L01","command_id":"...","status":"APPLIED","applied":true}
```

Thêm cột `l01_admin_action`, `l01_admin_status`, `l02_admin_action`,
`l02_admin_status` vào bảng Entities để thấy UNLOCK/LOCK và PENDING/APPLIED/ERROR.
Cửa thực tế vẫn đọc ở `l01_door`/`l02_door` qua cảm biến, có thể cập nhật ở poll kế tiếp.
UNLOCK_APPLIED chỉ chứng minh điều khiển servo, không chứng minh cửa đã mở;
LOCK_APPLIED không chứng minh chốt cơ khí đã gài.

| error | Cách xử lý |
|---|---|
| `admin_not_provisioned` | Kiểm tra biến ID trỏ đến account role ADMIN và restart Backend |
| `device_offline` | Kiểm tra Central/Node, COM và liveness |
| `kiosk_busy` | Hoàn tất phiên kiosk, về màn hình Home |
| `locker_busy` | Ngăn đang có giao dịch active, cần giải quyết giao dịch |
| `locker_not_empty_or_unavailable` | Ngăn có hàng hoặc trạng thái không cho phép bảo trì |
| `door_not_closed` | Đóng cửa và chờ telemetry CLOSED mới trước khi mở/khóa |
| `command_pending` | Chờ kết quả/timeout của lệnh trước |
| `device_error` | Central/Node từ chối, kiểm tra firmware/thiết bị |
| `device_timeout` | Không có kết quả hợp lệ trong 3 giây, kiểm tra trực tiếp |
| `rpc_payload_conflict` | RPC ID cũ bị dùng lại với nội dung khác; không phát lệnh |

Ngăn **giữ MAINTENANCE sau cả mở và khóa**, không tự cấp cho người gửi hàng và
không thay đổi trạng thái parcel. Việc đưa lại vào khai thác cần quy trình kiểm tra/
reconcile quản trị; UI/API reconcile chưa có. Không dùng các nút này cho nhận hàng;
ngăn OCCUPIED phải đi qua luồng pickup có xác thực.

Request ID của RPC được lưu cùng account trong `admin_commands` để chống phát lại,
kể cả sau restart/cache eviction. CoreIoT cần cấp ID mới cho thao tác mới; nếu server
dùng lại ID đã lưu, Gateway không thực thi lại. Không tự xóa ledger để thử lại lệnh
chưa rõ đã thực hiện hay chưa. Lệnh timeout, Serial lỗi hoặc restart được đánh ERROR
và không tự gửi lại; trạng thái vật lý vẫn phải kiểm tra trực tiếp.

## 4. Kiểm thử

```powershell
.venv\Scripts\python.exe -m pytest backend/tests/test_admin_control.py backend/tests/test_gateway.py -q
.venv\Scripts\python.exe firmware/central-controller/tools/run_host_tests.py --admin-control
```

Demo thật: kiểm tra ngăn trống → Mở L01 → thấy servo/cửa thật → đóng cửa → chờ CLOSED
→ Khóa L01 → xem APPLIED; lặp lại L02. Rút Node và thử lại để chứng minh không báo
thành công giả. Cần lưu minh chứng phần cứng/CoreIoT riêng trước khi nghiệm thu T11.
