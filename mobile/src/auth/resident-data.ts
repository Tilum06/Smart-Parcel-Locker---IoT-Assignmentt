import { ApiError, type createBackendClient, type LiveProfile, type Session } from './backend-client.ts';
import { arrivalNotices, latestTransaction, pickupCompleted, type ArrivalNotice, type ParcelTransaction, type ResidentParcel } from '../logic/resident-parcels.ts';

export type NoticePreferences = { read(): Promise<string[]>; write(ids: string[]): Promise<void> };

export type ResidentDataState = {
  parcels: ResidentParcel[]; transactions: ParcelTransaction[]; notifications: ArrivalNotice[];
  loaded: boolean; refreshing: boolean; error: string; updatedAt: number | null;
  pickupIntent: { parcel_id: string; expires_at: number } | null;
  actionBusy: boolean; actionMessage: string; actionParcelId: string | null;
};
export const emptyResidentData: ResidentDataState = { parcels: [], transactions: [], notifications: [], loaded: false,
  pickupIntent: null, refreshing: false, error: '', updatedAt: null, actionBusy: false, actionMessage: '', actionParcelId: null };
class PickupError extends Error {}

/** Session-only data. Backend is the source of truth; never optimistically collect a parcel. */
export function createResidentData(client: ReturnType<typeof createBackendClient>, session: Session, profile: LiveProfile,
  uuid: () => string, invalidate: () => void, now = Date.now, noticePreferences?: NoticePreferences) {
  let state = { ...emptyResidentData };
  let alive = true; let active = false; let epoch = 0;
  let inflight: Promise<void> | null = null;
  const confirmations = new Map<string, string>();
  const notified = new Set<string>();
  let readNotices = new Set<string>();
  const preferencesReady = noticePreferences?.read().then((ids) => {
    if (alive) readNotices = new Set(ids.filter((id) => typeof id === 'string' && id.length <= 128).slice(-32));
  }).catch(() => {}) ?? Promise.resolve();
  let preferenceWrite = Promise.resolve();
  const listeners = new Set<() => void>();
  const emit = (patch: Partial<ResidentDataState>) => { if (alive) { state = { ...state, ...patch }; listeners.forEach((listener) => listener()); } };
  const current = (ticket: number) => alive && active && ticket === epoch && session.expiresAt > now();
  function authorized() {
    if (!alive || !active) return false;
    if (session.expiresAt <= now()) { invalidate(); return false; }
    return true;
  }
  function failure(error: unknown) {
    if (error instanceof ApiError && (error.status === 401 || error.code === 'role_forbidden')) invalidate();
    return error instanceof ApiError || error instanceof PickupError ? error.message : 'Không tải được dữ liệu. Kiểm tra kết nối và kéo xuống để thử lại.';
  }
  async function refresh() {
    if (!authorized()) return;
    if (inflight) return inflight;
    const ticket = epoch;
    emit({ refreshing: true, error: '' });
    const job = (async () => {
      try {
        await preferencesReady;
        if (!current(ticket)) return;
        const data = await client.residentParcels(session, profile.resident.id);
        if (!current(ticket)) return;
        emit({ ...data, notifications: arrivalNotices(state.notifications, data.parcels, data.transactions, notified, now()).map((notice) => ({ ...notice, read: notice.read || readNotices.has(notice.id) })),
          loaded: true, updatedAt: now(), error: '' });
      } catch (error) { if (alive && ticket === epoch) emit({ error: failure(error) }); }
      finally { if (alive && ticket === epoch) emit({ refreshing: false }); }
    })();
    inflight = job;
    try { await job; } finally { if (inflight === job) inflight = null; }
  }
  async function action(parcelId: string, work: (ticket: number) => Promise<void>) {
    if (!authorized() || state.actionBusy) return;
    const ticket = epoch;
    emit({ actionBusy: true, actionMessage: '', actionParcelId: parcelId, error: '' });
    try {
      await refresh();
      if (!current(ticket)) return;
      if (state.error || !state.loaded) throw new PickupError('Cần tải trạng thái mới nhất trước khi xác nhận nhận hàng.');
      await work(ticket);
    } catch (error) {
      if (alive && ticket === epoch) emit({ error: failure(error) });
    } finally { if (alive && ticket === epoch) emit({ actionBusy: false }); }
  }
  return {
    getSnapshot: () => state,
    subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    setActive(value: boolean) {
      if (active === value) return;
      active = value; ++epoch;
      // Ignore reads started before backgrounding, and let resume issue a fresh read.
      inflight = null;
      emit({ refreshing: false, actionBusy: false });
    },
    refresh,
    poll: () => active && !state.actionBusy ? refresh() : Promise.resolve(),
    markRead(id?: string) {
      const notifications = state.notifications.map((notice) => {
        if (!id || notice.id === id) { readNotices.add(notice.id); return { ...notice, read: true }; }
        return notice;
      });
      readNotices = new Set([...readNotices].slice(-32));
      emit({ notifications });
      const ids = [...readNotices];
      preferenceWrite = preferenceWrite.catch(() => {}).then(async () => { await noticePreferences?.write(ids); });
    },
    selectPickup(parcelId: string) { return action(parcelId, async (ticket) => {
      emit({ pickupIntent: null });
      const selected = await client.selectPickup(session, parcelId);
      if (current(ticket)) emit({ pickupIntent: selected, actionMessage: 'Đã chọn kiện. Nhập mã phòng và mã nhận hàng tại tủ trong 2 phút.' });
    }); },
    confirmPickup(parcelId: string) { return action(parcelId, async (ticket) => {
      const parcel = state.parcels.find((item) => item.id === parcelId);
      if (!parcel) throw new PickupError('Bưu kiện không thuộc danh sách của bạn.');
      if (pickupCompleted(parcel, state.transactions)) { emit({ actionMessage: 'Bạn đã nhận bưu kiện.' }); return; }
      const tx = latestTransaction(state.transactions, parcelId, 'PICKUP');
      if (parcel.status !== 'PICKUP_PENDING' || !tx || tx.status !== 'PENDING' || tx.active !== 1) throw new PickupError('Chưa có phiên nhận hàng đang hoạt động.');
      if (!tx.confirmed) {
        const requestId = confirmations.get(tx.id) ?? uuid(); confirmations.set(tx.id, requestId);
        await client.confirmPickup(session, parcelId, requestId);
      }
      if (!current(ticket)) return;
      emit({ actionMessage: 'Đã gửi xác nhận của bạn. Đang chờ tủ xác minh đóng cửa và kết quả khóa.' });
      await refresh();
      // Only a new authoritative GET can move a parcel into pickup history.
      if (current(ticket)) {
        const updated = state.parcels.find((item) => item.id === parcelId);
        if (updated && pickupCompleted(updated, state.transactions)) emit({ actionMessage: 'Bạn đã nhận bưu kiện.' });
      }
    }); },
    stop() {
      alive = false; active = false; ++epoch; confirmations.clear(); notified.clear();
      state = { ...emptyResidentData }; listeners.forEach((listener) => listener());
    },
  };
}
export type ResidentData = ReturnType<typeof createResidentData>;
