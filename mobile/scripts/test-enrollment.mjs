import assert from 'node:assert/strict';
import { createHmac, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { createBackendClient } from '../src/auth/backend-client.ts';
import { createTotpEnrollment } from '../src/auth/totp-enrollment.ts';
import { createLiveSession } from '../src/auth/live-session.ts';
import { createTokenStore } from '../src/auth/token-store.ts';
import { createEnrollmentStore } from '../src/security/enrollment-store.ts';
import { decodeBase32, getTotpTiming } from '../src/security/totp.ts';

// Public RFC fixture, returned only by this mocked backend. Never used by the application.
const testSecret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ';
const origin = 'https://enrollment.example.test';
const password = 'mock-reauthentication-only';
const credentialId = '00000000-0000-4000-8000-000000000001';
function referenceCode(secret, at) {
  const counter = Buffer.alloc(8); counter.writeBigUInt64BE(BigInt(Math.floor(at / 30_000)));
  const digest = createHmac('sha1', decodeBase32(secret)).update(counter).digest();
  return String((digest.readUInt32BE(digest.at(-1) & 15) & 0x7fffffff) % 1_000_000).padStart(6, '0');
}

function fixture() {
  let at = 1_800_000_000_000;
  let deviceOffset = 0;
  const session = { origin, token: 'mock_session_bearer_never_real_001', expiresAt: at + 3_600_000 };
  const resident = { id: 7, username: 'mock-resident', room_code: '001', phone: 'mock-phone' };
  let server = { state: 'NOT_ENROLLED', credential_id: null, pending_expires_at: null, activated_at: null, revoked_at: null };
  let setupToken = null;
  const values = new Map(); const records = new Map(); const calls = [];
  const faults = { read: false, write: false, remove: false, available: true, secretWrite: false, journalWrite: false, lost: '', invalidOtp: false, forbidden: false, expiredSession: false, hook: null };
  const native = {
    isAvailable: async () => faults.available,
    async read(key) { if (faults.read) throw new Error('mock native read failure'); return values.get(key) ?? null; },
    async write(key, value) {
      if (faults.write || faults.secretWrite && key.startsWith('smart-parcel.totp.v1.')
        || faults.journalWrite && key.includes('.journal.')) throw new Error('mock native write failure');
      values.set(key, value);
    },
    async remove(key) { if (faults.remove) throw new Error('mock native delete failure'); values.delete(key); },
  };
  const store = createEnrollmentStore(native);
  function status() {
    const state = server.state === 'PENDING' && at / 1000 >= server.pending_expires_at ? 'EXPIRED' : server.state;
    return { ...server, state, algorithm: 'SHA1', digits: 6, period_seconds: 30, window_steps: 0, server_time: Math.floor(at / 1000) };
  }
  const client = createBackendClient(origin, async (url, init) => {
    const path = new URL(url).pathname.replace('/api/v1', '');
    const data = init.body ? JSON.parse(init.body) : null;
    const call = { url, path, data, headers: init.headers, redirect: init.redirect, credentials: init.credentials };
    calls.push(call);
    if (faults.hook) await faults.hook(call);
    let httpStatus = 200; let result;
    const error = (code, http = 403) => { httpStatus = http; return { detail: code }; };
    const bearer = init.headers.Authorization;
    if (faults.expiredSession && path !== '/auth/login') result = error('invalid_or_expired_token', 401);
    else if (path === '/auth/login') result = { access_token: session.token, token_type: 'bearer', expires_in: 3600 };
    else if (path === '/auth/logout') result = { status: 'logged_out' };
    else if (path === '/residents') result = [resident];
    else if (path === '/rooms') result = [{ id: 2, room_code: '001' }];
    else if (path === '/me/totp') result = status();
    else {
      const id = init.headers['X-Request-ID'];
      assert.match(id, /^[0-9a-f-]{36}$/);
      assert.ok(!Object.hasOwn(data, 'account_id'));
      const old = records.get(id);
      if (old && (old.path !== path || JSON.stringify(old.data) !== JSON.stringify(data))) result = error('request_id_payload_conflict', 409);
      else if (old && old.bearer !== bearer) result = error('invalid_setup_session');
      else if (old) { result = old.result; httpStatus = old.httpStatus; }
      else {
        if (faults.forbidden) result = error('rate_limited', 429);
        else if (path === '/me/totp/enrollments') {
          if (data.password !== password) result = error('reauthentication_failed');
          else if (status().state === 'ACTIVE') result = error('totp_already_active', 409);
          else if (status().state === 'PENDING') result = error('totp_enrollment_pending', 409);
          else {
            setupToken = bearer; httpStatus = 201;
            server = { state: 'PENDING', credential_id: credentialId, pending_expires_at: at / 1000 + 600, activated_at: null, revoked_at: null };
            result = { ...status(), source: 'backend', secret: testSecret, expires_at: server.pending_expires_at };
          }
        } else if (path.endsWith('/activate')) {
          if (status().state === 'EXPIRED') result = error('enrollment_expired', 410);
          else if (bearer !== setupToken) result = error('invalid_setup_session');
          else if (faults.invalidOtp || data.totp !== referenceCode(testSecret, at)) result = error('totp_verification_failed');
          else { server = { ...server, state: 'ACTIVE', pending_expires_at: null, activated_at: at / 1000 };
            result = { ...status(), pickup_available_from: (Math.floor(at / 30_000) + 1) * 30 }; }
        } else if (path.endsWith('/revoke')) {
          if (data.password !== password) result = error('reauthentication_failed');
          else if (server.state !== 'PENDING') result = error('totp_verification_failed');
          else { server = { ...server, state: 'REVOKED', revoked_at: at / 1000 }; result = status(); }
        } else throw new Error(`Unexpected API ${path}`);
        if (httpStatus !== 429) records.set(id, { path, data, bearer, result, httpStatus });
      }
    }
    if (faults.lost === path) { faults.lost = ''; throw new Error('mock lost response'); }
    return { status: httpStatus, url, redirected: false, json: async () => result };
  }, () => at + deviceOffset);
  let invalidated = false;
  function controller(otherSession = session, otherResident = resident, otherClient = client) {
    const value = createTotpEnrollment(otherClient, store, otherSession,
      { resident: otherResident, room: { id: 2, room_code: '001' }, totp: status() }, randomUUID,
      () => { invalidated = true; value.stop(); }, () => at + deviceOffset);
    return value;
  }
  const owner = { origin, residentId: resident.id, username: resident.username };
  return { client, store, native, session, resident, owner, values, calls, records, faults, controller, status,
    get at() { return at; }, advance(ms) { at += ms; }, offset(ms) { deviceOffset = ms; },
    invalidated: () => invalidated,
    setServer(next) { server = { ...server, ...next }; },
  };
}
async function enroll(f, controller = f.controller()) {
  await controller.initialize(); await controller.enroll(password);
  assert.equal(controller.getSnapshot().status.state, 'PENDING');
  assert.equal(controller.getSnapshot().canActivate, true);
  return controller;
}

test('enrolls backend-owned secret, persists it, activates using the same bearer and consumes the step', async () => {
  const f = fixture(); const c = await enroll(f);
  assert.equal(await f.store.loadSecret(f.owner, credentialId), testSecret);
  assert.equal(c.code(), null); // PENDING never displays production OTP.
  await c.activate();
  assert.equal(c.getSnapshot().status.state, 'ACTIVE');
  assert.equal(c.getSnapshot().localReady, true); assert.equal(c.code(), null);
  f.advance(29_999); assert.equal(c.code(), null);
  f.advance(1); assert.equal(c.code(), referenceCode(testSecret, f.at));
  assert.equal(c.code().length, 6);
  assert.deepEqual(f.calls.find((x) => x.path.endsWith('/activate')).data, { totp: referenceCode(testSecret, f.at - 30_000) });
  assert.ok(f.calls.filter((x) => x.data).every((x) => x.headers.Authorization === `Bearer ${f.session.token}`));
  assert.ok(!JSON.stringify(c.getSnapshot()).includes(testSecret));
  const persisted = [...f.values.values()].join('');
  assert.ok(!persisted.includes(password)); assert.ok(!persisted.includes(f.session.token));
  assert.ok(!persisted.includes('"totp"'));
});

test('wrong password is redacted, stays NOT_ENROLLED and a corrected password gets a fresh request ID', async () => {
  const f = fixture(); const c = f.controller(); await c.initialize();
  await c.enroll('wrong-mock-password');
  assert.equal(c.getSnapshot().status.state, 'NOT_ENROLLED');
  assert.match(c.getSnapshot().error, /Mật khẩu xác nhận không đúng/);
  assert.equal(f.invalidated(), false);
  await c.enroll(password); assert.equal(c.getSnapshot().canActivate, true);
  const calls = f.calls.filter((x) => x.path === '/me/totp/enrollments');
  assert.notEqual(calls[0].headers['X-Request-ID'], calls[1].headers['X-Request-ID']);
});

test('expired PENDING is never activated and permits a replacement enrollment', async () => {
  const f = fixture(); const c = await enroll(f); f.advance(600_000);
  await c.activate();
  assert.equal(c.getSnapshot().status.state, 'EXPIRED'); assert.equal(c.getSnapshot().canActivate, false);
  assert.equal(c.code(), null); assert.equal(f.calls.filter((x) => x.path.endsWith('/activate')).length, 0);
  await c.enroll(password); assert.equal(c.getSnapshot().status.state, 'PENDING');
});

test('incorrect OTP keeps PENDING, reports clock guidance and a fresh attempt uses a fresh ID', async () => {
  const f = fixture(); const c = await enroll(f); f.faults.invalidOtp = true;
  await c.activate(); assert.equal(c.getSnapshot().status.state, 'PENDING');
  assert.match(c.getSnapshot().error, /ngày giờ/); assert.equal(f.invalidated(), false);
  f.faults.invalidOtp = false; f.advance(30_000); await c.activate();
  const attempts = f.calls.filter((x) => x.path.endsWith('/activate'));
  assert.notEqual(attempts[0].headers['X-Request-ID'], attempts[1].headers['X-Request-ID']);
  assert.equal(c.getSnapshot().status.state, 'ACTIVE');
});

test('current-step-only backend rejects a device with the wrong clock', async () => {
  const f = fixture(); const c = await enroll(f); f.offset(30_000);
  await c.activate(); assert.equal(c.getSnapshot().status.state, 'PENDING'); assert.equal(c.code(), null);
  f.offset(0); await c.activate(); assert.equal(c.getSnapshot().status.state, 'ACTIVE');
});

test('lost enrollment response recovers the same secret with the same ID after simulated restart', async () => {
  const f = fixture(); const c = f.controller(); f.faults.lost = '/me/totp/enrollments';
  await c.enroll(password); assert.equal(f.status().state, 'PENDING'); assert.equal(c.getSnapshot().localReady, false);
  c.stop(); const restarted = f.controller(); await restarted.initialize();
  assert.equal(restarted.getSnapshot().canRecover, true);
  await restarted.enroll(password); assert.equal(restarted.getSnapshot().canActivate, true);
  const attempts = f.calls.filter((x) => x.path === '/me/totp/enrollments');
  assert.equal(attempts[0].headers['X-Request-ID'], attempts[1].headers['X-Request-ID']);
  assert.equal(f.records.size, 1);
});

for (const fault of ['secretWrite', 'journalWrite', 'read', 'write']) {
  test(`SecureStore ${fault} failure never pretends enrollment succeeded`, async () => {
    const f = fixture(); const c = f.controller(); f.faults[fault] = true;
    await c.enroll(password);
    assert.equal(c.getSnapshot().localReady, false); assert.equal(c.getSnapshot().canActivate, false);
    assert.match(c.getSnapshot().error, /SecureStore/); assert.equal(c.code(), null);
    f.faults[fault] = false;
    await c.enroll(password); assert.equal(c.getSnapshot().canActivate, true);
  });
}

test('journal failure after secret write is recoverable without generating another secret', async () => {
  const f = fixture(); const c = f.controller();
  f.faults.hook = (call) => { if (call.path === '/me/totp/enrollments') f.faults.journalWrite = true; };
  await c.enroll(password); assert.equal(c.getSnapshot().localReady, false);
  assert.equal(await f.store.loadSecret(f.owner, credentialId), testSecret);
  f.faults.hook = null; f.faults.journalWrite = false;
  c.stop(); const restarted = f.controller(); await restarted.initialize();
  assert.equal(restarted.getSnapshot().canActivate, true);
  await restarted.activate(); assert.equal(restarted.getSnapshot().status.state, 'ACTIVE');
  assert.equal(f.calls.filter((x) => x.path === '/me/totp/enrollments').length, 1);
});

test('unavailable and corrupt SecureStore fail closed', async () => {
  const f = fixture(); const c = f.controller(); f.faults.available = false;
  await c.enroll(password); assert.equal(c.getSnapshot().canActivate, false);
  assert.equal(f.calls.filter((x) => x.path === '/me/totp/enrollments').length, 0);
  f.faults.available = true;
  await c.enroll(password);
  const journalKey = [...f.values.keys()].find((key) => key.includes('.journal.'));
  f.values.set(journalKey, '{broken-json');
  await c.refresh(); assert.equal(c.getSnapshot().localReady, false); assert.equal(c.code(), null);
});

test('lost activation response reconciles ACTIVE without submitting or consuming OTP a second time', async () => {
  const f = fixture(); const c = await enroll(f);
  f.faults.lost = `/me/totp/enrollments/${credentialId}/activate`;
  await c.activate(); assert.equal(c.getSnapshot().status.state, 'PENDING');
  await c.activate(); assert.equal(c.getSnapshot().status.state, 'ACTIVE'); assert.equal(c.code(), null);
  assert.equal(f.calls.filter((x) => x.path.endsWith('/activate')).length, 1);
});

test('uncertain activation before commit retries exactly the original payload after the boundary', async () => {
  const f = fixture(); const c = await enroll(f);
  let interrupted = false;
  f.faults.hook = (call) => { if (call.path.endsWith('/activate') && !interrupted) { interrupted = true; throw new Error('mock disconnected before commit'); } };
  await c.activate(); f.advance(30_000); await c.activate();
  const attempts = f.calls.filter((x) => x.path.endsWith('/activate'));
  assert.equal(attempts[0].headers['X-Request-ID'], attempts[1].headers['X-Request-ID']);
  assert.deepEqual(attempts[0].data, attempts[1].data);
  assert.equal(c.getSnapshot().status.state, 'PENDING'); // Original OTP is now expired; cached failure cleared.
  await c.activate(); assert.equal(c.getSnapshot().status.state, 'ACTIVE');
});

test('ACTIVE survives restart but the consumed activation step remains hidden', async () => {
  const f = fixture(); const c = await enroll(f); await c.activate(); c.stop();
  const restarted = f.controller(); await restarted.initialize(); assert.equal(restarted.code(), null);
  f.advance(30_000); assert.equal(restarted.code(), referenceCode(testSecret, f.at));
});

test('a different login session cannot activate PENDING; password cancellation allows fresh setup', async () => {
  const f = fixture(); const previous = await enroll(f); previous.stop();
  const next = f.controller({ ...f.session, token: 'mock_different_bearer_session_002' }); await next.initialize();
  assert.equal(next.getSnapshot().canActivate, false); assert.equal(next.getSnapshot().canRecover, false);
  await next.activate(); assert.equal(next.getSnapshot().status.state, 'PENDING');
  await next.cancelPending(password); assert.equal(next.getSnapshot().status.state, 'REVOKED');
  assert.equal(await f.store.loadSecret(f.owner, credentialId), null);
  await next.enroll(password); await next.activate(); assert.equal(next.getSnapshot().status.state, 'ACTIVE');
});

test('existing ACTIVE without a local secret never falls back or returns a code', async () => {
  const f = fixture(); f.setServer({ state: 'ACTIVE', credential_id: credentialId, activated_at: f.at / 1000 - 60 });
  const c = f.controller(); await c.initialize(); assert.equal(c.getSnapshot().status.state, 'ACTIVE');
  assert.equal(c.getSnapshot().localReady, false); assert.equal(c.code(), null);
  await c.enroll(password); assert.equal(f.calls.filter((x) => x.path === '/me/totp/enrollments').length, 0);
});

test('account, username, origin and server credential ID must all match before a secret can be loaded', async () => {
  const f = fixture(); const c = await enroll(f); await c.activate(); f.advance(30_000);
  assert.ok(c.code());
  for (const owner of [{ ...f.owner, origin: 'https://another.example.test' }, { ...f.owner, residentId: 8 }, { ...f.owner, username: 'other-account' }]) {
    assert.equal(await f.store.loadSecret(owner, credentialId), null);
    assert.equal(await f.store.readJournal(owner), null);
  }
  const another = f.controller(f.session, { ...f.resident, username: 'other-account' }); await another.initialize();
  assert.equal(another.code(), null);
  f.setServer({ credential_id: '00000000-0000-4000-8000-000000000002' });
  await c.refresh(); assert.equal(c.code(), null);
});

test('backend revocation removes the local secret on refresh', async () => {
  const f = fixture(); const c = await enroll(f); await c.activate();
  f.setServer({ state: 'REVOKED', revoked_at: f.at / 1000 }); await c.refresh();
  assert.equal(c.getSnapshot().status.state, 'REVOKED'); assert.equal(c.code(), null);
  assert.equal(await f.store.loadSecret(f.owner, credentialId), null);
});

test('401 and local session expiration stop credential access', async () => {
  for (const expiry of ['server', 'local']) {
    const f = fixture(); const c = await enroll(f); await c.activate(); f.advance(30_000); assert.ok(c.code());
    if (expiry === 'server') f.faults.expiredSession = true; else f.advance(3_600_000);
    await c.refresh(); assert.equal(f.invalidated(), true); assert.equal(c.code(), null);
  }
});

test('rate limits are shown with no automatic mutation retries', async () => {
  const f = fixture(); const c = f.controller(); f.faults.forbidden = true;
  await c.enroll(password); assert.match(c.getSnapshot().error, /chờ/);
  assert.equal(f.calls.filter((x) => x.path === '/me/totp/enrollments').length, 1);
  assert.equal(f.invalidated(), false);
});

test('logout during an enrollment request blocks late secret persistence and code publication', async () => {
  const f = fixture(); const c = f.controller();
  let started; let release;
  const ready = new Promise((resolve) => { started = resolve; });
  const gate = new Promise((resolve) => { release = resolve; });
  f.faults.hook = async (call) => { if (call.path === '/me/totp/enrollments') { started(); await gate; } };
  const work = c.enroll(password); await ready; c.stop(); release(); await work;
  assert.equal(await f.store.loadSecret(f.owner, credentialId), null); assert.equal(c.code(), null);
});

test('Live auth logout closes credential controllers; relogin rebinds the same account safely', async () => {
  const f = fixture(); let raw = null;
  const tokenStore = createTokenStore({ available: async () => true, read: async () => raw,
    write: async (value) => { raw = value; }, remove: async () => { raw = null; } });
  const auth = createLiveSession(f.client, tokenStore, () => f.at,
    (session, profile, invalidate) => createTotpEnrollment(f.client, f.store, session, profile, randomUUID, invalidate, () => f.at));
  await auth.login(f.resident.username, password);
  const c = auth.getCredential(); await c.initialize(); await c.enroll(password); await c.activate();
  f.advance(30_000); assert.ok(c.code());
  await auth.logout(); assert.equal(auth.getCredential(), null); assert.equal(c.code(), null);
  assert.equal(raw, null);
  await auth.login(f.resident.username, password);
  assert.notEqual(auth.getCredential(), c);
  assert.equal(auth.getCredential().code(), referenceCode(testSecret, f.at));
  const restored = auth.getCredential();
  f.faults.expiredSession = true; await restored.refresh(); await auth.refresh();
  assert.equal(auth.getSnapshot().profile, null); assert.equal(auth.getCredential(), null);
  assert.equal(restored.code(), null); assert.equal(raw, null);
});

test('corrupt local PENDING metadata can be cancelled securely using password reauthentication', async () => {
  const f = fixture(); const c = await enroll(f);
  const key = [...f.values.keys()].find((value) => value.includes('.journal.'));
  f.values.set(key, 'broken metadata');
  await c.refresh(); assert.equal(c.getSnapshot().localReady, false);
  await c.cancelPending(password); assert.equal(c.getSnapshot().status.state, 'REVOKED');
  await c.enroll(password); assert.equal(c.getSnapshot().canActivate, true);
});

test('a controller rejects a client for another backend before loading credentials', () => {
  const f = fixture();
  assert.throws(() => f.controller({ ...f.session, origin: 'https://another.example.test' }), /backend khác/);
});

test('consumer code screen is authenticated and never imports demo secrets', () => {
  const read = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');
  assert.match(read('app/_layout.tsx'), /guard=\{signedIn\}/);
  assert.doesNotMatch(read('app/_layout.tsx'), /DemoProvider|useDemo/);
  assert.match(read('app/totp.tsx'), /live-totp-screen/);
  assert.match(read('screens/live-totp-screen.tsx'), /credential.code\(now\)/);
  for (const file of ['auth/totp-enrollment.ts', 'security/enrollment-store.ts', 'screens/live-totp-screen.tsx']) {
    assert.doesNotMatch(read(file), /from ['"].*(?:data\/demo|demo-totp)/);
    assert.doesNotMatch(read(file), /console\.(?:log|warn|error)\(/);
  }
  assert.match(read('screens/pickup-screen.tsx'), /DEMO_TOTP_TEST_SECRETS/);
  assert.equal(getTotpTiming(1_800_000_030_000).seconds, 30);
  assert.equal(getTotpTiming(1_800_000_059_999).seconds, 1);
});
