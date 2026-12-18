# Thử MG90S không tải ở L01 hoặc đồng thời L01 và L02

Đối chiếu [sơ đồ chân](../../hardware/PINOUT.md) trước khi cấp điện.
Tháo tay đòn, ngắt USB và nguồn servo khi đấu dây. Dây cam vào D4 (GPIO7),
đỏ vào +5 V ngoài, nâu vào cực âm nguồn ngoài. Nối cực âm với GND Yolo UNO.
Bo dùng USB riêng. Giữ +5 V ngoài tách khỏi đường nguồn USB của bo.
Với L02, nối dây cam vào D6 (GPIO9), đỏ vào +5 V ngoài, nâu vào cùng
GND với L01 và bo. Thử khi cả hai tay đòn rời chốt. Nếu bo reset khi
hai servo cùng khởi động, dừng thử và kiểm tra nguồn, dây và các mối nối.

Chạy từ thư mục gốc bằng PowerShell, thay COM13 nếu cần. Đóng các monitor
đang dùng cổng. Nạp firmware sẽ thay chương trình hiện có trên bo.

```powershell
$tools = "$HOME\.platformio\penv\Scripts"
& "$tools\platformio.exe" run -d tests/servo-l01 -e servo_dual -t upload --upload-port COM13
```

Chọn `-e servo_dual` để điều khiển hai ngăn cùng nhau. Nếu bỏ `-e`,
bản mặc định `servo_l01` chỉ điều khiển ngăn thứ nhất. Với bản hai ngăn,
BOOT, TEST và STOP áp dụng cho cả hai. STATUS đọc từng kênh riêng.
Hai servo có thể lệch góc thực tế dù nhận cùng xung.

## Bấm nút trên bo

Chờ bo khởi động xong rồi bấm và thả **BOOT** (GPIO0). Nhả BOOT khi
cấp nguồn hoặc reset để bo khởi động vào chương trình. Nút này chỉ dùng
cho bài thử trên bàn, chưa tích hợp vào firmware khóa tủ.

- Bấm lần đầu để lấy mốc A (duty 800, khoảng 977 µs), lần hai để sang B
  (duty 1619, khoảng 1976 µs), lần ba trở về A. Duty tính theo số đếm
  LEDC 14 bit ở 50 Hz. Khoảng 819 bước lấy từ lần thử 819–1638 trước đó.
  Đặt tâm thước đo góc trùng tâm vít, căn vạch 0° theo tay đòn ở A.
  Giữ cố định thước khi chuyển sang B để kiểm tra góc 90°.
  Sau khi bấm, bo duy trì xung 50 Hz tại mốc đã chọn cho đến lần bấm
  tiếp theo, lệnh `STOP` hoặc khi reset. Lúc khởi động bo chờ nhấn nút.
  Chỉ thử khi trục không bị cản. Nếu servo rung mạnh, kẹt hoặc nóng nhanh,
  ngắt nguồn servo. Không dùng lực giữ của servo thay cho chốt chịu tải.
- Để kiểm tra góc, đánh dấu hướng trục ở A và B rồi so với hai cạnh
  vuông góc của một tờ giấy. Thử khi chưa nối chốt. Ngắt nguồn nếu
  servo kẹt hoặc rung mạnh. Giữ `kButtonADuty` cố định và tinh chỉnh
  `kQuarterTurnTicks` theo góc đo được.
- Nút được lọc rung 40 ms. Giữ nút không lặp lại lệnh. Trong 500 ms sau
  mỗi lần nhận nút hoặc khi chạy `TEST`, bo bỏ qua lần bấm mới.
  Để kiểm tra độ lặp lại, đánh dấu vị trí đầu tay đòn ở A và B, bấm
  cách nhau 2 giây và quan sát xem đầu tay đòn có trở về từng dấu.
- Gửi `STATUS` sau vài giây để xem `HOLD` và giá trị duty đọc từ bộ PWM.
  Đây là thông tin điều khiển, góc thực tế cần đo ở tay đòn.
  Gửi `STOP` và nhấn Enter để ngắt PWM. Lần bấm tiếp theo tiếp tục luân
  phiên A/B theo số lần bấm đã nhận.
- Gửi `BUTTON` qua Serial để đọc mức GPIO0, số lần bấm đã nhận từ khi
  khởi động và hai giá trị xung A, B. Mức 1 là thả, mức 0 là nhấn.

**Kiểm tra L01 sau khi căn góc.** Lệnh `STATUS` xác nhận cả hai mức giữ
`duty=800` và `duty=1619`. Người lắp đối chiếu hai hướng tay đòn với góc
vuông và thấy khớp. Chưa đo sai số bằng thước đo góc hoặc thử giữ chốt có tải.

**Kiểm tra hai kênh.** Trên Yolo UNO, hai lần bấm BOOT cho kết quả
`STATUS` lần lượt là duty 800 trên cả GPIO7 và GPIO9, sau đó duty 1619
trên cả hai. Đây là giá trị đọc từ bộ PWM. Cần quan sát riêng góc của L02.

## Căn tay đòn giữa hướng 3 giờ và 6 giờ

Nhìn thẳng vào đầu trục, giữ thân servo theo hướng sẽ lắp trong tủ.
Hướng 3 giờ là sang phải, 6 giờ là xuống dưới.

1. Ngắt nguồn servo và USB, tách chốt và tháo tay đòn. Cấp nguồn lại.
2. Gửi `TEST` qua Serial hoặc chạy `run_once.py` như bên dưới. Chờ
   `DONE L01 PWM_OFF`. Mức cuối 1500 µs gần trung điểm của hai mốc BOOT
   (khoảng 1476 µs).
3. Ngắt nguồn servo và USB. Giữ nguyên trục, lắp tay đòn đơn theo hướng
   4 giờ 30 (chéo xuống bên phải), chọn răng gần nhất và bắt vít tâm.
4. Cấp nguồn lại. Bấm rồi thả BOOT hai lần cách nhau 2 giây, kiểm tra
   hai hướng bằng góc vuông tờ giấy. Thứ tự hai hướng tùy chiều quay của servo.
   Nếu cả hai cùng lệch, căn lại tay đòn hoặc xoay nhẹ giá đỡ.

Trong lúc thử hai hướng chỉ dùng BOOT. Lệnh `TEST` sẽ đưa trục về giữa.

## Chạy thử qua Serial

Nếu đang giữ góc, gửi `STOP` trong Serial Monitor rồi đóng monitor trước
khi chạy script. Mỗi lần chạy lệnh sau sẽ cho trục quay thử một lượt.

```powershell
& "$tools\python.exe" tests/servo-l01/run_once.py --port COM13 --dual
```

Bỏ `--dual` khi thử riêng bản `servo_l01`.
Hoặc dùng Serial Monitor 115200 baud, gửi mỗi lệnh trên một dòng có Enter.
`STATUS` đọc trạng thái, `TEST` bắt đầu khi rảnh, `STOP` ngắt PWM.
Khi khởi động, bo chờ lệnh. Một lượt đặt xung 50 Hz lần lượt ở
1500, 1350, 1500, 1650, 1500 µs, giữ mỗi mức một giây rồi ngắt PWM.
Ngắt nguồn servo nếu kẹt, nóng hay rung mạnh.

Log chỉ xác nhận chuỗi lệnh của firmware. Kiểm tra bằng mắt xem trục có
quay hai phía và về giữa. Chưa dùng các mức thử này làm góc khóa/mở thực tế.
