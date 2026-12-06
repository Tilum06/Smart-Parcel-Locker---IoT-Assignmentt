import { router, useLocalSearchParams } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { Icon } from '@/components/resident/icon';
import { Button, Card, DemoBanner, EmptyState, Label, Row, Screen } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { lockers, type Parcel } from '@/data/demo';
import { DEMO_TOTP_TEST_SECRETS } from '@/data/demo-totp';
import { usePickupTimer } from '@/hooks/use-pickup-timer';
import { useDemo } from '@/state/demo-context';

// Demo-only route: TEST secrets never authorize hardware. No live auth client exists.
function PickupSession({ parcel }: { parcel: Parcel }) {
  const { collect } = useDemo();
  const { seconds, progress, code } = usePickupTimer(DEMO_TOTP_TEST_SECRETS[parcel.lockerId]);

  function confirmDemo() {
    // Simulation is independent of TOTP validation and only changes in-memory parcels.
    collect(parcel.id);
  }

  return <>
    <Card style={{ alignItems: 'center', paddingVertical: 28 }}>
      <View style={s.keyCircle}><Icon name="key" size={34} /></View>
      <Label tone="title">TOTP · Secret TEST</Label>
      <Label tone="muted" style={{ textAlign: 'center' }}>{lockers[parcel.lockerId].name} · Ngăn {parcel.compartment}{'\n'}{lockers[parcel.lockerId].location}</Label>
      <View accessible accessibilityLabel={`TOTP từ secret TEST ${code.split('').join(' ')}`} style={s.digits}>
        {code.split('').map((digit, index) => <View key={index} style={s.digit}><Label allowFontScaling={false} style={s.number}>{digit}</Label></View>)}
      </View>
      <View style={{ width: '100%', gap: 10 }}>
        <Row style={{ justifyContent: 'space-between' }}><Label tone="muted" style={{ flex: 1 }}>Mã tự đổi sau</Label><Label style={{ color: c.primary, fontWeight: '800', fontVariant: ['tabular-nums'] }}>{String(seconds).padStart(2, '0')} giây</Label></Row>
        <View accessibilityRole="progressbar" accessibilityLabel="Thời gian còn lại của TOTP TEST" accessibilityValue={{ min: 0, max: 30, now: seconds }} style={s.track}><View style={[s.progress, { width: `${progress * 100}%`, backgroundColor: seconds <= 10 ? c.amber : c.primary }]} /></View>
      </View>
      <Label tone="muted" style={{ textAlign: 'center', fontSize: 12 }}>RFC 6238 · HMAC-SHA1 · Chu kỳ 30 giây{ '\n' }Đồng bộ theo đồng hồ thiết bị.</Label>
    </Card>
    <DemoBanner />
    <Card><Label style={{ fontWeight: '700' }}>Thử luồng nhận hàng</Label><Label tone="muted">1. Xem tủ và ngăn chứa bưu kiện mẫu.</Label><Label tone="muted">2. Quan sát TOTP sáu chữ số tự đổi mỗi 30 giây.</Label><Label tone="muted">3. Xác nhận mô phỏng để cập nhật lịch sử demo.</Label><Label tone="muted" style={{ fontSize: 12 }}>Secret TEST cố định, công khai, chỉ dành cho demo. Mã TOTP này không được dùng xác thực hoặc mở tủ thật. Live Mode chưa được bật.</Label></Card>
    <Button title="Mô phỏng đã nhận hàng" icon="check" onPress={confirmDemo} />
    <Button title="Quay về bưu kiện" secondary onPress={() => router.replace('/parcels')} />
  </>;
}

export default function PickupScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { parcels } = useDemo();
  const parcel = parcels.find((item) => item.id === id);

  return <Screen title="Nhận bưu kiện" subtitle={parcel?.id ?? 'MÃ NHẬN HÀNG MẪU'} back>
    {!parcel ? <><EmptyState title="Không tìm thấy bưu kiện" body="Vui lòng chọn bưu kiện từ danh sách demo." /><Button title="Về danh sách" onPress={() => router.replace('/parcels')} /></> : parcel.collectedAt ? <>
      <Card style={{ alignItems: 'center', paddingVertical: 36 }}><View style={s.keyCircle}><Icon name="check" size={40} /></View><Label tone="hero" style={{ fontSize: 27, textAlign: 'center' }}>Đã nhận hàng!</Label><Label tone="muted" style={{ textAlign: 'center' }}>Mô phỏng hoàn tất. Bưu kiện {parcel.id} đã được chuyển vào lịch sử demo. Không có tủ thật nào được mở.</Label></Card>
      <Button title="Xem lịch sử demo" icon="history" onPress={() => router.replace('/history')} /><Button title="Tiếp tục xem bưu kiện" secondary onPress={() => router.replace('/parcels')} />
    </> : <PickupSession key={parcel.id} parcel={parcel} />}
  </Screen>;
}

const s = StyleSheet.create({
  keyCircle: { width: 76, height: 76, borderRadius: 28, backgroundColor: c.primarySoft, alignItems: 'center', justifyContent: 'center', marginBottom: 4 },
  digits: { flexDirection: 'row', gap: 6, width: '100%', paddingVertical: 12 },
  digit: { flex: 1, minHeight: 60, backgroundColor: c.primarySoft, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  number: { fontSize: 28, lineHeight: 40, fontWeight: '800', color: c.primary, fontVariant: ['tabular-nums'] },
  track: { height: 7, borderRadius: 4, backgroundColor: c.border, overflow: 'hidden' },
  progress: { height: '100%', borderRadius: 4 },
});
