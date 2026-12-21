# Central integration contract — candidate central-v1

Ngày 30/11/2026. **Ứng viên để review/integration test, chưa phải protocol đã được cả hai đầu chốt.** Không sửa docs/INTERFACES.md, common, Node, Backend hoặc App. Không tuyên bố tương thích firmware Node/test cũ.

## Vì sao cần ứng viên riêng

INTERFACES hiện chỉ chốt ý nghĩa field, chưa chốt JSON/byte layout, MAC/channel, retry/security. Test 6A/6B trong stash dùng magic T6, Central ID 3 và message ping/button, ghi rõ không là locker control protocol; không dùng cho UNLOCK. Giữ nguyên test cũ. Code Central mới có codec và mock test, radio mặc định tắt cho tới khi hai thành viên review layout này và provision private config.

## USB Serial

115200, UTF-8, JSON object mỗi dòng kết thúc LF; nhận CRLF. Giới hạn 768 byte trước LF; partial line 500 ms; quá dài/quá hạn bỏ tới LF tiếp theo. Không parse JSON thiếu, trailing garbage, trùng key top-level/payload, UTF-8 sai, type/ID/source/target sai. Payload flat object gồm string/bool/uint32; chưa hỗ trợ object/array lồng trong payload.

```json
{"protocol_version":1,"message_type":"HELLO_ACK","source_node_id":0,"target_node_id":1,"request_id":"gateway-1","transaction_id":"","locker_id":"","boot_id":"COPY_CURRENT_CENTRAL_BOOT","sequence":1,"payload":{"ready":true}}
```

Ví dụ là template; boot_id phải thay bằng chuỗi tối đa 16 ký tự từ HELLO hiện tại. PC Gateway được gán source 0 trong **ứng viên này**, Central 1, Node 2. Envelope có đúng 10 field; tất cả ID là chuỗi ASCII chữ/số/-/_, request_id tối đa 36, transaction_id tối đa 36 (được rỗng ngoài giao dịch), boot_id tối đa 16, locker_id chỉ L01/L02 hoặc rỗng ngoài thao tác ngăn. sequence uint32 >0.

Central phát HELLO gồm firmware 2.1.0-central và reconcile_required=true. Gateway gửi HELLO_ACK ready=true với boot_id của Central hiện tại; mọi message PC→Central dùng boot fence này và sequence tăng trong cùng boot. HELLO_ACK chỉ thiết lập transport, không cấp quyền mở. Gateway phải trả HEARTBEAT ít nhất mỗi giây; sau 5 giây không có frame hợp lệ, link offline. Sau timeout cần HELLO_ACK mới. ROM/bootloader có thể in text ngoài ứng dụng; Gateway bỏ mọi dòng không phải envelope hợp lệ. Ứng dụng không in debug raw, PII hoặc mã nhận vào log riêng.

Central→Gateway: REQUEST với operation DEPOSIT (room_code, recipient_phone, parcel_size), PICKUP_VERIFY (room_code và pickup_code string 6 số; kiện đã chọn trước trên Resident App), DEPOSIT_CONFIRM/PICKUP_CONFIRM. PIN giữ 0 đầu, không xác thực/đếm TTL tại Central; Backend kiểm owner/parcel/expiry/kiosk scope, giới hạn thử và tiêu thụ atomic. PIN/SĐT chỉ có trong request cần thiết, không echo vào DIAGNOSTIC/UI log. UI luôn mask PIN.

Gateway→Central RESPONSE phải match request_id đang chờ. ALLOCATED/AUTHORIZED kèm transaction_id và locker_id hợp lệ mới tạo context UI; chưa tự phát UNLOCK. REJECTED với INVALID_CODE/EXPIRED_CODE được hiển thị; các lỗi khác hiển thị generic. COMPLETED chỉ được hiển thị khi khớp request/transaction/locker của phiên được Backend cấp. Gateway xác minh tiến trình thực tế trước khi gửi COMPLETED; UI không suy hoàn tất từ ACK, timer hay nhấn phím. Central không thay đổi DB/business availability.

Gateway→Central COMMAND: payload action UNLOCK/LOCK/GET_STATUS và node_boot_id đúng boot Node vừa quan sát. UNLOCK/LOCK còn cần khớp transaction/locker của phiên UI đã được Backend chấp thuận. LOCK cần confirmation, OPEN→CLOSED và CLOSED còn mới. command ID ánh xạ vào request_id; Gateway phải map DeviceAdapter.command_id tới field này.

