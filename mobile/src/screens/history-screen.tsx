import { View } from 'react-native';

import { Icon } from '@/components/resident/icon';
import { ParcelCard } from '@/components/resident/parcel-card';
import { Card, EmptyState, Label, Row, Screen } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { useDemo } from '@/state/demo-context';

export default function HistoryScreen() {
  const { parcels } = useDemo();
  const history = parcels.filter((item) => item.collectedAt).sort((a, b) => Date.parse(b.collectedAt!) - Date.parse(a.collectedAt!));
  return <Screen title="Lịch sử nhận hàng" subtitle="MỌI BƯU KIỆN, MỘT NƠI">
    <Card style={{ backgroundColor: c.primarySoft, borderColor: c.primarySoft }}><Row><Icon name="check" size={32} /><View style={{ flex: 1 }}><Label tone="title">{history.length} bưu kiện đã nhận</Label><Label tone="muted">Bao gồm dữ liệu mẫu và thao tác mô phỏng.</Label></View></Row></Card>
    {history.map((parcel) => <ParcelCard key={parcel.id} parcel={parcel} />)}
    {!history.length && <EmptyState title="Chưa có lịch sử nhận hàng" body="Hoàn tất một lượt nhận hàng mô phỏng để xem tại đây." icon="history" />}
    <Label tone="muted" style={{ textAlign: 'center', fontSize: 12 }}>Sắp xếp theo lần nhận gần nhất.{ '\n' }Lịch sử demo được đặt lại khi đăng xuất hoặc tải lại ứng dụng.</Label>
  </Screen>;
}
