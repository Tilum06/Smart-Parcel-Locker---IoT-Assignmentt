import { router } from 'expo-router';
import type { PropsWithChildren } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View, type StyleProp, type TextProps, type TextStyle, type ViewStyle } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { palette as c, space } from '@/constants/resident-theme';
import { useSession } from '@/state/session-context';

import { Icon, type IconName } from './icon';

export function Label({ children, tone = 'body', style, ...props }: TextProps & { tone?: 'body' | 'muted' | 'title' | 'hero' | 'eyebrow'; style?: StyleProp<TextStyle> }) {
  return <Text {...props} style={[styles.text, styles[tone], style]}>{children}</Text>;
}

export function Card({ children, style }: PropsWithChildren<{ style?: StyleProp<ViewStyle> }>) {
  return <View style={[styles.card, style]}>{children}</View>;
}

export function Row({ children, style }: PropsWithChildren<{ style?: StyleProp<ViewStyle> }>) {
  return <View style={[styles.row, style]}>{children}</View>;
}

export function Button({ title, onPress, secondary = false, disabled = false, icon }: { title: string; onPress: () => void; secondary?: boolean; disabled?: boolean; icon?: IconName }) {
  return <Pressable accessibilityRole="button" accessibilityState={{ disabled }} onPress={onPress} disabled={disabled} style={({ pressed }) => [styles.button, secondary && styles.secondary, disabled && styles.disabled, pressed && styles.pressed]}>
    <Text style={[styles.buttonText, secondary && { color: c.primary }]}>{title}</Text>
    {icon && <Icon name={icon} color={secondary ? c.primary : c.surface} size={20} />}
  </Pressable>;
}

export function DemoBanner({ compact = false }: { compact?: boolean }) {
  return <View style={styles.demo}>
    <Row style={{ gap: 6 }}><View style={styles.demoDot} /><Label style={styles.demoTitle}>DEMO MODE · DỮ LIỆU MẪU</Label></Row>
    {!compact && <Label style={styles.demoBody}>Chỉ mô phỏng trải nghiệm. Không kết nối hoặc mở tủ thật.</Label>}
  </View>;
}

export function Screen({ children, title, subtitle, back = false, action, onRefresh, refreshing = false }: PropsWithChildren<{ title: string; subtitle?: string; back?: boolean; action?: React.ReactNode; onRefresh?: () => void; refreshing?: boolean }>) {
  const { mode } = useSession();
  return <SafeAreaView edges={['top', 'left', 'right']} style={styles.safe}>
    <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" refreshControl={onRefresh ? <RefreshControl refreshing={refreshing} onRefresh={onRefresh} colors={[c.primary]} tintColor={c.primary} /> : undefined}>
      <Row style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <View style={{ flex: 1, gap: 6 }}>
          {back && <Pressable accessibilityRole="button" accessibilityLabel="Quay lại" onPress={() => router.canGoBack() ? router.back() : router.replace('/parcels')} style={styles.back}><Icon name="back" /></Pressable>}
          {subtitle && <Label tone="eyebrow">{subtitle}</Label>}
          <Label tone="hero" style={{ fontSize: 28 }}>{title}</Label>
        </View>
        {action}
      </Row>
      {mode === 'demo' ? <DemoBanner compact /> : <View style={[styles.demo, { backgroundColor: c.primarySoft }]}><Label style={{ color: c.primary, fontSize: 11, fontWeight: '800' }}>LIVE MODE · TÀI KHOẢN BACKEND</Label><Label tone="muted" style={{ fontSize: 12 }}>Trạng thái nhận hàng do backend xác nhận</Label></View>}
      {children}
    </ScrollView>
  </SafeAreaView>;
}

export function Section({ title, action, onPress }: { title: string; action?: string; onPress?: () => void }) {
  return <Row style={{ justifyContent: 'space-between' }}><Label tone="title">{title}</Label>{action && <Pressable accessibilityRole="button" onPress={onPress} style={{ paddingVertical: 12, paddingLeft: 12 }}><Label style={{ color: c.primary, fontWeight: '700' }}>{action}</Label></Pressable>}</Row>;
}

export function StatusPill({ collected = false }: { collected?: boolean }) {
  return <View style={[styles.pill, { backgroundColor: collected ? c.primarySoft : c.amberSoft }]}><Label style={{ fontSize: 12, fontWeight: '700', color: collected ? c.primary : c.amber }}>{collected ? 'Đã nhận' : 'Chờ nhận'}</Label></View>;
}

export function EmptyState({ title, body, icon = 'parcel' }: { title: string; body: string; icon?: IconName }) {
  return <Card style={{ alignItems: 'center', paddingVertical: 36, gap: 12 }}><View style={styles.iconTile}><Icon name={icon} size={32} /></View><Label tone="title" style={{ textAlign: 'center' }}>{title}</Label><Label tone="muted" style={{ textAlign: 'center' }}>{body}</Label></Card>;
}

export const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: c.background },
  content: { width: '100%', maxWidth: 600, alignSelf: 'center', padding: space.xl, paddingBottom: 40, gap: 20 },
  text: { fontSize: 15, lineHeight: 23, color: c.ink },
  body: {}, muted: { color: c.muted, fontSize: 14, lineHeight: 22 },
  title: { fontSize: 19, fontWeight: '700', lineHeight: 27 },
  hero: { fontSize: 34, fontWeight: '800', lineHeight: 42, letterSpacing: -0.8 },
  eyebrow: { fontSize: 11, fontWeight: '700', letterSpacing: 1.5, lineHeight: 18, color: c.muted },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  card: { backgroundColor: c.surface, borderRadius: 22, padding: 20, borderWidth: 1, borderColor: c.border, gap: 16 },
  button: { minHeight: 54, paddingHorizontal: 20, paddingVertical: 14, borderRadius: 16, backgroundColor: c.primary, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 10 },
  secondary: { backgroundColor: c.primarySoft },
  buttonText: { color: c.surface, fontWeight: '700', fontSize: 15, textAlign: 'center', flexShrink: 1 },
  disabled: { opacity: 0.45 }, pressed: { opacity: 0.7 },
  demo: { paddingHorizontal: 14, paddingVertical: 11, backgroundColor: c.amberSoft, borderRadius: 12, gap: 4 },
  demoDot: { width: 6, height: 6, borderRadius: 3, backgroundColor: c.amber },
  demoTitle: { fontSize: 10, fontWeight: '800', letterSpacing: 1, color: c.amber, lineHeight: 17 },
  demoBody: { fontSize: 12, lineHeight: 19, color: c.amber },
  back: { width: 48, minHeight: 48, justifyContent: 'center', marginLeft: -8 },
  pill: { alignSelf: 'flex-start', paddingHorizontal: 10, paddingVertical: 4, borderRadius: 8 },
  iconTile: { width: 48, height: 48, borderRadius: 16, backgroundColor: c.primarySoft, alignItems: 'center', justifyContent: 'center' },
  divider: { height: 1, backgroundColor: c.border },
});
