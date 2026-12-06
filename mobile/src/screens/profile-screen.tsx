import { router } from 'expo-router';
import { Pressable, View } from 'react-native';

import { Icon } from '@/components/resident/icon';
import { Button, Card, Label, Row, Screen, styles } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { resident } from '@/data/demo';
import { useDemo } from '@/state/demo-context';

export default function ProfileScreen() {
  const { signOut } = useDemo();
  return <Screen title="Cá nhân" subtitle="TÀI KHOẢN CƯ DÂN MẪU">
    <Card style={{ alignItems: 'center', paddingVertical: 28 }}><View style={{ width: 80, height: 80, borderRadius: 28, backgroundColor: c.primarySoft, alignItems: 'center', justifyContent: 'center' }}><Label style={{ color: c.primary, fontSize: 28, lineHeight: 36, fontWeight: '800' }}>MA</Label></View><Label tone="title">{resident.name}</Label><Label tone="muted">Cư dân · {resident.building}</Label><View style={{ backgroundColor: c.primarySoft, paddingHorizontal: 16, paddingVertical: 8, borderRadius: 10 }}><Label style={{ color: c.primary, fontWeight: '700' }}>Căn hộ {resident.room}</Label></View></Card>
    <Card><Label tone="title">Thông tin cư dân</Label><Row style={{ justifyContent: 'space-between' }}><Label tone="muted">Mã căn hộ</Label><Label style={{ fontWeight: '600' }}>{resident.room}</Label></Row><View style={styles.divider} /><Row style={{ justifyContent: 'space-between' }}><Label tone="muted">Số điện thoại mẫu</Label><Label>{resident.phone}</Label></Row><View style={styles.divider} /><Row style={{ justifyContent: 'space-between' }}><Label tone="muted">Quyền sử dụng</Label><Label>Cư dân demo</Label></Row></Card>
    <Pressable accessibilityRole="button" onPress={() => router.push('/settings')} style={({ pressed }) => pressed && styles.pressed}><Card><Row><Icon name="settings" /><Label style={{ flex: 1, fontWeight: '600' }}>Cài đặt ứng dụng</Label><Icon name="chevron" size={18} /></Row></Card></Pressable>
    <Card><Row><Icon name="shield" /><Label style={{ fontWeight: '700', flex: 1 }}>Demo Mode đang bật</Label></Row><Label tone="muted">Thông tin tài khoản là dữ liệu mẫu. Phiên bản này chưa xác thực cư dân hay kết nối tủ thật.</Label></Card>
    <Button title="Đăng xuất demo" icon="logout" secondary onPress={signOut} />
    <Label tone="muted" style={{ textAlign: 'center', fontSize: 12 }}>Smart Parcel · Phiên bản 1.0.0{ '\n' }Phase 1 — Giao diện cư dân</Label>
  </Screen>;
}
