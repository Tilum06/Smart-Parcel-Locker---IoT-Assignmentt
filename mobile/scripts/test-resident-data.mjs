import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { createBackendClient } from '../src/auth/backend-client.ts';
import { createResidentData } from '../src/auth/resident-data.ts';
import { createLiveSession } from '../src/auth/live-session.ts';
import { createTokenStore } from '../src/auth/token-store.ts';
import { assignedLocker, pickupCompleted } from '../src/logic/resident-parcels.ts';
import { createDemoData } from '../src/data/demo.ts';
import { collectDemoParcel } from '../src/logic/parcels.ts';

const id = (number) => `00000000-0000-4000-8000-${String(number).padStart(12, '0')}`;
const parcelId = id(1); const kioskId = id(9); const kioskCode = 'mock-kiosk-one-time-code';
function fixture(noticePreferences) {
  let now = 1_800_000_000_000;
  const origin = 'https://resident-mvp.example.test';
  const session = { origin, token: 'mock_resident_mvp_token_not_real_001', expiresAt: now + 3_600_000 };
  const resident = { id: 1, username: 'mock-resident', room_code: '001', phone: 'mock-phone' };
  const profile = { resident, room: { id: 1, room_code: '001' }, totp: { state: 'NOT_ENROLLED', algorithm: 'SHA1', digits: 6,
    period_seconds: 30, window_steps: 0, server_time: now / 1000, credential_id: null, pending_expires_at: null, activated_at: null, revoked_at: null } };
  let parcels = [{ id: parcelId, resident_id: 1, requested_size: 'S', status: 'STORED', created_at: now / 1000 - 100 }];
  let transactions = [{ id: id(2), parcel_id: parcelId, locker_id: 'L01', kind: 'DEPOSIT', status: 'COMPLETED', active: 0, confirmed: 1, created_at: now / 1000 - 100, closed_at: now / 1000 - 60 }];
  const calls = []; const records = new Map();
  const faults = { offline: false, expired: false, beforePickup: false, losePickup: false, loseConfirm: false, invalidCode: false, hook: null, confirmBody: null };
  let invalidated = 0;
  const transport = async (url, init) => {
    const path = new URL(url).pathname.replace('/api/v1', '');
    const input = init.body ? JSON.parse(init.body) : null;
    const call = { path, input, headers: init.headers, url, redirect: init.redirect, credentials: init.credentials };
    calls.push(call);
    if (faults.hook) await faults.hook(call);
    if (faults.offline) throw new Error('mock offline; never expose sensitive transport detail');
    let result; let status = 200;
    if (faults.expired) { status = 401; result = { detail: 'invalid_or_expired_token' }; }
    else if (path === '/auth/login') result = { access_token: session.token, token_type: 'bearer', expires_in: 3600 };
    else if (path === '/auth/logout') result = { status: 'logged_out' };
    else if (path === '/me/totp') result = profile.totp;
    else if (path === '/me/totp/pickup-intent') result = { parcel_id: input.parcel_id, expires_at: now / 1000 + 120, server_time: now / 1000 };
    else if (path === '/residents') result = [resident];
    else if (path === '/rooms') result = [profile.room];
    else if (path === '/parcels') result = parcels;
    else if (path === '/transactions') result = transactions;
    else if (path.startsWith('/pickups/')) {
      const requestId = init.headers['X-Request-ID']; assert.match(requestId, /^[0-9a-f-]{36}$/);
      const previous = records.get(requestId);
      if (previous) {
        assert.deepEqual({ path, input }, previous.payload); result = previous.result;
      } else if (path.endsWith('/confirm')) {
        const tx = transactions.find((item) => item.kind === 'PICKUP');
        if (!tx) { status = 409; result = { detail: 'invalid_state_transition' }; }
        else { tx.confirmed = 1; result = faults.confirmBody ?? { parcel_id: parcelId, transaction_id: tx.id, status: 'PICKUP_PENDING' }; }
      } else {
        if (faults.beforePickup) { faults.beforePickup = false; throw new Error('mock disconnected before commit'); }
        if (input.session_id !== kioskId || input.code !== kioskCode || faults.invalidCode) { status = 403; result = { detail: 'invalid_kiosk_code' }; }
        else if (parcels[0]?.status !== 'STORED') { status = 409; result = { detail: 'invalid_state_transition' }; }
        else {
          parcels[0].status = 'PICKUP_PENDING';
          transactions.push({ id: id(3), parcel_id: parcelId, locker_id: 'L01', kind: 'PICKUP', status: 'PENDING', active: 1, confirmed: 0, created_at: now / 1000, closed_at: null });
          result = { parcel_id: parcelId, transaction_id: id(3), locker_id: 'L01', status: 'PICKUP_PENDING' };
        }
      }
      if (status === 200) records.set(requestId, { payload: { path, input }, result });
      if (faults.losePickup && !path.endsWith('/confirm')) { faults.losePickup = false; throw new Error('mock lost pickup response'); }
      if (faults.loseConfirm && path.endsWith('/confirm')) { faults.loseConfirm = false; throw new Error('mock lost confirmation response'); }
    } else throw new Error(`Unexpected API: ${path}`);
    return { status, url, redirected: false, json: async () => structuredClone(result) };
  };
  const client = createBackendClient(origin, transport, () => now);
  const controller = createResidentData(client, session, profile, randomUUID, () => { invalidated++; controller.stop(); }, () => now, noticePreferences);
  const activate = async () => { controller.setActive(true); await controller.poll(); return controller; };
  return { controller, client, profile, session, calls, faults, records, activate,
    parcels: () => parcels, transactions: () => transactions, invalidated: () => invalidated,
    setData(p, t) { parcels = structuredClone(p); transactions = structuredClone(t); }, advance(ms) { now += ms; },
    async kioskStartsPickup() {
      parcels[0].status = 'PICKUP_PENDING';
      transactions.push({ id: id(3), parcel_id: parcelId, locker_id: 'L01', kind: 'PICKUP', status: 'PENDING', active: 1, confirmed: 0, created_at: now / 1000, closed_at: null });
      await controller.refresh();
    },
    deviceCompletes() { parcels[0].status = 'COMPLETED'; const tx = transactions.find((item) => item.kind === 'PICKUP'); tx.status = 'COMPLETED'; tx.active = 0; tx.closed_at = now / 1000; },
  };
}

