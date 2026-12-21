import { backendOrigin, type Session } from './backend-client.ts';

export type TokenStorage = {
  available(): Promise<boolean>; read(): Promise<string | null>;
  write(value: string): Promise<void>; remove(): Promise<void>;
};

/** Separate from the TOTP secret vault. No AsyncStorage/plaintext fallback. */
export function createTokenStore(storage: TokenStorage) {
  async function available() {
    if (!await storage.available()) throw new Error('Thiết bị không hỗ trợ lưu phiên an toàn bằng SecureStore.');
  }
  return {
    async save(session: Session) {
      await available();
      if (backendOrigin(session.origin) !== session.origin || !/^[A-Za-z0-9_-]{20,512}$/.test(session.token)
        || !Number.isSafeInteger(session.expiresAt) || session.expiresAt <= 0) throw new Error('Phiên đăng nhập không hợp lệ.');
      await storage.write(JSON.stringify(session));
    },
    async load(origin: string, now: number): Promise<Session | null> {
      await available();
      const raw = await storage.read();
      if (!raw) return null;
      let session: Session;
      try {
        session = JSON.parse(raw);
        if (!session || session.origin !== backendOrigin(origin) || !/^[A-Za-z0-9_-]{20,512}$/.test(session.token)
          || typeof session.token !== 'string' || !Number.isSafeInteger(session.expiresAt) || session.expiresAt <= now) throw new Error();
      } catch { await storage.remove(); return null; }
      return session;
    },
    async clear() { await available(); await storage.remove(); },
  };
}
