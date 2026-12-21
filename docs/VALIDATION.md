# Kết quả kiểm tra bản bàn giao

Kiểm tra ngày **22/12/2026**, trên Windows. Giữ chức năng hiện có; không sửa runtime hoặc thay kỳ vọng test chỉ để đạt PASS trong đợt dọn repo.

## Trước khi merge main

| Kiểm tra | Kết quả |
|---|---|
| PlatformIO `central_yolo_uno_s3` | Build thành công |
| PlatformIO `locker_node_s3` | Build thành công |
| Mobile `npm run lint` | 0 lỗi, 1 warning biến `error` không dùng trong `session-context.tsx` |
| Mobile `npm run typecheck` | Thành công |
| Mobile `npm test` | 95 passed, 3 failed / 98 test |
| `pytest backend/tests tests/test_filming.py -q` | 484 passed, 4 failed / 488 test; 162,23 giây |
| Central host suite mặc định | Chưa đạt: dừng tại `FAIL Missing request`, sau các ca boot/keypad đã pass |
| Central host `--admin-control` | PASS |
| Central host `--filming` | PASS |
| Locker protocol smoke | PASS |

Hai build dùng cấu hình radio local trên máy; cấu hình này không phát hành trong Git. Build thành công không chứng minh đã đấu đúng dây hoặc chạy đầy đủ chu kỳ cơ khí. Hướng dẫn chạy lại ở [tests/README](../tests/README.md).

## Test chưa đạt

Backend:

- `test_allocation.py::test_initialize_and_foreign_keys`: test kỳ vọng schema v3, code dùng v4.
- `test_totp_credentials.py::test_create_pending_encrypts_secret_and_status_is_safe`: test kỳ vọng schema v2, code dùng v4.
- `test_gateway.py::test_stale_sequences_wrong_fence_and_unimplemented_pickup`: kỳ vọng `BACKEND_UNAVAILABLE`; hiện trả `INVALID_CODE` khi đường pickup đã được triển khai.
- `test_kiosk_totp.py::test_concurrent_selection_only_authorizes_one_parcel`: lần chạy này nhận HTTP `[200, 409]`, test kỳ vọng `[200, 403]`. Chưa kết luận nguyên nhân; cần đối chiếu contract và trường hợp cạnh tranh khi làm tiếp.

Mobile, trong `scripts/test-auth.mjs`:

- Hai ca kiểm thông báo lỗi kỳ vọng câu cũ (`Chỉ tài khoản cư dân`, `HTTPS`); code hiện trả thông báo tiếng Việt khác.
- Ca kiểm route bằng regex vẫn kỳ vọng nhánh chuyển Demo/Live; wrapper hiện chỉ trả màn Live.

Host Central mặc định chưa đạt tại bước tìm request. Giữ nguyên test và code để phản ánh hiện trạng, không xóa các test lỗi khỏi bản bàn giao.

Lần Backend trước được đưa vào báo cáo Word là **477 passed, 3 failed / 480 test**, dùng DB tạm và transport giả. Đó là lần chạy trước; kết quả ở bảng trên là lần kiểm tra bàn giao mới hơn, gồm thêm 8 ca cho công cụ trình diễn và một ca concurrency không đạt trong lần này.

## Phần chưa nghiệm thu

- Toàn luồng gửi/nhận hai ngăn với servo/MC-38 thật, nguồn dưới tải, offline và reboot.
- Dashboard/RuleChain/notification CoreIoT trên tenant thật; chưa có export đầy đủ trong repo.
- Sau Central reset vẫn cần reset Node để ghép boot mới; ngăn lỗi cần kiểm tra rồi reconcile bằng CLI.

Các test Backend dùng database tạm và fake device/transport. Host C++ không giao tiếp ESP32. Công cụ `filming/` chỉ trình diễn giao diện/quy trình; không phải minh chứng phần cứng hoặc TOTP thật.

## Sau khi ghép main

Giữ schema v4/RPC quản trị của bản bàn giao và các sửa đổi có sẵn trên main: timeout cửa 5 phút, RECOVER_LOCK, chẩn đoán cục bộ và bộ đệm USB RX lớn hơn. Các xung đột được giải quyết để hai đường quản trị/khôi phục cùng hoạt động; không thay kỳ vọng hoặc bỏ test lỗi.

| Kiểm tra bản merge | Kết quả |
|---|---|
| PlatformIO Central thường, Central trình diễn, Locker Node | Cả 3 target build thành công |
| Central `--admin-control`, `--filming`, `--debug` | Cả 3 suite PASS |
| Locker protocol smoke | PASS, gồm maintenance không transaction, chống replay, timeout 5 phút và recovery/contact loss |
| Central host mặc định | Vẫn dừng ở `FAIL Missing request` |
| Mobile lint/typecheck | 0 lỗi lint (1 warning như cũ); typecheck thành công |
| `pytest backend/tests tests/test_filming.py -q` | **509 passed, 18 failed / 527 test**, 181,97 giây |

Bản merge giữ thêm các adapter và test từ main, nên số ca khác lần trước. Ba lỗi schema/kỳ vọng Gateway nêu trên vẫn còn. Thêm 15 ca trong `test_serial_gateway.py` không đạt: 14 ca vẫn theo luồng legacy chọn kiện tại kiosk, chưa chuẩn bị pickup intent từ App; một ca worker vẫn dùng frame `kind` của adapter cũ trong khi worker dùng contract Central. Đây là các test/adapter được giữ từ main, không phải đường chạy chính `run-demo.ps1`. Chưa sửa các phần legacy trong phạm vi merge này.

Ca cạnh tranh chọn kiện đã pass trong lần này nhưng từng không đạt ở lần trước; chưa coi đây là lỗi đã được xử lý. Bộ test tổng thể **chưa xanh**. Các bộ kiểm thử mới được giữ nguyên và kết quả được ghi đúng như thực chạy.
