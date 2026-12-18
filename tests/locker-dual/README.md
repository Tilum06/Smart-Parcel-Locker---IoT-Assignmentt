# Thử chốt và cảm biến cửa L01, L02

Đây là firmware thử trên bàn. BOOT cho phép nhả hai ngăn mà không cần
xác thực. Chỉ dùng với ngăn trống, giữ lối mở thủ công và kiểm tra cơ cấu
không kẹt. Chưa kết nối Gateway, ESP-NOW hoặc Backend.

## Đấu dây và kiểm tra

Theo [PINOUT](../../hardware/PINOUT.md), L01 dùng A3 (GPIO4) và D4 (GPIO7),
L02 dùng A0 (GPIO1) và D6 (GPIO9). Mỗi MC-38 nối giữa chân cảm biến và GND.
Hai servo dùng nguồn 5 V ngoài có GND chung với bo. Kiểm tra nguồn thực tế
khi hai servo cùng chạy. Ngắt nguồn nếu servo nóng nhanh, kẹt hoặc rung mạnh.
Mốc B (1619) nhả, A (800) khóa ở cả hai ngăn theo hướng lắp hiện tại.

1. Khi khởi động, cả hai kênh PWM đều tắt. Gửi `STATUS` trên Serial 115200.
2. Trước lần thử đầu, để chốt nhả. Kiểm tra từng cửa bằng tay. Đóng phải
   báo `CLOSED raw=0`, mở phải báo `OPEN raw=1` đúng ngăn. Không chạy
   servo khi trạng thái sai. Đứt dây có thể giống hệt mở cửa.
3. Đóng cả hai cửa hơn 1 giây. Bấm rồi nhả BOOT để yêu cầu nhả cả hai.
   Chỉ ngăn đang đóng ổn định và không trong chu kỳ khác mới nhận yêu cầu.
4. Mở cửa trái khoảng 2 giây, đóng lại và chờ 1 giây. Kiểm tra chốt L01 gài. L02
   vẫn chờ mở. Thử tiếp cửa phải trong cùng lượt. Không bấm BOOT lần hai
   để khóa. Khi gửi `UNLOCK L01` hoặc `UNLOCK L02`, chỉ ngăn đó tham gia.
5. Kiểm tra chốt bằng tay sau khi servo dừng. MC-38 chỉ đo cửa, dòng
   `COMMAND` và giá trị `pwm` chỉ cho biết lệnh và mức điều khiển.

## Lệnh Serial

Gửi từng dòng chữ hoa, kết thúc bằng Enter.

| Lệnh | Tác dụng |
|---|---|
| `STATUS` | Đọc hai cửa, pha của từng chu kỳ, PWM và lệnh hiện tại |
| `UNLOCK L01` / `UNLOCK L02` | Nhả và chờ chuỗi mở rồi đóng của đúng ngăn |
| `LOCK L01` / `LOCK L02` | Thử gài thủ công khi ngăn rảnh, cửa đóng ổn định đủ 1 giây |
| `STOP` | Hủy cả hai chu kỳ và ngắt PWM, không chủ động xoay trục |
| `HELP` | Liệt kê lệnh |

Mỗi ngăn có bộ lọc 40 ms và bộ đếm thời gian riêng. Sau lệnh nhả,
`WAIT_OPEN` chờ cửa mở liên tục 0,5 giây, `WAIT_CLOSE` chờ đóng liên tục 1 giây.
Hết 60 giây tính từ lúc nhả, chu kỳ chưa hoàn tất sẽ bị hủy và ngắt PWM.
Không tự khóa sau khi quá hạn. Kiểm tra cửa và chốt trước khi thử lại.
Khi gài, bo giữ xung cho đến lúc nhả, STOP, reset hoặc mất tiếp điểm cửa.
Nếu mất tiếp điểm khi gài, bo ngắt xung ngay và không tự gài lại.

## Khi chốt đẩy cửa hé ra

1. Gửi `STOP` và kiểm tra `STATUS` báo `pwm=0` ở cả hai ngăn. Ngắt nguồn
   servo và USB trước khi chỉnh cơ khí. STOP chỉ ngắt xung, chốt có thể
   vẫn ở vị trí vừa gài.
2. Đánh dấu vị trí móc, nới hoặc tháo móc khỏi cửa. Kiểm tra bản lề và
   độ phẳng của cửa khi đóng tự nhiên. Không bẻ trục servo bằng tay.
3. Dùng bìa mô phỏng đường quét của tay đòn. Căn lại gờ móc để tay đòn
   lọt vào khe, không tì vào mép móc hay đẩy cánh ra. Nếu tấm nhựa bị
   uốn, gia cố đế servo và móc trước khi giữ cố định.
4. Cấp điện lại khi đã để tay ngoài vùng chốt. Đóng cửa nhẹ nhàng và
   kiểm tra tín hiệu trước. Nếu không vướng, dùng `UNLOCK L01` để
   thử riêng bên trái. Mở 2 giây, đóng lại rồi theo dõi `STATUS`.
   Nếu xuất hiện `CONTACT_LOST` hoặc cửa bật ra, dừng thử.
   Thử L02 riêng bằng `UNLOCK L02` trước khi thử chung với BOOT.

Xem [kết quả thử tại tủ](RESULTS.md) để biết phần nào đã kiểm chứng.

## Nạp và chạy từ thư mục gốc

Đóng Serial Monitor trước khi nạp. Thay COM13 nếu cổng thay đổi.

```powershell
$pio = "$HOME\.platformio\penv\Scripts\platformio.exe"
& $pio run -d tests/locker-dual -t upload --upload-port COM13
& $pio device monitor -d tests/locker-dual -p COM13 -b 115200 --dtr 0 --rts 0
```

Chạy kiểm tra logic trên máy với g++ mà không điều khiển phần cứng.

```powershell
New-Item -ItemType Directory -Force tests/locker-dual/build | Out-Null
g++ -std=c++11 -Wall -Wextra -Werror tests/locker-dual/check_cycle.cpp -o tests/locker-dual/build/check_cycle.exe
if ($LASTEXITCODE -eq 0) { & 'tests/locker-dual/build/check_cycle.exe' }
```
