import { useEffect, useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { Button, Card, DemoBanner, Label, Row, Screen, StatusPill } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { createFilmingClient, type FilmingParcel, type FilmingSnapshot } from '@/filming/client';

const configuredUrl = process.env.EXPO_PUBLIC_FILMING_URL?.trim() || '';

function ParcelCard({ parcel, disabled }: { parcel: FilmingParcel; disabled: boolean }) {
  const [showCode, setShowCode] = useState(false);
  const collected = parcel.status === 'COMPLETED';
  return <Card>
    <Row style={{ justifyContent: 'space-between' }}><Label tone="title">Bưu kiện tại {parcel.locker_id}</Label>
      {parcel.status === 'STORED' || collected ? <StatusPill collected={collected} />
        : <Label tone="muted">{parcel.status === 'DEPOSITING' ? 'Đang gửi' : 'Đang nhận'}</Label>}</Row>
    <Label tone="muted">Phòng {parcel.room_code} · Kiện {parcel.size}</Label>
    <Label>{parcel.status === 'STORED' ? 'Gửi hàng thành công · Sẵn sàng nhận' : collected
      ? 'Nhận hàng thành công' : parcel.status === 'PICKUP_PENDING' ? 'Đang chạy cảnh nhận hàng…' : 'Chờ người gửi xác nhận trên Central'}</Label>
    {parcel.status === 'STORED' && <>
      {showCode ? <>
        <Label tone="muted">Mã nhận demo · nhập tại Central</Label>
        <Label style={styles.code}>{parcel.pickup_code}</Label>
        <Label tone="muted">Central: B → 0531 → # → mã trên → #</Label>
      </> : <Button title="Lấy mã nhận hàng" disabled={disabled} onPress={() => setShowCode(true)} />}
    </>}
  </Card>;
}

export default function FilmingScreen() {
  const setup = useMemo(() => {
    try { return { client: createFilmingClient(configuredUrl), error: '' }; }
    catch { return { client: null, error: 'Cấu hình EXPO_PUBLIC_FILMING_URL trỏ tới server demo port 8010.' }; }
  }, []);
  const [snapshot, setSnapshot] = useState<FilmingSnapshot | null>(null);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!setup.client) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const client = setup.client;
    async function poll() {
      try {
        const data = await client.state();
        if (alive) { setSnapshot(data); setConnected(true); }
      } catch {
        if (alive) setConnected(false);
      } finally {
        if (alive) timer = setTimeout(() => { void poll(); }, 700);
      }
    }
    void poll();
    return () => { alive = false; clearTimeout(timer); };
  }, [setup.client]);

  const parcels = snapshot?.parcels.filter((parcel) => parcel.room_code === '0531') || [];
  return <Screen title="Bưu kiện của bạn" subtitle="CƯ DÂN 0531 · QUAY DEMO">
    <DemoBanner />
    <Card>
      <Label tone="title">{snapshot?.busy ? 'Đang xử lý kịch bản…' : 'Theo dõi gửi / nhận hàng'}</Label>
      <Label tone="muted">{connected ? 'Đã đồng bộ server demo' : 'Chưa kết nối · trạng thái có thể đã cũ'}</Label>
      <Label tone="muted">Central: {snapshot?.central_connected ? 'Đã nối' : 'Chưa nối'} · CoreIoT: {snapshot?.mqtt_connected ? 'Đã nối' : 'Chưa nối'}</Label>
      {!!setup.error && <Label style={{ color: c.danger }} accessibilityLiveRegion="polite">{setup.error}</Label>}
      {snapshot && <Row>{snapshot.lockers.map((locker) => <View key={locker.id} style={{ flex: 1, gap: 4 }}>
        <Label style={{ fontWeight: '700' }}>{locker.id} · {locker.size}</Label>
        <Label tone="muted">{locker.state}</Label>
        <Label tone="muted">Cửa mẫu: {locker.door}</Label>
      </View>)}</Row>}
    </Card>
    {!parcels.length && <Card><Label tone="title">Đang tải bưu kiện mẫu</Label>
      <Label tone="muted">Cư dân 0531 có sẵn một kiện tại L01 trong server demo.</Label></Card>}
    {[...parcels].reverse().map((parcel) => <ParcelCard key={parcel.id} parcel={parcel}
      disabled={!connected || !!snapshot?.busy} />)}
    {!!snapshot?.notifications.length && <Card><Label tone="title">Thông báo</Label>
      {snapshot.notifications.map((notice) => <View key={notice.id}><Label>{notice.title}</Label>
        <Label tone="muted">{notice.locker_id} · Kịch bản demo</Label></View>)}</Card>}
  </Screen>;
}

const styles = StyleSheet.create({
  code: { fontSize: 36, fontWeight: '800', letterSpacing: 6, lineHeight: 48, color: c.primary },
});
