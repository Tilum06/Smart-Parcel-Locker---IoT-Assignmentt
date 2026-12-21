"""T08 integration with fake Serial/MQTT endpoints; no hardware success claims."""
import json
from types import SimpleNamespace
import pytest
from gateway.engine import Gateway, RPC_REQUEST, RPC_RESPONSE, TELEMETRY
from gateway.protocol import Lines, decode, encode
from gateway.runtime import Config, Runtime
from backend.services import allocate, confirm
from backend.schemas import DepositInput


def packet(kind='STATUS', source=2, sequence=1, boot='node-boot', locker='L01',
           request='poll-1', transaction='', **payload):
    return dict(protocol_version=1, message_type=kind, source_node_id=source,
                target_node_id=0, request_id=request, transaction_id=transaction,
                locker_id=locker, boot_id=boot, sequence=sequence, payload=payload)


@pytest.fixture
def bridge(system):
    db, client, tokens = system
    output, cloud = [], []
    now = [100.0]
    with db.read() as conn:
        kiosk = conn.execute("SELECT id FROM accounts WHERE username='kiosk'").fetchone()[0]
    engine = Gateway(db, lambda line: output.append(decode(line.rstrip(b'\n'))),
                     lambda topic, payload: cloud.append((topic, payload)), kiosk,
                     clock=lambda: now[0])
    engine.receive(packet('HELLO', source=1, boot='central-boot', locker='',
                          candidate_contract='central-v1'))
    for seq, locker in enumerate(('L01', 'L02'), 1):
        engine.receive(packet(sequence=seq, locker=locker, door='CLOSED', central_boot_id='central-boot'))
    return engine, db, output, cloud, now


def deposit(engine):
    engine.receive(packet('REQUEST', source=1, sequence=2, boot='central-boot', locker='',
                          request='deposit-1', operation='DEPOSIT', room_code='001',
                          recipient_phone='0000000001', parcel_size='S'))


def test_manual_reconcile_clears_cancelled_kiosk_session_without_replaying_command(bridge):
    from backend.reconcile import reconcile_empty_lockers
    engine, db, output, cloud, now = bridge
    deposit(engine)
    now[0] += 3.1
    engine.tick()
    assert engine.sessions
    with db.read() as conn:
        actor = conn.execute("SELECT id FROM accounts WHERE role='ADMIN'").fetchone()[0]
    # A fresh hardware status restores liveness, not business availability.
    engine.receive(packet(sequence=3, door='CLOSED', central_boot_id='central-boot'))
    reconcile_empty_lockers(db, actor, ['L01'], confirmed_empty_closed=True)
    engine.tick()
    assert not engine.sessions
    assert len([m for m in output if m['message_type'] == 'COMMAND' and m['payload'].get('action') == 'UNLOCK']) == 1


def evidence(engine, command, seq, kind, **payload):
    engine.receive(packet(kind, sequence=seq, request=command['request_id'],
                          transaction=command['transaction_id'], locker=command['locker_id'],
                          central_boot_id='central-boot', **payload))


def test_serial_framing_rejects_noise_duplicates_overflow_and_partial():
    wire = encode(packet(door='CLOSED'))
    lines = Lines()
    assert lines.feed(b'boot log\n' + b'x' * 900 + b'\n' + wire[:15], 1) == []
    assert lines.feed(wire[15:], 1.1) == [decode(wire)]
    assert lines.feed(wire[:15], 2) == []
    assert lines.feed(wire[15:] + wire, 2.6) == [decode(wire)]
    duplicate = wire.replace(b'"sequence":1', b'"sequence":1,"sequence":2')
    assert lines.feed(duplicate + b'\xff\n' + wire, 3) == [decode(wire)]


@pytest.mark.parametrize('change', [{'sequence': True}, {'source_node_id': True},
                                  {'protocol_version': True}, {'payload': {'door': []}},
                                  {'request_id': 'bad/id'}, {'boot_id': 'x' * 17}])
def test_codec_rejects_invalid_fields(change):
    m = packet()
    m.update(change)
    with pytest.raises(ValueError):
        decode(json.dumps(m).encode())


