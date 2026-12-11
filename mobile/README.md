# Smart Parcel — Resident Mobile UI

Giao diện cư dân tiếng Việt, Android-first, trên dự án Expo SDK 58 / React Native / Expo Router hiện có. Phase 4A thêm đăng nhập backend trong Live Mode riêng; Demo Mode và TOTP TEST giữ nguyên. Tái sử dụng `expo-secure-store` và `expo/fetch` đã có, không thêm dependency.

## Chạy ứng dụng

Yêu cầu Node.js 22.18+ (để chạy cả kiểm thử TypeScript bằng Node), npm và môi trường Expo SDK 58 tương thích.

```sh
cd mobile
npm ci
npm start
```

Nhấn `a` để mở Android emulator, hoặc quét QR bằng Expo Go hỗ trợ SDK 58. Có thể dùng `npm run web` để xem bản web. Nếu đã cài dependencies thì bỏ qua `npm ci`.

Mặc định là **Demo Mode**. Đăng nhập demo bằng mã căn hộ mẫu **A-1208** đã điền sẵn; không dùng mật khẩu thật trong demo.

## Live Mode trên Samsung / Expo Go

1. Chuẩn bị backend hiện có với tài khoản **RESIDENT** đã được cấp, gắn với cư dân và phòng. ADMIN/KIOSK không được đăng nhập mobile. Không có tài khoản mặc định trong app.
2. Backend phải có HTTPS và chứng chỉ được Android tin cậy, truy cập được từ điện thoại. Nếu dùng TLS reverse proxy, cấu hình backend tin đúng proxy để `/api/v1/me/totp` thấy HTTPS. Không bỏ kiểm tra HTTPS, không bật bypass chứng chỉ. `localhost` trên Samsung là chính điện thoại; dùng DNS/IP phù hợp với chứng chỉ của máy chủ.
3. Sao chép `.env.example` thành `.env` trong `mobile/`, thay `EXPO_PUBLIC_BACKEND_URL` bằng **HTTPS origin** của backend, ví dụ `https://locker.example.com`. Không thêm `/api/v1`, đường dẫn, query hoặc thông tin đăng nhập. Biến `EXPO_PUBLIC_` được nhúng công khai vào bundle: chỉ đặt URL, không đặt mật khẩu, token hay khóa mã hóa.
4. Chạy `npm start -- --clear`, mở Expo Go SDK 58 trên Samsung và quét QR. Điện thoại phải truy cập được cả Metro lẫn backend. Sau khi đổi URL, tải lại toàn bộ app.
5. Chọn **Live Mode**, kiểm tra máy chủ hiển thị, nhập username/password cư dân. Đăng nhập gọi `POST /api/v1/auth/login`, sau đó đọc `GET /api/v1/me/totp`, `/api/v1/residents`, `/api/v1/rooms`. Chỉ vào trang chủ sau khi xác nhận quyền cư dân và dữ liệu nhất quán.
6. Kiểm tra username, số điện thoại, mã phòng (giữ số 0 đầu) và trạng thái TOTP tại Trang chủ/Cá nhân. Dùng “Làm mới thông tin”; tắt mạng để kiểm tra lỗi kết nối. Bưu kiện/Thông báo/Lịch sử hiển thị chưa tích hợp Live, không hiển thị dữ liệu demo.
7. Đóng/mở app: app bắt đầu ở Demo Mode, **chưa gọi backend**; chọn Live Mode để khôi phục token từ SecureStore và xác minh lại backend. Đăng xuất Live xóa token cục bộ và gọi logout backend. Nếu mất mạng, token cục bộ vẫn bị xóa; phiên từ xa tự hết hạn nếu không thu hồi được.
8. Thử sai mật khẩu, tài khoản sai quyền và phiên hết hạn (backend hiện cấp phiên 1 giờ); đưa app về nền rồi quay lại. HTTP 401/403 hoặc hết `expires_in` đưa về đăng nhập, không tự chuyển sang phiên demo. Kiểm tra Demo Mode sau khi đăng xuất: hai tủ L01/L02, TOTP và mô phỏng nhận hàng vẫn hoạt động.

