"""Kiosk-only TOTP pickup. Schema v2, existing encryption, replay and device lifecycle.

All mutations use BEGIN IMMEDIATE and recheck the bearer under the write lock.
Authorization tokens are domain-separated HMACs of random grant IDs, allowing safe
short-lived retries without persisting plaintext tokens or adding another cipher.
Only token hashes and keyed payload fingerprints are stored. No OTP/room/token logs.
"""
import hmac
import json
import sqlite3
import time

from . import services, totp, totp_credentials as credentials, totp_enrollment as enrollment
from .auth import digest
from .db import Database
from .state import BusinessError
from .security import KeyConfigurationError
from .totp_enrollment import Result


AUTHORIZATION_TTL_SECONDS = 60
RATE_WINDOW_SECONDS = 900
RATE_MAX_FAILURES = {'ROOM': 5, 'KIOSK': 30}
REQUEST_TTL_SECONDS = 86400


def now_seconds() -> int:
    return int(time.time())


def _kiosk(conn: sqlite3.Connection, actor_id: int, session_hash: str, now: int) -> None:
    actor = conn.execute('SELECT a.role FROM accounts a JOIN auth_sessions s ON s.account_id=a.id '
                         'WHERE a.id=? AND s.token_hash=? AND s.expires_at>?',
                         (actor_id, session_hash, now)).fetchone()
    if actor is None:
        raise BusinessError(401, 'invalid_or_expired_token')
    if actor['role'] != 'KIOSK':
        raise BusinessError(403, 'role_forbidden')


def _failure(conn: sqlite3.Connection, buckets: dict[str, str], actor_id: int, reason: str, now: int) -> None:
    for scope, bucket in buckets.items():
        row = conn.execute('SELECT * FROM security_rate_limits WHERE bucket_key=?', (bucket,)).fetchone()
        start = row['window_started_at'] if row and now < row['window_started_at'] + RATE_WINDOW_SECONDS else now
        count = row['failure_count'] + 1 if row and start == row['window_started_at'] else 1
        updated = max(now, row['updated_at']) if row else now
        blocked = updated + RATE_WINDOW_SECONDS if count >= RATE_MAX_FAILURES[scope] else 0
        conn.execute('INSERT INTO security_rate_limits VALUES (?,?,?,?,?,?) ON CONFLICT(bucket_key) DO UPDATE SET '
                     'window_started_at=excluded.window_started_at,failure_count=excluded.failure_count,'
                     'blocked_until=excluded.blocked_until,updated_at=excluded.updated_at',
                     (bucket, scope, start, count, blocked, updated))
    conn.execute('INSERT INTO security_events(created_at,event,reason,actor_id) '
                 "VALUES (?,'KIOSK_TOTP_REJECTED',?,?)", (now, reason.upper(), actor_id))


def _eligible(conn: sqlite3.Connection, resident_id: int, online: bool = True) -> list[dict]:
    return [dict(row) for row in conn.execute(
        "SELECT p.id AS parcel_id,p.requested_size,d.locker_id FROM parcels p "
        "JOIN transactions d ON d.parcel_id=p.id AND d.kind='DEPOSIT' AND d.status='COMPLETED' "
        "JOIN lockers l ON l.id=d.locker_id WHERE p.resident_id=? AND p.status='STORED' "
        "AND l.state='OCCUPIED' AND (?=0 OR l.online=1) AND NOT EXISTS "
        '(SELECT 1 FROM transactions t WHERE t.active=1 AND (t.parcel_id=p.id OR t.locker_id=l.id)) '
        'ORDER BY p.created_at,p.id', (resident_id, int(online)))]


def _grant_token(key: bytes, authorization_id: str, kiosk_id: int) -> str:
    return enrollment._mac(key, 'pickup-authorization-token-v1', [authorization_id, kiosk_id])


def _resident(conn: sqlite3.Connection, grant: sqlite3.Row, *, require_active: bool = True) -> dict:
    row = conn.execute('SELECT a.*,r.room_id,c.state AS credential_state FROM totp_credentials c '
                       'JOIN accounts a ON a.id=c.account_id JOIN residents r ON r.id=a.resident_id '
                       'WHERE c.id=? AND a.resident_id=? AND r.room_id=?',
                       (grant['credential_id'], grant['resident_id'], grant['room_id'])).fetchone()
    if (row is None or row['role'] != 'RESIDENT'
            or (require_active and row['credential_state'] != 'ACTIVE')):
        raise BusinessError(403, 'invalid_pickup_authorization')
    return dict(row)


