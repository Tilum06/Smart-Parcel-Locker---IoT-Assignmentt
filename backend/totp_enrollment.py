"""Resident enrollment orchestration; no kiosk or pickup authorization.

Mutations use Database.write() and recheck bearer sessions under the write lock.
Provision LOCKER_SECURITY_FINGERPRINT_KEY (canonical Base64, 32 independent random
bytes) and LOCKER_SECURITY_FINGERPRINT_KEY_ID in addition to the existing AES key.
Keep both keys stable across workers/restarts; key rotation is not implemented.

Retry records contain safe response metadata and keyed request fingerprints only.
An enrollment retry reconstructs the secret from the existing encrypted credential
after password and setup-session checks. No plaintext or duplicate secret cache is
stored. All IDs passed here come from authenticated backend context or validated paths.
"""
import base64
import binascii
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import os
import re
import sqlite3
import time

from . import security, totp, totp_credentials as credentials
from .auth import verify_password
from .db import Database
from .state import BusinessError


FINGERPRINT_KEY_ENV = 'LOCKER_SECURITY_FINGERPRINT_KEY'
FINGERPRINT_KEY_ID_ENV = 'LOCKER_SECURITY_FINGERPRINT_KEY_ID'
RATE_WINDOW_SECONDS = 900
RATE_MAX_FAILURES = 5
REQUEST_TTL_SECONDS = 86400


@dataclass
class Result:
    status: int
    body: dict
    headers: dict = field(default_factory=dict)


def now_seconds() -> int:
    return int(time.time())


def _mac_key() -> tuple[str, bytes]:
    encoded = os.environ.get(FINGERPRINT_KEY_ENV)
    key_id = os.environ.get(FINGERPRINT_KEY_ID_ENV)
    if not encoded or not key_id or re.fullmatch(r'[A-Za-z0-9_-]{1,128}', key_id) is None:
        raise security.KeyConfigurationError('Missing or invalid security fingerprint configuration')
    try:
        key = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise security.KeyConfigurationError('Invalid security fingerprint key encoding') from None
    if len(key) != 32 or base64.b64encode(key).decode('ascii') != encoded:
        raise security.KeyConfigurationError('Security fingerprint key must encode 32 bytes')
    return key_id, key


