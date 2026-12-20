"""Storage/lifecycle tests with temporary databases and synthetic encryption keys."""
import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3

import pytest

from backend import security, totp, totp_credentials as credentials
from backend.auth import digest
from backend.db import Database
from backend.state import BusinessError


SETUP_HASH = digest('synthetic-setup-session')
PUBLIC_FIELDS = {'credential_id', 'account_id', 'state', 'created_at',
                 'pending_expires_at', 'activated_at', 'revoked_at'}


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv(security.KEY_ENV, base64.b64encode(bytes(range(32))).decode('ascii'))
    monkeypatch.setenv(security.KEY_ID_ENV, 'credential-test-key')
    database = Database(str(tmp_path / 'credentials.sqlite3'))
    database.initialize()
    with database.write() as conn:
        conn.execute("INSERT INTO rooms VALUES (1,'001')")
        # Two different residents in one room must still receive account-specific secrets.
        conn.execute("INSERT INTO residents VALUES (1,1,'0000000001')")
        conn.execute("INSERT INTO residents VALUES (2,1,'0000000002')")
        conn.execute("INSERT INTO accounts VALUES (1,'alice','test-hash','RESIDENT',1)")
        conn.execute("INSERT INTO accounts VALUES (2,'bob','test-hash','RESIDENT',2)")
        conn.execute("INSERT INTO accounts VALUES (3,'admin','test-hash','ADMIN',NULL)")
        conn.execute("INSERT INTO accounts VALUES (4,'kiosk','test-hash','KIOSK',NULL)")
    return database


def create(db, account_id=1, now=100):
    with db.write() as conn:
        return credentials.create_pending_credential(conn, account_id, SETUP_HASH, now=now)


def activate(db, pending, now=101):
    otp = totp.generate_totp(pending['secret'], now)
    with db.write() as conn:
        return credentials.activate_credential(conn, pending['account_id'], pending['credential_id'],
                                               SETUP_HASH, otp, now=now)


def rows(db):
    with db.read() as conn:
        return {table: [dict(row) for row in conn.execute(f'SELECT * FROM {table} ORDER BY rowid')]
                for table in ('totp_credentials', 'security_events')}


def test_create_pending_encrypts_secret_and_status_is_safe(db):
    with db.read() as conn:
        assert credentials.get_credential_status(conn, 1, now=100)['state'] == 'NOT_ENROLLED'
    pending = create(db)
    assert set(pending) == PUBLIC_FIELDS | {'secret'}
    assert pending['account_id'] == 1 and pending['state'] == 'PENDING'
    assert pending['created_at'] == 100 and pending['pending_expires_at'] == 700
    assert len(totp.decode_base32(pending['secret'])) == 20
    with db.read() as conn:
        stored = conn.execute('SELECT * FROM totp_credentials').fetchone()
        assert isinstance(stored['secret_ciphertext'], bytes)
        assert len(stored['secret_nonce']) == 12
        assert stored['encryption_key_id'] == 'credential-test-key'
        assert stored['setup_token_hash'] == SETUP_HASH
        assert stored['last_accepted_step'] is None
        assert credentials.get_credential_secret(conn, 1, pending['credential_id'], now=100) == pending['secret']
        status = credentials.get_credential_status(conn, 1, now=100)
        assert set(status) == PUBLIC_FIELDS
        assert status == {key: value for key, value in pending.items() if key != 'secret'}
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 2
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


def test_different_accounts_have_different_credentials_and_secrets(db):
    alice, bob = create(db, 1), create(db, 2)
    assert alice['credential_id'] != bob['credential_id']
    assert alice['secret'] != bob['secret']
    with db.read() as conn:
        assert credentials.get_credential_secret(conn, 2, bob['credential_id'], now=101) == bob['secret']


@pytest.mark.parametrize('active,error', [(False, 'totp_enrollment_pending'), (True, 'totp_already_active')])
def test_duplicate_current_credential_is_rejected(db, active, error):
    pending = create(db)
    if active:
        activate(db, pending)
    before = rows(db)
    with pytest.raises(BusinessError) as caught:
        create(db, now=102)
    assert caught.value.code == error and caught.value.status == 409
    assert rows(db) == before


