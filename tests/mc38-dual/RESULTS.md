# Kết quả bench MC-38 — 25/11/2026

Các kết quả thu trên board dưới đây thuộc **firmware v1**, trước khi thêm
quy ước nhãn v2: nam châm sát = OPEN, tách = CLOSED. Không dùng log cũ để
xác nhận cực tính hoặc chức năng state của v2.

Firmware v2 đã build thành công: 18,728 byte RAM, 261,845 byte chương trình.
Đã cập nhật ma trận bốn trường hợp trong README. Chưa nạp hoặc thu log v2;
người dùng tự nạp/chạy qua terminal.

Source: project `tests/mc38-dual` trên branch `feat/embedded`, chưa commit.
Wiring người dùng báo đã đấu theo [PINOUT](../../hardware/PINOUT.md):
L01=A3/GPIO4–GND, L02=A0/GPIO1–GND. Chưa có ảnh/đo continuity xác minh wiring.

| Hạng mục | Kết quả thực tế |
|---|---|
| Nhận diện chip | ESP32-S3 QFN56 rev 0.2; quad flash 16 MB, embedded PSRAM 8 MB |
| Build | PASS, PlatformIO Core 6.2.0 / espressif32 6.12.0 / Arduino ESP32 2.0.17 |
| RAM / chương trình | 18,728 byte RAM; 261,689 byte chương trình |
| Upload USB | PASS, esptool xác minh hash các vùng đã ghi |
| Firmware chạy và USB Serial | PASS trong cửa sổ thu khoảng 60 giây, 61 snapshot hợp lệ |
| L01 | Chỉ quan sát HIGH, raw_edges=0, stable_edges=0 |
| L02 | Chỉ quan sát HIGH, raw_edges=0, stable_edges=0 |
| Hai kênh chuyển độc lập theo nam châm | Chưa xác minh: không ghi nhận đổi mức trong lần thu này |
| Cực tính nam châm gần/xa và OPEN/CLOSED | Chưa xác minh |
| Debounce với tiếp điểm thực | Chưa xác minh: chưa có chuyển mức để đánh giá |

Firmware SHA-256:
`4255682495a1cc73c3de58ef442bf01dc9aee811acf2786be7566cd0248a0ffd`.

Snapshot đầu ms=15000, cuối ms=75000, cả hai kênh giữ HIGH và counter bằng 0.
Ví dụ đã bỏ thông tin cổng/định danh thiết bị:

```text
SNAPSHOT ms=75000 L01_raw=1 L01_stable=HIGH L01_raw_edges=0 L01_stable_edges=0 L02_raw=1 L02_stable=HIGH L02_raw_edges=0 L02_stable_edges=0
```

Log đầy đủ lưu cục bộ trong `logs/bench-2026-11-25.log`, được gitignore.
Lint cấu hình PlatformIO, cú pháp Python và whitespace source không có lỗi.

HIGH trên input pull-up chỉ cho biết input không bị kéo xuống LOW; không đủ
kết luận cảm biến tốt/hỏng, vị trí nam châm hay dây đã đấu đúng. Cần lần thu
tiếp theo với người dùng xác nhận thao tác từng nam châm, giữ mỗi trạng thái
ít nhất 2 giây. Nếu vẫn không đổi, kiểm lại A3/A0, GND và tiếp điểm từng MC-38.
Chưa ghi PASS cho chức năng cảm biến hoặc hệ thống locker.
