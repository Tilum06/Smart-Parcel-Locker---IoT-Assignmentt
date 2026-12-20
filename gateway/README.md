# Gateway PC — v2.0

Module Gateway chạy **trong cùng ứng dụng Python FastAPI + SQLite**, không là server HTTP thứ hai. USB Serial UTF-8 JSON Lines (baud 115200 thử nghiệm) tới **Central ESP32-S3 #1**; Central chuyển ESP-NOW tới **Locker Node #2** điều khiển L01/L02. Gateway route/correlate command, ACK, COMMAND_RESULT, DOOR_EVENT và STATUS; không trực tiếp phân bổ ngăn/chuyển trạng thái nghiệp vụ. MQTT adapter đẩy trạng thái được phép công bố lên CoreIOT, nhận RPC qua Backend auth/service. Không log SĐT, mã phòng, mã nhận, password/token.

## Central USB MVP hiện tại

`app.py` dùng `central_bridge.py`: envelope Central `protocol_version/message_type/source_node_id/target_node_id/request_id/transaction_id/locker_id/boot_id/sequence/payload`, JSON Lines 115200, tối đa 768 byte/dòng, partial timeout 500ms. HELLO/HELLO_ACK ràng buộc Central boot; sequence tăng, HEARTBEAT mỗi giây, mất liveness 5 giây thì reconnect. Gateway gọi service Backend trong cùng tiến trình/database; không đưa bearer hoặc grant token xuống ESP32.

App chọn kiện trước qua `POST /api/v1/me/totp/pickup-intent` (RESIDENT/HTTPS). Intent có hạn 120 giây; đổi kiện cần chờ chu kỳ TOTP kế tiếp để cùng một mã không đổi nghĩa. Kiosk chỉ nhập Room + TOTP. Backend trả đúng kiện đã chọn, không chọn mặc định, kể cả khi chỉ có một kiện.

Runtime hỗ trợ `EnableEspNow` trong `gateway.local.json`: khi bật, `central_device.py` gửi GET_STATUS có challenge, kiểm boot/uptime/sequence rồi cho phép allocation khi cửa CLOSED ổn định 1s. Deposit và Pickup gọi service thật, chỉ dispatch durable intent hiện tại một lần; ACK chưa phải thành công, chỉ Backend evidence hoàn chỉnh mới phát COMPLETED. Khi thiếu Node/cửa chưa sẵn sàng vẫn trả `RESPONSE WAITING_DEVICE`; không cấp ngăn offline hoặc giả kết quả thiết bị. Khi tắt flag, runtime chỉ phục vụ USB như trước. Pickup cần dữ liệu STORED hợp lệ đã có; Gateway không tự seed kiện. Nhấn #/* quay về Home; chọn lại trên App ở chu kỳ mới để thử Pickup lần nữa.

`bridge.py` và phần `kind/link_id` phía dưới là adapter/evidence cũ, không được worker hiện tại dùng. Chưa kiểm tra qua USB vật lý; hai smoke API/Serial ở `backend/tests/test_central_mvp_smoke.py` không thay kiểm thử board.

### Chạy PC

Từ repository root, dùng virtualenv hiện có:

```powershell
.\.venv\Scripts\python.exe -m pip install -r gateway/requirements.txt
.\.venv\Scripts\python.exe -m pytest backend/tests/test_serial_gateway.py -q
.\.venv\Scripts\python.exe -m backend.demo.totp_pickup --locker L02
```

