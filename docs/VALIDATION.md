# Kết quả kiểm tra bản bàn giao

Kiểm tra ngày **22/12/2026**, trên Windows. Giữ chức năng hiện có; không sửa runtime hoặc thay kỳ vọng test chỉ để đạt PASS trong đợt dọn repo.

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
