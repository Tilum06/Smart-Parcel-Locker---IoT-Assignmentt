import type { ComponentType } from 'react';

import LiveScreen from '@/screens/live-screen';
import LiveParcelScreen from '@/screens/live-parcel-screen';
import { useSession } from '@/state/session-context';

export function modeScreen(DemoScreen: ComponentType, page: 'home' | 'parcels' | 'notifications' | 'history' | 'profile' | 'settings') {
  return function ModeScreen() {
    const { mode } = useSession();
    return mode === 'demo' ? <DemoScreen /> : <LiveScreen page={page} />;
  };
}

export function parcelModeScreen(DemoScreen: ComponentType, pickup = false) {
  return function ParcelModeScreen() {
    const { mode } = useSession();
    return mode === 'demo' ? <DemoScreen /> : <LiveParcelScreen pickup={pickup} />;
  };
}
