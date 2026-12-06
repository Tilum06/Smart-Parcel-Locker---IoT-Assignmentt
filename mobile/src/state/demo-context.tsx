import { createContext, useContext, useState, type PropsWithChildren } from 'react';

import { createDemoData } from '@/data/demo';
import { collectDemoParcel } from '@/logic/parcels';

function useDemoStore() {
  const [signedIn, setSignedIn] = useState(false);
  const [data, setData] = useState(createDemoData);
  const [reminders, setReminders] = useState(true);

  function collect(id: string) {
    setData((current) => {
      const parcel = current.parcels.find((item) => item.id === id);
      if (!parcel || parcel.collectedAt) return current;
      const now = new Date().toISOString();
      return {
        parcels: collectDemoParcel(current.parcels, id, now),
        notifications: [{ id: `pickup-${id}`, title: 'Đã nhận hàng · mô phỏng', body: `Bưu kiện ${id} tại tủ ${parcel.lockerId} đã được cập nhật trong demo.`, createdAt: now, parcelId: id, read: false }, ...current.notifications],
      };
    });
  }

  function markRead(id?: string) {
    setData((current) => ({ ...current, notifications: current.notifications.map((item) => !id || item.id === id ? { ...item, read: true } : item) }));
  }

  function reset() {
    setData(createDemoData());
    setReminders(true);
  }

  function signOut() { reset(); setSignedIn(false); }

  return { ...data, signedIn, signIn: () => setSignedIn(true), signOut, collect, markRead, reset, reminders, setReminders };
}

const DemoContext = createContext<ReturnType<typeof useDemoStore> | null>(null);

export function DemoProvider({ children }: PropsWithChildren) {
  return <DemoContext.Provider value={useDemoStore()}>{children}</DemoContext.Provider>;
}

export function useDemo() {
  const value = useContext(DemoContext);
  if (!value) throw new Error('useDemo requires DemoProvider');
  return value;
}
