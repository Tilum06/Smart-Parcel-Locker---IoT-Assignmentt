export const parcelReference = (id: string) => id.slice(0, 8).toUpperCase();
export type ParcelStatus = 'CREATED' | 'DEPOSITING' | 'STORED' | 'PICKUP_PENDING' | 'COMPLETED' | 'CANCELLED' | 'EXCEPTION';
export type ResidentParcel = { id: string; resident_id: number; requested_size: 'S' | 'M'; status: ParcelStatus; created_at: number };
export type ParcelTransaction = { id: string; parcel_id: string; locker_id: string; kind: 'DEPOSIT' | 'PICKUP';
  status: 'PENDING' | 'COMPLETED' | 'EXCEPTION' | 'CANCELLED'; active: number; confirmed: number; created_at: number; closed_at: number | null };
export type ArrivalNotice = { id: string; parcelId: string; lockerId: string | null; arrivedAt: number; read: boolean };

export const parcelStatusLabels: Record<ParcelStatus, string> = {
  CREATED: 'Chờ gửi vào tủ', DEPOSITING: 'Đang giao vào tủ', STORED: 'Sẵn sàng nhận',
  PICKUP_PENDING: 'Đang nhận · chờ tủ xác minh', COMPLETED: 'Đã nhận', CANCELLED: 'Đã hủy', EXCEPTION: 'Cần hỗ trợ',
};
const object = (value: unknown): Record<string, unknown> => {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid parcel data');
  return value as Record<string, unknown>;
};
const text = (value: unknown): value is string => typeof value === 'string' && value.length > 0 && value.length <= 128;
const time = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value) && value >= 0 && value < 8_640_000_000_000;
export function parseResidentParcels(value: unknown, residentId: number): ResidentParcel[] {
  if (!Array.isArray(value)) throw new Error('Invalid parcel data');
  const ids = new Set<string>();
  return value.map((item) => {
    const row = object(item);
    if (!text(row.id) || ids.has(row.id) || row.resident_id !== residentId || typeof row.status !== 'string'
      || !Object.hasOwn(parcelStatusLabels, row.status) || !['S', 'M'].includes(String(row.requested_size)) || !time(row.created_at)) throw new Error('Invalid parcel data');
    ids.add(row.id);
    return { id: row.id, resident_id: residentId, requested_size: row.requested_size as 'S' | 'M', status: row.status as ParcelStatus, created_at: row.created_at };
  });
}
export function parseParcelTransactions(value: unknown, parcels: ResidentParcel[]): ParcelTransaction[] {
  if (!Array.isArray(value)) throw new Error('Invalid transaction data');
  const owned = new Set(parcels.map((parcel) => parcel.id));
  const ids = new Set<string>();
  return value.flatMap((item) => {
    const row = object(item);
    // Lists can change between the two GETs. Unknown/foreign parcels never enter the UI.
    if (!owned.has(String(row.parcel_id))) return [];
    if (!text(row.id) || ids.has(row.id) || !text(row.locker_id) || !['DEPOSIT', 'PICKUP'].includes(String(row.kind))
      || !['PENDING', 'COMPLETED', 'EXCEPTION', 'CANCELLED'].includes(String(row.status)) || ![0, 1].includes(Number(row.active))
      || row.status === 'CANCELLED' && row.active !== 0
      || typeof row.active !== 'number' || ![0, 1].includes(Number(row.confirmed)) || typeof row.confirmed !== 'number'
      || !time(row.created_at) || row.closed_at !== null && !time(row.closed_at)) throw new Error('Invalid transaction data');
    ids.add(row.id);
    return [{ id: row.id, parcel_id: String(row.parcel_id), locker_id: row.locker_id, kind: row.kind as ParcelTransaction['kind'],
      status: row.status as ParcelTransaction['status'], active: row.active, confirmed: row.confirmed, created_at: row.created_at, closed_at: row.closed_at as number | null }];
  });
}
export function latestTransaction(transactions: ParcelTransaction[], parcelId: string, kind?: ParcelTransaction['kind']) {
  return transactions.filter((tx) => tx.parcel_id === parcelId && (!kind || tx.kind === kind))
    .sort((a, b) => b.created_at - a.created_at || b.id.localeCompare(a.id))[0];
}
export function assignedLocker(transactions: ParcelTransaction[], parcelId: string) {
  return latestTransaction(transactions, parcelId)?.locker_id ?? null;
}
export function pickupCompleted(parcel: ResidentParcel, transactions: ParcelTransaction[]) {
  const tx = latestTransaction(transactions, parcel.id, 'PICKUP');
  return parcel.status === 'COMPLETED' && tx?.status === 'COMPLETED' && tx.confirmed === 1 && tx.active === 0;
}
export function arrivalNotices(previous: ArrivalNotice[], parcels: ResidentParcel[], transactions: ParcelTransaction[], notified: Set<string>, now: number) {
  const added: ArrivalNotice[] = [];
  for (const parcel of parcels) {
    if (!['STORED', 'PICKUP_PENDING'].includes(parcel.status) || notified.has(parcel.id)) continue;
    const tx = latestTransaction(transactions, parcel.id, 'DEPOSIT');
    // Don't announce an assigned locker before the completed deposit is visible.
    if (!tx || tx.status !== 'COMPLETED') continue;
    notified.add(parcel.id);
    added.push({ id: `arrival-${parcel.id}`, parcelId: parcel.id, lockerId: tx.locker_id, arrivedAt: tx.closed_at ?? now / 1000, read: false });
  }
  return [...added.sort((a, b) => b.arrivedAt - a.arrivedAt), ...previous];
}
