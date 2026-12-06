import { DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { palette } from '@/constants/resident-theme';
import { DemoProvider, useDemo } from '@/state/demo-context';

function ResidentNavigator() {
  const { signedIn } = useDemo();
  return <ThemeProvider value={{ ...DefaultTheme, colors: { ...DefaultTheme.colors, background: palette.background, primary: palette.primary } }}>
    <StatusBar style="dark" />
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: palette.background } }}>
      <Stack.Protected guard={!signedIn}><Stack.Screen name="login" /></Stack.Protected>
      <Stack.Protected guard={signedIn}>
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="parcel/[id]" />
        <Stack.Screen name="pickup/[id]" />
        <Stack.Screen name="settings" />
      </Stack.Protected>
    </Stack>
  </ThemeProvider>;
}

export default function RootLayout() {
  return <DemoProvider><ResidentNavigator /></DemoProvider>;
}