Không có API PIN/confirmation kiosk thật trong Backend Phase 1 hiện tại: cần adapter/API ở công việc riêng. Không chỉ đổi endpoint cũ hoặc coi mock là backend production.

## Kiosk events

- Home A=Deposit, B=Pickup. Deposit nhập Room Code → phone → A=S/B=M/C=L → # confirm. Room tối đa 20 số; phone 8–15 số. `*` xóa, về bước trước nếu ô trống. Input idle 60 giây xóa dữ liệu và về Home.
- Pickup nhập Room Code → TOTP 6 số → # gửi `PICKUP_VERIFY`. Central không đếm TTL hay xác thực TOTP, không chọn kiện/ngăn. Backend resolve đúng kiện cư dân chọn trước trên App.
- Pickup `RESPONSE AUTHORIZED` cần payload `app_selected:true` xác nhận Backend đã ràng buộc TOTP với kiện chọn trên App, cùng transaction_id và locker_id L01/L02. Thiếu xác nhận này thì giữ Error/recovery, không tự chọn kiện. Adapter chưa hỗ trợ trả `REJECTED` code `PICKUP_SELECTION_UNSUPPORTED` hoặc `NOT_SUPPORTED`; phản hồi `PARCELS` cũng bị báo chưa hỗ trợ. Deposit vẫn dùng `ALLOCATED`.
- Sau cấp ngăn, Gateway gửi `STATUS` với payload status: `UNLOCKING`, `UNLOCK_APPLIED`, `DOOR_OPEN`, `DOOR_CLOSED`, `LOCKING`, `COMPLETED`; hoặc `ERROR`. Event phải khớp transaction/locker và request_id của allocation/authorization hoặc confirmation đang chờ; giữ boot fence và sequence tăng. `RESPONSE COMPLETED` cũng được chấp nhận cho request/transaction/locker đang chờ.
- # tại màn hình ngăn chỉ gửi `DEPOSIT_CONFIRM`/`PICKUP_CONFIRM`; Backend quyết định kết quả. Chỉ `COMPLETED` đưa UI tới Success. Kiosk không yêu cầu radio local online, không sinh command servo mới.
- Request timeout 12 giây, tiến trình ngăn 120 giây không có cập nhật. Timeout/mất kết nối sau request có thể có tác động thì giữ Error/recovery, không gửi lại hoặc tự giải phóng ngăn. Phản hồi trễ vẫn phải tương quan; Backend terminal COMPLETED có thể kết thúc recovery. Heartbeat Gateway vẫn bắt buộc.
- Adapter cần triển khai các event/xác nhận trên; chưa kiểm chứng tích hợp Gateway/Backend thật.

## ESP-NOW wire candidate

Packet tối đa 250 byte, không transmit raw C++ struct. Thứ tự:

| Bytes | Nội dung |
|---|---|
| 0..2 | ASCII SPL |
| 3 | Version 1 |
| 4, 5 | Source, target |
| 6 | Type index theo bảng dưới |
| 7..10 | sequence uint32 little-endian |
| từ 11 | Năm string length-prefixed (uint8 length + bytes UTF-8), lần lượt request_id, transaction_id, locker_id, boot_id, payload JSON |

Type index 0..11: HELLO, HELLO_ACK, HEARTBEAT, REQUEST, RESPONSE, COMMAND, ACK, COMMAND_RESULT, DOOR_EVENT, STATUS, ERROR, DIAGNOSTIC. Radio chỉ dùng COMMAND outbound và ACK/COMMAND_RESULT/DOOR_EVENT/STATUS/ERROR inbound; payload radio tối đa 128 byte. Không trailing byte; validate đầy đủ bằng codec chung trước xử lý.

COMMAND Central→Node source1/target2, boot_id của Central; payload luôn có central_boot_id, action và node_boot_id cho mutating command. **Node phải từ chối UNLOCK/LOCK nếu node_boot_id khác boot hiện tại**; không suy ACK là đã thực thi. Node response source2/target1, boot_id của Node, sequence tăng toàn node trong cùng boot; echo central_boot_id trong payload và request_id/transaction_id/locker_id tương quan.