def test_telemetry_is_allowlisted_and_identifies_both_lockers(bridge):
    engine, _, output, cloud, _ = bridge
    assert output[0]['message_type'] == 'HELLO_ACK'
    engine.telemetry()
    topic, values = cloud[-1]
    assert topic == TELEMETRY
    assert values['l01_online'] and values['l02_online']
    assert values['l01_door'] == 'CLOSED' and values['l02_node_id'] == 2
    assert values['node2_online'] is True and values['node_online'] is True
    assert values['l01_door_state'] == values['l01_door']
    assert values['l02_business_state'] == values['l02_state']
    deposit(engine)
    engine.telemetry()
    body = json.dumps(cloud)
    for sensitive in ('0000000001', 'room_code', 'recipient_phone', 'pickup_code', 'token'):
        assert sensitive not in body


def test_rpc_routes_to_device_and_waits_for_correlated_result(bridge):
    engine, _, output, cloud, _ = bridge
    engine.rpc('42', b'{"method":"getStatus","params":{"locker_id":"L02"}}')
    command = output[-1]
    assert command['payload'] == {'action': 'GET_STATUS', 'node_boot_id': 'node-boot'}
    assert command['locker_id'] == 'L02' and command['target_node_id'] == 1
    assert not any(t == RPC_RESPONSE + '42' for t, _ in cloud)
    engine.receive(packet(sequence=3, locker='L02', request='unrelated', door='CLOSED', central_boot_id='central-boot'))
    assert not any(t == RPC_RESPONSE + '42' for t, _ in cloud)
    engine.receive(packet(sequence=4, locker='L02', request=command['request_id'], door='OPEN', central_boot_id='central-boot'))
    response = next(p for t, p in cloud if t == RPC_RESPONSE + '42')
    assert response == {'ok': True, 'locker_id': 'L02', 'door': 'OPEN', 'node_id': 2, 'source': 'device'}
    count = len(output)
    engine.rpc('42', b'{"method":"getStatus","params":{"locker_id":"L02"}}')
    assert len(output) == count  # QoS duplicate cannot cause a second device command


def test_rpc_timeout_and_rejected_arbitrary_unlock(bridge):
    engine, _, output, cloud, now = bridge
    count = len(output)
    engine.rpc('1', b'{"method":"unlock","params":{"locker_id":"L01"}}')
    assert len(output) == count and cloud[-1][1]['ok'] is False
    engine.rpc('2', b'{"method":"getStatus","params":{"locker_id":"L01"}}')
    now[0] += 3.1
    engine.tick()
    assert any(t == RPC_RESPONSE + '2' and p.get('error') == 'device_timeout' for t, p in cloud)


def test_deposit_ack_does_not_complete_and_door_cycle_locks(bridge):
    engine, db, output, _, _ = bridge
    deposit(engine)
    assert output[-2]['payload'] == {'status': 'ALLOCATED'}
    unlock = output[-1]
    assert unlock['payload']['action'] == 'UNLOCK'
    tx_id = unlock['transaction_id']
    evidence(engine, unlock, 3, 'ACK', action='UNLOCK', status='RECEIVED')
    with db.read() as conn:
        assert conn.execute('SELECT state FROM lockers WHERE id="L01"').fetchone()[0] == 'RESERVED'
        assert conn.execute('SELECT status FROM commands WHERE id=?', (unlock['request_id'],)).fetchone()[0] == 'PENDING'
    evidence(engine, unlock, 4, 'COMMAND_RESULT', action='UNLOCK', result='UNLOCK_APPLIED')
    evidence(engine, unlock, 5, 'DOOR_EVENT', door='OPEN')
    evidence(engine, unlock, 6, 'DOOR_EVENT', door='CLOSED')
    engine.receive(packet('REQUEST', source=1, sequence=3, boot='central-boot', locker='L01',
                          transaction=tx_id, request='confirm-1', operation='DEPOSIT_CONFIRM'))
    lock = output[-1]
    assert lock['message_type'] == 'COMMAND' and lock['payload']['action'] == 'LOCK'
    evidence(engine, lock, 7, 'COMMAND_RESULT', action='LOCK', result='LOCK_APPLIED', door='CLOSED')
    assert output[-1]['payload']['status'] == 'COMPLETED'
    with db.read() as conn:
        assert conn.execute('SELECT state FROM lockers WHERE id="L01"').fetchone()[0] == 'OCCUPIED'
        assert conn.execute('SELECT status FROM transactions WHERE id=?', (tx_id,)).fetchone()[0] == 'COMPLETED'


