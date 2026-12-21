# Gateway PC — T08

Entrypoint bàn giao là `backend.run_demo` với `gateway/engine.py` và `gateway/runtime.py`. Bản merge giữ các adapter `app.py`, `bridge.py`, `central_bridge.py`, `central_device.py` và `run-gateway.ps1` vốn có trên main để bảo toàn khả năng tương thích/kiểm thử. Không chạy hai launcher cùng giữ một cổng Serial.

**Cách chạy hiện tại:** từ root dùng `./run-demo.ps1` để chạy Backend schema v4 và
Gateway chung một tiến trình, COM10, database cũ có backup. Xem [DEMO](../DEMO.md).
Các lệnh cài đặt/Uvicorn thủ công bên dưới dành cho cấu hình chi tiết.

Nút mở/khóa ngăn trống từ Dashboard: xem [hướng dẫn RPC quản trị](../coreiot/DASHBOARD_RPC.md).
Hai method mới `openLocker`/`lockLocker` cần provision ADMIN và nạp Central mới;
khác với `dispatchCommand` dùng intent của phiên kiosk bên dưới.

**Implemented, kiểm thử bằng transport giả; chưa Verified phần cứng/CoreIoT thật.**
Module chạy trong lifespan của cùng FastAPI application; một worker sở hữu Serial
và state machine, MQTT callback chỉ đẩy RPC vào queue hữu hạn. Không mở HTTP server
thứ hai. Gateway mặc định tắt; Backend/simulator cũ vẫn dùng độc lập được.

```text
CoreIoT ← telemetry / RPC response ← Gateway PC ← Serial ← Central ← ESP-NOW ← Node 2
CoreIoT → RPC request             → Gateway PC → Serial → Central → ESP-NOW → Node 2
                                    ↕
                              Backend + SQLite
```

## Đã hiện thực

- Serial `central-v1`: UTF-8 JSON Lines, 115200 baud, tối đa 768 byte/dòng,
  partial timeout 500 ms, bỏ debug/JSON lỗi/trùng key. HELLO/HELLO_ACK, boot fence,
  sequence, heartbeat 1 giây, offline sau 5 giây.
- Tổng hợp L01/L02 trên **một CoreIoT device đại diện Gateway PC**, MQTT Device API.
  Đây là T08; không dùng `v1/gateway/*` hoặc tuyên bố đạt T15.
- RPC `getStatus` gửi GET_STATUS xuống ngăn được chọn, chờ STATUS đúng request,
  ngăn và boot; timeout 3 giây. Không báo snapshot cache là kết quả lệnh mới.
- RPC `dispatchCommand` chỉ gửi intent UNLOCK/LOCK đã có trong Backend, pending,
  thuộc phiên kiosk của kết nối hiện tại. Không tạo quyền mở tùy ý từ cloud.
- Kiosk DEPOSIT/DEPOSIT_CONFIRM gọi service Backend với KIOSK account provision
  tại PC: reserve, intent bền vững, ACK/result/door và hoàn tất theo evidence.
- PICKUP_VERIFY đã nối Backend: App chọn kiện qua pickup-intent, kiosk gửi phòng/TOTP,
  Backend kiểm grant/owner/replay, tạo PICKUP/UNLOCK; PICKUP_CONFIRM dùng proof giữ
  trên PC. Central nhận AUTHORIZED có app_selected trước khi chuyển lệnh xuống Node.
- Ledger `gateway_attempts` ghi trước Serial I/O; không retry UNLOCK/LOCK.
  Restart chặn intent pending cũ. Timeout/disconnect/reboot giữ reservation và đưa
  giao dịch đang chạy vào EXCEPTION/UNKNOWN để reconcile. ACK không là APPLIED;
  snapshot không tạo chu kỳ cửa hoặc giải phóng ngăn UNKNOWN. Ngăn idle AVAILABLE
  báo OPEN/UNKNOWN cũng chuyển UNKNOWN, cần xử lý thực tế trước khi dùng lại.

## Cài đặt và chạy Windows

Chạy từ root repo, **một Uvicorn worker**, không `--reload` khi nối phần cứng.
Chỉ một tiến trình sở hữu COM port và DB này.

```powershell
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r gateway/requirements.txt
.venv\Scripts\python.exe -m backend.manage init
.venv\Scripts\python.exe -m backend.manage create-account --username kiosk-central-1 --role KIOSK
```

Lệnh cuối hỏi password và in account ID. Chỉ thử cloud `getStatus` thì chưa cần
account KIOSK. Gửi hàng cần tạo cư dân qua API Admin trước.

Đặt cấu hình trong terminal chạy Backend; `.env.example` **không tự được load**.
Thay COM5/account ID cho đúng máy. Nhập token bằng prompt ẩn, không đưa vào Git.

