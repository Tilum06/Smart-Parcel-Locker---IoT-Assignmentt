import { useState } from 'react';
import { KeyboardAvoidingView, Platform, StyleSheet, TextInput, View } from 'react-native';

import { Icon } from '@/components/resident/icon';
import { Button, Card, Label, Row, Screen } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { useSession } from '@/state/session-context';

export default function LoginScreen() {
  const { login, logout, live, configError } = useSession();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  function enter() {
    if (live.busy || !username.trim() || !password || configError) return;
    const enteredPassword = password;
    setPassword('');
    void login(username.trim(), enteredPassword);
  }
  return <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <Screen title="Smart Parcel" subtitle="TỦ HÀNG THÔNG MINH">
      <View style={s.hero}>
        <Row style={{ justifyContent: 'space-between', width: '100%' }}><Label tone="eyebrow" style={{ color: '#BCE0D7' }}>DÀNH CHO CƯ DÂN</Label><Icon name="shield" color="#BCE0D7" /></Row>
        <View style={s.lockers} accessibilityLabel="Tủ bưu kiện thông minh">
          {['L01', 'L02'].map((id) => <View key={id} style={s.locker}><Label style={s.lockerLabel}>{id}</Label><View style={s.grid}>{[0, 1, 2, 3, 4, 5].map((n) => <View key={n} style={[s.door, n === 3 && { backgroundColor: '#A6DCC8' }]}><View style={s.handle} /></View>)}</View></View>)}
        </View>
        <Label tone="hero" style={{ color: c.surface }}>Hàng đến an tâm.{'\n'}Nhận thật dễ dàng.</Label>
        <Label style={{ color: '#C3DFDA' }}>Theo dõi bưu kiện và nhận hàng bằng mã bảo mật.</Label>
      </View>
      <Card>
        <Label tone="title">Chào mừng bạn</Label>
        <Label tone="muted">Đăng nhập bằng tài khoản cư dân được ban quản lý cung cấp.</Label>
        <Label>Tên đăng nhập</Label><TextInput accessibilityLabel="Tên đăng nhập" placeholder="Nhập tên đăng nhập" placeholderTextColor={c.muted} value={username} onChangeText={setUsername} editable={!live.busy} autoCapitalize="none" autoCorrect={false} autoComplete="username" maxLength={80} style={s.input} />
        <Label>Mật khẩu</Label><TextInput accessibilityLabel="Mật khẩu" placeholder="Nhập mật khẩu" placeholderTextColor={c.muted} value={password} onChangeText={setPassword} editable={!live.busy} secureTextEntry autoCapitalize="none" autoCorrect={false} autoComplete="current-password" maxLength={128} returnKeyType="go" onSubmitEditing={enter} style={s.input} />
        {!!(configError || live.error) && <Label style={{ color: c.danger }} accessibilityLiveRegion="polite">{configError || live.error}</Label>}
        <Button title={live.busy ? 'Đang đăng nhập…' : 'Đăng nhập'} icon="arrow" disabled={live.busy || !!configError || !username.trim() || !password} onPress={enter} />
        {live.error.includes('xóa phiên') && <Button title="Thử đăng xuất lại" secondary onPress={() => { void logout(); }} />}
      </Card>
      <Label tone="muted" style={{ textAlign: 'center', fontSize: 12 }}>Quên mật khẩu hoặc chưa có tài khoản? Vui lòng liên hệ ban quản lý.</Label>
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
