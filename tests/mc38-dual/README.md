# Test riêng hai MC-38

Project PlatformIO độc lập, không thay firmware tích hợp trong `firmware/locker-node`.
Chỉ cấu hình hai GPIO input pull-up và USB Serial; không điều khiển servo/radio.
Mapping gốc: [PINOUT](../../hardware/PINOUT.md).

Kết quả build/nạp và lần đọc Serial đầu: [RESULTS](RESULTS.md).

| Cảm biến | Chân Yolo UNO | GPIO | Dây còn lại |
|---|---|---:|---|
| L01 | A3 | 4 | GND |
| L02 | A0 | 1 | GND |

MC-38 tiếp điểm thụ động hai dây không cần nối 5V/3.3V. Cấp USB cho board.
LOW nghĩa là tiếp điểm điện đóng xuống GND, HIGH là tiếp điểm điện hở.
Theo quy ước test do người dùng chọn: **nam châm sát phần có dây = OPEN;
tách ra = CLOSED**. Quy ước này chỉ áp dụng project bench này.

Log có `L01_state`/`L02_state` bên cạnh mức điện `raw`/`stable`.
`kMagnetNearLevels` trong `include/pin_config.h` mặc định `{0, 0}`: giả định
cả hai cảm biến đọc LOW khi sát nam châm, nên LOW → OPEN, HIGH → CLOSED.
Phải đối chiếu thực tế từng bộ; nếu cảm biến nào đọc HIGH khi sát nam châm,
đổi phần tử tương ứng thành `1` rồi build/nạp lại. Khi chưa lấy mẫu ổn định,
state là UNKNOWN. Nhãn state không tự chứng minh vị trí nam châm.
Đứt dây và tiếp điểm hở không phân biệt được bằng cách đấu này.

## Build và chạy

Mở thư mục này bằng PlatformIO IDE hoặc chạy từ root repo:

```powershell
pio run -d tests/mc38-dual
pio run -d tests/mc38-dual -t upload --upload-port COMx
pio device monitor -p COMx -b 115200 --dtr 0 --rts 0
```

Thay COMx bằng cổng hiện tại. Upload sẽ thay chương trình đang chạy trên board.
Không ghi COM cá nhân vào `platformio.ini`. Đóng monitor trước upload/capture.

Target dùng base `esp32-s3-devkitc-1` với platform `6.12.0`, USB CDC bật,
flash 16 MB/DIO 80 MHz, partition nhỏ `default.csv`; không dùng PSRAM.
Chip cắm khi chuẩn bị test ngày 25/11/2026 được esptool nhận ESP32-S3 rev 0.2,
quad flash 16 MB và PSRAM tích hợp 8 MB. Đây là cấu hình bench theo chip đã đọc,
chưa chứng nhận toàn bộ board definition/pinout Yolo UNO hoặc board revision.

## Cách thử

1. Đóng monitor cũ, build/nạp firmware v2 rồi mở lại Serial.
2. Xác minh raw khi sát nam châm và chỉnh `kMagnetNearLevels` nếu cần.
3. Thử bốn trường hợp bên dưới, giữ mỗi trạng thái ít nhất 2 giây.
4. Lặp vài lần; chỉ thay đổi L01 thì L02 phải giữ nguyên và ngược lại.
   Khi giữ yên, log không được nhảy state liên tục.

| Nam châm L01 | Nam châm L02 | L01_state mong đợi | L02_state mong đợi |
|---|---|---|---|
| Tách ra | Tách ra | CLOSED | CLOSED |
| Sát nhau | Tách ra | OPEN | CLOSED |
| Tách ra | Sát nhau | CLOSED | OPEN |
| Sát nhau | Sát nhau | OPEN | OPEN |

Ví dụ với cấu hình mặc định khi L01 sát nam châm:

```text
CONTACT ms=12000 locker=L01 gpio=4 level=LOW state=OPEN edges=1
```

Debounce 40 ms là điểm bắt đầu thử nghiệm; raw_edges giúp quan sát rung/nhiễu,
stable_edges đếm chuyển mức sau lọc. Trạng thái ban đầu chờ ổn định, không tính
là một lần chuyển tiếp. Debounce không phát hiện mọi lỗi dây/cảm biến.

Để thu log bằng Python có `pyserial`:

```powershell
python tests/mc38-dual/capture_serial.py --port COMx --seconds 60 --output tests/mc38-dual/logs/manual.log
```

Script in summary mức điện, nhãn state và tổ hợp đã quan sát; không tự đánh dấu PASS cho
chuyển động nam châm hay cực tính cửa. Log nằm trong thư mục đã được gitignore.
