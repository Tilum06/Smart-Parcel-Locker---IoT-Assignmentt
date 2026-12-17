import * as SecureStore from 'expo-secure-store';

import { createSecretVault } from './secret-vault';
import { createEnrollmentStore } from './enrollment-store';

const options: SecureStore.SecureStoreOptions = {
  keychainService: 'smart-parcel.totp.v1',
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

const storage = {
  isAvailable: () => SecureStore.isAvailableAsync(),
  read: (key: string) => SecureStore.getItemAsync(key, options),
  write: (key: string, value: string) => SecureStore.setItemAsync(key, value, options),
  remove: (key: string) => SecureStore.deleteItemAsync(key, options),
};
/** Legacy unbound vault: never read by Live Mode. */
export const provisionedSecretStore = createSecretVault(storage);
export const enrollmentStore = createEnrollmentStore(storage);
