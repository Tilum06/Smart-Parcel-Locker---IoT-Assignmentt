import { router } from 'expo-router';
import { Pressable, View } from 'react-native';

import { palette as c } from '@/constants/resident-theme';
import { parcelReference, assignedLocker, parcelStatusLabels, pickupCompleted, type ParcelTransaction, type ResidentParcel } from '@/logic/resident-parcels';

import { Icon } from './icon';
import { Card, Label, Row, styles } from './ui';

export const parcelDate = (seconds: number) => new Date(seconds * 1000).toLocaleString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
export function liveParcelLabel(parcel: ResidentParcel, transactions: ParcelTransaction[]) {
  return parcel.status === 'COMPLETED' && !pickupCompleted(parcel, transactions) ? 'Đang đồng bộ lịch sử' : parcelStatusLabels[parcel.status];
}
export function LiveParcelCard({ parcel, transactions }: { parcel: ResidentParcel; transactions: ParcelTransaction[] }) {
  const locker = assignedLocker(transactions, parcel.id);
  return <Pressable accessibilityRole="button" accessibilityLabel={`Bưu kiện ${parcel.id}, ${locker ?? 'chưa rõ tủ'}, ${liveParcelLabel(parcel, transactions)}`} onPress={() => router.push({ pathname: '/parcel/[id]', params: { id: parcel.id } })} style={({ pressed }) => pressed && styles.pressed}>
    <Card><Row><View style={styles.iconTile}><Icon name="parcel" /></View><View style={{ flex: 1 }}><Label style={{ fontWeight: '700' }}>Bưu kiện · Cỡ {parcel.requested_size}</Label><Label tone="muted" style={{ fontSize: 12 }}>#{parcelReference(parcel.id)}</Label></View><Icon name="chevron" size={18} /></Row>
      <Row style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><Label>{locker ? `Tủ ${locker}` : 'Đang cập nhật vị trí tủ'}</Label><Label style={{ color: parcel.status === 'EXCEPTION' ? c.danger : c.primary, fontWeight: '700', fontSize: 12 }}>{liveParcelLabel(parcel, transactions)}</Label></Row>
      <Label tone="muted">Tạo lúc {parcelDate(parcel.created_at)}</Label>
    </Card>
  </Pressable>;
}
