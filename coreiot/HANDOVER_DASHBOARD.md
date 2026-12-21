# Bàn giao CoreIoT: nút khóa, Rule Chain và notification

## 1. Mục tiêu và hiện trạng

Người nhận tiếp tục trên Dashboard **Smart Parcel Locker hiện có**, gồm bảng Entities,
hai nút Mở L01/Mở L02 và bảng Alarms. Không cần dựng lại Dashboard.

Ảnh người bàn giao cung cấp cho thấy Central=true, Node=false, cửa và trạng thái
hai ngăn UNKNOWN. Đây là trạng thái hiển thị tại thời điểm chụp; chưa xác nhận
mapping cột Node, hoạt động RPC hoặc các quy tắc alarm/notification phía server.

Đầu việc cần hoàn thành:

1. Thêm Khóa L01 và Khóa L02, hiển thị được kết quả lệnh.
2. Tạo Rule Chain giám sát mất kết nối và lỗi hai ngăn.
3. Cho alarm xuất hiện trong bảng Alarms hiện tại.
4. Gửi thông báo web cho người quản trị; email là phần bổ sung nếu tenant hỗ trợ.
5. Kiểm thử, export cấu hình và ghi nhận kết quả thực tế.

Hướng dẫn dựa trên source Gateway của checkout hiện tại và ảnh giao diện CoreIoT
v4.3.1.9. Các bước Rule Engine/Notification Center tham khảo tài liệu ThingsBoard;
chưa thao tác trực tiếp trên tenant CoreIoT. Tên trường, node và kênh khả dụng cần
đối chiếu trong giao diện thực tế, không xem đây là bằng chứng đã cấu hình thành công.

## 2. Phân công và thông tin phải nhận trước

| Phạm vi | Người nhận CoreIoT | Người bàn giao |
|---|---|---|
| Dashboard, alias, widget, Rule Chain, notification | Thực hiện và export | Cấp quyền, xác nhận yêu cầu |
| Backend, Gateway, firmware | Báo lỗi kèm evidence; thống nhất trước khi đổi | Giữ đầu mối sửa code và nạp firmware |
| Kiểm thử thật | Theo dõi UI, alarm, notification | Vận hành PC, Central, Node và cửa |

Điền bảng này trước buổi bàn giao:

| Mục | Giá trị thực tế |
|---|---|
| Link Dashboard Smart Parcel Locker | … |
| Tên và ID Device Gateway | … |
| Tên alias bảng Entities/nút RPC đang dùng | … |
| Device Profile và Rule Chain đang nhận dữ liệu Device | … |
| Tên tài khoản người nhận, quyền chỉnh sửa/RPC | … |
| Người nhận thông báo web; email nếu có | … |
| Branch, commit nền và thay đổi local cần chuyển giao | … |
| Máy chạy Gateway, COM port và người vận hành | … |
| Ngày kiểm thử và người xác nhận | … |

Quyền chỉnh sửa Dashboard không tự chứng minh có quyền gửi RPC hoặc sửa Rule Chain.
Người bàn giao cấp đúng quyền cần dùng trên tenant. Token Device chuyển qua kênh
riêng, không ghi trong tài liệu, ảnh, widget, Git hoặc thông báo.

Trước chỉnh sửa, export Dashboard và các Rule Chain sẽ tác động; ghi lại cấu hình
notification hiện có. Nếu chưa biết cấu hình nào đang chạy, kiểm tra trước khi thêm
để tránh hai luồng cùng tạo một loại alarm hoặc cùng gửi thông báo.

## 3. Chạy hệ thống để người nhận kiểm tra

Người chỉ chỉnh UI có thể dùng Gateway đang được người bàn giao vận hành. Không
chạy thêm một tiến trình tranh COM port hoặc cùng đăng nhập MQTT bằng token Device.

