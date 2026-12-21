"""Central v1 JSON Lines boundary. Gateway-owned intents and fresh ESP-NOW evidence; USB-only fallback remains supported."""
import json
import hashlib
import logging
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
logger = logging.getLogger(__name__)
KINDS = {'HELLO', 'HELLO_ACK', 'HEARTBEAT', 'REQUEST', 'RESPONSE', 'COMMAND', 'ACK',
         'COMMAND_RESULT', 'DOOR_EVENT', 'STATUS', 'ERROR', 'DIAGNOSTIC'}
OPERATIONS = {'DEPOSIT', 'PICKUP_VERIFY', 'DEPOSIT_CONFIRM', 'PICKUP_CONFIRM'}


def trace(direction, message):
    """Log only allowlisted metadata; never serialize an envelope or payload."""
    kind = message.get('message_type')
    kind = kind if isinstance(kind, str) and kind in KINDS else 'UNKNOWN'
    payload = message.get('payload', {})
    payload = payload if isinstance(payload, dict) else {}
    operation = payload.get('operation')
    operation = operation if isinstance(operation, str) and operation in OPERATIONS else '-'
    request = message.get('request_id', '')
    ref = hashlib.sha256(request.encode('utf-8', errors='replace')).hexdigest()[:10] if isinstance(request, str) else '-'
    sequence = message.get('sequence')
    sequence = sequence if type(sequence) is int and 0 < sequence < 2**32 else 0
    level = logging.DEBUG if kind in ('HEARTBEAT', 'DIAGNOSTIC') else logging.INFO
    response_seen = (kind == 'DIAGNOSTIC' and payload.get('component') == 'GATEWAY_RESPONSE'
                     and payload.get('status') in ('WAITING_DEVICE', 'REJECTED'))
    if response_seen:
        level = logging.INFO
    logger.log(level, 'Serial %s kind=%s seq=%d ref=%s operation=%s [payload redacted]',
               direction, kind, sequence, ref, operation)
    if response_seen:
        logger.info('Central accepted Backend RESPONSE status=%s', payload['status'])


def unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate key')
        out[key] = value
    return out


