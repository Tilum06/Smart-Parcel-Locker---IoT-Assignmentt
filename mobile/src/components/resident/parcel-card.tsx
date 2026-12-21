import { router } from 'expo-router';
import { Pressable, View } from 'react-native';

import { palette as c } from '@/constants/resident-theme';
import { lockers, type Parcel } from '@/data/demo';
import { formatDate } from '@/logic/parcels';

import { Icon } from './icon';
import { Card, Label, Row, StatusPill, styles } from './ui';

export function ParcelCard({ parcel }: { parcel: Parcel }) {
  return <Pressable accessibilityRole="button" accessibilityLabel={`${parcel.carrier}, ${parcel.description}, tủ ${parcel.lockerId}, ${parcel.collectedAt ? 'đã nhận' : 'chờ nhận'}`} onPress={() => router.push({ pathname: '/parcel/[id]', params: { id: parcel.id } })} style={({ pressed }) => pressed && styles.pressed}>
    <Card>
      <Row><View style={styles.iconTile}><Icon name="parcel" /></View><View style={{ flex: 1 }}><Label style={{ fontWeight: '700' }}>{parcel.carrier}</Label><Label tone="muted">{parcel.id} · {formatDate(parcel.collectedAt ?? parcel.arrivedAt)}</Label></View><Icon name="chevron" size={18} color={c.muted} /></Row>
      <Label tone="title" style={{ fontSize: 17 }}>{parcel.description}</Label>
      <Row style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}><Row style={{ gap: 6 }}><Icon name="pin" size={17} /><Label tone="muted">{lockers[parcel.lockerId].name} · Ngăn {parcel.compartment}</Label></Row><StatusPill collected={!!parcel.collectedAt} /></Row>
    </Card>
  </Pressable>;
}
