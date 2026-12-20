"""Internal resident TOTP credential storage using schema v2 and caller transactions.

Call mutations inside Database.write(); exceptions must propagate to its rollback.
Account IDs and SHA256 setup-token hashes must come from trusted backend callers,
not client claims. This layer does not authenticate HTTP sessions or passwords.
Only create_pending_credential returns an enrollment secret; get_credential_secret
is internal-only. Status and audit records never contain secrets or OTPs.

Pending expiry is enforced on reads without writing. A replacement enrollment retires
and clears an expired pending row atomically. No background cleanup, kiosk verification,
pickup authorization, request idempotency or rate limiting is implemented here.
"""
import hmac
import re
import sqlite3
import time
import uuid

from . import security, totp
from .state import BusinessError


PENDING_TTL_SECONDS = 600
_MAX_TIMESTAMP = (1 << 63) - 1


def _now_seconds(now: int | float | None) -> int:
    value = time.time() if now is None else now
    totp.time_step(value)  # Reuse finite, nonnegative Unix-time validation.
    result = int(value)
    if result > _MAX_TIMESTAMP - PENDING_TTL_SECONDS:
        raise ValueError('Invalid credential timestamp')
    return result


def _require_transaction(conn: sqlite3.Connection) -> None:
    if not conn.in_transaction:
        raise RuntimeError('Credential mutations require Database.write()')


def _resident(conn: sqlite3.Connection, account_id: int) -> None:
    if type(account_id) is not int or not 0 < account_id < 1 << 63:
        raise ValueError('Invalid account ID')
    account = conn.execute('SELECT role,resident_id FROM accounts WHERE id=?', (account_id,)).fetchone()
    if account is None:
        raise BusinessError(404, 'account_not_found')
    if account['role'] != 'RESIDENT' or account['resident_id'] is None:
        raise BusinessError(403, 'role_forbidden')


def _setup_hash(value: str) -> str:
    if not isinstance(value, str) or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        raise ValueError('Invalid setup token hash')
    return value


def _owned(conn: sqlite3.Connection, account_id: int, credential_id: str) -> sqlite3.Row:
    if not isinstance(credential_id, str) or not credential_id:
        raise ValueError('Invalid credential ID')
    row = conn.execute('SELECT * FROM totp_credentials WHERE id=? AND account_id=?',
                       (credential_id, account_id)).fetchone()
    if row is None:
        raise BusinessError(404, 'credential_not_found')
    return row


def _status(row: sqlite3.Row, now: int) -> dict:
    state = row['state']
    if state == 'PENDING' and now >= row['pending_expires_at']:
        state = 'EXPIRED'
    return {
        'credential_id': row['id'], 'account_id': row['account_id'], 'state': state,
        'created_at': row['created_at'], 'pending_expires_at': row['pending_expires_at'],
        'activated_at': row['activated_at'], 'revoked_at': row['revoked_at'],
    }


def _event(conn: sqlite3.Connection, account_id: int, credential_id: str, event: str, now: int) -> None:
    conn.execute('INSERT INTO security_events(created_at,event,actor_id,account_id,credential_id) '
                 'VALUES (?,?,?,?,?)', (now, event, account_id, account_id, credential_id))


def _decrypt(row: sqlite3.Row) -> str:
    encrypted = security.EncryptedSecret(ciphertext=row['secret_ciphertext'], nonce=row['secret_nonce'],
                                         key_id=row['encryption_key_id'])
    return security.decrypt_secret(encrypted, account_id=row['account_id'], credential_id=row['id'])


def _require_pending(row: sqlite3.Row, now: int) -> None:
    if row['state'] == 'EXPIRED' or (row['state'] == 'PENDING' and now >= row['pending_expires_at']):
        raise BusinessError(410, 'enrollment_expired')
    if row['state'] != 'PENDING' or now < row['created_at']:
        raise BusinessError(409, 'invalid_state_transition')