def test_rpc_dispatch_requires_existing_backend_intent_and_current_session(bridge):
    engine, db, output, cloud, _ = bridge
    deposit(engine)
    unlock = output[-1]
    evidence(engine, unlock, 3, 'COMMAND_RESULT', action='UNLOCK', result='UNLOCK_APPLIED')
    evidence(engine, unlock, 4, 'DOOR_EVENT', door='OPEN')
    evidence(engine, unlock, 5, 'DOOR_EVENT', door='CLOSED')
    with db.write() as conn:
        tx = conn.execute('SELECT * FROM transactions WHERE id=?', (unlock['transaction_id'],)).fetchone()
        confirm(conn, tx['parcel_id'], 'DEPOSIT', {'role': 'KIOSK'})
        command_id = conn.execute("SELECT id FROM commands WHERE action='LOCK'").fetchone()[0]
    engine.rpc('10', json.dumps({'method': 'dispatchCommand', 'params': {'command_id': command_id}}).encode())
    assert output[-1]['request_id'] == command_id
    assert cloud[-1] == (RPC_RESPONSE + '10', {'ok': True, 'status': 'DISPATCHED', 'applied': False})
    engine.rpc('11', json.dumps({'method': 'dispatchCommand', 'params': {'command_id': command_id}}).encode())
    assert cloud[-1][1]['status'] == 'REJECTED'


def test_startup_durable_fence_and_no_context_prevent_replay(bridge):
    engine, db, output, _, _ = bridge
    with db.write() as conn:
        result = allocate(conn, DepositInput(room_code='001', recipient_phone='0000000001', parcel_size='S'))
    # REST allocation does not establish a current kiosk authorization context.
    count = len(output)
    engine.dispatch()
    assert len(output) == count
    restarted = Gateway(db, lambda line: output.append(decode(line)), lambda *args: None)
    with db.read() as conn:
        assert conn.execute('SELECT outcome FROM gateway_attempts').fetchone()[0] == 'STARTUP_BLOCKED'
    restarted.receive(packet('HELLO', source=1, boot='central-boot', locker='', candidate_contract='central-v1'))
    restarted.dispatch()
    assert not any(m['message_type'] == 'COMMAND' for m in output[count:])
    with db.read() as conn:
        assert conn.execute('SELECT status FROM transactions WHERE id=?', (result['transaction_id'],)).fetchone()[0] == 'EXCEPTION'


def test_disconnect_reboot_and_timeout_keep_reservation(bridge):
    engine, db, output, _, now = bridge
    deposit(engine)
    command = output[-1]
    now[0] += 3.1
    engine.tick()  # ACK/result timeout
    with db.read() as conn:
        assert conn.execute('SELECT state FROM lockers WHERE id="L01"').fetchone()[0] == 'UNKNOWN'
        assert conn.execute('SELECT active FROM transactions').fetchone()[0] == 1
    count = len([m for m in output if m['message_type'] == 'COMMAND'])
    engine.receive(packet('HELLO', source=1, boot='new-central', locker='', candidate_contract='central-v1'))
    engine.tick()
    assert len([m for m in output if m['message_type'] == 'COMMAND']) == count


def test_node_reboot_invalidates_active_transaction(bridge):
    engine, db, output, _, _ = bridge
    deposit(engine)
    engine.receive(packet(boot='new-node', sequence=1, door='CLOSED', central_boot_id='central-boot'))
    with db.read() as conn:
        assert conn.execute('SELECT status FROM transactions').fetchone()[0] == 'EXCEPTION'
    assert not engine.sessions


