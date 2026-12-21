import { router, useLocalSearchParams } from 'expo-router';
import { View } from 'react-native';

import { Icon } from '@/components/resident/icon';
import { Button, Card, EmptyState, Label, Row, Screen, Section, StatusPill, styles } from '@/components/resident/ui';
import { lockers, resident } from '@/data/demo';
import { formatDate } from '@/logic/parcels';
import { useDemo } from '@/state/demo-context';

export default function ParcelDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { parcels } = useDemo();
  const parcel = parcels.find((item) => item.id === id);
  if (!parcel) return <Screen title="Chi tiết bưu kiện" back><EmptyState title="Không tìm thấy bưu kiện" body="Bưu kiện này không có trong dữ liệu demo." /><Button title="Về danh sách" onPress={() => router.replace('/parcels')} /></Screen>;
  const locker = lockers[parcel.lockerId];

  return <Screen title="Chi tiết bưu kiện" subtitle={parcel.id} back>
    <Card><Row style={{ justifyContent: 'space-between' }}><View style={styles.iconTile}><Icon name="parcel" size={28} /></View><StatusPill collected={!!parcel.collectedAt} /></Row><Label tone="hero" style={{ fontSize: 25, lineHeight: 34 }}>{parcel.description}</Label><Label tone="muted">{parcel.carrier} · {parcel.tracking}</Label></Card>
    <Section title="Điểm nhận hàng" />
    <Card><Row><View style={styles.iconTile}><Icon name="pin" /></View><View style={{ flex: 1 }}><Label tone="title">{locker.name} · Ngăn {parcel.compartment}</Label><Label tone="muted">{locker.location}</Label></View></Row><View style={styles.divider} /><Label tone="muted">{resident.building} · Căn hộ {resident.room}</Label></Card>
    <Section title="Hành trình bưu kiện" />
    <Card><Row style={{ alignItems: 'flex-start' }}><Icon name="check" size={21} /><View style={{ flex: 1 }}><Label style={{ fontWeight: '700' }}>Đã giao vào tủ · dữ liệu mẫu</Label><Label tone="muted">{formatDate(parcel.arrivedAt)}</Label></View></Row><View style={styles.divider} /><Row style={{ alignItems: 'flex-start' }}><Icon name={parcel.collectedAt ? 'check' : 'key'} size={21} /><View style={{ flex: 1 }}><Label style={{ fontWeight: '700' }}>{parcel.collectedAt ? 'Đã nhận hàng · mô phỏng' : 'Sẵn sàng để nhận'}</Label><Label tone="muted">{parcel.collectedAt ? formatDate(parcel.collectedAt) : 'Xem mã mẫu trong màn hình nhận hàng.'}</Label></View></Row></Card>
    {!parcel.collectedAt && <Button title="Xem mã nhận hàng demo" icon="key" onPress={() => router.push({ pathname: '/pickup/[id]', params: { id: parcel.id } })} />}
    {parcel.collectedAt && <Button title="Xem lịch sử nhận hàng" secondary onPress={() => router.push('/history')} />}
    <Label tone="muted" style={{ fontSize: 12 }}>Vị trí tủ và hành trình ở trên là dữ liệu mẫu. Ứng dụng không trao đổi với tủ thật.</Label>
  </Screen>;
}
