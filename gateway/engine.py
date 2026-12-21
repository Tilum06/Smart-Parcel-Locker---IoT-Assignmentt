"""Single-thread gateway state machine; transport callbacks only queue RPCs."""
import json
import time
import uuid
import sqlite3
from pydantic import ValidationError
from backend.db import Database
from backend import admin_control
from backend import kiosk_pickup, security
from backend.auth import digest, issue_token
from backend.kiosk_api import KioskTotpInput
from backend.devices import DeviceEvent, fail_safe, ingest
from backend.schemas import DepositInput
from backend.services import allocate, confirm, idempotent
from backend.state import BusinessError, transition
from .protocol import encode, identifier, unique_object

TELEMETRY = 'v1/devices/me/telemetry'
RPC_REQUEST = 'v1/devices/me/rpc/request/'
RPC_RESPONSE = 'v1/devices/me/rpc/response/'


class Gateway:
    def __init__(self, db: Database, write, publish, kiosk_id: int | None = None,
                 clock=time.monotonic, wall=time.time, auto_dispatch=True, admin_id=None):
        self.db, self.write, self.publish = db, write, publish
        self.clock, self.wall, self.kiosk_id = clock, wall, kiosk_id
        self.auto_dispatch = auto_dispatch
        self.admin_id = admin_id
        self.admin_pending = {}  # command -> (RPC ID, locker, deadline, node boot)
        self.boot = ''
        self.sequence = self.central_sequence = self.node_sequence = 0
        self.node_boot = ''
        self.central_seen = self.heartbeat_at = self.telemetry_at = float('-inf')
        self.seen = {}
        self.doors = {}
        self.closed_since = {}
        self.stable_close_required = False
        self.sessions = {}  # transaction -> (request_id, locker_id); current link only
        self.pickup_proofs = {}  # authorization proof stays on PC, never in Serial/MQTT
        self.kiosk_session_hash = ''
        self.rpc_pending = {}  # wire request -> (RPC ID, locker, deadline, node boot)
        self.rpc_cache = {}  # bounded idempotent read-only RPC replies per MQTT connection
        self.command_deadlines = {}  # monotonic timeout, independent of wall-clock adjustments
        with db.write() as conn:
            admin_control.initialize(conn)
            for row in conn.execute("SELECT id FROM admin_commands WHERE status='PENDING'").fetchall():
                admin_control.finish(conn, row['id'], 'ERROR')
            conn.execute('CREATE TABLE IF NOT EXISTS gateway_attempts ('
                         'command_id TEXT PRIMARY KEY REFERENCES commands(id), '
                         'attempted_at REAL NOT NULL, outcome TEXT NOT NULL)')
            # Persist a fence for old intents: startup must never replay them.
            conn.execute("INSERT OR IGNORE INTO gateway_attempts SELECT id,?, 'STARTUP_BLOCKED' "
                         "FROM commands WHERE status='PENDING'", (self.wall(),))
            conn.execute('UPDATE lockers SET online=0')
            if conn.execute("SELECT 1 FROM accounts WHERE id=? AND role='KIOSK'", (kiosk_id,)).fetchone():
                self.kiosk_session_hash = digest(issue_token(conn, kiosk_id))

    def send(self, kind, payload, request=None, transaction='', locker=''):
        if not self.boot:
            raise ValueError('central_offline')
        self.sequence += 1
        self.write(encode(dict(protocol_version=1, message_type=kind, source_node_id=0,
                               target_node_id=1, request_id=request or uuid.uuid4().hex,
                               transaction_id=transaction, locker_id=locker, boot_id=self.boot,
                               sequence=self.sequence, payload=payload)))

    def reply(self, rpc_id, result):
        self.rpc_cache[rpc_id] = result
        if len(self.rpc_cache) > 128:
            self.rpc_cache.pop(next(iter(self.rpc_cache)))
        self.publish(RPC_RESPONSE + rpc_id, result)

    def offline(self, lockers=('L01', 'L02')):
        for command_id, (_, locker, _, _) in list(self.admin_pending.items()):
            if locker in lockers:
                self.finish_admin(command_id, False, 'device_offline')
        with self.db.write() as conn:
            for locker in lockers:
                for tx in conn.execute("SELECT * FROM transactions WHERE locker_id=? AND status='PENDING'",
                                       (locker,)).fetchall():
                    fail_safe(conn, tx)
                conn.execute('UPDATE lockers SET online=0 WHERE id=?', (locker,))
                self.seen.pop(locker, None)
                self.doors.pop(locker, None)
                self.closed_since.pop(locker, None)

    def disconnected(self):
        self.offline()
        self.sessions.clear()
        self.pickup_proofs.clear()
        self.boot = self.node_boot = ''
        self.node_sequence = self.central_sequence = 0
        for rpc_id, _, _, _ in list(self.rpc_pending.values()):
            self.reply(rpc_id, {'ok': False, 'error': 'central_disconnected'})
        self.rpc_pending.clear()
        self.command_deadlines.clear()

    def receive(self, m):
        now = self.clock()
        if m['target_node_id'] != 0:
            return
        kind, source, payload = m['message_type'], m['source_node_id'], m['payload']
        if source == 1:
            if kind == 'HELLO':
                if payload.get('candidate_contract') != 'central-v1':
                    return
                if self.boot != m['boot_id']:
                    self.disconnected()
                    self.boot = m['boot_id']
                    self.sequence = self.central_sequence = 0
                if m['sequence'] <= self.central_sequence:
                    return
                self.central_sequence = m['sequence']
                self.central_seen = now
                self.send('HELLO_ACK', {'ready': True})
                return
            if (not self.boot or m['boot_id'] != self.boot or m['sequence'] <= self.central_sequence):
                return
            self.central_sequence, self.central_seen = m['sequence'], now
            if kind == 'HEARTBEAT' and payload.get('node_online') is False:
                self.offline()
            elif kind == 'REQUEST':
                self.kiosk_request(m)
            elif kind == 'ERROR':
                self.finish_admin(m['request_id'], False, 'device_error')
                pending = self.rpc_pending.pop(m['request_id'], None)
                if pending:
                    self.reply(pending[0], {'ok': False, 'error': 'device_error'})
                self.command_error(m['request_id'])
            return
        if (source != 2 or not self.boot or now - self.central_seen > 5
                or payload.get('central_boot_id') != self.boot or m['locker_id'] not in ('L01', 'L02')
                or kind not in ('STATUS', 'ACK', 'COMMAND_RESULT', 'DOOR_EVENT', 'ERROR')):
            return
        # Central accepts new Node boots only through its own challenged STATUS poll.
        if m['boot_id'] != self.node_boot:
            if kind != 'STATUS':
                return
            if self.node_boot:
                self.offline()
                self.sessions.clear()
                self.pickup_proofs.clear()
            self.node_boot, self.node_sequence = m['boot_id'], 0
        if m['sequence'] <= self.node_sequence:
            return
        locker = m['locker_id']
        door = payload.get('door', 'UNKNOWN')
        if (door not in ('OPEN', 'CLOSED', 'UNKNOWN')
                or (kind in ('STATUS', 'DOOR_EVENT') and 'door' not in payload)):
            return
        self.node_sequence = m['sequence']
        if m['request_id'] in self.admin_pending and kind in ('ACK', 'COMMAND_RESULT', 'ERROR'):
            self.admin_evidence(m)
            self.telemetry()
            return
        self.seen[locker] = now
        if kind in ('STATUS', 'DOOR_EVENT', 'COMMAND_RESULT'):
            if door == 'CLOSED' and self.doors.get(locker) != 'CLOSED':
                self.closed_since[locker] = now
            elif door != 'CLOSED':
                self.closed_since.pop(locker, None)
            self.doors[locker] = door
        if kind == 'STATUS':
            self.stable_close_required |= 'closed_ms' in payload
            self.status(m)
            pending = self.rpc_pending.pop(m['request_id'], None)
            if pending:
                rpc_id, expected_locker, _, expected_boot = pending
                if expected_locker == locker and expected_boot == m['boot_id']:
                    self.reply(rpc_id, {'ok': True, 'locker_id': locker, 'door': door,
                                        'node_id': 2, 'source': 'device'})
                else:
                    self.reply(rpc_id, {'ok': False, 'error': 'device_restarted'})
        else:
            self.evidence(m)
        self.telemetry()

    def status(self, m):
        locker, boot = m['locker_id'], m['boot_id']
        with self.db.write() as conn:
            row = conn.execute('SELECT * FROM lockers WHERE id=?', (locker,)).fetchone()
            active = conn.execute('SELECT * FROM transactions WHERE locker_id=? AND active=1',
                                  (locker,)).fetchone()
            if active and row['boot_id'] and row['boot_id'] != boot:
                if active['status'] == 'PENDING':
                    fail_safe(conn, active)
                return
            if active and m['payload']['door'] == 'UNKNOWN':
                if active['status'] == 'PENDING':
                    fail_safe(conn, active)
                return
            if not active and row['state'] == 'AVAILABLE' and m['payload']['door'] != 'CLOSED':
                transition(conn, 'lockers', locker, 'UNKNOWN', None, None, locker)
            if not active and row['boot_id'] != boot:
                conn.execute('UPDATE lockers SET last_sequence=-1,last_observed_at=0 WHERE id=?', (locker,))
            # Snapshot sets connectivity only. It never invents a door cycle or frees a locker.
            conn.execute('UPDATE lockers SET online=1,boot_id=? WHERE id=?', (boot, locker))

    def evidence(self, m):
        kind, payload = m['message_type'], m['payload']
        tx_id = m['transaction_id']
        if tx_id not in self.sessions:
            return
        request, locker = self.sessions[tx_id]
        if locker != m['locker_id']:
            return
        with self.db.read() as conn:
            cmd = conn.execute('SELECT * FROM commands WHERE id=? AND transaction_id=?',
                               (m['request_id'], tx_id)).fetchone()
            attempted = conn.execute("SELECT 1 FROM gateway_attempts WHERE command_id=? AND outcome='SENT'",
                                     (m['request_id'],)).fetchone()
        if not cmd or not attempted:
            return
        if kind in ('ACK', 'COMMAND_RESULT', 'ERROR') and payload.get('action') != cmd['action']:
            return
        if kind == 'COMMAND_RESULT':
            event_kind = payload.get('result')
            if event_kind != cmd['action'] + '_APPLIED':
                return
        elif kind == 'DOOR_EVENT':
            event_kind = {'OPEN': 'DOOR_OPEN', 'CLOSED': 'DOOR_CLOSED', 'UNKNOWN': 'SENSOR'}[payload['door']]
        elif kind == 'ACK' and payload.get('status') == 'RECEIVED':
            event_kind = 'ACK'
        elif kind == 'ERROR':
            event_kind = 'ERROR'
        else:
            return
        try:
            ingest(self.db, DeviceEvent(event_id=f"2-{m['boot_id']}-{m['sequence']}",
                                       transaction_id=tx_id, locker_id=locker, boot_id=m['boot_id'],
                                       sequence=m['sequence'], observed_at=self.wall(), kind=event_kind,
                                       command_id=m['request_id'], door=payload.get('door', 'UNKNOWN')))
        except BusinessError:
            self.offline((locker,))
            self.send('ERROR', {'code': 'EVIDENCE_REJECTED'}, request, tx_id, locker)
            return
        with self.db.read() as conn:
            tx = conn.execute('SELECT status FROM transactions WHERE id=?', (tx_id,)).fetchone()
        status = ('COMPLETED' if tx['status'] == 'COMPLETED' else
                  'ERROR' if tx['status'] == 'EXCEPTION' else event_kind)
        if status in ('COMPLETED', 'ERROR', 'UNLOCK_APPLIED', 'DOOR_OPEN', 'DOOR_CLOSED'):
            self.send('STATUS', {'status': status}, request, tx_id, locker)
        if self.auto_dispatch:
            self.dispatch()

    def kiosk_request(self, m):
        payload, request = m['payload'], m['request_id']
        operation = payload.get('operation')
        if operation in ('PICKUP_VERIFY', 'PICKUP_CONFIRM'):
            self.pickup_request(m)
            return
        try:
            with self.db.write() as conn:
                actor = conn.execute("SELECT * FROM accounts WHERE id=? AND role='KIOSK'",
                                     (self.kiosk_id,)).fetchone()
                if not actor:
                    raise BusinessError(403, 'KIOSK_NOT_PROVISIONED')
                if operation == 'DEPOSIT':
                    if self.sessions:
                        raise BusinessError(409, 'KIOSK_BUSY')
                    data = DepositInput(**{k: payload[k] for k in ('room_code', 'recipient_phone', 'parcel_size')})
                    result = idempotent(conn, actor['id'], self.boot + '-' + request, 'gateway_deposit',
                                        data.model_dump(), lambda: allocate(conn, data))
                    status = 'ALLOCATED'
                elif operation == 'DEPOSIT_CONFIRM':
                    tx_id = m['transaction_id']
                    if self.sessions.get(tx_id, (None, None))[1] != m['locker_id']:
                        raise BusinessError(409, 'INVALID_SESSION')
                    tx = conn.execute("SELECT * FROM transactions WHERE id=? AND kind='DEPOSIT'", (tx_id,)).fetchone()
                    if not tx:
                        raise BusinessError(409, 'INVALID_SESSION')
                    result = idempotent(conn, actor['id'], self.boot + '-' + request, 'gateway_confirm',
                                        {'transaction_id': tx_id},
                                        lambda: confirm(conn, tx['parcel_id'], 'DEPOSIT', dict(actor)))
                    result['locker_id'] = m['locker_id']
                    status = 'COMPLETED' if result['status'] == 'STORED' else 'DOOR_CLOSED'
                else:
                    raise BusinessError(409, 'PICKUP_SELECTION_UNSUPPORTED' if operation == 'PICKUP_VERIFY'
                                        else 'NOT_SUPPORTED')
            tx_id, locker = result['transaction_id'], result['locker_id']
            self.sessions[tx_id] = (request, locker)
            self.send('RESPONSE' if status == 'ALLOCATED' else 'STATUS', {'status': status}, request, tx_id, locker)
            if self.auto_dispatch:
                self.dispatch()
        except (BusinessError, ValidationError, KeyError) as exc:
            self.send('RESPONSE', {'status': 'REJECTED', 'code': exc.code.upper() if isinstance(exc, BusinessError)
                                  else 'INVALID_INPUT'}, request, m['transaction_id'], m['locker_id'])

    def pickup_request(self, m):
        payload, request = m['payload'], m['request_id']
        request_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, f'locker:{self.boot}:{request}'))
        try:
            if not self.kiosk_session_hash:
                raise BusinessError(403, 'KIOSK_NOT_PROVISIONED')
            if payload.get('operation') == 'PICKUP_VERIFY':
                if (set(payload) != {'operation', 'room_code', 'pickup_code'}
                        or m['transaction_id'] or m['locker_id']):
                    raise ValueError('invalid_input')
                if self.sessions or self.admin_pending:
                    raise BusinessError(409, 'KIOSK_BUSY')
                if not self.boot or not any(self.clock() - seen <= 5 for seen in self.seen.values()):
                    raise BusinessError(409, 'DEVICE_OFFLINE')
                data = KioskTotpInput(room_code=payload['room_code'], totp=payload['pickup_code'])
                verified = kiosk_pickup.mutate(self.db, self.kiosk_id, self.kiosk_session_hash,
                                               request_uuid, 'kiosk_totp_verify', data.model_dump())
                if verified.status >= 400:
                    raise BusinessError(verified.status, verified.body['detail'])
                grant = verified.body
                parcel = grant['selected_parcel_id']
                selected = [p for p in grant['parcels'] if p['parcel_id'] == parcel]
                if len(selected) != 1 or self.clock() - self.seen.get(selected[0]['locker_id'], float('-inf')) > 5:
                    raise BusinessError(409, 'DEVICE_OFFLINE')
                proof = {key: grant[key] for key in ('authorization_id', 'authorization_token')}
                started = kiosk_pickup.mutate(self.db, self.kiosk_id, self.kiosk_session_hash,
                    str(uuid.uuid5(uuid.NAMESPACE_URL, request_uuid + ':pickup')), 'kiosk_pickup',
                    proof | {'parcel_id': parcel})
                if started.status >= 400:
                    raise BusinessError(started.status, started.body['detail'])
                result = started.body
                tx_id, locker = result['transaction_id'], result['locker_id']
                self.pickup_proofs[tx_id] = proof
                self.sessions[tx_id] = (request, locker)
                # Central must establish the authorized UI session BEFORE UNLOCK.
                self.send('RESPONSE', {'status': 'AUTHORIZED', 'app_selected': True, 'parcel_id': parcel},
                          request, tx_id, locker)
            else:
                tx_id, locker = m['transaction_id'], m['locker_id']
                if (set(payload) != {'operation'} or tx_id not in self.pickup_proofs
                        or self.sessions.get(tx_id, (None, None))[1] != locker):
                    raise BusinessError(409, 'INVALID_SESSION')
                result = kiosk_pickup.mutate(self.db, self.kiosk_id, self.kiosk_session_hash,
                    request_uuid, 'kiosk_confirm', self.pickup_proofs[tx_id] | {'transaction_id': tx_id})
                if result.status >= 400:
                    raise BusinessError(result.status, result.body['detail'])
                self.sessions[tx_id] = (request, locker)
                self.send('STATUS', {'status': 'COMPLETED' if result.body['completed'] else 'DOOR_CLOSED'},
                          request, tx_id, locker)
            if self.auto_dispatch:
                self.dispatch()
        except BusinessError as exc:
            code = {'totp_verification_failed': 'INVALID_CODE', 'totp_replayed': 'EXPIRED_CODE'}.get(exc.code, exc.code.upper())
            self.send('RESPONSE', {'status': 'REJECTED', 'code': code}, request, m['transaction_id'], m['locker_id'])
        except (security.KeyConfigurationError, security.SecretDecryptionError, sqlite3.Error):
            self.send('RESPONSE', {'status': 'REJECTED', 'code': 'BACKEND_UNAVAILABLE'},
                      request, m['transaction_id'], m['locker_id'])
        except (ValueError, KeyError):
            self.send('RESPONSE', {'status': 'REJECTED', 'code': 'INVALID_INPUT'},
                      request, m['transaction_id'], m['locker_id'])

    def dispatch(self, only=None):
        if not self.boot or self.clock() - self.central_seen > 5:
            return False
        sent = False
        with self.db.read() as conn:
            rows = conn.execute("SELECT c.*,t.locker_id FROM commands c JOIN transactions t ON t.id=c.transaction_id "
                                "WHERE c.status='PENDING' AND t.status='PENDING' AND NOT EXISTS "
                                '(SELECT 1 FROM gateway_attempts a WHERE a.command_id=c.id)').fetchall()
        for row in rows:
            if only and row['id'] != only:
                continue
            tx_id, locker = row['transaction_id'], row['locker_id']
            if tx_id not in self.sessions or self.clock() - self.seen.get(locker, float('-inf')) > 5:
                continue
            if (row['action'] == 'LOCK' and self.stable_close_required
                    and self.clock() - self.closed_since.get(locker, self.clock()) < 1.1):
                continue  # Node requires CLOSED stable for one second before actuation.
            # Persist BEFORE I/O. A crash/partial write is ambiguous, never retry it.
            with self.db.write() as conn:
                conn.execute('INSERT INTO gateway_attempts VALUES (?,?,?)', (row['id'], self.wall(), 'SENT'))
            self.command_deadlines[row['id']] = self.clock() + 3
            try:
                self.send('COMMAND', {'action': row['action'], 'node_boot_id': self.node_boot}, row['id'], tx_id, locker)
            except (OSError, ValueError):
                self.command_error(row['id'])
                raise
            sent = True
        return sent

    def command_error(self, command_id):
        self.command_deadlines.pop(command_id, None)
        with self.db.write() as conn:
            row = conn.execute('SELECT t.* FROM commands c JOIN transactions t ON t.id=c.transaction_id '
                               "WHERE c.id=? AND t.status='PENDING'", (command_id,)).fetchone()
            if row:
                conn.execute("UPDATE gateway_attempts SET outcome='ERROR' WHERE command_id=?", (command_id,))
                conn.execute("UPDATE commands SET status='ERROR' WHERE id=?", (command_id,))
                fail_safe(conn, row)

    def finish_admin(self, command_id, ok, error=None):
        pending = self.admin_pending.pop(command_id, None)
        if not pending:
            return
        rpc_id, locker, _, _ = pending
        status = 'APPLIED' if ok else 'ERROR'
        with self.db.write() as conn:
            admin_control.finish(conn, command_id, status)
        result = {'ok': ok, 'locker_id': locker, 'command_id': command_id,
                  'status': status, 'applied': ok}
        if error:
            result['error'] = error
        self.reply(rpc_id, result)

    def admin_evidence(self, m):
        _, locker, deadline, boot = self.admin_pending[m['request_id']]
        if (m['locker_id'] != locker or m['boot_id'] != boot or m['transaction_id']
                or self.clock() >= deadline):
            return
        with self.db.read() as conn:
            command = conn.execute('SELECT action FROM admin_commands WHERE id=?', (m['request_id'],)).fetchone()
        payload = m['payload']
        if payload.get('action') != command['action']:
            return
        if m['message_type'] == 'ERROR':
            self.finish_admin(m['request_id'], False, 'device_error')
        elif (m['message_type'] == 'COMMAND_RESULT'
              and payload.get('result') == command['action'] + '_APPLIED'
              and (command['action'] != 'LOCK' or payload.get('door') == 'CLOSED')):
            self.finish_admin(m['request_id'], True)

    def admin_rpc(self, rpc_id, locker, action):
        if not self.admin_id:
            self.reply(rpc_id, {'ok': False, 'error': 'admin_not_provisioned'})
            return
        if (not self.boot or self.clock() - self.central_seen > 5
                or self.clock() - self.seen.get(locker, float('-inf')) > 5):
            self.reply(rpc_id, {'ok': False, 'error': 'device_offline'})
            return
        if self.sessions:
            self.reply(rpc_id, {'ok': False, 'error': 'kiosk_busy'})
            return
        if len(self.admin_pending) >= 4:
            self.reply(rpc_id, {'ok': False, 'error': 'busy'})
            return
        if self.doors.get(locker) != 'CLOSED':
            self.reply(rpc_id, {'ok': False, 'error': 'door_not_closed'})
            return
        try:
            with self.db.write() as conn:
                command, fresh = admin_control.authorize(conn, self.admin_id, rpc_id, locker, action, self.wall())
        except BusinessError as exc:
            self.reply(rpc_id, {'ok': False, 'error': exc.code})
            return
        if not fresh:
            self.reply(rpc_id, {'ok': command['status'] == 'APPLIED', 'command_id': command['id'],
                                'locker_id': locker, 'status': command['status'],
                                'applied': command['status'] == 'APPLIED', 'duplicate': True})
            return
        command_id = command['id']
        self.admin_pending[command_id] = (rpc_id, locker, self.clock() + 3, self.node_boot)
        try:
            self.send('COMMAND', {'action': action, 'node_boot_id': self.node_boot,
                                  'control_mode': 'ADMIN'}, command_id, locker=locker)
        except (OSError, ValueError):
            self.finish_admin(command_id, False, 'serial_write_failed')
            raise
        self.telemetry()

    def rpc(self, rpc_id, raw):
        if not rpc_id.isdigit() or len(rpc_id) > 20:
            return
        if rpc_id in self.rpc_cache:
            self.reply(rpc_id, self.rpc_cache[rpc_id])
            return
        if any(p[0] == rpc_id for p in self.rpc_pending.values()):
            return
        if any(p[0] == rpc_id for p in self.admin_pending.values()):
            return
        if len(raw) > 1024:
            self.reply(rpc_id, {'ok': False, 'error': 'invalid_rpc'})
            return
        try:
            data = json.loads(raw, object_pairs_hook=unique_object)
            if not isinstance(data, dict) or set(data) != {'method', 'params'} or not isinstance(data['params'], dict):
                raise ValueError()
            method, params = data['method'], data['params']
            if (method in ('openLocker', 'lockLocker') and set(params) == {'locker_id'}
                    and params['locker_id'] in ('L01', 'L02')):
                self.admin_rpc(rpc_id, params['locker_id'], 'UNLOCK' if method == 'openLocker' else 'LOCK')
                return
            if method == 'getStatus' and set(params) == {'locker_id'} and params['locker_id'] in ('L01', 'L02'):
                locker = params['locker_id']
                if not self.boot or self.clock() - self.seen.get(locker, float('-inf')) > 5:
                    self.reply(rpc_id, {'ok': False, 'error': 'device_offline'})
                elif len(self.rpc_pending) >= 4:
                    self.reply(rpc_id, {'ok': False, 'error': 'busy'})
                else:
                    request = uuid.uuid4().hex
                    self.send('COMMAND', {'action': 'GET_STATUS', 'node_boot_id': self.node_boot}, request, locker=locker)
                    self.rpc_pending[request] = (rpc_id, locker, self.clock() + 3, self.node_boot)
                return
            if method == 'dispatchCommand' and set(params) == {'command_id'} and identifier(params['command_id']):
                sent = self.dispatch(params['command_id'])
                self.reply(rpc_id, {'ok': sent, 'status': 'DISPATCHED' if sent else 'REJECTED',
                                    'applied': False})
                return
            if (method == 'dispatchCommand' and set(params) == {'locker_id', 'action'}
                    and params['locker_id'] in ('L01', 'L02') and params['action'] in ('UNLOCK', 'LOCK')):
                with self.db.read() as conn:
                    row = conn.execute("SELECT c.id FROM commands c JOIN transactions t ON t.id=c.transaction_id "
                                       "WHERE t.locker_id=? AND c.action=? AND c.status='PENDING' AND t.status='PENDING'",
                                       (params['locker_id'], params['action'])).fetchone()
                sent = bool(row) and self.dispatch(row['id'])
                self.reply(rpc_id, {'ok': sent, 'status': 'DISPATCHED' if sent else 'REJECTED',
                                    'applied': False})
                return
            self.reply(rpc_id, {'ok': False, 'error': 'unsupported_method_or_params'})
        except (ValueError, TypeError, RecursionError):
            self.reply(rpc_id, {'ok': False, 'error': 'invalid_rpc'})

    def telemetry(self):
        now = self.clock()
        central_online = bool(self.boot) and now - self.central_seen <= 5
        values = {'gateway_online': True, 'central_online': central_online,
                  'node2_online': False, 'node_online': False}
        with self.db.read() as conn:
            for row in conn.execute('SELECT id,state,online,node_id FROM lockers ORDER BY id'):
                prefix = row['id'].lower() + '_'
                online = central_online and bool(row['online']) and now - self.seen.get(row['id'], float('-inf')) <= 5
                door = self.doors.get(row['id'], 'UNKNOWN') if online else 'UNKNOWN'
                values.update({prefix + 'online': online, prefix + 'node_id': row['node_id'],
                               prefix + 'state': row['state'],
                               prefix + 'door': door,
                               # Keep dashboards created with the earlier MQTT schema current.
                               prefix + 'business_state': row['state'], prefix + 'door_state': door})
                if row['node_id'] == 2:
                    values['node2_online'] |= online
                command = conn.execute('SELECT action,status FROM admin_commands WHERE locker_id=? '
                                       'ORDER BY created_at DESC,rowid DESC LIMIT 1', (row['id'],)).fetchone()
                if command:
                    values[prefix + 'admin_action'] = command['action']
                    values[prefix + 'admin_status'] = command['status']
            values['transaction_count'] = conn.execute("SELECT count(*) FROM transactions WHERE status='COMPLETED'").fetchone()[0]
            values['backend_online'] = True
        values['node_online'] = values['node2_online']
        self.publish(TELEMETRY, values)
        self.telemetry_at = now

    def tick(self):
        now = self.clock()
        for command_id, (_, _, deadline, _) in list(self.admin_pending.items()):
            if now >= deadline:
                self.finish_admin(command_id, False, 'device_timeout')
        if self.boot and now - self.central_seen > 5:
            self.disconnected()
        if self.boot and now - self.heartbeat_at >= 1:
            self.send('HEARTBEAT', {})
            self.heartbeat_at = now
        expired = [locker for locker, seen in self.seen.items() if now - seen > 5]
        if expired:
            self.offline(expired)
        for request, (rpc_id, _, deadline, _) in list(self.rpc_pending.items()):
            if now >= deadline:
                self.rpc_pending.pop(request)
                self.reply(rpc_id, {'ok': False, 'error': 'device_timeout'})
        for command_id, deadline in list(self.command_deadlines.items()):
            with self.db.read() as conn:
                cmd = conn.execute('SELECT status,transaction_id FROM commands WHERE id=?', (command_id,)).fetchone()
            if cmd['status'] != 'PENDING':
                self.command_deadlines.pop(command_id)
            elif now >= deadline:
                self.command_error(command_id)
                session = self.sessions.get(cmd['transaction_id'])
                if session and self.boot:
                    self.send('ERROR', {'code': 'COMMAND_TIMEOUT'}, session[0], cmd['transaction_id'], session[1])
        if self.auto_dispatch:
            self.dispatch()
        for tx_id in list(self.sessions):
            with self.db.read() as conn:
                row = conn.execute('SELECT status FROM transactions WHERE id=?', (tx_id,)).fetchone()
            if row and row['status'] in ('COMPLETED', 'CANCELLED'):
                self.sessions.pop(tx_id)
                self.pickup_proofs.pop(tx_id, None)
        if now - self.telemetry_at >= 2:
            self.telemetry()
