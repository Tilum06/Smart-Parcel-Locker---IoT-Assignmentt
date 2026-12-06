# Smart Parcel — Resident Mobile UI

Giao diện cư dân tiếng Việt, Android-first, trên dự án Expo SDK 58 / React Native / Expo Router hiện có. Phase 2 chỉ thay mã nhận hàng mẫu bằng TOTP RFC 6238 và chuẩn bị SecureStore; giữ nguyên điều hướng và luồng demo. Thêm `@noble/hashes` và `expo-secure-store` bằng `npx expo install`.

## Chạy ứng dụng

Yêu cầu Node.js 22.18+ (để chạy cả kiểm thử TypeScript bằng Node), npm và môi trường Expo SDK 58 tương thích.

```sh
cd mobile
npm ci
npm start
```

Nhấn `a` để mở Android emulator, hoặc quét QR bằng Expo Go hỗ trợ SDK 58. Có thể dùng `npm run web` để xem bản web. Nếu đã cài dependencies thì bỏ qua `npm ci`.

Đăng nhập bằng mã căn hộ mẫu **A-1208** đã điền sẵn. Không sử dụng mật khẩu hay thông tin tài khoản thật.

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
| `src/logic/parcels.ts` | Cập nhật nhận hàng mô phỏng và định dạng thời gian |
| `src/security/totp.ts` | Base32, TOTP HMAC-SHA1 và thời gian chu kỳ |
| `src/data/demo-totp.ts` | Hai secret TEST công khai dành riêng cho demo L01/L02 |
| `src/hooks/use-pickup-timer.ts` | TOTP theo đồng hồ thiết bị, tiến trình và xử lý foreground |
| `src/security/secret-vault.ts` | Kiểm tra/đọc/ghi/xóa credential cho tích hợp backend trong tương lai |
| `src/security/provisioned-secret-store.ts` | Adapter expo-secure-store, chưa được màn hình nào sử dụng |
| `scripts/test-demo.mjs`, `scripts/test-totp.mjs` | Kiểm thử demo, RFC vectors, thời gian, Base32 và hợp đồng lưu secret |

Route và tab hướng dẫn Expo ban đầu được thay bằng luồng cư dân. Các component mẫu khác được giữ lại.

## Kiểm tra

```sh
npm run typecheck
npm run lint
npm run test:demo
npm run test:totp
```

Đóng gói Android JS bundle (không phải APK):

```sh
npx expo export --platform android --output-dir dist/android-preview
```

Checklist trên thiết bị: đăng nhập → mở từng tủ → xem TOTP → chờ bộ đếm chuyển 1 → 30 và mã tự đổi → xác nhận mô phỏng → kiểm tra dashboard/lịch sử/thông báo → đặt lại demo → đăng xuất. Để ứng dụng ở nền quá 30 giây rồi quay lại, kiểm tra mã và thời gian theo chu kỳ hiện tại.

## Chuẩn bị lưu secret production

`provisionedSecretStore` chỉ là lớp lưu cục bộ, chưa được gọi từ UI. Sau khi có tích hợp backend, một credential ID do backend xác định (chữ, số, `_`, `-`, tối đa 128 ký tự) dùng làm namespace để đọc/ghi/xóa secret. `save` yêu cầu nhãn nguồn `backend` và secret Base32 20–128 byte; nhãn này là hợp đồng nội bộ, không thay thế xác thực backend. Secret TEST không được ghi vào vault trong luồng demo.

Adapter dùng các API bất đồng bộ của `expo-secure-store`; iOS đặt `WHEN_UNLOCKED_THIS_DEVICE_ONLY`. Plugin SecureStore cấu hình loại trừ dữ liệu mã hóa khỏi Android Auto Backup trong bản build. Không dùng AsyncStorage hay plaintext fallback; bộ nhớ không hỗ trợ, dữ liệu hỏng và lỗi native đều được báo lỗi thay vì lấy secret demo. Web không có SecureStore native và không được dùng lưu credential production.

Chưa có API enrollment, UI nhập secret, xác thực Live Mode hay lệnh mở khóa. Khi tích hợp backend cần quyết định vòng đời credential, gắn với tài khoản, thu hồi và xóa khi đăng xuất/đổi tài khoản. Secret đã lưu không được tự động coi là phiên đăng nhập hợp lệ. Kiểm thử vault sử dụng adapter giả; lưu trữ native phải được kiểm tra trên thiết bị khi tích hợp.

## Tài liệu tham chiếu

- [Expo SDK 58](https://docs.expo.dev/versions/v58.0.0/)
- [Expo Router Stack SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/router/stack/)
- [JavaScript tabs](https://docs.expo.dev/router/advanced/tabs/)
- [Protected routes](https://docs.expo.dev/router/advanced/protected/)
- [Expo Symbols SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/symbols/)
- [Expo SecureStore SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/securestore/)
- [RFC 6238 và Appendix B](https://www.rfc-editor.org/rfc/rfc6238.html#appendix-B)
- [noble-hashes HMAC](https://github.com/paulmillr/noble-hashes#hmac)

Phase 2 TOTP đã triển khai. Xác thực production và tích hợp backend/phần cứng vẫn chưa được bật.
