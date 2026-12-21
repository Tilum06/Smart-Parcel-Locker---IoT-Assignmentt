"""Focused App -> kiosk -> Gateway -> device evidence smokes; temporary DB only."""
import json
from uuid import uuid4

import pytest

from gateway.engine import Gateway
from .conftest import headers
from .test_gateway import packet, evidence
from .test_kiosk_totp import api, store, SECRET
from backend import totp


def connected(api):
    sent, cloud, clock = [], [], [100.0]
    with api.db.read() as conn:
        kiosk = conn.execute("SELECT id FROM accounts WHERE username='kiosk'").fetchone()[0]
    from gateway.protocol import decode
    engine = Gateway(api.db, lambda line: sent.append(decode(line)),
                     lambda t, p: cloud.append((t, p)), kiosk, clock=lambda: clock[0])
    with api.db.write() as conn:
        conn.execute('UPDATE auth_sessions SET expires_at=9999999999')
    engine.receive(packet('HELLO', source=1, boot='central-boot', locker='', candidate_contract='central-v1'))
    for seq, locker in enumerate(('L01', 'L02'), 1):
        engine.receive(packet(sequence=seq, locker=locker, door='CLOSED', ready=True,
                              closed_ms=1000, uptime_ms=100000, central_boot_id='central-boot'))
    return engine, sent, cloud, clock


def verify(engine, api, request='pickup-1', sequence=2):
    engine.receive(packet('REQUEST', source=1, sequence=sequence, boot='central-boot', locker='',
                          request=request, operation='PICKUP_VERIFY', room_code='001',
                          pickup_code=totp.generate_totp(SECRET, api.clock[0])))


@pytest.mark.parametrize('selected_index', [0, 1])
def test_selected_parcel_unlocks_only_correct_locker_and_finishes_with_evidence(api, selected_index):
    parcels = [store(api), store(api)]
    chosen, other = parcels[selected_index], parcels[1-selected_index]
    selected = api.client.post('https://testserver/api/v1/me/totp/pickup-intent',
                              json={'parcel_id': chosen['parcel_id']},
                              headers=headers(api.tokens, 'alice', str(uuid4())))
    assert selected.status_code == 200, selected.text
    engine, sent, cloud, clock = connected(api)
    verify(engine, api)
    assert sent[-2]['payload']['status'] == 'AUTHORIZED'
    assert sent[-2]['payload']['app_selected'] is True
    unlock = sent[-1]
    assert unlock['payload']['action'] == 'UNLOCK' and unlock['locker_id'] == chosen['locker_id']
    evidence(engine, unlock, 3, 'ACK', action='UNLOCK', status='RECEIVED')
    with api.db.read() as conn:
        assert conn.execute('SELECT status FROM transactions WHERE id=?', (unlock['transaction_id'],)).fetchone()[0] == 'PENDING'
    evidence(engine, unlock, 4, 'COMMAND_RESULT', action='UNLOCK', result='UNLOCK_APPLIED', door='CLOSED')
    evidence(engine, unlock, 5, 'DOOR_EVENT', door='OPEN')
    evidence(engine, unlock, 6, 'DOOR_EVENT', door='CLOSED')
    engine.receive(packet('REQUEST', source=1, sequence=3, boot='central-boot', locker=chosen['locker_id'],
                          transaction=unlock['transaction_id'], request='pickup-confirm', operation='PICKUP_CONFIRM'))
    assert sent[-1]['message_type'] == 'STATUS'  # Wait for stable CLOSED before LOCK.
    clock[0] += 1.2
    engine.tick()
    lock = sent[-1]
    assert lock['payload']['action'] == 'LOCK'
    evidence(engine, lock, 7, 'COMMAND_RESULT', action='LOCK', result='LOCK_APPLIED', door='CLOSED')
    assert sent[-1]['payload']['status'] == 'COMPLETED'
    with api.db.read() as conn:
        assert conn.execute('SELECT status FROM parcels WHERE id=?', (chosen['parcel_id'],)).fetchone()[0] == 'COMPLETED'
        assert conn.execute('SELECT status FROM parcels WHERE id=?', (other['parcel_id'],)).fetchone()[0] == 'STORED'
        assert conn.execute('SELECT state FROM lockers WHERE id=?', (chosen['locker_id'],)).fetchone()[0] == 'AVAILABLE'
    engine.tick()
    verify(engine, api, 'replay', 4)
    assert sent[-1]['payload'] == {'status': 'REJECTED', 'code': 'EXPIRED_CODE'}
    wire = json.dumps(sent + cloud)
    assert 'authorization_token' not in wire and totp.generate_totp(SECRET, api.clock[0]) not in wire


def test_missing_app_selection_never_creates_unlock(api):
    store(api)
    engine, sent, _, _ = connected(api)
    verify(engine, api)
    assert sent[-1]['payload'] == {'status': 'REJECTED', 'code': 'PICKUP_INTENT_REQUIRED'}
    assert not any(m['message_type'] == 'COMMAND' for m in sent)


def test_wrong_owner_cannot_select_parcel(api):
    chosen = store(api)
    response = api.client.post('https://testserver/api/v1/me/totp/pickup-intent',
                              json={'parcel_id': chosen['parcel_id']},
                              headers=headers(api.tokens, 'bob', str(uuid4())))
    assert response.status_code >= 400
