import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { test } from 'node:test';

import { DEMO_TOTP_TEST_SECRETS } from '../src/data/demo-totp.ts';
import { createSecretVault } from '../src/security/secret-vault.ts';
import { decodeBase32, generateTotp, getTotpTiming } from '../src/security/totp.ts';

const referenceSecret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ';
// RFC 6238 Appendix B: all six SHA1 reference vectors, including dates past 2038.
// https://www.rfc-editor.org/rfc/rfc6238.html#appendix-B
const vectors = [
  [59, '94287082'],
  [1111111109, '07081804'],
  [1111111111, '14050471'],
  [1234567890, '89005924'],
  [2000000000, '69279037'],
  [20000000000, '65353130'],
];

for (const [seconds, expected] of vectors) {
  test(`RFC 6238 SHA1 at Unix ${seconds}: eight-digit reference and six-digit reduction`, () => {
    assert.equal(generateTotp(referenceSecret, seconds * 1000, 8), expected);
    assert.equal(generateTotp(referenceSecret, seconds * 1000), expected.slice(-6));
  });
}

test('six-digit output preserves leading zeros', () => {
  assert.equal(generateTotp(referenceSecret, 1111111111000), '050471');
});

test('RFC 4648 Base32 accepts canonical padded, unpadded, lowercase, and grouped input', () => {
  for (const [encoded, plain] of [
    ['MY======', 'f'], ['MZXQ====', 'fo'], ['MZXW6===', 'foo'],
    ['MZXW6YQ=', 'foob'], ['MZXW6YTB', 'fooba'], ['MZXW6YTBOI======', 'foobar'],
  ]) {
    assert.equal(Buffer.from(decodeBase32(encoded)).toString(), plain);
    assert.deepEqual(decodeBase32(encoded.replace(/=/g, '')), decodeBase32(encoded));
  }
  assert.equal(generateTotp(' gezd gnbv\ngy3tqojq\tgezdgnbvgy3tqojq ', 59000), '287082');
});

test('invalid Base32 alphabet, lengths, padding, empty input, and trailing bits are rejected', () => {
  for (const secret of ['', '   ', '=', 'A', 'AAA', 'AAAAAA', 'M0', 'M1', 'M8', 'M9',
    'MY=====', 'MY=======', 'MY=AAAAA', 'MZXW6YTB=', 'MZ', 'MZ======', 'MY!', '🔑', 'ſA', 'A'.repeat(4097), null, 123]) {
    assert.throws(() => generateTotp(secret, 59000), /Invalid Base32/);
  }
});

test('invalid device timestamps and digit options are rejected', () => {
  for (const timestamp of [-1, NaN, Infinity, 0.1, Number.MAX_SAFE_INTEGER + 1]) {
    assert.throws(() => generateTotp(referenceSecret, timestamp), /timestamp/);
  }
  assert.throws(() => generateTotp(referenceSecret, 59000, 7), /digit/);
});

test('code, countdown, and fractional progress share the exact Unix 30-second boundary', () => {
  assert.deepEqual(getTotpTiming(0), { step: 0, seconds: 30, progress: 1 });
  assert.equal(generateTotp(referenceSecret, 0), '755224');
  assert.equal(generateTotp(referenceSecret, 29999), '755224');
  assert.deepEqual(getTotpTiming(29999), { step: 0, seconds: 1, progress: 1 / 30000 });
  assert.equal(generateTotp(referenceSecret, 30000), '287082');
  assert.deepEqual(getTotpTiming(30000), { step: 1, seconds: 30, progress: 1 });
  assert.equal(getTotpTiming(30001).seconds, 30);
  assert.equal(getTotpTiming(31000).seconds, 29);
  assert.equal(getTotpTiming(59000).seconds, 1);
  for (let ms = 0; ms <= 90000; ms += 97) {
    const timing = getTotpTiming(ms);
    assert.ok(timing.seconds >= 1 && timing.seconds <= 30);
    assert.ok(timing.progress > 0 && timing.progress <= 1);
  }
});

