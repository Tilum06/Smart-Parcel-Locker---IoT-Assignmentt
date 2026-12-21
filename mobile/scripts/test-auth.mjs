import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { ApiError, backendOrigin, createBackendClient } from '../src/auth/backend-client.ts';
import { createLiveSession } from '../src/auth/live-session.ts';
import { createTokenStore } from '../src/auth/token-store.ts';
import { createDemoData } from '../src/data/demo.ts';
import { collectDemoParcel } from '../src/logic/parcels.ts';

const origin = 'https://resident.example.test';
const token = 'unit_test_only_opaque_bearer_123456';
const resident = { id: 7, username: 'resident-unit-test', phone: 'test-phone', room_code: '001' };
const room = { id: 2, room_code: '001' };
const status = { state: 'NOT_ENROLLED', algorithm: 'SHA1', digits: 6, period_seconds: 30, window_steps: 0,
  credential_id: null, pending_expires_at: null, activated_at: null, revoked_at: null, server_time: 1000 };
const session = { origin, token, expiresAt: 4_600_000 };
function setup() {
  let time = 1_000_000;
  let raw = null;
  const requests = [];
  const storageCalls = [];
  const responses = new Map();
  let fault = '';
  const store = createTokenStore({
    async available() { return fault !== 'unavailable'; },
    async read() { storageCalls.push('read'); if (fault === 'read') throw new Error('native failure'); return raw; },
    async write(value) { storageCalls.push('write'); if (fault === 'write') throw new Error('native failure'); raw = value; },
    async remove() { storageCalls.push('remove'); if (fault === 'remove') throw new Error('native failure'); raw = null; },
  });
  const client = createBackendClient(origin, async (url, init) => {
    requests.push({ url, ...init });
    const path = new URL(url).pathname;
    const replacement = responses.get(path);
    if (replacement instanceof Error) throw replacement;
    const result = typeof replacement === 'function' ? await replacement(init) : replacement;
    const body = path.endsWith('/auth/login') ? { access_token: token, token_type: 'bearer', expires_in: 3600 }
      : path.endsWith('/residents') ? [resident] : path.endsWith('/rooms') ? [room]
      : path.endsWith('/me/totp') ? status : { status: 'logged_out' };
    return { status: 200, redirected: false, url, json: async () => body, ...result };
  }, () => time);
  const controller = createLiveSession(client, store, () => time);
  return { client, store, controller, requests, storageCalls, responses,
    setTime(value) { time = value; }, setRaw(value) { raw = value; }, raw: () => raw,
    setFault(value) { fault = value; } };
}

test('only HTTPS origin configuration is accepted', () => {
  assert.equal(backendOrigin(`${origin}/`), origin);
  for (const value of [undefined, '', 'bad-url', 'http://localhost:8000', `${origin}/api/v1`,
    'https://user:pass@example.test', `${origin}?q=a`, `${origin}#fragment`, '//example.test']) {
    assert.throws(() => backendOrigin(value));
  }
});

test('successful login checks RESIDENT permission, reads own room and stores only the bearer session', async () => {
  const f = setup();
  await f.controller.login('resident-unit-test', 'unit-test-password');
  assert.deepEqual(f.controller.getSnapshot(), { busy: false, error: '', profile: { resident, room, totp: status } });
  assert.deepEqual(JSON.parse(f.raw()), session);
  assert.deepEqual(f.requests.map((r) => new URL(r.url).pathname), [
    '/api/v1/auth/login', '/api/v1/me/totp', '/api/v1/residents', '/api/v1/rooms']);
  assert.deepEqual(JSON.parse(f.requests[0].body), { username: 'resident-unit-test', password: 'unit-test-password' });
  assert.equal(f.requests[0].headers.Authorization, undefined);
  assert.ok(f.requests.slice(1).every((r) => r.headers.Authorization === `Bearer ${token}`));
  assert.ok(!f.raw().includes('unit-test-password'));
});