def _authorization(conn: sqlite3.Connection, actor_id: int, grant_id: str, token: str) -> sqlite3.Row:
    row = conn.execute('SELECT * FROM pickup_authorizations WHERE id=?', (grant_id,)).fetchone()
    if row is None or row['kiosk_id'] != actor_id or not hmac.compare_digest(row['token_hash'], digest(token)):
        raise BusinessError(403, 'invalid_pickup_authorization')
    return row


def _verify(conn: sqlite3.Connection, actor_id: int, data: dict, key: bytes, now: int) -> Result:
    rows = conn.execute('SELECT c.id,c.account_id,c.last_accepted_step,a.resident_id,r.room_id '
                        'FROM rooms rm JOIN residents r ON r.room_id=rm.id '
                        "JOIN accounts a ON a.resident_id=r.id AND a.role='RESIDENT' "
                        "JOIN totp_credentials c ON c.account_id=a.id AND c.state='ACTIVE' "
                        'WHERE rm.room_code=? ORDER BY a.id', (data['room_code'],)).fetchall()
    matches = []
    # Do not filter replayed credentials before ambiguity detection.
    for row in rows:
        secret = credentials.get_credential_secret(conn, row['account_id'], row['id'], now=now)
        step = totp.verify_totp(secret, data['totp'], now)
        if step is not None:
            matches.append((row, step))
    if not matches:
        raise BusinessError(403, 'totp_verification_failed')
    if len(matches) != 1:
        raise BusinessError(409, 'ambiguous_resident')
    row, step = matches[0]
    if row['last_accepted_step'] is not None and step <= row['last_accepted_step']:
        raise BusinessError(403, 'totp_replayed')
    intent = conn.execute('SELECT * FROM pickup_intents WHERE resident_id=?', (row['resident_id'],)).fetchone()
    if not intent or intent['used'] or intent['expires_at'] <= now or intent['credential_id'] != row['id']:
        raise BusinessError(409, 'pickup_intent_required')
    parcels = [p for p in _eligible(conn, row['resident_id'], online=False) if p['parcel_id'] == intent['parcel_id']]
    if not parcels:
        raise BusinessError(409, 'selected_parcel_unavailable')
    changed = conn.execute('UPDATE totp_credentials SET last_accepted_step=? WHERE id=? '
                           "AND state='ACTIVE' AND (last_accepted_step IS NULL OR last_accepted_step<?)",
                           (step, row['id'], step))
    if changed.rowcount != 1:
        raise BusinessError(403, 'totp_replayed')
    grant_id = services.identifier()
    token = _grant_token(key, grant_id, actor_id)
    expires = now + AUTHORIZATION_TTL_SECONDS
    conn.execute('INSERT INTO pickup_authorizations(id,token_hash,credential_id,resident_id,room_id,kiosk_id,'
                 "created_at,expires_at,state,selected_parcel_id) VALUES (?,?,?,?,?,?,?,?,'ISSUED',?)",
                 (grant_id, digest(token), row['id'], row['resident_id'], row['room_id'], actor_id, now, expires, intent['parcel_id']))
    conn.execute('UPDATE pickup_intents SET used=1 WHERE resident_id=?', (row['resident_id'],))
    conn.execute('INSERT INTO security_events(created_at,event,actor_id,account_id,credential_id,authorization_id) '
                 "VALUES (?,'KIOSK_TOTP_ACCEPTED',?,?,?,?)", (now, actor_id, row['account_id'], row['id'], grant_id))
    return Result(201, {'authorization_id': grant_id, 'authorization_token': token, 'expires_at': expires,
                        'server_time': now, 'parcels': parcels, 'selected_parcel_id': intent['parcel_id']})


def _status(conn: sqlite3.Connection, grant: sqlite3.Row) -> dict:
    row = conn.execute('SELECT t.*,p.status AS parcel_status,l.state AS locker_state,l.online AS locker_online '
                       'FROM transactions t JOIN parcels p ON p.id=t.parcel_id JOIN lockers l ON l.id=t.locker_id '
                       'WHERE t.id=?', (grant['transaction_id'],)).fetchone()
    if row is None or row['kind'] != 'PICKUP':
        raise BusinessError(404, 'pickup_not_found')
    return {'authorization_id': grant['id'], 'transaction_id': row['id'], 'parcel_id': row['parcel_id'],
            'locker_id': row['locker_id'], 'status': row['parcel_status'], 'transaction_status': row['status'],
            'confirmed': bool(row['confirmed']), 'locker_state': row['locker_state'],
            'locker_online': bool(row['locker_online']),
            'completed': row['parcel_status'] == 'COMPLETED' and row['status'] == 'COMPLETED' and not row['active']}


