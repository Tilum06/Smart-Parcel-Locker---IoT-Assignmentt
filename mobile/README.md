# Smart Parcel — Resident Mobile UI

Resident App MVP tiếng Việt, Android-first, trên dự án Expo SDK 58 / React Native / Expo Router hiện có. Live Mode có đăng nhập, bưu kiện/tủ, lịch sử, thông báo trong ứng dụng, TOTP riêng của cư dân và luồng nhận hàng theo API kiosk hiện tại. Demo Mode và TOTP TEST giữ nguyên. Bản MVP này không thêm dependency, backend API, firmware hay hạ tầng push.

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
6. Kiểm tra username, số điện thoại, mã phòng (giữ số 0 đầu) tại Trang chủ/Cá nhân. Chọn **Kích hoạt TOTP / Quản lý TOTP** để mở màn hình riêng. Nhập lại mật khẩu, chọn **Đăng ký TOTP an toàn**, sau khi secret đã được lưu và đọc lại từ SecureStore, chọn **Xác nhận kích hoạt TOTP**. Không nhập secret TEST, không tạo secret production trên điện thoại.
7. Đóng/mở app: app bắt đầu ở Demo Mode, **chưa gọi backend**; chọn Live Mode để khôi phục token từ SecureStore và xác minh lại backend. Đăng xuất Live xóa token cục bộ và gọi logout backend. Nếu mất mạng, token cục bộ vẫn bị xóa; phiên từ xa tự hết hạn nếu không thu hồi được.
8. Thử sai mật khẩu, tài khoản sai quyền và phiên hết hạn (backend hiện cấp phiên 1 giờ); đưa app về nền rồi quay lại. HTTP 401/403 hoặc hết `expires_in` đưa về đăng nhập, không tự chuyển sang phiên demo. Kiểm tra Demo Mode sau khi đăng xuất: hai tủ L01/L02, TOTP và mô phỏng nhận hàng vẫn hoạt động.

Token chỉ được lưu bằng SecureStore, namespace riêng `smart-parcel.auth.v1`, kèm origin và hạn dùng; bản ghi token không lưu mật khẩu/hồ sơ/TOTP secret. Token của origin khác hoặc dữ liệu hỏng/hết hạn bị xóa trước khi gửi request. Mọi request dùng origin cấu hình cố định, chặn redirect, không gửi cookie và có timeout 15 giây. Không có plaintext fallback; web không hỗ trợ Live login khi SecureStore native không khả dụng. Nếu SecureStore không xóa được phiên, app báo lỗi và cung cấp nút thử xóa lại.

Live enrollment gọi đúng các API đã có: `POST /api/v1/me/totp/enrollments` với password; `POST /api/v1/me/totp/enrollments/{credential_id}/activate` với TOTP tự tính từ secret backend; `POST /api/v1/me/totp/{credential_id}/revoke` chỉ để hủy PENDING bằng password. Mỗi mutation có UUID `X-Request-ID`. App không có thao tác thu hồi ACTIVE trong phase này.

Backend cần cấu hình các khóa mã hóa/fingerprint của Phase 3G ở phía server để mutation hoạt động. Không đưa các khóa này vào app hay biến `EXPO_PUBLIC_`. App không sửa enforcement HTTPS hoặc certificate validation.

Sau activation, backend đã tiêu thụ time step đó: app che mã cho tới chu kỳ kế tiếp theo `activated_at`, kể cả khi response activation bị mất hoặc app khởi động lại. Màn hình TOTP dùng đồng hồ thiết bị, sáu chữ số giữ số 0 đầu, bộ đếm 30 → 1 và thanh tiến trình cùng chu kỳ Unix. Khi trở lại từ nền, lấy lại đồng hồ và đồng bộ trạng thái; không đếm bù từng giây. Bật ngày giờ tự động: backend chỉ chấp nhận time step hiện tại, không có clock-skew fallback.

Thử trên Samsung: NOT_ENROLLED → nhập sai mật khẩu → nhập đúng → PENDING → activation → ACTIVE → chờ mã hiện ở chu kỳ tiếp theo → đưa app về nền hơn 30 giây rồi quay lại. Kiểm tra countdown đổi 1 → 30, mã đổi theo chu kỳ, logout rồi login lại đúng tài khoản; thử tài khoản khác và kiểm tra không thấy credential trước. Thử mất mạng ở enrollment/activation rồi dùng **Đồng bộ / Khôi phục đăng ký**. Các bài test tự động dùng backend/SecureStore giả; chưa xác minh Live Mode trên thiết bị với HTTPS backend thật.

