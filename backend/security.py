"""AES-256-GCM encryption for TOTP credentials, with no storage or startup effects.

Configure LOCKER_TOTP_ENCRYPTION_KEY as canonical, padded standard Base64 encoding
of a securely provisioned 32-byte key, and LOCKER_TOTP_ENCRYPTION_KEY_ID as its stable
identifier. These variables are read only when encrypting/decrypting; no default,
cached or automatically generated encryption key exists. Keep the same configuration
across restarts. Only one configured key is supported; rotation is not implemented.

Ciphertext includes the 16-byte GCM authentication tag. Retain ciphertext, nonce and
key ID together. Decryption also requires the original, trusted account/credential
IDs and schema version. Decoded secret bytes are encrypted; the public result of
decryption is canonical Base32. No secret, key or caller input is logged.
"""
import base64
import binascii
from dataclasses import dataclass
import json
import os
import re
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .totp import decode_base32, encode_base32


KEY_ENV = 'LOCKER_TOTP_ENCRYPTION_KEY'
KEY_ID_ENV = 'LOCKER_TOTP_ENCRYPTION_KEY_ID'
_IDENTIFIER = r'[A-Za-z0-9_-]{1,128}'


class KeyConfigurationError(ValueError):
    """Missing/invalid key configuration or an unsupported stored key ID."""


class SecretDecryptionError(ValueError):
    """Malformed encrypted data or failed authentication; no plaintext is returned."""


@dataclass(frozen=True)
class EncryptedSecret:
    ciphertext: bytes
    nonce: bytes
    key_id: str


def _load_key() -> tuple[str, bytes]:
    encoded = os.environ.get(KEY_ENV)
    key_id = os.environ.get(KEY_ID_ENV)
    if not encoded or not key_id:
        raise KeyConfigurationError('TOTP encryption key configuration is missing')
    if re.fullmatch(_IDENTIFIER, key_id) is None:
        raise KeyConfigurationError('Invalid TOTP encryption key ID')
    try:
        key = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise KeyConfigurationError('Invalid TOTP encryption key encoding') from None
    if len(key) != 32 or base64.b64encode(key).decode('ascii') != encoded:
        raise KeyConfigurationError('TOTP encryption key must be canonical Base64 for 32 bytes')
    return key_id, key


def _aad(account_id: int, credential_id: str, schema_version: int, key_id: str) -> bytes:
    if type(account_id) is not int or not 0 < account_id < 1 << 63:
        raise ValueError('Invalid account ID')
    if not isinstance(credential_id, str) or re.fullmatch(_IDENTIFIER, credential_id) is None:
        raise ValueError('Invalid credential ID')
    if type(schema_version) is not int or schema_version <= 0:
        raise ValueError('Invalid schema version')
    # Canonical structured AAD prevents ambiguous concatenation of identifiers.
    return json.dumps({
        'purpose': 'totp-credential', 'schema_version': schema_version,
        'account_id': account_id, 'credential_id': credential_id, 'key_id': key_id,
    }, sort_keys=True, separators=(',', ':')).encode('ascii')


def encrypt_secret(secret: str, *, account_id: int, credential_id: str,
                   schema_version: int = 2) -> EncryptedSecret:
    """Encrypt a valid Base32 TOTP secret using a fresh random 12-byte nonce."""
    key_id, key = _load_key()
    aad = _aad(account_id, credential_id, schema_version, key_id)
    plaintext = decode_base32(secret)
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    return EncryptedSecret(ciphertext=ciphertext, nonce=nonce, key_id=key_id)


def decrypt_secret(encrypted: EncryptedSecret, *, account_id: int, credential_id: str,
                   schema_version: int = 2) -> str:
    """Authenticate all data/context before returning a canonical Base32 secret.

    Configuration errors and invalid context raise ValueError subclasses; corrupted
    envelopes, wrong keys and mismatched authenticated context raise SecretDecryptionError.
    """
    key_id, key = _load_key()
    if not isinstance(encrypted, EncryptedSecret):
        raise SecretDecryptionError('Invalid encrypted TOTP secret')
    if encrypted.key_id != key_id:
        raise KeyConfigurationError('Stored TOTP encryption key ID is not configured')
    aad = _aad(account_id, credential_id, schema_version, key_id)
    if (not isinstance(encrypted.nonce, bytes) or len(encrypted.nonce) != 12
            or not isinstance(encrypted.ciphertext, bytes) or len(encrypted.ciphertext) < 16):
        raise SecretDecryptionError('Invalid encrypted TOTP secret')
    try:
        plaintext = AESGCM(key).decrypt(encrypted.nonce, encrypted.ciphertext, aad)
    except InvalidTag:
        raise SecretDecryptionError('TOTP secret authentication failed') from None
    if not plaintext:
        raise SecretDecryptionError('Invalid encrypted TOTP secret')
    return encode_base32(plaintext)
