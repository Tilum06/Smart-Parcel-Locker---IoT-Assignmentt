# Phục hồi ngăn trống sau giao dịch gửi hàng lỗi

Chỉ dùng sau khi người vận hành xác nhận ngăn đã trống và cửa đã đóng. Lệnh này
không điều khiển servo và không xác nhận chốt cơ khí. Không dùng cho giao dịch nhận
hàng lỗi hoặc ngăn còn kiện STORED/PICKUP_PENDING.

Từ root repo, dùng ID ADMIN thật:

```powershell
.venv\Scripts\python.exe -m backend.manage reconcile-empty --locker L01 --locker L02 --admin-id 1 --confirm-empty-closed
```

Lệnh backup SQLite trước khi nâng schema v4, giữ nguyên toàn bộ lịch sử, chuyển
giao dịch DEPOSIT/EXCEPTION và parcel tương ứng sang CANCELLED, giải phóng ràng
buộc active và ghi sự kiện quản trị. Không đánh dấu giao dịch đã hoàn tất thành công.
Batch bị từ chối nếu còn lệnh pending, giao dịch active khác hoặc kiện đã lưu.

Ngăn được chuyển AVAILABLE theo xác nhận kiểm tra thực tế. Cờ online, boot ID và
evidence thiết bị không bị giả lập; ngăn offline vẫn chưa được cấp phát cho tới
khi nhận trạng thái phần cứng mới. Nếu cửa thực tế báo OPEN/UNKNOWN, Gateway có
thể đưa ngăn về UNKNOWN lại.

Sau khi áp dụng vào server đang chạy source cũ, dừng server bằng Ctrl+C rồi chạy
`.\run-demo.ps1` để nạp code mới và xóa session lỗi trong bộ nhớ. Central cần về
Home; nếu đang giữ recovery của giao dịch cũ thì khởi động lại Central, sau đó
Node (Node ràng buộc boot Central). Chờ cả hai ngăn online, cửa CLOSED và trạng
thái AVAILABLE mới thử gửi lại. Không chạy hai server cùng giữ COM.

Thay đổi này phục hồi giao dịch lỗi; nó không sửa nguyên nhân servo/Serial/ESP-NOW
không thực hiện UNLOCK. Nếu lệnh mới tiếp tục lỗi, giữ lịch sử và kiểm tra transport,
không tự phát lại lệnh cũ hoặc xóa ledger.
