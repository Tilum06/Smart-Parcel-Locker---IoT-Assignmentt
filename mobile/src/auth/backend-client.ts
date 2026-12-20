import { parseParcelTransactions, parseResidentParcels } from '../logic/resident-parcels.ts';

/** The configured HTTPS origin is the sole trust boundary for Live requests. */
export function backendOrigin(value: string | undefined): string {
  if (!value?.trim()) throw new Error('Chưa cấu hình EXPO_PUBLIC_BACKEND_URL.');
  let url: URL;
  try { url = new URL(value.trim()); } catch { throw new Error('Địa chỉ backend không hợp lệ.'); }
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || url.pathname !== '/') {
    throw new Error('Backend phải là HTTPS origin, không có đường dẫn, tài khoản hoặc tham số.');
  }
  return url.origin;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  constructor(status: number, message: string, code = '') { super(message); this.status = status; this.code = code; }
}

export type Resident = { id: number; username: string; room_code: string; phone: string };
export type Room = { id: number; room_code: string };
export type TotpStatus = {
  state: 'NOT_ENROLLED' | 'PENDING' | 'ACTIVE' | 'REVOKED' | 'EXPIRED';
  algorithm: 'SHA1'; digits: 6; period_seconds: 30;
  window_steps: 0;
  credential_id: string | null; pending_expires_at: number | null;
  activated_at: number | null; revoked_at: number | null; server_time: number;
};
export type LiveProfile = { resident: Resident; room: Room; totp: TotpStatus };
export type Session = { origin: string; token: string; expiresAt: number };
export type Transport = (url: string, init: RequestInit) => Promise<{
  status: number; url: string; redirected: boolean; json(): Promise<unknown>;
}>;

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Phản hồi dịch vụ chưa hợp lệ. Vui lòng thử lại.');
  return value as Record<string, unknown>;
}
function invalid(): never { throw new Error('Phản hồi dịch vụ chưa hợp lệ. Vui lòng thử lại.'); }

export const isCredentialId = (value: unknown): value is string => typeof value === 'string'
  && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);
const timestamp = (value: unknown): value is number => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
function parseStatus(value: unknown): TotpStatus {
  const data = record(value);
  if (!['NOT_ENROLLED', 'PENDING', 'ACTIVE', 'REVOKED', 'EXPIRED'].includes(String(data.state))
    || data.algorithm !== 'SHA1' || data.digits !== 6 || data.period_seconds !== 30 || data.window_steps !== 0
    || !timestamp(data.server_time) || (data.state === 'NOT_ENROLLED' ? data.credential_id !== null : !isCredentialId(data.credential_id))
    || !['pending_expires_at', 'activated_at', 'revoked_at'].every((key) => data[key] === null || timestamp(data[key]))
    || data.state === 'PENDING' && !timestamp(data.pending_expires_at)
    || data.state === 'ACTIVE' && !timestamp(data.activated_at)) invalid();
  return { state: data.state as TotpStatus['state'], algorithm: 'SHA1', digits: 6, period_seconds: 30, window_steps: 0,
    credential_id: data.credential_id as string | null, pending_expires_at: data.pending_expires_at as number | null,
    activated_at: data.activated_at as number | null, revoked_at: data.revoked_at as number | null, server_time: data.server_time as number };
}

