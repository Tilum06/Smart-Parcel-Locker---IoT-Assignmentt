import { router } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Pressable, TextInput, View } from 'react-native';

import { LiveParcelCard, parcelDate } from '@/components/resident/live-parcel-card';
import { Button, Card, EmptyState, Label, Row, Section } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { useResidentData } from '@/hooks/use-resident-data';
import { assignedLocker, latestTransaction, pickupCompleted } from '@/logic/resident-parcels';

export function LiveDataFeedback() {
  const data = useResidentData();
  return <>
    {!data.loaded && !data.error && <Card><Row><ActivityIndicator color={c.primary} /><Label>Đang tải bưu kiện của bạn…</Label></Row></Card>}
    {!!data.error && <Card><Label style={{ color: c.danger }} accessibilityLiveRegion="polite">{data.error}</Label>{data.loaded && <Label tone="muted">Đang hiển thị dữ liệu lần đồng bộ trước.</Label>}<Button title="Thử tải lại" secondary disabled={data.refreshing || data.actionBusy} onPress={() => { void data.controller?.refresh(); }} /></Card>}
    {data.updatedAt !== null && <Label tone="muted" style={{ fontSize: 12 }}>Đồng bộ: {parcelDate(data.updatedAt / 1000)} · Tự kiểm tra mỗi 5 giây khi ứng dụng mở.</Label>}
  </>;
}