def test_activate_pending_with_current_step_and_setup_session(db):
    pending = create(db, now=0)
    status = activate(db, pending, now=0)
    assert set(status) == PUBLIC_FIELDS
    assert status['state'] == 'ACTIVE' and status['activated_at'] == 0
    with db.read() as conn:
        stored = conn.execute('SELECT * FROM totp_credentials').fetchone()
        assert stored['last_accepted_step'] == 0
        assert stored['setup_token_hash'] is None and stored['pending_expires_at'] is None
        assert credentials.get_credential_secret(conn, 1, pending['credential_id'], now=1000) == pending['secret']
    with pytest.raises(BusinessError, match='invalid_state_transition'):
        activate(db, pending, now=1)


@pytest.mark.parametrize('otp', [None, 123456, 'bad', '12345', '１２３４５６'])
def test_malformed_activation_proof_never_changes_state(db, otp):
    pending = create(db)
    before = rows(db)
    with pytest.raises(BusinessError, match='totp_verification_failed'):
        with db.write() as conn:
            credentials.activate_credential(conn, 1, pending['credential_id'], SETUP_HASH, otp, now=101)
    assert rows(db) == before


def test_wrong_or_old_otp_and_wrong_setup_session_are_rejected(db):
    pending = create(db)
    valid_otp = totp.generate_totp(pending['secret'], 101)
    wrong_otp = str((int(valid_otp) + 1) % 1000000).zfill(6)
    before = rows(db)
    for setup_hash, otp, timestamp, error in [
        (SETUP_HASH, wrong_otp, 101, 'totp_verification_failed'),
        (digest('another-session'), valid_otp, 101, 'invalid_setup_session'),
    ]:
        with pytest.raises(BusinessError, match=error):
            with db.write() as conn:
                credentials.activate_credential(conn, 1, pending['credential_id'], setup_hash, otp, now=timestamp)
    assert rows(db) == before
    # Fix the generated secret to make the expired-step assertion deterministic.
    public_secret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
    encrypted = security.encrypt_secret(public_secret, account_id=1, credential_id=pending['credential_id'])
    with db.write() as conn:
        conn.execute('UPDATE totp_credentials SET secret_ciphertext=?,secret_nonce=?,encryption_key_id=?',
                     (encrypted.ciphertext, encrypted.nonce, encrypted.key_id))
    assert totp.generate_totp(public_secret, 119) == '969429'
    with pytest.raises(BusinessError, match='totp_verification_failed'):
        with db.write() as conn:
            credentials.activate_credential(conn, 1, pending['credential_id'], SETUP_HASH, '969429', now=120)
    assert rows(db)['security_events'] == before['security_events']


@pytest.mark.parametrize('timestamp', [700, 701, 1000])
def test_expired_pending_cannot_be_read_or_activated(db, timestamp):
    pending = create(db)
    before = rows(db)
    with db.read() as conn:
        assert credentials.get_credential_status(conn, 1, now=timestamp)['state'] == 'EXPIRED'
        with pytest.raises(BusinessError, match='enrollment_expired'):
            credentials.get_credential_secret(conn, 1, pending['credential_id'], now=timestamp)
    with pytest.raises(BusinessError, match='enrollment_expired'):
        activate(db, pending, now=timestamp)
    assert rows(db) == before  # Read-only expiry never commits partial state on a rejected request.
    with db.read() as conn:
        assert credentials.get_credential_secret(conn, 1, pending['credential_id'], now=699.999) == pending['secret']


def test_new_enrollment_retires_expired_pending_atomically(db):
    old = create(db)
    new = create(db, now=700)
    assert old['credential_id'] != new['credential_id']
    with db.read() as conn:
        expired = conn.execute('SELECT * FROM totp_credentials WHERE id=?', (old['credential_id'],)).fetchone()
        assert expired['state'] == 'EXPIRED'
        assert all(expired[column] is None for column in (
            'secret_ciphertext', 'secret_nonce', 'encryption_key_id', 'setup_token_hash'))
        assert credentials.get_credential_status(conn, 1, now=700)['credential_id'] == new['credential_id']


@pytest.mark.parametrize('active', [False, True])
def test_revoke_clears_secret_and_is_repeatable_without_key(db, monkeypatch, active):
    pending = create(db)
    if active:
        activate(db, pending)
    step = rows(db)['totp_credentials'][0]['last_accepted_step']
    monkeypatch.delenv(security.KEY_ENV)
    with db.write() as conn:
        revoked = credentials.revoke_credential(conn, 1, pending['credential_id'], now=102)
    assert revoked['state'] == 'REVOKED' and revoked['revoked_at'] == 102
    stored = rows(db)['totp_credentials'][0]
    assert all(stored[column] is None for column in (
        'secret_ciphertext', 'secret_nonce', 'encryption_key_id', 'setup_token_hash'))
    assert stored['last_accepted_step'] == step
    before = rows(db)
    with db.write() as conn:
        assert credentials.revoke_credential(conn, 1, pending['credential_id'], now=103) == revoked
    assert rows(db) == before
    with db.read() as conn:
        with pytest.raises(BusinessError, match='invalid_state_transition'):
            credentials.get_credential_secret(conn, 1, pending['credential_id'], now=103)


