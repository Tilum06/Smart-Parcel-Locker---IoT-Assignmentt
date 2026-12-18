"""PC Gateway + actual SQLite/services, simulated serial/Central/Locker Node only."""
import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from backend import totp
from backend.state import BusinessError
from gateway.bridge import LINK_TIMEOUT, MAX_LINE_BYTES, SerialBridge
from gateway.app import serve
from .test_kiosk_totp import SECRET, api, store  # Reuse existing real backend fixture.


@pytest.fixture
def wire(api, monkeypatch):
    items = [store(api), store(api)]
    clock = SimpleNamespace(wall=1900000000.0, mono=100.0)
    monkeypatch.setattr('time.time', lambda: clock.wall)
    boot = str(uuid4())
    with api.db.write() as conn:
        # Synthetic node identity in this isolated DB; no real devices are touched.
        conn.execute('UPDATE lockers SET boot_id=?,last_sequence=100,last_observed_at=0', (boot,))
    messages = []
    bridge = SerialBridge(api.db, api.tokens['kiosk'], messages.append,
                          clock=lambda: clock.wall, monotonic=lambda: clock.mono)
    result = SimpleNamespace(api=api, bridge=bridge, clock=clock, messages=messages,
                             boot=boot, sequence=100, items=items)

    def receive(kind, **data):
        bridge.receive((json.dumps({'kind': kind, 'link_id': bridge.link_id} | data) + '\n').encode())
        return messages[-1]

    def advance(seconds=0.1):
        clock.wall = round(clock.wall + seconds, 3)
        clock.mono = round(clock.mono + seconds, 3)

    def event(kind, command=None, door='CLOSED', **extra):
        advance()
        result.sequence += 1
        command = command or result.command
        response = receive('device_event', event_kind=kind, node_id=2, boot_id=boot,
                       event_id=str(uuid4()), transaction_id=command['transaction_id'],
                       command_id=command['command_id'], locker_id=command['locker_id'],
                       sequence=result.sequence, uptime_ms=1000 + round((clock.mono - 100) * 1000),
                       door=door, **extra)
        assert response.get('ok') is True, response
        return response

    result.receive, result.advance, result.event = receive, advance, event
    receive('ready', node_id=2, boot_id=boot, uptime_ms=1000, sequence=100,
            doors={'L01': 'CLOSED', 'L02': 'CLOSED'})
    return result


def verify(wire, **overrides):
    return wire.receive('verify', request_id=str(uuid4()),
                        **({'room_code': '001', 'totp': totp.generate_totp(SECRET, wire.api.clock[0])} | overrides))


def select(wire, locker='L02'):
    result = verify(wire)
    assert result['status'] == 201
    grant = result['body']
    wire.flow = grant['flow_id']
    selected = next(p for p in grant['parcels'] if p['locker_id'] == locker)
    result = wire.receive('select', request_id=str(uuid4()), flow_id=wire.flow, parcel_id=selected['parcel_id'])
    assert result['status'] == 200
    wire.item = result['body']
    wire.bridge.tick()
    wire.command = wire.messages[-1]
    assert wire.command['kind'] == 'command' and wire.command['action'] == 'UNLOCK'
    return wire.command


def status(wire):
    return wire.receive('status', request_id=str(uuid4()), flow_id=wire.flow)['body']


def test_serial_end_to_end_two_lockers_one_parcel_and_real_evidence(wire):
    command = select(wire)
    assert command['locker_id'] == 'L02' and command['deadline_uptime_ms'] == 3000
    # Lost ACK/duplicate tick never repeats the servo command.
    count = len(wire.messages)
    wire.bridge.tick()
    assert len(wire.messages) == count
    result = wire.receive('confirm', request_id=str(uuid4()), flow_id=wire.flow)
    assert result['body']['completed'] is False
    wire.event('ACK')
    assert not status(wire)['completed']
    wire.event('UNLOCK_APPLIED')
    wire.event('DOOR_OPEN', door='OPEN')
    wire.event('DOOR_CLOSED')
    assert not status(wire)['completed']
    wire.bridge.tick()
    lock = wire.messages[-1]
    assert lock['kind'] == 'command' and lock['action'] == 'LOCK'
    wire.event('LOCK_APPLIED', command=lock)
    assert status(wire)['completed'] is True
    with wire.api.db.read() as conn:
        assert conn.execute("SELECT count(*) FROM parcels WHERE status='STORED'").fetchone()[0] == 1
        assert conn.execute("SELECT state FROM lockers WHERE id='L02'").fetchone()[0] == 'AVAILABLE'
    serialized = json.dumps(wire.messages)
    for sensitive in (SECRET, wire.api.tokens['kiosk'], wire.bridge.grant['authorization_token']):
        assert sensitive not in serialized


