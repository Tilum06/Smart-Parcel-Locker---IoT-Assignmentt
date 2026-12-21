import { ApiError, type createBackendClient, type LiveProfile, type Session, type TotpStatus } from './backend-client.ts';
import { sessionFingerprint, type createEnrollmentStore, type EnrollmentJournal } from '../security/enrollment-store.ts';
import { generateTotp, getTotpTiming } from '../security/totp.ts';

type Client = ReturnType<typeof createBackendClient>;
type Store = ReturnType<typeof createEnrollmentStore>;
export type EnrollmentState = {
  status: TotpStatus; busy: boolean; error: string; localReady: boolean;
  canActivate: boolean; canRecover: boolean; canCancel: boolean;
};
class EnrollmentError extends Error {}

/** One authenticated owner/session per controller. Secrets never enter public React state. */
export function createTotpEnrollment(client: Client, store: Store, session: Session, profile: LiveProfile,
  uuid: () => string, sessionInvalid: () => void, now = Date.now) {
  if (client.origin !== session.origin) throw new EnrollmentError('Phiên đăng nhập thuộc backend khác.');
  const owner = { origin: session.origin, residentId: profile.resident.id, username: profile.resident.username };
  const fingerprint = sessionFingerprint(session.token);
  let enabled = true;
  let secret: string | null = null;
  let journal: EnrollmentJournal | null = null;
  let state: EnrollmentState = { status: profile.totp, busy: false, error: '', localReady: false,
    canActivate: false, canRecover: false, canCancel: false };
  const listeners = new Set<() => void>();
  const emit = (patch: Partial<EnrollmentState>) => {
    if (!enabled) return;
    state = { ...state, ...patch }; listeners.forEach((listener) => listener());
  };
  function assertSession() {
    if (!enabled) throw new EnrollmentError('Phiên TOTP đã đóng.');
    if (session.expiresAt <= now()) { sessionInvalid(); throw new ApiError(401, 'Phiên đăng nhập đã hết hạn.'); }
  }
  function emptyJournal(): EnrollmentJournal {
    return { setupSession: fingerprint, enrollRequestId: null, credentialId: null, activation: null, cancelRequestId: null };
  }
  async function persist(next: EnrollmentJournal) {
    await store.writeJournal(owner, next);
    assertSession();
    journal = next;
  }
  async function reconcile(status: TotpStatus) {
    assertSession();
    secret = null;
    emit({ status, localReady: false, canActivate: false, canRecover: false, canCancel: status.state === 'PENDING' });
    journal = await store.readJournal(owner);
    assertSession();
    if (status.state !== 'PENDING' && status.state !== 'ACTIVE') {
      if (journal?.credentialId) await store.removeSecret(owner, journal.credentialId);
      if (status.state === 'EXPIRED' || status.state === 'REVOKED') await persist(emptyJournal());
      return;
    }
    const saved = await store.loadSecret(owner, status.credential_id!);
    assertSession();
    secret = saved;
    const sameSession = journal?.setupSession === fingerprint;
    // A secret write may have succeeded before the journal update failed. Recover by server ID.
    if (saved && sameSession && journal?.credentialId !== status.credential_id) {
      await persist({ ...journal!, credentialId: status.credential_id });
    }
    emit({ localReady: !!saved, canActivate: !!saved && sameSession,
      canRecover: status.state === 'PENDING' && sameSession && !!journal?.enrollRequestId });
  }
  async function run(action: () => Promise<void>) {
    if (!enabled || state.busy) return;
    emit({ busy: true, error: '' });
    try { assertSession(); await action(); }
    catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.code === 'role_forbidden')) sessionInvalid();
      emit({ error: error instanceof ApiError || error instanceof EnrollmentError ? error.message
        : error instanceof Error && error.message.startsWith('Không thể kết nối') ? error.message
          : 'Không thể đọc hoặc lưu credential an toàn trong SecureStore. Hãy thử đồng bộ lại; chưa thể sử dụng TOTP.' });
      // Never keep a code available after an uncertain storage or backend operation.
      secret = null; emit({ localReady: false, canActivate: false,
        canRecover: state.status.state === 'PENDING' && journal?.setupSession === fingerprint && !!journal.enrollRequestId });
    } finally { emit({ busy: false }); }
  }
  async function synchronize() { await reconcile(await client.totpStatus(session)); }
  async function knownFailure(error: unknown, kind: 'enroll' | 'activation' | 'cancel') {
    // Definitive validation failures are cached by request ID. A changed password/OTP needs a new ID.
    // Network/5xx outcomes keep the original ID and exact payload for a safe retry.
    if (error instanceof ApiError && (error.status === 401 || error.code === 'role_forbidden')) throw error;
    if (error instanceof ApiError && error.status < 500 && error.status !== 429 && journal) {
      await persist({ ...journal, ...(kind === 'enroll' ? { enrollRequestId: null }
        : kind === 'activation' ? { activation: null } : { cancelRequestId: null }) });
    }
    throw error;
  }
  return {
    getSnapshot: () => state,
    subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    initialize: () => run(() => reconcile(profile.totp)),
    refresh: () => run(synchronize),
    // Called by Live auth refresh (including foreground). Do not race a mutation.
    synchronize: (status: TotpStatus) => run(() => reconcile(status)),
    stop() { secret = null; enabled = false; },
    enroll(password: string) { return run(async () => {
      if (!password || password.length > 128) throw new EnrollmentError('Vui lòng nhập mật khẩu xác nhận.');
      await synchronize();
      const status = state.status;
      if (status.state === 'ACTIVE') throw new EnrollmentError('TOTP đã kích hoạt. Hãy đồng bộ trạng thái.');
      if (status.state === 'PENDING' && (!state.canRecover || journal?.setupSession !== fingerprint)) {
        throw new EnrollmentError('Không thể khôi phục bằng phiên này. Hãy hủy đăng ký đang chờ bằng mật khẩu rồi đăng ký lại.');
      }
      const next = journal?.setupSession === fingerprint ? journal : emptyJournal();
      await persist({ ...next, enrollRequestId: next.enrollRequestId ?? uuid() });
      let result;
      try { result = await client.enroll(session, password, journal!.enrollRequestId!); }
      catch (error) { return knownFailure(error, 'enroll'); }
      assertSession();
      emit({ status: result.status, localReady: false, canActivate: false });
      // Both secret write + readback and journal update must succeed before activation is offered.
      await store.saveSecret(owner, result.status.credential_id!, result.secret);
      assertSession();
      await persist({ ...journal!, credentialId: result.status.credential_id });
      await reconcile(result.status);
    }); },
    activate() { return run(async () => {
      await synchronize();
      if (state.status.state === 'ACTIVE') return; // Lost response recovered through authenticated status.
      if (state.status.state !== 'PENDING' || !state.canActivate || !secret || !journal) {
        throw new EnrollmentError('Cần khôi phục credential PENDING trong đúng phiên trước khi kích hoạt.');
      }
      if (now() >= state.status.pending_expires_at! * 1000) throw new EnrollmentError('Đăng ký đã hết hạn. Hãy đồng bộ và đăng ký lại.');
      const pending = journal.activation ?? { id: uuid(), step: getTotpTiming(now()).step };
      await persist({ ...journal, activation: pending });
      assertSession();
      // Reconstruct the original OTP for uncertain retries; never silently change payload under one ID.
      const code = generateTotp(secret, pending.step * 30_000);
      let status;
      try { status = await client.activate(session, state.status.credential_id!, code, pending.id); }
      catch (error) { return knownFailure(error, 'activation'); }
      assertSession();
      await reconcile(status);
    }); },
    cancelPending(password: string) { return run(async () => {
      if (!password || password.length > 128) throw new EnrollmentError('Vui lòng nhập mật khẩu xác nhận.');
      // Password-authorized cancellation does not need a usable local secret/journal.
      // This is also the recovery path for corrupt local PENDING state.
      const pending = await client.totpStatus(session);
      assertSession();
      if (pending.state !== 'PENDING') throw new EnrollmentError('Chỉ có thể hủy đăng ký đang chờ.');
      emit({ status: pending, localReady: false, canActivate: false }); secret = null;
      try { journal = await store.readJournal(owner); } catch { journal = null; }
      const next = journal?.setupSession === fingerprint ? journal : emptyJournal();
      await persist({ ...next, cancelRequestId: next.cancelRequestId ?? uuid() });
      let status;
      try { status = await client.cancelPending(session, pending.credential_id!, password, journal!.cancelRequestId!); }
      catch (error) { return knownFailure(error, 'cancel'); }
      assertSession();
      await store.removeSecret(owner, pending.credential_id!);
      await reconcile(status);
    }); },
    code(at = now()): string | null {
      if (!enabled || session.expiresAt <= now() || state.busy || !secret || !state.localReady || state.status.state !== 'ACTIVE') return null;
      // Activation consumes its whole server time step; enforce this even after a restart/lost response.
      if (getTotpTiming(at).step <= Math.floor(state.status.activated_at! / 30)) return null;
      return generateTotp(secret, at);
    },
  };
}

export type TotpEnrollment = ReturnType<typeof createTotpEnrollment>;