def _action(conn: sqlite3.Connection, actor_id: int, operation: str, data: dict, key: bytes, now: int) -> Result:
    if operation == 'kiosk_totp_verify':
        return _verify(conn, actor_id, data, key, now)
    grant = _authorization(conn, actor_id, data['authorization_id'], data['authorization_token'])
    if operation == 'kiosk_pickup':
        if grant['state'] == 'EXPIRED' or grant['expires_at'] <= now:
            raise BusinessError(410, 'pickup_authorization_expired')
        if grant['state'] != 'ISSUED':
            raise BusinessError(409, 'pickup_authorization_consumed')
        resident = _resident(conn, grant)
        if data['parcel_id'] != grant['selected_parcel_id']:
            raise BusinessError(403, 'selected_parcel_mismatch')
        if data['parcel_id'] not in {parcel['parcel_id'] for parcel in _eligible(conn, grant['resident_id'])}:
            raise BusinessError(409, 'parcel_not_eligible')
        result = services.start_pickup(conn, data['parcel_id'], resident)
        conn.execute("UPDATE pickup_authorizations SET state='CONSUMED',consumed_at=?,transaction_id=? WHERE id=?",
                     (now, result['transaction_id'], grant['id']))
        conn.execute('INSERT INTO security_events(created_at,event,actor_id,account_id,authorization_id,transaction_id) '
                     "VALUES (?,'KIOSK_PICKUP_AUTHORIZED',?,?,?,?)",
                     (now, actor_id, resident['id'], grant['id'], result['transaction_id']))
        return Result(200, result)
    # Consumed grants may finish their one existing transaction after the selection TTL.
    if grant['state'] != 'CONSUMED' or grant['transaction_id'] != data['transaction_id']:
        raise BusinessError(403, 'invalid_pickup_authorization')
    resident = _resident(conn, grant, require_active=False)
    state = _status(conn, grant)
    latest = conn.execute("SELECT id FROM transactions WHERE parcel_id=? AND kind='PICKUP' "
                          'ORDER BY created_at DESC LIMIT 1', (state['parcel_id'],)).fetchone()
    if not latest or latest['id'] != data['transaction_id']:
        raise BusinessError(409, 'invalid_state_transition')
    services.confirm(conn, state['parcel_id'], 'PICKUP', resident)
    return Result(200, _status(conn, grant))


def mutate(db: Database, actor_id: int, session_hash: str, request_id: str, operation: str, data: dict) -> Result:
    if operation not in ('kiosk_totp_verify', 'kiosk_pickup', 'kiosk_confirm'):
        raise ValueError('Unknown kiosk operation')
    with db.write() as conn:
        now = now_seconds()
        _kiosk(conn, actor_id, session_hash, now)
        # Reuse the existing configured fingerprint key and domain-separated HMAC helper.
        key_id, key = enrollment._mac_key()
        buckets = {'KIOSK': enrollment._mac(key, 'kiosk-totp-rate', actor_id)}
        if operation == 'kiosk_totp_verify':
            buckets['ROOM'] = enrollment._mac(key, 'room-totp-rate', data['room_code'])
        for bucket in buckets.values():
            blocked = enrollment._rate_block(conn, bucket, now)
            if blocked:
                return blocked
        conn.execute("UPDATE pickup_authorizations SET state='EXPIRED' WHERE kiosk_id=? AND state='ISSUED' AND expires_at<=?", (actor_id, now))
        fingerprint = enrollment._mac(key, 'kiosk-pickup-request', [operation, data])
        old = conn.execute('SELECT * FROM security_request_records WHERE actor_id=? AND request_id=?', (actor_id, request_id)).fetchone()
        if old and old['expires_at'] <= now:
            conn.execute('DELETE FROM security_request_records WHERE actor_id=? AND request_id=?', (actor_id, request_id))
            old = None
        if old:
            if old['fingerprint_key_id'] != key_id:
                raise KeyConfigurationError('Stored fingerprint key is not configured')
            if old['operation'] != operation or not hmac.compare_digest(old['payload_hash'], fingerprint):
                _failure(conn, buckets, actor_id, 'request_id_payload_conflict', now)
                return Result(409, {'detail': 'request_id_payload_conflict'})
            cached = json.loads(old['response'])
            if not hmac.compare_digest(cached['session_hash'], session_hash):
                return Result(403, {'detail': 'invalid_kiosk_session'})
            body = cached['body']
            if old['http_status'] < 400 and operation == 'kiosk_totp_verify':
                grant = conn.execute('SELECT * FROM pickup_authorizations WHERE id=?', (body['authorization_id'],)).fetchone()
                if grant is None or grant['state'] != 'ISSUED' or grant['expires_at'] <= now:
                    return Result(410, {'detail': 'pickup_authorization_unavailable'})
                try:
                    _resident(conn, grant)
                except BusinessError as exc:
                    return Result(exc.status, {'detail': exc.code})
                body['authorization_token'] = _grant_token(key, grant['id'], actor_id)
                body['parcels'] = [p for p in _eligible(conn, grant['resident_id'], online=False) if p['parcel_id'] == grant['selected_parcel_id']]
            return Result(old['http_status'], body)
        conn.execute('SAVEPOINT kiosk_action')
        try:
            result = _action(conn, actor_id, operation, data, key, now)
        except BusinessError as exc:
            conn.execute('ROLLBACK TO kiosk_action')
            result = Result(exc.status, {'detail': exc.code})
        conn.execute('RELEASE kiosk_action')
        if result.status == 403 or result.body.get('detail') == 'ambiguous_resident':
            _failure(conn, buckets, actor_id, result.body['detail'], now)
        safe_body = {k: v for k, v in result.body.items() if k != 'authorization_token'}
        conn.execute('INSERT INTO security_request_records(actor_id,request_id,operation,payload_hash,'
                     'fingerprint_key_id,http_status,response,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?)',
                     (actor_id, request_id, operation, fingerprint, key_id, result.status,
                      json.dumps({'session_hash': session_hash, 'body': safe_body}, sort_keys=True), now, now + REQUEST_TTL_SECONDS))
        return result


