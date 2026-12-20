"""Encryption tests use public synthetic keys, never deployment credentials."""
import base64
from dataclasses import replace
import importlib
import json
import os
import subprocess
import sys

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
import pytest

import backend.security as security
from backend.db import Database
from backend.main import create_app


TEST_KEY = bytes(range(32))
TEST_KEY_B64 = base64.b64encode(TEST_KEY).decode('ascii')
TEST_SECRET = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
CONTEXT = dict(account_id=1, credential_id='credential-1')


@pytest.fixture(autouse=True)
def configured_key(monkeypatch):
    monkeypatch.setenv(security.KEY_ENV, TEST_KEY_B64)
    monkeypatch.setenv(security.KEY_ID_ENV, 'test-key-1')


def expected_aad(**overrides):
    values = dict(purpose='totp-credential', schema_version=2, account_id=1,
                  credential_id='credential-1', key_id='test-key-1')
    return json.dumps(values | overrides, sort_keys=True, separators=(',', ':')).encode('ascii')


def test_encrypt_decrypt_and_envelope_format():
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    assert encrypted.key_id == 'test-key-1'
    assert len(encrypted.nonce) == 12
    assert len(encrypted.ciphertext) == 20 + 16
    assert b'12345678901234567890' not in encrypted.ciphertext
    assert TEST_SECRET.encode() not in encrypted.ciphertext
    assert security.decrypt_secret(encrypted, **CONTEXT) == TEST_SECRET
    # Check the documented envelope/AAD with cryptography directly.
    assert AESGCM(TEST_KEY).decrypt(encrypted.nonce, encrypted.ciphertext, expected_aad()) == b'12345678901234567890'


def test_repeated_encryption_has_fresh_random_nonce_and_ciphertext(monkeypatch):
    calls = []
    random_bytes = security.secrets.token_bytes

    def track_random_bytes(length):
        calls.append(length)
        return random_bytes(length)

    monkeypatch.setattr(security.secrets, 'token_bytes', track_random_bytes)
    first = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    second = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    assert calls == [12, 12]  # Never generate a replacement encryption key.
    assert first.nonce != second.nonce
    assert first.ciphertext != second.ciphertext
    assert security.decrypt_secret(first, **CONTEXT) == TEST_SECRET
    assert security.decrypt_secret(second, **CONTEXT) == TEST_SECRET


def test_base32_input_is_validated_and_canonicalized():
    encrypted = security.encrypt_secret(' gezd gnbv\ngy3tqojq\tgezdgnbvgy3tqojq ', **CONTEXT)
    assert security.decrypt_secret(encrypted, **CONTEXT) == TEST_SECRET
    for invalid in ['', 'not-a-secret', 'MZ', None, 123]:
        with pytest.raises(ValueError, match='Base32'):
            security.encrypt_secret(invalid, **CONTEXT)


def test_wrong_key_is_rejected_without_cached_key_or_fallback(monkeypatch):
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    monkeypatch.setenv(security.KEY_ENV, base64.b64encode(bytes(reversed(range(32)))).decode('ascii'))
    with pytest.raises(security.SecretDecryptionError, match='authentication failed'):
        security.decrypt_secret(encrypted, **CONTEXT)
    monkeypatch.setenv(security.KEY_ENV, TEST_KEY_B64)
    assert security.decrypt_secret(encrypted, **CONTEXT) == TEST_SECRET


@pytest.mark.parametrize('offset', [0, 19, 20, -1])
def test_modified_ciphertext_or_tag_is_rejected(offset):
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    changed = bytearray(encrypted.ciphertext)
    changed[offset] ^= 1
    with pytest.raises(security.SecretDecryptionError, match='authentication failed'):
        security.decrypt_secret(replace(encrypted, ciphertext=bytes(changed)), **CONTEXT)


def test_modified_nonce_is_rejected():
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    nonce = bytes([encrypted.nonce[0] ^ 1]) + encrypted.nonce[1:]
    with pytest.raises(security.SecretDecryptionError):
        security.decrypt_secret(replace(encrypted, nonce=nonce), **CONTEXT)


@pytest.mark.parametrize('overrides', [
    {'account_id': 2}, {'credential_id': 'credential-2'}, {'schema_version': 3},
])
def test_wrong_aad_context_is_rejected(overrides):
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    with pytest.raises(security.SecretDecryptionError):
        security.decrypt_secret(encrypted, **(CONTEXT | overrides))


def test_wrong_purpose_is_rejected():
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    ciphertext = AESGCM(TEST_KEY).encrypt(encrypted.nonce, b'12345678901234567890',
                                         expected_aad(purpose='other-purpose'))
    with pytest.raises(security.SecretDecryptionError):
        security.decrypt_secret(replace(encrypted, ciphertext=ciphertext), **CONTEXT)


def test_key_id_is_checked_and_authenticated(monkeypatch):
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    relabeled = replace(encrypted, key_id='test-key-2')
    with pytest.raises(security.KeyConfigurationError):
        security.decrypt_secret(relabeled, **CONTEXT)
    # Even relabeling the configured ID while keeping the same bytes cannot move a ciphertext.
    monkeypatch.setenv(security.KEY_ID_ENV, 'test-key-2')
    with pytest.raises(security.SecretDecryptionError):
        security.decrypt_secret(relabeled, **CONTEXT)