Chi tiết/pickup tự chọn giao diện Demo hoặc Live theo phiên. Route `/totp` chỉ mở cho Live; không dùng secret TEST làm credential Live.

## Bưu kiện, thông báo và nhận hàng MVP

- Dùng `GET /api/v1/parcels` và `GET /api/v1/transactions` với bearer cư dân hiện tại. Backend lọc ownership; app kiểm tra lại resident ID và bỏ giao dịch không có trong danh sách bưu kiện của mình. Không gửi account/resident ID do người dùng nhập lên server. Vị trí L01/L02 lấy từ giao dịch, không suy đoán hoặc dùng địa chỉ demo.
- Trang chủ hiển thị phòng, số kiện trong tủ, L01/L02 và các kiện đang theo dõi. Tab Bưu kiện có tìm mã, lọc tủ và chi tiết. API chưa có carrier/tracking/description; app chỉ hiển thị dữ liệu thực hiện có: mã bưu kiện, cỡ, tủ, trạng thái và thời gian.
- Lịch sử chỉ nhận bưu kiện `COMPLETED` có giao dịch `PICKUP` mới nhất `COMPLETED`, `confirmed=1`, `active=0`. Thời gian đóng cửa lấy từ `transactions.closed_at`; nếu thiếu thì ghi rõ thời gian bắt đầu phiên nhận. Snapshot chưa đồng bộ hoặc lỗi thiết bị không được tự coi là đã nhận.
- Polling mỗi **5 giây khi app active**, dừng khi về nền, đọc ngay khi mở lại. Các lượt đọc trùng nhau dùng chung request đang chạy. Thông báo được tạo khi lần đầu thấy bưu kiện `STORED/PICKUP_PENDING` và giao dịch deposit hoàn tất. Khi mới đăng nhập, các kiện đang ở tủ cũng xuất hiện như thông báo chưa đọc. Không lặp lại thông báo sau mỗi poll; hỗ trợ đánh dấu đã đọc và badge tab.
- Thông báo/read flags chỉ ở bộ nhớ phiên. Logout hoặc đổi tài khoản xóa dữ liệu, badge và mã kiosk đang retry; không có Firebase/push hay polling khi app đóng. Lỗi kết nối giữ dữ liệu lần đồng bộ trước kèm cảnh báo; có nút tải lại và kéo xuống để refresh.

**Luồng nhận hàng hiện tại:**

1. Người gửi hoàn tất deposit bằng luồng backend/thiết bị có sẵn. Bưu kiện cư dân chuyển `STORED`; app tự tải và báo hàng đến.
2. Tại kiosk/operator hiện có, cấp phiên qua `POST /api/v1/kiosk-sessions` cho đúng parcel. API này chỉ dành cho KIOSK/ADMIN; app cư dân không tự tạo phiên. Kiosk phải cung cấp `session_id` và `code` cho cư dân trong hạn **30 giây**, một lần, tối đa 5 lần sai theo backend.
3. Trong app: Bưu kiện → Chi tiết → **Nhận tại tủ**, nhập hai giá trị đó rồi gửi `POST /api/v1/pickups/{parcel_id}` với `X-Request-ID`. Backend kiểm tra bearer, ownership, phiên kiosk, replay/expiry, tủ online/occupied và tạo pickup/UNLOCK intent đúng giao thức cũ. Không có endpoint unlock trực tiếp trong app.
4. Sau khi thực sự lấy hàng và đóng cửa, cư dân chọn **Tôi đã lấy hàng và đóng cửa**, xác nhận lại để gọi `POST /api/v1/pickups/{parcel_id}/confirm`. HTTP 200 chỉ ghi nhận thao tác; app không sửa parcel thành `COMPLETED` dựa vào response này.
5. Chờ backend kiểm chứng cửa OPEN→CLOSED, CLOSED còn mới và LOCK_APPLIED đúng transaction/command theo lifecycle hiện tại. App tải lại GETs; chỉ khi trạng thái backend hoàn tất mới chuyển sang lịch sử. Khi offline/EXCEPTION/thiếu bằng chứng, vẫn hiển thị đang chờ hoặc cần hỗ trợ. Không tạo sự kiện thiết bị giả hay bỏ qua kiểm tra.

