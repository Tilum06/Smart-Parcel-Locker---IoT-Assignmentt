import { DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { palette } from '@/constants/resident-theme';
import { DemoProvider, useDemo } from '@/state/demo-context';
import { SessionProvider, useSession } from '@/state/session-context';

function ResidentNavigator() {
  const demo = useDemo();
  const { mode, live } = useSession();
  const signedIn = mode === 'demo' ? demo.signedIn : !!live.profile;
  return <ThemeProvider value={{ ...DefaultTheme, colors: { ...DefaultTheme.colors, background: palette.background, primary: palette.primary } }}>
    <StatusBar style="dark" />
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: palette.background } }}>
      <Stack.Protected guard={!signedIn}><Stack.Screen name="login" /></Stack.Protected>
      <Stack.Protected guard={signedIn}>
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="settings" />
      </Stack.Protected>
      <Stack.Protected guard={signedIn && mode === 'demo'}>
        <Stack.Screen name="parcel/[id]" />
        <Stack.Screen name="pickup/[id]" />
      </Stack.Protected>
      <Stack.Protected guard={signedIn && mode === 'live'}>
        <Stack.Screen name="totp" />
      </Stack.Protected>
    </Stack>
  </ThemeProvider>;
}

export default function RootLayout() {
  return <SessionProvider><DemoProvider><ResidentNavigator /></DemoProvider></SessionProvider>;
}
