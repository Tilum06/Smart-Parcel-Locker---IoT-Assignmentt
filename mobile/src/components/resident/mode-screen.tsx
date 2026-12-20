import type { ComponentType } from 'react';

import LiveScreen from '@/screens/live-screen';
import LiveParcelScreen from '@/screens/live-parcel-screen';

export function modeScreen(_DemoScreen: ComponentType, page: 'home' | 'parcels' | 'notifications' | 'history' | 'profile' | 'settings') {
  return function ModeScreen() {
    return <LiveScreen page={page} />;
  };
}

export function parcelModeScreen(_DemoScreen: ComponentType, pickup = false) {
  return function ParcelModeScreen() {
    return <LiveParcelScreen pickup={pickup} />;
  };
}
