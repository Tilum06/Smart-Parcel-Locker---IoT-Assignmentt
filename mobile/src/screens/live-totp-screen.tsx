import { useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { AppState, StyleSheet, TextInput, View } from 'react-native';

import type { TotpEnrollment } from '@/auth/totp-enrollment';
import { Button, Card, EmptyState, Label, Row, Screen } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { useResidentData } from '@/hooks/use-resident-data';
import { assignedLocker, parcelReference } from '@/logic/resident-parcels';
import { getTotpTiming } from '@/security/totp';
import { useSession } from '@/state/session-context';

export const totpStateLabels = { NOT_ENROLLED: 'Chưa thiết lập', PENDING: 'Đang thiết lập', ACTIVE: 'Đã bảo vệ', REVOKED: 'Cần thiết lập lại', EXPIRED: 'Yêu cầu đã hết hạn' };
function securityMessage(message: string) {
  return /credential|SecureStore|secret|PENDING|ACTIVE|backend/i.test(message)
    ? 'Thiết lập chưa hoàn tất. Vui lòng thử lại hoặc liên hệ ban quản lý.' : message;
}

function CredentialScreen({ credential, requestedParcel }: { credential: TotpEnrollment; requestedParcel?: string }) {
  const state = useSyncExternalStore(credential.subscribe, credential.getSnapshot);
  const data = useResidentData();
  const { live } = useSession();
  const [password, setPassword] = useState('');
  const [settingUp, setSettingUp] = useState(false);
  const [now, setNow] = useState(Date.now);
  const [foreground, setForeground] = useState(AppState.currentState === 'active' || AppState.currentState === null);
  const attempted = useRef('');
  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined;
    const stop = () => { if (timer !== undefined) clearInterval(timer); timer = undefined; };
    const start = () => { stop(); setNow(Date.now()); timer = setInterval(() => setNow(Date.now()), 250); };
    if (AppState.currentState === 'active' || AppState.currentState === null) start();
    const listener = AppState.addEventListener('change', (value) => {
      const active = value === 'active'; setForeground(active);
      if (active) { start(); void credential.refresh(); } else { stop(); setPassword(''); }
    });
    return () => { stop(); listener.remove(); };
  }, [credential]);

  const stored = data.parcels.filter((item) => item.status === 'STORED');
  const selected = stored.find((item) => item.id === data.pickupIntent?.parcel_id);
  const selectionValid = !!selected && !!data.pickupIntent && data.pickupIntent.expires_at * 1000 > now;
  const timing = getTotpTiming(now);
  const active = state.status.state === 'ACTIVE';
  const consumed = active && timing.step <= Math.floor(state.status.activated_at! / 30);
  const code = foreground && selectionValid ? credential.code(now) : null;
  const busy = state.busy || settingUp;
  const needsPassword = !(state.status.state === 'PENDING' && state.canActivate);
  const requested = stored.find((item) => item.id === requestedParcel);
  useEffect(() => {
    const key = `${requested?.id ?? ''}:${state.status.credential_id ?? ''}`;
    if (!requested || !active || !state.localReady || consumed || !foreground || data.actionBusy || busy) return;
    if (selectionValid && selected?.id === requested.id) { attempted.current = key; return; }
    if (attempted.current === key) return;
    attempted.current = key;
    void data.controller?.selectPickup(requested.id);
  }, [requested, active, state.localReady, state.status.credential_id, consumed, foreground, data.actionBusy, busy, selectionValid, selected, data.controller]);

  async function enable() {
    if (busy) return;
    const value = password; setPassword(''); setSettingUp(true);
    try {
      await credential.refresh();
      let snapshot = credential.getSnapshot();
      if (snapshot.error || snapshot.status.state === 'ACTIVE') return;
      if (snapshot.status.state === 'PENDING' && !snapshot.canActivate && !snapshot.canRecover) {
        await credential.cancelPending(value);
        snapshot = credential.getSnapshot();
        if (snapshot.error) return;
      }
      if (!snapshot.canActivate) await credential.enroll(value);
      snapshot = credential.getSnapshot();
      if (!snapshot.error && snapshot.canActivate) await credential.activate();
    } finally { setSettingUp(false); }
  }

  return <Screen title="Mã nhận hàng" subtitle="NHẬN BƯU KIỆN AN TOÀN" back>
    {!!state.error && <Card><Label style={{ color: c.danger }} accessibilityLiveRegion="polite">{securityMessage(state.error)}</Label><Button title="Cập nhật và thử lại" secondary disabled={busy} onPress={() => { void credential.refresh(); }} /></Card>}
    {!active && <Card>
      <Label tone="title">{state.status.state === 'PENDING' ? 'Tiếp tục thiết lập' : 'Thiết lập mã nhận hàng'}</Label>
      <Label tone="muted">Chỉ cần thực hiện một lần trên điện thoại này. Mã 6 số sẽ tự thay đổi mỗi 30 giây để bảo vệ bưu kiện của bạn.</Label>
      {needsPassword && <><Label>Xác nhận mật khẩu đăng nhập</Label><TextInput accessibilityLabel="Mật khẩu xác nhận" placeholder="Nhập mật khẩu của bạn" placeholderTextColor={c.muted} value={password} onChangeText={setPassword} editable={!busy} secureTextEntry autoCapitalize="none" autoCorrect={false} autoComplete="current-password" maxLength={128} returnKeyType="go" onSubmitEditing={() => { if (password) void enable(); }} style={s.input} /></>}
      {state.status.state === 'PENDING' && !state.canActivate && !state.canRecover && <Label tone="muted">Yêu cầu trước chưa hoàn tất. Xác nhận mật khẩu để thiết lập lại trên điện thoại này.</Label>}
      <Button title={busy ? 'Đang thiết lập…' : state.status.state === 'PENDING' && needsPassword && !state.canRecover ? 'Thiết lập lại' : 'Bật mã nhận hàng'} icon="shield" disabled={busy || needsPassword && !password} onPress={() => { void enable(); }} />
      <Label tone="muted">Mật khẩu chỉ dùng để xác nhận thao tác này và không được lưu.</Label>
    </Card>}
    {requested && !active && <Card><Label tone="title">Kiện bạn muốn nhận</Label><Label>#{parcelReference(requested.id)} · Tủ {assignedLocker(data.transactions, requested.id) ?? 'đang cập nhật'}</Label><Label tone="muted">Sau khi thiết lập, ứng dụng sẽ chuẩn bị mã nhận cho kiện này.</Label></Card>}
    {active && <>
      <Card><Label tone="title">{selectionValid ? 'Bưu kiện đã chọn' : 'Chọn kiện cần nhận'}</Label>
        {selectionValid && <><Label style={{ color: c.primary, fontWeight: '700' }}>#{parcelReference(selected!.id)} · Tủ {assignedLocker(data.transactions, selected!.id) ?? 'đang cập nhật'}</Label><Label tone="muted">Nhập mã tại tủ trong {Math.max(0, Math.ceil((data.pickupIntent!.expires_at * 1000 - now) / 1000))} giây.</Label></>}
        {!state.localReady && <Label tone="muted">Điện thoại này chưa có mã bảo mật của tài khoản. Vui lòng liên hệ ban quản lý để thiết lập lại.</Label>}
        {consumed && <Label style={{ color: c.primary }}>Đã thiết lập thành công. Chờ {timing.seconds} giây để bắt đầu dùng mã nhận hàng.</Label>}
        {!stored.length && <EmptyState title="Chưa có kiện chờ nhận" body="Mã nhận hàng đã sẵn sàng. Khi có bưu kiện, hãy chọn kiện tại đây." />}
        {stored.map((item) => <Button key={item.id} title={`${selectionValid && selected?.id === item.id ? 'Đã chọn' : 'Chọn'} #${parcelReference(item.id)} · Tủ ${assignedLocker(data.transactions, item.id) ?? 'đang cập nhật'}`} secondary disabled={data.actionBusy || busy || !state.localReady || consumed} onPress={() => { void data.controller?.selectPickup(item.id); }} />)}
        {!!data.error && <Label style={{ color: c.danger }}>{data.error}</Label>}
        {data.actionBusy && <Label accessibilityLiveRegion="polite">Đang chuẩn bị mã cho bưu kiện…</Label>}
      </Card>
      {selectionValid && <Card>
        <Label tone="title">Mã nhận hàng của bạn</Label><Label>Căn hộ {live.profile?.room.room_code}</Label>
        <View accessible accessibilityLabel={code ? `Mã nhận hàng ${code.split('').join(' ')}` : 'Đang chờ mã nhận hàng'} style={s.digits}>
          {(code ?? '••••••').split('').map((digit, index) => <View style={s.digit} key={index}><Label allowFontScaling={false} style={s.number}>{digit}</Label></View>)}
        </View>
        <Row style={{ justifyContent: 'space-between' }}><Label tone="muted">Mã mới sau</Label><Label style={{ fontWeight: '800', color: c.primary }}>{timing.seconds} giây</Label></Row>
        <View style={s.track} accessibilityRole="progressbar" accessibilityLabel="Thời gian còn lại của mã" accessibilityValue={{ min: 0, max: 30, now: timing.seconds }}><View style={[s.progress, { width: `${timing.progress * 100}%` }]} /></View>
        <Label tone="muted">Tại tủ, chọn Nhận hàng rồi nhập mã phòng và 6 số ở trên. Không chia sẻ mã với người khác.</Label>
      </Card>}
    </>}
    <Label tone="muted">Bật ngày giờ tự động trên điện thoại để mã luôn chính xác. Nếu tủ chưa sẵn sàng, bưu kiện vẫn được giữ nguyên và chưa được tính là đã nhận.</Label>
  </Screen>;
}
export default function LiveTotpScreen() {
  const { credential } = useSession();
  const { parcelId } = useLocalSearchParams<{ parcelId?: string }>();
  return credential ? <CredentialScreen credential={credential} requestedParcel={typeof parcelId === 'string' ? parcelId : undefined} /> : <Screen title="Mã nhận hàng" back><EmptyState title="Vui lòng đăng nhập" body="Đăng nhập tài khoản cư dân để tiếp tục." /></Screen>;
}
const s = StyleSheet.create({
  input: { minHeight: 54, borderWidth: 1, borderColor: c.border, borderRadius: 14, paddingHorizontal: 16, color: c.ink, backgroundColor: c.background, fontSize: 16 },
  digits: { flexDirection: 'row', gap: 6, paddingVertical: 12 },
  digit: { flex: 1, minHeight: 60, borderRadius: 10, alignItems: 'center', justifyContent: 'center', backgroundColor: c.primarySoft },
  number: { fontSize: 28, lineHeight: 40, fontWeight: '800', fontVariant: ['tabular-nums'], color: c.primary },
  track: { height: 7, borderRadius: 4, backgroundColor: c.border, overflow: 'hidden' },
  progress: { height: '100%', borderRadius: 4, backgroundColor: c.primary },
});
