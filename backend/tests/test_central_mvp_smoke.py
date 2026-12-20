"""Two focused API/Serial smokes, with synthetic historical STORED parcels only."""
import base64
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from backend import kiosk_pickup, security, totp, totp_enrollment
from backend.state import BusinessError
from gateway.central_bridge import CentralBridge
from .test_kiosk_totp import credential, SECRET


@pytest.fixture
def live(system, monkeypatch):
    db, client, tokens = system
    clock = [1800000005]
    monkeypatch.setattr(kiosk_pickup, 'now_seconds', lambda: clock[0])
    monkeypatch.setenv(security.KEY_ENV, base64.b64encode(bytes(range(32))).decode())
    monkeypatch.setenv(security.KEY_ID_ENV, 'smoke-aes')
    monkeypatch.setenv(totp_enrollment.FINGERPRINT_KEY_ENV, base64.b64encode(bytes(reversed(range(32)))).decode())
    monkeypatch.setenv(totp_enrollment.FINGERPRINT_KEY_ID_ENV, 'smoke-mac')
    with db.write() as conn:
        conn.execute('UPDATE auth_sessions SET expires_at=9999999999')
    ctx = SimpleNamespace(db=db, client=client, tokens=tokens, clock=clock)
    credential(ctx)
    ctx.parcels = [str(uuid4()), str(uuid4())]
    with db.write() as conn:
        resident = conn.execute("SELECT resident_id FROM accounts WHERE username='alice'").fetchone()[0]
        for parcel, locker in zip(ctx.parcels, ['L01', 'L02']):
            conn.execute("INSERT INTO parcels VALUES (?,?,?,'STORED',?)", (parcel, resident, 'S', clock[0]-100))
            conn.execute("INSERT INTO transactions(id,parcel_id,locker_id,kind,status,active,created_at) VALUES (?,?,?,'DEPOSIT','COMPLETED',0,?)", (str(uuid4()), parcel, locker, clock[0]-90))
        conn.execute("UPDATE lockers SET online=0,state='OCCUPIED'")
    return ctx


def post(ctx, path, body, user='alice'):
    return ctx.client.post('https://testserver/api/v1' + path, json=body,
                           headers={'Authorization': 'Bearer ' + ctx.tokens[user], 'X-Request-ID': str(uuid4())})


def verify(ctx):
    return post(ctx, '/kiosk/totp/verify', {'room_code': '001', 'totp': totp.generate_totp(SECRET, ctx.clock[0])}, 'kiosk')


def test_selected_intent_api_offline_and_expiry(live):
    a = live
    a.db.initialize()  # v3 migration is repeatable.
    assert verify(a).json()['detail'] == 'pickup_intent_required'
    assert post(a, '/me/totp/pickup-intent', {'parcel_id': a.parcels[1]}, 'bob').status_code >= 400
    selected = post(a, '/me/totp/pickup-intent', {'parcel_id': a.parcels[1]})
    assert selected.status_code == 200 and selected.json()['parcel_id'] == a.parcels[1]
    assert selected.headers['cache-control'] == 'no-store'
    assert post(a, '/me/totp/pickup-intent', {'parcel_id': a.parcels[0]}).json()['detail'] == 'pickup_selection_locked'
    grant = verify(a)
    assert grant.status_code == 201, grant.text
    grant = grant.json()
    assert grant['selected_parcel_id'] == a.parcels[1]
    assert [p['parcel_id'] for p in grant['parcels']] == [a.parcels[1]]
    proof = {k: grant[k] for k in ('authorization_id', 'authorization_token')}
    wrong = post(a, '/kiosk/pickups', proof | {'parcel_id': a.parcels[0]}, 'kiosk')
    assert wrong.status_code == 403 and wrong.json()['detail'] == 'selected_parcel_mismatch'
    assert verify(a).json()['detail'] == 'totp_replayed'
    a.clock[0] += 30
    assert post(a, '/me/totp/pickup-intent', {'parcel_id': a.parcels[0]}).status_code == 200
    with a.db.read() as conn:
        assert conn.execute('SELECT state FROM pickup_authorizations WHERE id=?', (grant['authorization_id'],)).fetchone()[0] == 'REVOKED'
    a.clock[0] += 121
    assert verify(a).json()['detail'] == 'pickup_intent_required'
    with a.db.read() as conn:
        assert conn.execute("SELECT count(*) FROM transactions WHERE kind='PICKUP'").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM parcels WHERE status='STORED'").fetchone()[0] == 2
        assert conn.execute('SELECT count(*) FROM commands').fetchone()[0] == 0


