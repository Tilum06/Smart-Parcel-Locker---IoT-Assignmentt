import { useEffect, useState, useSyncExternalStore } from 'react';
import { AppState, StyleSheet, TextInput, View } from 'react-native';

import type { TotpEnrollment } from '@/auth/totp-enrollment';
import { Button, Card, EmptyState, Label, Row, Screen } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { useResidentData } from '@/hooks/use-resident-data';
import { getTotpTiming } from '@/security/totp';
import { useSession } from '@/state/session-context';

export const totpStateLabels = { NOT_ENROLLED: 'Chưa đăng ký', PENDING: 'Đang chờ kích hoạt', ACTIVE: 'Đã kích hoạt', REVOKED: 'Đã thu hồi', EXPIRED: 'Đăng ký đã hết hạn' };

function CredentialScreen({ credential }: { credential: TotpEnrollment }) {
  const state = useSyncExternalStore(credential.subscribe, credential.getSnapshot);
  const [password, setPassword] = useState('');
  const [now, setNow] = useState(Date.now);
  const [foreground, setForeground] = useState(AppState.currentState === 'active' || AppState.currentState === null);
  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined;
    const stop = () => { if (timer !== undefined) clearInterval(timer); timer = undefined; };
    const start = () => { stop(); setNow(Date.now()); timer = setInterval(() => setNow(Date.now()), 100); };
    if (AppState.currentState === 'active' || AppState.currentState === null) start();
    const listener = AppState.addEventListener('change', (value) => {
      const active = value === 'active'; setForeground(active);
      if (active) { start(); void credential.refresh(); } else { stop(); setPassword(''); }
    });
    return () => { stop(); listener.remove(); };
  }, [credential]);

  const data = useResidentData();
  const selected = data.parcels.find((item) => item.id === data.pickupIntent?.parcel_id && item.status === 'STORED');
  const selectionValid = !!selected && !!data.pickupIntent && data.pickupIntent.expires_at * 1000 > now;
  const timing = getTotpTiming(now);
  const code = foreground && selectionValid ? credential.code(now) : null;
  const pending = state.status.state === 'PENDING';
  const canEnroll = ['NOT_ENROLLED', 'REVOKED', 'EXPIRED'].includes(state.status.state);
  const consumed = state.status.state === 'ACTIVE' && timing.step <= Math.floor(state.status.activated_at! / 30);
  const expiresIn = Math.max(0, Math.ceil((state.status.pending_expires_at! * 1000 - now) / 1000));
  function withPassword(action: (value: string) => Promise<void>) {
    const value = password; setPassword(''); void action(value);
  }
  return <Screen title="TOTP của tôi" subtitle="BẢO MẬT TÀI KHOẢN CƯ DÂN" back>
    <Card><Label tone="title">{totpStateLabels[state.status.state]}</Label><Label tone="muted">{state.status.state} · 6 chữ số · Chu kỳ 30 giây</Label>
      {state.busy && <Label accessibilityLiveRegion="polite">Đang xử lý an toàn…</Label>}
      {!!state.error && <Label style={{ color: c.danger }} accessibilityLiveRegion="polite">{state.error}</Label>}
      <Button title="Đồng bộ trạng thái / thử lại" secondary icon="refresh" disabled={state.busy} onPress={() => { void credential.refresh(); }} />
    </Card>
    {state.status.state === 'ACTIVE' && <Card>
      <Label tone="title">Chọn kiện trước khi xem TOTP</Label>
      {selectionValid ? <><Label>Kiện đã chọn: {selected?.id}</Label><Label tone="muted">Lựa chọn còn hiệu lực {Math.max(0, Math.ceil((data.pickupIntent!.expires_at * 1000 - now) / 1000))} giây.</Label></>
        : <Label tone="muted">Chọn đúng một kiện bên dưới. Kiosk không chọn thay bạn.</Label>}
      {data.parcels.filter((item) => item.status === 'STORED').map((item) => <Button key={item.id}
        title={`${selectionValid && selected?.id === item.id ? 'Đã chọn' : 'Chọn'}: ${item.id}`} secondary
        disabled={data.actionBusy} onPress={() => { void data.controller?.selectPickup(item.id); }} />)}
      {!!data.error && <Label style={{ color: c.danger }}>{data.error}</Label>}
      {!data.parcels.some((item) => item.status === 'STORED') && <Label tone="muted">Chưa có kiện sẵn sàng nhận. Tải lại danh sách bưu kiện.</Label>}
      {selectionValid && <>
      <Label tone="title">Mã xác thực cho kiện đã chọn</Label>
      <View accessible accessibilityLabel={code ? `TOTP ${code.split('').join(' ')}` : 'Chưa có mã TOTP khả dụng'} style={s.digits}>
        {(code ?? '••••••').split('').map((digit, index) => <View style={s.digit} key={index}><Label allowFontScaling={false} style={s.number}>{digit}</Label></View>)}
      </View>
      <Row style={{ justifyContent: 'space-between' }}><Label tone="muted">{consumed ? 'Chờ chu kỳ tiếp theo' : 'Mã tự đổi sau'}</Label><Label style={{ fontVariant: ['tabular-nums'], fontWeight: '800', color: c.primary }}>{timing.seconds} giây</Label></Row>
      <View style={s.track} accessibilityRole="progressbar" accessibilityLabel="Thời gian còn lại của TOTP Live" accessibilityValue={{ min: 0, max: 30, now: timing.seconds }}><View style={[s.progress, { width: `${timing.progress * 100}%` }]} /></View>
      </>}
      {consumed && <Label tone="muted">Chu kỳ kích hoạt đã được sử dụng. Mã sẽ hiển thị từ chu kỳ tiếp theo.</Label>}
      {!state.localReady && !state.busy && <Label tone="muted">Thiết bị chưa có secret hợp lệ cho credential hiện tại. Backend không trả lại secret đã ACTIVE. Hãy liên hệ quản trị viên để thu hồi và thiết lập lại; không dùng mã demo thay thế.</Label>}
      <Label tone="muted">Mã gắn với tài khoản cư dân của bạn. Bật ngày giờ tự động trên điện thoại và không chia sẻ mã này.</Label>
    </Card>}
    {(canEnroll || pending) && <Card>
      <Label tone="title">{pending ? 'Hoàn tất đăng ký' : 'Kích hoạt TOTP'}</Label>
      {pending && <><Label tone="muted">Đăng ký có hiệu lực 10 phút. Thời gian còn lại trên thiết bị: {expiresIn} giây.</Label>
        {!state.canActivate && <Label tone="muted">Nếu vẫn ở phiên đã tạo đăng ký, nhập lại cùng mật khẩu để khôi phục. Nếu đã đổi phiên hoặc mất dữ liệu khôi phục, hãy hủy PENDING bằng mật khẩu rồi đăng ký lại.</Label>}
        {state.canActivate && <Button title="Xác nhận kích hoạt TOTP" icon="shield" disabled={state.busy || expiresIn === 0} onPress={() => { void credential.activate(); }} />}
      </>}
      <Label>Mật khẩu xác nhận</Label><TextInput accessibilityLabel="Mật khẩu xác nhận TOTP" value={password} onChangeText={setPassword} editable={!state.busy} secureTextEntry autoCapitalize="none" autoCorrect={false} autoComplete="current-password" maxLength={128} style={s.input} />
      {(canEnroll || state.canRecover) && <Button title={pending ? 'Khôi phục đăng ký bằng mật khẩu' : 'Đăng ký TOTP an toàn'} icon="key" disabled={state.busy || !password} onPress={() => withPassword(credential.enroll)} />}
      {pending && <Button title="Hủy đăng ký đang chờ bằng mật khẩu" secondary disabled={state.busy || !password} onPress={() => withPassword(credential.cancelPending)} />}
      <Label tone="muted">Secret do backend cấp và được lưu an toàn trên thiết bị. Mật khẩu chỉ dùng xác nhận thao tác, không được lưu.</Label>
    </Card>}
    <Label tone="muted">Tại kiosk, nhập mã phòng rồi nhập sáu chữ số ở trên. Kiện đã được chọn trên ứng dụng; kiosk không yêu cầu chọn lại. Ứng dụng chỉ hiển thị mã; kiosk mới có quyền yêu cầu mở tủ.</Label>
  </Screen>;
}
export default function LiveTotpScreen() {
  const { credential } = useSession();
  return credential ? <CredentialScreen credential={credential} /> : <Screen title="TOTP của tôi" back><EmptyState title="Cần đăng nhập Live" body="Vui lòng đăng nhập tài khoản cư dân để quản lý TOTP." /></Screen>;
}
const s = StyleSheet.create({
  input: { minHeight: 54, borderWidth: 1, borderColor: c.border, borderRadius: 14, paddingHorizontal: 16, color: c.ink, backgroundColor: c.background, fontSize: 16 },
  digits: { flexDirection: 'row', gap: 6, paddingVertical: 12 },
  digit: { flex: 1, minHeight: 60, borderRadius: 10, alignItems: 'center', justifyContent: 'center', backgroundColor: c.primarySoft },
  number: { fontSize: 28, lineHeight: 40, fontWeight: '800', fontVariant: ['tabular-nums'], color: c.primary },
  track: { height: 7, borderRadius: 4, backgroundColor: c.border, overflow: 'hidden' },
  progress: { height: '100%', borderRadius: 4, backgroundColor: c.primary },
});