@pytest.mark.parametrize('variable', [security.KEY_ENV, security.KEY_ID_ENV])
def test_missing_configuration_rejected_only_on_use(monkeypatch, variable):
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    monkeypatch.delenv(variable)
    with pytest.raises(security.KeyConfigurationError, match='missing'):
        security.encrypt_secret(TEST_SECRET, **CONTEXT)
    with pytest.raises(security.KeyConfigurationError, match='missing'):
        security.decrypt_secret(encrypted, **CONTEXT)


@pytest.mark.parametrize('encoded', [
    '', 'not-base64!', '🔑', ' ' + TEST_KEY_B64, TEST_KEY_B64 + '\n', TEST_KEY_B64.rstrip('='),
    base64.b64encode(bytes(16)).decode(), base64.b64encode(bytes(24)).decode(),
    base64.b64encode(bytes(31)).decode(), base64.b64encode(bytes(33)).decode(),
    TEST_KEY_B64[:-2] + '9=',  # Same decoded bytes but nonzero unused Base64 pad bits.
])
def test_invalid_key_configuration(monkeypatch, encoded):
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    monkeypatch.setenv(security.KEY_ENV, encoded)
    with pytest.raises(security.KeyConfigurationError):
        security.encrypt_secret(TEST_SECRET, **CONTEXT)
    with pytest.raises(security.KeyConfigurationError):
        security.decrypt_secret(encrypted, **CONTEXT)


@pytest.mark.parametrize('key_id', ['', 'bad key', '../key', '🔑', 'k' * 129])
def test_invalid_configured_key_ids(monkeypatch, key_id):
    monkeypatch.setenv(security.KEY_ID_ENV, key_id)
    with pytest.raises(security.KeyConfigurationError):
        security.encrypt_secret(TEST_SECRET, **CONTEXT)


@pytest.mark.parametrize('overrides', [
    {'account_id': 0}, {'account_id': -1}, {'account_id': True}, {'account_id': '1'},
    {'account_id': 1 << 63}, {'credential_id': ''}, {'credential_id': None},
    {'credential_id': 'bad/id'}, {'schema_version': 0}, {'schema_version': True},
])
def test_invalid_context(overrides):
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    with pytest.raises(ValueError):
        security.encrypt_secret(TEST_SECRET, **(CONTEXT | overrides))
    with pytest.raises(ValueError):
        security.decrypt_secret(encrypted, **(CONTEXT | overrides))


@pytest.mark.parametrize('overrides', [
    {'nonce': b''}, {'nonce': bytes(11)}, {'nonce': bytes(13)}, {'nonce': 'plaintext'},
    {'ciphertext': b''}, {'ciphertext': bytes(15)}, {'ciphertext': 'plaintext'},
])
def test_malformed_envelopes(overrides):
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    with pytest.raises(security.SecretDecryptionError):
        security.decrypt_secret(replace(encrypted, **overrides), **CONTEXT)


def test_empty_authenticated_plaintext_is_not_a_totp_secret():
    encrypted = security.encrypt_secret(TEST_SECRET, **CONTEXT)
    ciphertext = AESGCM(TEST_KEY).encrypt(encrypted.nonce, b'', expected_aad())
    with pytest.raises(security.SecretDecryptionError):
        security.decrypt_secret(replace(encrypted, ciphertext=ciphertext), **CONTEXT)


def test_restart_uses_same_environment_key_in_fresh_python_processes():
    encrypt_script = '''
import json
from backend.security import encrypt_secret
value = encrypt_secret('GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ', account_id=1, credential_id='credential-1')
print(json.dumps({'ciphertext': value.ciphertext.hex(), 'nonce': value.nonce.hex(), 'key_id': value.key_id}))
'''
    decrypt_script = '''
import json, sys
from backend.security import EncryptedSecret, decrypt_secret
value = json.load(sys.stdin)
encrypted = EncryptedSecret(bytes.fromhex(value['ciphertext']), bytes.fromhex(value['nonce']), value['key_id'])
assert decrypt_secret(encrypted, account_id=1, credential_id='credential-1') == 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
'''
    environment = os.environ.copy()  # The fixture installs synthetic keys in this test only.
    first = subprocess.run([sys.executable, '-c', encrypt_script], env=environment,
                           capture_output=True, text=True, check=True, timeout=15)
    subprocess.run([sys.executable, '-c', decrypt_script], input=first.stdout, env=environment,
                   capture_output=True, text=True, check=True, timeout=15)


@pytest.mark.parametrize('key_value', [None, 'invalid'])
def test_disabled_totp_does_not_break_import_or_backend_startup(monkeypatch, tmp_path, key_value):
    if key_value is None:
        monkeypatch.delenv(security.KEY_ENV)
        monkeypatch.delenv(security.KEY_ID_ENV)
    else:
        monkeypatch.setenv(security.KEY_ENV, key_value)
    importlib.reload(security)  # No key is loaded or generated at import time.
    with TestClient(create_app(Database(str(tmp_path / 'backend.sqlite3')))) as client:
        assert client.get('/openapi.json').status_code == 200
        assert client.get('/api/v1/lockers').status_code == 401
