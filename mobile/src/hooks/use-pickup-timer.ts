import { useEffect, useMemo, useState } from 'react';
import { AppState } from 'react-native';

import { generateTotp, getTotpTiming, TOTP_PERIOD_SECONDS } from '@/security/totp';

export function usePickupTimer(secret: string) {
  const [nowMs, setNowMs] = useState(Date.now);
  const timing = getTotpTiming(nowMs);
  const code = useMemo(
    () => generateTotp(secret, timing.step * TOTP_PERIOD_SECONDS * 1000),
    [secret, timing.step],
  );

  useEffect(() => {
    // Always sample the device clock; never decrement an elapsed-time counter.
    const update = () => setNowMs(Date.now());
    update();
    let timer: ReturnType<typeof setInterval> | undefined;
    const stop = () => { if (timer !== undefined) clearInterval(timer); timer = undefined; };
    const start = () => { stop(); update(); timer = setInterval(update, 100); };
    if (AppState.currentState === 'active' || AppState.currentState === null) start();
    const listener = AppState.addEventListener('change', (state) => {
      if (state === 'active') start();
      else stop();
    });
    return () => { stop(); listener.remove(); };
  }, []);

  return { ...timing, code };
}