def create_pending_credential(conn: sqlite3.Connection, account_id: int, setup_token_hash: str,
                              *, now: int | float | None = None) -> dict:
    """Return safe metadata plus a fresh secret, encrypted before any INSERT."""
    _require_transaction(conn)
    timestamp = _now_seconds(now)
    _resident(conn, account_id)
    setup_token_hash = _setup_hash(setup_token_hash)
    current = conn.execute("SELECT * FROM totp_credentials WHERE account_id=? AND state IN ('PENDING','ACTIVE')",
                           (account_id,)).fetchone()
    if current is not None:
        if current['state'] == 'ACTIVE':
            raise BusinessError(409, 'totp_already_active')
        if timestamp < current['pending_expires_at']:
            raise BusinessError(409, 'totp_enrollment_pending')

    credential_id = str(uuid.uuid4())
    secret = totp.generate_secret()
    encrypted = security.encrypt_secret(secret, account_id=account_id, credential_id=credential_id)
    if current is not None:
        conn.execute("UPDATE totp_credentials SET state='EXPIRED',secret_ciphertext=NULL,secret_nonce=NULL,"
                     'encryption_key_id=NULL,setup_token_hash=NULL WHERE id=?', (current['id'],))
        _event(conn, account_id, current['id'], 'TOTP_ENROLLMENT_EXPIRED', timestamp)
    conn.execute('INSERT INTO totp_credentials(id,account_id,state,secret_ciphertext,secret_nonce,'
                 'encryption_key_id,created_at,pending_expires_at,setup_token_hash) '
                 "VALUES (?,?,'PENDING',?,?,?,?,?,?)",
                 (credential_id, account_id, encrypted.ciphertext, encrypted.nonce, encrypted.key_id,
                  timestamp, timestamp + PENDING_TTL_SECONDS, setup_token_hash))
    _event(conn, account_id, credential_id, 'TOTP_ENROLLMENT_CREATED', timestamp)
    return {**_status(_owned(conn, account_id, credential_id), timestamp), 'secret': secret}


def get_credential_secret(conn: sqlite3.Connection, account_id: int, credential_id: str,
                          *, now: int | float | None = None) -> str:
    """Internally decrypt an owned ACTIVE or unexpired PENDING credential only."""
    timestamp = _now_seconds(now)
    _resident(conn, account_id)
    row = _owned(conn, account_id, credential_id)
    if row['state'] != 'ACTIVE':
        _require_pending(row, timestamp)
    elif timestamp < row['activated_at']:
        raise BusinessError(409, 'invalid_state_transition')
    return _decrypt(row)


def activate_credential(conn: sqlite3.Connection, account_id: int, credential_id: str,
                        setup_token_hash: str, otp: str, *, now: int | float | None = None) -> dict:
    """Activate a PENDING enrollment after same-setup-session and current-step proof.

    Record the activation step for future replay protection; this is not kiosk auth.
    """
    _require_transaction(conn)
    timestamp = _now_seconds(now)
    _resident(conn, account_id)
    row = _owned(conn, account_id, credential_id)
    _require_pending(row, timestamp)
    if not hmac.compare_digest(row['setup_token_hash'], _setup_hash(setup_token_hash)):
        raise BusinessError(403, 'invalid_setup_session')
    step = totp.verify_totp(_decrypt(row), otp, timestamp)
    if step is None:
        raise BusinessError(403, 'totp_verification_failed')
    conn.execute("UPDATE totp_credentials SET state='ACTIVE',activated_at=?,pending_expires_at=NULL,"
                 'setup_token_hash=NULL,last_accepted_step=? WHERE id=?', (timestamp, step, credential_id))
    _event(conn, account_id, credential_id, 'TOTP_ACTIVATED', timestamp)
    return _status(_owned(conn, account_id, credential_id), timestamp)


def revoke_credential(conn: sqlite3.Connection, account_id: int, credential_id: str,
                      *, now: int | float | None = None) -> dict:
    """Revoke and clear secret material without needing a working encryption key.

    Caller authorization/reauthentication is a future API responsibility. Repeated
    revocation is a no-op; it preserves the original timestamp and activation step.
    """
    _require_transaction(conn)
    timestamp = _now_seconds(now)
    _resident(conn, account_id)
    row = _owned(conn, account_id, credential_id)
    if row['state'] == 'REVOKED':
        return _status(row, timestamp)
    if timestamp < (row['activated_at'] if row['activated_at'] is not None else row['created_at']):
        raise BusinessError(409, 'invalid_state_transition')
    conn.execute("UPDATE totp_credentials SET state='REVOKED',revoked_at=?,secret_ciphertext=NULL,"
                 'secret_nonce=NULL,encryption_key_id=NULL,setup_token_hash=NULL WHERE id=?',
                 (timestamp, credential_id))
    _event(conn, account_id, credential_id, 'TOTP_REVOKED', timestamp)
    return _status(_owned(conn, account_id, credential_id), timestamp)


def get_credential_status(conn: sqlite3.Connection, account_id: int, credential_id: str | None = None,
                          *, now: int | float | None = None) -> dict:
    """Read metadata without decryption, including when encryption keys are unavailable."""
    timestamp = _now_seconds(now)
    _resident(conn, account_id)
    if credential_id is not None:
        row = _owned(conn, account_id, credential_id)
    else:
        row = conn.execute('SELECT * FROM totp_credentials WHERE account_id=? '
                           "ORDER BY CASE WHEN state IN ('PENDING','ACTIVE') THEN 0 ELSE 1 END,"
                           'created_at DESC,rowid DESC LIMIT 1', (account_id,)).fetchone()
    if row is None:
        return {'credential_id': None, 'account_id': account_id, 'state': 'NOT_ENROLLED',
                'created_at': None, 'pending_expires_at': None, 'activated_at': None, 'revoked_at': None}
    return _status(row, timestamp)
