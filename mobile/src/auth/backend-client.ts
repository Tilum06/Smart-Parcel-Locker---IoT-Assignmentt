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
  constructor(status: number, message: string) { super(message); this.status = status; }
}

export type Resident = { id: number; username: string; room_code: string; phone: string };
export type Room = { id: number; room_code: string };
export type TotpStatus = {
  state: 'NOT_ENROLLED' | 'PENDING' | 'ACTIVE' | 'REVOKED' | 'EXPIRED';
  algorithm: 'SHA1'; digits: 6; period_seconds: 30;
};
export type LiveProfile = { resident: Resident; room: Room; totp: TotpStatus };
export type Session = { origin: string; token: string; expiresAt: number };
export type Transport = (url: string, init: RequestInit) => Promise<{
  status: number; url: string; redirected: boolean; json(): Promise<unknown>;
}>;

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Phản hồi backend không hợp lệ.');
  return value as Record<string, unknown>;
}
function invalid(): never { throw new Error('Phản hồi backend không hợp lệ.'); }

export function createBackendClient(baseUrl: string, transport: Transport, now = Date.now) {
  const origin = backendOrigin(baseUrl);
  // Closed set: no client-supplied URLs and no enrollment, pickup or unlock APIs.
  type Path = '/auth/login' | '/auth/logout' | '/residents' | '/rooms' | '/me/totp';
  async function request(path: Path, session?: Session, body?: object) {
    if (session && session.origin !== origin) throw new Error('Phiên đăng nhập thuộc backend khác.');
    if (session && session.expiresAt <= now()) throw new ApiError(401, 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15_000);
    try {
      const response = await transport(`${origin}/api/v1${path}`, {
        method: body || path === '/auth/logout' ? 'POST' : 'GET',
        headers: { Accept: 'application/json', ...(body ? { 'Content-Type': 'application/json' } : {}),
          ...(session ? { Authorization: `Bearer ${session.token}` } : {}) },
        body: body ? JSON.stringify(body) : undefined,
        // expo/fetch enforces this natively: never forward credentials through redirects.
        redirect: 'error', credentials: 'omit', cache: 'no-store', signal: controller.signal,
      });
      if (response.redirected || response.url !== `${origin}/api/v1${path}`) throw new Error('Backend chuyển hướng không được phép.');
      if (response.status === 401) throw new ApiError(401, path === '/auth/login'
        ? 'Tên đăng nhập hoặc mật khẩu không đúng.' : 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
      if (response.status === 403) throw new ApiError(403, 'Chỉ tài khoản cư dân được sử dụng Live Mode.');
      if (response.status === 426) throw new ApiError(426, 'Backend yêu cầu HTTPS. Kiểm tra cấu hình TLS/proxy.');
      if (response.status < 200 || response.status >= 300) throw new ApiError(response.status,
        response.status === 429 ? 'Thao tác quá nhiều lần. Vui lòng thử lại sau.' : 'Backend chưa xử lý được yêu cầu. Vui lòng thử lại.');
      return await response.json();
    } catch (error) {
      if (error instanceof ApiError) throw error;
      // Never surface server bodies, transport internals, credentials or bearer headers.
      throw new Error('Không thể kết nối backend an toàn. Kiểm tra mạng, HTTPS và địa chỉ máy chủ.');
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
      const status = record(await request('/me/totp', session));
      if (!['NOT_ENROLLED', 'PENDING', 'ACTIVE', 'REVOKED', 'EXPIRED'].includes(String(status.state))
        || status.algorithm !== 'SHA1' || status.digits !== 6 || status.period_seconds !== 30) invalid();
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
        totp: { state: status.state as TotpStatus['state'], algorithm: 'SHA1', digits: 6, period_seconds: 30 } };
    },
    async logout(session: Session) { await request('/auth/logout', session); },
  };
}