@pytest.mark.parametrize('locker', ['L01', 'L02'])
def test_each_locker_selection(wire, locker):
    assert select(wire, locker)['locker_id'] == locker


@pytest.mark.parametrize('offset', [-30, 30])
def test_previous_next_step_not_accepted(wire, offset):
    result = verify(wire, totp=totp.generate_totp(SECRET, wire.api.clock[0] + offset))
    assert result['status'] == 403
    assert result['body']['detail'] == 'totp_verification_failed'


def test_invalid_replayed_code_and_persistent_rate_limit(wire):
    first = verify(wire)
    assert first['status'] == 201
    assert verify(wire)['body']['detail'] == 'totp_replayed'
    for _ in range(4):
        assert verify(wire, totp='invalid')['status'] == 422
    # Malformed fields do not reach business verification. Wrong six-digit values do.
    wrong = '000000' if totp.generate_totp(SECRET, wire.api.clock[0]) != '000000' else '000001'
    for _ in range(4):
        assert verify(wire, totp=wrong)['status'] == 403
    assert verify(wire, totp=wrong)['status'] == 429


def test_same_verify_request_is_safe_retry(wire):
    request_id = str(uuid4())
    body = {'request_id': request_id, 'room_code': '001', 'totp': totp.generate_totp(SECRET, wire.api.clock[0])}
    first = wire.receive('verify', **body)
    assert wire.receive('verify', **body) == first


def test_selection_expired_and_foreign_parcel_rejected(wire):
    grant = verify(wire)['body']
    assert wire.receive('select', request_id=str(uuid4()), flow_id=grant['flow_id'],
                        parcel_id=str(uuid4()))['body']['detail'] == 'parcel_not_eligible'
    wire.api.clock[0] += 60
    result = wire.receive('select', request_id=str(uuid4()), flow_id=grant['flow_id'],
                          parcel_id=grant['parcels'][0]['parcel_id'])
    assert result['status'] == 410


def test_select_and_confirm_retries_do_not_duplicate_command(wire):
    grant = verify(wire)['body']
    data = {'request_id': str(uuid4()), 'flow_id': grant['flow_id'], 'parcel_id': grant['parcels'][0]['parcel_id']}
    first = wire.receive('select', **data)
    assert wire.receive('select', **data) == first
    data = {'request_id': str(uuid4()), 'flow_id': grant['flow_id']}
    first = wire.receive('confirm', **data)
    assert wire.receive('confirm', **data) == first
    with wire.api.db.read() as conn:
        assert conn.execute("SELECT count(*) FROM commands WHERE action='UNLOCK' AND status='PENDING'").fetchone()[0] == 1


def test_disconnect_fails_safe_and_reconnect_never_replays_unlock(wire):
    select(wire)
    wire.bridge.close()
    messages = []
    bridge = SerialBridge(wire.api.db, wire.api.tokens['kiosk'], messages.append,
                          clock=lambda: wire.clock.wall, monotonic=lambda: wire.clock.mono)
    bridge.receive((json.dumps({'kind': 'ready', 'link_id': bridge.link_id, 'node_id': 2,
                               'boot_id': wire.boot, 'uptime_ms': 1000, 'sequence': 101,
                               'doors': {'L01': 'CLOSED', 'L02': 'CLOSED'}}) + '\n').encode())
    bridge.tick()
    assert not any(msg['kind'] == 'command' for msg in messages)
    with wire.api.db.read() as conn:
        assert conn.execute('SELECT status FROM parcels WHERE id=?', (wire.item['parcel_id'],)).fetchone()[0] == 'EXCEPTION'
        assert conn.execute('SELECT online FROM lockers WHERE id=?', (wire.item['locker_id'],)).fetchone()[0] == 0


def test_missing_heartbeat_and_missing_command_result_timeout(wire):
    select(wire)
    wire.advance(LINK_TIMEOUT + 0.1)
    with pytest.raises(BusinessError) as exc:
        wire.bridge.tick()
    assert exc.value.code == 'device_offline'


def test_ack_without_actuation_times_out_even_with_heartbeat(wire):
    select(wire)
    wire.event('ACK')
    wire.advance(5)
    wire.receive('node_status', node_id=2, boot_id=wire.boot, uptime_ms=6100, sequence=101,
                 doors={'L01': 'CLOSED', 'L02': 'CLOSED'})
    with pytest.raises(BusinessError) as exc:
        wire.bridge.tick()
    assert exc.value.code == 'command_expired'


