import { ApiError, type createBackendClient, type LiveProfile, type Session } from './backend-client.ts';
import type { createTokenStore } from './token-store.ts';
import type { TotpEnrollment } from './totp-enrollment.ts';
import type { ResidentData } from './resident-data.ts';

export type LiveState = { busy: boolean; profile: LiveProfile | null; error: string };
type Client = ReturnType<typeof createBackendClient>;
type Store = ReturnType<typeof createTokenStore>;

/** All persistence mutations are serialized; late requests cannot resurrect logout. */
export function createLiveSession(client: Client, store: Store, now = Date.now,
  credentialFactory?: (session: Session, profile: LiveProfile, invalidate: () => void) => TotpEnrollment,
  residentFactory?: (session: Session, profile: LiveProfile, invalidate: () => void) => ResidentData) {
  let state: LiveState = { busy: false, profile: null, error: '' };
  let session: Session | null = null;
  let generation = 0;
  let credential: TotpEnrollment | null = null;
  let residentData: ResidentData | null = null;
  function stopCredential() { credential?.stop(); credential = null; residentData?.stop(); residentData = null; }
  let queue = Promise.resolve();
  const listeners = new Set<() => void>();
  const update = (next: LiveState) => { state = next; listeners.forEach((listener) => listener()); };
  const enqueue = (job: () => Promise<void>) => { const result = queue.then(job); queue = result.catch(() => {}); return result; };
  async function forget(message: string, ticket: number) {
    if (ticket === generation) {
      stopCredential();
      session = null;
      update({ busy: false, profile: null, error: message });
    }
    try { await store.clear(); } catch {
      if (ticket === generation) update({ ...state, error: 'Không thể xóa phiên trong SecureStore. Hãy thử đăng xuất lại trước khi đóng ứng dụng.' });
    }
  }
  function establish(getSession: () => Promise<Session | null>) {
    const ticket = ++generation;
    stopCredential();
    session = null;
    update({ busy: true, profile: null, error: '' });
    return enqueue(async () => {
      if (ticket !== generation) return;
      let candidate: Session | null = null;
      try {
        candidate = await getSession();
        if (ticket !== generation) { if (candidate) await client.logout(candidate).catch(() => {}); return; }
        if (!candidate) { update({ busy: false, profile: null, error: '' }); return; }
        const profile = await client.profile(candidate);
        if (candidate.expiresAt <= now()) throw new ApiError(401, 'Phiên đăng nhập đã hết hạn.');
        if (ticket !== generation) { await client.logout(candidate).catch(() => {}); return; }
        await store.save(candidate);
        if (ticket !== generation) { await store.clear(); await client.logout(candidate).catch(() => {}); return; }
        session = candidate;
        const invalidate = () => {
          if (ticket !== generation) return;
          const invalidTicket = ++generation;
          stopCredential(); session = null;
          update({ busy: false, profile: null, error: 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.' });
          void enqueue(() => forget('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.', invalidTicket));
        };
        credential = credentialFactory?.(candidate, profile, invalidate) ?? null;
        residentData = residentFactory?.(candidate, profile, invalidate) ?? null;
        update({ busy: false, profile, error: '' });
        await credential?.initialize();
      } catch (error) {
        if (candidate) await client.logout(candidate).catch(() => {});
        if (ticket === generation) await forget(error instanceof ApiError || error instanceof Error && error.message.startsWith('Không thể kết nối')
          ? error.message : 'Không thể thiết lập phiên an toàn. Kiểm tra backend và SecureStore.', ticket);
      }
    });
  }
  return {
    getSnapshot: () => state,
    getCredential: () => credential,
    getResidentData: () => residentData,
    subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    login(username: string, password: string) { return establish(() => client.login(username, password)); },
    restore() { return establish(() => store.load(client.origin, now())); },
    refresh() {
      const ticket = generation;
      return enqueue(async () => {
        if (!session || ticket !== generation) return;
        try {
          const profile = await client.profile(session);
          if (ticket === generation) {
            await credential?.synchronize(profile.totp);
            if (ticket === generation) update({ busy: false, profile, error: '' });
          }
        } catch (error) {
          if (ticket !== generation) return;
          if (error instanceof ApiError && (error.status === 401 || error.status === 403)) await forget(error.message, ticket);
          else update({ ...state, error: 'Không thể làm mới dữ liệu. Kiểm tra kết nối và thử lại.' });
        }
      });
    },
    expireIfNeeded() {
      if (!session || session.expiresAt > now()) return Promise.resolve();
      const ticket = ++generation;
      stopCredential();
      session = null;
      update({ busy: false, profile: null, error: 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.' });
      return enqueue(() => forget('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.', ticket));
    },
    logout() {
      const ticket = ++generation;
      stopCredential();
      const previous = session; session = null;
      update({ busy: false, profile: null, error: '' });
      return enqueue(async () => {
        // Clear locally even if the server is unreachable. Remote sessions expire server-side.
        await forget('', ticket);
        if (previous) await client.logout(previous).catch(() => {});
      });
    },
  };
}
