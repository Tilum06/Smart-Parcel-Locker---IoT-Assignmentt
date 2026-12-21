import { useState } from 'react';
import { Pressable, TextInput, View } from 'react-native';

import { ParcelCard } from '@/components/resident/parcel-card';
import { EmptyState, Label, Row, Screen, styles } from '@/components/resident/ui';
import { palette as c } from '@/constants/resident-theme';
import { useDemo } from '@/state/demo-context';

export default function ParcelsScreen() {
  const { parcels } = useDemo();
  const [locker, setLocker] = useState('Tất cả');
  const [query, setQuery] = useState('');
  const pending = parcels.filter((item) => !item.collectedAt);
  const filtered = pending.filter((item) => (locker === 'Tất cả' || item.lockerId === locker) && `${item.carrier} ${item.id} ${item.tracking} ${item.description}`.toLocaleLowerCase('vi').includes(query.trim().toLocaleLowerCase('vi')));

  return <Screen title="Bưu kiện của bạn" subtitle={`${pending.length} BƯU KIỆN CHỜ NHẬN`}>
    <TextInput accessibilityLabel="Tìm bưu kiện" value={query} onChangeText={setQuery} placeholder="Tìm mã đơn, đơn vị vận chuyển…" placeholderTextColor={c.muted} style={{ borderWidth: 1, borderColor: c.border, backgroundColor: c.surface, color: c.ink, minHeight: 52, borderRadius: 14, paddingHorizontal: 16, fontSize: 14 }} />
    <Row style={{ flexWrap: 'wrap' }}>{['Tất cả', 'L01', 'L02'].map((id) => <Pressable key={id} accessibilityRole="button" accessibilityState={{ selected: locker === id }} onPress={() => setLocker(id)} style={[{ minHeight: 46, paddingHorizontal: 20, borderRadius: 24, justifyContent: 'center', backgroundColor: locker === id ? c.primary : c.surface, borderWidth: 1, borderColor: locker === id ? c.primary : c.border }]}><Label style={{ color: locker === id ? c.surface : c.muted, fontWeight: '600' }}>{id === 'Tất cả' ? id : `Tủ ${id}`}</Label></Pressable>)}</Row>
    <View style={{ gap: 16 }}>{filtered.map((parcel) => <ParcelCard key={parcel.id} parcel={parcel} />)}</View>
    {!filtered.length && <EmptyState title={pending.length ? 'Không tìm thấy bưu kiện' : 'Bạn đã nhận hết hàng'} body={pending.length ? 'Thử từ khóa khác hoặc chọn tất cả tủ.' : 'Bưu kiện đã nhận được lưu trong mục Lịch sử.'} />}
    <View style={styles.divider} /><Label tone="muted" style={{ textAlign: 'center', fontSize: 12 }}>Chỉ hiển thị bưu kiện của căn hộ A-1208 trong demo.</Label>
  </Screen>;
}
