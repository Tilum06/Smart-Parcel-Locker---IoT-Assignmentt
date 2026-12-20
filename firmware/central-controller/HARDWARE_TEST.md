# Central hardware verification — C01…C14

Không đánh dấu PASS phần cứng bằng host test hoặc build. Ghi board, commit/local diff, cổng USB, thời gian, log và quan sát riêng. Radio disabled không phải radio PASS.

## Chuẩn bị và thao tác A1/A2/A3

1. Dùng đúng dây PINOUT.md; R4 = D5/GPIO8, không đổi. ST7789 GPIO10/17/21/18/38, MISO=-1, 240×240; BLK 3.3V theo module, không GPIO PWM.
2. Mở kiosk trên Central. Home phải có Send/Collect và trạng thái Backend/Node. D vào Hardware Test.
3. Nhấn rồi nhả lần lượt `1 2 3 A 4 5 6 B 7 8 9 C * 0 # D`, mỗi lần tối thiểu 100 ms, không giữ D quá 800 ms ở bước này. Quan sát đúng key label trên màn hình và DIAGNOSTIC PRESSED/RELEASED trong JSON log. Màn hình đếm đủ 16/16. Không dùng phone/PIN thật trong diagnostics.
4. A khởi động màu đỏ/xanh lá/xanh dương/trắng/đen, mỗi màu 500 ms sau khi fill xong. Fill theo dải 8 dòng để vẫn scan keypad/Serial/radio; thử phím khi màu đang chạy. Sau đó test card giữ tới phím tiếp theo. DISPLAY TEST OK chỉ là chữ mẫu, không là kết quả tự chẩn đoán.
5. Giữ một phím thường 1 giây: chỉ một PRESSED, một HELD sau khoảng 800 ms, một RELEASED; không lặp digit. Nhấn hai phím cùng lúc: input bị khóa tới khi nhả hết (anti-ghost baseline).
6. Giữ D hơn 800 ms để về Home. Không dùng D press làm exit diagnostics, để có thể kiểm đủ cả phím D.
7. Quan sát viền đủ bốn cạnh, chữ không tràn, không đảo đỏ/xanh, hướng đúng; nhập liên tục 2–5 phút, ghi reset/freeze/mất phím nếu có. GPIO continuity/đường cáp vẫn cần xác minh nếu key khác vị trí in.

## Kịch bản kiosk

Home 1: room dạng số (# tiếp, * xóa, D hủy) → phone 8–15 số → 1=S/2=M → review → # gửi. Home 2: nhập đúng 6 số từ App (giữ 0 đầu) → # yêu cầu Backend. Không test authorization bằng mã offline. Nếu Backend/Node offline, Central báo lỗi, không phát UNLOCK. Sau ngăn mở: đặt/lấy, đóng cửa rồi # xác nhận; Backend gửi LOCK và COMPLETED sau evidence. Không tự kết luận chốt gài từ servo result.

## Mock và thiết bị thật

Host: chạy `python firmware/central-controller/tools/run_host_tests.py`. Đúng controller/codec portable của firmware được dùng trong test; không substitute display/radio driver thật.

Mock Gateway thật qua USB: dùng Python môi trường PlatformIO và `tools/mock_gateway.py --port COMx`. Mặc định chỉ handshake/heartbeat. `--simulate-backend` mới bật transaction giả; `--pickup-result reject|expired|authorize` chỉ là fixture, không auth production. Không có mock Node evidence injection trên firmware; nếu Node chưa provision/không đúng contract thì UI vẫn NODE OFF và không cấp quyền gửi yêu cầu.

C07/C08/C12/C14 radio thật cần Node dùng CONTRACT.md, keys/channel/peer đã thống nhất. C03–C10 E2E thật cần Gateway/API PIN mới và owner/kiosk scope ở Backend/App; Phase 1 cũ không cung cấp flow PIN này. C13 cần giữ reservation ở Backend khi reset, không giả dữ liệu Node. Khi gặp lỗi trong transaction, UI giữ recovery; reconciliation cần Backend/operator, không local force-release.

## Điều chỉnh ST7789

Giữ macro CENTRAL_TFT_CS_GPIO (38 hoặc -1), CENTRAL_TFT_ROTATION (0–3), CENTRAL_TFT_INVERT (0/1) như driver cũ. Offset do Adafruit init(240,240)/rotation xử lý; không cộng offset tùy đoán, không mặc định hardware PASS. Không chỉnh GPIO vì dây đã cắm. Không LVGL vì source hiện tại dùng Adafruit GFX.