Nếu response bị mất, app giữ request ID/payload kiosk trong bộ nhớ để **thử lại đúng yêu cầu**; trước retry luôn đọc trạng thái để tránh khởi tạo lần nữa nếu server đã nhận. Xác nhận pickup dùng ID riêng theo giao dịch. Không lưu code kiosk vào disk/log; bỏ cache khi backend đã sang bước nhận hàng hoặc logout. Sau restart, đọc trạng thái backend trước, chỉ xin phiên kiosk mới nếu bưu kiện vẫn `STORED`.

**Giới hạn tích hợp:** backend hiện chưa có endpoint xác thực pickup bằng room_code + resident TOTP. Màn hình TOTP/enrollment vẫn hoạt động, nhưng mã sáu chữ số không thay thế `code` kiosk hiện tại. MVP dùng đúng protocol cũ; không đổi firmware/kiosk trong tác vụ này. Gateway/thiết bị hiện có phải chuyển bằng chứng thật về backend để Live pickup hoàn tất. Chưa xác minh end-to-end trên Samsung + HTTPS backend + tủ thật.

Checklist nhanh: login cư dân → deposit vào L01/L02 bằng hệ thống hiện có → chờ tối đa một chu kỳ poll → xem badge/thông báo → lọc/chi tiết bưu kiện → lấy phiên kiosk mới → yêu cầu pickup → lấy hàng/đóng cửa → xác nhận → kiểm tra vẫn chờ khi chưa có LOCK_APPLIED → lịch sử chỉ hiện sau khi backend hoàn tất. Thử tắt mạng, đưa app về nền rồi mở lại, hết phiên login, logout và chuyển sang Demo để kiểm tra phân tách dữ liệu.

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
| `src/auth/resident-data.ts`, `src/logic/resident-parcels.ts` | Dữ liệu bưu kiện/giao dịch, polling, thông báo, retry và pickup không optimistic |
| `src/screens/live-parcels-panel.tsx`, `src/screens/live-parcel-screen.tsx` | Dashboard/danh sách/lịch sử/thông báo, chi tiết và nhận hàng Live |
| `src/auth/totp-enrollment.ts` | Enrollment/activation, retry theo phiên, xác nhận lưu secret và chặn chu kỳ đã dùng |
| `src/security/enrollment-store.ts` | Namespace theo backend/tài khoản/credential, nhật ký khôi phục trong SecureStore |
| `src/screens/live-totp-screen.tsx`, `src/app/totp.tsx` | Màn hình Live TOTP và route được bảo vệ |
| `src/screens/live-screen.tsx`, `src/components/resident/mode-screen.tsx` | Hồ sơ/trạng thái backend và phân tách màn hình Demo/Live |
| `src/logic/parcels.ts` | Cập nhật nhận hàng mô phỏng và định dạng thời gian |
| `src/security/totp.ts` | Base32, TOTP HMAC-SHA1 và thời gian chu kỳ |
| `src/data/demo-totp.ts` | Hai secret TEST công khai dành riêng cho demo L01/L02 |
| `src/hooks/use-pickup-timer.ts` | TOTP theo đồng hồ thiết bị, tiến trình và xử lý foreground |
| `src/security/secret-vault.ts` | Kiểm tra/đọc/ghi/xóa credential cho tích hợp backend trong tương lai |
| `src/security/provisioned-secret-store.ts` | Adapter expo-secure-store dùng bởi enrollment Live; vault cũ không được Live đọc |
| `scripts/test-demo.mjs`, `scripts/test-totp.mjs` | Kiểm thử demo, RFC vectors, thời gian, Base32 và hợp đồng lưu secret |
| `scripts/test-auth.mjs` | Mock auth, hết hạn, phân tách mode/origin, lỗi và lưu token |
| `scripts/test-enrollment.mjs` | Enrollment/activation, lỗi, restart, retry, ownership và chu kỳ đã dùng |
| `scripts/test-resident-data.mjs` | Mock Live parcels/polling/history/pickup, replay-safe retry, ownership và Demo isolation |

Route và tab hướng dẫn Expo ban đầu được thay bằng luồng cư dân. Các component mẫu khác được giữ lại.

## Kiểm tra

```sh
npm run typecheck
npm run lint
npm run test:demo
npm run test:totp
npm run test:auth
npm run test:enrollment
npm run test:resident
# Hoặc chạy toàn bộ mobile tests:
npm test
```

Đóng gói Android JS bundle (không phải APK):

```sh
npx expo export --platform android --output-dir dist/android-preview
```

Checklist trên thiết bị: đăng nhập → mở từng tủ → xem TOTP → chờ bộ đếm chuyển 1 → 30 và mã tự đổi → xác nhận mô phỏng → kiểm tra dashboard/lịch sử/thông báo → đặt lại demo → đăng xuất. Để ứng dụng ở nền quá 30 giây rồi quay lại, kiểm tra mã và thời gian theo chu kỳ hiện tại.

