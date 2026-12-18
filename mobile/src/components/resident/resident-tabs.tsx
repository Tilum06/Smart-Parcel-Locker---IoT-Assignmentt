import { Tabs } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Icon, type IconName } from '@/components/resident/icon';
import { palette as c } from '@/constants/resident-theme';
import { useDemo } from '@/state/demo-context';
import { useSession } from '@/state/session-context';
import { useResidentData } from '@/hooks/use-resident-data';

function icon(name: IconName) {
  return function TabIcon({ focused }: { focused: boolean }) { return <Icon name={name} color={focused ? c.primary : c.muted} size={24} />; };
}

export default function ResidentTabs() {
  const { notifications } = useDemo();
  const { mode } = useSession();
  const data = useResidentData();
  const unread = mode === 'demo' ? notifications.filter((item) => !item.read).length : data.notifications.filter((item) => !item.read).length;
  const insets = useSafeAreaInsets();

  return <Tabs screenOptions={{ headerShown: false, tabBarActiveTintColor: c.primary, tabBarInactiveTintColor: c.muted, tabBarLabelStyle: { fontSize: 10, fontWeight: '600' }, tabBarStyle: { backgroundColor: c.surface, borderTopColor: c.border, height: 68 + insets.bottom, paddingTop: 8, paddingBottom: Math.max(insets.bottom, 8) }, tabBarHideOnKeyboard: true }}>
    <Tabs.Screen name="index" options={{ title: 'Trang chủ', tabBarIcon: icon('home') }} />
    <Tabs.Screen name="parcels" options={{ title: 'Bưu kiện', tabBarIcon: icon('parcel') }} />
    <Tabs.Screen name="notifications" options={{ title: 'Thông báo', tabBarIcon: icon('bell'), tabBarBadge: unread || undefined, tabBarBadgeStyle: { backgroundColor: c.primary, color: c.surface } }} />
    <Tabs.Screen name="history" options={{ title: 'Lịch sử', tabBarIcon: icon('history') }} />
    <Tabs.Screen name="profile" options={{ title: 'Cá nhân', tabBarIcon: icon('person') }} />
  </Tabs>;
}

