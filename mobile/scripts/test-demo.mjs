import assert from 'node:assert/strict';
import { test } from 'node:test';

import { createDemoData } from '../src/data/demo.ts';
import { collectDemoParcel } from '../src/logic/parcels.ts';

test('demo includes pending and collected parcels for exactly L01 and L02', () => {
  const { parcels, notifications } = createDemoData(1_800_000_000_000);
  assert.deepEqual([...new Set(parcels.map((parcel) => parcel.lockerId))].sort(), ['L01', 'L02']);
  assert.equal(parcels.filter((parcel) => !parcel.collectedAt).length, 2);
  assert.equal(parcels.filter((parcel) => parcel.collectedAt).length, 2);
  assert.ok(notifications.every((item) => parcels.some((parcel) => parcel.id === item.parcelId)));
});

test('collection changes only the selected parcel without mutation or repeated pickup', () => {
  const { parcels } = createDemoData();
  const now = '2026-12-06T09:00:00.000Z';
  const collected = collectDemoParcel(parcels, 'P2401', now);
  assert.equal(parcels[0].collectedAt, undefined);
  assert.equal(collected[0].collectedAt, now);
  assert.equal(collected[1], parcels[1]);
  assert.equal(collected.filter((parcel) => !parcel.collectedAt).length, 1);
  assert.equal(collectDemoParcel(collected, 'P2401', '2026-12-07T09:00:00.000Z')[0].collectedAt, now);
  assert.deepEqual(collectDemoParcel(parcels, 'missing'), parcels);
});