## Lưu và khôi phục credential Live

`enrollmentStore` tái sử dụng adapter/vault hiện có. Key secret được tách bằng SHA-256 của HTTPS origin + resident ID + username, rồi thêm credential UUID. Hai giá trị tài khoản lấy từ API `/residents` đã xác thực; API hiện chưa trả account ID. Credential ID phải khớp status backend hiện tại. Vault không gắn tài khoản cũ (`provisionedSecretStore`) không bao giờ được đọc bởi Live Mode. Secret Base32 phải có 20–128 byte, chỉ được nhận qua flow backend; không có nhập tay hoặc fallback TEST.

Trước khi POST enrollment, app lưu request ID cùng fingerprint của phiên setup vào SecureStore. Không lưu password, bearer hay OTP trong nhật ký. Khi response bị mất hoặc ghi secret thất bại, cùng phiên có thể nhập lại **cùng mật khẩu** và dùng cùng request ID để lấy lại PENDING secret. Activation lưu request ID + time step, tái tạo đúng OTP cũ cho retry chưa rõ kết quả; không đổi payload dưới cùng ID. Nếu status đã ACTIVE, dùng status để khôi phục, không gửi activation lần hai. Không tự động retry mutation hoặc vượt rate limit.

Nếu đã đổi bearer/đăng nhập lại, PENDING không được kích hoạt bằng phiên mới: hủy PENDING bằng password rồi đăng ký lại. Nếu mất/hỏng metadata PENDING, password cancellation là đường phục hồi; nếu enrollment hết hạn, có thể tạo enrollment mới. Secret ghi thành công nhưng metadata chưa ghi xong được dò lại bằng credential ID từ backend trong đúng phiên.

Logout, hết phiên hoặc đổi tài khoản lập tức dừng controller và xóa tham chiếu secret trong bộ nhớ; request hoàn thành muộn không được xuất bản code hay ghi secret sau khi phiên đóng. Secret đã lưu được giữ trong SecureStore theo tài khoản để tài khoản đó có thể dùng lại sau login; chỉ được tải khi phiên xác thực mới và status backend ACTIVE/PENDING trùng credential ID. Revocation/expiry được phát hiện khi đồng bộ và xóa secret tương ứng. Việc xóa/đổi app hoặc mất secret ACTIVE không thể phục hồi qua API hiện tại; cần quản trị viên thu hồi và thiết lập lại. App báo thiếu credential thay vì hiển thị mã demo.

Adapter dùng các API bất đồng bộ của `expo-secure-store`; iOS đặt `WHEN_UNLOCKED_THIS_DEVICE_ONLY`. Plugin SecureStore cấu hình loại trừ dữ liệu mã hóa khỏi Android Auto Backup trong bản build. Không dùng AsyncStorage hay plaintext fallback; bộ nhớ không hỗ trợ, dữ liệu hỏng và lỗi native đều được báo lỗi thay vì lấy secret demo. Web không có SecureStore native và không được dùng lưu credential production.

Secret đã lưu không được tự động coi là phiên đăng nhập hợp lệ. Không hiển thị raw secret trên UI và không lưu secret trong public React state. Kiểm thử vault sử dụng adapter giả; lưu trữ native và TLS thực tế vẫn phải kiểm tra trên thiết bị.

## Tài liệu tham chiếu

- [Expo SDK 58](https://docs.expo.dev/versions/v58.0.0/)
- [Expo Router Stack SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/router/stack/)
- [JavaScript tabs](https://docs.expo.dev/router/advanced/tabs/)
- [Protected routes](https://docs.expo.dev/router/advanced/protected/)
- [Expo Symbols SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/symbols/)
- [Expo SecureStore SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/securestore/)
- [Expo Crypto SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/crypto/#cryptorandomuuid)
- [Expo fetch SDK 58](https://docs.expo.dev/versions/v58.0.0/sdk/expo/#expofetch-api)
- [Biến môi trường Expo](https://docs.expo.dev/guides/environment-variables/)
- [RFC 6238 và Appendix B](https://www.rfc-editor.org/rfc/rfc6238.html#appendix-B)
- [noble-hashes HMAC](https://github.com/paulmillr/noble-hashes#hmac)

Resident App MVP hoàn tất trong phạm vi các API hiện có; pickup bằng resident TOTP chưa được backend/kiosk hỗ trợ.
