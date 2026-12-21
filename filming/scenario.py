"""Scripted presentation state, not hardware evidence or authentication."""
from copy import deepcopy
import heapq
import itertools
import threading
import time
import uuid


class ScenarioError(ValueError):
    pass


class Scenario:
    def __init__(self, clock=time.monotonic, *, seed_parcel=True):
        self.clock = clock
        self.seed_parcel = seed_parcel
        self.lock = threading.RLock()
        self.order = itertools.count()
        self.boot = ''
        self.sequence = 0
        self.central_seen = float('-inf')
        self.generation = 0
        self.reset()

    def reset(self):
        with self.lock:
            self.generation += 1
            self.parcels = []
            self.notifications = []
            self.slots = {key: {'id': key, 'size': size, 'state': 'AVAILABLE', 'door': 'CLOSED'}
                          for key, size in [('L01', 'S'), ('L02', 'M')]}
            if self.seed_parcel:
                self.parcels.append(dict(id=uuid.uuid4().hex, room_code='0531', locker_id='L01',
                    size='S', status='STORED', pickup_code='246810',
                    created_at=int(time.time()), collected_at=None))
                self.slots['L01']['state'] = 'OCCUPIED'
                self.notifications.append(dict(id=uuid.uuid4().hex, title='Bạn có bưu kiện chờ nhận',
                                               locker_id='L01', demo_mode=True))
            self.pending = []
            self.requests = set()
            self.busy = False
            self.pending_deposit = None
            self.serial_display('RESET')

    def serial_display(self, status):
        self._schedule(0, 'DIAGNOSTIC', {'component': 'FILMING_SCENARIO', 'scenario_status': status})

    def _schedule(self, delay, kind, payload, request='', tx='', locker='', effect=None):
        heapq.heappush(self.pending, (self.clock() + delay, next(self.order),
                       dict(kind=kind, payload=payload, request=request, tx=tx, locker=locker,
                            effect=effect, boot=self.boot)))

    def connect(self, packet):
        if packet['payload'].get('filming_demo') is not True:
            raise ScenarioError('Use the central_filming_demo firmware, not production firmware')
        with self.lock:
            if self.boot != packet['boot_id']:
                if self.busy:
                    raise ScenarioError('Central restarted during the scene; reset scenario before continuing')
                self.boot = packet['boot_id']
                self.sequence = 0
                self.requests.clear()
            self.central_seen = self.clock()
            return self.envelope('HELLO_ACK', {'ready': True, 'filming_demo': True})

    def envelope(self, kind, payload, request='', tx='', locker=''):
        if kind not in ('HELLO_ACK', 'HEARTBEAT', 'RESPONSE', 'STATUS', 'DIAGNOSTIC'):
            raise ScenarioError('Filming transport never sends actuator commands')
        self.sequence += 1
        return dict(protocol_version=1, message_type=kind, source_node_id=0, target_node_id=1,
                    request_id=request or uuid.uuid4().hex, transaction_id=tx, locker_id=locker,
                    boot_id=self.boot, sequence=self.sequence, payload=payload)

    def handle(self, packet):
        if packet['source_node_id'] != 1 or packet['target_node_id'] != 0:
            return []
        if packet['message_type'] == 'HELLO':
            return [self.connect(packet)]
        with self.lock:
            if not self.boot or packet['boot_id'] != self.boot:
                return []
            self.central_seen = self.clock()
            if packet['message_type'] != 'REQUEST':
                return []
            key = (self.boot, packet['request_id'])
            if key in self.requests:
                return []
            if len(self.requests) >= 1024:
                raise ScenarioError('Reset scenario before recording more scenes')
            self.requests.add(key)
            payload = packet['payload']
            try:
                if payload.get('operation') == 'DEPOSIT':
                    self.deposit(payload.get('room_code', ''), payload.get('recipient_phone', ''),
                                 payload.get('parcel_size', ''), packet['request_id'])
                elif payload.get('operation') == 'DEPOSIT_CONFIRM':
                    pending = self.pending_deposit
                    if not pending or (packet['transaction_id'], packet['locker_id']) != (pending['tx'], pending['locker']):
                        raise ScenarioError('Deposit confirmation does not match the current scene')
                    self.confirm_deposit(pending['parcel_id'], request=packet['request_id'])
                elif payload.get('operation') == 'PICKUP_VERIFY':
                    self.pickup(payload.get('room_code', ''), payload.get('pickup_code', ''),
                                request=packet['request_id'])
                else:
                    raise ScenarioError('Wait for the scripted scene to finish')
            except ScenarioError:
                return [self.envelope('RESPONSE', {'status': 'REJECTED', 'code': 'DEMO_NOT_READY'},
                                      packet['request_id'], packet['transaction_id'], packet['locker_id'])]
            return []

    def deposit(self, room, phone, size, request=''):
        with self.lock:
            if self.busy:
                raise ScenarioError('A scene is already running')
            if not isinstance(room, str) or not room.isascii() or not room.isdigit() or len(room) > 20:
                raise ScenarioError('Enter a numeric demo room')
            if not isinstance(phone, str) or not phone.isascii() or not phone.isdigit() or not 8 <= len(phone) <= 15:
                raise ScenarioError('Enter a demo phone number (8-15 digits)')
            if size not in ('S', 'M'):
                raise ScenarioError('Choose S or M')
            available = [s for s in self.slots.values() if s['state'] == 'AVAILABLE' and (size == 'S' or s['size'] == 'M')]
            if not available:
                raise ScenarioError('No free demo locker; collect a parcel or reset')
            slot = available[0]
            parcel = dict(id=uuid.uuid4().hex, room_code=room, locker_id=slot['id'], size=size,
                          status='DEPOSITING', pickup_code=f'{246810 + len(self.parcels):06d}',
                          created_at=int(time.time()), collected_at=None)
            # Phone is a keypad prop only; never retained or sent to cloud.
            self.parcels.append(parcel)
            self._scene(parcel, 'DEPOSIT', request)
            return deepcopy(parcel)

    def pickup(self, room, code, request='', parcel_id=None):
        with self.lock:
            if self.busy:
                raise ScenarioError('A scene is already running')
            parcel = next((p for p in reversed(self.parcels) if p['room_code'] == room and
                           p['pickup_code'] == code and p['status'] == 'STORED' and
                           (parcel_id is None or parcel_id == p['id'])), None)
            if not parcel:
                raise ScenarioError('Use the demo pickup code shown on the parcel')
            self._scene(parcel, 'PICKUP', request)
            return deepcopy(parcel)

    def _scene(self, parcel, kind, request):
        self.busy = True
        slot = self.slots[parcel['locker_id']]
        slot['state'] = 'DEPOSITING' if kind == 'DEPOSIT' else 'COLLECTING'
        parcel['status'] = 'DEPOSITING' if kind == 'DEPOSIT' else 'PICKUP_PENDING'
        tx = uuid.uuid4().hex
        if request:
            self._schedule(0, 'RESPONSE', {'status': 'ALLOCATED' if kind == 'DEPOSIT' else 'AUTHORIZED',
                                         'app_selected': True}, request, tx, slot['id'])
        if kind == 'DEPOSIT':
            # Wait for the operator's explicit confirmation, never a simulated
            # door cycle or elapsed time, before finishing a filming deposit.
            slot['door'] = 'OPEN'
            self.pending_deposit = dict(parcel_id=parcel['id'], tx=tx, locker=slot['id'],
                                        request=request, confirmed=False)
            return
        for delay, status, effect in [(0.4, 'UNLOCK_APPLIED', 'unlock'), (1.0, 'DOOR_OPEN', 'open'),
                                      (3.0, 'DOOR_CLOSED', 'closed'), (3.5, 'LOCKING', None),
                                      (4.2, 'COMPLETED', 'finish')]:
            if request:
                self._schedule(delay, 'STATUS', {'status': status}, request, tx, slot['id'],
                               (effect, parcel['id'], kind) if effect else None)
            else:
                self._schedule(delay, 'DIAGNOSTIC', {'component': 'FILMING_SCENARIO',
                               'scenario_status': f'{kind}_{status}', 'locker_id': slot['id']},
                               effect=(effect, parcel['id'], kind) if effect else None)

    def confirm_deposit(self, parcel_id, request=''):
        with self.lock:
            pending = self.pending_deposit
            if not pending or pending['parcel_id'] != parcel_id or pending['confirmed']:
                raise ScenarioError('No matching deposit awaiting confirmation')
            pending['confirmed'] = True
            if pending['request']:
                self._schedule(.35, 'STATUS', {'status': 'COMPLETED'}, request or pending['request'],
                               pending['tx'], pending['locker'], ('finish', parcel_id, 'DEPOSIT'))
            else:
                self._schedule(.35, 'DIAGNOSTIC', {'component': 'FILMING_SCENARIO',
                    'scenario_status': 'DEPOSIT_COMPLETED', 'locker_id': pending['locker']},
                    effect=('finish', parcel_id, 'DEPOSIT'))

    def advance(self):
        with self.lock:
            result = []
            while self.pending and self.pending[0][0] <= self.clock():
                _, _, event = heapq.heappop(self.pending)
                if event['effect']:
                    action, parcel_id, kind = event['effect']
                    parcel = next(p for p in self.parcels if p['id'] == parcel_id)
                    slot = self.slots[parcel['locker_id']]
                    if action == 'open':
                        slot['door'] = 'OPEN'
                    elif action == 'closed':
                        slot['door'] = 'CLOSED'
                    elif action == 'finish':
                        parcel['status'] = 'STORED' if kind == 'DEPOSIT' else 'COMPLETED'
                        slot['state'] = 'OCCUPIED' if kind == 'DEPOSIT' else 'AVAILABLE'
                        slot['door'] = 'CLOSED'
                        if kind == 'PICKUP':
                            parcel['collected_at'] = int(time.time())
                        self.notifications.insert(0, dict(id=uuid.uuid4().hex,
                            title='Gửi hàng thành công' if kind == 'DEPOSIT' else 'Nhận hàng thành công',
                            locker_id=slot['id'], demo_mode=True))
                        self.busy = False
                        if kind == 'DEPOSIT':
                            self.pending_deposit = None
                if self.boot and event['boot'] in ('', self.boot):
                    result.append(self.envelope(event['kind'], event['payload'], event['request'], event['tx'], event['locker']))
            return result

    def snapshot(self):
        with self.lock:
            return deepcopy(dict(demo_mode=True, simulated=True, scenario_id=self.generation,
                central_connected=bool(self.boot) and self.clock() - self.central_seen <= 5,
                busy=self.busy, lockers=list(self.slots.values()), parcels=self.parcels,
                deposit_confirmation=dict(parcel_id=self.pending_deposit['parcel_id'],
                    locker_id=self.pending_deposit['locker'],
                    waiting=not self.pending_deposit['confirmed']) if self.pending_deposit else None,
                notifications=self.notifications[:30]))

    def telemetry(self):
        snapshot = self.snapshot()
        values = dict(demo_mode=True, simulated=True, scenario_source='filming',
                      gateway_online=True, backend_online=True,
                      central_online=snapshot['central_connected'], node_online=True, node2_online=True,
                      transaction_count=sum(1 + (p['status'] == 'COMPLETED') for p in snapshot['parcels']
                                            if p['status'] in ('STORED', 'PICKUP_PENDING', 'COMPLETED')))
        for slot in snapshot['lockers']:
            prefix = slot['id'].lower() + '_'
            values.update({prefix + 'online': True, prefix + 'node_id': 2,
                prefix + 'door': slot['door'], prefix + 'door_state': slot['door'],
                prefix + 'state': slot['state'], prefix + 'business_state': slot['state']})
        return values