Nếu chuyển sang máy Windows khác, cài Python phù hợp theo README Backend, mở
PowerShell ở root repo và chuẩn bị môi trường nếu chưa có:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r gateway/requirements.txt
.\run-demo.ps1 -Check
```

`-Check` không kết nối phần cứng và không chứng minh MQTT đã chạy. Sau khi người
phụ trách cung cấp database/cấu hình cần thiết và nạp firmware tương thích:

```powershell
.\run-demo.ps1
```

Mặc định COM10, API port 8000. Đổi COM khi cần:

```powershell
.\run-demo.ps1 -SerialPort COM7
```

Launcher hỏi Device Access Token bằng prompt ẩn nếu thiếu; Backend và Gateway chạy
chung một tiến trình. Đóng Serial Monitor và server cũ trước. Dừng bằng Ctrl+C.
File `gateway/.env.example` là tài liệu cấu hình, không tự được load.

Gateway mặc định TLS, port 8883. Nếu tenant dùng endpoint khác, người bàn giao phải
cung cấp cấu hình đã kiểm chứng. Không tự đổi sang kết nối không TLS để thử lỗi.
Database và cấu hình khóa Backend chuyển riêng theo [DEMO](../DEMO.md), không tạo
khóa mới thay thế cấu hình của database đang sử dụng.

Kiểm tra tại Entities → Devices → Device Gateway → Latest telemetry:

| Key | Kiểu/ý nghĩa | Dùng cho |
|---|---|---|
| `gateway_online` | Boolean | Trạng thái tiến trình Gateway khi message đến được cloud |
| `central_online` | Boolean | Central còn dữ liệu Serial hợp lệ |
| `l01_online`, `l02_online` | Boolean | Liveness từng ngăn |
| `l01_node_id`, `l02_node_id` | Số | Mapping Node quản lý ngăn |
| `l01_door`, `l02_door` | OPEN/CLOSED/UNKNOWN | Cảm biến cửa |
| `l01_state`, `l02_state` | Chuỗi trạng thái Backend | Trạng thái nghiệp vụ |
| `l01_admin_action`, `l02_admin_action` | UNLOCK/LOCK; có thể chưa có | Thao tác quản trị gần nhất |
| `l01_admin_status`, `l02_admin_status` | PENDING/APPLIED/ERROR; có thể chưa có | Kết quả thao tác quản trị gần nhất |
| `transaction_count` | Số | Tổng giao dịch COMPLETED trong DB hiện tại |

Gateway gửi snapshot khoảng 2 giây/lần và khi có event; liveness ngăn hết hạn sau
khoảng 5 giây không có dữ liệu hợp lệ. Timestamp telemetry phải tiếp tục cập nhật.
LWT/shutdown có thể chỉ chứa các cờ online, không chứa toàn bộ trạng thái.

Cột **Node** trong ảnh phải mở cấu hình để xác nhận đang lấy key nào; source không
có key tổng hợp tên `node_online`. Nếu cần rõ ràng, hiển thị hai cột Online L01/L02.
Hai ngăn hiện cùng Node 2, không tạo hai Device thật chỉ vì có hai hàng/ngăn.

## 4. Thêm nút Khóa L01 và Khóa L02

### 4.1. Kiểm tra điều kiện

Code đã có `openLocker` và `lockLocker`. Thêm hai widget không cần sửa code.
Điều kiện thao tác quản trị:

- Gateway có cấu hình ID tài khoản local role ADMIN.
- Central và Node chạy firmware tương thích source hiện tại.
- Ngăn online, cửa CLOSED, trạng thái AVAILABLE hoặc MAINTENANCE.
- Không có giao dịch active, không có lệnh quản trị đang chờ, kiosk ở Home.

Nếu chưa có ADMIN, người phụ trách Backend tạo bằng:

```powershell
.venv\Scripts\python.exe -m backend.manage create-account --username coreiot-admin --role ADMIN
```

Đặt ID thật trong terminal khởi chạy rồi restart server, ví dụ:

```powershell
$env:LOCKER_COREIOT_ADMIN_ACCOUNT_ID = '4'
.\run-demo.ps1
```

Không tạo thêm account nếu đã có account phù hợp. Không thay đổi
`LOCKER_GATEWAY_AUTO_DISPATCH` cho hai nút quản trị này.

### 4.2. Thao tác trên Dashboard

1. Mở Smart Parcel Locker → **Edit mode**.
2. Mở cấu hình nút Mở L01 hiện tại; ghi lại target Device/alias, method, parameters,
   timeout và cách hiển thị response. Xác nhận method thực tế trước khi sao chép.
3. Dùng Duplicate/Copy widget nếu giao diện có; nếu không, thêm cùng loại nút RPC.
4. Đổi tên nút thành **Khóa L01**.
5. Giữ target là đúng Device Gateway đang nhận telemetry.
6. Đặt method **`lockLocker`** và Parameters JSON:

```json
{"locker_id":"L01"}
```

Nếu ô Parameters yêu cầu hàm JavaScript, dùng thân hàm:

```javascript
return { locker_id: "L01" };
```

7. Chọn two-way RPC, timeout 5000 ms hoặc lớn hơn; tắt one-way/persistent nếu có.
8. Save/Apply widget; đặt nút cạnh Mở L01.
9. Lặp lại cho **Khóa L02**, parameters `{"locker_id":"L02"}`.
10. Save Dashboard, thoát Edit mode và mở lại để xác nhận đã lưu.

Request đầy đủ để đối chiếu; không dán toàn bộ object này vào ô chỉ nhận params:

```json
{"method":"lockLocker","params":{"locker_id":"L01"}}
```

Không gọi `dispatchCommand` cho nút Khóa quản trị này. Method đó dùng intent nghiệp
vụ đã được Backend cho phép, không có cùng ý nghĩa với `lockLocker`.

### 4.3. Hiển thị kết quả lệnh

Trong bảng Entities, thêm các cột latest telemetry:

- Lệnh L01 → `l01_admin_action`; Kết quả L01 → `l01_admin_status`.
- Lệnh L02 → `l02_admin_action`; Kết quả L02 → `l02_admin_status`.

Chưa có key thì hiển thị “Chưa có lệnh”, không mặc định APPLIED. PENDING dùng màu
vàng, APPLIED xanh, ERROR đỏ. Các màu này là đề xuất cấu hình UI.

Response thành công có dạng:

```json
{"ok":true,"locker_id":"L01","command_id":"...","status":"APPLIED","applied":true}
```

Chỉ hiển thị “Đã thực thi lệnh khóa” khi có kết quả hợp lệ. ACK MQTT, HTTP thành
công hoặc widget hết loading chưa chứng minh servo đã chạy. `LOCK_APPLIED` cũng
không chứng minh chốt cơ khí đã gài; cảm biến chỉ đo cửa.

**Khóa không tự đóng cánh cửa.** Người vận hành phải đóng cửa, chờ CLOSED mới bấm.
Sau mở hoặc khóa quản trị, ngăn giữ MAINTENANCE. Chưa có UI/API reconcile đưa lại
khai thác; báo người phụ trách Backend xử lý quy trình đó, không sửa DB để ép demo.

Lỗi thường gặp:

| Lỗi | Kiểm tra |
|---|---|
| `admin_not_provisioned` | ID ADMIN và tiến trình đã restart chưa |
| `device_offline` | Nguồn Node, Serial Central và dữ liệu liveness |
| `door_not_closed` | Đóng cửa và đợi cảm biến cập nhật |
| `kiosk_busy`, `locker_busy` | Phiên kiosk/giao dịch chưa kết thúc |
| `locker_not_empty_or_unavailable` | Trạng thái không đủ điều kiện quản trị |
| `command_pending`, `busy` | Lệnh trước còn đang chờ |
| `device_error`, `device_timeout` | Kiểm tra phần cứng/log; không bấm lặp liên tục |
| `rpc_payload_conflict` | RPC ID bị dùng lại; không xóa ledger lệnh để thử lại |

## 5. Thiết kế Rule Chain

### 5.1. Danh sách alarm cần làm

Các tên dưới đây là **quy ước bàn giao đề xuất**, dùng giống nhau ở Create/Clear,
Notification Center và checklist. Originator của các alarm là Device Gateway;
phân biệt hai ngăn bằng alarm type và details.

| Alarm type | Severity đề xuất | Tạo khi | Xóa khi |
|---|---|---|---|
| `SPL_GATEWAY_INACTIVE` | CRITICAL | Device hết thời gian inactivity | Có Activity Event mới |
| `SPL_CENTRAL_OFFLINE` | MAJOR | `central_online === false` | `central_online === true` |
| `SPL_L01_OFFLINE` | MAJOR | `l01_online === false` | `l01_online === true` |
| `SPL_L02_OFFLINE` | MAJOR | `l02_online === false` | `l02_online === true` |
| `SPL_L01_FAULT` | MAJOR | L01 online và state FAULT | L01 online, có state hợp lệ khác FAULT |
| `SPL_L02_FAULT` | MAJOR | L02 online và state FAULT | L02 online, có state hợp lệ khác FAULT |
| `SPL_L01_ADMIN_ERROR` | WARNING | `l01_admin_status === "ERROR"` | Lệnh mới L01 đạt APPLIED |
| `SPL_L02_ADMIN_ERROR` | WARNING | `l02_admin_status === "ERROR"` | Lệnh mới L02 đạt APPLIED |

Không tự xóa lỗi khi thiếu key, mất mạng hoặc chỉ mới PENDING. MAINTENANCE là trạng
thái dự kiến sau thao tác quản trị, không coi là FAULT. UNKNOWN có thể thêm alarm
riêng sau khi chốt cách xử lý startup, tránh cảnh báo nhiễu ngay lúc khởi động.

Alarm lỗi quản trị ở đây theo dõi **kết quả gần nhất**, không phải audit từng lệnh.
Telemetry chưa có command ID; nhiều lệnh ERROR liên tiếp có thể chỉ cập nhật một
alarm active. Muốn thông báo đúng từng lệnh cần bổ sung dữ liệu sự kiện/correlation
ở Gateway, nằm ngoài phạm vi cấu hình Dashboard.

### 5.2. Nối vào luồng hiện tại

1. Vào **Rule chains**, tìm chain đang thực sự nhận dữ liệu của Device Gateway.
2. Export cấu hình chain đó trước khi sửa. Không mặc định chain tên Root là chain
   đang được Device/Profile sử dụng.
3. Tạo chain con **SPL Monitoring**, thêm Message Type Switch ở đầu chain.
4. Trong chain đang chạy, thêm nhánh đến SPL Monitoring cho đúng Device Gateway.
   Dùng bộ lọc originator/Device có sẵn của tenant. Nếu dùng Script Filter theo
   `metadata.deviceName`, phải kiểm tra metadata thực tế bằng debug trước; không
   giả định event inactivity có cùng metadata với telemetry.
5. Chỉ nối nhánh sau khi test bộ lọc nhận đúng Device và bỏ qua Device khác. Nếu
   node không lọc được ID trực tiếp, nhờ người quản trị tenant cấu hình lookup/enrich
   originator để kiểm tra ID; không đưa toàn bộ Device của tenant vào chain thử.
6. Giữ nhánh Save Timeseries và xử lý RPC hiện có. Nhánh giám sát chạy song song,
   không thay thế hoặc đưa thông điệp alarm trở lại đầu luồng telemetry.
7. Đưa cả Post telemetry, Activity Event và Inactivity Event của đúng Device vào
   chain giám sát. Kiểm tra tên relation tương ứng trong Message Type Switch.

Sơ đồ cấu hình:

```text
Luồng hiện tại → vẫn lưu telemetry/xử lý nghiệp vụ như trước
             └→ lọc Device Gateway → SPL Monitoring → Message Type Switch
                   Post telemetry → các nhánh CENTRAL/L01/L02/FAULT/ADMIN_ERROR
                   Inactivity Event → Create SPL_GATEWAY_INACTIVE
                   Activity Event   → Clear SPL_GATEWAY_INACTIVE
