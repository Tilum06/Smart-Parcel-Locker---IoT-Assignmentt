"""Schema-only tests: encrypted fields contain synthetic bytes, never TOTP secrets."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

import backend.db as db_module
from backend.db import Database, SCHEMA, SCHEMA_VERSION


V2_TABLES = {
    'totp_credentials', 'pickup_authorizations', 'security_rate_limits',
    'security_request_records', 'security_events',
}


def insert(conn, table, **values):
    columns = ','.join(values)
    placeholders = ','.join('?' for _ in values)
    conn.execute(f'INSERT INTO {table} ({columns}) VALUES ({placeholders})', tuple(values.values()))


def credential(conn, **overrides):
    values = dict(id='credential-1', account_id=1, state='PENDING',
                  secret_ciphertext=bytes(32), secret_nonce=bytes(12), encryption_key_id='test-key',
                  created_at=100, pending_expires_at=700, setup_token_hash='a' * 64)
    insert(conn, 'totp_credentials', **(values | overrides))


def authorization(conn, **overrides):
    values = dict(id='authorization-1', token_hash='b' * 64, credential_id='credential-1',
                  resident_id=1, room_id=1, kiosk_id=2, created_at=100, expires_at=220, state='ISSUED')
    insert(conn, 'pickup_authorizations', **(values | overrides))


def request_record(conn, **overrides):
    values = dict(actor_id=1, request_id='request-1', operation='totp_enrollment',
                  payload_hash='c' * 64, fingerprint_key_id='test-mac-key', http_status=201,
                  response='{}', created_at=100, expires_at=86500)
    insert(conn, 'security_request_records', **(values | overrides))


def rate_limit(conn, **overrides):
    # Future services must supply a scoped keyed digest, not a room code or OTP.
    values = dict(bucket_key='d' * 64, scope='ROOM', window_started_at=100, updated_at=100)
    insert(conn, 'security_rate_limits', **(values | overrides))


def security_event(conn, **overrides):
    values = dict(created_at=100, event='TOTP_ENROLLMENT_CREATED')
    insert(conn, 'security_events', **(values | overrides))


def snapshot(conn):
    objects = [tuple(row) for row in conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name")]
    tables = [row['name'] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    rows = {table: [tuple(row) for row in conn.execute(f'SELECT * FROM {table} ORDER BY rowid')]
            for table in tables}
    return objects, rows


@pytest.fixture
def v1_db(tmp_path):
    db = Database(str(tmp_path / 'legacy.sqlite3'))
    with db.write() as conn:
        for statement in SCHEMA.split(';'):
            if statement.strip():
                conn.execute(statement)
        conn.execute('PRAGMA user_version=1')
        conn.execute("INSERT INTO rooms VALUES (1,'001')")
        conn.execute("INSERT INTO residents VALUES (1,1,'0000000001')")
        conn.execute("INSERT INTO residents VALUES (2,1,'0000000002')")
        conn.execute("INSERT INTO accounts VALUES (1,'alice','legacy-hash','RESIDENT',1)")
        conn.execute("INSERT INTO accounts VALUES (2,'kiosk','legacy-hash','KIOSK',NULL)")
        conn.execute("INSERT INTO accounts VALUES (3,'bob','legacy-hash','RESIDENT',2)")
        conn.execute("INSERT INTO auth_sessions VALUES ('legacy-token-hash',1,9999999999)")
        conn.execute("UPDATE lockers SET state='OCCUPIED',online=1,boot_id='legacy-boot',"
                     "last_sequence=9,last_observed_at=100 WHERE id='L01'")
        conn.execute("UPDATE lockers SET state='RESERVED',online=1 WHERE id='L02'")
        conn.execute("INSERT INTO parcels VALUES ('stored',1,'S','STORED',10)")
        conn.execute("INSERT INTO parcels VALUES ('reserved',2,'M','CREATED',20)")
        conn.execute('INSERT INTO transactions(id,parcel_id,locker_id,kind,status,active,confirmed,created_at) '
                     "VALUES ('completed','stored','L01','DEPOSIT','COMPLETED',0,1,10)")
        conn.execute('INSERT INTO transactions(id,parcel_id,locker_id,kind,status,active,created_at) '
                     "VALUES ('pending','reserved','L02','DEPOSIT','PENDING',1,20)")
        conn.execute("INSERT INTO commands VALUES ('done-command','completed','LOCK','APPLIED',11)")
        conn.execute("INSERT INTO commands VALUES ('pending-command','pending','UNLOCK','PENDING',20)")
        conn.execute('INSERT INTO event_logs(parcel_id,transaction_id,locker_id,event,created_at) '
                     "VALUES ('stored','completed','L01','USER_CONFIRMED',11)")
        conn.execute("INSERT INTO device_events VALUES ('device-event','legacy-payload-hash','completed',11)")
        conn.execute("INSERT INTO request_records VALUES (2,'legacy-request','deposit','legacy-fingerprint','{}')")
        conn.execute('INSERT INTO kiosk_sessions(id,code_hash,kiosk_id,parcel_id,resident_id,expires_at,attempts) '
                     "VALUES ('legacy-session','legacy-code-hash',2,'stored',1,9999999999,3)")
        # Extensions and their indexes must also survive the additive migration.
        conn.execute('CREATE TABLE legacy_extension (value TEXT NOT NULL)')
        conn.execute('CREATE UNIQUE INDEX legacy_extension_value ON legacy_extension(value)')
        conn.execute("INSERT INTO legacy_extension VALUES ('preserve-me')")
    return db


@pytest.fixture
def v2_db(v1_db):
    v1_db.initialize()
    return v1_db


def test_fresh_database_initializes_v2_without_security_data(tmp_path):
    db = Database(str(tmp_path / 'nested' / 'fresh.sqlite3'))
    db.initialize()
    with db.read() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
        assert conn.execute('PRAGMA foreign_keys').fetchone()[0] == 1
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
        assert [tuple(row) for row in conn.execute('SELECT id,size,online FROM lockers ORDER BY id')] == [
            ('L01', 'S', 0), ('L02', 'M', 0)]
        for table in V2_TABLES:
            assert conn.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 0


def test_migration_preserves_every_v1_record_table_and_index(v1_db):
    with v1_db.read() as conn:
        old_objects, old_rows = snapshot(conn)
    v1_db.initialize()
    with v1_db.read() as conn:
        new_objects, new_rows = snapshot(conn)
        # v4 expands the transactions CHECKs; every other object is preserved.
        assert {obj for obj in old_objects if obj[1] != 'transactions'} <= set(new_objects)
        assert set(new_rows) - set(old_rows) == V2_TABLES | {'pickup_intents'}
        assert all(new_rows[table] == rows for table, rows in old_rows.items())
        assert all(new_rows[table] == [] for table in V2_TABLES)
        assert conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
        # Legacy active reservation and command uniqueness remain enforced.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute('INSERT INTO transactions(id,parcel_id,locker_id,kind,status,active,created_at) '
                         "VALUES ('duplicate','reserved','L02','DEPOSIT','PENDING',1,30)")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO commands VALUES ('duplicate','pending','UNLOCK','PENDING',30)")


def test_repeated_initialization_preserves_v2_records_and_schema(v2_db):
    with v2_db.write() as conn:
        credential(conn)
        authorization(conn)
        rate_limit(conn, failure_count=3, blocked_until=400)
        request_record(conn)
        security_event(conn, actor_id=1, account_id=1, credential_id='credential-1',
                       authorization_id='authorization-1', transaction_id='completed')
        before = snapshot(conn)
    v2_db.initialize()
    v2_db.initialize()
    with v2_db.read() as conn:
        assert snapshot(conn) == before


def test_concurrent_initialization_migrates_once(v1_db):
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: v1_db.initialize(), range(2)))
    with v1_db.read() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
        assert conn.execute('SELECT count(*) FROM lockers').fetchone()[0] == 2
        assert conn.execute('SELECT count(*) FROM parcels').fetchone()[0] == 2


@pytest.mark.parametrize('version', [SCHEMA_VERSION + 1, 99, -1])
def test_unsupported_schema_is_rejected_without_changes(v1_db, version):
    with v1_db.write() as conn:
        conn.execute(f'PRAGMA user_version={version}')
        before = snapshot(conn)
    with pytest.raises(RuntimeError, match='schema'):
        v1_db.initialize()
    with v1_db.read() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == version
        assert snapshot(conn) == before


@pytest.mark.parametrize('fresh', [False, True])
def test_failure_rolls_back_all_ddl_data_and_version(v1_db, tmp_path, monkeypatch, fresh):
    db = Database(str(tmp_path / 'fresh-failure.sqlite3')) if fresh else v1_db
    with db.read() as conn:
        before = snapshot(conn)
        version = conn.execute('PRAGMA user_version').fetchone()[0]
    monkeypatch.setattr(db_module, 'MIGRATION_V2', db_module.MIGRATION_V2 +
                        '\nCREATE TABLE rollback_marker (id INTEGER); INSERT INTO missing_table VALUES (1);')
    with pytest.raises(sqlite3.OperationalError, match='missing_table'):
        db.initialize()
    with db.read() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == version
        assert snapshot(conn) == before
    monkeypatch.undo()
    db.initialize()
    with db.read() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION


def test_existing_v2_name_conflict_is_not_silently_accepted(v1_db):
    with v1_db.write() as conn:
        conn.execute('CREATE TABLE pickup_authorizations (legacy_value TEXT)')
        conn.execute("INSERT INTO pickup_authorizations VALUES ('keep-this')")
        before = snapshot(conn)
    with pytest.raises(sqlite3.OperationalError, match='already exists'):
        v1_db.initialize()
    with v1_db.read() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 1
        assert snapshot(conn) == before


def test_credential_partial_unique_index_and_history(v2_db):
    with v2_db.write() as conn:
        credential(conn)
        credential(conn, id='other-resident', account_id=3)
        with pytest.raises(sqlite3.IntegrityError):
            credential(conn, id='second-pending')
        with pytest.raises(sqlite3.IntegrityError):
            credential(conn, id='second-active', state='ACTIVE', activated_at=101)
        conn.execute("UPDATE totp_credentials SET state='ACTIVE',activated_at=101,last_accepted_step=3 "
                     "WHERE id='credential-1'")
        with pytest.raises(sqlite3.IntegrityError):
            credential(conn, id='replacement-before-revoke')
        conn.execute("UPDATE totp_credentials SET state='REVOKED',revoked_at=102,secret_ciphertext=NULL,"
                     "secret_nonce=NULL,encryption_key_id=NULL WHERE id='credential-1'")
        credential(conn, id='replacement')
        credential(conn, id='expired', state='EXPIRED', secret_ciphertext=None,
                   secret_nonce=None, encryption_key_id=None)


@pytest.mark.parametrize('overrides', [
    {'id': None}, {'account_id': None}, {'state': 'INVALID'}, {'created_at': -1},
    {'last_accepted_step': -1}, {'pending_expires_at': None}, {'pending_expires_at': 100},
    {'setup_token_hash': None}, {'setup_token_hash': 'raw-token'},
    {'secret_ciphertext': None}, {'secret_ciphertext': 'plaintext'}, {'secret_ciphertext': b'short'},
    {'secret_nonce': bytes(11)}, {'encryption_key_id': ''},
    {'state': 'ACTIVE'}, {'state': 'REVOKED', 'revoked_at': 101}, {'state': 'EXPIRED'},
])
def test_credential_checks(v2_db, overrides):
    with v2_db.write() as conn, pytest.raises(sqlite3.IntegrityError):
        credential(conn, **overrides)


@pytest.mark.parametrize('factory,field', [
    (credential, 'account_id'), (authorization, 'credential_id'),
    (authorization, 'resident_id'), (authorization, 'room_id'), (authorization, 'kiosk_id'),
    (authorization, 'transaction_id'), (request_record, 'actor_id'),
    (security_event, 'actor_id'), (security_event, 'account_id'),
    (security_event, 'credential_id'), (security_event, 'authorization_id'),
    (security_event, 'transaction_id'),
])
def test_all_new_foreign_keys(v2_db, factory, field):
    with v2_db.write() as conn:
        if factory != credential:
            credential(conn)
        overrides = {field: 'missing'}
        if factory == authorization and field == 'transaction_id':
            overrides.update(state='CONSUMED', consumed_at=101)
        with pytest.raises(sqlite3.IntegrityError, match='FOREIGN KEY'):
            factory(conn, **overrides)


def test_authorization_unique_token_and_single_transaction(v2_db):
    with v2_db.write() as conn:
        credential(conn)
        authorization(conn)
        with pytest.raises(sqlite3.IntegrityError):
            authorization(conn, id='duplicate-token')
        conn.execute("UPDATE pickup_authorizations SET state='CONSUMED',consumed_at=101,"
                     "transaction_id='completed' WHERE id='authorization-1'")
        with pytest.raises(sqlite3.IntegrityError):
            authorization(conn, id='duplicate-transaction', token_hash='e' * 64,
                          state='CONSUMED', consumed_at=102, transaction_id='completed')
        with pytest.raises(sqlite3.IntegrityError, match='FOREIGN KEY'):
            conn.execute("DELETE FROM totp_credentials WHERE id='credential-1'")


@pytest.mark.parametrize('overrides', [
    {'state': 'INVALID'}, {'expires_at': 100}, {'token_hash': 'raw-token'},
    {'state': 'CONSUMED'}, {'consumed_at': 101}, {'transaction_id': 'completed'},
    {'state': 'CONSUMED', 'consumed_at': 99, 'transaction_id': 'completed'},
    {'state': 'CONSUMED', 'consumed_at': 220, 'transaction_id': 'completed'},
])
def test_authorization_checks(v2_db, overrides):
    with v2_db.write() as conn:
        credential(conn)
        with pytest.raises(sqlite3.IntegrityError):
            authorization(conn, **overrides)


@pytest.mark.parametrize('overrides', [
    {'bucket_key': '001'}, {'bucket_key': 'room:001'}, {'bucket_key': '050471'},
    {'bucket_key': 'f' * 63}, {'bucket_key': 'z' * 64}, {'scope': 'INVALID'},
    {'failure_count': -1}, {'blocked_until': -1}, {'updated_at': 99},
])
def test_rate_limit_keys_and_counters(v2_db, overrides):
    with v2_db.write() as conn, pytest.raises(sqlite3.IntegrityError):
        rate_limit(conn, **overrides)


def test_security_requests_scoped_uniqueness_and_encrypted_payload(v2_db):
    with v2_db.write() as conn:
        request_record(conn)
        with pytest.raises(sqlite3.IntegrityError):
            request_record(conn)
        request_record(conn, actor_id=3, response_ciphertext=bytes(32), response_nonce=bytes(12),
                       encryption_key_id='test-key', private_expires_at=700)
        # Private material may be cleared while keeping non-sensitive retry metadata.
        conn.execute('UPDATE security_request_records SET response_ciphertext=NULL,response_nonce=NULL,'
                     'encryption_key_id=NULL,private_expires_at=NULL WHERE actor_id=3')


@pytest.mark.parametrize('overrides', [
    {'request_id': ''}, {'payload_hash': '050471'}, {'fingerprint_key_id': ''},
    {'http_status': 199}, {'http_status': 600}, {'expires_at': 100},
    {'response_ciphertext': bytes(32)}, {'response_nonce': bytes(12)},
    {'encryption_key_id': 'test-key'}, {'private_expires_at': 700},
    {'response_ciphertext': bytes(32), 'response_nonce': bytes(12),
     'encryption_key_id': 'test-key', 'private_expires_at': 86501},
])
def test_security_request_checks(v2_db, overrides):
    with v2_db.write() as conn, pytest.raises(sqlite3.IntegrityError):
        request_record(conn, **overrides)


@pytest.mark.parametrize('overrides', [
    {'event': ''}, {'event': 'room:001'}, {'reason': 'raw sensitive input'}, {'created_at': -1},
])
def test_security_event_checks(v2_db, overrides):
    with v2_db.write() as conn, pytest.raises(sqlite3.IntegrityError):
        security_event(conn, **overrides)
