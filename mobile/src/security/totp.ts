import { hmac } from '@noble/hashes/hmac.js';
import { sha1 } from '@noble/hashes/legacy.js';

export const TOTP_PERIOD_SECONDS = 30;
const PERIOD_MS = TOTP_PERIOD_SECONDS * 1000;
const BASE32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';

/** RFC 4648 Base32, padded or unpadded; accepts lowercase and ASCII grouping spaces. */
export function decodeBase32(secret: string): Uint8Array {
  if (typeof secret !== 'string' || secret.length > 4096 || /[^a-zA-Z2-7= \t\r\n]/.test(secret)) {
    throw new Error('Invalid Base32 secret');
  }
  const normalized = secret.replace(/[ \t\r\n]/g, '').toUpperCase();
  if (!/^[A-Z2-7]+={0,6}$/.test(normalized)) throw new Error('Invalid Base32 secret');

  const data = normalized.replace(/=+$/, '');
  const remainder = data.length % 8;
  const padding: Record<number, number> = { 0: 0, 2: 6, 4: 4, 5: 3, 7: 1 };
  if (!(remainder in padding)) throw new Error('Invalid Base32 length');
  if (normalized.includes('=') && normalized.length - data.length !== padding[remainder]) {
    throw new Error('Invalid Base32 padding');
  }

  const bytes = new Uint8Array(Math.floor(data.length * 5 / 8));
  let bits = 0;
  let buffer = 0;
  let index = 0;
  for (const char of data) {
    buffer = (buffer << 5) | BASE32.indexOf(char);
    bits += 5;
    if (bits >= 8) {
      bits -= 8;
      bytes[index++] = (buffer >>> bits) & 0xff;
      buffer &= (1 << bits) - 1;
    }
  }
  if (buffer !== 0) throw new Error('Invalid Base32 trailing bits');
  return bytes;
}

export function getTotpTiming(nowMs = Date.now()) {
  if (!Number.isSafeInteger(nowMs) || nowMs < 0) throw new Error('Invalid TOTP timestamp');
  const remainingMs = PERIOD_MS - nowMs % PERIOD_MS;
  return {
    step: Math.floor(nowMs / PERIOD_MS),
    seconds: Math.ceil(remainingMs / 1000),
    progress: remainingMs / PERIOD_MS,
  };
}

/** RFC 6238: T0=0, X=30, HMAC-SHA1. Eight digits are supported for RFC reference tests. */
export function generateTotp(secret: string, nowMs = Date.now(), digits: 6 | 8 = 6): string {
  if (digits !== 6 && digits !== 8) throw new Error('Unsupported TOTP digit count');
  const { step } = getTotpTiming(nowMs);
  const key = decodeBase32(secret);
  const counter = new Uint8Array(8);
  const view = new DataView(counter.buffer);
  // 64-bit big-endian counter, without truncating to a 32-bit JS bitwise integer.
  view.setUint32(0, Math.floor(step / 0x1_0000_0000), false);
  view.setUint32(4, step % 0x1_0000_0000, false);
  const digest = hmac(sha1, key, counter);
  const offset = digest[digest.length - 1] & 0x0f;
  const binary = ((digest[offset] & 0x7f) << 24)
    | (digest[offset + 1] << 16)
    | (digest[offset + 2] << 8)
    | digest[offset + 3];
  return String(binary % 10 ** digits).padStart(digits, '0');
}