def test_stale_sequences_wrong_fence_and_unimplemented_pickup(bridge):
    engine, _, output, cloud, _ = bridge
    baseline = len(cloud)
    engine.receive(packet(sequence=2, door='OPEN', central_boot_id='central-boot'))
    engine.receive(packet(sequence=3, door='OPEN', central_boot_id='wrong-boot'))
    assert len(cloud) == baseline
    engine.receive(packet('REQUEST', source=1, sequence=2, boot='central-boot', locker='',
                          operation='PICKUP_VERIFY', pickup_code='012345', room_code='001'))
    assert output[-1]['payload'] == {'status': 'REJECTED', 'code': 'BACKEND_UNAVAILABLE'}
    assert '012345' not in json.dumps(cloud)


def test_liveness_expiry_and_heartbeat(bridge):
    engine, db, output, cloud, now = bridge
    now[0] += 1.1
    engine.tick()
    assert output[-1]['message_type'] == 'HEARTBEAT'
    now[0] += 5.1
    engine.tick()
    with db.read() as conn:
        assert conn.execute('SELECT sum(online) FROM lockers').fetchone()[0] == 0
    assert cloud[-1][1]['l01_door'] == 'UNKNOWN'
    assert cloud[-1][1]['node2_online'] is False
    assert cloud[-1][1]['l01_door_state'] == 'UNKNOWN'


def test_runtime_rejects_retained_rpc_and_bounds_callback_queue():
    runtime = Runtime(None, Config('COM-test', 'synthetic-token'))
    runtime.mqtt_ready.set()
    msg = SimpleNamespace(retain=True, payload=b'{}', topic=RPC_REQUEST + '1')
    runtime.on_message(None, None, msg)
    assert runtime.incoming.empty()
    msg.retain = False
    for _ in range(65):
        runtime.on_message(None, None, msg)
    assert runtime.incoming.qsize() == 64
    assert 'synthetic-token' not in repr(runtime.config)


def test_idle_open_door_is_not_allocatable_and_missing_door_is_ignored(bridge):
    engine, db, output, cloud, _ = bridge
    baseline = len(cloud)
    engine.receive(packet(sequence=3, central_boot_id='central-boot'))
    assert len(cloud) == baseline
    engine.receive(packet(sequence=4, door='UNKNOWN', central_boot_id='central-boot'))
    with db.read() as conn:
        assert conn.execute('SELECT state FROM lockers WHERE id="L01"').fetchone()[0] == 'UNKNOWN'
    deposit(engine)
    assert output[-1]['locker_id'] == 'L02'  # backend best-fit skips UNKNOWN L01


def test_idle_node_reboot_resets_old_evidence_sequence(bridge):
    engine, db, _, _, _ = bridge
    with db.write() as conn:
        conn.execute('UPDATE lockers SET last_sequence=9999,last_observed_at=123')
    engine.receive(packet(boot='new-node', sequence=1, door='CLOSED', central_boot_id='central-boot'))
    with db.read() as conn:
        row = conn.execute('SELECT * FROM lockers WHERE id="L01"').fetchone()
        assert row['last_sequence'] == -1 and row['boot_id'] == 'new-node'


def test_serial_write_failure_fences_intent_before_io(bridge):
    engine, db, output, _, _ = bridge
    original = engine.write

    def fail_on_command(line):
        if decode(line)['message_type'] == 'COMMAND':
            raise OSError('synthetic partial write')
        original(line)

    engine.write = fail_on_command
    with pytest.raises(OSError):
        deposit(engine)
    with db.read() as conn:
        assert conn.execute('SELECT outcome FROM gateway_attempts').fetchone()[0] == 'ERROR'
        assert conn.execute('SELECT status,active FROM transactions').fetchone()[:] == ('EXCEPTION', 1)
    engine.write = original
    count = len(output)
    engine.dispatch()
    assert len(output) == count