Lệnh demo cuối dùng database/key/tài khoản tạm và thiết bị giả, không mở cổng COM.
Test serial end-to-end chạy bằng:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_serial_gateway.py::test_serial_end_to_end_two_lockers_one_parcel_and_real_evidence -v
```

Khi đã có firmware tương thích, cấu hình **trên PC, ngoài Git**:

- `LOCKER_DB_PATH`: cùng SQLite của Backend.
- Giữ nguyên bốn biến key/key ID đã cấu hình cho enrollment và replay fingerprint;
  không thay key khi restart và không dùng key/tài khoản của simulation.
- `LOCKER_SERIAL_PORT`: cổng COM thật của Central, xác nhận bằng Device Manager.
- `LOCKER_GATEWAY_KIOSK_TOKEN`: bearer của tài khoản **KIOSK** đăng nhập qua API
  HTTPS hiện hữu. Không dùng bearer RESIDENT/ADMIN; không đặt token trên ESP32 hay
  command line/file commit. Token hết hạn thì đăng nhập lại trên PC và restart worker.

Đổi entry point của **ứng dụng duy nhất** từ `backend.main:app` sang
`gateway.app:create_app --factory`, giữ nguyên TLS/trusted proxy configuration:

```powershell
.\.venv\Scripts\python.exe -m uvicorn gateway.app:create_app --factory --workers 1 --host 127.0.0.1 --port 8000 --ssl-certfile <certificate-path> --ssl-keyfile <private-key-path>
```

Các giá trị `<...>` là placeholder, phải thay bằng cấu hình TLS đã có. Nếu dùng
reverse proxy TLS, giữ listener nội bộ và forwarded-header trust đã được cấu hình
an toàn. Không tắt kiểm tra HTTPS, không chạy hai Backend/Gateway trên cùng DB,
không dùng `--reload`/nhiều workers cho cổng Serial vật lý. Đóng Serial Monitor trước.
Thiếu pyserial/config thì entry point báo lỗi; mất USB/node heartbeat thì offline,
không thay bằng thiết bị giả. Opening USB có thể reset board dù đã hạ DTR/RTS;
cần kiểm tra thực tế theo [pySerial API](https://pyserial.readthedocs.io/en/latest/pyserial_api.html).

## Hợp đồng Serial v1 để nối firmware

JSON UTF-8, một object/LF, tối đa **2048 bytes/line**, **115200, 8N1**. Không in debug,
room, OTP, token, password ra Serial/log trong chế độ này. USB là ranh giới thiết bị
cục bộ được tin cậy; không mở forwarding Serial qua mạng. Central phải chỉ nhận
ESP-NOW từ đúng MAC Locker Node đã provision; Node chỉ nhận từ MAC Central.

Mọi input dưới đây mang `link_id` UUID do PC cấp. UUID phải là chuỗi canonical
lowercase. `node_id=2`, `locker_id` chỉ `L01`/`L02`. Node giữ `boot_id` UUID mới mỗi
lần boot, `uptime_ms` monotonic 64-bit và sequence tăng cho các event. Central
không thay boot/sequence/uptime của Node bằng thời gian nhận/gửi lại.

| Hướng / `kind` | Trường ngoài `kind` và `link_id` |
|---|---|
| PC → Central `hello` | `version:1`, `node_id:2`; Central chuyển challenge xuống Node |
| Node → PC `ready` | `node_id:2`, `boot_id`, `uptime_ms`, `sequence`, `doors:{L01:CLOSED/OPEN/UNKNOWN,L02:...}` |
| Node → PC `node_status` | Cùng trường với `ready`; gửi mỗi 1 giây, chỉ heartbeat/snapshot, không thay door events |
| Central → PC `verify` | `request_id` UUID, `room_code` chuỗi số (giữ số 0 đầu), `totp` chuỗi đúng 6 chữ số |
| Central → PC `select` | `request_id`, `flow_id`, `parcel_id` từ kết quả xác thực |
| Central → PC `confirm` | `request_id`, `flow_id`; chỉ sau khi người dùng xác nhận đã lấy hàng |
| Central → PC `status` | `request_id`, `flow_id`; poll mỗi giây trong quá trình pickup |
| PC → Central `kiosk_result` | `request_id`, HTTP-equivalent `status`, `body` đã loại secret/token |
| PC → Central `error` | `request_id` (có thể null), `status`, `detail` cố định đã redact |
| PC → Node `command` | `node_id`, `boot_id`, `command_id`, `transaction_id`, `locker_id`, `action:UNLOCK/LOCK`, `deadline_uptime_ms` |
| Node → PC `device_event` | `node_id`, `boot_id`, `event_id`, `transaction_id`, `locker_id`, `sequence`, `uptime_ms`, `event_kind`, `door`, `command_id` khi có |
| PC → Central `event_result` | `event_id`, `ok:true` sau khi backend đã nhận event |

`ready` phải trả lời challenge mới trong 2 giây; PC dùng mốc gửi challenge và
uptime Node để quy đổi thời điểm event sang Unix time, không coi thời điểm nhận
gói cũ là thời điểm cửa vừa đổi. Uptime không được quay vòng 32-bit trong một boot;
Node phải mở rộng counter nếu framework chỉ cung cấp `millis()` 32-bit.
Event/status trễ hơn 5 giây hoặc sai link/boot bị từ chối. Đây là giới hạn demo
chưa đo trên hardware; cần kiểm tra latency trước khi sử dụng thật.

Kết quả `verify` thành công (`status:201`) gồm `flow_id`, `expires_at`, `parcels`
(mỗi phần tử có `parcel_id`, `locker_id`, `requested_size`). Không chứa resident
secret, bearer hoặc authorization token. Grant tồn tại 60 giây để chọn **một**
parcel. Retry mutation giữ nguyên `request_id` và payload; lần thao tác mới tạo
UUID mới. Đổi payload cùng UUID bị backend từ chối. Restart Gateway không khôi
phục keypad flow; không tự replay UNLOCK cũ. Lấy hàng dở dang phải kiểm tra thủ
công theo lifecycle hiện có, không sửa SQL để ép COMPLETED/AVAILABLE.

### State machine cần nối trên Central/Node khi source được cung cấp

1. Central thu mã phòng số → OTP 6 chữ số → gửi `verify`. Xóa OTP khỏi buffer sau
   khi xử lý; chỉ giữ tạm nếu cần retry cùng request, không log hoặc lưu flash.
2. Hiển thị lỗi khi `status>=400`; không gửi command servo trực tiếp. Với `201`,
   chỉ hiển thị parcel choices do backend trả về. Một parcel thì có thể chọn ngay;
   nhiều parcel thì chọn L01/L02, rồi gửi `select` đúng parcel ID tương ứng.
3. Sau `select` thành công, hiển thị ngăn đang mở. PC mới phát durable `UNLOCK`.
   Central chỉ route command tới Node, không tự tạo command hoặc xác nhận thành công.
4. Node kiểm peer MAC, link, boot, locker, command ID, deadline; deduplicate command
   ID để servo không chạy lại do gói lặp. Gửi ACK riêng; chỉ gửi UNLOCK_APPLIED sau
   thao tác servo thành công. Không chuyển ACK thành actuation result.
5. MC-38 debounce phát DOOR_OPEN rồi DOOR_CLOSED đúng transaction/boot, sequence
   tăng. Người dùng bấm xác nhận → Central gửi `confirm`. Thứ tự confirm trước/sau
   cửa đóng đều được lifecycle hiện tại kiểm tra.
6. Backend tạo `LOCK` khi có confirm và CLOSED mới. Node kiểm **lại cửa CLOSED ổn
   định ngay trước chuyển servo**; OPEN/UNKNOWN/hết deadline phải trả ERROR, không
   chạy servo. LOCK_APPLIED báo thao tác, không giả tín hiệu chốt đã gài.
7. Central poll `status` đến `completed:true`; không hiển thị đã lấy thành công từ
   ACK, người dùng bấm confirm, hay chỉ cửa đóng.

`event_kind`: ACK, UNLOCK_APPLIED, LOCK_APPLIED, DOOR_OPEN, DOOR_CLOSED, SENSOR,
ERROR, OFFLINE. `door`: OPEN/CLOSED/UNKNOWN; DOOR_OPEN/CLOSED phải khớp snapshot.
MC-38 không phải latch sensor. Gateway không tự tạo door hoặc servo events.
Lệnh chỉ gửi một lần trên một kết nối, hết 5 giây chưa có kết quả thì fail closed;
đứt USB, node reboot hoặc mất heartbeat >5 giây cũng không tự mở lại. Việc reconnect
chỉ đánh online ngăn idle CLOSED, cùng boot và state AVAILABLE/OCCUPIED; không tự
reconcile UNKNOWN/EXCEPTION hay boot mới với dữ liệu cũ.

## Blocker phần cứng và wiring

Cần source/project PlatformIO **Locker Node đang dùng**, xác nhận Central ở
`4847f33` có đúng bản đang chạy, board revision, MAC/channel cùng PMK/LMK đã
provision ngoài Git, hai góc/pulse LOCK/UNLOCK đã đo cho mỗi servo, polarity/debounce
MC-38 và wiring đã kiểm chứng. Không thể suy ra từ `.pio/*.bin` hay mặc định thư viện.

Pinout Central trong `feat/central-controller:firmware/central-controller/include/pin_config.h`:
SCK=GPIO10, MOSI=17, RST=21, DC=18, CS=38 (hoặc -1 với module không CS), keypad
rows={5,6,7,8}, cols={9,1,2,4}; không có BL GPIO, tài liệu ghi BL/VCC 3.3V **theo
module đã kiểm tra**. Đây là mapping hiện có ở branch kia, không phải GPIO mới
được chọn trong task này; hardware/PINOUT.md ở branch đó ghi chưa Verified trên board.

Theo [hardware/README.md](../hardware/README.md), **chỉ là đề xuất chưa chốt**:
servo L01 D4/GPIO7, servo L02 D6/GPIO9, MC-38 L01 A3/GPIO4, MC-38 L02 A0/GPIO1.
Không dùng bảng này để flash/đấu signal trước khi xác nhận pinout board thật.

Wiring nguồn đã nêu trong thiết kế: hai servo dùng **5V ngoài**, GND nguồn nối
chung GND Locker Node, tín hiệu nối GPIO đã xác nhận; không cấp motor từ GPIO/3V3.
MC-38 NC giữa GPIO đã xác nhận và GND, INPUT_PULLUP + debounce; phải kiểm polarity
bằng cửa thật. Central nối PC bằng USB data; liên kết Central–Node là ESP-NOW,
không có dây UART giữa hai board. Nguồn 5V–2A hiện có phải đo dưới tải hai servo.

## Trình tự test vật lý sau khi gỡ blocker

1. Xác nhận pinout/source ở trên; test từng servo không tải, đo góc, rồi gắn chốt.
   Test MC-38 OPEN/CLOSED, GND chung, điện áp và dòng tải; chưa nối đến DB đang dùng.
2. Build hai project PlatformIO từ source thật; flash đúng board, cấu hình đúng peer
   MAC/channel, USB JSONL 115200. Đảm bảo Serial Monitor đã đóng. Hiện `pio run -d
   firmware/central-controller` và tương tự Locker Node bị chặn vì thiếu platformio.ini.
3. Chạy một Backend/Gateway trên PC với DB demo riêng, key hiện hữu, KIOSK bearer
   và TLS. Xác nhận hello/ready, hai snapshot CLOSED và liveness, không có UNLOCK
   tự chạy khi khởi động. Không gán AVAILABLE từ STATUS nếu cần reconcile cơ khí.
4. Gửi hai parcel bằng API deposit hiện hữu (L01 rồi L02); đi qua UNLOCK_APPLIED,
   MC-38 mở/đóng thật, deposit confirmation, LOCK_APPLIED. Kiểm tra cả hai STORED.
5. App Live trên HTTPS đăng nhập/enroll/activate resident đúng phòng; đợi bước 30s
   kế tiếp vì activation đã consume OTP hiện tại. Kiểm tra notification/parcel list.
6. Trên kiosk nhập phòng + OTP hiện tại, xem L01/L02, chọn một parcel. Quan sát chỉ
   servo ngăn đó UNLOCK. Lấy hàng, mở/đóng cửa thật và xác nhận trên keypad. Chỉ
   sau LOCK_APPLIED/status completed mới báo thành công; ngăn còn lại vẫn STORED.
7. Lặp với mã sai, mã bước cũ và mã đã dùng: không servo nào được chạy. Thử UUID
   retry: chỉ một grant/transaction/command. Hai resident trùng phòng và cùng mã
   phải báo ambiguous_resident, không tự chọn người theo parcel.
8. Thử không mở cửa, chưa đóng cửa, chưa confirm, giữ ACK nhưng bỏ actuation result,
   ngắt USB và restart Node giữa giao dịch: không được COMPLETED hay tự UNLOCK lại.
   Reconnect sau lỗi cần kiểm tra/reconcile thủ công; không ép trạng thái trong DB.

Chưa thực hiện các bước vật lý này; bộ test chỉ kiểm tra Backend + fake serial/node
và pyserial loopback. Không có kiểm chứng ESP-NOW, GPIO, servo, MC-38 hoặc màn hình.
