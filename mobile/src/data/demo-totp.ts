import type { LockerId } from './demo';

/** PUBLIC TEST FIXTURES ONLY. Never enroll these values or authorize real unlocking. */
export const DEMO_TOTP_TEST_SECRETS: Record<LockerId, string> = {
  // RFC 6238 SHA1 reference key: ASCII 12345678901234567890.
  L01: 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ',
  // Separate public 20-byte TEST key for the second demo locker.
  L02: 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP',
};