def test_runtime_worker_bridges_serial_bytes_and_mqtt_rpc(bridge):
    _, db, _, _, _ = bridge
    runtime = Runtime(db, Config('COM-test', 'synthetic-token'))
    cloud, sent = [], []
    initial = b''.join(encode(m) for m in [
        packet('HELLO', source=1, boot='central-boot', locker='', candidate_contract='central-v1'),
        packet(door='CLOSED', central_boot_id='central-boot')])

    class FakePort:
        def __init__(self):
            self.buffer = bytearray(initial)
            self.reads = 0
            self.closed = False
            self.tx_buffer = bytearray()

        def reset_input_buffer(self):
            pass

        def open(self):
            assert self.dtr is False and self.rts is False

        def read(self, size):
            self.reads += 1
            if self.reads > 20:
                runtime.stop_event.set()
            result = bytes(self.buffer[:size])
            del self.buffer[:size]
            if not self.buffer and self.reads <= 3:
                runtime.on_message(None, None, SimpleNamespace(retain=False, topic=RPC_REQUEST + '71',
                                   payload=b'{"method":"getStatus","params":{"locker_id":"L01"}}'))
            return result

        def write(self, line):
            self.tx_buffer.extend(line)
            if not line.endswith(b'\n'):
                return len(line)
            m = decode(bytes(self.tx_buffer))
            self.tx_buffer.clear()
            sent.append(m)
            if m['message_type'] == 'COMMAND':
                self.buffer.extend(encode(packet(sequence=2, request=m['request_id'], door='CLOSED',
                                                 central_boot_id='central-boot')))
            return len(line)

        def close(self):
            self.closed = True

    port = FakePort()
    runtime.serial_module = SimpleNamespace(Serial=lambda *args, **kwargs: port)
    runtime.mqtt_ready.set()

    def publish(topic, payload):
        cloud.append((topic, payload))
        if topic == RPC_RESPONSE + '71' and payload.get('ok'):
            runtime.stop_event.set()

    runtime.publish = publish
    runtime.run()
    assert port.closed
    assert any(m['message_type'] == 'COMMAND' and m['payload']['action'] == 'GET_STATUS' for m in sent)
    assert any(t == RPC_RESPONSE + '71' and p.get('source') == 'device' for t, p in cloud)


def test_cloud_control_mode_waits_for_rpc_and_never_creates_unlock_intent(bridge):
    engine, db, output, cloud, _ = bridge
    engine.auto_dispatch = False
    engine.rpc('80', b'{"method":"dispatchCommand","params":{"locker_id":"L01","action":"UNLOCK"}}')
    assert cloud[-1][1]['ok'] is False  # no Backend authorization yet
    deposit(engine)
    engine.tick()
    assert not any(m['message_type'] == 'COMMAND' for m in output)
    engine.rpc('81', b'{"method":"dispatchCommand","params":{"locker_id":"L01","action":"UNLOCK"}}')
    unlock = output[-1]
    assert unlock['payload']['action'] == 'UNLOCK' and cloud[-1][1]['status'] == 'DISPATCHED'
    evidence(engine, unlock, 3, 'COMMAND_RESULT', action='UNLOCK', result='UNLOCK_APPLIED')
    evidence(engine, unlock, 4, 'DOOR_EVENT', door='OPEN')
    evidence(engine, unlock, 5, 'DOOR_EVENT', door='CLOSED')
    engine.rpc('82', b'{"method":"dispatchCommand","params":{"locker_id":"L01","action":"LOCK"}}')
    assert cloud[-1][1]['ok'] is False  # local confirmation missing
    engine.receive(packet('REQUEST', source=1, sequence=3, boot='central-boot', locker='L01',
                          transaction=unlock['transaction_id'], request='confirm-1', operation='DEPOSIT_CONFIRM'))
    assert output[-1]['message_type'] == 'STATUS'
    engine.rpc('83', b'{"method":"dispatchCommand","params":{"locker_id":"L01","action":"LOCK"}}')
    lock = output[-1]
    assert lock['payload']['action'] == 'LOCK'
    evidence(engine, lock, 6, 'COMMAND_RESULT', action='LOCK', result='LOCK_APPLIED', door='CLOSED')
    with db.read() as conn:
        assert conn.execute('SELECT status FROM transactions').fetchone()[0] == 'COMPLETED'
