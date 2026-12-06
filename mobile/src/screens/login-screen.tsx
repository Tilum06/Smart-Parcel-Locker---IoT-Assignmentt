import { useState } from 'react';
import { KeyboardAvoidingView, Platform, StyleSheet, TextInput, View } from 'react-native';

import { Icon } from '@/components/resident/icon';
import { Button, Card, DemoBanner, Label, Row, Screen } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { resident } from '@/data/demo';
import { useDemo } from '@/state/demo-context';

export default function LoginScreen() {
  const { signIn } = useDemo();
  const [room, setRoom] = useState(resident.room);
  const [error, setError] = useState('');
  function enter() {
    if (room.trim().toUpperCase() !== resident.room) { setError('Bản demo sử dụng căn hộ A-1208. Vui lòng nhập lại mã này.'); return; }
    signIn();
  }

  return <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <Screen title="Smart Parcel" subtitle="TỦ HÀNG THÔNG MINH">
      <View style={s.hero}>
        <Row style={{ justifyContent: 'space-between', width: '100%' }}><Label tone="eyebrow" style={{ color: '#BCE0D7' }}>DÀNH CHO CƯ DÂN</Label><Icon name="shield" color="#BCE0D7" /></Row>
        <View style={s.lockers} accessibilityLabel="Minh họa hai tủ bưu kiện L01 và L02">
          {['L01', 'L02'].map((id) => <View key={id} style={s.locker}><Label style={s.lockerLabel}>{id}</Label><View style={s.grid}>{[0, 1, 2, 3, 4, 5].map((n) => <View key={n} style={[s.door, n === 3 && { backgroundColor: '#A6DCC8' }]}><View style={s.handle} /></View>)}</View></View>)}
        </View>
        <Label tone="hero" style={{ color: c.surface }}>Hàng đến an tâm.{ '\n' }Nhận thật dễ dàng.</Label>
        <Label style={{ color: '#C3DFDA' }}>Một nơi cho mọi bưu kiện của bạn.</Label>
      </View>
      <Card>
        <Label tone="title">Chào mừng về nhà</Label>
        <Label tone="muted">Trải nghiệm tài khoản cư dân mẫu tại {resident.building}. Không cần mật khẩu thật.</Label>
        <View style={{ gap: 8 }}><Label style={{ fontWeight: '600' }}>Mã căn hộ demo</Label><TextInput accessibilityLabel="Mã căn hộ demo" value={room} onChangeText={(value) => { setRoom(value); setError(''); }} autoCapitalize="characters" autoCorrect={false} maxLength={20} returnKeyType="go" onSubmitEditing={enter} style={s.input} placeholder="A-1208" placeholderTextColor={c.muted} /></View>
        {!!error && <Label style={{ color: c.danger }} accessibilityLiveRegion="polite">{error}</Label>}
        <Button title="Đăng nhập demo" icon="arrow" onPress={enter} />
      </Card>
      <DemoBanner />
      <Label tone="muted" style={{ textAlign: 'center', fontSize: 12 }}>Phase 1 · Giao diện cư dân{ '\n' }Thông tin và mã nhận hàng đều là dữ liệu mô phỏng.</Label>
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
