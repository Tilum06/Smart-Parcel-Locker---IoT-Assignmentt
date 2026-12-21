import { useState } from 'react';
import { Switch, View } from 'react-native';

import { Button, Card, Label, Row, Screen, styles } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { useDemo } from '@/state/demo-context';

export default function SettingsScreen() {
  const { reminders, setReminders, reset } = useDemo();
  const [confirmReset, setConfirmReset] = useState(false);
  const [message, setMessage] = useState('');

  return <Screen title="Cài đặt" subtitle="CÁ NHÂN HÓA TRẢI NGHIỆM" back>
    <Card><Label tone="title">Tùy chọn demo</Label><Row><View style={{ flex: 1, gap: 4 }}><Label style={{ fontWeight: '600' }}>Nhắc nhận hàng · mẫu</Label><Label tone="muted">Chỉ lưu tùy chọn trong phiên demo. Chưa gửi thông báo thật.</Label></View><Switch accessibilityLabel="Nhắc nhận hàng trong demo" value={reminders} onValueChange={setReminders} trackColor={{ false: c.border, true: '#9ACFBF' }} thumbColor={reminders ? c.primary : '#F2F4F5'} /></Row><Label tone="muted" style={{ fontSize: 12 }}>Tùy chọn mẫu: {reminders ? 'Bật' : 'Tắt'}. Các thông báo có sẵn trong demo vẫn hiển thị.</Label><View style={styles.divider} /><Row style={{ justifyContent: 'space-between' }}><Label>Ngôn ngữ</Label><Label tone="muted">Tiếng Việt</Label></Row><Row style={{ justifyContent: 'space-between' }}><Label>Giao diện</Label><Label tone="muted">Sáng · Xanh ngọc</Label></Row></Card>
    <Card><Label tone="title">Về Demo Mode</Label><Label tone="muted">Hai tủ mẫu L01 và L02 dùng secret TEST cố định, công khai. TOTP sáu chữ số tự đổi mỗi 30 giây theo đồng hồ thiết bị; không dùng xác thực hoặc mở tủ thật. Đăng xuất để chọn Live Mode riêng.</Label><Label tone="muted">Không gọi backend, không đăng ký thông báo đẩy, không gửi lệnh mở khóa. Dữ liệu demo chỉ lưu trong bộ nhớ và mất khi tải lại ứng dụng.</Label></Card>
    <Card><Label tone="title">Đặt lại dữ liệu mẫu</Label><Label tone="muted">Khôi phục bưu kiện, thông báo, lịch sử và tùy chọn ban đầu. Bạn vẫn ở trong phiên demo.</Label>
      {confirmReset ? <><Label style={{ color: c.amber }}>Xóa các thao tác mô phỏng của phiên hiện tại?</Label><Button title="Xác nhận đặt lại demo" icon="refresh" onPress={() => { reset(); setConfirmReset(false); setMessage('Đã khôi phục dữ liệu mẫu cho L01 và L02.'); }} /><Button title="Giữ dữ liệu hiện tại" secondary onPress={() => setConfirmReset(false)} /></> : <Button title="Đặt lại demo" secondary icon="refresh" onPress={() => { setMessage(''); setConfirmReset(true); }} />}
      {!!message && <Label style={{ color: c.primary }} accessibilityLiveRegion="polite">{message}</Label>}
    </Card>
  </Screen>;
}