test('wrong password leaves no authenticated state or stored token and redacts backend error bodies', async () => {
  const f = setup();
  f.responses.set('/api/v1/auth/login', { status: 401, json: async () => ({ detail: 'DO_NOT_EXPOSE' }) });
  await f.controller.login('resident-unit-test', 'wrong-password');
  assert.equal(f.controller.getSnapshot().profile, null);
  assert.match(f.controller.getSnapshot().error, /mật khẩu không đúng/);
  assert.equal(f.raw(), null);
  assert.equal(f.requests.length, 1);
});

test('forbidden roles fail before reading resident directories and revoke the issued token', async () => {
  const f = setup();
  f.responses.set('/api/v1/me/totp', { status: 403 });
  await f.controller.login('admin-unit-test', 'unit-test-password');
  assert.equal(f.controller.getSnapshot().profile, null);
  assert.match(f.controller.getSnapshot().error, /Chỉ tài khoản cư dân/);
  assert.equal(f.raw(), null);
  assert.ok(!f.requests.some((r) => r.url.endsWith('/residents')));
  assert.ok(f.requests.at(-1).url.endsWith('/auth/logout'));
});

test('backend HTTPS enforcement is preserved and surfaced', async () => {
  const f = setup();
  f.responses.set('/api/v1/me/totp', { status: 426 });
  await f.controller.login('resident-unit-test', 'unit-test-password');
  assert.match(f.controller.getSnapshot().error, /HTTPS/);
  assert.equal(f.raw(), null);
});

test('network errors never expose transport details or leave a token', async () => {
  const f = setup();
  f.responses.set('/api/v1/auth/login', new Error(`sensitive-header-${token}`));
  await f.controller.login('resident-unit-test', 'unit-test-password');
  assert.match(f.controller.getSnapshot().error, /Không thể kết nối/);
  assert.ok(!f.controller.getSnapshot().error.includes(token));
  assert.equal(f.raw(), null);
});

test('bearer requests cannot target another configured origin, redirect, or carry cookies', async () => {
  const f = setup();
  await assert.rejects(f.client.profile({ ...session, origin: 'https://untrusted.example.test' }));
  assert.equal(f.requests.length, 0);
  await f.client.profile(session);
  for (const request of f.requests) {
    assert.ok(request.url.startsWith(`${origin}/api/v1/`));
    assert.equal(request.redirect, 'error');
    assert.equal(request.credentials, 'omit');
    assert.equal(request.cache, 'no-store');
    assert.ok(request.signal instanceof AbortSignal);
  }
  for (const changed of [{ redirected: true }, { url: 'https://untrusted.example.test/api/v1/me/totp' }, { status: 302 }]) {
    f.responses.set('/api/v1/me/totp', changed);
    await assert.rejects(f.client.profile(session));
  }
});

test('invalid bearer on restore clears persistent session', async () => {
  const f = setup(); f.setRaw(JSON.stringify(session));
  f.responses.set('/api/v1/me/totp', { status: 401 });
  await f.controller.restore();
  assert.equal(f.raw(), null);
  assert.equal(f.controller.getSnapshot().profile, null);
  assert.match(f.controller.getSnapshot().error, /hết hạn/);
});

test('401 during refresh logs out immediately and clears SecureStore', async () => {
  const f = setup(); await f.controller.login('resident-unit-test', 'unit-test-password');
  f.responses.set('/api/v1/residents', { status: 401 });
  await f.controller.refresh();
  assert.equal(f.controller.getSnapshot().profile, null);
  assert.equal(f.raw(), null);
});

test('local expiration (including resume after background) clears session without sending expired bearer', async () => {
  const f = setup(); await f.controller.login('resident-unit-test', 'unit-test-password');
  const count = f.requests.length;
  f.setTime(session.expiresAt);
  await f.controller.expireIfNeeded(); await f.controller.refresh();
  assert.equal(f.raw(), null);
  assert.equal(f.controller.getSnapshot().profile, null);
  assert.equal(f.requests.length, count);
  await assert.rejects(f.client.profile(session), (e) => e instanceof ApiError && e.status === 401);
});