test('loads only authenticated parcels and derives actual L01/L02 assignments from transactions', async () => {
  const f = fixture(); await f.activate();
  assert.equal(f.controller.getSnapshot().loaded, true);
  assert.equal(assignedLocker(f.controller.getSnapshot().transactions, parcelId), 'L01');
  assert.deepEqual(f.calls.map((call) => call.path), ['/parcels', '/transactions']);
  assert.ok(f.calls.every((call) => call.headers.Authorization === `Bearer ${f.session.token}` && call.redirect === 'error' && call.credentials === 'omit'));
  assert.ok(f.calls.every((call) => !call.url.includes('resident_id')));
  const next = { ...f.parcels()[0], id: id(4) };
  const tx = { ...f.transactions()[0], id: id(5), parcel_id: id(4), locker_id: 'L02' };
  f.setData([...f.parcels(), next], [...f.transactions(), tx]); await f.controller.poll();
  assert.equal(assignedLocker(f.controller.getSnapshot().transactions, id(4)), 'L02');
});

test('empty state is a successful empty fetch, not an authentication or network failure', async () => {
  const f = fixture(); f.setData([], []); await f.activate();
  assert.equal(f.controller.getSnapshot().loaded, true); assert.deepEqual(f.controller.getSnapshot().parcels, []);
  assert.equal(f.controller.getSnapshot().error, '');
});

test('cancelled deposit history loads alongside a stored parcel without a network error or false arrival', async () => {
  const f = fixture();
  const cancelled = { ...f.parcels()[0], status: 'CANCELLED' };
  const cancelledTx = { ...f.transactions()[0], status: 'CANCELLED', active: 0, confirmed: 0, closed_at: null };
  const stored = { ...f.parcels()[0], id: id(4) };
  const storedTx = { ...f.transactions()[0], id: id(5), parcel_id: stored.id, locker_id: 'L02' };
  f.setData([cancelled, stored], [cancelledTx, storedTx]);
  await f.activate();
  const state = f.controller.getSnapshot();
  assert.equal(state.loaded, true);
  assert.equal(state.error, '');
  assert.equal(state.parcels.length, 2);
  assert.equal(state.transactions[0].status, 'CANCELLED');
  assert.equal(pickupCompleted(state.parcels[0], state.transactions), false);
  assert.deepEqual(state.notifications.map((notice) => notice.parcelId), [stored.id]);
  f.setData([cancelled], [{ ...cancelledTx, active: 1 }]);
  await f.controller.refresh();
  assert.ok(f.controller.getSnapshot().error);
});

