import { DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { palette } from '@/constants/resident-theme';
import { SessionProvider, useSession } from '@/state/session-context';

function ResidentNavigator() {
  const { live } = useSession();
  const signedIn = !!live.profile;
  return <ThemeProvider value={{ ...DefaultTheme, colors: { ...DefaultTheme.colors, background: palette.background, primary: palette.primary } }}>
    <StatusBar style="dark" />
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: palette.background } }}>
      <Stack.Protected guard={!signedIn}><Stack.Screen name="login" /></Stack.Protected>
      <Stack.Protected guard={signedIn}>
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="settings" />
        <Stack.Screen name="parcel/[id]" />
        <Stack.Screen name="pickup/[id]" />
      </Stack.Protected>
      <Stack.Protected guard={signedIn}>
        <Stack.Screen name="totp" />
      </Stack.Protected>
      <Stack.Protected guard={false}><Stack.Screen name="filming" /></Stack.Protected>
    </Stack>
  </ThemeProvider>;
}

export default function RootLayout() {
  return <SessionProvider><ResidentNavigator /></SessionProvider>;
}
