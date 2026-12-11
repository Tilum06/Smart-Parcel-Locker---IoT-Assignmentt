import { router } from 'expo-router';
import { useState } from 'react';

import { Button, Card, EmptyState, Label, Screen } from '@/components/resident/ui';
import { palette } from '@/constants/resident-theme';
import { useSession } from '@/state/session-context';

const states = { NOT_ENROLLED: 'Chưa đăng ký', PENDING: 'Đang chờ kích hoạt', ACTIVE: 'Đã kích hoạt', REVOKED: 'Đã thu hồi', EXPIRED: 'Đăng ký đã hết hạn' };

/** Phase 4A reads identity/status only. No Demo data, TOTP generation or pickup actions. */
export default function LiveScreen({ page = 'home' }: { page?: 'home' | 'parcels' | 'notifications' | 'history' | 'profile' | 'settings' }) {
  const { live, origin, logout, refresh } = useSession();
  const [refreshing, setRefreshing] = useState(false);
  const profile = live.profile;
  const titles = { home: 'Trang chủ', parcels: 'Bưu kiện', notifications: 'Thông báo', history: 'Lịch sử', profile: 'Cá nhân', settings: 'Cài đặt' };
  const connected = page === 'home' || page === 'profile' || page === 'settings';
  return <Screen title={titles[page]} subtitle="TÀI KHOẢN CƯ DÂN" back={page === 'settings'}>
    {!!live.error && <Card><Label accessibilityLiveRegion="polite" style={{ color: palette.danger }}>{live.error}</Label></Card>}
    {connected && profile ? <>
      <Card><Label tone="title">Xin chào, {profile.resident.username}</Label><Label>Căn hộ {profile.room.room_code}</Label><Label tone="muted">Số điện thoại: {profile.resident.phone}</Label><Label tone="muted">Quyền sử dụng: Cư dân</Label></Card>
      <Card><Label tone="title">Trạng thái TOTP</Label><Label>{states[profile.totp.state]}</Label><Label tone="muted">SHA-1 · 6 chữ số · Chu kỳ 30 giây</Label><Label tone="muted">Phase 4A chỉ đọc trạng thái. Đăng ký, kích hoạt và hiển thị TOTP thật chưa được tích hợp.</Label></Card>
      <Card><Label tone="title">Kết nối an toàn</Label><Label selectable>{origin}</Label><Label tone="muted">Phiên được lưu bằng SecureStore trên thiết bị. Chưa hỗ trợ nhận hàng hoặc mở tủ trong Live Mode.</Label></Card>
      <Button title={refreshing ? 'Đang làm mới…' : 'Làm mới thông tin'} disabled={refreshing} secondary icon="refresh" onPress={() => { setRefreshing(true); void Promise.resolve(refresh()).finally(() => setRefreshing(false)); }} />
      {page === 'profile' && <Button title="Cài đặt ứng dụng" secondary icon="settings" onPress={() => router.push('/settings')} />}
      <Button title="Đăng xuất Live Mode" icon="logout" onPress={() => { void logout(); }} />
    </> : <EmptyState title="Chưa tích hợp dữ liệu Live" body="Phase 4A chỉ kết nối tài khoản và trạng thái TOTP. Mục này sẽ có dữ liệu backend trong giai đoạn tiếp theo." />}
  </Screen>;
}
