# Kết quả thử tích hợp trên Yolo UNO

Bo ESP32-S3 trên COM13, môi trường PlatformIO `locker_dual`. Mốc B nhả
(1619), A khóa (800) theo xác nhận của người lắp. Không có cảm biến chốt.

| Kiểm tra | Quan sát |
|---|---|
| Hai MC-38 | Mở và đóng riêng từng cửa cho sự kiện đúng ngăn, cả hai đã báo CLOSED khi đóng. |
| BOOT | Một lần bấm phát UNLOCK 1619 cho cả hai. Bấm thêm trong chu kỳ không mở lại chu kỳ đang chạy. |
| L01 | Có lệnh LOCK 800, ngay sau đó mất tiếp điểm. Bo báo CONTACT_LOST và ngắt PWM. Người lắp xác nhận cửa bị đẩy hé hoặc móc vướng. Cần căn lại cơ khí. |
| L02 | Đã vào WAIT_CLOSE. Cửa còn mở khi chu kỳ kết thúc, chưa xác nhận gài chốt. |
| Sau khi sửa lọc mở | Build và nạp thành công. STOP được cả hai kênh xác nhận, STATUS báo hai cửa OPEN, IDLE và pwm=0. Chưa thử lại trọn chu kỳ với tải. |

Trích log trước khi tăng thời gian xác nhận mở. Số đầu dòng là giây
thu log trên máy tính. Nhiều sự kiện có thể cùng nằm trong một lần đọc.

```text
36.5 COMMAND L01 UNLOCK duty=1619
36.5 COMMAND L02 UNLOCK duty=1619
41.0 CYCLE L01 WAIT_CLOSE
44.2 COMMAND L01 LOCK duty=800
44.2 STOP L01 reason=CONTACT_LOST PWM_OFF
88.4 CYCLE L02 WAIT_CLOSE
```

Chương trình kiểm tra C++ trên máy đã chạy qua các trường hợp khóa khi
cửa chưa xác định hoặc đang mở, tín hiệu mở dưới 500 ms, thời gian chờ
đóng 1 giây, hai ngăn độc lập, hủy, quá hạn và tràn bộ đếm mili giây.
Việc kiểm tra phần mềm chưa xác nhận tải cơ khí hoặc công suất nguồn.
