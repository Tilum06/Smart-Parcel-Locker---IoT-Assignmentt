import type { Parcel } from '@/data/demo';

export function collectDemoParcel(parcels: Parcel[], id: string, now = new Date().toISOString()) {
  return parcels.map((parcel) => parcel.id === id && !parcel.collectedAt ? { ...parcel, collectedAt: now } : parcel);
}

export function formatDate(value: string) {
  return new Date(value).toLocaleString('vi-VN', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
}