def pickup_status(db: Database, actor_id: int, session_hash: str, transaction_id: str, token: str) -> dict:
    with db.read() as conn:
        _kiosk(conn, actor_id, session_hash, now_seconds())
        grant = conn.execute('SELECT * FROM pickup_authorizations WHERE transaction_id=?', (transaction_id,)).fetchone()
        if grant is None:
            raise BusinessError(404, 'pickup_not_found')
        grant = _authorization(conn, actor_id, grant['id'], token)
        _resident(conn, grant, require_active=False)
        return _status(conn, grant)


def select_intent(db: Database, actor_id: int, session_hash: str, parcel_id: str) -> dict:
    """Selection only, including offline lockers. Never creates an unlock intent."""
    with db.write() as conn:
        now = now_seconds()
        actor = conn.execute("SELECT a.* FROM accounts a JOIN auth_sessions s ON s.account_id=a.id "
                             "WHERE a.id=? AND a.role='RESIDENT' AND s.token_hash=? AND s.expires_at>?",
                             (actor_id, session_hash, now)).fetchone()
        if actor is None:
            raise BusinessError(401, 'invalid_or_expired_token')
        credential = conn.execute("SELECT id,last_accepted_step FROM totp_credentials WHERE account_id=? AND state='ACTIVE'", (actor_id,)).fetchone()
        if credential is None:
            raise BusinessError(409, 'totp_not_active')
        if parcel_id not in {p['parcel_id'] for p in _eligible(conn, actor['resident_id'], online=False)}:
            raise BusinessError(409, 'selected_parcel_unavailable')
        old = conn.execute('SELECT * FROM pickup_intents WHERE resident_id=?', (actor['resident_id'],)).fetchone()
        step = now // 30
        if old and old['selected_step'] == step and (old['parcel_id'] != parcel_id or old['used']):
            raise BusinessError(409, 'pickup_selection_locked')
        if credential['last_accepted_step'] is not None and step <= credential['last_accepted_step']:
            raise BusinessError(409, 'totp_step_consumed')
        conn.execute("UPDATE pickup_authorizations SET state='REVOKED' WHERE resident_id=? AND state='ISSUED'", (actor['resident_id'],))
        expires = now + 120
        conn.execute('INSERT INTO pickup_intents VALUES (?,?,?,?,?,0) ON CONFLICT(resident_id) DO UPDATE SET '
                     'parcel_id=excluded.parcel_id,credential_id=excluded.credential_id,selected_step=excluded.selected_step,'
                     'expires_at=excluded.expires_at,used=0',
                     (actor['resident_id'], parcel_id, credential['id'], step, expires))
        return {'parcel_id': parcel_id, 'expires_at': expires, 'server_time': now}
