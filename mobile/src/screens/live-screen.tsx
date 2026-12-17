import { router } from 'expo-router';
import { useState, useSyncExternalStore } from 'react';

import { Button, Card, EmptyState, Label, Screen } from '@/components/resident/ui';
import { palette } from '@/constants/resident-theme';
import { useSession } from '@/state/session-context';
import type { TotpEnrollment } from '@/auth/totp-enrollment';
import { totpStateLabels } from '@/screens/live-totp-screen';

function TotpSummary({ credential }: { credential: TotpEnrollment }) {
  const state = useSyncExternalStore(credential.subscribe, credential.getSnapshot);
  return <Card><Label tone="title">Trạng thái TOTP</Label><Label>{totpStateLabels[state.status.state]}</Label><Label tone="muted">Mã xác thực dành riêng cho tài khoản cư dân.</Label><Button title={state.status.state === 'NOT_ENROLLED' ? 'Kích hoạt TOTP' : 'Quản lý / xem TOTP'} icon="key" onPress={() => router.push('/totp')} /></Card>;
}

/** Live identity and account-specific TOTP. No Demo data or pickup actions. */
export default function LiveScreen({ page = 'home' }: { page?: 'home' | 'parcels' | 'notifications' | 'history' | 'profile' | 'settings' }) {
  const { live, origin, logout, refresh, credential } = useSession();
  const [refreshing, setRefreshing] = useState(false);
  const profile = live.profile;
  const titles = { home: 'Trang chủ', parcels: 'Bưu kiện', notifications: 'Thông báo', history: 'Lịch sử', profile: 'Cá nhân', settings: 'Cài đặt' };
  const connected = page === 'home' || page === 'profile' || page === 'settings';
  return <Screen title={titles[page]} subtitle="TÀI KHOẢN CƯ DÂN" back={page === 'settings'}>
    {!!live.error && <Card><Label accessibilityLiveRegion="polite" style={{ color: palette.danger }}>{live.error}</Label></Card>}
    {connected && profile ? <>
      <Card><Label tone="title">Xin chào, {profile.resident.username}</Label><Label>Căn hộ {profile.room.room_code}</Label><Label tone="muted">Số điện thoại: {profile.resident.phone}</Label><Label tone="muted">Quyền sử dụng: Cư dân</Label></Card>
      {credential && <TotpSummary credential={credential} />}
      <Card><Label tone="title">Kết nối an toàn</Label><Label selectable>{origin}</Label><Label tone="muted">Phiên được lưu bằng SecureStore trên thiết bị. Chưa hỗ trợ nhận hàng hoặc mở tủ trong Live Mode.</Label></Card>
      <Button title={refreshing ? 'Đang làm mới…' : 'Làm mới thông tin'} disabled={refreshing} secondary icon="refresh" onPress={() => { setRefreshing(true); void Promise.resolve(refresh()).finally(() => setRefreshing(false)); }} />
      {page === 'profile' && <Button title="Cài đặt ứng dụng" secondary icon="settings" onPress={() => router.push('/settings')} />}
      <Button title="Đăng xuất Live Mode" icon="logout" onPress={() => { void logout(); }} />
    </> : <EmptyState title="Chưa tích hợp dữ liệu Live" body="Mục này sẽ có dữ liệu backend trong giai đoạn tiếp theo. Bạn có thể quản lý TOTP tại Trang chủ hoặc Cá nhân." />}
  </Screen>;
}
