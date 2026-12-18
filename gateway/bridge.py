"""Trusted local USB boundary; no HTTP evidence endpoint or GPIO assumptions.

The serial protocol here requires matching firmware (not present in this checkout).
Never treat an ACK, a connected serial port, or a user confirmation as actuation.
"""
import json
import sqlite3
import time
from uuid import UUID, uuid4

from pydantic import ValidationError

from backend import kiosk_pickup, security
from backend.auth import digest
from backend.db import Database
from backend.devices import DeviceEvent, fail_safe, ingest
from backend.kiosk_api import KioskTotpInput
from backend.state import BusinessError


MAX_LINE_BYTES = 2048
LINK_TIMEOUT = 5
COMMAND_TTL_MS = 2000
LOCKERS = {'L01', 'L02'}
EVENTS = {'ACK', 'UNLOCK_APPLIED', 'LOCK_APPLIED', 'DOOR_OPEN', 'DOOR_CLOSED',
          'SENSOR', 'ERROR', 'OFFLINE'}


def identifier(value) -> str:
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError('invalid identifier')
    return value


def integer(value, minimum=0) -> int:
    if type(value) is not int or not minimum <= value < 1 << 63:
        raise ValueError('invalid integer')
    return value


class SerialBridge:
    """One Central, one node, one keypad flow. Call only from one worker thread.

    KIOSK bearer and authorization proofs remain on the PC, never in serial output.
    A new link suppresses all pre-existing commands; no restart UNLOCK replay.
    """

    def __init__(self, db: Database, bearer: str, send, *, clock=time.time, monotonic=time.monotonic):
        self.db, self.send = db, send
        self.clock, self.monotonic = clock, monotonic
        self.session_hash = digest(bearer)
        with db.read() as conn:
            actor = conn.execute('SELECT a.id FROM accounts a JOIN auth_sessions s ON s.account_id=a.id '
                                 "WHERE s.token_hash=? AND s.expires_at>? AND a.role='KIOSK'",
                                 (self.session_hash, clock())).fetchone()
            if actor is None:
                raise BusinessError(401, 'invalid_kiosk_session')
            self.actor_id = actor['id']
            self.sent = {row[0] for row in conn.execute('SELECT id FROM commands')}
        self.link_id = str(uuid4())
        self.boot_id = None
        self.grant = None
        self.transaction_id = None
        self.last_status = None
        self.started_at, self.started_mono = clock(), monotonic()
        self.last_node_uptime = 0
        with db.write() as conn:
            conn.execute('UPDATE lockers SET online=0 WHERE node_id=2')
        self.send({'kind': 'hello', 'version': 1, 'link_id': self.link_id, 'node_id': 2})

    def close(self):
        """Loss of physical liveness cannot silently resume an in-flight pickup."""
        self.boot_id = None
        self.grant = None
        self.transaction_id = None
        with self.db.write() as conn:
            for tx in conn.execute("SELECT t.* FROM transactions t JOIN lockers l ON l.id=t.locker_id "
                                   "WHERE t.status='PENDING' AND l.node_id=2").fetchall():
                fail_safe(conn, tx)
            conn.execute('UPDATE lockers SET online=0 WHERE node_id=2')

    def _node_status(self, data):
        uptime = integer(data['uptime_ms'])
        sequence = integer(data['sequence'])
        boot = identifier(data['boot_id'])
        doors = data['doors']
        if data.get('node_id') != 2 or not isinstance(doors, dict) or set(doors) != LOCKERS:
            raise ValueError('invalid node')
        if any(door not in ('OPEN', 'CLOSED', 'UNKNOWN') for door in doors.values()):
            raise ValueError('invalid door')
        if data['kind'] == 'ready':
            if self.boot_id or self.monotonic() - self.started_mono > 2:
                raise BusinessError(409, 'handshake_expired')
            self.boot_id, self.anchor_uptime = boot, uptime
            self.last_node_uptime = uptime
            with self.db.write() as conn:
                for locker in conn.execute('SELECT * FROM lockers WHERE node_id=2').fetchall():
                    active = conn.execute("SELECT * FROM transactions WHERE locker_id=? AND status='PENDING'",
                                          (locker['id'],)).fetchone()
                    if active:
                        # No recovery/replay of commands from an earlier connection.
                        fail_safe(conn, active)
                        continue
                    safe = (doors[locker['id']] == 'CLOSED'
                            and locker['state'] in ('AVAILABLE', 'OCCUPIED')
                            and locker['boot_id'] in (None, boot)
                            and sequence >= locker['last_sequence'])
                    if safe:
                        conn.execute('UPDATE lockers SET online=1,boot_id=?,last_sequence=?,last_observed_at=? WHERE id=?',
                                     (boot, sequence, self.started_at, locker['id']))
            self.send({'kind': 'ready_result', 'ok': True})
        elif not self.boot_id or boot != self.boot_id or uptime < self.last_node_uptime:
            self.close()
            raise BusinessError(409, 'node_restart_or_clock_reset')
        elif not 0 <= round(self.monotonic() - self.started_mono, 6) - (uptime - self.anchor_uptime) / 1000 <= 5:
            raise BusinessError(409, 'stale_node_status')
        self.last_node_uptime = uptime
        self.doors = doors.copy()
        with self.db.write() as conn:
            for locker, door in doors.items():
                active = conn.execute("SELECT * FROM transactions WHERE locker_id=? AND status='PENDING'",
                                      (locker,)).fetchone()
                if active and (door == 'UNKNOWN' or (door != 'CLOSED' and active['closed_sequence'] is not None)):
                    fail_safe(conn, active)
                elif door != 'CLOSED' and active is None:
                    conn.execute('UPDATE lockers SET online=0 WHERE id=?', (locker,))
        # Heartbeats are liveness only, never synthetic OPEN/CLOSED or LOCK evidence.
        self.last_status = self.monotonic()

    def _event(self, data):
        if not self.boot_id or data.get('boot_id') != self.boot_id or data.get('node_id') != 2:
            raise BusinessError(409, 'invalid_node_session')
        kind = data['event_kind']
        door = data.get('door', 'UNKNOWN')
        uptime = integer(data['uptime_ms'])
        if (kind not in EVENTS or data['locker_id'] not in LOCKERS
                or door not in ('OPEN', 'CLOSED', 'UNKNOWN')):
            raise ValueError('invalid event')
        if (kind == 'DOOR_OPEN' and door != 'OPEN') or (kind == 'DOOR_CLOSED' and door != 'CLOSED'):
            raise ValueError('contradictory door event')
        # Bound monotonic node time to this fresh challenge. Receipt time alone is
        # not evidence of freshness: buffered old door/servo events must expire.
        observed = self.started_at + (uptime - self.anchor_uptime) / 1000
        # Remove sub-microsecond floating point cancellation at millisecond edges.
        elapsed = round(self.monotonic() - self.started_mono, 6)
        age = elapsed - (uptime - self.anchor_uptime) / 1000
        if not 0 <= age <= 5 or uptime < self.last_node_uptime:
            raise BusinessError(409, 'stale_device_event')
        command_id = data.get('command_id')
        if command_id is not None:
            command_id = identifier(command_id)
        event = DeviceEvent(identifier(data['event_id']), identifier(data['transaction_id']),
                            data['locker_id'], self.boot_id, integer(data['sequence']), observed,
                            kind, command_id, door)
        ingest(self.db, event)
        self.last_node_uptime = uptime
        if kind != 'ACK':
            self.doors[event.locker_id] = door
        self.send({'kind': 'event_result', 'event_id': event.event_id, 'ok': True})

    def _mutation(self, request_id, operation, body):
        return kiosk_pickup.mutate(self.db, self.actor_id, self.session_hash,
                                   request_id, operation, body)

    def _kiosk(self, data, request_id):
        kind = data['kind']
        if kind == 'verify':
            if self.transaction_id:
                state = kiosk_pickup.pickup_status(self.db, self.actor_id, self.session_hash,
                                                   self.transaction_id, self.grant['authorization_token'])
                if not state['completed']:
                    raise BusinessError(409, 'kiosk_busy')
                self.grant, self.transaction_id = None, None
            # A fresh person attempting authentication must not inherit the previous
            # person's unused choices if their OTP fails. Exact retries rederive it.
            self.grant = None
            body = KioskTotpInput.model_validate({key: data[key] for key in ('room_code', 'totp')})
            result = self._mutation(request_id, 'kiosk_totp_verify', body.model_dump())
            if result.status < 400:
                self.grant = result.body
                return result.status, {'flow_id': self.grant['authorization_id'],
                                       'expires_at': self.grant['expires_at'], 'parcels': self.grant['parcels']}
        else:
            if self.grant is None or identifier(data['flow_id']) != self.grant['authorization_id']:
                raise BusinessError(403, 'invalid_pickup_authorization')
            proof = {key: self.grant[key] for key in ('authorization_id', 'authorization_token')}
            if kind == 'select':
                result = self._mutation(request_id, 'kiosk_pickup',
                                        proof | {'parcel_id': identifier(data['parcel_id'])})
                if result.status < 400:
                    self.transaction_id = result.body['transaction_id']
            elif kind == 'confirm' and self.transaction_id:
                result = self._mutation(request_id, 'kiosk_confirm',
                                        proof | {'transaction_id': self.transaction_id})
            elif kind == 'status' and self.transaction_id:
                return 200, kiosk_pickup.pickup_status(self.db, self.actor_id, self.session_hash,
                                                       self.transaction_id, proof['authorization_token'])
            else:
                raise BusinessError(409, 'pickup_not_started')
        return result.status, result.body

    def receive(self, line: bytes):
        """One complete bounded JSON line. Redacted errors; never echo raw inputs."""
        request_id = None
        try:
            if len(line) > MAX_LINE_BYTES or not line.endswith(b'\n'):
                raise ValueError('invalid frame')
            data = json.loads(line.decode('utf-8'))
            if not isinstance(data, dict) or data.get('link_id') != self.link_id:
                raise ValueError('invalid link')
            kind = data['kind']
            if kind in ('ready', 'node_status'):
                self._node_status(data)
                return
            if not self.boot_id or self.last_status is None or self.monotonic() - self.last_status > LINK_TIMEOUT:
                raise BusinessError(503, 'device_offline')
            if kind == 'device_event':
                self._event(data)
                return
            request_id = identifier(data['request_id'])
            if kind not in ('verify', 'select', 'confirm', 'status'):
                raise ValueError('invalid operation')
            status, body = self._kiosk(data, request_id)
            self.send({'kind': 'kiosk_result', 'request_id': request_id,
                       'status': status, 'body': body})
        except BusinessError as exc:
            self.send({'kind': 'error', 'request_id': request_id, 'status': exc.status, 'detail': exc.code})
        except (security.KeyConfigurationError, security.SecretDecryptionError):
            self.send({'kind': 'error', 'request_id': request_id, 'status': 503, 'detail': 'totp_service_unavailable'})
        except (ValueError, KeyError, TypeError, ValidationError, UnicodeError):
            self.send({'kind': 'error', 'request_id': request_id, 'status': 422, 'detail': 'invalid_serial_message'})
        except sqlite3.Error:
            self.send({'kind': 'error', 'request_id': request_id, 'status': 503, 'detail': 'database_unavailable'})

    def tick(self):
        """Poll durable intents, at most one send per command per USB connection.

        ACK loss never triggers automatic UNLOCK retry. Timeout requires inspection.
        LOCK must still have fresh CLOSED evidence at the time of dispatch.
        """
        if self.monotonic() - (self.last_status if self.last_status is not None else self.started_mono) > LINK_TIMEOUT:
            self.close()
            raise BusinessError(503, 'device_offline')
        if not self.boot_id:
            return
        with self.db.read() as conn:
            rows = conn.execute("SELECT c.*,t.locker_id,t.closed_at,l.online,l.boot_id FROM commands c "
                                "JOIN transactions t ON t.id=c.transaction_id JOIN lockers l ON l.id=t.locker_id "
                                "WHERE c.status='PENDING' AND t.status='PENDING' AND l.node_id=2").fetchall()
        for row in rows:
            if not row['online'] or row['boot_id'] != self.boot_id:
                continue
            if not 0 <= self.clock() - row['created_at'] <= 5:
                self.close()
                raise BusinessError(409, 'command_expired')
            if row['id'] in self.sent:
                continue
            if row['action'] == 'LOCK' and (row['closed_at'] is None
                    or not 0 <= self.clock() - row['closed_at'] <= 5
                    or self.doors[row['locker_id']] != 'CLOSED'):
                continue
            self.sent.add(row['id'])  # Mark BEFORE I/O: uncertain write must never auto-retry.
            deadline = self.anchor_uptime + int((self.monotonic() - self.started_mono) * 1000) + COMMAND_TTL_MS
            self.send({'kind': 'command', 'link_id': self.link_id, 'node_id': 2, 'boot_id': self.boot_id,
                       'command_id': row['id'], 'transaction_id': row['transaction_id'],
                       'locker_id': row['locker_id'], 'action': row['action'], 'deadline_uptime_ms': deadline})
