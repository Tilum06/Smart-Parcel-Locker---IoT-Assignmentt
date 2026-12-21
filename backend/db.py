"""SQLite connections and forward-only, transactional schema migrations."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Iterator

SCHEMA = """
CREATE TABLE rooms (
 id INTEGER PRIMARY KEY, room_code TEXT NOT NULL UNIQUE
 CHECK(length(room_code)>0 AND room_code NOT GLOB '*[^0-9]*'));
CREATE TABLE residents (
 id INTEGER PRIMARY KEY, room_id INTEGER NOT NULL REFERENCES rooms(id),
 phone TEXT NOT NULL, UNIQUE(room_id, phone));
CREATE TABLE accounts (
 id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('ADMIN','RESIDENT','KIOSK')),
 resident_id INTEGER UNIQUE REFERENCES residents(id),
 CHECK((role='RESIDENT' AND resident_id IS NOT NULL) OR
       (role!='RESIDENT' AND resident_id IS NULL)));
CREATE TABLE auth_sessions (
 token_hash TEXT PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id),
 expires_at REAL NOT NULL);
CREATE TABLE lockers (
 id TEXT PRIMARY KEY, size TEXT NOT NULL CHECK(size IN ('S','M')),
 state TEXT NOT NULL CHECK(state IN ('AVAILABLE','RESERVED','DEPOSITING','OCCUPIED',
 'COLLECTING','UNKNOWN','FAULT','MAINTENANCE')),
 online INTEGER NOT NULL CHECK(online IN (0,1)), node_id INTEGER NOT NULL,
 boot_id TEXT, last_sequence INTEGER NOT NULL DEFAULT -1,
 last_observed_at REAL NOT NULL DEFAULT 0);
CREATE TABLE parcels (
 id TEXT PRIMARY KEY, resident_id INTEGER NOT NULL REFERENCES residents(id),
 requested_size TEXT NOT NULL CHECK(requested_size IN ('S','M')),
 status TEXT NOT NULL CHECK(status IN ('CREATED','DEPOSITING','STORED',
 'PICKUP_PENDING','COMPLETED','CANCELLED','EXCEPTION')), created_at REAL NOT NULL);
CREATE TABLE transactions (
 id TEXT PRIMARY KEY, parcel_id TEXT NOT NULL REFERENCES parcels(id),
 locker_id TEXT NOT NULL REFERENCES lockers(id),
 kind TEXT NOT NULL CHECK(kind IN ('DEPOSIT','PICKUP')),
 status TEXT NOT NULL CHECK(status IN ('PENDING','COMPLETED','EXCEPTION')),
 active INTEGER NOT NULL CHECK(active IN (0,1)), confirmed INTEGER NOT NULL DEFAULT 0
 CHECK(confirmed IN (0,1)), created_at REAL NOT NULL, boot_id TEXT,
 opened_sequence INTEGER, closed_sequence INTEGER, closed_at REAL, locked_sequence INTEGER,
 CHECK((status='COMPLETED' AND active=0) OR (status!='COMPLETED' AND active=1)));
CREATE UNIQUE INDEX one_active_locker ON transactions(locker_id) WHERE active=1;
CREATE UNIQUE INDEX one_active_parcel ON transactions(parcel_id) WHERE active=1;
CREATE TABLE commands (
 id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL REFERENCES transactions(id),
 action TEXT NOT NULL CHECK(action IN ('UNLOCK','LOCK')),
 status TEXT NOT NULL CHECK(status IN ('PENDING','APPLIED','ERROR')),
 created_at REAL NOT NULL, UNIQUE(transaction_id,action));
CREATE TABLE event_logs (
 id INTEGER PRIMARY KEY, parcel_id TEXT REFERENCES parcels(id),
 transaction_id TEXT REFERENCES transactions(id), locker_id TEXT REFERENCES lockers(id),
 event TEXT NOT NULL, old_state TEXT, new_state TEXT, created_at REAL NOT NULL);
CREATE TABLE device_events (
 event_id TEXT PRIMARY KEY, payload_hash TEXT NOT NULL,
 transaction_id TEXT NOT NULL REFERENCES transactions(id), received_at REAL NOT NULL);
CREATE TABLE request_records (
 actor_id INTEGER NOT NULL REFERENCES accounts(id), request_id TEXT NOT NULL,
 operation TEXT NOT NULL, payload_hash TEXT NOT NULL, response TEXT NOT NULL,
 PRIMARY KEY(actor_id,request_id));
CREATE TABLE kiosk_sessions (
 id TEXT PRIMARY KEY, code_hash TEXT NOT NULL, kiosk_id INTEGER NOT NULL REFERENCES accounts(id),
 parcel_id TEXT NOT NULL REFERENCES parcels(id), resident_id INTEGER NOT NULL REFERENCES residents(id),
 expires_at REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0 CHECK(used IN (0,1)),
 attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts>=0));
INSERT INTO lockers(id,size,state,online,node_id) VALUES
 ('L01','S','AVAILABLE',0,2), ('L02','M','AVAILABLE',0,2);