```

Nếu node Rule Chain có tùy chọn forward message sang chain tiếp theo thì kiểm tra
cách hoạt động trước khi nối. Không đổi default chain của Device sang chain chỉ
có alarm vì có thể làm mất đường lưu telemetry.

### 5.3. Cấu hình chi tiết mẫu: L01 offline

Chọn ngôn ngữ **JavaScript** cho các Script Filter dưới đây; nội dung là thân hàm.

Tạo Filter `L01 online key present`:

```javascript
return typeof msg.l01_online === "boolean";
```

- Post telemetry → filter này.
- True → filter `L01 offline?` bên dưới.
- False → kết thúc nhánh; không xóa alarm từ message thiếu key.

```javascript
return msg.l01_online === false;
```

Tạo hai action node:

| Node | Cấu hình |
|---|---|
| Create L01 offline | Create alarm; type `SPL_L01_OFFLINE`, severity MAJOR |
| Clear L01 offline | Clear alarm; type `SPL_L01_OFFLINE` |

Nối True của `L01 offline?` → Create; False → Clear. Nếu UI có tùy chọn dùng alarm
data từ message, để tắt và dùng type/severity cố định ở node.

Details builder của Create, nếu UI yêu cầu script:

```javascript
return {
  locker_id: "L01",
  online: msg.l01_online,
  description: "Khong nhan duoc du lieu hop le tu ngan L01"
};
```

Clear có thể dùng `return {};` nếu bắt buộc khai báo details builder. Không đưa raw
request, token hoặc thông tin cư dân vào details.

Test bằng chức năng test script nếu có: false → nhánh Create; true → Clear;
message thiếu key → dừng. Kiểm tra dữ liệu thực là boolean, không phải chuỗi
`"false"`. Không sửa biểu thức bằng `!msg.l01_online` vì sẽ coi cả thiếu key là lỗi.

Create alarm cập nhật alarm active cùng originator/type thay vì tạo bản mới mỗi
snapshot. Clear alarm phải dùng đúng type. Tham khảo
[Create alarm](https://thingsboard.io/docs/paas/eu/reference/rule-engine/nodes/action/create-alarm/)
và [Clear alarm](https://thingsboard.io/docs/edge/pe/reference/rule-engine/nodes/action/clear-alarm/).

### 5.4. Nhân bản cho Central/L02/FAULT/ADMIN_ERROR

- Central: thay `l01_online` bằng `central_online`, type `SPL_CENTRAL_OFFLINE`.
- L02: thay bằng `l02_online`, type `SPL_L02_OFFLINE`, details locker L02.
- Mỗi nhánh nhận bản telemetry gốc riêng, không nối tiếp sau Create alarm của
  nhánh khác vì message lúc đó có thể đã chuyển thành object alarm.

Ví dụ nhánh FAULT L01: filter kiểm tra đủ dữ liệu trước:

```javascript
return msg.l01_online === true &&
  typeof msg.l01_state === "string" &&
  ["AVAILABLE", "RESERVED", "DEPOSITING", "OCCUPIED", "COLLECTING", "MAINTENANCE", "UNKNOWN", "FAULT"].indexOf(msg.l01_state) >= 0;