def test_new_enrollment_after_revocation_and_status_with_clock_rollback(db):
    old = create(db, now=200)
    with db.write() as conn:
        credentials.revoke_credential(conn, 1, old['credential_id'], now=201)
    new = create(db, now=100)
    with db.read() as conn:
        assert credentials.get_credential_status(conn, 1, now=101)['credential_id'] == new['credential_id']
        assert credentials.get_credential_status(conn, 1, old['credential_id'], now=201)['state'] == 'REVOKED'


@pytest.mark.parametrize('account_id', [3, 4, 999])
def test_nonresident_and_missing_accounts_rejected_for_every_operation(db, account_id):
    pending = create(db)
    expected = 'account_not_found' if account_id == 999 else 'role_forbidden'
    operations = [
        lambda conn: credentials.create_pending_credential(conn, account_id, SETUP_HASH, now=101),
        lambda conn: credentials.get_credential_secret(conn, account_id, pending['credential_id'], now=101),
        lambda conn: credentials.get_credential_status(conn, account_id, now=101),
        lambda conn: credentials.activate_credential(conn, account_id, pending['credential_id'], SETUP_HASH, '000000', now=101),
        lambda conn: credentials.revoke_credential(conn, account_id, pending['credential_id'], now=101),
    ]
    before = rows(db)
    for operation in operations:
        with pytest.raises(BusinessError, match=expected):
            with db.write() as conn:
                operation(conn)
    assert rows(db) == before


def test_other_resident_cannot_read_activate_revoke_or_query_credential(db):
    pending = create(db)
    operations = [
        lambda conn: credentials.get_credential_secret(conn, 2, pending['credential_id'], now=101),
        lambda conn: credentials.get_credential_status(conn, 2, pending['credential_id'], now=101),
        lambda conn: credentials.activate_credential(conn, 2, pending['credential_id'], SETUP_HASH, '000000', now=101),
        lambda conn: credentials.revoke_credential(conn, 2, pending['credential_id'], now=101),
    ]
    before = rows(db)
    for operation in operations:
        with pytest.raises(BusinessError, match='credential_not_found'):
            with db.write() as conn:
                operation(conn)
    assert rows(db) == before


def test_no_plaintext_secret_or_key_in_records_database_file_or_logs(db, caplog, capsys):
    pending = create(db)
    activate(db, pending)
    with db.read() as conn:
        dump = '\n'.join(conn.iterdump())
        assert pending['secret'] not in dump
        assert totp.decode_base32(pending['secret']).hex().upper() not in dump
        assert base64.b64encode(bytes(range(32))).decode() not in dump
        assert 'synthetic-setup-session' not in dump
    database_bytes = Path(db.path).read_bytes()
    assert pending['secret'].encode() not in database_bytes
    assert totp.decode_base32(pending['secret']) not in database_bytes
    assert caplog.records == []
    assert capsys.readouterr() == ('', '')


def test_reopen_database_with_same_key_and_status_without_key(db, monkeypatch):
    pending = create(db)
    activate(db, pending)
    reopened = Database(db.path)
    reopened.initialize()
    with reopened.read() as conn:
        assert credentials.get_credential_secret(conn, 1, pending['credential_id'], now=102) == pending['secret']
    monkeypatch.delenv(security.KEY_ENV)
    with reopened.read() as conn:
        status = credentials.get_credential_status(conn, 1, now=102)
        assert status['state'] == 'ACTIVE' and set(status) == PUBLIC_FIELDS


@pytest.mark.parametrize('key_value', [None, 'invalid', base64.b64encode(bytes(16)).decode()])
def test_key_errors_do_not_expire_replace_or_activate_credentials(db, monkeypatch, key_value):
    pending = create(db)
    before = rows(db)
    if key_value is None:
        monkeypatch.delenv(security.KEY_ENV)
    else:
        monkeypatch.setenv(security.KEY_ENV, key_value)
    with pytest.raises(security.KeyConfigurationError):
        create(db, now=700)
    with db.read() as conn:
        with pytest.raises(security.KeyConfigurationError):
            credentials.get_credential_secret(conn, 1, pending['credential_id'], now=101)
    with pytest.raises(security.KeyConfigurationError):
        activate(db, pending)
    assert rows(db) == before