const enrollmentErrors: Record<string, string> = {
  pickup_selection_locked: 'Chờ chu kỳ TOTP tiếp theo trước khi đổi kiện hoặc chọn lại.',
  totp_step_consumed: 'Mã chu kỳ này đã dùng. Chờ chu kỳ tiếp theo rồi chọn kiện.',
  totp_not_active: 'Hãy thiết lập mã nhận hàng trước khi chọn kiện.',
  selected_parcel_unavailable: 'Kiện đã chọn chưa sẵn sàng. Hãy tải lại danh sách.',
  reauthentication_failed: 'Mật khẩu xác nhận không đúng. Vui lòng nhập lại.',
  invalid_setup_session: 'Yêu cầu thiết lập thuộc lần đăng nhập trước. Vui lòng thiết lập lại.',
  enrollment_expired: 'Đăng ký đã hết hạn. Vui lòng đăng ký lại.',
  enrollment_response_unavailable: 'Không thể tiếp tục yêu cầu trước. Vui lòng thử thiết lập lại.',
  totp_verification_failed: 'Mã TOTP không hợp lệ hoặc đã hết chu kỳ. Kiểm tra ngày giờ tự động trên điện thoại rồi thử lại.',
  totp_enrollment_pending: 'Đã có đăng ký đang chờ. Hãy đồng bộ hoặc khôi phục đăng ký.',
  totp_already_active: 'Mã nhận hàng đã được thiết lập. Vui lòng cập nhật lại.',
  invalid_state_transition: 'Trạng thái TOTP đã thay đổi. Hãy đồng bộ lại.',
  request_id_payload_conflict: 'Dữ liệu retry không khớp. Hãy đồng bộ trước khi thử lại.',
  rate_limited: 'Thao tác quá nhiều lần. Vui lòng chờ rồi thử lại.',
  totp_service_unavailable: 'Dịch vụ mã nhận hàng tạm thời chưa sẵn sàng. Vui lòng thử lại sau.',
};
const pickupErrors: Record<string, string> = {
  invalid_kiosk_session: 'Phiên kiosk đã hết hạn, đã dùng hoặc không khớp bưu kiện. Hãy lấy phiên mới tại kiosk.',
  invalid_kiosk_code: 'Mã phiên kiosk không đúng. Kiểm tra mã do kiosk cấp.',
  not_parcel_owner: 'Bưu kiện không thuộc tài khoản của bạn.',
  parcel_not_found: 'Không tìm thấy bưu kiện.',
  locker_unavailable: 'Tủ chưa sẵn sàng hoặc đang mất kết nối. Vui lòng thử lại tại kiosk.',
  invalid_state_transition: 'Trạng thái nhận hàng đã thay đổi. Hãy tải lại thông tin.',
  request_id_payload_conflict: 'Yêu cầu retry không khớp. Hãy đồng bộ trạng thái trước khi thử lại.',
};

