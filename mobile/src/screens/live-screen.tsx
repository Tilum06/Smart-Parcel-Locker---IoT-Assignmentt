import { router } from 'expo-router';
import { useState, useSyncExternalStore } from 'react';

import { Button, Card, Label, Row, Screen } from '@/components/resident/ui';
import { palette } from '@/constants/resident-theme';
import { useSession } from '@/state/session-context';
import type { TotpEnrollment } from '@/auth/totp-enrollment';
import { totpStateLabels } from '@/screens/live-totp-screen';
import { LiveDataFeedback, LiveParcelsPanel } from '@/screens/live-parcels-panel';
import { useResidentData } from '@/hooks/use-resident-data';

function TotpSummary({ credential }: { credential: TotpEnrollment }) {
  const state = useSyncExternalStore(credential.subscribe, credential.getSnapshot);
  const ready = state.status.state === 'ACTIVE';
  return <Card><Label tone="title">{ready ? 'Mã nhận hàng của bạn' : 'Thiết lập mã nhận hàng'}</Label>
    <Label tone="muted">{ready ? 'Chọn bưu kiện trước khi xem mã. Mã tự thay đổi mỗi 30 giây.' : 'Thiết lập một lần trên điện thoại để nhận bưu kiện tại tủ.'}</Label>
    <Label style={{ color: palette.primary }}>{totpStateLabels[state.status.state]}</Label>
    <Button title={ready ? 'Chọn kiện và xem mã' : 'Thiết lập ngay'} icon="key" onPress={() => router.push('/totp')} />
  </Card>;
}

export default function LiveScreen({ page = 'home' }: { page?: 'home' | 'parcels' | 'notifications' | 'history' | 'profile' | 'settings' }) {
  const { live, logout, refresh, credential } = useSession();
  const [refreshing, setRefreshing] = useState(false);
  const [confirmLogout, setConfirmLogout] = useState(false);
  const data = useResidentData();
  const profile = live.profile;
  const titles = { home: 'Trang chủ', parcels: 'Bưu kiện', notifications: 'Thông báo', history: 'Lịch sử', profile: 'Tài khoản', settings: 'Cài đặt' };
  const accountPage = page === 'profile' || page === 'settings';
  const refreshAll = () => { setRefreshing(true); void Promise.all([refresh(), data.controller?.refresh()]).finally(() => setRefreshing(false)); };
  return <Screen title={titles[page]} subtitle="SMART PARCEL" back={page === 'settings'} refreshing={refreshing || data.refreshing} onRefresh={refreshAll}>
    {!!live.error && <Card><Label accessibilityLiveRegion="polite" style={{ color: palette.danger }}>{live.error}</Label></Card>}
    {(page === 'home' || accountPage) && profile && <Card>
      <Label tone="title">{page === 'home' ? 'Xin chào, ' : ''}{profile.resident.username}</Label>
      <Label>Căn hộ {profile.room.room_code}</Label><Label tone="muted">Số điện thoại: {profile.resident.phone}</Label>
    </Card>}
    {(page === 'home' || accountPage) && credential && <TotpSummary credential={credential} />}
    {!accountPage && <><LiveDataFeedback /><LiveParcelsPanel page={page as 'home' | 'parcels' | 'history' | 'notifications'} /></>}
    {accountPage && <>
      <Card><Label tone="title">Nhận hàng an toàn</Label><Label tone="muted">Chọn kiện trên ứng dụng, nhập mã phòng và mã nhận hàng tại tủ. Chỉ xác nhận sau khi đã lấy hàng và đóng cửa.</Label><Label tone="muted">Cần trợ giúp? Liên hệ ban quản lý khi tủ chưa sẵn sàng hoặc mã nhận hàng không hoạt động.</Label></Card>
      {page === 'profile' && <Button title="Cài đặt ứng dụng" secondary icon="settings" onPress={() => router.push('/settings')} />}
      {page === 'settings' && <Card><Row style={{ justifyContent: 'space-between' }}><Label>Ngôn ngữ</Label><Label tone="muted">Tiếng Việt</Label></Row><Label tone="muted">Để mã nhận hàng hoạt động chính xác, hãy bật ngày giờ tự động trên điện thoại.</Label></Card>}
      {confirmLogout ? <Card><Label tone="title">Đăng xuất khỏi tài khoản?</Label><Label tone="muted">Bạn có thể đăng nhập lại khi cần. Mã bảo mật vẫn được bảo vệ trên điện thoại này.</Label><Button title="Đăng xuất" icon="logout" onPress={() => { void logout(); }} /><Button title="Ở lại" secondary onPress={() => setConfirmLogout(false)} /></Card>
        : <Button title="Đăng xuất" secondary icon="logout" onPress={() => setConfirmLogout(true)} />}
    </>}
  </Screen>;
}
