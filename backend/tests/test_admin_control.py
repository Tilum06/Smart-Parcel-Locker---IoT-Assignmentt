"""Dashboard maintenance RPC: durable authorization and real result correlation."""
import json

import pytest

from gateway.engine import Gateway, RPC_RESPONSE
from .test_gateway import bridge, packet, deposit


def enable(engine, db):
    with db.read() as conn:
        engine.admin_id = conn.execute("SELECT id FROM accounts WHERE role='ADMIN'").fetchone()[0]


def rpc(engine, number='901', locker='L01', method='openLocker'):
    engine.rpc(number, json.dumps({'method': method, 'params': {'locker_id': locker}}).encode())


@pytest.mark.parametrize('locker', ['L01', 'L02'])
def test_open_waits_for_applied_ack_is_not_success_and_deduplicates(bridge, locker):
    engine, db, output, cloud, _ = bridge
    enable(engine, db)
    rpc(engine, locker=locker)
    command = output[-1]
    assert command['payload'] == {'action': 'UNLOCK', 'node_boot_id': 'node-boot', 'control_mode': 'ADMIN'}
    assert command['locker_id'] == locker and command['transaction_id'] == ''
    with db.read() as conn:
        assert conn.execute('SELECT state FROM lockers WHERE id=?', (locker,)).fetchone()[0] == 'MAINTENANCE'
        assert conn.execute('SELECT count(*) FROM parcels').fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM event_logs WHERE event LIKE ?', ('ADMIN_UNLOCK_INTENT:%',)).fetchone()[0] == 1
    engine.receive(packet('ACK', sequence=3, locker=locker, request=command['request_id'],
                          action='UNLOCK', status='RECEIVED', central_boot_id='central-boot'))
    assert not any(t == RPC_RESPONSE + '901' for t, _ in cloud)
    count = len(output)
    rpc(engine, locker=locker)
    assert len(output) == count
    # Wrong transaction and wrong locker cannot complete the maintenance command.
    engine.receive(packet('COMMAND_RESULT', sequence=4, locker=locker, request=command['request_id'],
                          transaction='wrong-tx', action='UNLOCK', result='UNLOCK_APPLIED', central_boot_id='central-boot'))
    assert not any(t == RPC_RESPONSE + '901' for t, _ in cloud)
    engine.receive(packet('COMMAND_RESULT', sequence=5, locker=locker, request=command['request_id'],
                          action='UNLOCK', result='UNLOCK_APPLIED', central_boot_id='central-boot'))
    response = next(p for t, p in cloud if t == RPC_RESPONSE + '901')
    assert response['ok'] and response['applied'] and response['status'] == 'APPLIED'
    engine.rpc_cache.clear()
    rpc(engine, locker=locker)
    assert len(output) == count and cloud[-1][1]['duplicate']
    with db.read() as conn:
        assert conn.execute('SELECT status FROM admin_commands').fetchone()[0] == 'APPLIED'


@pytest.mark.parametrize('case,error', [('disabled', 'admin_not_provisioned'),
                                       ('kiosk_role', 'admin_not_provisioned'),
                                       ('offline', 'device_offline'), ('open', 'door_not_closed'),
                                       ('occupied', 'locker_not_empty_or_unavailable'),
                                       ('unknown', 'locker_not_empty_or_unavailable'),
                                       ('busy', 'kiosk_busy')])
def test_rejections_never_send_maintenance_command(bridge, case, error):
    engine, db, output, cloud, now = bridge
    enable(engine, db)
    if case == 'disabled':
        engine.admin_id = None
    elif case == 'kiosk_role':
        engine.admin_id = engine.kiosk_id
    elif case == 'offline':
        now[0] += 6
    elif case == 'open':
        engine.doors['L01'] = 'OPEN'
    elif case in ('occupied', 'unknown'):
        with db.write() as conn:
            conn.execute('UPDATE lockers SET state=? WHERE id=?', (case.upper(), 'L01'))
    elif case == 'busy':
        deposit(engine)
    count = len(output)
    rpc(engine)
    assert len(output) == count and cloud[-1][1]['error'] == error


@pytest.mark.parametrize('failure', ['timeout', 'disconnect', 'node_reboot', 'central_error', 'serial'])
def test_failures_are_durable_and_never_replay(bridge, failure):
    engine, db, output, cloud, now = bridge
    enable(engine, db)
    if failure == 'serial':
        def broken(_):
            raise OSError('partial write')
        engine.write = broken
        with pytest.raises(OSError):
            rpc(engine)
    else:
        rpc(engine)
        command = output[-1]
        if failure == 'timeout':
            now[0] += 3.1
            engine.tick()
        elif failure == 'disconnect':
            engine.disconnected()
        elif failure == 'node_reboot':
            engine.receive(packet(boot='new-node', sequence=1, door='CLOSED', central_boot_id='central-boot'))
        else:
            engine.receive(packet('ERROR', source=1, boot='central-boot', locker='', sequence=2,
                                  request=command['request_id'], code='KIOSK_BUSY'))
    assert any(t == RPC_RESPONSE + '901' and not p['ok'] for t, p in cloud)
    with db.read() as conn:
        assert conn.execute('SELECT status FROM admin_commands').fetchone()[0] == 'ERROR'
        assert conn.execute('SELECT state FROM lockers WHERE id="L01"').fetchone()[0] == 'MAINTENANCE'
    restarted = Gateway(db, lambda _: pytest.fail('must not replay'), lambda *_: None)
    assert not restarted.admin_pending


def test_restart_marks_ambiguous_command_error(bridge):
    engine, db, _, _, _ = bridge
    enable(engine, db)
    rpc(engine)
    Gateway(db, lambda _: pytest.fail('must not replay'), lambda *_: None)
    with db.read() as conn:
        assert conn.execute('SELECT status FROM admin_commands').fetchone()[0] == 'ERROR'


def test_lock_requires_closed_snapshot_and_result_and_keeps_maintenance(bridge):
    engine, db, output, cloud, _ = bridge
    enable(engine, db)
    with db.write() as conn:
        conn.execute("UPDATE lockers SET state='MAINTENANCE' WHERE id='L01'")
    rpc(engine, method='lockLocker')
    command = output[-1]
    assert command['payload']['action'] == 'LOCK'
    engine.receive(packet('COMMAND_RESULT', sequence=3, request=command['request_id'], action='LOCK',
                          result='LOCK_APPLIED', door='OPEN', central_boot_id='central-boot'))
    assert not any(t == RPC_RESPONSE + '901' for t, _ in cloud)
    engine.receive(packet('COMMAND_RESULT', sequence=4, request=command['request_id'], action='LOCK',
                          result='LOCK_APPLIED', door='CLOSED', central_boot_id='central-boot'))
    assert any(t == RPC_RESPONSE + '901' and p['applied'] for t, p in cloud)
    with db.read() as conn:
        assert conn.execute('SELECT state FROM lockers WHERE id="L01"').fetchone()[0] == 'MAINTENANCE'
