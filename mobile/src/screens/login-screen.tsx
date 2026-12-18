import { useState } from 'react';
import { KeyboardAvoidingView, Platform, StyleSheet, TextInput, View } from 'react-native';

import { Icon } from '@/components/resident/icon';
import { Button, Card, DemoBanner, Label, Row, Screen } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { resident } from '@/data/demo';
import { useDemo } from '@/state/demo-context';
import { useSession } from '@/state/session-context';

export default function LoginScreen() {
  const { signIn } = useDemo();
  const { mode, setMode, login, logout, live, origin, configError } = useSession();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [room, setRoom] = useState(resident.room);
  const [error, setError] = useState('');
  function enter() {
    if (mode !== 'demo') return;
    if (room.trim().toUpperCase() !== resident.room) { setError('Bản demo sử dụng căn hộ A-1208. Vui lòng nhập lại mã này.'); return; }
    signIn();
  }
  function enterLive() {
    if (mode !== 'live' || live.busy || !username.trim() || !password || configError) return;
    const enteredPassword = password;
    setPassword('');
    void login(username.trim(), enteredPassword);
  }

  return <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <Screen title="Smart Parcel" subtitle="TỦ HÀNG THÔNG MINH">
      <Row><View style={{ flex: 1 }}><Button title="Demo Mode" secondary={mode !== 'demo'} disabled={live.busy} onPress={() => { setPassword(''); setMode('demo'); }} /></View><View style={{ flex: 1 }}><Button title="Live Mode" secondary={mode !== 'live'} disabled={live.busy} onPress={() => { setError(''); setMode('live'); }} /></View></Row>
      <View style={s.hero}>
        <Row style={{ justifyContent: 'space-between', width: '100%' }}><Label tone="eyebrow" style={{ color: '#BCE0D7' }}>DÀNH CHO CƯ DÂN</Label><Icon name="shield" color="#BCE0D7" /></Row>
        <View style={s.lockers} accessibilityLabel="Minh họa hai tủ bưu kiện L01 và L02">
          {['L01', 'L02'].map((id) => <View key={id} style={s.locker}><Label style={s.lockerLabel}>{id}</Label><View style={s.grid}>{[0, 1, 2, 3, 4, 5].map((n) => <View key={n} style={[s.door, n === 3 && { backgroundColor: '#A6DCC8' }]}><View style={s.handle} /></View>)}</View></View>)}
        </View>
        <Label tone="hero" style={{ color: c.surface }}>Hàng đến an tâm.{ '\n' }Nhận thật dễ dàng.</Label>
        <Label style={{ color: '#C3DFDA' }}>Một nơi cho mọi bưu kiện của bạn.</Label>
      </View>
      {mode === 'demo' ? <Card>
        <Label tone="title">Chào mừng về nhà</Label>
        <Label tone="muted">Trải nghiệm tài khoản cư dân mẫu tại {resident.building}. Không cần mật khẩu thật.</Label>
        <View style={{ gap: 8 }}><Label style={{ fontWeight: '600' }}>Mã căn hộ demo</Label><TextInput accessibilityLabel="Mã căn hộ demo" value={room} onChangeText={(value) => { setRoom(value); setError(''); }} autoCapitalize="characters" autoCorrect={false} maxLength={20} returnKeyType="go" onSubmitEditing={enter} style={s.input} placeholder="A-1208" placeholderTextColor={c.muted} /></View>
        {!!error && <Label style={{ color: c.danger }} accessibilityLiveRegion="polite">{error}</Label>}
        <Button title="Đăng nhập demo" icon="arrow" onPress={enter} />
      </Card> : <Card>
        <Label tone="title">Đăng nhập cư dân</Label>
        <Label tone="muted">Dùng tài khoản backend của bạn. Chỉ gửi thông tin đến máy chủ HTTPS đã cấu hình.</Label>
        {!!origin && <Label selectable tone="muted">{origin}</Label>}
        <Label>Tên đăng nhập</Label><TextInput accessibilityLabel="Tên đăng nhập Live" value={username} onChangeText={setUsername} editable={!live.busy} autoCapitalize="none" autoCorrect={false} autoComplete="username" maxLength={64} style={s.input} />
        <Label>Mật khẩu</Label><TextInput accessibilityLabel="Mật khẩu Live" value={password} onChangeText={setPassword} editable={!live.busy} secureTextEntry autoCapitalize="none" autoCorrect={false} autoComplete="current-password" maxLength={128} returnKeyType="go" onSubmitEditing={enterLive} style={s.input} />
        {!!(configError || live.error) && <Label style={{ color: c.danger }} accessibilityLiveRegion="polite">{configError || live.error}</Label>}
        <Button title={live.busy ? 'Đang xác thực…' : 'Đăng nhập Live Mode'} icon="shield" disabled={live.busy || !!configError || !username.trim() || !password} onPress={enterLive} />
        {live.error.startsWith('Không thể xóa phiên') && <Button title="Thử xóa phiên đã lưu" secondary onPress={() => { void logout(); }} />}
      </Card>}
      {mode === 'demo' ? <><DemoBanner /><Label tone="muted" style={{ textAlign: 'center', fontSize: 12 }}>Thông tin và mã nhận hàng trong Demo Mode đều là dữ liệu mô phỏng.</Label></> : <Label tone="muted">Live Mode kết nối tài khoản, bưu kiện và TOTP riêng của cư dân. Nhận hàng bằng mã phòng và TOTP tại kiosk.</Label>}
    </Screen>
  </KeyboardAvoidingView>;
}

const s = StyleSheet.create({
  hero: { backgroundColor: c.navy, padding: 24, borderRadius: 28, gap: 16, overflow: 'hidden' },
  lockers: { flexDirection: 'row', justifyContent: 'center', gap: 12, paddingVertical: 12 },
  locker: { width: 104, backgroundColor: '#2A5D5D', padding: 8, borderRadius: 12, gap: 8, borderWidth: 1, borderColor: '#628E85' },
  lockerLabel: { textAlign: 'center', color: '#C3DFDA', fontSize: 11, fontWeight: '800', letterSpacing: 2 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 4 },
  door: { width: 40, height: 33, borderRadius: 3, backgroundColor: '#447C72', justifyContent: 'center', alignItems: 'flex-end', padding: 4 },
  handle: { width: 2, height: 9, backgroundColor: '#153F3F', borderRadius: 1 },
  input: { minHeight: 54, borderWidth: 1, borderColor: c.border, backgroundColor: c.background, color: c.ink, paddingHorizontal: 16, borderRadius: 14, fontSize: 16 },
});