def test_central_serial_real_backend_waiting_no_device_success(live, monkeypatch):
    a = live; sent = []; mono = [0.0]
    bridge = CentralBridge(a.db, a.tokens['kiosk'], sent.append, monotonic=lambda: mono[0])
    seq = [0]
    def frame(kind, payload, request=None, **extra):
        seq[0] += 1
        msg = dict(protocol_version=1, message_type=kind, source_node_id=1, target_node_id=0,
                   request_id=request or str(uuid4()), transaction_id='', locker_id='',
                   boot_id='central0001', sequence=seq[0], payload=payload)
        msg.update(extra)
        bridge.receive((json.dumps(msg) + '\n').encode())
    frame('HELLO', {})
    assert sent[-1]['message_type'] == 'HELLO_ACK' and sent[-1]['payload']['ready']
    mono[0] = 1; bridge.tick()
    assert sent[-1]['message_type'] == 'HEARTBEAT'
    frame('REQUEST', {'operation': 'DEPOSIT', 'room_code': '001', 'recipient_phone': '0000000001', 'parcel_size': 'S'})
    assert sent[-1]['payload']['status'] == 'WAITING_DEVICE'
    frame('REQUEST', {'operation': 'DEPOSIT', 'room_code': '001', 'recipient_phone': '9999999999', 'parcel_size': 'S'})
    assert sent[-1]['payload']['code'] == 'RECIPIENT_NOT_FOUND'
    frame('REQUEST', {'operation': 'DEPOSIT', 'room_code': '001', 'recipient_phone': '0000000001', 'parcel_size': 'L'})
    assert sent[-1]['payload']['code'] == 'INVALID_INPUT'
    frame('REQUEST', {'operation': 'PICKUP_VERIFY', 'room_code': '001', 'pickup_code': totp.generate_totp(SECRET, a.clock[0])})
    assert sent[-1]['payload']['code'] == 'PICKUP_INTENT_REQUIRED'
    assert post(a, '/me/totp/pickup-intent', {'parcel_id': a.parcels[1]}).status_code == 200
    request = 'central0001-42'
    frame('REQUEST', {'operation': 'PICKUP_VERIFY', 'room_code': '001', 'pickup_code': totp.generate_totp(SECRET, a.clock[0])}, request)
    assert sent[-1]['request_id'] == request
    assert sent[-1]['payload']['status'] == 'WAITING_DEVICE' and sent[-1]['payload']['app_selected']
    assert sent[-1]['payload']['parcel_id'] == a.parcels[1] and sent[-1]['locker_id'] == 'L02'
    with monkeypatch.context() as missing_key:
        missing_key.delenv(totp_enrollment.FINGERPRINT_KEY_ENV)
        frame('REQUEST', {'operation': 'PICKUP_VERIFY', 'room_code': '001', 'pickup_code': '000000'})
        assert sent[-1]['payload']['code'] == 'BACKEND_UNAVAILABLE'
    count = len(sent)
    frame('REQUEST', {}, boot_id='stale')
    frame('REQUEST', {}, source_node_id=2)
    bridge.receive(b'{"protocol_version":1,"protocol_version":1}\n')
    assert len(sent) == count
    assert all(m['message_type'] != 'COMMAND' and m['payload'].get('status') != 'COMPLETED' for m in sent)
    with a.db.read() as conn:
        assert conn.execute('SELECT count(*) FROM commands').fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM transactions WHERE kind='PICKUP'").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM parcels WHERE status='STORED'").fetchone()[0] == 2
    mono[0] = 7
    with pytest.raises(BusinessError, match='central_offline'):
        bridge.tick()
    bridge.close()


def test_deposit_response_survives_hwcdc_256_byte_rx(live, caplog):
    """Model HWCDC's silent ISR tail drop while the display occupies the loop."""
    import logging
    from gateway.app import write_serial_frame, USB_TX_GAP_SECONDS

    class HwCdc:
        def __init__(self):
            self.fifo = bytearray()
            self.line = bytearray()
            self.frames = []
            self.dropped = 0
            self.gaps = []

        def write(self, chunk):
            room = 256 - len(self.fifo)
            self.fifo.extend(chunk[:room])
            self.dropped += max(0, len(chunk) - room)
            return len(chunk)  # Host write success is not an ESP32 RX acknowledgement.

        def drain(self):
            self.line.extend(self.fifo)
            self.fifo.clear()
            while b'\n' in self.line:
                line, _, rest = self.line.partition(b'\n')
                self.line = bytearray(rest)
                self.frames.append(json.loads(line))

        def pause(self, duration):
            self.gaps.append(duration)
            self.drain()

    caplog.set_level(logging.INFO, logger='gateway')
    usb = HwCdc()
    bridge = CentralBridge(live.db, live.tokens['kiosk'],
                           lambda msg: write_serial_frame(usb, msg, pause=usb.pause))
    def receive(kind, payload, sequence, request):
        msg = dict(protocol_version=1, message_type=kind, source_node_id=1, target_node_id=0,
                   request_id=request, transaction_id='', locker_id='', boot_id='1234567890abcdef',
                   sequence=sequence, payload=payload)
        bridge.receive((json.dumps(msg) + '\n').encode())
        usb.drain()

    receive('HELLO', {}, 1, 'hello1')
    for sequence, phone, expected in [(2, '0000000001', 'WAITING_DEVICE'),
                                       (3, '9999999999', 'REJECTED')]:
        request = '1234567890abcdef-' + str(sequence + 1000)
        receive('REQUEST', {'operation': 'DEPOSIT', 'room_code': '001',
                            'recipient_phone': phone, 'parcel_size': 'S'}, sequence, request)
        response = usb.frames[-1]
        assert response['request_id'] == request and response['payload']['status'] == expected
        burst = (json.dumps(response, separators=(',', ':')) + '\n').encode()
        assert len(burst) > 256
        old = HwCdc(); old.write(burst); old.drain()
        assert old.dropped > 0 and old.frames == []  # Reproduce the pre-fix loss.
    assert usb.dropped == 0
    assert usb.gaps and all(gap == USB_TX_GAP_SECONDS for gap in usb.gaps)
    assert 'Serial RX kind=REQUEST' in caplog.text and 'Serial TX kind=RESPONSE' in caplog.text
    assert 'status=WAITING_DEVICE code=DEVICE_OFFLINE' in caplog.text
    assert '0000000001' not in caplog.text and '9999999999' not in caplog.text
    assert live.tokens['kiosk'] not in caplog.text
    assert bridge.sequence > 0