```

True → filter `return msg.l01_state === "FAULT";`, rồi True → Create FAULT,
False → Clear FAULT. False ở filter kiểm tra dữ liệu → dừng. Tập state phải đối
chiếu Backend nếu nhóm bổ sung trạng thái mới; UNKNOWN chỉ cho biết chưa xác định,
không chứng minh ngăn đã sẵn sàng khai thác.

Nhánh ADMIN_ERROR L01 có hai filter độc lập cùng nhận telemetry gốc:

```javascript
// True → Create SPL_L01_ADMIN_ERROR; False → dừng.
return msg.l01_admin_status === "ERROR";
```

```javascript
// True → Clear SPL_L01_ADMIN_ERROR; False → dừng.
return msg.l01_admin_status === "APPLIED";
```

Lặp lại với prefix l02. Không nối False của filter ERROR thẳng vào Clear vì
PENDING/missing key chưa chứng minh lỗi đã được khắc phục.

### 5.5. Gateway mất mạng: dùng inactivity

Không chỉ dựa vào `gateway_online === false`: khi PC mất mạng hoặc mất nguồn,
message mới không chắc đến được cloud; giá trị true cũ có thể vẫn hiển thị.

1. Mở Device Gateway → Attributes → scope Server.
2. Nếu tenant hỗ trợ cơ chế ThingsBoard tương ứng, đặt `inactivityTimeout` kiểu
   Integer = **15000** (ms), làm ngưỡng demo đề xuất. Ghi lại giá trị cũ trước khi đổi.
3. Trong Message Type Switch, Inactivity Event → Create `SPL_GATEWAY_INACTIVE`,
   Activity Event → Clear cùng type.
4. Kiểm tra event thực sự tới chain. Nếu Device chưa từng hoạt động, cho Device
   gửi dữ liệu trước khi thử mất kết nối.
5. Ngắt Internet của PC hoặc dừng Gateway. Chờ hơn ngưỡng và thời gian quét của
   server; không cam kết alarm xuất hiện đúng giây thứ 15.
6. Kết nối lại; alarm chỉ clear khi nền tảng nhận activity mới.

Đây là timeout đề xuất cho demo, cần chốt lại khi vận hành. Cấu hình thuộc tính và
event tham khảo [Device inactivity alarm](https://thingsboard.io/docs/recipes/device-inactivity-alarm/);
phải kiểm tra tenant CoreIoT thực tế có áp dụng giá trị/event này.

Không tự động clear các alarm Central/Node/FAULT chỉ vì Gateway hoạt động lại;
chờ telemetry của từng nhánh chứng minh điều kiện clear tương ứng.

## 6. Hiển thị alarm trên Dashboard hiện có

1. Mở Dashboard → Edit mode → sửa widget **Alarms** đang có.
2. Kiểm tra nguồn entity/alias là Device Gateway, cùng Device bảng Entities/RPC.
3. Hiển thị các trường: Created time, Originator, Type, Severity, Status; thêm
   Details hoặc action xem details nếu widget hỗ trợ.
4. Khi demo, chọn time window đủ rộng và bỏ các filter type/severity không cần
   thiết để tránh alarm có trong Device nhưng không xuất hiện trong widget.
5. Kiểm tra cả active và cleared khi nghiệm thu; khi vận hành có thể lọc active.
6. Save Dashboard. Tạo một alarm thử và mở cả Device → Alarms để đối chiếu.

ACK alarm nghĩa là người vận hành đã nhận biết, không phải lỗi đã hết. Clear do
quy tắc phục hồi là bước riêng. Không dùng thao tác clear tay để thay cho kiểm thử
điều kiện phục hồi; message sau có thể tạo lại alarm nếu lỗi vẫn còn.

## 7. Cấu hình notification

### 7.1. Phạm vi

Mục tiêu bắt buộc là **notification web trong CoreIoT**, xem ở chuông hoặc
Notification Center. Email chỉ nghiệm thu khi tenant có cấu hình kênh gửi hoạt động.
Push vào app Expo của dự án cần tích hợp Backend/Mobile riêng, không được tính là
đã có chỉ vì notification web hoạt động.

### 7.2. Cấu hình người nhận và template

1. Vào **Notification center** → phần Recipients/Người nhận.
2. Tạo nhóm **SPL Operators**, chọn tài khoản quản trị thực sự được giao theo dõi.
3. Vào Templates, tạo **SPL Alarm Open**, bật kênh Web nếu tenant cung cấp.
4. Đặt tiêu đề và nội dung, ví dụ:

```text
Tiêu đề: Smart Parcel Locker — Có cảnh báo mới
Nội dung: Hệ thống ghi nhận cảnh báo. Mở Dashboard Smart Parcel Locker,
xem loại cảnh báo, ngăn liên quan và trạng thái thiết bị trước khi xử lý.
```

5. Chèn alarm type, severity, tên Device và link Dashboard bằng bộ chọn biến của
   giao diện nếu hỗ trợ. Preview bằng alarm mẫu; không tự đoán tên placeholder.
6. Tạo template **SPL Alarm Cleared**: “Cảnh báo đã được xóa theo điều kiện phục hồi.
   Kiểm tra trạng thái mới nhất trên Dashboard trước khi tiếp tục vận hành.”

### 7.3. Tạo quy tắc gửi

1. Trong Notification center → Rules → Add rule.
2. Đặt tên **SPL New Alarm**, chọn trigger **Alarm**.
3. Chọn sự kiện **Alarm created**; không chọn mọi cập nhật alarm.
4. Chọn originator Device Gateway và danh sách type `SPL_*` ở mục 5.1, nếu UI cho
   phép các bộ lọc đó. Không áp dụng rộng toàn tenant mà chưa kiểm tra người nhận.
5. Chọn template SPL Alarm Open và recipient SPL Operators.
6. Chọn gửi ngay một lần; tắt lặp/escalation nếu chưa có yêu cầu vận hành khác.
7. Tạo rule **SPL Alarm Cleared**, trigger Alarm cleared, cùng Device/type/người nhận,
   dùng template SPL Alarm Cleared.
8. Rà các notification rule mặc định: nếu đã gửi cùng sự kiện cho cùng người,
   điều chỉnh phạm vi hoặc rule mới để tránh gửi trùng; không tắt rule tenant khác
   khi chưa rõ tác động.
9. Save, bật Enabled nếu có, rồi tạo một alarm mới để kiểm thử.

Luồng mong muốn: telemetry/event → Rule Chain tạo alarm → Notification Center
gửi theo sự kiện tạo/xóa → người nhận xem thông báo. Cấu hình recipient, template,
rule và sự kiện tham khảo [Notification Center](https://thingsboard.io/docs/user-guide/notifications/)
và [Rule triggers](https://thingsboard.io/docs/paas/reference/notification-system/rule-triggers/).
Các kênh thực tế phụ thuộc tenant và cấu hình dịch vụ gửi.

### 7.4. Không gửi lặp mỗi 2 giây

Gateway tiếp tục publish khi lỗi còn tồn tại; alarm có thể liên tục Updated.
Notification chỉ gửi khi Created và Cleared. Nếu tenant thiếu Alarm notification
trigger nhưng có action gửi thông báo trong Rule Chain, chỉ dùng action đó sau
output **Created** và **Cleared**, không nối từ Updated hoặc trực tiếp mọi telemetry.
Chỉ chọn một đường gửi để tránh trùng. Nếu tenant không có cả hai khả năng thì
ghi BLOCKED và yêu cầu người quản trị xác nhận giải pháp, không báo đã hoàn thành.

### 7.5. Email bổ sung

- Xác nhận tenant đã có SMTP/provider phù hợp và người nhận có email hợp lệ.
- Bật kênh Email cho template, chọn đúng recipient và preview.
- Kiểm tra cả trạng thái gửi và thư đến/spam. Có alarm không đồng nghĩa email đã gửi.
- Không đưa thông tin đăng nhập SMTP vào Rule Chain export hoặc tài liệu bàn giao.

## 8. Kiểm thử và minh chứng

Thử script/filter và alarm bằng Device test trước nếu cần dữ liệu giả. Không publish
FAULT/APPLIED giả vào Device phần cứng đang dùng hoặc dùng token thật trên hai
MQTT client cùng lúc. Helper `tests/coreiot/test5_telemetry.py` chỉ gửi key `test5_*`,
không trực tiếp kích hoạt các rule dùng key Gateway trong tài liệu này.

Với test notification, dùng chức năng test của UI nếu có hoặc tạo tình huống thật
đã kiểm soát. Giả lập chỉ chứng minh Rule Chain/notification, không chứng minh servo.

| ID | Thao tác | Kết quả cần thấy |
|---|---|---|
| H01 | Mở lại Dashboard sau Save | Có hai nút Khóa, target/method/params đúng |
| H02 | Ngăn trống hợp lệ: mở → tự mở/đóng cửa → đợi CLOSED → khóa L01 | Response APPLIED, cột LOCK/APPLIED; quan sát servo thật |
| H03 | Lặp lại L02 | Tác động đúng L02, không nhầm ngăn |
| H04 | Khi cửa OPEN, thử Khóa | Bị từ chối; UI không báo đã khóa |
| H05 | Rút nguồn Node trong lúc idle | Cờ online ngăn false; alarm L01/L02 xuất hiện; thông báo web mới |
| H06 | Giữ Node offline qua nhiều snapshot | Mỗi type chỉ một alarm active; không notification lặp 2 giây/lần |
| H07 | Cấp nguồn lại Node | Có telemetry online mới, alarm offline clear, thông báo phục hồi |
| H08 | Rút USB Central khi idle | Alarm Central offline khi Gateway còn gửi telemetry |
| H09 | Dừng Gateway hoặc ngắt mạng PC | Alarm Gateway inactivity sau ngưỡng/server scan, không cần telemetry false |
| H10 | Chạy/nối mạng lại Gateway | Có activity, alarm inactivity clear |
| H11 | Device test phát FAULT rồi state hợp lệ khi online | Alarm FAULT tạo/xóa đúng; thiếu key/offline không tự clear |
| H12 | Device test phát ERROR → PENDING → APPLIED | Tạo alarm, PENDING giữ alarm, APPLIED clear |
| H13 | Message thiếu key/khác Device | Không tạo hoặc clear nhầm alarm |
| H14 | Đăng nhập tài khoản recipient | Thấy thông báo mới và mở được Dashboard |
| H15 | Email nếu nhận làm thêm | Nhận được thư thật; lưu evidence đã che địa chỉ nếu cần |

H02/H03 đưa ngăn vào MAINTENANCE; bố trí ngăn thử và thống nhất xử lý sau test với
người phụ trách Backend. Các test mất kết nối thực hiện lúc idle, không đang giao
dịch gửi/nhận hàng. Không yêu cầu tạo lỗi cơ khí để thử notification ERROR.

Mỗi case ghi PASS/FAIL/BLOCKED, thời gian, thiết bị/Device, thật hay giả lập và link
evidence. UI hiện có không được suy thành PASS khi chưa thực hiện test.

Nếu phần cứng lỗi, người nhận CoreIoT gửi: thời điểm, locker ID, method/params,
response đã che dữ liệu nhạy cảm, latest telemetry và bước tái hiện. Không gửi token.

## 9. Xử lý lỗi cấu hình thường gặp

| Hiện tượng | Hướng kiểm tra |
|---|---|
| Nút Khóa không có kết quả | Device/alias, two-way RPC, method/params, Gateway/MQTT, quyền RPC |
| Latest telemetry có nhưng Dashboard không đổi | Alias, key, time window, timestamp và Save Dashboard |
| Có dữ liệu nhưng không có alarm | Chain thật nhận dữ liệu, filter Device, relation Post telemetry, kiểu boolean, debug node |
| Alarm có trong Device nhưng widget trống | Alias widget, filter type/status/severity và time window |
| Alarm tự clear khi LWT đến | Nhánh thiếu key đang bị nối vào Clear; thêm bước kiểm tra key |
| Gateway tắt mà không báo lỗi | Kiểm tra inactivity timeout/event/routing; không chỉ kiểm tra gateway_online |
| Alarm có nhưng không thông báo | Rule Enabled, trigger Created, filter, recipient, kênh, trạng thái delivery |
| Thông báo liên tục | Trigger Updated/lặp/escalation, rule mặc định trùng hoặc hai đường gửi |
| Admin ERROR xuất hiện lại sau clear tay | Snapshot vẫn chứa ERROR cũ; cần lệnh mới APPLIED hoặc quy trình xử lý đã chốt |

Bật debug tạm thời cho node cần kiểm tra, tắt sau khi hoàn tất. Không để log payload
nhạy cảm hoặc tạo vòng lặp Rule Chain để theo dõi lỗi.

## 10. Bộ hồ sơ phải giao lại

Lưu trong `coreiot/exports/` và `coreiot/evidence/` khi đã tạo và rà nội dung:

```text
coreiot/
  HANDOVER_DASHBOARD.md
  exports/
    smart-parcel-locker-dashboard.json
    spl-monitoring-rule-chain.json
  evidence/
    acceptance.md
    ... anh/video/log da che thong tin nhay cam ...