```powershell
$env:LOCKER_GATEWAY_ENABLED = '1'
$env:LOCKER_SERIAL_PORT = 'COM5'
$env:LOCKER_KIOSK_ACCOUNT_ID = '3'
$env:COREIOT_MQTT_HOST = 'app.coreiot.io'
$env:COREIOT_MQTT_PORT = '8883'
$env:COREIOT_MQTT_TLS = '1'
$gatewayToken = Read-Host 'CoreIoT device access token' -AsSecureString
$env:COREIOT_ACCESS_TOKEN = [System.Net.NetworkCredential]::new('', $gatewayToken).Password
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

TLS dùng CA hệ thống và kiểm hostname. Nếu tenant chỉ hỗ trợ endpoint 1883, đặt
`COREIOT_MQTT_TLS=0`, `COREIOT_MQTT_PORT=1883` tường minh; không tự fallback. Chưa
kiểm chứng port/TLS tenant cụ thể. Không chạy mock_gateway/Serial Monitor cùng COM.
Central cần [candidate central-v1](../firmware/central-controller/CONTRACT.md), Node
cần cùng codec và provision peer hợp lệ. Gateway không tự chọn MAC/channel/key,
không bật radio. Node tương thích và radio thật chưa được xác nhận trong thay đổi này.

## CoreIoT telemetry và RPC

Publish QoS 1, retain=false vào `v1/devices/me/telemetry`, mỗi 2 giây và khi có event:

| Key | Ý nghĩa |
|---|---|
| `gateway_online`, `central_online` | Liveness PC/Serial |
| `l01_node_id`, `l02_node_id` | Node 2 quản lý cả hai ngăn |
| `l01_online`, `l02_online` | Ngăn có message hợp lệ trong 5 giây |
| `l01_door`, `l02_door` | OPEN/CLOSED/UNKNOWN; offline hiển thị UNKNOWN |
| `l01_state`, `l02_state` | Trạng thái nghiệp vụ từ SQLite |
| `transaction_count` | Số giao dịch COMPLETED |

LWT/shutdown gửi online=false; dashboard cần xét online cùng giá trị trạng thái cuối.
Không gửi room/phone/PIN/password/token hoặc raw request. MQTT queue hữu hạn; offline
không lưu lịch sử telemetry, reconnect gửi snapshot mới. RPC queue tối đa 64, bỏ
retained RPC và RPC cũ từ kết nối trước. Central có ledger command hữu hạn riêng;
không dùng `getStatus` thay polling liên tục.

Subscribe `v1/devices/me/rpc/request/+`, trả kết quả ở
`v1/devices/me/rpc/response/<request_id>`. Gọi server-side **two-way RPC** trên
CoreIoT device, timeout ít nhất 5 giây:

```json
{"method":"getStatus","params":{"locker_id":"L01"}}
```

Chỉ khi Node phản hồi mới trả thành công:

```json
{"ok":true,"locker_id":"L01","door":"CLOSED","node_id":2,"source":"device"}
```

Điều khiển intent Backend đã được phép, ví dụ LOCK sau confirmation/chu kỳ cửa:

```json
{"method":"dispatchCommand","params":{"command_id":"UUID_INTENT_TRONG_BACKEND"}}
```

Worker cũng tự dispatch intent mới của phiên hiện tại. RPC không tạo intent và từ
chối intent đã gửi, intent cũ sau restart hoặc không có phiên kiosk hợp lệ.
`DISPATCHED` chỉ là gửi Serial, `applied:false`; kết quả thực thi phải có
COMMAND_RESULT và được phản ánh trong telemetry/DB. ACK không kết thúc timeout.
Chưa tạo Dashboard T11 hoặc RuleChain T12.

Để demo **điều khiển mở/khóa từ CoreIoT**, đặt
`LOCKER_GATEWAY_AUTO_DISPATCH=0` trước khi chạy Backend. Kiosk vẫn phải tạo giao dịch
và Backend cho phép thao tác trước. Sau RESPONSE ALLOCATED, gọi:

```json
{"method":"dispatchCommand","params":{"locker_id":"L01","action":"UNLOCK"}}
```

Sau khi mở/đóng cửa và nhấn # xác nhận tại kiosk, gọi tương tự với `action: "LOCK"`.
Gateway tìm intent tương ứng trong Backend và từ chối nếu chưa có hoặc đã gửi.
Như vậy CoreIoT thực sự phát lệnh xuống Node mà vẫn giữ quyền quyết định nghiệp vụ
ở Backend. Cần gửi trong thời hạn chờ của kiosk và khi evidence cửa còn mới.
Mặc định `LOCKER_GATEWAY_AUTO_DISPATCH=1` để kiosk vận hành tự động.

API đối chiếu: [ThingsBoard MQTT RPC](https://thingsboard.io/docs/reference/mqtt-api/rpc/),
[Paho Python callbacks v2](https://eclipse.dev/paho/files/paho.mqtt.python/html/).

## Kiểm thử và minh chứng

```powershell
.venv\Scripts\python.exe -m pytest backend/tests/test_gateway.py -q
.venv\Scripts\python.exe -m pytest -q
```

Test dùng fake Serial/MQTT tại boundary: telemetry hai ngăn, RPC đi xuống/response
tương quan, kiosk → mở → chu kỳ cửa → confirm → khóa → COMPLETED, dispatch intent
qua RPC, duplicate/out-of-order/wrong boot, timeout, disconnect, startup fence và
dữ liệu nhạy cảm không lên cloud. Không thay thế HIL/live broker.

Nghiệm thu T08 cần video/log đã che token:

1. Hai ngăn gửi dữ liệu thật lên Latest Telemetry của CoreIoT.
2. Gọi `getStatus` L01/L02, thấy lệnh xuống Node và response thật; rút Node để thấy
   timeout/offline, không báo thành công từ dữ liệu cũ.
3. Gửi hàng kiosk, quan sát intent/ACK/result/cửa và hoàn tất Backend. Với intent
   hợp lệ chưa dispatch, thử `dispatchCommand` và kiểm result từ Node.
4. Rút USB/restart PC giữa giao dịch: reservation giữ nguyên, không phát lại UNLOCK.
   Reconcile theo hiện trạng cơ khí; chưa có UI reconcile.

Chưa tự đánh dấu đạt điểm T08 khi chưa có minh chứng thiết bị/CoreIoT thật.
