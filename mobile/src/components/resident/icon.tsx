import { SymbolView } from 'expo-symbols';

import { palette } from '@/constants/resident-theme';

const names = {
  home: { ios: 'house', android: 'home', web: 'home' },
  parcel: { ios: 'shippingbox', android: 'package_2', web: 'package_2' },
  bell: { ios: 'bell', android: 'notifications', web: 'notifications' },
  history: { ios: 'clock.arrow.circlepath', android: 'history', web: 'history' },
  person: { ios: 'person.crop.circle', android: 'account_circle', web: 'account_circle' },
  arrow: { ios: 'arrow.right', android: 'arrow_forward', web: 'arrow_forward' },
  back: { ios: 'chevron.left', android: 'arrow_back', web: 'arrow_back' },
  chevron: { ios: 'chevron.right', android: 'chevron_right', web: 'chevron_right' },
  pin: { ios: 'mappin.and.ellipse', android: 'location_on', web: 'location_on' },
  check: { ios: 'checkmark.circle.fill', android: 'check_circle', web: 'check_circle' },
  shield: { ios: 'shield.lefthalf.filled', android: 'shield', web: 'shield' },
  key: { ios: 'key', android: 'key', web: 'key' },
  settings: { ios: 'gearshape', android: 'settings', web: 'settings' },
  logout: { ios: 'rectangle.portrait.and.arrow.right', android: 'logout', web: 'logout' },
  refresh: { ios: 'arrow.clockwise', android: 'refresh', web: 'refresh' },
  info: { ios: 'info.circle', android: 'info', web: 'info' },
} as const;

export type IconName = keyof typeof names;
export function Icon({ name, size = 24, color = palette.primary }: { name: IconName; size?: number; color?: string }) {
  return <SymbolView name={names[name]} size={size} tintColor={color} />;
}