test('network errors preserve the last good snapshot and support explicit refresh', async () => {
  const f = fixture(); await f.activate(); f.faults.offline = true;
  await f.controller.refresh();
  assert.equal(f.controller.getSnapshot().parcels.length, 1); assert.ok(f.controller.getSnapshot().error);
  assert.ok(!f.controller.getSnapshot().error.includes('sensitive'));
  f.faults.offline = false; await f.controller.refresh(); assert.equal(f.controller.getSnapshot().error, '');
});

test('foreign-owner and malformed responses fail closed instead of appearing as owned parcels', async () => {
  for (const patch of [{ resident_id: 2 }, { status: 'FAKE_COMPLETED' }, { created_at: 'invalid' }]) {
    const f = fixture(); f.setData([{ ...f.parcels()[0], ...patch }], f.transactions()); await f.activate();
    assert.equal(f.controller.getSnapshot().loaded, false); assert.equal(f.controller.getSnapshot().parcels.length, 0);
    assert.ok(f.controller.getSnapshot().error);
  }
  const f = fixture(); f.setData(f.parcels(), [{ ...f.transactions()[0], parcel_id: id(999) }]); await f.activate();
  assert.equal(f.controller.getSnapshot().transactions.length, 0);
  assert.equal(assignedLocker(f.controller.getSnapshot().transactions, parcelId), null);
});

test('announces stored arrivals once, preserves read state and detects CREATED → STORED', async () => {
  const f = fixture(); await f.activate(); const c = f.controller;
  assert.equal(c.getSnapshot().notifications.length, 1); c.markRead(); await c.poll();
  assert.equal(c.getSnapshot().notifications.length, 1); assert.equal(c.getSnapshot().notifications[0].read, true);
  const next = { ...f.parcels()[0], id: id(4), status: 'CREATED' };
  const tx = { ...f.transactions()[0], id: id(5), parcel_id: id(4), locker_id: 'L02', status: 'PENDING', active: 1, confirmed: 0 };
  f.setData([...f.parcels(), next], [...f.transactions(), tx]); await c.poll();
  assert.equal(c.getSnapshot().notifications.length, 1);
  next.status = 'STORED'; tx.status = 'COMPLETED'; tx.active = 0; tx.confirmed = 1;
  f.setData([f.parcels()[0], next], [f.transactions()[0], tx]); await c.poll();
  assert.equal(c.getSnapshot().notifications.length, 2);
  assert.equal(c.getSnapshot().notifications[0].lockerId, 'L02');
  c.markRead(c.getSnapshot().notifications[0].id); await c.poll();
  assert.equal(c.getSnapshot().notifications.filter((notice) => !notice.read).length, 0);
});

test('polling does not run before activation or in background, and refreshes after resume', async () => {
  const f = fixture(); await f.controller.poll(); await f.controller.refresh(); assert.equal(f.calls.length, 0);
  await f.activate(); const count = f.calls.length;
  f.controller.setActive(false); await f.controller.poll(); await f.controller.refresh(); assert.equal(f.calls.length, count);
  f.controller.setActive(true); await f.controller.poll(); assert.equal(f.calls.length, count + 2);
});

test('overlapping polls and manual refresh share one in-flight read', async () => {
  const f = fixture(); let release; let started;
  const gate = new Promise((resolve) => { release = resolve; }); const ready = new Promise((resolve) => { started = resolve; });
  f.faults.hook = async (call) => { if (call.path === '/parcels') { started(); await gate; } };
  f.controller.setActive(true); const first = f.controller.poll(); await ready;
  const second = f.controller.poll(); const manual = f.controller.refresh(); release(); await Promise.all([first, second, manual]);
  assert.equal(f.calls.filter((call) => call.path === '/parcels').length, 1);
});

test('an in-flight read cannot publish after backgrounding or logout', async () => {
  for (const stop of ['background', 'logout']) {
    const f = fixture(); let release; let started;
    const gate = new Promise((resolve) => { release = resolve; }); const ready = new Promise((resolve) => { started = resolve; });
    f.faults.hook = async (call) => { if (call.path === '/parcels') { started(); await gate; } };
    f.controller.setActive(true); const work = f.controller.poll(); await ready;
    if (stop === 'background') f.controller.setActive(false); else f.controller.stop();
    release(); await work; assert.equal(f.controller.getSnapshot().loaded, false);
    assert.equal(f.controller.getSnapshot().notifications.length, 0);
  }
});