def test_old_link_and_stale_event_cannot_supply_evidence(wire):
    select(wire)
    result = wire.receive('device_event', link_id=str(uuid4()))
    assert result['status'] == 422
    wire.advance(5.1)
    wire.receive('node_status', node_id=2, boot_id=wire.boot, uptime_ms=6100, sequence=100,
                 doors={'L01': 'CLOSED', 'L02': 'CLOSED'})
    result = wire.receive('device_event', node_id=2, boot_id=wire.boot, event_id=str(uuid4()),
                          transaction_id=wire.item['transaction_id'], locker_id='L02', sequence=101,
                          event_kind='UNLOCK_APPLIED', command_id=wire.command['command_id'],
                          uptime_ms=1000, door='CLOSED')
    assert result['detail'] == 'stale_device_event'


def test_lock_not_sent_when_latest_status_reports_open(wire):
    select(wire)
    wire.receive('confirm', request_id=str(uuid4()), flow_id=wire.flow)
    wire.event('UNLOCK_APPLIED')
    wire.event('DOOR_OPEN', door='OPEN')
    wire.event('DOOR_CLOSED')
    wire.receive('node_status', node_id=2, boot_id=wire.boot, uptime_ms=1300, sequence=103,
                 doors={'L01': 'CLOSED', 'L02': 'OPEN'})
    count = len(wire.messages)
    wire.bridge.tick()
    assert len(wire.messages) == count
    assert status(wire)['completed'] is False


def test_node_boot_change_stops_pickup(wire):
    select(wire)
    result = wire.receive('node_status', node_id=2, boot_id=str(uuid4()), uptime_ms=0, sequence=0,
                          doors={'L01': 'CLOSED', 'L02': 'CLOSED'})
    assert result['detail'] == 'node_restart_or_clock_reset'
    with wire.api.db.read() as conn:
        assert conn.execute('SELECT status FROM transactions WHERE id=?', (wire.item['transaction_id'],)).fetchone()[0] == 'EXCEPTION'


@pytest.mark.parametrize('payload', [b'not-json\n', b'{}', b'[]\n', b'\xff\n', b'x' * (MAX_LINE_BYTES + 1) + b'\n'])
def test_invalid_frames_are_redacted(wire, payload):
    wire.bridge.receive(payload)
    assert wire.messages[-1] == {'kind': 'error', 'request_id': None, 'status': 422, 'detail': 'invalid_serial_message'}


def test_wrong_role_and_expired_session_rejected(wire):
    with pytest.raises(BusinessError):
        SerialBridge(wire.api.db, wire.api.tokens['alice'], Mock())
    with wire.api.db.write() as conn:
        conn.execute('UPDATE auth_sessions SET expires_at=0')
    assert verify(wire)['status'] == 401


def test_missing_encryption_key_fails_closed(wire, monkeypatch):
    monkeypatch.delenv('LOCKER_TOTP_ENCRYPTION_KEY')
    assert verify(wire)['detail'] == 'totp_service_unavailable'


def test_worker_handles_fragmented_serial_reads_and_no_automatic_commands(wire):
    import threading
    stop = threading.Event()
    frames = []

    class FakeSerial:
        def __init__(self, **kwargs):
            assert kwargs == {'port': None, 'baudrate': 115200, 'timeout': 0.05, 'write_timeout': 0.5}
            self.chunks = []

        def open(self):
            assert self.port == 'SIMULATED' and not self.dtr and not self.rts

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def reset_input_buffer(self):
            pass

        def write(self, frame):
            data = json.loads(frame)
            frames.append(data)
            if data['kind'] == 'hello':
                ready = (json.dumps({'kind': 'ready', 'link_id': data['link_id'], 'node_id': 2,
                                     'boot_id': wire.boot, 'sequence': 100, 'uptime_ms': 1000,
                                     'doors': {'L01': 'CLOSED', 'L02': 'CLOSED'}}) + '\n').encode()
                self.chunks = [ready[:20], ready[20:]]
            return len(frame)

        def read(self, size):
            if self.chunks:
                return self.chunks.pop(0)
            stop.set()
            return b''

    serve(wire.api.db, 'SIMULATED', wire.api.tokens['kiosk'], stop, serial_factory=FakeSerial)
    assert any(frame['kind'] == 'ready_result' for frame in frames)
    assert not any(frame['kind'] == 'command' for frame in frames)