"""


SCHEMA_VERSION = 4

# Additive migration only. No credentials, secrets or authorization grants are seeded.
# Rate-limit bucket keys reserve scoped keyed digests, never raw room codes or OTPs.
# Digest generation and account/kiosk role checks belong to the future security services.
MIGRATION_V2 = """
CREATE TABLE totp_credentials (
 id TEXT PRIMARY KEY NOT NULL,
 account_id INTEGER NOT NULL REFERENCES accounts(id),
 state TEXT NOT NULL CHECK(state IN ('PENDING','ACTIVE','REVOKED','EXPIRED')),
 secret_ciphertext BLOB, secret_nonce BLOB, encryption_key_id TEXT,
 created_at INTEGER NOT NULL CHECK(created_at>=0),
 pending_expires_at INTEGER CHECK(pending_expires_at>created_at),
 activated_at INTEGER CHECK(activated_at>=created_at),
 revoked_at INTEGER CHECK(revoked_at>=created_at),
 last_accepted_step INTEGER CHECK(last_accepted_step>=0),
 setup_token_hash TEXT CHECK(length(setup_token_hash)=64 AND setup_token_hash NOT GLOB '*[^0-9a-f]*'),
 CHECK((state IN ('PENDING','ACTIVE') AND
        typeof(secret_ciphertext)='blob' AND length(secret_ciphertext)>=16 AND
        typeof(secret_nonce)='blob' AND length(secret_nonce)=12 AND
        encryption_key_id IS NOT NULL AND length(encryption_key_id)>0) OR
       (state IN ('REVOKED','EXPIRED') AND secret_ciphertext IS NULL AND
        secret_nonce IS NULL AND encryption_key_id IS NULL)),
 CHECK(state!='PENDING' OR (pending_expires_at IS NOT NULL AND setup_token_hash IS NOT NULL)),
 CHECK(state!='ACTIVE' OR activated_at IS NOT NULL),
 CHECK(state!='REVOKED' OR revoked_at IS NOT NULL));
CREATE UNIQUE INDEX one_current_totp_credential ON totp_credentials(account_id)
 WHERE state IN ('PENDING','ACTIVE');
CREATE INDEX totp_credentials_account_created ON totp_credentials(account_id,created_at);
CREATE INDEX totp_credentials_pending_expiry ON totp_credentials(pending_expires_at)
 WHERE state='PENDING';
CREATE TABLE pickup_authorizations (
 id TEXT PRIMARY KEY NOT NULL,
 token_hash TEXT NOT NULL UNIQUE CHECK(length(token_hash)=64 AND token_hash NOT GLOB '*[^0-9a-f]*'),
 credential_id TEXT NOT NULL REFERENCES totp_credentials(id),
 resident_id INTEGER NOT NULL REFERENCES residents(id),
 room_id INTEGER NOT NULL REFERENCES rooms(id),
 kiosk_id INTEGER NOT NULL REFERENCES accounts(id),
 created_at INTEGER NOT NULL CHECK(created_at>=0),
 expires_at INTEGER NOT NULL CHECK(expires_at>created_at),
 state TEXT NOT NULL CHECK(state IN ('ISSUED','CONSUMED','REVOKED','EXPIRED')),
 consumed_at INTEGER,
 transaction_id TEXT UNIQUE REFERENCES transactions(id),
 CHECK((state='CONSUMED' AND consumed_at IS NOT NULL AND transaction_id IS NOT NULL
        AND consumed_at>=created_at AND consumed_at<expires_at) OR
       (state!='CONSUMED' AND consumed_at IS NULL AND transaction_id IS NULL)));
CREATE INDEX pickup_authorizations_credential_state_expiry
 ON pickup_authorizations(credential_id,state,expires_at);
CREATE INDEX pickup_authorizations_kiosk_state_expiry
 ON pickup_authorizations(kiosk_id,state,expires_at);
CREATE TABLE security_rate_limits (
 bucket_key TEXT PRIMARY KEY NOT NULL
 CHECK(length(bucket_key)=64 AND bucket_key NOT GLOB '*[^0-9a-f]*'),
 scope TEXT NOT NULL CHECK(scope IN ('ROOM','KIOSK','CREDENTIAL_MANAGEMENT')),
 window_started_at INTEGER NOT NULL CHECK(window_started_at>=0),
 failure_count INTEGER NOT NULL DEFAULT 0 CHECK(failure_count>=0),
 blocked_until INTEGER NOT NULL DEFAULT 0 CHECK(blocked_until>=0),
 updated_at INTEGER NOT NULL CHECK(updated_at>=window_started_at));
