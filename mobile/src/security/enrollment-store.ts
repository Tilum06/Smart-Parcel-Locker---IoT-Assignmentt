import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, utf8ToBytes } from '@noble/hashes/utils.js';

import { backendOrigin, isCredentialId } from '../auth/backend-client.ts';
import { createSecretVault, type SecretStorage } from './secret-vault.ts';

// The current authenticated API exposes resident ID + unique account username, not account ID.
// Always derive these from /residents, never user input. Credential ID must also match /me/totp.
export type CredentialOwner = { origin: string; residentId: number; username: string };
export type EnrollmentJournal = {
  setupSession: string; enrollRequestId: string | null; credentialId: string | null;
  activation: { id: string; step: number } | null; cancelRequestId: string | null;
};
export const sessionFingerprint = (token: string) => bytesToHex(sha256(utf8ToBytes(`totp-setup-session\0${token}`)));
function namespace(owner: CredentialOwner) {
  if (backendOrigin(owner.origin) !== owner.origin || !Number.isSafeInteger(owner.residentId) || owner.residentId <= 0
    || !owner.username || owner.username.length > 128) throw new Error('Invalid credential owner');
  return bytesToHex(sha256(utf8ToBytes(JSON.stringify([owner.origin, owner.residentId, owner.username]))));
}
function validateJournal(value: unknown): EnrollmentJournal {
  const data = value as EnrollmentJournal;
  if (!data || typeof data !== 'object' || typeof data.setupSession !== 'string' || !/^[0-9a-f]{64}$/.test(data.setupSession)
    || ![data.enrollRequestId, data.credentialId, data.cancelRequestId].every((id) => id === null || isCredentialId(id))
    || data.activation !== null && (!data.activation || !isCredentialId(data.activation.id)
      || !Number.isSafeInteger(data.activation.step) || data.activation.step < 0)) throw new Error('Invalid enrollment journal');
  return { setupSession: data.setupSession, enrollRequestId: data.enrollRequestId, credentialId: data.credentialId,
    activation: data.activation ? { id: data.activation.id, step: data.activation.step } : null, cancelRequestId: data.cancelRequestId };
}

/** Journal and secret use the existing native adapter. No password, bearer or OTP is persisted here. */
export function createEnrollmentStore(storage: SecretStorage) {
  const vault = createSecretVault(storage);
  async function available() { if (!await storage.isAvailable()) throw new Error('SecureStore unavailable'); }
  function secretKey(owner: CredentialOwner, id: string) {
    if (!isCredentialId(id)) throw new Error('Invalid credential ID');
    return `${namespace(owner)}_${id}`;
  }
  return {
    async readJournal(owner: CredentialOwner): Promise<EnrollmentJournal | null> {
      await available();
      const raw = await storage.read(`smart-parcel.totp.journal.v1.${namespace(owner)}`);
      return raw === null ? null : validateJournal(JSON.parse(raw));
    },
    async writeJournal(owner: CredentialOwner, journal: EnrollmentJournal) {
      await available();
      await storage.write(`smart-parcel.totp.journal.v1.${namespace(owner)}`, JSON.stringify(validateJournal(journal)));
    },
    async saveSecret(owner: CredentialOwner, id: string, secret: string) {
      const key = secretKey(owner, id);
      await vault.save(key, { source: 'backend', secret });
      const saved = await vault.load(key);
      if (!saved) throw new Error('SecureStore verification failed');
      return saved;
    },
    loadSecret: (owner: CredentialOwner, id: string) => vault.load(secretKey(owner, id)),
    removeSecret: (owner: CredentialOwner, id: string) => vault.remove(secretKey(owner, id)),
  };
}
