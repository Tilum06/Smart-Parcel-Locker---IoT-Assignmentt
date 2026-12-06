import { router } from 'expo-router';
import { Pressable, View } from 'react-native';

import { Icon } from '@/components/resident/icon';
import { Button, Card, Label, Row, Screen, styles } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { formatDate } from '@/logic/parcels';
import { useDemo } from '@/state/demo-context';

export default function NotificationsScreen() {
  const { notifications, markRead } = useDemo();
  const unread = notifications.filter((item) => !item.read).length;
  return <Screen title="Thông báo" subtitle={`${unread} THÔNG BÁO CHƯA ĐỌC`}>
    <Button title={unread ? 'Đánh dấu tất cả đã đọc' : 'Tất cả thông báo đã được đọc'} secondary disabled={!unread} onPress={() => markRead()} />
    {notifications.map((item) => <Pressable key={item.id} accessibilityRole="button" accessibilityLabel={`${item.read ? 'Đã đọc' : 'Chưa đọc'}, ${item.title}`} onPress={() => { markRead(item.id); if (item.parcelId) router.push({ pathname: '/parcel/[id]', params: { id: item.parcelId } }); }} style={({ pressed }) => pressed && styles.pressed}>
      <Card style={{ borderColor: item.read ? c.border : '#AAD6C9', backgroundColor: item.read ? c.surface : '#F0F8F4' }}><Row style={{ alignItems: 'flex-start' }}><View style={styles.iconTile}><Icon name={item.id.startsWith('pickup') || item.id === 'N3' ? 'check' : 'bell'} /></View><View style={{ flex: 1, gap: 8 }}><Row style={{ alignItems: 'flex-start' }}><Label style={{ flex: 1, fontWeight: '700' }}>{item.title}</Label>{!item.read && <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: c.primary, marginTop: 7 }} />}</Row><Label tone="muted">{item.body}</Label><Label tone="muted" style={{ fontSize: 12 }}>{formatDate(item.createdAt)} · Thông báo mẫu</Label></View></Row></Card>
    </Pressable>)}
    <Label tone="muted" style={{ fontSize: 12, textAlign: 'center' }}>Thông báo trong ứng dụng là dữ liệu demo.{ '\n' }Chưa đăng ký thông báo đẩy trên thiết bị.</Label>
  </Screen>;
}