export function LiveParcelsPanel({ page }: { page: 'home' | 'parcels' | 'history' | 'notifications' }) {
  const data = useResidentData();
  const [locker, setLocker] = useState('Tất cả');
  const [query, setQuery] = useState('');
  if (!data.loaded) return null;
  const pending = data.parcels.filter((item) => item.status !== 'COMPLETED' && item.status !== 'CANCELLED');
  const ready = pending.filter((item) => item.status === 'STORED' || item.status === 'PICKUP_PENDING');
  const unread = data.notifications.filter((item) => !item.read).length;
  if (page === 'notifications') return <>
    <Button title={unread ? `Đánh dấu ${unread} thông báo đã đọc` : 'Tất cả thông báo đã được đọc'} secondary disabled={!unread} onPress={() => data.controller?.markRead()} />
    {data.notifications.map((notice) => <Pressable key={notice.id} accessibilityRole="button" onPress={() => { data.controller?.markRead(notice.id); router.push({ pathname: '/parcel/[id]', params: { id: notice.parcelId } }); }}>
      <Card style={{ marginBottom: 12, backgroundColor: notice.read ? c.surface : c.primarySoft }}><Label tone="title">{notice.read ? '' : '● '}Bưu kiện đã đến</Label><Label>{notice.parcelId}</Label><Label tone="muted">{notice.lockerId ? `Tủ ${notice.lockerId}` : 'Vị trí đang cập nhật'} · {parcelDate(notice.arrivedAt)}</Label></Card>
    </Pressable>)}
    {!data.notifications.length && <EmptyState title="Chưa có thông báo" body="Khi backend ghi nhận hàng đã vào tủ, thông báo sẽ xuất hiện tại đây." icon="bell" />}
    <Label tone="muted">Thông báo trong ứng dụng, lưu trong phiên đăng nhập. Không gửi push khi ứng dụng đóng.</Label>
  </>;
  if (page === 'history') {
    const history = data.parcels.filter((parcel) => pickupCompleted(parcel, data.transactions)).sort((a, b) => {
      const time = (id: string) => { const tx = latestTransaction(data.transactions, id, 'PICKUP'); return tx?.closed_at ?? tx?.created_at ?? 0; };
      return time(b.id) - time(a.id);
    });
    return <><Card><Label tone="title">{history.length} bưu kiện đã nhận</Label><Label tone="muted">Chỉ hiển thị khi bưu kiện và giao dịch nhận đều được backend xác nhận hoàn tất.</Label></Card>
      {history.map((parcel) => { const tx = latestTransaction(data.transactions, parcel.id, 'PICKUP')!; return <View key={parcel.id} style={{ gap: 6 }}><LiveParcelCard parcel={parcel} transactions={data.transactions} /><Label tone="muted">{tx.closed_at !== null ? `Đóng cửa: ${parcelDate(tx.closed_at)}` : `Phiên nhận: ${parcelDate(tx.created_at)}`}</Label></View>; })}
      {!history.length && <EmptyState title="Chưa có lịch sử nhận hàng" body="Sau khi nhận hàng, đóng cửa và tủ xác minh hoàn tất, bưu kiện sẽ xuất hiện tại đây." icon="history" />}
      {data.parcels.some((parcel) => parcel.status === 'COMPLETED' && !pickupCompleted(parcel, data.transactions)) && <Label tone="muted">Một số giao dịch đang đồng bộ. Hãy tải lại để cập nhật lịch sử.</Label>}
    </>;
  }
  if (page === 'home') return <>
    <Card style={{ backgroundColor: c.navy }}><Label tone="hero" style={{ color: c.surface }}>{ready.length} kiện trong tủ</Label><Label style={{ color: '#C3DFDA' }}>{pending.length} bưu kiện đang theo dõi</Label><Button title="Xem bưu kiện" secondary icon="parcel" onPress={() => router.push('/parcels')} /></Card>
    {!!unread && <Button title={`${unread} thông báo bưu kiện chưa đọc`} secondary icon="bell" onPress={() => router.push('/notifications')} />}
    <Row style={{ alignItems: 'stretch' }}>{['L01', 'L02'].map((id) => <Card key={id} style={{ flex: 1 }}><Label tone="title">Tủ {id}</Label><Label tone="muted">{ready.filter((parcel) => assignedLocker(data.transactions, parcel.id) === id).length} kiện của bạn</Label></Card>)}</Row>
    <Section title="Bưu kiện gần đây" />
    {pending.slice().sort((a, b) => b.created_at - a.created_at).slice(0, 3).map((parcel) => <LiveParcelCard key={parcel.id} parcel={parcel} transactions={data.transactions} />)}
    {!pending.length && <EmptyState title="Không có bưu kiện đang chờ" body="Bạn có thể xem các bưu kiện đã nhận trong mục Lịch sử." />}
  </>;
  const filtered = pending.filter((parcel) => (locker === 'Tất cả' || assignedLocker(data.transactions, parcel.id) === locker) && parcel.id.toLowerCase().includes(query.trim().toLowerCase()));
  return <>
    <TextInput value={query} onChangeText={setQuery} accessibilityLabel="Tìm bưu kiện Live" placeholder="Tìm mã bưu kiện…" placeholderTextColor={c.muted} style={{ minHeight: 52, borderRadius: 14, borderWidth: 1, borderColor: c.border, paddingHorizontal: 16, backgroundColor: c.surface, color: c.ink }} />
    <Row>{['Tất cả', 'L01', 'L02'].map((id) => <Pressable key={id} accessibilityRole="button" accessibilityState={{ selected: locker === id }} onPress={() => setLocker(id)} style={{ padding: 12, borderRadius: 14, backgroundColor: locker === id ? c.primary : c.surface }}><Label style={{ color: locker === id ? c.surface : c.ink }}>{id === 'Tất cả' ? id : `Tủ ${id}`}</Label></Pressable>)}</Row>
    {filtered.slice().sort((a, b) => b.created_at - a.created_at).map((parcel) => <LiveParcelCard key={parcel.id} parcel={parcel} transactions={data.transactions} />)}
    {!filtered.length && <EmptyState title={pending.length ? 'Không tìm thấy bưu kiện' : 'Không có bưu kiện đang chờ'} body={pending.length ? 'Thử mã khác hoặc chọn tất cả tủ.' : 'Bưu kiện mới sẽ xuất hiện sau khi backend tiếp nhận.'} />}
  </>;
}