CREATE INDEX security_rate_limits_updated ON security_rate_limits(updated_at);
CREATE TABLE security_request_records (
 actor_id INTEGER NOT NULL REFERENCES accounts(id),
 request_id TEXT NOT NULL CHECK(length(request_id) BETWEEN 1 AND 128),
 operation TEXT NOT NULL CHECK(length(operation)>0),
 payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64 AND payload_hash NOT GLOB '*[^0-9a-f]*'),
 fingerprint_key_id TEXT NOT NULL CHECK(length(fingerprint_key_id)>0),
 http_status INTEGER NOT NULL CHECK(http_status BETWEEN 200 AND 599),
 response TEXT NOT NULL,
 response_ciphertext BLOB, response_nonce BLOB, encryption_key_id TEXT,
 created_at INTEGER NOT NULL CHECK(created_at>=0),
 expires_at INTEGER NOT NULL CHECK(expires_at>created_at),
 private_expires_at INTEGER,
 PRIMARY KEY(actor_id,request_id),
 CHECK((response_ciphertext IS NULL AND response_nonce IS NULL AND
        encryption_key_id IS NULL AND private_expires_at IS NULL) OR
       (typeof(response_ciphertext)='blob' AND length(response_ciphertext)>=16 AND
        typeof(response_nonce)='blob' AND length(response_nonce)=12 AND
        encryption_key_id IS NOT NULL AND length(encryption_key_id)>0 AND
        private_expires_at IS NOT NULL AND private_expires_at>created_at AND
        private_expires_at<=expires_at)));
CREATE INDEX security_request_records_expiry ON security_request_records(expires_at);
CREATE TABLE security_events (
 id INTEGER PRIMARY KEY,
 created_at INTEGER NOT NULL CHECK(created_at>=0),
 event TEXT NOT NULL CHECK(length(event) BETWEEN 1 AND 80 AND event NOT GLOB '*[^A-Z0-9_]*'),
 reason TEXT CHECK(length(reason) BETWEEN 1 AND 80 AND reason NOT GLOB '*[^A-Z0-9_]*'),
 actor_id INTEGER REFERENCES accounts(id), account_id INTEGER REFERENCES accounts(id),
 credential_id TEXT REFERENCES totp_credentials(id),
 authorization_id TEXT REFERENCES pickup_authorizations(id),
 transaction_id TEXT REFERENCES transactions(id));
CREATE INDEX security_events_created ON security_events(created_at,id);
CREATE INDEX security_events_account_created ON security_events(account_id,created_at);
"""


MIGRATION_V3 = """
CREATE TABLE pickup_intents (
 resident_id INTEGER PRIMARY KEY REFERENCES residents(id),
 parcel_id TEXT NOT NULL REFERENCES parcels(id),
 credential_id TEXT NOT NULL REFERENCES totp_credentials(id),
 selected_step INTEGER NOT NULL,
 expires_at INTEGER NOT NULL,
 used INTEGER NOT NULL DEFAULT 0 CHECK(used IN (0,1)));
ALTER TABLE pickup_authorizations ADD COLUMN selected_parcel_id TEXT REFERENCES parcels(id);
"""


class Database:
    def __init__(self, path: str) -> None:
        self.path = path

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA busy_timeout=15000')
        return conn

    def initialize(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = self.connect()
        try:
            # SQLite requires FK enforcement off outside the transaction when
            # rebuilding a referenced table. Validate every reference before commit.
            conn.execute('PRAGMA foreign_keys=OFF')
            conn.execute('BEGIN IMMEDIATE')
            version = conn.execute('PRAGMA user_version').fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError('Database schema is newer than this application')
            if version < 0:
                raise RuntimeError('Unsupported database schema version')
            for target, schema in ((1, SCHEMA), (2, MIGRATION_V2), (3, MIGRATION_V3)):
                if version < target:
                    # execute individually: executescript would implicitly commit BEGIN.
                    for statement in schema.split(';'):
                        if statement.strip():
                            conn.execute(statement)
                    conn.execute(f'PRAGMA user_version={target}')
            if version < 4:
                self._migrate_v4(conn)
                conn.execute('PRAGMA user_version=4')
            if conn.execute('PRAGMA foreign_key_check').fetchone():
                raise RuntimeError('Database foreign key check failed')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute('PRAGMA foreign_keys=ON')
            conn.close()

    @staticmethod
    def _migrate_v4(conn: sqlite3.Connection) -> None:
        """Preserve failed transactions while allowing explicit cancellation."""
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='transactions'").fetchone()[0]
        old_status = "status IN ('PENDING','COMPLETED','EXCEPTION')"
        old_active = "(status='COMPLETED' AND active=0) OR (status!='COMPLETED' AND active=1)"
        if old_status not in sql or old_active not in sql:
            raise RuntimeError('Unsupported transactions schema for migration')
        objects = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='transactions' "
                               "AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
        rebuilt = sql.replace('CREATE TABLE transactions', 'CREATE TABLE transactions_v4', 1)
        if rebuilt == sql:
            raise RuntimeError('Unsupported transactions table declaration')
        rebuilt = rebuilt.replace(old_status, "status IN ('PENDING','COMPLETED','EXCEPTION','CANCELLED')")
        rebuilt = rebuilt.replace(old_active, "(status IN ('COMPLETED','CANCELLED') AND active=0) OR "
                                  "(status IN ('PENDING','EXCEPTION') AND active=1)")
        conn.execute(rebuilt)
        conn.execute('INSERT INTO transactions_v4 SELECT * FROM transactions')
        conn.execute('DROP TABLE transactions')
        conn.execute('ALTER TABLE transactions_v4 RENAME TO transactions')
        for row in objects:
            conn.execute(row[0])

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            conn.execute('BEGIN IMMEDIATE')
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()
