import { useSyncExternalStore } from 'react';

import { emptyResidentData } from '@/auth/resident-data';
import { useSession } from '@/state/session-context';

const noSubscription = () => () => {};
const emptySnapshot = () => emptyResidentData;
export function useResidentData() {
  const { residentData } = useSession();
  const state = useSyncExternalStore(residentData?.subscribe ?? noSubscription, residentData?.getSnapshot ?? emptySnapshot, emptySnapshot);
  return { ...state, controller: residentData };
}