Token chỉ được lưu bằng SecureStore, namespace riêng `smart-parcel.auth.v1`, kèm origin và hạn dùng; không lưu mật khẩu/hồ sơ/TOTP secret. Token của origin khác hoặc dữ liệu hỏng/hết hạn bị xóa trước khi gửi request. Mọi request dùng origin cấu hình cố định, chặn redirect, không gửi cookie và có timeout 15 giây. Không có plaintext fallback; web không hỗ trợ Live login khi SecureStore native không khả dụng. Nếu SecureStore không xóa được phiên, app báo lỗi và cung cấp nút thử xóa lại.

Phase 4A chưa enrollment/activation, chưa đọc/lưu secret TOTP thật, chưa tính mã TOTP Live, chưa tích hợp bưu kiện/thông báo và không gọi pickup/unlock. TOTP TEST chỉ dùng trong các route demo; route chi tiết/pickup bị khóa khi ở Live Mode. Các kiểm thử auth dùng transport và SecureStore giả; cần chạy checklist thiết bị để xác nhận lưu trữ native và kết nối TLS thực tế.

## Phạm vi Demo Mode

- Đăng nhập, dashboard, danh sách bưu kiện có tìm kiếm/lọc, chi tiết, nhận hàng, thông báo, lịch sử, hồ sơ và cài đặt.
- Đúng hai tủ mẫu: **L01** (sảnh A), **L02** (sảnh B). Mỗi tủ có một bưu kiện chờ và một bưu kiện lịch sử khi khởi tạo.
- Màn hình nhận hàng tính **TOTP thật bằng secret TEST công khai**, sáu chữ số (giữ số 0 đầu), HMAC-SHA1, Base32, T0=0 và chu kỳ 30 giây. Các secret TEST nằm riêng trong `src/data/demo-totp.ts`, không được dùng xác thực hoặc mở tủ thật.
- Mã tự đổi tại mốc Unix chia hết cho 30 giây. Bộ đếm hiển thị 30 → 1, thanh tiến trình dùng phần thời gian thực còn lại trong chu kỳ. Khi mở màn hình giữa chu kỳ, thời gian còn lại có thể dưới 30 giây. Không còn nút tạo lại thủ công.
- Khi trở về từ nền, ứng dụng lấy lại `Date.now()` và tính ngay chu kỳ hiện tại; không đếm bù từng giây. Bộ đếm dừng khi ở nền. Đồng hồ thiết bị phải chính xác; chưa có cơ chế đồng bộ thời gian với backend.
- “Mô phỏng đã nhận hàng” chỉ cập nhật bộ nhớ: giảm số kiện chờ, thêm lịch sử và thông báo mẫu. Không gửi lệnh mở tủ.
- Đánh dấu thông báo đã đọc, tùy chọn nhắc nhận hàng, đặt lại dữ liệu và đăng xuất đều hoạt động trong phiên demo. Tùy chọn nhắc chỉ minh họa, chưa đăng ký thông báo đẩy.
- Dữ liệu mất khi tải lại ứng dụng hoặc đăng xuất. Khôi phục bằng **Cá nhân → Cài đặt → Đặt lại demo**.
- Không gọi backend, Bluetooth, ESP-NOW, MQTT hay dịch vụ điều khiển phần cứng. Điều hướng có bảo vệ phiên demo chỉ phục vụ UI, không phải cơ chế bảo mật sản xuất.

## Tổ chức mã nguồn

| Thư mục | Vai trò |
| --- | --- |
| `src/app/` | Expo Router: root stack, login, 5 tab, chi tiết, pickup, settings |
| `src/screens/` | Giao diện từng màn hình |
| `src/components/resident/` | Nút, thẻ, typography, nhãn demo, biểu tượng, tab và thẻ bưu kiện dùng chung |
| `src/constants/resident-theme.ts` | Bảng màu và khoảng cách UI cư dân |
| `src/data/demo.ts` | Kiểu dữ liệu, cư dân, hai tủ và fixtures |
| `src/state/demo-context.tsx` | Phiên demo, bưu kiện, thông báo và tùy chọn trong bộ nhớ |
| `src/state/session-context.tsx` | Chọn Demo/Live, adapter SecureStore, vòng đời app và phiên Live |
| `src/auth/` | Client HTTPS, token store, vòng đời phiên Live có thể kiểm thử độc lập |
| `src/screens/live-screen.tsx`, `src/components/resident/mode-screen.tsx` | Hồ sơ/trạng thái backend và phân tách màn hình Demo/Live |
| `src/logic/parcels.ts` | Cập nhật nhận hàng mô phỏng và định dạng thời gian |
| `src/security/totp.ts` | Base32, TOTP HMAC-SHA1 và thời gian chu kỳ |
| `src/data/demo-totp.ts` | Hai secret TEST công khai dành riêng cho demo L01/L02 |
| `src/hooks/use-pickup-timer.ts` | TOTP theo đồng hồ thiết bị, tiến trình và xử lý foreground |
| `src/security/secret-vault.ts` | Kiểm tra/đọc/ghi/xóa credential cho tích hợp backend trong tương lai |
| `src/security/provisioned-secret-store.ts` | Adapter expo-secure-store, chưa được màn hình nào sử dụng |
| `scripts/test-demo.mjs`, `scripts/test-totp.mjs` | Kiểm thử demo, RFC vectors, thời gian, Base32 và hợp đồng lưu secret |
| `scripts/test-auth.mjs` | Mock auth, hết hạn, phân tách mode/origin, lỗi và lưu token |

