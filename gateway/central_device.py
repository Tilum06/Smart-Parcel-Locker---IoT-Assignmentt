"""ESP-NOW evidence relayed by Central; only fresh challenged snapshots set liveness."""
import logging
from uuid import uuid4, uuid5, NAMESPACE_URL
from backend.devices import DeviceEvent, fail_safe, ingest
from backend.state import BusinessError, log as audit_log

log = logging.getLogger(__name__)
LOCKERS = ('L01', 'L02')


class CentralDevice:
    def __init__(self, bridge):
        self.bridge = bridge
        self.polls = {}
        self.snapshots = {}
        self.node_boot = None
        self.sequence = 0
        self.anchor = None
        self.poll_at = -10.0
        self.poll_index = 0
        self.known = {}
        with bridge.db.write() as conn:
            self.sent = {r[0] for r in conn.execute('SELECT id FROM commands')}
            for tx in conn.execute("SELECT t.* FROM transactions t JOIN lockers l ON l.id=t.locker_id WHERE t.status='PENDING' AND l.node_id=2").fetchall():
                fail_safe(conn, tx)  # Never resume/replay a previous USB session.
            conn.execute('UPDATE lockers SET online=0 WHERE node_id=2')

    def offline(self, reason, locker=None, *, notify=True):
        b = self.bridge
        with b.db.write() as conn:
            for tx in conn.execute("SELECT t.* FROM transactions t JOIN lockers l ON l.id=t.locker_id WHERE t.status='PENDING' AND l.node_id=2").fetchall():
                if locker is None or tx['locker_id'] == locker:
                    fail_safe(conn, tx)
            if locker:
                conn.execute('UPDATE lockers SET online=0 WHERE id=?', (locker,))
            else:
                conn.execute('UPDATE lockers SET online=0 WHERE node_id=2')
        if notify and b.flow and (locker is None or b.flow['locker_id'] == locker):
            b.progress('ERROR', code=reason)
        if locker:
            self.snapshots.pop(locker, None)
        else:
            self.snapshots.clear()
        log.warning('Node unavailable reason=%s locker=%s; no command replay', reason, locker or 'ALL')

    def ready(self, locker):
        s = self.snapshots.get(locker)
        return bool(s and s['ready'] and s['door'] == 'CLOSED' and s['closed_ms'] >= 1000
                    and self.bridge.monotonic() - s['mono'] <= 5)

    def poll(self):
        b = self.bridge
        if not b.boot or b.monotonic() - self.poll_at < 1.5:
            return
        self.poll_at = b.monotonic()
        locker = LOCKERS[self.poll_index % 2]; self.poll_index += 1
        request = str(uuid4())
        self.polls[request] = (locker, b.monotonic(), b.clock())
        b.emit('COMMAND', {'action': 'GET_STATUS'}, request, locker=locker)

    def receive(self, m):
        b = self.bridge; p = m['payload']
        if not b.boot or p.get('central_boot_id') != b.boot or m['locker_id'] not in LOCKERS:
            return
        uptime = p.get('uptime_ms')
        if type(uptime) is not int or not 0 <= uptime < 2**32:
            return
        if m['message_type'] == 'STATUS':
            challenge = self.polls.pop(m['request_id'], None)
            if not challenge or challenge[0] != m['locker_id'] or m['transaction_id'] or b.monotonic()-challenge[1] > 1.5:
                return
            if p.get('door') not in ('OPEN', 'CLOSED', 'UNKNOWN') or type(p.get('ready')) is not bool or type(p.get('closed_ms')) is not int:
                return
            if m['boot_id'] != self.node_boot:
                if self.node_boot:
                    self.offline('NODE_RESTART')
                self.node_boot = m['boot_id']; self.sequence = 0
            if m['sequence'] <= self.sequence:
                return
            self.sequence = m['sequence']
            self.anchor = (uptime, b.monotonic(), b.clock())
            s = dict(boot=m['boot_id'], uptime=uptime, mono=b.monotonic(), ready=p['ready'],
                     door=p['door'], closed_ms=p['closed_ms'])
            self.snapshots[m['locker_id']] = s
            self._snapshot(m, s)
            log.info('Node STATUS locker=%s door=%s driver_ready=%s closed_ms=%d uptime_ms=%d',
                     m['locker_id'], s['door'], s['ready'], s['closed_ms'], uptime)
            return
        if m['boot_id'] != self.node_boot or m['sequence'] <= self.sequence or not self.anchor:
            return
        if p.get('action') == 'RECOVER_LOCK':
            self._recovery(m)
            return
        command = self.known.get(m['request_id'])
        if not command or command[:2] != (m['transaction_id'], m['locker_id']):
            return
        kind = m['message_type']; action = command[2]
        if kind in ('ACK', 'COMMAND_RESULT', 'ERROR') and p.get('action') != action:
            return
        door = p.get('door', 'UNKNOWN')
        if door not in ('OPEN', 'CLOSED', 'UNKNOWN'):
            return
        if kind == 'ACK' and p.get('status') == 'RECEIVED':
            event_kind = 'ACK'
        elif kind == 'COMMAND_RESULT' and p.get('result') == action + '_APPLIED':
            event_kind = p['result']
        elif kind == 'DOOR_EVENT' and door in ('OPEN', 'CLOSED'):
            event_kind = 'DOOR_' + door
        elif kind == 'ERROR':
            event_kind = 'ERROR'
            code = p.get('code')
            code = code if code in ('CYCLE_TIMEOUT','CONTACT_LOST','PWM_FAILED','NEED_CLOSED_1S',
                                    'NEED_DOOR_CYCLE','COMMAND_EXPIRED','BOOT_OR_TRANSACTION') else 'NODE_ERROR'
            log.warning('Node command failed locker=%s action=%s code=%s', m['locker_id'], action, code)
        else:
            return
        observed = self.observed(uptime)
        if observed is None:
            self.offline('STALE_NODE_EVENT', m['locker_id']); return
        self.sequence = m['sequence']
        if kind == 'DOOR_EVENT' and m['locker_id'] in self.snapshots:
            # A debounced CLOSED event is not yet CLOSED-for-1s. Wait for a new
            # challenged snapshot before dispatching LOCK; do not reuse boot status.
            self.snapshots[m['locker_id']]['door'] = door
            self.snapshots[m['locker_id']]['closed_ms'] = 0
        event = DeviceEvent(str(uuid5(NAMESPACE_URL, f"spl:{self.node_boot}:{m['sequence']}:{m['locker_id']}")),
                            m['transaction_id'], m['locker_id'], self.node_boot, m['sequence'], observed,
                            event_kind, m['request_id'], door)
        try:
            ingest(b.db, event)
        except BusinessError as exc:
            log.warning('Node evidence rejected code=%s', exc.code)
            self.offline('INVALID_DEVICE_EVIDENCE', m['locker_id']); return
        if kind == 'COMMAND_RESULT':
            self.known[m['request_id']] = command[:3] + (None,)
        b.progress(event_kind)
        if kind == 'ERROR':
            self.offline('NODE_COMMAND_ERROR', m['locker_id'])

    def _recovery(self, m):
        """Physical close-only recovery is audited separately from parcel completion."""
        b = self.bridge; p = m['payload']; kind = m['message_type']
        if self.observed(p['uptime_ms']) is None:
            return
        if kind == 'ACK' and p.get('status') == 'RECEIVED':
            event = 'RECOVERY_LOCK_REQUESTED'
        elif kind == 'COMMAND_RESULT' and p.get('result') == 'RECOVER_LOCK_APPLIED' and p.get('door') == 'CLOSED':
            event = 'RECOVERY_LOCK_APPLIED'
        elif kind == 'ERROR':
            event = 'RECOVERY_LOCK_ERROR'
        else:
            return
        with b.db.write() as conn:
            tx = conn.execute('SELECT * FROM transactions WHERE id=? AND locker_id=?',
                              (m['transaction_id'], m['locker_id'])).fetchone()
            # Standalone debug/reboot recovery has no business transaction to alter.
            if tx and tx['status'] in ('PENDING','EXCEPTION'):
                if tx['status'] == 'PENDING':
                    fail_safe(conn, tx)
                audit_log(conn, tx['parcel_id'], tx['id'], tx['locker_id'], event)
                conn.execute('UPDATE lockers SET online=0 WHERE id=?', (tx['locker_id'],))
        self.sequence = m['sequence']
        for request, context in list(self.known.items()):
            if context[:2] == (m['transaction_id'],m['locker_id']):
                self.known[request] = context[:3] + (None,)
        log.info('Node recovery locker=%s event=%s; no parcel completion', m['locker_id'], event)

    def observed(self, uptime):
        b = self.bridge
        base_uptime, base_mono, base_wall = self.anchor
        delta = (uptime - base_uptime) / 1000
        # Bound timestamp reconstruction by a fresh <=1.5s challenge round trip.
        # A snapshot can establish liveness, never OPEN/CLOSED cycle or actuation.
        age = b.monotonic() - (base_mono + delta)
        if delta < 0 or not -1.5 <= age <= 5:
            return None
        return min(b.clock(), base_wall + delta)

    def _snapshot(self, m, s):
        b = self.bridge; sensor = None
        with b.db.write() as conn:
            row = conn.execute('SELECT * FROM lockers WHERE id=?', (m['locker_id'],)).fetchone()
            tx = conn.execute('SELECT * FROM transactions WHERE locker_id=? AND active=1', (m['locker_id'],)).fetchone()
            if tx and (tx['status'] != 'PENDING' or not s['ready'] or s['door'] == 'UNKNOWN'
                       or (tx['boot_id'] and tx['boot_id'] != s['boot'])
                       or (tx['closed_sequence'] is not None and s['door'] != 'CLOSED')):
                if tx['status'] == 'PENDING':
                    fail_safe(conn, tx)
                conn.execute('UPDATE lockers SET online=0 WHERE id=?', (row['id'],))
                return
            online = int(s['ready'] and (bool(tx) or self.ready(row['id'])) and row['state'] not in ('UNKNOWN','FAULT','MAINTENANCE'))
            conn.execute('UPDATE lockers SET online=?,boot_id=? WHERE id=?', (online,s['boot'],row['id']))
            if tx and tx['boot_id'] and tx['closed_sequence'] is not None and s['door'] == 'CLOSED':
                sensor = DeviceEvent(str(uuid5(NAMESPACE_URL, f"spl:{s['boot']}:{m['sequence']}:{row['id']}")),
                                     tx['id'],row['id'],s['boot'],m['sequence'],b.clock(),'SENSOR',None,'CLOSED')
            else:
                conn.execute('UPDATE lockers SET last_sequence=?,last_observed_at=? WHERE id=?', (m['sequence'],b.clock(),row['id']))
        if sensor:
            try:
                ingest(b.db,sensor)
            except BusinessError as exc:
                log.warning('Snapshot refresh rejected code=%s',exc.code)

    def tick(self):
        b = self.bridge; now = b.monotonic()
        self.polls = {k:v for k,v in self.polls.items() if now-v[1] <= 3}
        for locker,s in list(self.snapshots.items()):
            if now-s['mono'] > 5:
                self.offline('NODE_OFFLINE',locker)
        for command, context in list(self.known.items()):
            if context[3] is not None and now-context[3] > 3:
                self.known[command] = context[:3] + (None,)
                self.offline('COMMAND_TIMEOUT',context[1])
        self.poll()
        if not b.flow:
            return
        with b.db.read() as conn:
            rows = conn.execute("SELECT c.*,t.locker_id,t.closed_at,t.confirmed,l.online,l.boot_id FROM commands c JOIN transactions t ON t.id=c.transaction_id JOIN lockers l ON l.id=t.locker_id WHERE c.transaction_id=? AND c.status='PENDING' AND t.status='PENDING'", (b.flow['transaction_id'],)).fetchall()
        for row in rows:
            if row['id'] in self.sent:
                continue
            if not row['online'] or row['boot_id'] != self.node_boot:
                self.offline('NODE_UNAVAILABLE',row['locker_id']); return
            if not 0 <= b.clock()-row['created_at'] <= 5:
                self.offline('COMMAND_EXPIRED',row['locker_id']); return
            s = self.snapshots.get(row['locker_id'])
            if not s or now-s['mono'] > 5:
                self.offline('NODE_OFFLINE',row['locker_id']); return
            if row['action'] == 'LOCK' and (not row['confirmed'] or row['closed_at'] is None
                    or not 0 <= b.clock()-row['closed_at'] <= 5 or not self.ready(row['locker_id'])):
                continue
            self.sent.add(row['id'])  # Persisted intent exists; uncertain writes are never retried.
            self.known[row['id']] = (row['transaction_id'],row['locker_id'],row['action'],now)
            estimated = s['uptime'] + int((now-s['mono'])*1000)
            deadline = str((estimated+2000) % 2**32)
            b.progress('LOCKING' if row['action'] == 'LOCK' else 'UNLOCKING')
            b.emit('COMMAND', {'action':row['action'],'node_boot_id':self.node_boot,'deadline_ms':deadline},
                   row['id'],row['transaction_id'],row['locker_id'])