test('401 and local token expiry clear private data instead of falling back to Demo', async () => {
  for (const expiry of ['server', 'local']) {
    const f = fixture(); await f.activate();
    if (expiry === 'server') f.faults.expired = true; else f.advance(3_600_000);
    await f.controller.refresh(); assert.equal(f.invalidated(), 1);
    assert.equal(f.controller.getSnapshot().parcels.length, 0); assert.equal(f.controller.getSnapshot().notifications.length, 0);
  }
});

test('Resident app has no API or controller operation that can start a remote unlock', async () => {
  const f = fixture(); await f.activate();
  assert.equal(f.client.requestPickup, undefined);
  assert.equal(f.controller.requestPickup, undefined);
  assert.equal(f.controller.retryPickup, undefined);
  assert.equal(f.controller.getSnapshot().parcels[0].status, 'STORED');
  assert.equal(f.calls.filter((call) => call.path.startsWith('/pickups/')).length, 0);
});

test('kiosk-created pickup is observed through polling, without a resident unlock request', async () => {
  const f = fixture(); await f.activate(); await f.kioskStartsPickup();
  assert.equal(f.controller.getSnapshot().parcels[0].status, 'PICKUP_PENDING');
  assert.equal(f.calls.filter((call) => call.path.startsWith('/pickups/')).length, 0);
});

test('wrong parcel or exception cannot be confirmed from the app', async () => {
  const f = fixture(); await f.activate();
  await f.controller.confirmPickup(id(999));
  f.setData([{ ...f.parcels()[0], status: 'EXCEPTION' }], f.transactions());
  await f.controller.confirmPickup(parcelId);
  assert.equal(f.calls.filter((call) => call.path.startsWith('/pickups/')).length, 0);
});

test('offline confirmation preserves pickup pending and never fabricates device success', async () => {
  const f = fixture(); await f.activate(); await f.kioskStartsPickup();
  f.faults.offline = true; await f.controller.confirmPickup(parcelId);
  assert.equal(f.controller.getSnapshot().parcels[0].status, 'PICKUP_PENDING');
  assert.ok(f.controller.getSnapshot().error);
  assert.equal(f.calls.filter((call) => call.path.endsWith('/confirm')).length, 0);
});

test('uncertain confirmation before commit retries the same UUID', async () => {
  const f = fixture(); await f.activate(); await f.kioskStartsPickup();
  let first = true;
  f.faults.hook = (call) => { if (call.path.endsWith('/confirm') && first) { first = false; throw new Error('mock disconnected before commit'); } };
  await f.controller.confirmPickup(parcelId); await f.controller.confirmPickup(parcelId);
  const calls = f.calls.filter((call) => call.path.endsWith('/confirm'));
  assert.equal(calls.length, 2);
  assert.equal(calls[0].headers['X-Request-ID'], calls[1].headers['X-Request-ID']);
});

test('confirmation never fabricates completion; device-verified backend data is required for history', async () => {
  const f = fixture(); await f.activate(); await f.kioskStartsPickup();
  // Even an optimistic/misleading POST body must not become the parcel state.
  f.faults.confirmBody = { status: 'COMPLETED' }; await f.controller.confirmPickup(parcelId);
  let snapshot = f.controller.getSnapshot();
  assert.equal(snapshot.parcels[0].status, 'PICKUP_PENDING');
  assert.equal(pickupCompleted(snapshot.parcels[0], snapshot.transactions), false);
  assert.match(snapshot.actionMessage, /chờ tủ/);
  f.deviceCompletes(); await f.controller.poll(); snapshot = f.controller.getSnapshot();
  assert.equal(pickupCompleted(snapshot.parcels[0], snapshot.transactions), true);
});

test('history rejects partial snapshots and exceptions even if one source claims completion', async () => {
  const f = fixture(); await f.activate(); await f.kioskStartsPickup();
  f.parcels()[0].status = 'COMPLETED'; await f.controller.refresh();
  assert.equal(pickupCompleted(f.controller.getSnapshot().parcels[0], f.controller.getSnapshot().transactions), false);
  f.parcels()[0].status = 'EXCEPTION'; f.transactions().find((tx) => tx.kind === 'PICKUP').status = 'EXCEPTION';
  await f.controller.refresh(); assert.equal(pickupCompleted(f.controller.getSnapshot().parcels[0], f.controller.getSnapshot().transactions), false);
});

