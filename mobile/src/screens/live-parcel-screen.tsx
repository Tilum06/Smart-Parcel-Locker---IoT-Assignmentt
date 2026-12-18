import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { AppState, TextInput } from 'react-native';

import { liveParcelLabel, parcelDate } from '@/components/resident/live-parcel-card';
import { Button, Card, EmptyState, Label, Screen } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { useResidentData } from '@/hooks/use-resident-data';
import { assignedLocker, latestTransaction, pickupCompleted } from '@/logic/resident-parcels';
import { LiveDataFeedback } from '@/screens/live-parcels-panel';

function ParcelSession({ id, pickup }: { id: string; pickup: boolean }) {
  const data = useResidentData();
  const [sessionId, setSessionId] = useState('');
  const [code, setCode] = useState('');
  const [confirm, setConfirm] = useState(false);
  useEffect(() => {
    const listener = AppState.addEventListener('change', (state) => { if (state !== 'active') { setCode(''); setConfirm(false); } });
    return () => listener.remove();
  }, []);
  const parcel = data.parcels.find((item) => item.id === id);
  const locker = parcel ? assignedLocker(data.transactions, parcel.id) : null;
  const tx = parcel ? latestTransaction(data.transactions, parcel.id, 'PICKUP') : undefined;
  const deposit = parcel ? latestTransaction(data.transactions, parcel.id, 'DEPOSIT') : undefined;
  const completed = parcel ? pickupCompleted(parcel, data.transactions) : false;
  const input = { minHeight: 52, borderWidth: 1, borderColor: c.border, borderRadius: 14, paddingHorizontal: 16, color: c.ink, backgroundColor: c.background, fontSize: 15 };
  return <Screen title={pickup ? 'Nhận bưu kiện' : 'Chi tiết bưu kiện'} subtitle={id} back refreshing={data.refreshing} onRefresh={() => { void data.controller?.refresh(); }}>
    <LiveDataFeedback />
    {data.loaded && !parcel && <EmptyState title="Không tìm thấy bưu kiện" body="Bưu kiện không thuộc danh sách của tài khoản hiện tại. Hãy tải lại danh sách." />}
    {parcel && <>
      <Card><Label tone="title">{liveParcelLabel(parcel, data.transactions)}</Label><Label selectable>{parcel.id}</Label><Label>{locker ? `Tủ ${locker}` : 'Đang cập nhật vị trí tủ'} · Cỡ hàng {parcel.requested_size}</Label><Label tone="muted">Tạo lúc {parcelDate(parcel.created_at)}</Label>
        {deposit && <Label tone="muted">Giao vào tủ: {deposit.status === 'COMPLETED' ? 'Đã xác nhận' : 'Đang chờ tủ xác minh'}</Label>}
        {tx && <Label tone="muted">Nhận hàng: {completed ? 'Backend đã xác nhận hoàn tất' : tx.status === 'EXCEPTION' ? 'Cần hỗ trợ tại tủ' : tx.confirmed ? 'Đã gửi xác nhận · chờ tủ hoàn tất' : 'Đang chờ bạn lấy hàng và đóng cửa'}</Label>}
        {tx?.closed_at !== null && tx?.closed_at !== undefined && <Label tone="muted">Đóng cửa: {parcelDate(tx.closed_at)}</Label>}
      </Card>
      {!pickup && parcel.status === 'STORED' && <Button title="Nhận tại tủ" icon="key" onPress={() => router.push({ pathname: '/pickup/[id]', params: { id: parcel.id } })} />}
      {!pickup && parcel.status === 'PICKUP_PENDING' && <Button title="Tiếp tục / xác nhận nhận hàng" icon="check" onPress={() => router.push({ pathname: '/pickup/[id]', params: { id: parcel.id } })} />}
      {pickup && parcel.status === 'STORED' && <Card>
        <Label tone="title">Phiên nhận hàng từ kiosk</Label><Label tone="muted">Tại kiosk, lấy session_id và code một lần cho bưu kiện này (hiệu lực 30 giây). Luồng kiosk hiện tại dùng hai giá trị đó, không dùng mã TOTP sáu chữ số.</Label>
        <Label>Mã định danh phiên (session_id)</Label><TextInput accessibilityLabel="Session ID từ kiosk" value={sessionId} onChangeText={setSessionId} autoCapitalize="none" autoCorrect={false} maxLength={36} editable={!data.actionBusy} style={input} />
        <Label>Mã phiên (code)</Label><TextInput accessibilityLabel="Code một lần từ kiosk" value={code} onChangeText={setCode} autoCapitalize="none" autoCorrect={false} secureTextEntry maxLength={128} editable={!data.actionBusy} style={input} />
        <Button title={data.actionBusy ? 'Đang gửi yêu cầu…' : 'Gửi phiên kiosk để nhận hàng'} disabled={data.actionBusy || !sessionId.trim() || !code} icon="key" onPress={() => { const entered = code; setCode(''); setConfirm(false); void data.controller?.requestPickup(parcel.id, sessionId.trim(), entered); }} />
        {data.retryParcelId === parcel.id && <Button title="Thử lại đúng yêu cầu vừa gửi" secondary disabled={data.actionBusy} onPress={() => { void data.controller?.retryPickup(); }} />}
      </Card>}
      {pickup && parcel.status === 'PICKUP_PENDING' && <Card>
        <Label tone="title">Lấy hàng và đóng cửa tủ</Label><Label tone="muted">Chỉ xác nhận sau khi bạn đã lấy bưu kiện và đóng cửa. Nút này không tự đánh dấu bưu kiện đã nhận; backend vẫn chờ sự kiện cửa và kết quả khóa từ thiết bị.</Label>
        {tx?.confirmed ? <Label style={{ color: c.primary }}>Đã ghi nhận xác nhận của bạn. Hãy chờ tủ xác minh và đồng bộ trạng thái.</Label>
          : confirm ? <><Label>Bạn đã lấy hàng và đóng cửa tủ?</Label><Button title="Đúng, gửi xác nhận đã lấy hàng" disabled={data.actionBusy} icon="check" onPress={() => { setConfirm(false); void data.controller?.confirmPickup(parcel.id); }} /><Button title="Quay lại kiểm tra tủ" secondary onPress={() => setConfirm(false)} /></>
            : <Button title="Tôi đã lấy hàng và đóng cửa" disabled={data.actionBusy || !tx || tx.status !== 'PENDING'} icon="check" onPress={() => setConfirm(true)} />}
      </Card>}
      {!!data.actionMessage && data.actionParcelId === parcel.id && <Card><Label accessibilityLiveRegion="polite" style={{ color: c.primary }}>{data.actionMessage}</Label></Card>}
      {parcel.status === 'EXCEPTION' && <EmptyState title="Cần kiểm tra tại tủ" body="Giao dịch chưa hoàn tất an toàn. Liên hệ người quản lý; ứng dụng không tự bỏ qua lỗi thiết bị." icon="shield" />}
      {completed && <Button title="Xem lịch sử nhận hàng" secondary onPress={() => router.push('/history')} />}
      <Button title="TOTP cư dân của tôi" secondary icon="shield" onPress={() => router.push('/totp')} />
      <Label tone="muted">Bưu kiện chỉ chuyển sang đã nhận khi backend xác nhận hoàn tất. Nếu tủ mất kết nối hoặc chưa xác minh đóng cửa/khóa, hãy chờ và liên hệ người quản lý.</Label>
    </>}
    <Button title={data.refreshing ? 'Đang tải…' : 'Tải lại trạng thái'} secondary icon="refresh" disabled={data.refreshing || data.actionBusy} onPress={() => { void data.controller?.refresh(); }} />
  </Screen>;
}

export default function LiveParcelScreen({ pickup = false }: { pickup?: boolean }) {
  const { id } = useLocalSearchParams<{ id: string }>();
  return <ParcelSession key={`${id}:${pickup}`} id={id} pickup={pickup} />;
}
