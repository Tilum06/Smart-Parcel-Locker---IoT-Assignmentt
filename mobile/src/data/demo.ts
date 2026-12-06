export type LockerId = 'L01' | 'L02';
export type Parcel = {
  id: string; carrier: string; description: string; tracking: string;
  lockerId: LockerId; compartment: string; arrivedAt: string; collectedAt?: string;
};
export type DemoNotification = {
  id: string; title: string; body: string; createdAt: string; parcelId?: string; read: boolean;
};

export const resident = { name: 'Nguyễn Minh Anh', room: 'A-1208', building: 'An Phú Residence', phone: '090 ••• ••28' };
export const lockers: Record<LockerId, { name: string; location: string }> = {
  L01: { name: 'Tủ L01', location: 'Sảnh A · Tầng trệt' },
  L02: { name: 'Tủ L02', location: 'Sảnh B · Tầng trệt' },
};

// Relative timestamps keep the sample useful whenever the app is opened.
export function createDemoData(now = Date.now()) {
  const ago = (hours: number) => new Date(now - hours * 3_600_000).toISOString();
  const parcels: Parcel[] = [
    { id: 'P2401', carrier: 'SPX Express', description: 'Hộp phụ kiện cá nhân', tracking: 'SPXVN02401836', lockerId: 'L01', compartment: '03', arrivedAt: ago(2) },
    { id: 'P2402', carrier: 'Giao Hàng Nhanh', description: 'Sách & văn phòng phẩm', tracking: 'GHN24028915', lockerId: 'L02', compartment: '07', arrivedAt: ago(5) },
    { id: 'P2398', carrier: 'Viettel Post', description: 'Đồ dùng gia đình', tracking: 'VTP23980142', lockerId: 'L01', compartment: '02', arrivedAt: ago(28), collectedAt: ago(24) },
    { id: 'P2395', carrier: 'J&T Express', description: 'Túi quà nhỏ', tracking: 'JT23950176', lockerId: 'L02', compartment: '05', arrivedAt: ago(73), collectedAt: ago(70) },
  ];
  const notifications: DemoNotification[] = [
    { id: 'N1', title: 'Bạn có một bưu kiện mới', body: 'SPX Express đã giao hàng vào ngăn 03, tủ L01. Ghé sảnh A để nhận nhé!', createdAt: ago(2), parcelId: 'P2401', read: false },
    { id: 'N2', title: 'Bưu kiện đang chờ tại tủ L02', body: 'Đơn Giao Hàng Nhanh đã sẵn sàng tại sảnh B, ngăn 07.', createdAt: ago(5), parcelId: 'P2402', read: false },
    { id: 'N3', title: 'Nhận hàng thành công · mô phỏng', body: 'Bưu kiện Viettel Post đã được chuyển vào lịch sử demo.', createdAt: ago(24), parcelId: 'P2398', read: true },
  ];
  return { parcels, notifications };
}