def test_wrong_key_and_tampered_ciphertext_fail_closed(db, monkeypatch):
    pending = create(db)
    before = rows(db)
    monkeypatch.setenv(security.KEY_ENV, base64.b64encode(bytes(reversed(range(32)))).decode())
    with pytest.raises(security.SecretDecryptionError):
        activate(db, pending)
    assert rows(db) == before
    monkeypatch.setenv(security.KEY_ENV, base64.b64encode(bytes(range(32))).decode())
    ciphertext = before['totp_credentials'][0]['secret_ciphertext']
    with db.write() as conn:
        conn.execute('UPDATE totp_credentials SET secret_ciphertext=?',
                     (bytes([ciphertext[0] ^ 1]) + ciphertext[1:],))
    with db.read() as conn:
        with pytest.raises(security.SecretDecryptionError):
            credentials.get_credential_secret(conn, 1, pending['credential_id'], now=101)


def test_copying_ciphertext_between_accounts_or_credentials_breaks_aad(db):
    alice, bob = create(db, 1), create(db, 2)
    alice_row = rows(db)['totp_credentials'][0]
    with db.write() as conn:
        conn.execute('UPDATE totp_credentials SET secret_ciphertext=?,secret_nonce=?,encryption_key_id=? WHERE id=?',
                     (alice_row['secret_ciphertext'], alice_row['secret_nonce'], alice_row['encryption_key_id'], bob['credential_id']))
    with db.read() as conn:
        with pytest.raises(security.SecretDecryptionError):
            credentials.get_credential_secret(conn, 2, bob['credential_id'], now=101)
        assert credentials.get_credential_secret(conn, 1, alice['credential_id'], now=101) == alice['secret']


@pytest.mark.parametrize('operation', ['create', 'activate', 'revoke', 'replace_expired'])
def test_late_failure_rolls_back_credential_and_audit_changes(db, operation):
    pending = None if operation == 'create' else create(db)
    if operation == 'revoke':
        activate(db, pending)
    before = rows(db)
    with db.write() as conn:
        conn.execute("CREATE TRIGGER reject_audit BEFORE INSERT ON security_events "
                     "BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END")
    with pytest.raises(sqlite3.IntegrityError, match='audit unavailable'):
        if operation == 'create':
            create(db)
        elif operation == 'replace_expired':
            create(db, now=700)
        elif operation == 'activate':
            activate(db, pending)
        else:
            with db.write() as conn:
                credentials.revoke_credential(conn, 1, pending['credential_id'], now=102)
    assert rows(db) == before


def test_mutations_require_an_explicit_transaction(db):
    pending = create(db)
    with db.read() as conn:
        for operation in [
            lambda: credentials.create_pending_credential(conn, 2, SETUP_HASH, now=101),
            lambda: credentials.activate_credential(conn, 1, pending['credential_id'], SETUP_HASH, '000000', now=101),
            lambda: credentials.revoke_credential(conn, 1, pending['credential_id'], now=101),
        ]:
            with pytest.raises(RuntimeError, match='Database.write'):
                operation()


def test_concurrent_creations_keep_one_current_credential(db):
    def run(_):
        try:
            return create(db)['state']
        except BusinessError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(run, range(2))) == ['PENDING', 'totp_enrollment_pending']
    assert len(rows(db)['totp_credentials']) == 1


def test_concurrent_activation_occurs_once(db):
    pending = create(db)

    def run(_):
        try:
            return activate(db, pending)['state']
        except BusinessError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(run, range(2))) == ['ACTIVE', 'invalid_state_transition']
    assert [row['event'] for row in rows(db)['security_events']].count('TOTP_ACTIVATED') == 1


@pytest.mark.parametrize('setup_hash', [None, 'session', 'a' * 63, 'g' * 64])
def test_invalid_setup_hash_never_writes_a_credential(db, setup_hash):
    with pytest.raises(ValueError, match='setup token hash'):
        with db.write() as conn:
            credentials.create_pending_credential(conn, 1, setup_hash, now=100)
    assert rows(db)['totp_credentials'] == []