test('lost confirmation can be retried without duplicating a confirmed action', async () => {
  const f = fixture(); await f.activate(); await f.kioskStartsPickup();
  f.faults.loseConfirm = true; await f.controller.confirmPickup(parcelId); await f.controller.confirmPickup(parcelId);
  assert.equal(f.calls.filter((call) => call.path.endsWith('/confirm')).length, 1);
  assert.equal(f.controller.getSnapshot().parcels[0].status, 'PICKUP_PENDING');
});

test('confirmation before a PICKUP transaction is rejected without any backend mutation', async () => {
  const f = fixture(); await f.activate(); await f.controller.confirmPickup(parcelId);
  assert.equal(f.calls.filter((call) => call.path.endsWith('/confirm')).length, 0); assert.ok(f.controller.getSnapshot().error);
});

test('Live auth owns data lifetime; logout/account switching clears notices and pending retries', async () => {
  const f = fixture(); let raw = null;
  const store = createTokenStore({ available: async () => true, read: async () => raw,
    write: async (value) => { raw = value; }, remove: async () => { raw = null; } });
  const auth = createLiveSession(f.client, store, () => 1_800_000_000_000, undefined,
    (session, profile, invalidate) => createResidentData(f.client, session, profile, randomUUID, invalidate, () => 1_800_000_000_000));
  assert.equal(auth.getResidentData(), null); await auth.login('mock-resident', 'mock-password-not-real');
  const data = auth.getResidentData(); data.setActive(true); await data.poll(); assert.equal(data.getSnapshot().notifications.length, 1);
  await auth.logout(); assert.equal(auth.getResidentData(), null); assert.equal(data.getSnapshot().parcels.length, 0);
  assert.equal(data.getSnapshot().notifications.length, 0); assert.equal(raw, null);
  await auth.login('mock-resident', 'mock-password-not-real'); assert.notEqual(auth.getResidentData(), data);
  assert.equal(auth.getResidentData().getSnapshot().notifications.length, 0);
  const count = f.calls.length; await data.poll(); assert.equal(f.calls.length, count);
});

test('consumer routes use real data and lifecycle-controlled polling', () => {
  const f = fixture(); const demo = createDemoData();
  assert.ok(collectDemoParcel(demo.parcels, demo.parcels[0].id, '2026-12-18T12:00:00Z')[0].collectedAt);
  assert.equal(f.calls.length, 0);
  const read = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');
  assert.match(read('app/parcel/[id].tsx'), /LiveParcelScreen/);
  assert.doesNotMatch(read('app/_layout.tsx'), /DemoProvider|useDemo/);
  assert.doesNotMatch(read('screens/login-screen.tsx'), /Demo Mode|Live Mode|setMode/);
  assert.match(read('state/session-context.tsx'), /subscription.remove\(\)/);
  assert.match(read('state/session-context.tsx'), /setInterval\(.*residentData.poll\(\).*5000\)/);
  for (const path of ['auth/resident-data.ts', 'logic/resident-parcels.ts', 'screens/live-parcel-screen.tsx']) {
    assert.doesNotMatch(read(path), /from ['"].*(?:data\/demo|demo-totp)/);
    assert.doesNotMatch(read(path), /console\.(?:log|error|warn)\(/);
  }
});


test('consumer selection and read notices survive login while history requires device evidence', async () => {
  let saved = [];
  const notices = { read: async () => [...saved], write: async (ids) => { saved = [...ids]; } };
  const first = fixture(notices); await first.activate();
  assert.equal(first.controller.getSnapshot().notifications.length, 1);
  first.controller.markRead();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(saved.length, 1);
  first.controller.stop();
  const next = fixture(notices); await next.activate();
  assert.equal(next.controller.getSnapshot().notifications[0].read, true);
  await next.controller.selectPickup(parcelId);
  assert.equal(next.controller.getSnapshot().pickupIntent.parcel_id, parcelId);
  assert.equal(next.calls.filter((call) => call.path === '/me/totp/pickup-intent').length, 1);
  assert.equal(next.parcels()[0].status, 'STORED');
  await next.kioskStartsPickup();
  await next.controller.confirmPickup(parcelId);
  assert.equal(pickupCompleted(next.parcels()[0], next.transactions()), false);
  next.deviceCompletes(); await next.controller.refresh();
  assert.equal(pickupCompleted(next.parcels()[0], next.transactions()), true);
});
