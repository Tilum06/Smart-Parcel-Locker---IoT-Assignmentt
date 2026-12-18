"""Central v1 JSON Lines boundary. Device dispatch is deliberately suspended."""
import json
import re
import sqlite3
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

from pydantic import ValidationError
from backend import kiosk_pickup, security, services
from backend.auth import digest
from backend.kiosk_api import KioskTotpInput
from backend.schemas import DepositInput
from backend.state import BusinessError

MAX_LINE_BYTES = 768
ENVELOPE = {'protocol_version', 'message_type', 'source_node_id', 'target_node_id',
            'request_id', 'transaction_id', 'locker_id', 'boot_id', 'sequence', 'payload'}


def unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate key')
        out[key] = value
    return out


class CentralBridge:
    def __init__(self, db, bearer, send, *, clock=time.time, monotonic=time.monotonic):
        self.db, self.send, self.clock, self.monotonic = db, send, clock, monotonic
        self.session_hash = digest(bearer)
        self.boot = None
        self.sequence = self.received = 0
        self.last_seen = self.last_heartbeat = monotonic()
        self.actor_id = self._actor()['id']
        # A USB connection is never evidence that either locker is online.
        with db.write() as conn:
            conn.execute('UPDATE lockers SET online=0 WHERE node_id=2')

    def _actor(self):
        with self.db.read() as conn:
            actor = conn.execute("SELECT a.* FROM accounts a JOIN auth_sessions s ON s.account_id=a.id "
                                 "WHERE s.token_hash=? AND s.expires_at>? AND a.role='KIOSK'",
                                 (self.session_hash, self.clock())).fetchone()
        if actor is None:
            raise BusinessError(401, 'invalid_kiosk_session')
        return dict(actor)

    def emit(self, kind, payload, request=None, transaction='', locker=''):
        self.sequence += 1
        self.send(dict(protocol_version=1, message_type=kind, source_node_id=0, target_node_id=1,
                       request_id=request or str(uuid4()), transaction_id=transaction, locker_id=locker,
                       boot_id=self.boot, sequence=self.sequence, payload=payload))

    def receive(self, line):
        try:
            if not line.endswith(b'\n') or len(line.rstrip(b'\r\n')) > MAX_LINE_BYTES:
                return
            m = json.loads(line.decode('utf-8'), object_pairs_hook=unique_object)
            if not isinstance(m, dict) or set(m) != ENVELOPE or type(m['protocol_version']) is not int or m['protocol_version'] != 1:
                return
            if type(m['source_node_id']) is not int or m['source_node_id'] != 1 or type(m['target_node_id']) is not int or m['target_node_id'] != 0:
                return  # No device evidence is accepted in this phase.
            for key, limit in [('request_id', 36), ('boot_id', 16)]:
                if not isinstance(m[key], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,' + str(limit) + '}', m[key]):
                    return
            if not isinstance(m['transaction_id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{0,36}', m['transaction_id']) or m['locker_id'] not in ('', 'L01', 'L02'):
                return
            if type(m['sequence']) is not int or not 0 < m['sequence'] < 2**32 or not isinstance(m['payload'], dict):
                return
            if any(type(v) not in (str, bool, int) for v in m['payload'].values()):
                return
            self._actor()
            if m['message_type'] == 'HELLO':
                if m['boot_id'] != self.boot:
                    self.boot = m['boot_id']; self.sequence = self.received = 0
                if m['sequence'] <= self.received:
                    return
                self.received = m['sequence']; self.last_seen = self.monotonic()
                self.emit('HELLO_ACK', {'ready': True})
                return
            if m['boot_id'] != self.boot or m['sequence'] <= self.received:
                return
            self.received = m['sequence']; self.last_seen = self.monotonic()
            if m['message_type'] != 'REQUEST':
                return
            self._request(m)
        except (ValueError, KeyError, TypeError, UnicodeError):
            return  # ROM text and malformed frames never become operations.

    def _request(self, m):
        request = m['request_id']; payload = m['payload']; operation = payload.get('operation')
        # Firmware IDs are not UUIDs. Keep a stable namespace over Central boot + request.
        request_uuid = str(uuid5(NAMESPACE_URL, 'smart-parcel:' + self.boot + ':' + request))
        try:
            if m['transaction_id'] or m['locker_id']:
                raise BusinessError(409, 'device_offline')
            if operation == 'DEPOSIT':
                data = DepositInput.model_validate({k: v for k, v in payload.items() if k != 'operation'})
                with self.db.write() as conn:
                    actor = conn.execute('SELECT a.* FROM accounts a JOIN auth_sessions s ON s.account_id=a.id '
                                         "WHERE a.id=? AND s.token_hash=? AND s.expires_at>? AND a.role='KIOSK'",
                                         (self.actor_id, self.session_hash, self.clock())).fetchone()
                    if not actor:
                        raise BusinessError(401, 'invalid_kiosk_session')
                    # Validate the real recipient, but do not reserve an offline locker.
                    services.deposit_recipient(conn, data)
                    services.idempotent(conn, self.actor_id, request_uuid, 'deposit_preflight', data.model_dump(),
                                        lambda: {'status': 'WAITING_DEVICE'})
                self.emit('RESPONSE', {'status': 'WAITING_DEVICE', 'code': 'DEVICE_OFFLINE'}, request)
            elif operation == 'PICKUP_VERIFY':
                if set(payload) != {'operation', 'room_code', 'pickup_code'}:
                    raise ValueError('invalid request')
                data = KioskTotpInput.model_validate({'room_code': payload['room_code'], 'totp': payload['pickup_code']})
                result = kiosk_pickup.mutate(self.db, self.actor_id, self.session_hash, request_uuid,
                                             'kiosk_totp_verify', data.model_dump())
                if result.status >= 400:
                    raise BusinessError(result.status, result.body['detail'])
                self.emit('RESPONSE', {'status': 'WAITING_DEVICE', 'code': 'DEVICE_OFFLINE',
                                      'app_selected': True, 'parcel_id': result.body['selected_parcel_id']}, request,
                          locker=result.body['parcels'][0]['locker_id'])
            elif operation in ('DEPOSIT_CONFIRM', 'PICKUP_CONFIRM'):
                raise BusinessError(409, 'device_offline')
            else:
                raise ValueError('invalid operation')
        except BusinessError as exc:
            code = {'no_suitable_locker': 'DEVICE_OFFLINE', 'device_offline': 'DEVICE_OFFLINE',
                    'recipient_not_found': 'RECIPIENT_NOT_FOUND', 'pickup_intent_required': 'PICKUP_INTENT_REQUIRED',
                    'selected_parcel_unavailable': 'SELECTED_PARCEL_UNAVAILABLE',
                    'totp_verification_failed': 'INVALID_CODE', 'totp_replayed': 'EXPIRED_CODE',
                    'rate_limited': 'RATE_LIMITED', 'invalid_kiosk_session': 'BACKEND_OFFLINE'}.get(exc.code, 'REQUEST_REJECTED')
            self.emit('RESPONSE', {'status': 'WAITING_DEVICE' if code == 'DEVICE_OFFLINE' else 'REJECTED', 'code': code}, request)
        except (security.KeyConfigurationError, security.SecretDecryptionError, sqlite3.Error):
            self.emit('RESPONSE', {'status': 'REJECTED', 'code': 'BACKEND_UNAVAILABLE'}, request)
        except (ValidationError, ValueError, KeyError):
            self.emit('RESPONSE', {'status': 'REJECTED', 'code': 'INVALID_INPUT'}, request)

    def tick(self):
        self._actor()
        now = self.monotonic()
        if now - self.last_seen > 5:
            raise BusinessError(503, 'central_offline')
        if self.boot and now - self.last_heartbeat >= 1:
            self.last_heartbeat = now
            self.emit('HEARTBEAT', {'device_ready': False})

    def close(self):
        self.boot = None
        with self.db.write() as conn:
            conn.execute('UPDATE lockers SET online=0 WHERE node_id=2')