test('wall-clock jumps and return after multiple background steps use the current period', () => {
  for (const timestamp of [59000, 245678, 30123, 1111111111000]) {
    const timing = getTotpTiming(timestamp);
    assert.equal(timing.step, Math.floor(timestamp / 30000));
    assert.equal(timing.seconds, 30 - Math.floor(timestamp / 1000) % 30);
    assert.equal(generateTotp(referenceSecret, timestamp), generateTotp(referenceSecret, timing.step * 30000));
  }
});

test('counter supports values beyond 32 bits, independently cross-checked with Node HMAC', () => {
  const step = 0x1_0000_0001;
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const digest = createHmac('sha1', Buffer.from('12345678901234567890')).update(counter).digest();
  const offset = digest[19] & 15;
  const expected = String((digest.readUInt32BE(offset) & 0x7fffffff) % 1000000).padStart(6, '0');
  assert.equal(generateTotp(referenceSecret, step * 30000), expected);
});

test('demo has two public TEST keys and always displays six digits', () => {
  assert.deepEqual(Object.keys(DEMO_TOTP_TEST_SECRETS), ['L01', 'L02']);
  for (const secret of Object.values(DEMO_TOTP_TEST_SECRETS)) {
    assert.equal(decodeBase32(secret).length, 20);
    assert.match(generateTotp(secret, 59000), /^\d{6}$/);
  }
  assert.notEqual(generateTotp(DEMO_TOTP_TEST_SECRETS.L01, 59000), generateTotp(DEMO_TOTP_TEST_SECRETS.L02, 59000));
});

function fakeStorage() {
  const values = new Map();
  return {
    values,
    isAvailable: async () => true,
    read: async (key) => values.get(key) ?? null,
    write: async (key, value) => { values.set(key, value); },
    remove: async (key) => { values.delete(key); },
  };
}

// This is a storage test fixture, never a credential used by a screen or real backend.
const storageTestSecret = 'AAAQEAYEAUDAOCAJBIFQYDIOB4IBCEQT';

test('future secret vault saves, loads, namespaces, and removes backend-tagged credentials', async () => {
  const storage = fakeStorage();
  const vault = createSecretVault(storage);
  assert.equal(await vault.load('credential_1'), null);
  await vault.save('credential_1', { source: 'backend', secret: storageTestSecret.toLowerCase() });
  assert.equal(await vault.load('credential_1'), storageTestSecret);
  assert.equal(await vault.load('credential_2'), null);
  assert.ok(storage.values.has('smart-parcel.totp.v1.credential_1'));
  await vault.remove('credential_1');
  assert.equal(await vault.load('credential_1'), null);
});

test('vault rejects demo origin, invalid secrets, invalid IDs, and corrupted records', async () => {
  const storage = fakeStorage();
  const vault = createSecretVault(storage);
  await assert.rejects(vault.save('c1', { source: 'demo', secret: storageTestSecret }), /backend/);
  for (const secret of ['MY', 'invalid!', '']) {
    await assert.rejects(vault.save('c1', { source: 'backend', secret }), /Invalid/);
  }
  await assert.rejects(vault.save('../path', { source: 'backend', secret: storageTestSecret }), /ID/);
  for (const record of ['not-json', 'null', '{}', '{"source":"demo","secret":"TEST"}', '{"source":"backend","secret":"MY"}']) {
    storage.values.set('smart-parcel.totp.v1.c1', record);
    await assert.rejects(vault.load('c1'), /Invalid/);
  }
});

test('vault fails closed on unavailable storage and propagates native read/write/delete failures', async () => {
  const unavailable = createSecretVault({ ...fakeStorage(), isAvailable: async () => false });
  await assert.rejects(unavailable.load('c1'), /unavailable/);
  await assert.rejects(unavailable.save('c1', { source: 'backend', secret: storageTestSecret }), /unavailable/);
  await assert.rejects(unavailable.remove('c1'), /unavailable/);
  const fail = async () => { throw new Error('native storage error'); };
  const broken = createSecretVault({ ...fakeStorage(), read: fail, write: fail, remove: fail });
  await assert.rejects(broken.load('c1'), /native storage error/);
  await assert.rejects(broken.save('c1', { source: 'backend', secret: storageTestSecret }), /native storage error/);
  await assert.rejects(broken.remove('c1'), /native storage error/);
});