def _mac(key: bytes, purpose: str, value: object) -> str:
    message = purpose.encode('ascii') + b'\0' + json.dumps(
        value, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def configuration(status: dict, now: int) -> dict:
    return {key: status[key] for key in (
        'credential_id', 'state', 'pending_expires_at', 'activated_at', 'revoked_at')} | {
        'algorithm': 'SHA1', 'digits': totp.DIGITS, 'period_seconds': totp.PERIOD_SECONDS,
        'window_steps': 0, 'server_time': now,
    }


def _account(conn: sqlite3.Connection, account_id: int, session_hash: str, now: int) -> sqlite3.Row:
    actor = conn.execute('SELECT a.* FROM accounts a JOIN auth_sessions s ON a.id=s.account_id '
                         'WHERE a.id=? AND s.token_hash=? AND s.expires_at>?',
                         (account_id, session_hash, now)).fetchone()
    if actor is None:
        raise BusinessError(401, 'invalid_or_expired_token')
    if actor['role'] != 'RESIDENT':
        raise BusinessError(403, 'role_forbidden')
    return actor


def _owned(conn: sqlite3.Connection, account_id: int, credential_id: str) -> sqlite3.Row:
    row = conn.execute('SELECT * FROM totp_credentials WHERE id=? AND account_id=?',
                       (credential_id, account_id)).fetchone()
    if row is None:
        raise BusinessError(404, 'credential_not_found')
    return row


def _rate_block(conn: sqlite3.Connection, bucket: str, now: int) -> Result | None:
    row = conn.execute('SELECT blocked_until FROM security_rate_limits WHERE bucket_key=?', (bucket,)).fetchone()
    if row and row['blocked_until'] > now:
        return Result(429, {'detail': 'rate_limited'}, {'Retry-After': str(row['blocked_until'] - now)})
    return None


def _failure(conn: sqlite3.Connection, bucket: str, actor_id: int, reason: str, now: int) -> None:
    row = conn.execute('SELECT * FROM security_rate_limits WHERE bucket_key=?', (bucket,)).fetchone()
    start = row['window_started_at'] if row and now < row['window_started_at'] + RATE_WINDOW_SECONDS else now
    count = row['failure_count'] + 1 if row and start == row['window_started_at'] else 1
    updated = max(now, row['updated_at']) if row else now
    blocked = updated + RATE_WINDOW_SECONDS if count >= RATE_MAX_FAILURES else 0
    conn.execute('INSERT INTO security_rate_limits(bucket_key,scope,window_started_at,failure_count,blocked_until,updated_at) '
                 "VALUES (?,'CREDENTIAL_MANAGEMENT',?,?,?,?) ON CONFLICT(bucket_key) DO UPDATE SET "
                 'window_started_at=excluded.window_started_at,failure_count=excluded.failure_count,'
                 'blocked_until=excluded.blocked_until,updated_at=excluded.updated_at',
                 (bucket, start, count, blocked, updated))
    conn.execute('INSERT INTO security_events(created_at,event,reason,actor_id,account_id) '
                 "VALUES (?,'TOTP_MANAGEMENT_REJECTED',?,?,?)", (now, reason.upper(), actor_id, actor_id))


def _password(actor: sqlite3.Row, password: str) -> None:
    if not verify_password(password, actor['password_hash']):
        raise BusinessError(403, 'reauthentication_failed')


def _action(conn: sqlite3.Connection, actor: sqlite3.Row, session_hash: str, operation: str,
            credential_id: str | None, data: dict, now: int) -> Result:
    account_id = actor['id']
    if operation in ('enroll', 'revoke'):
        _password(actor, data['password'])
    if operation == 'enroll':
        pending = credentials.create_pending_credential(conn, account_id, session_hash, now=now)
        body = configuration(pending, now) | {
            'source': 'backend', 'secret': pending['secret'], 'expires_at': pending['pending_expires_at'],
        }
        return Result(201, body)
    if operation == 'activate':
        active = credentials.activate_credential(conn, account_id, credential_id, session_hash, data['totp'], now=now)
        return Result(200, configuration(active, now) | {
            'pickup_available_from': (totp.time_step(now) + 1) * totp.PERIOD_SECONDS,
        })
    row = _owned(conn, account_id, credential_id)
    if row['state'] == 'ACTIVE':
        secret = credentials.get_credential_secret(conn, account_id, credential_id, now=now)
        step = totp.verify_totp(secret, data['totp'], now)
        if step is None or (row['last_accepted_step'] is not None and step <= row['last_accepted_step']):
            raise BusinessError(403, 'totp_verification_failed')
        changed = conn.execute('UPDATE totp_credentials SET last_accepted_step=? WHERE id=? AND account_id=? '
                               "AND state='ACTIVE' AND (last_accepted_step IS NULL OR last_accepted_step<?)",
                               (step, credential_id, account_id, step))
        if changed.rowcount != 1:
            raise BusinessError(403, 'totp_verification_failed')
    revoked = credentials.revoke_credential(conn, account_id, credential_id, now=now)
    return Result(200, configuration(revoked, now))


def _replay(conn: sqlite3.Connection, actor: sqlite3.Row, session_hash: str, operation: str,
            data: dict, stored: sqlite3.Row, now: int) -> Result:
    cached = json.loads(stored['response'])
    if not hmac.compare_digest(cached['session_hash'], session_hash):
        raise BusinessError(403, 'invalid_setup_session')
    body = cached['body']
    if stored['http_status'] >= 400:
        return Result(stored['http_status'], body)
    if operation in ('enroll', 'revoke'):
        _password(actor, data['password'])
    row = _owned(conn, actor['id'], body['credential_id'])
    if operation == 'enroll':
        if (row['state'] != 'PENDING' or now >= row['pending_expires_at']
                or not hmac.compare_digest(row['setup_token_hash'], session_hash)):
            raise BusinessError(410, 'enrollment_response_unavailable')
        body['secret'] = credentials.get_credential_secret(conn, actor['id'], row['id'], now=now)
    elif operation == 'activate' and row['state'] != 'ACTIVE':
        raise BusinessError(409, 'invalid_state_transition')
    elif operation == 'revoke' and row['state'] != 'REVOKED':
        raise BusinessError(409, 'invalid_state_transition')
    return Result(stored['http_status'], body)


def mutate(db: Database, account_id: int, session_hash: str, request_id: str,
           operation: str, data: dict, credential_id: str | None = None) -> Result:
    """Commit failures/rate limits, but roll back every failed lifecycle operation."""
    if operation not in ('enroll', 'activate', 'revoke'):
        raise ValueError('Unknown TOTP enrollment operation')
    with db.write() as conn:
        now = now_seconds()
        actor = _account(conn, account_id, session_hash, now)
        key_id, key = _mac_key()
        bucket = _mac(key, 'credential-management', account_id)
        blocked = _rate_block(conn, bucket, now)
        if blocked:
            return blocked
        fingerprint = _mac(key, 'enrollment-request', {
            'operation': operation, 'credential_id': credential_id, 'data': data,
        })
        old = conn.execute('SELECT * FROM security_request_records WHERE actor_id=? AND request_id=?',
                           (account_id, request_id)).fetchone()
        if old and old['expires_at'] <= now:
            conn.execute('DELETE FROM security_request_records WHERE actor_id=? AND request_id=?',
                         (account_id, request_id))
            old = None
        if old:
            if old['fingerprint_key_id'] != key_id:
                raise security.KeyConfigurationError('Stored fingerprint key ID is not configured')
            if old['operation'] != operation or not hmac.compare_digest(old['payload_hash'], fingerprint):
                # Count conflicts too: retry IDs must not become a password/OTP guessing oracle.
                _failure(conn, bucket, account_id, 'request_id_payload_conflict', now)
                return Result(409, {'detail': 'request_id_payload_conflict'})
            try:
                return _replay(conn, actor, session_hash, operation, data, old, now)
            except BusinessError as exc:
                if exc.status == 403:
                    _failure(conn, bucket, account_id, exc.code, now)
                return Result(exc.status, {'detail': exc.code})

        conn.execute('SAVEPOINT enrollment_action')
        try:
            result = _action(conn, actor, session_hash, operation, credential_id, data, now)
        except BusinessError as exc:
            conn.execute('ROLLBACK TO enrollment_action')
            result = Result(exc.status, {'detail': exc.code})
        conn.execute('RELEASE enrollment_action')
        if result.status == 403:
            _failure(conn, bucket, account_id, result.body['detail'], now)
        metadata = {'body': {key: value for key, value in result.body.items() if key != 'secret'},
                    'session_hash': session_hash}
        conn.execute('INSERT INTO security_request_records(actor_id,request_id,operation,payload_hash,'
                     'fingerprint_key_id,http_status,response,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?)',
                     (account_id, request_id, operation, fingerprint, key_id, result.status,
                      json.dumps(metadata, sort_keys=True), now, now + REQUEST_TTL_SECONDS))
        return result