class CentralBridge:
    def __init__(self, db, bearer, send, *, clock=time.time, monotonic=time.monotonic, device_enabled=False):
        self.db, self.send, self.clock, self.monotonic = db, send, clock, monotonic
        self.session_hash = digest(bearer)
        self.boot = None
        self.sequence = self.received = 0
        self.last_seen = self.last_heartbeat = monotonic()
        self.actor_id = self._actor()['id']
        self.flow = None
        self.radio = None
        # A USB connection is never evidence that either locker is online.
        with db.write() as conn:
            conn.execute('UPDATE lockers SET online=0 WHERE node_id=2')
        if device_enabled:
            from .central_device import CentralDevice
            self.radio = CentralDevice(self)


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
        message = dict(protocol_version=1, message_type=kind, source_node_id=0, target_node_id=1,
                       request_id=request or str(uuid4()), transaction_id=transaction, locker_id=locker,
                       boot_id=self.boot, sequence=self.sequence, payload=payload)
        self.send(message)
        trace('TX', message)
        if kind == 'RESPONSE':
            # These values originate in this adapter, never from received payloads.
            logger.info('Backend response status=%s code=%s', payload.get('status', '-'), payload.get('code', '-'))

    def receive(self, line):
        try:
            if not line.endswith(b'\n') or len(line.rstrip(b'\r\n')) > MAX_LINE_BYTES:
                logger.warning('Serial RX dropped: invalid frame length/terminator bytes=%d', len(line))
                return
            m = json.loads(line.decode('utf-8'), object_pairs_hook=unique_object)
            if isinstance(m, dict):
                trace('RX', m)
            if not isinstance(m, dict) or set(m) != ENVELOPE or type(m['protocol_version']) is not int or m['protocol_version'] != 1:
                logger.warning('Serial RX dropped: envelope/version mismatch')
                return
            if type(m['source_node_id']) is not int or m['source_node_id'] not in (1, 2) or type(m['target_node_id']) is not int or m['target_node_id'] != 0:
                logger.warning('Serial RX dropped: unsupported source/target')
                return
            for key, limit in [('request_id', 36), ('boot_id', 16)]:
                if not isinstance(m[key], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,' + str(limit) + '}', m[key]):
                    logger.warning('Serial RX dropped: invalid identifier format')
                    return
            if not isinstance(m['transaction_id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{0,36}', m['transaction_id']) or m['locker_id'] not in ('', 'L01', 'L02'):
                logger.warning('Serial RX dropped: invalid transaction/locker fields')
                return
            if type(m['sequence']) is not int or not 0 < m['sequence'] < 2**32 or not isinstance(m['payload'], dict):
                logger.warning('Serial RX dropped: invalid sequence/payload type')
                return
            if any(type(v) not in (str, bool, int) for v in m['payload'].values()):
                logger.warning('Serial RX dropped: non-flat payload')
                return
            self._actor()
            if m['source_node_id'] == 2:
                if self.radio:
                    self.radio.receive(m)
                return
            if m['message_type'] == 'HELLO':
                if m['boot_id'] != self.boot:
                    if self.radio and self.boot:
                        self.radio.offline('CENTRAL_RESTART')
                        self.radio.polls.clear(); self.radio.snapshots.clear(); self.radio.known.clear()
                        self.flow = None
                    self.boot = m['boot_id']; self.sequence = self.received = 0
                if m['sequence'] <= self.received:
                    return
                self.received = m['sequence']; self.last_seen = self.monotonic()
                self.emit('HELLO_ACK', {'ready': True})
                return
            if m['boot_id'] != self.boot or m['sequence'] <= self.received:
                logger.warning('Serial RX dropped: boot/sequence fence')
                return
            self.received = m['sequence']; self.last_seen = self.monotonic()
            if m['message_type'] != 'REQUEST':
                return
            self._request(m)
            if self.radio:
                self.radio.tick()
        except (ValueError, KeyError, TypeError, UnicodeError):
            logger.warning('Serial RX dropped: malformed JSON/fields [content redacted]')
            return  # ROM text and malformed frames never become operations.

    def _request(self, m):
        request = m['request_id']; payload = m['payload']; operation = payload.get('operation')
        # Firmware IDs are not UUIDs. Keep a stable namespace over Central boot + request.
        request_uuid = str(uuid5(NAMESPACE_URL, 'smart-parcel:' + self.boot + ':' + request))
        try:
            confirm = operation in ('DEPOSIT_CONFIRM', 'PICKUP_CONFIRM')
            if confirm:
                self._confirm(m, request_uuid)
                return
            if m['transaction_id'] or m['locker_id']:
                raise BusinessError(409, 'invalid_kiosk_session')
            if self.flow and not self.flow.get('completed') and request != self.flow['request_id']:
                raise BusinessError(409, 'kiosk_busy')
            if operation == 'DEPOSIT':
                data = DepositInput.model_validate({k: v for k, v in payload.items() if k != 'operation'})
                with self.db.write() as conn:
                    actor = conn.execute('SELECT a.* FROM accounts a JOIN auth_sessions s ON s.account_id=a.id '
                                         "WHERE a.id=? AND s.token_hash=? AND s.expires_at>? AND a.role='KIOSK'",
                                         (self.actor_id, self.session_hash, self.clock())).fetchone()
                    if not actor:
                        raise BusinessError(401, 'invalid_kiosk_session')
                    services.deposit_recipient(conn, data)
                    ready = self.radio and any(self.radio.ready(locker) for locker in ('L01','L02'))
                    if ready:
                        result = services.idempotent(conn, self.actor_id, request_uuid, 'deposit', data.model_dump(),
                                                     lambda: services.allocate(conn, data))
                    else:
                        result = None
                if result:
                    self._begin('DEPOSIT', result, request)
                else:
                    self.emit('RESPONSE', {'status':'WAITING_DEVICE','code':'DEVICE_OFFLINE'}, request)
            elif operation == 'PICKUP_VERIFY':
                if set(payload) != {'operation', 'room_code', 'pickup_code'}:
                    raise ValueError('invalid request')
                data = KioskTotpInput.model_validate({'room_code': payload['room_code'], 'totp': payload['pickup_code']})
                result = kiosk_pickup.mutate(self.db, self.actor_id, self.session_hash, request_uuid,
                                             'kiosk_totp_verify', data.model_dump())
                if result.status >= 400:
                    raise BusinessError(result.status, result.body['detail'])
                grant = result.body
                if not grant.get('parcels'):
                    raise BusinessError(409, 'selected_parcel_unavailable')
                locker = grant['parcels'][0]['locker_id']
                if not self.radio or not self.radio.ready(locker):
                    self.emit('RESPONSE', {'status':'WAITING_DEVICE','code':'DEVICE_OFFLINE',
                                          'app_selected':True,'parcel_id':grant['selected_parcel_id']},request,locker=locker)
                    return
                proof = {k:grant[k] for k in ('authorization_id','authorization_token')}
                picked = kiosk_pickup.mutate(self.db,self.actor_id,self.session_hash,
                                             str(uuid5(NAMESPACE_URL,request_uuid+':selected-pickup')),
                                             'kiosk_pickup',proof | {'parcel_id':grant['selected_parcel_id']})
                if picked.status >= 400:
                    raise BusinessError(picked.status,picked.body['detail'])
                self._begin('PICKUP',picked.body,request,proof)
            else:
                raise ValueError('invalid operation')
        except BusinessError as exc:
            code = {'no_suitable_locker': 'DEVICE_OFFLINE', 'device_offline': 'DEVICE_OFFLINE',
                    'recipient_not_found': 'RECIPIENT_NOT_FOUND', 'pickup_intent_required': 'PICKUP_INTENT_REQUIRED',
                    'selected_parcel_unavailable': 'SELECTED_PARCEL_UNAVAILABLE',
                    'totp_verification_failed': 'INVALID_CODE', 'totp_replayed': 'EXPIRED_CODE',
                    'rate_limited': 'RATE_LIMITED', 'invalid_kiosk_session': 'BACKEND_OFFLINE'}.get(exc.code, 'REQUEST_REJECTED')
            self.emit('RESPONSE', {'status': 'WAITING_DEVICE' if code == 'DEVICE_OFFLINE' else 'REJECTED', 'code': code}, request, m['transaction_id'], m['locker_id'])
        except (security.KeyConfigurationError, security.SecretDecryptionError, sqlite3.Error):
            self.emit('RESPONSE', {'status': 'REJECTED', 'code': 'BACKEND_UNAVAILABLE'}, request, m['transaction_id'], m['locker_id'])
        except (ValidationError, ValueError, KeyError):
            self.emit('RESPONSE', {'status': 'REJECTED', 'code': 'INVALID_INPUT'}, request, m['transaction_id'], m['locker_id'])

    def _begin(self, kind, result, request, proof=None):
        self.flow = dict(result,kind=kind,request_id=request,proof=proof,completed=False)
        self.emit('RESPONSE', {'status':'ALLOCATED' if kind=='DEPOSIT' else 'AUTHORIZED',
                              'app_selected':kind=='PICKUP','parcel_id':result['parcel_id']},
                  request,result['transaction_id'],result['locker_id'])

    def _confirm(self, message, request_uuid):
        f = self.flow
        if not self.radio or not f or message['transaction_id'] != f['transaction_id'] or message['locker_id'] != f['locker_id']:
            raise BusinessError(409,'device_offline')
        expected = 'DEPOSIT_CONFIRM' if f['kind']=='DEPOSIT' else 'PICKUP_CONFIRM'
        if message['payload'] != {'operation':expected}:
            raise ValueError('invalid confirmation')
        if f['kind']=='PICKUP':
            result = kiosk_pickup.mutate(self.db,self.actor_id,self.session_hash,request_uuid,
                                         'kiosk_confirm',f['proof'] | {'transaction_id':f['transaction_id']})
            if result.status >= 400:
                raise BusinessError(result.status,result.body['detail'])
        else:
            with self.db.write() as conn:
                actor = conn.execute('SELECT a.* FROM accounts a JOIN auth_sessions s ON s.account_id=a.id '
                                     "WHERE a.id=? AND s.token_hash=? AND s.expires_at>? AND a.role='KIOSK'",
                                     (self.actor_id,self.session_hash,self.clock())).fetchone()
                if not actor:
                    raise BusinessError(401,'invalid_kiosk_session')
                services.idempotent(conn,self.actor_id,request_uuid,'confirm_deposit',{'parcel_id':f['parcel_id']},
                                    lambda:services.confirm(conn,f['parcel_id'],'DEPOSIT',dict(actor)))
        self.progress()

    def progress(self, cause=None, code=None):
        f = self.flow
        if not f or f.get('completed'):
            return
        with self.db.read() as conn:
            tx = conn.execute('SELECT * FROM transactions WHERE id=?',(f['transaction_id'],)).fetchone()
            commands = {r['action']:r['status'] for r in conn.execute('SELECT * FROM commands WHERE transaction_id=?',(tx['id'],))}
        if tx['status']=='COMPLETED' and not tx['active']:
            status='COMPLETED'; f['completed']=True
        elif tx['status']=='EXCEPTION' or cause=='ERROR':
            status='ERROR'
        elif cause=='ACK':
            return
        elif cause in ('UNLOCK_APPLIED','DOOR_OPEN','DOOR_CLOSED','LOCKING','UNLOCKING'):
            status=cause
        elif commands.get('LOCK')=='PENDING':
            status='LOCKING'
        elif tx['closed_sequence'] is not None:
            status='DOOR_CLOSED'
        elif tx['opened_sequence'] is not None:
            status='DOOR_OPEN'
        elif commands.get('UNLOCK')=='APPLIED':
            status='UNLOCK_APPLIED'
        else:
            status='UNLOCKING'
        payload={'status':status,'confirmed':bool(tx['confirmed'])}
        if code:
            payload['code']=code
        self.emit('STATUS',payload,f['request_id'],f['transaction_id'],f['locker_id'])
        logger.info('Backend transaction phase=%s',status)

    def tick(self):
        self._actor()
        now = self.monotonic()
        if now - self.last_seen > 5:
            raise BusinessError(503, 'central_offline')
        if self.boot and now - self.last_heartbeat >= 1:
            self.last_heartbeat = now
            self.emit('HEARTBEAT', {'device_ready': bool(self.radio and self.radio.snapshots)})
        if self.radio:
            self.radio.tick()

    def close(self):
        if self.radio:
            self.radio.offline('USB_DISCONNECTED', notify=False)
        self.boot = None
        with self.db.write() as conn:
            conn.execute('UPDATE lockers SET online=0 WHERE node_id=2')