def test_failed_new_login_clears_previous_unused_flow(wire):
    grant = verify(wire)['body']
    assert verify(wire, totp='invalid')['status'] == 422
    result = wire.receive('select', request_id=str(uuid4()), flow_id=grant['flow_id'],
                          parcel_id=grant['parcels'][0]['parcel_id'])
    assert result['status'] == 403


def test_stale_heartbeat_cannot_keep_locker_online(wire):
    wire.advance(5.1)
    result = wire.receive('node_status', node_id=2, boot_id=wire.boot, uptime_ms=1000, sequence=100,
                          doors={'L01': 'CLOSED', 'L02': 'CLOSED'})
    assert result['detail'] == 'stale_node_status'
    with pytest.raises(BusinessError):
        wire.bridge.tick()
    with wire.api.db.read() as conn:
        assert conn.execute('SELECT sum(online) FROM lockers').fetchone()[0] == 0


def test_future_event_and_contradictory_door_rejected(wire):
    select(wire)
    body = {'node_id': 2, 'boot_id': wire.boot, 'event_id': str(uuid4()),
            'transaction_id': wire.item['transaction_id'], 'locker_id': 'L02', 'sequence': 101,
            'command_id': wire.command['command_id'], 'uptime_ms': 1001, 'door': 'CLOSED'}
    assert wire.receive('device_event', event_kind='UNLOCK_APPLIED', **body)['detail'] == 'stale_device_event'
    assert wire.receive('device_event', event_kind='DOOR_OPEN', **body)['status'] == 422


def test_ready_with_new_boot_never_reconciles_stored_lockers_automatically(wire):
    wire.bridge.close()
    messages = []
    bridge = SerialBridge(wire.api.db, wire.api.tokens['kiosk'], messages.append)
    bridge.receive((json.dumps({'kind': 'ready', 'link_id': bridge.link_id, 'node_id': 2,
                               'boot_id': str(uuid4()), 'uptime_ms': 1000, 'sequence': 0,
                               'doors': {'L01': 'CLOSED', 'L02': 'CLOSED'}}) + '\n').encode())
    with wire.api.db.read() as conn:
        assert conn.execute('SELECT sum(online) FROM lockers').fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM parcels WHERE status='STORED'").fetchone()[0] == 2


def test_integer_otp_and_direct_unlock_message_forbidden(wire):
    assert verify(wire, totp=123456)['status'] == 422
    result = wire.receive('UNLOCK', request_id=str(uuid4()), locker_id='L01')
    assert result['status'] == 422
    assert not any(message['kind'] == 'command' for message in wire.messages)


def test_pyserial_loopback_framing():
    serial = pytest.importorskip('serial')  # USB transport is an optional dependency.
    with serial.serial_for_url('loop://', baudrate=115200, timeout=0.2, write_timeout=0.2) as wire:
        frame = b'{"kind":"hello","version":1}\n'
        assert wire.write(frame[:9]) == 9
        assert wire.write(frame[9:]) == len(frame) - 9
        assert wire.read_until(b'\n', MAX_LINE_BYTES) == frame


def test_hardware_app_requires_explicit_configuration(monkeypatch):
    from gateway.app import create_app
    monkeypatch.delenv('LOCKER_SERIAL_PORT', raising=False)
    monkeypatch.delenv('LOCKER_GATEWAY_KIOSK_TOKEN', raising=False)
    with pytest.raises(RuntimeError, match='Configure LOCKER_SERIAL_PORT'):
        create_app()


def test_hardware_app_keeps_https_and_stops_worker(wire, monkeypatch):
    pytest.importorskip('serial')
    from fastapi.testclient import TestClient
    from gateway.app import create_app
    import threading
    entered, exited = threading.Event(), threading.Event()

    def worker(db, port, bearer, stop):
        assert db is wire.api.db and port == 'SIMULATED' and bearer == wire.api.tokens['kiosk']
        entered.set()
        stop.wait(2)
        exited.set()

    monkeypatch.setenv('LOCKER_SERIAL_PORT', 'SIMULATED')
    monkeypatch.setenv('LOCKER_GATEWAY_KIOSK_TOKEN', wire.api.tokens['kiosk'])
    monkeypatch.setattr('gateway.app.serve', worker)
    with TestClient(create_app(wire.api.db)) as client:
        assert entered.wait(1)
        assert client.post('/api/v1/kiosk/totp/verify', json={'room_code': '001', 'totp': '000000'}).status_code == 426
    assert exited.is_set()