```

Các thư mục/file mẫu trên chưa tự được tạo bởi hướng dẫn. Người nhận bổ sung file
export thật. Xuất cả chain cha bị sửa và các dependency nếu export chain con chưa
đủ để import. Notification config nếu tenant không hỗ trợ export thì chụp các màn
hình recipient/template/rule và ghi lại từng trường cấu hình.

Hồ sơ cuối phải có:

- Link Dashboard, Device ID, alias và chain/profile đang dùng.
- Export trước/sau chỉnh sửa; chỉ rõ bản nào dùng để phục hồi.
- Các alarm type, severity, inactivity timeout và điều kiện clear đã chốt.
- Người nhận/kênh thông báo; không kèm credentials.
- Kết quả H01–H15, phân biệt test thật/giả lập và phần BLOCKED.
- Hướng dẫn import/rebind Device alias, chain reference và notification recipient
  trên môi trường khác; export JSON không tự chuyển mọi phụ thuộc.
- Phần còn thiếu và người phụ trách xử lý.

Nếu thay đổi gây lỗi, phục hồi cấu hình đã export hoặc bỏ đúng nhánh mới thêm;
giữ đường lưu telemetry và RPC cũ. Phục hồi cấu hình không tự xóa alarm/notification
đã phát sinh; rà lại chúng riêng, không xóa hàng loạt lịch sử.

Chỉ chốt hoàn thành khi nút khóa, alarm tạo/xóa, thông báo đến đúng người và không
gửi lặp đã được kiểm chứng. Email chưa cấu hình hoặc phần cứng chưa thử thì ghi rõ
phạm vi còn thiếu, không đánh dấu toàn bộ đã nghiệm thu.

## 11. Tin nhắn giao việc mẫu

> Bạn tiếp quản Dashboard Smart Parcel Locker hiện có. Phạm vi là thêm Khóa L01/L02
> bằng RPC lockLocker, thêm cột kết quả lệnh, cấu hình SPL Monitoring cho Gateway/
> Central/ngăn offline, FAULT và lỗi lệnh quản trị, rồi gửi thông báo web qua
> Notification Center. Email làm thêm nếu tenant đã hỗ trợ. Backend/Gateway/firmware
> mình giữ đầu mối; cần đổi schema hoặc xử lý phần cứng thì báo mình. Làm theo
> coreiot/HANDOVER_DASHBOARD.md, export cấu hình trước/sau và ghi kết quả checklist.
> Bàn giao cuối gồm JSON, cấu hình notification, hướng dẫn phục hồi và evidence.

Tài liệu nội bộ đối chiếu: [RPC quản trị](DASHBOARD_RPC.md),
[Gateway](../gateway/README.md), [Chạy demo](../DEMO.md).