test('transient refresh failure preserves identity and exposes a connection error, never Demo data', async () => {
  const f = setup(); await f.controller.login('resident-unit-test', 'unit-test-password');
  f.responses.set('/api/v1/me/totp', new Error('offline'));
  await f.controller.refresh();
  assert.deepEqual(f.controller.getSnapshot().profile.resident, resident);
  assert.match(f.controller.getSnapshot().error, /kết nối/);
});

test('SecureStore restore after a simulated restart revalidates backend status', async () => {
  const f = setup(); await f.controller.login('resident-unit-test', 'unit-test-password');
  const restarted = createLiveSession(f.client, f.store, () => 1_000_000);
  await restarted.restore();
  assert.deepEqual(restarted.getSnapshot().profile, f.controller.getSnapshot().profile);
  assert.equal(f.requests.filter((r) => r.url.endsWith('/auth/login')).length, 1);
});

test('an empty store does not make a network request', async () => {
  const f = setup(); await f.controller.restore();
  assert.equal(f.requests.length, 0); assert.equal(f.controller.getSnapshot().profile, null);
});

test('expired, corrupt and other-host stored sessions are removed without sending a token', async () => {
  for (const raw of ['broken JSON', 'null', JSON.stringify({ ...session, expiresAt: 999 }),
    JSON.stringify({ ...session, origin: 'https://other.example.test' }),
    JSON.stringify({ ...session, token: 123456 }), JSON.stringify({ ...session, token: '\nmalformed' })]) {
    const f = setup(); f.setRaw(raw); await f.controller.restore();
    assert.equal(f.raw(), null); assert.equal(f.requests.length, 0);
  }
});

for (const fault of ['unavailable', 'write', 'read']) {
  test(`SecureStore ${fault} failure is closed, with no plaintext fallback`, async () => {
    const f = setup(); f.setFault(fault);
    if (fault === 'read') await f.controller.restore(); else await f.controller.login('resident-unit-test', 'unit-test-password');
    assert.equal(f.controller.getSnapshot().profile, null); assert.equal(f.raw(), null);
    assert.ok(f.controller.getSnapshot().error);
  });
}

test('logout clears locally and calls existing server logout', async () => {
  const f = setup(); await f.controller.login('resident-unit-test', 'unit-test-password');
  await f.controller.logout();
  assert.equal(f.controller.getSnapshot().profile, null); assert.equal(f.raw(), null);
  assert.ok(f.requests.at(-1).url.endsWith('/auth/logout'));
});

test('offline logout still removes local credentials', async () => {
  const f = setup(); await f.controller.login('resident-unit-test', 'unit-test-password');
  f.responses.set('/api/v1/auth/logout', new Error('offline'));
  await f.controller.logout();
  assert.equal(f.controller.getSnapshot().profile, null); assert.equal(f.raw(), null);
});

test('failure deleting the native token is visible and retryable', async () => {
  const f = setup(); await f.controller.login('resident-unit-test', 'unit-test-password');
  f.setFault('remove'); await f.controller.logout();
  assert.equal(f.controller.getSnapshot().profile, null);
  assert.match(f.controller.getSnapshot().error, /Không thể xóa phiên/);
  f.setFault(''); await f.controller.logout(); assert.equal(f.raw(), null);
});

test('logout while login is awaiting backend cannot resurrect a session', async () => {
  const f = setup();
  let release;
  let started;
  const pending = new Promise((resolve) => { release = resolve; });
  const ready = new Promise((resolve) => { started = resolve; });
  f.responses.set('/api/v1/me/totp', async () => { started(); await pending; return {}; });
  const login = f.controller.login('resident-unit-test', 'unit-test-password');
  await ready;
  const logout = f.controller.logout();
  release(); await Promise.all([login, logout]);
  assert.equal(f.controller.getSnapshot().profile, null); assert.equal(f.raw(), null);
});