Route và tab hướng dẫn Expo ban đầu được thay bằng luồng cư dân. Các component mẫu khác được giữ lại.

## Kiểm tra

```sh
npm run typecheck
npm run lint
npm run test:demo
npm run test:totp
npm run test:auth
```

Đóng gói Android JS bundle (không phải APK):

```sh
npx expo export --platform android --output-dir dist/android-preview
```

Checklist trên thiết bị: đăng nhập → mở từng tủ → xem TOTP → chờ bộ đếm chuyển 1 → 30 và mã tự đổi → xác nhận mô phỏng → kiểm tra dashboard/lịch sử/thông báo → đặt lại demo → đăng xuất. Để ứng dụng ở nền quá 30 giây rồi quay lại, kiểm tra mã và thời gian theo chu kỳ hiện tại.

## Chuẩn bị lưu secret production

`provisionedSecretStore` chỉ là lớp lưu cục bộ, chưa được gọi từ UI. Sau khi có tích hợp backend, một credential ID do backend xác định (chữ, số, `_`, `-`, tối đa 128 ký tự) dùng làm namespace để đọc/ghi/xóa secret. `save` yêu cầu nhãn nguồn `backend` và secret Base32 20–128 byte; nhãn này là hợp đồng nội bộ, không thay thế xác thực backend. Secret TEST không được ghi vào vault trong luồng demo.

Adapter dùng các API bất đồng bộ của `expo-secure-store`; iOS đặt `WHEN_UNLOCKED_THIS_DEVICE_ONLY`. Plugin SecureStore cấu hình loại trừ dữ liệu mã hóa khỏi Android Auto Backup trong bản build. Không dùng AsyncStorage hay plaintext fallback; bộ nhớ không hỗ trợ, dữ liệu hỏng và lỗi native đều được báo lỗi thay vì lấy secret demo. Web không có SecureStore native và không được dùng lưu credential production.

Mobile chưa gọi API enrollment/activation/revocation và chưa có UI nhập secret hoặc lệnh mở khóa. Backend đã có API enrollment nhưng chưa được tích hợp trong Phase 4A. Khi tích hợp secret cần gắn với tài khoản, quản lý thu hồi và xóa khi đăng xuất/đổi tài khoản. Secret đã lưu không được tự động coi là phiên đăng nhập hợp lệ. Kiểm thử vault sử dụng adapter giả; lưu trữ native phải được kiểm tra trên thiết bị khi tích hợp.

## Tài liệu tham chiếu

- [Expo SDK 58](https://docs.expo.dev/versions/v58.0.0/)
- [Expo Router Stack SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/router/stack/)
- [JavaScript tabs](https://docs.expo.dev/router/advanced/tabs/)
- [Protected routes](https://docs.expo.dev/router/advanced/protected/)
- [Expo Symbols SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/symbols/)
- [Expo SecureStore SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/securestore/)
- [Expo fetch SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/expo/#expofetch-api)
- [Biến môi trường Expo](https://docs.expo.dev/guides/environment-variables/)
- [RFC 6238 và Appendix B](https://www.rfc-editor.org/rfc/rfc6238.html#appendix-B)
- [noble-hashes HMAC](https://github.com/paulmillr/noble-hashes#hmac)

Phase 4A chỉ tích hợp đăng nhập và đọc hồ sơ/trạng thái TOTP. Luồng nhận hàng thật chưa được bật.
