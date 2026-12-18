import { fetch } from 'expo/fetch';
import * as SecureStore from 'expo-secure-store';
import { randomUUID } from 'expo-crypto';
import { createContext, useContext, useEffect, useState, useSyncExternalStore, type PropsWithChildren } from 'react';
import { AppState } from 'react-native';

import { backendOrigin, createBackendClient, type Transport } from '@/auth/backend-client';
import { createLiveSession } from '@/auth/live-session';
import { createTokenStore } from '@/auth/token-store';
import { createTotpEnrollment } from '@/auth/totp-enrollment';
import { createResidentData } from '@/auth/resident-data';
import { enrollmentStore } from '@/security/provisioned-secret-store';

const tokenKey = 'smart-parcel.auth.v1.session';
const options = { keychainService: 'smart-parcel.auth.v1', keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY };
function configure() {
  try {
    const origin = backendOrigin(process.env.EXPO_PUBLIC_BACKEND_URL);
    const store = createTokenStore({
      available: () => SecureStore.isAvailableAsync(),
      read: () => SecureStore.getItemAsync(tokenKey, options),
      write: (value) => SecureStore.setItemAsync(tokenKey, value, options),
      remove: () => SecureStore.deleteItemAsync(tokenKey, options),
    });
    const transport: Transport = (url, init) => fetch(url, init);
    const client = createBackendClient(origin, transport);
    return { origin, controller: createLiveSession(client, store, Date.now,
      (session, profile, invalidate) => createTotpEnrollment(client, enrollmentStore, session, profile, randomUUID, invalidate),
      (session, profile, invalidate) => createResidentData(client, session, profile, randomUUID, invalidate)), error: '' };
  } catch (error) { return { origin: '', controller: null, error: (error as Error).message }; }
}

function useSessionStore() {
  const [mode, setMode] = useState<'demo' | 'live'>('demo');
  const [config] = useState(configure);
  const controller = config.controller;
  const [empty] = useState({ busy: false, profile: null, error: '' });
  const live = useSyncExternalStore(controller?.subscribe ?? (() => () => {}), controller?.getSnapshot ?? (() => empty), () => empty);
  const residentData = mode === 'live' && live.profile ? controller?.getResidentData() ?? null : null;

  useEffect(() => {
    if (!residentData) return;
    let pollTimer: ReturnType<typeof setInterval> | undefined;
    const stop = () => { if (pollTimer !== undefined) clearInterval(pollTimer); pollTimer = undefined; };
    const change = (active: boolean) => {
      stop(); residentData.setActive(active);
      if (active) {
        void residentData.poll();
        pollTimer = setInterval(() => { void residentData.poll(); }, 5000);
      }
    };
    change(AppState.currentState === 'active' || AppState.currentState === null);
    const subscription = AppState.addEventListener('change', (state) => change(state === 'active'));
    return () => { stop(); residentData.setActive(false); subscription.remove(); };
  }, [residentData]);

  useEffect(() => {
    if (mode !== 'live' || !controller) return;
    void controller.restore();
    const timer = setInterval(() => { void controller.expireIfNeeded(); }, 1000);
    const listener = AppState.addEventListener('change', (state) => {
      if (state === 'active') void controller.expireIfNeeded().then(() => controller.refresh());
    });
    return () => { clearInterval(timer); listener.remove(); };
  }, [mode, controller]);

  return { mode, origin: config.origin, live, configError: config.error,
    residentData,
    credential: mode === 'live' && live.profile ? controller?.getCredential() ?? null : null,
    setMode(next: 'demo' | 'live') {
      // Mode selection exists only on the login screen, never during a Live session.
      if (live.busy || live.profile) return;
      setMode(next);
    },
    login: (username: string, password: string) => mode === 'live' ? controller?.login(username, password) : undefined,
    logout: () => controller?.logout(),
    refresh: () => mode === 'live' ? controller?.refresh() : undefined,
  };
}
const SessionContext = createContext<ReturnType<typeof useSessionStore> | null>(null);
export function SessionProvider({ children }: PropsWithChildren) {
  return <SessionContext.Provider value={useSessionStore()}>{children}</SessionContext.Provider>;
}
export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error('useSession requires SessionProvider');
  return value;
}