test('unexpected secret/encryption properties are never retained in public state', async () => {
  const f = setup();
  f.responses.set('/api/v1/me/totp', { json: async () => ({ ...status, secret: 'DO_NOT_RETAIN', key_id: 'DO_NOT_RETAIN' }) });
  await f.controller.login('resident-unit-test', 'unit-test-password');
  assert.ok(!JSON.stringify(f.controller.getSnapshot()).includes('DO_NOT_RETAIN'));
  assert.ok(!f.raw().includes('DO_NOT_RETAIN'));
});

for (const [path, body] of [
  ['/me/totp', { ...status, digits: 8 }], ['/me/totp', { ...status, state: 'UNKNOWN' }],
  ['/residents', []], ['/residents', [resident, resident]], ['/rooms', [{ ...room, room_code: '999' }]],
  ['/auth/login', { access_token: token, token_type: 'basic', expires_in: 3600 }],
  ['/auth/login', { access_token: 'bad\ntoken', token_type: 'bearer', expires_in: 3600 }],
]) {
  test(`invalid profile/session response ${path} ${JSON.stringify(body)} fails closed`, async () => {
    const f = setup(); f.responses.set(`/api/v1${path}`, { json: async () => body });
    await f.controller.login('resident-unit-test', 'unit-test-password');
    assert.equal(f.controller.getSnapshot().profile, null); assert.equal(f.raw(), null);
  });
}

test('Demo lifecycle stays local and does not read SecureStore or call Live transport', () => {
  const f = setup();
  const data = createDemoData(1_800_000_000_000);
  const parcels = collectDemoParcel(data.parcels, data.parcels[0].id, '2026-12-06T09:00:00Z');
  assert.ok(parcels[0].collectedAt);
  assert.equal(f.requests.length, 0); assert.equal(f.storageCalls.length, 0);
  assert.equal(f.controller.getSnapshot().profile, null);
});

test('route and native adapter integration enforce mode guards and secure network/storage configuration', () => {
  const read = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');
  const root = read('app/_layout.tsx');
  assert.match(root, /guard=\{signedIn\}/);
  assert.match(read('components/resident/mode-screen.tsx'), /mode === 'demo' \? <DemoScreen \/> : <LiveParcelScreen/);
  assert.match(read('components/resident/mode-screen.tsx'), /mode === 'demo' \? <DemoScreen \/> : <LiveScreen/);
  const provider = read('state/session-context.tsx');
  assert.match(provider, /if \(mode !== 'live' \|\| !controller\) return/);
  assert.match(provider, /from 'expo\/fetch'/);
  assert.match(provider, /keychainService: 'smart-parcel.auth.v1'/);
  assert.match(provider, /WHEN_UNLOCKED_THIS_DEVICE_ONLY/);
  assert.match(provider, /SecureStore\.setItemAsync/);
  assert.match(provider, /AppState.addEventListener/);
  assert.match(provider, /expireIfNeeded\(\)\.then\(\(\) => controller.refresh\(\)\)/);
  for (const path of ['auth/backend-client.ts', 'auth/live-session.ts', 'auth/token-store.ts', 'state/session-context.tsx', 'screens/live-screen.tsx']) {
    assert.doesNotMatch(read(path), /from ['"].*(?:data\/demo|demo-totp|use-pickup-timer)/);
    assert.doesNotMatch(read(path), /from ['"].*async-storage|console\.(?:log|error|warn)\(/);
  }
  const login = read('screens/login-screen.tsx');
  assert.match(login, /useState\(''\)/);
  assert.match(login, /login\(username.trim\(\), enteredPassword\)/);
  assert.doesNotMatch(login, /login\(room/);
});