export function createBackendClient(baseUrl: string, transport: Transport, now = Date.now) {
  const origin = backendOrigin(baseUrl);
  // Resident app can confirm an existing pickup, never start an unlock. Kiosk has its own API.
  type Path = '/auth/login' | '/auth/logout' | '/residents' | '/rooms' | '/me/totp'
    | '/me/totp/pickup-intent' | '/me/totp/enrollments' | `/me/totp/enrollments/${string}/activate` | `/me/totp/${string}/revoke`
    | '/parcels' | '/transactions' | `/pickups/${string}/confirm`;
  async function request(path: Path, session?: Session, body?: object, requestId?: string) {
    if (requestId && !isCredentialId(requestId)) invalid();
    if (session && session.origin !== origin) throw new Error('Phiên đăng nhập thuộc backend khác.');
    if (session && session.expiresAt <= now()) throw new ApiError(401, 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15_000);
    try {
      const response = await transport(`${origin}/api/v1${path}`, {
        method: body || path === '/auth/logout' || path.startsWith('/pickups/') ? 'POST' : 'GET',
        headers: { Accept: 'application/json', ...(body ? { 'Content-Type': 'application/json' } : {}),
          ...(session ? { Authorization: `Bearer ${session.token}` } : {}), ...(requestId ? { 'X-Request-ID': requestId } : {}) },
        body: body ? JSON.stringify(body) : undefined,
        // expo/fetch enforces this natively: never forward credentials through redirects.
        redirect: 'error', credentials: 'omit', cache: 'no-store', signal: controller.signal,
      });
      if (response.redirected || response.url !== `${origin}/api/v1${path}`) throw new Error('Backend chuyển hướng không được phép.');
      if (response.status === 401) throw new ApiError(401, path === '/auth/login'
        ? 'Tên đăng nhập hoặc mật khẩu không đúng.' : 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
      if (response.status >= 400 && path.startsWith('/me/totp/')) {
        let detail = '';
        try { const data = record(await response.json()); if (typeof data.detail === 'string' && Object.hasOwn(enrollmentErrors, data.detail)) detail = data.detail; } catch { /* Redact unknown error bodies. */ }
        if (detail) throw new ApiError(response.status, enrollmentErrors[detail], detail);
      }
      if (response.status >= 400 && path.startsWith('/pickups/')) {
        let detail = '';
        try { const data = record(await response.json()); if (typeof data.detail === 'string' && Object.hasOwn(pickupErrors, data.detail)) detail = data.detail; } catch { /* Never surface arbitrary backend input/error bodies. */ }
        if (detail) throw new ApiError(response.status, pickupErrors[detail], detail);
      }
      if (response.status === 403) throw new ApiError(403, 'Vui lòng sử dụng tài khoản cư dân.', 'role_forbidden');
      if (response.status === 426) throw new ApiError(426, 'Kết nối chưa được bảo mật. Vui lòng liên hệ ban quản lý.');
      if (response.status < 200 || response.status >= 300) throw new ApiError(response.status,
        response.status === 429 ? 'Thao tác quá nhiều lần. Vui lòng thử lại sau.' : 'Dịch vụ tạm thời chưa sẵn sàng. Vui lòng thử lại.');
      return await response.json();
    } catch (error) {
      if (error instanceof ApiError) throw error;
      // Never surface server bodies, transport internals, credentials or bearer headers.
      throw new Error('Không thể kết nối dịch vụ. Kiểm tra mạng và thử lại.');
    } finally { clearTimeout(timeout); }
  }
  return {
    origin,
    async login(username: string, password: string): Promise<Session> {
      const data = record(await request('/auth/login', undefined, { username, password }));
      if (typeof data.access_token !== 'string' || !/^[A-Za-z0-9_-]{20,512}$/.test(data.access_token)
        || data.token_type !== 'bearer' || typeof data.expires_in !== 'number'
        || !Number.isSafeInteger(data.expires_in) || data.expires_in <= 0 || data.expires_in > 86_400) invalid();
      return { origin, token: data.access_token as string, expiresAt: now() + (data.expires_in as number) * 1000 };
    },
    async profile(session: Session): Promise<LiveProfile> {
      // Check the RESIDENT-only route first; do not fetch admin directories.
      const status = parseStatus(await request('/me/totp', session));
      const residents = await request('/residents', session);
      const rooms = await request('/rooms', session);
      if (!Array.isArray(residents) || residents.length !== 1 || !Array.isArray(rooms) || rooms.length !== 1) invalid();
      const resident = record(residents[0]); const room = record(rooms[0]);
      if (!Number.isSafeInteger(resident.id) || Number(resident.id) <= 0 || !Number.isSafeInteger(room.id) || Number(room.id) <= 0
        || typeof resident.username !== 'string' || typeof resident.phone !== 'string'
        || typeof resident.room_code !== 'string' || resident.room_code !== room.room_code) invalid();
      if (session.expiresAt <= now()) throw new ApiError(401, 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
      // Explicit projection: do not retain any unexpected secret/encryption fields.
      return { resident: { id: Number(resident.id), username: resident.username as string, phone: resident.phone as string, room_code: resident.room_code as string },
        room: { id: Number(room.id), room_code: room.room_code as string },
        totp: status };
    },
    async totpStatus(session: Session) { return parseStatus(await request('/me/totp', session)); },
    async enroll(session: Session, password: string, requestId: string) {
      const data = record(await request('/me/totp/enrollments', session, { password }, requestId));
      const status = parseStatus(data);
      if (status.state !== 'PENDING' || data.source !== 'backend' || typeof data.secret !== 'string'
        || data.expires_at !== status.pending_expires_at) invalid();
      return { status, secret: data.secret as string };
    },
    async activate(session: Session, credentialId: string, totp: string, requestId: string) {
      if (!isCredentialId(credentialId) || !/^[0-9]{6}$/.test(totp)) invalid();
      const data = record(await request(`/me/totp/enrollments/${credentialId}/activate`, session, { totp }, requestId));
      const status = parseStatus(data);
      if (status.state !== 'ACTIVE' || status.credential_id !== credentialId
        || data.pickup_available_from !== (Math.floor(status.activated_at! / 30) + 1) * 30) invalid();
      return status;
    },
    async cancelPending(session: Session, credentialId: string, password: string, requestId: string) {
      if (!isCredentialId(credentialId)) invalid();
      const status = parseStatus(await request(`/me/totp/${credentialId}/revoke`, session, { password }, requestId));
      if (status.state !== 'REVOKED' || status.credential_id !== credentialId) invalid();
      return status;
    },
    async logout(session: Session) { await request('/auth/logout', session); },
    async residentParcels(session: Session, residentId: number) {
      const parcels = parseResidentParcels(await request('/parcels', session), residentId);
      const transactions = parseParcelTransactions(await request('/transactions', session), parcels);
      return { parcels, transactions };
    },
    async selectPickup(session: Session, parcelId: string) {
      if (!isCredentialId(parcelId)) invalid();
      const data = record(await request('/me/totp/pickup-intent', session, { parcel_id: parcelId }));
      if (data.parcel_id !== parcelId || !timestamp(data.expires_at) || !timestamp(data.server_time)
        || data.expires_at <= data.server_time) invalid();
      return { parcel_id: parcelId, expires_at: data.expires_at as number };
    },
    async confirmPickup(session: Session, parcelId: string, requestId: string) {
      if (!isCredentialId(parcelId) || !isCredentialId(requestId)) invalid();
      // A successful confirmation response does NOT prove physical collection.
      await request(`/pickups/${parcelId}/confirm`, session, undefined, requestId);
    },
  };
}
