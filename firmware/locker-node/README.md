# Locker Node — ESP-NOW MVP

Project PlatformIO `locker_node_s3`, Central ID 1 / Node ID 2. Dùng chung codec SPL v1 và encrypted unicast transport trong `firmware/common`, không dùng packet Test 6A cũ.

Tái sử dụng `DoorCycle` từ `origin/feat/embedded` commit `fd44cc0`, `tests/locker-dual`. Giữ GPIO MC-38 L01=4/L02=1 (LOW=CLOSED), servo L01=7/L02=9, PWM 50Hz/14bit, LOCK=800/UNLOCK=1619; debounce 40ms, mở ổn định 500ms, đóng 1000ms, timeout 60s và cắt PWM ngay khi mất tiếp điểm trong lúc khóa. API LEDC đổi sang Arduino 3 để cùng toolchain Central. Khóa cuối chu kỳ chờ lệnh Gateway LOCK; không auto-lock, BOOT-unlock hoặc Serial-unlock.

- Copy `include/locker.local.example.h` thành `include/locker.local.h`, tương tự `central.local.h` bên Central. Chọn cùng channel (mẫu 6), cùng PMK/LMK riêng 16 byte; mỗi peer là STA MAC của board đối diện. Bật `enabled` và `contract_approved`. Các file local bị ignore; mặc định radio tắt nếu chưa provision.
- PING/GET_STATUS trả ACK + STATUS gồm door và servo OFF/LOCK/UNLOCK. UNLOCK/LOCK trả ACK RECEIVED rồi COMMAND_RESULT sau khi ghi PWM; không chứng minh chốt cơ khí đã gài. Đổi cửa trả DOOR_EVENT; timeout/contact loss trả ERROR.
- Lệnh mutating cần node_boot_id hiện tại, transaction, locker hợp lệ, sequence tăng; chống trùng request và transaction/locker/action, tối đa 64 intent/boot. Node chỉ bind Central boot đầu tiên qua PING/GET_STATUS: sau Central restart cần reset Node và reconcile, không replay lệnh.

Build tại project: `pio run`. Smoke từ repo root: `python firmware/locker-node/tools/run_protocol_smoke.py` sau build Central để có ArduinoJson. Không có kiểm chứng RF/phần cứng trong smoke.

Test hai board: provision, build/upload đúng COM, reset cả hai, đóng cửa ít nhất 1s. Chạy `python firmware/central-controller/tools/mock_gateway.py --port <CENTRAL_COM> --simulate-backend` bằng Python có pyserial; chỉ dùng dữ liệu thử. Đợi NODE STATUS, dùng kiosk A gửi DEPOSIT, chọn A=S cho L01 hoặc B=M cho L02. Gateway mock cấp context và gửi UNLOCK; quan sát ACK/UNLOCK_APPLIED, mở cửa hơn 500ms, đóng hơn 1s, nhấn # để Gateway gửi LOCK; kiểm LOCK_APPLIED/CLOSED. Thử không chạy Gateway và dùng keypad: không được có UNLOCK. Mock không tự xác nhận COMPLETED và không thay Backend thật.

Gateway `gateway/bridge.py` trên branch nền dùng format `kind` riêng, chưa là adapter cho envelope `central-v1`; không chạy trực tiếp với firmware này. USB contract hiện có ở `../central-controller/CONTRACT.md` và mock trên dùng đúng envelope. Không suy test mock thành tích hợp Backend hoàn chỉnh.
