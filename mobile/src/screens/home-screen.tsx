import { router } from 'expo-router';
import { Pressable, View } from 'react-native';

import { Icon } from '@/components/resident/icon';
import { ParcelCard } from '@/components/resident/parcel-card';
import { Button, Card, EmptyState, Label, Row, Screen, Section, styles } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { lockers, resident, type LockerId } from '@/data/demo';
import { useDemo } from '@/state/demo-context';

export default function HomeScreen() {
  const { parcels, notifications } = useDemo();
  const pending = parcels.filter((item) => !item.collectedAt);
  const unread = notifications.filter((item) => !item.read).length;

  return <Screen title="Chào Minh Anh 👋" subtitle={resident.building} action={<Pressable accessibilityRole="button" accessibilityLabel={`Thông báo, ${unread} chưa đọc`} onPress={() => router.push('/notifications')} style={[styles.iconTile, { backgroundColor: c.surface, marginTop: 8 }]}><Icon name="bell" />{unread > 0 && <View style={{ position: 'absolute', right: 8, top: 8, width: 8, height: 8, borderRadius: 4, backgroundColor: c.amber }} />}</Pressable>}>
    <Row><Icon name="home" size={18} /><Label tone="muted">Căn hộ {resident.room} · Tòa A</Label></Row>
    <Card style={{ backgroundColor: c.navy, borderColor: c.navy, padding: 24 }}>
      <Row style={{ justifyContent: 'space-between' }}><Label tone="eyebrow" style={{ color: '#BCE0D7' }}>GÓC NHẬN HÀNG CỦA BẠN</Label><Icon name="parcel" size={30} color="#BCE0D7" /></Row>
      <Row style={{ alignItems: 'baseline' }}><Label tone="hero" style={{ color: c.surface, fontSize: 56, lineHeight: 66 }}>{String(pending.length).padStart(2, '0')}</Label><Label style={{ color: '#C3DFDA' }}>bưu kiện chờ nhận</Label></Row>
      <Label style={{ color: '#C3DFDA' }}>{pending.length ? 'Hàng đã đến. Ghé sảnh nhận khi bạn tiện nhé.' : 'Bạn đã nhận hết hàng. Hẹn gặp bưu kiện tiếp theo!'}</Label>
      <Button title="Xem bưu kiện" secondary icon="arrow" onPress={() => router.push('/parcels')} />
    </Card>
    <Section title="Hệ thống tủ" />
    <Row style={{ alignItems: 'stretch' }}>{(Object.keys(lockers) as LockerId[]).map((id) => <Card key={id} style={{ flex: 1, padding: 16, gap: 8 }}><Row style={{ justifyContent: 'space-between' }}><Label tone="title">{id}</Label><Icon name="pin" size={19} /></Row><Label tone="muted" style={{ fontSize: 12 }}>{lockers[id].location}</Label><Label style={{ color: c.primary, fontSize: 12, fontWeight: '700' }}>{pending.filter((p) => p.lockerId === id).length} kiện chờ · mẫu</Label></Card>)}</Row>
    <Section title="Đang chờ bạn" action="Xem tất cả" onPress={() => router.push('/parcels')} />
    {pending.length ? pending.map((parcel) => <ParcelCard key={parcel.id} parcel={parcel} />) : <EmptyState title="Không có bưu kiện chờ" body="Các bưu kiện đã nhận nằm trong mục Lịch sử." icon="check" />}
    <Row style={{ alignItems: 'flex-start' }}><Icon name="shield" size={19} /><Label tone="muted" style={{ flex: 1, fontSize: 12 }}>Bạn đang ở Demo Mode. Mọi thao tác chỉ thay đổi dữ liệu mẫu trên ứng dụng.</Label></Row>
  </Screen>;
}