ACK payload action + status RECEIVED; COMMAND_RESULT action + result UNLOCK_APPLIED/LOCK_APPLIED (LOCK còn door CLOSED); DOOR_EVENT có door OPEN/CLOSED/UNKNOWN; STATUS có door và echo poll request. ERROR có action và code, không trả secrets. Giá trị SENSOR door state/kết quả servo độc lập; không có latch ENGAGED giả.

Central poll GET_STATUS read-only luân phiên L01/L02, 1,5 giây giữa poll, tối đa một poll chờ; giữ reservation khi lỗi/reboot. Boot Node được học/đổi chỉ bằng STATUS trả đúng challenge poll của boot Central hiện tại, không bằng ACK lạ. Node boot đổi giữa giao dịch khiến UI yêu cầu recovery. Định tuyến event sang PC đổi target0 nhưng giữ source/boot/sequence Node; Gateway tự tạo DeviceEvent/event_id/observed_at tin cậy, không lấy timestamp ESP32 làm epoch nếu chưa đồng bộ.

## Timeout, dedup và bảo vệ — baseline ứng viên, chưa HIL

- Backend request 12 giây; command result 3 giây (ACK không kết thúc timer); liveness Gateway/Node 5 giây; CLOSED dùng cho guard UI 5 giây. Không thay freshness 10 giây bên Backend Phase 1.
- Không retry tự động UNLOCK/LOCK; timeout/send error không suy thành công và không giải phóng ngăn. Poll GET_STATUS mới có ID mới, không phát lại mutating command.
- Ledger 64 command ID/action trong boot, không evict để mở lại command cũ; đầy thì từ chối. Tối đa 4 command pending. Node/Gateway sequence lặp/đảo bị bỏ. Gateway cũng phải dùng idempotency/durable command intent.
- Sau Central reboot tạo boot fence mới, chưa có transaction context, không phát UNLOCK/LOCK. Trạng thái Backend giữ nguyên, phải reconcile. Central chưa cung cấp thao tác local force-release; phiên lỗi có transaction giữ màn hình recovery để tránh người dùng hiểu nhầm đã hủy.
- Queue Serial 16 dòng, tối đa 256 byte đọc/ghi mỗi loop; queue radio RX 8 packet, callback chỉ copy, parse ở loop. Overflow bị bỏ và chờ timeout; không block UI và không tạo evidence giả. Chưa đo tải/timing thực tế.
- Chỉ encrypted unicast peer được provision: MAC allowlist, channel được hai đầu thống nhất, PMK/LMK riêng 16 byte, không default/broadcast/plaintext fallback. Config private include/central.local.h bị ignore, mẫu ở central.local.example.h không chứa secrets và mặc định disabled/contract_approved=false.
- Node phải dùng cùng codec, boot fencing, dedup, door guards và key provisioning. Trước khi bật contract_approved phải review cùng thành viên Node. Chưa có source Node/Gateway thực trong branch này đáp ứng ứng viên.

## Cách provision

Copy include/central.local.example.h thành include/central.local.h. Điền channel, peer STA MAC và PMK/LMK được trao đổi ngoài repo; đặt enabled và contract_approved chỉ sau thống nhất. Không đưa keys vào build_flags/log/Git. Chưa có MAC/channel/keys Node từ người dùng trong lần triển khai này; radio vẫn tắt. Không dùng MAC USB Central làm MAC peer Node.

# Dashboard maintenance extension

Gateway COMMAND có `payload.control_mode="ADMIN"`, action UNLOCK/LOCK và
transaction_id rỗng được Central chuyển xuống Node khi màn hình Home, không có
giao dịch kiosk, Node online/đúng boot và không có lệnh thay đổi trạng thái đang chờ.
Backend PC phải kiểm ADMIN, ngăn trống/online/cửa CLOSED và lưu intent trước I/O.
Central bỏ control_mode khi chuyển tiếp; Node dùng opcode UNLOCK/LOCK hiện có và
phải trả đúng request/locker/boot với transaction_id rỗng. Không tự phát lệnh từ UI
kiosk hoặc tự retry. Kết quả quản trị không thay đổi phiên parcel tại Central.
Xem [cấu hình và giới hạn](../../coreiot/DASHBOARD_RPC.md).
