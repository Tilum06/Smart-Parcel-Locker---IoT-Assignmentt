import * as SecureStore from 'expo-secure-store';

import { createSecretVault } from './secret-vault';

const options: SecureStore.SecureStoreOptions = {
  keychainService: 'smart-parcel.totp.v1',
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

/** Reserved for future backend integration. No current screen imports or calls this store. */
export const provisionedSecretStore = createSecretVault({
  isAvailable: () => SecureStore.isAvailableAsync(),
  read: (key) => SecureStore.getItemAsync(key, options),
  write: (key, value) => SecureStore.setItemAsync(key, value, options),
  remove: (key) => SecureStore.deleteItemAsync(key, options),
});
