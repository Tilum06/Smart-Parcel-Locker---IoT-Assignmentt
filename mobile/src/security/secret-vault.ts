import { decodeBase32 } from './totp.ts';

export type SecretStorage = {
  isAvailable: () => Promise<boolean>;
  read: (key: string) => Promise<string | null>;
  write: (key: string, value: string) => Promise<void>;
  remove: (key: string) => Promise<void>;
};

function storageKey(credentialId: string) {
  if (!/^[a-zA-Z0-9_-]{1,128}$/.test(credentialId)) throw new Error('Invalid credential ID');
  return `smart-parcel.totp.v1.${credentialId}`;
}

function validateProvisionedSecret(secret: string) {
  const bytes = decodeBase32(secret);
  // Future SHA1 provisioning must supply at least the recommended 160-bit key.
  if (bytes.length < 20 || bytes.length > 128) throw new Error('Invalid provisioned secret length');
  return secret.replace(/[ \t\r\n=]/g, '').toUpperCase();
}

/** Local persistence only. This does not enroll, authenticate, or enable Live Mode. */
export function createSecretVault(storage: SecretStorage) {
  async function requireAvailable() {
    if (!await storage.isAvailable()) throw new Error('Secure secret storage is unavailable');
  }

  return {
    async save(credentialId: string, provisioned: { source: 'backend'; secret: string }) {
      const key = storageKey(credentialId);
      if (provisioned.source !== 'backend') throw new Error('Only backend-provisioned credentials may be stored');
      const secret = validateProvisionedSecret(provisioned.secret);
      await requireAvailable();
      await storage.write(key, JSON.stringify({ source: 'backend', secret }));
    },
    async load(credentialId: string): Promise<string | null> {
      const key = storageKey(credentialId);
      await requireAvailable();
      const stored = await storage.read(key);
      if (stored === null) return null;
      // Fail closed for corrupt records, with no demo or plaintext fallback.
      let record: unknown;
      try { record = JSON.parse(stored); } catch { throw new Error('Invalid stored TOTP credential'); }
      if (!record || typeof record !== 'object' || !('source' in record) || record.source !== 'backend'
        || !('secret' in record) || typeof record.secret !== 'string') {
        throw new Error('Invalid stored TOTP credential');
      }
      return validateProvisionedSecret(record.secret);
    },
    async remove(credentialId: string) {
      const key = storageKey(credentialId);
      await requireAvailable();
      await storage.remove(key);
    },
  };
}
