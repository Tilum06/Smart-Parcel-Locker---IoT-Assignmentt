import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { AppState } from 'react-native';

import { liveParcelLabel, parcelDate } from '@/components/resident/live-parcel-card';
import { Button, Card, EmptyState, Label, Screen } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { useResidentData } from '@/hooks/use-resident-data';
import { assignedLocker, latestTransaction, pickupCompleted } from '@/logic/resident-parcels';
import { LiveDataFeedback } from '@/screens/live-parcels-panel';

function ParcelSession({ id, pickup }: { id: string; pickup: boolean }) {
  const data = useResidentData();
  const [confirm, setConfirm] = useState(false);
  useEffect(() => {
    const listener = AppState.addEventListener('change', (state) => { if (state !== 'active') setConfirm(false); });
    return () => listener.remove();
  }, []);
  const parcel = data.parcels.find((item) => item.id === id);
  const locker = parcel ? assignedLocker(data.transactions, parcel.id) : null;
  const tx = parcel ? latestTransaction(data.transactions, parcel.id, 'PICKUP') : undefined;
  const deposit = parcel ? latestTransaction(data.transactions, parcel.id, 'DEPOSIT') : undefined;
  const completed = parcel ? pickupCompleted(parcel, data.transactions) : false;
  return <Screen title={pickup ? 'Nhận bưu kiện' : 'Chi tiết bưu kiện'} subtitle={id} back refreshing={data.refreshing} onRefresh={() => { void data.controller?.refresh(); }}>
    <LiveDataFeedback />
    {data.loaded && !parcel && <EmptyState title="Không tìm thấy bưu kiện" body="Bưu kiện không thuộc danh sách của tài khoản hiện tại. Hãy tải lại danh sách." />}
    {parcel && <>
      <Card><Label tone="title">{liveParcelLabel(parcel, data.transactions)}</Label><Label selectable>{parcel.id}</Label><Label>{locker ? `Tủ ${locker}` : 'Đang cập nhật vị trí tủ'} · Cỡ hàng {parcel.requested_size}</Label><Label tone="muted">Tạo lúc {parcelDate(parcel.created_at)}</Label>
        {deposit && <Label tone="muted">Giao vào tủ: {deposit.status === 'COMPLETED' ? 'Đã xác nhận' : 'Đang chờ tủ xác minh'}</Label>}
        {tx && <Label tone="muted">Nhận hàng: {completed ? 'Backend đã xác nhận hoàn tất' : tx.status === 'EXCEPTION' ? 'Cần hỗ trợ tại tủ' : tx.confirmed ? 'Đã gửi xác nhận · chờ tủ hoàn tất' : 'Đang chờ bạn lấy hàng và đóng cửa'}</Label>}
        {tx?.closed_at !== null && tx?.closed_at !== undefined && <Label tone="muted">Đóng cửa: {parcelDate(tx.closed_at)}</Label>}
      </Card>
      {!pickup && parcel.status === 'STORED' && <Button title="Hướng dẫn nhận tại kiosk" icon="key" onPress={() => router.push({ pathname: '/pickup/[id]', params: { id: parcel.id } })} />}
      {!pickup && parcel.status === 'PICKUP_PENDING' && <Button title="Tiếp tục / xác nhận nhận hàng" icon="check" onPress={() => router.push({ pathname: '/pickup/[id]', params: { id: parcel.id } })} />}
      {pickup && parcel.status === 'STORED' && <Card>
        <Label tone="title">Nhận hàng bằng TOTP tại kiosk</Label><Label tone="muted">1. Chọn kiện này trên ứng dụng trước khi xem TOTP.</Label><Label tone="muted">2. Tại kiosk, nhập mã phòng và TOTP 6 số.</Label><Label tone="muted">3. Kiosk xác thực đúng kiện đã chọn. Nếu thiết bị chưa sẵn sàng, giao dịch sẽ chờ.</Label>
        <Button title="Chọn kiện này và xem TOTP" icon="key" disabled={data.actionBusy} onPress={async () => {
          await data.controller?.selectPickup(parcel.id);
          if (data.controller?.getSnapshot().pickupIntent?.parcel_id === parcel.id) router.push('/totp');
        }} /><Label tone="muted">Ứng dụng không gửi lệnh mở tủ từ xa. Khi kiosk tạo phiên nhận, màn hình này sẽ tự cập nhật.</Label>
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
