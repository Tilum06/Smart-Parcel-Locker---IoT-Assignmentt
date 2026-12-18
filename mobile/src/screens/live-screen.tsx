import { router } from 'expo-router';
import { useState, useSyncExternalStore } from 'react';

import { Button, Card, Label, Screen } from '@/components/resident/ui';
import { palette } from '@/constants/resident-theme';
import { useSession } from '@/state/session-context';
import type { TotpEnrollment } from '@/auth/totp-enrollment';
import { totpStateLabels } from '@/screens/live-totp-screen';
import { LiveDataFeedback, LiveParcelsPanel } from '@/screens/live-parcels-panel';
import { useResidentData } from '@/hooks/use-resident-data';

function TotpSummary({ credential }: { credential: TotpEnrollment }) {
  const state = useSyncExternalStore(credential.subscribe, credential.getSnapshot);
  return <Card><Label tone="title">Trạng thái TOTP</Label><Label>{totpStateLabels[state.status.state]}</Label><Label tone="muted">Mã xác thực dành riêng cho tài khoản cư dân.</Label><Button title={state.status.state === 'NOT_ENROLLED' ? 'Kích hoạt TOTP' : 'Quản lý / xem TOTP'} icon="key" onPress={() => router.push('/totp')} /></Card>;
}

/** Live identity and account-specific TOTP. No Demo data or pickup actions. */
export default function LiveScreen({ page = 'home' }: { page?: 'home' | 'parcels' | 'notifications' | 'history' | 'profile' | 'settings' }) {
  const { live, origin, logout, refresh, credential } = useSession();
  const [refreshing, setRefreshing] = useState(false);
  const data = useResidentData();
  const profile = live.profile;
  const titles = { home: 'Trang chủ', parcels: 'Bưu kiện', notifications: 'Thông báo', history: 'Lịch sử', profile: 'Cá nhân', settings: 'Cài đặt' };
  const connected = page === 'home' || page === 'profile' || page === 'settings';
  const showParcels = page === 'home' || !connected;
  const refreshAll = () => { setRefreshing(true); void Promise.all([refresh(), data.controller?.refresh()]).finally(() => setRefreshing(false)); };
  return <Screen title={titles[page]} subtitle="TÀI KHOẢN CƯ DÂN" back={page === 'settings'} refreshing={refreshing || data.refreshing} onRefresh={refreshAll}>
    {!!live.error && <Card><Label accessibilityLiveRegion="polite" style={{ color: palette.danger }}>{live.error}</Label></Card>}
    {connected && profile && <Card><Label tone="title">Xin chào, {profile.resident.username}</Label><Label>Căn hộ {profile.room.room_code}</Label><Label tone="muted">Số điện thoại: {profile.resident.phone}</Label><Label tone="muted">Quyền sử dụng: Cư dân</Label></Card>}
    {showParcels && <><LiveDataFeedback /><LiveParcelsPanel page={page as 'home' | 'parcels' | 'history' | 'notifications'} /></>}
    {connected && profile ? <>
      {credential && <TotpSummary credential={credential} />}
      <Card><Label tone="title">Kết nối an toàn</Label><Label selectable>{origin}</Label><Label tone="muted">Nhập mã phòng và TOTP tại kiosk để nhận hàng. Ứng dụng không mở tủ từ xa, chỉ báo hoàn tất sau khi backend xác minh trạng thái tủ.</Label></Card>
      {page === 'profile' && <Button title="Cài đặt ứng dụng" secondary icon="settings" onPress={() => router.push('/settings')} />}
      <Button title="Đăng xuất Live Mode" icon="logout" onPress={() => { void logout(); }} />
    </> : null}
    <Button title={refreshing || data.refreshing ? 'Đang làm mới…' : 'Làm mới thông tin'} disabled={refreshing || data.refreshing || data.actionBusy} secondary icon="refresh" onPress={refreshAll} />
  </Screen>;
}
