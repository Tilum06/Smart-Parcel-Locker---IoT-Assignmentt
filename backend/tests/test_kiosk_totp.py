"""HTTPS API + SQLite + simulated device integration; all keys/secrets are test fixtures."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from backend import kiosk_pickup, security, services, totp, totp_credentials, totp_enrollment
from backend.auth import digest, issue_token
from backend.main import create_app
from .conftest import deposit, headers
from .mock_device import MockDeviceAdapter


BASE = '/api/v1/kiosk'
SECRET = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
OTHER_SECRET = 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP'


def credential(api, username='alice', secret=SECRET):
    with api.db.write() as conn:
        actor = conn.execute('SELECT id FROM accounts WHERE username=?', (username,)).fetchone()[0]
        with patch.object(totp, 'generate_secret', return_value=secret):
            pending = totp_credentials.create_pending_credential(conn, actor, digest(api.tokens[username]), now=api.clock[0] - 60)
        totp_credentials.activate_credential(conn, actor, pending['credential_id'], digest(api.tokens[username]),
                                           totp.generate_totp(secret, api.clock[0] - 30), now=api.clock[0] - 30)
    return pending['credential_id']


def store(api, room='001', phone='0000000001', size='S'):
    item = deposit(api.client, api.tokens, size=size, request_id=str(uuid4()), room_code=room, recipient_phone=phone).json()
    device = MockDeviceAdapter(api.db, item)
    device.cycle()
    response = api.client.post(f"/api/v1/deposits/{item['parcel_id']}/confirm", headers=headers(api.tokens, request_id=str(uuid4())))
    assert response.status_code == 200
    device.apply('LOCK')
    return item


@pytest.fixture
def api(system, monkeypatch):
    db, client, tokens = system
    clock = [1800000005]
    monkeypatch.setattr(kiosk_pickup, 'now_seconds', lambda: clock[0])
    monkeypatch.setenv(security.KEY_ENV, base64.b64encode(bytes(range(32))).decode())
    monkeypatch.setenv(security.KEY_ID_ENV, 'kiosk-test-aes')
    monkeypatch.setenv(totp_enrollment.FINGERPRINT_KEY_ENV, base64.b64encode(bytes(reversed(range(32)))).decode())
    monkeypatch.setenv(totp_enrollment.FINGERPRINT_KEY_ID_ENV, 'kiosk-test-mac')
    with db.write() as conn:
        conn.execute("INSERT INTO accounts(username,password_hash,role) SELECT 'kiosk-two',password_hash,'KIOSK' FROM accounts WHERE username='kiosk'")
        actor = conn.execute("SELECT id FROM accounts WHERE username='kiosk-two'").fetchone()[0]
        tokens['kiosk-two'] = issue_token(conn, actor)
        conn.execute('UPDATE auth_sessions SET expires_at=9999999999')
    result = SimpleNamespace(db=db, client=client, tokens=tokens, clock=clock)
    result.credential_id = credential(result)
    return result


def request(api, suffix, body=None, user='kiosk', request_id=None, method='POST', https=True, extra=None):
    auth = {'Authorization': 'Bearer ' + api.tokens[user]} if user else {}
    if method == 'POST':
        auth['X-Request-ID'] = request_id or str(uuid4())
    auth.update(extra or {})
    response = api.client.request(method, ('https' if https else 'http') + '://testserver' + BASE + suffix, json=body, headers=auth)
    assert response.headers.get('cache-control') == 'no-store'
    return response


def prepare_selection(api, username='alice'):
    """Model the App step explicitly before the kiosk test request."""
    with api.db.read() as conn:
        resident = conn.execute('SELECT resident_id FROM accounts WHERE username=?', (username,)).fetchone()[0]
        old = conn.execute('SELECT 1 FROM pickup_intents WHERE resident_id=?', (resident,)).fetchone()
        parcel = conn.execute("SELECT id FROM parcels WHERE resident_id=? AND status='STORED' ORDER BY created_at DESC LIMIT 1", (resident,)).fetchone()
    if parcel and not old:
        api.client.post('https://testserver/api/v1/me/totp/pickup-intent', json={'parcel_id': parcel[0]},
                        headers=headers(api.tokens, username, str(uuid4())))


def verify(api, **kwargs):
    prepare_selection(api)
    body = kwargs.pop('body', {'room_code': '001', 'totp': totp.generate_totp(SECRET, api.clock[0])})
    return request(api, '/totp/verify', body, **kwargs)


def select(api, grant, parcel_id, **kwargs):
    return request(api, '/pickups', {key: grant[key] for key in ('authorization_id', 'authorization_token')} | {'parcel_id': parcel_id}, **kwargs)


def confirm(api, grant, transaction_id, **kwargs):
    return request(api, f'/pickups/{transaction_id}/confirm', {key: grant[key] for key in ('authorization_id', 'authorization_token')}, **kwargs)


def status(api, grant, transaction_id, **kwargs):
    return request(api, f'/pickups/{transaction_id}', method='GET', extra={'X-Pickup-Token': grant['authorization_token']}, **kwargs)


def test_end_to_end_multiple_parcels_one_grant_and_real_lifecycle(api):
    first, second = store(api), store(api)
    response = verify(api)
    assert response.status_code == 201, response.text
    grant = response.json()
    assert {p['parcel_id'] for p in grant['parcels']} == {second['parcel_id']}
    assert {p['locker_id'] for p in grant['parcels']} == {second['locker_id']}
    chosen = select(api, grant, second['parcel_id'])
    assert chosen.status_code == 200, chosen.text
    item = chosen.json()
    assert item['status'] == 'PICKUP_PENDING' and item['locker_id'] == second['locker_id']
    assert select(api, grant, first['parcel_id']).status_code == 409
    # Confirmation + ACK alone cannot complete or generate a LOCK intent.
    assert confirm(api, grant, item['transaction_id']).json()['completed'] is False
    device = MockDeviceAdapter(api.db, item)
    device.emit('ACK')
    assert status(api, grant, item['transaction_id']).json()['status'] == 'PICKUP_PENDING'
    device.cycle()
    assert status(api, grant, item['transaction_id']).json()['completed'] is False
    device.apply('LOCK')
    completed = status(api, grant, item['transaction_id']).json()
    assert completed['completed'] is True and completed['locker_state'] == 'AVAILABLE'
    with api.db.read() as conn:
        assert conn.execute('SELECT status FROM parcels WHERE id=?', (first['parcel_id'],)).fetchone()[0] == 'STORED'


@pytest.mark.parametrize('variant', ['wrong', 'previous', 'next', 'replayed'])
def test_rejects_wrong_expired_future_and_replayed_totp(api, variant):
    store(api)
    now = api.clock[0]
    code = totp.generate_totp(SECRET, now)
    if variant == 'replayed':
        assert verify(api).status_code == 201
    elif variant == 'previous':
        code = totp.generate_totp(SECRET, now - 30)
    elif variant == 'next':
        code = totp.generate_totp(SECRET, now + 30)
    else:
        code = str((int(code) + 1) % 1000000).zfill(6)
    rejected = verify(api, body={'room_code': '001', 'totp': code})
    assert rejected.status_code == 403
    assert rejected.json()['detail'] == ('totp_replayed' if variant == 'replayed' else 'totp_verification_failed')


def test_activation_step_is_already_consumed(api):
    store(api)
    api.clock[0] -= 30
    assert verify(api).json()['detail'] == 'totp_replayed'


def test_app_selection_allows_offline_preview_but_not_unlock(api):
    assert verify(api).json()['detail'] == 'pickup_intent_required'
    item = store(api)
    with api.db.write() as conn:
        conn.execute('UPDATE lockers SET online=0')
    grant = verify(api).json()
    assert grant['selected_parcel_id'] == item['parcel_id']
    assert select(api, grant, item['parcel_id']).status_code >= 400
    MockDeviceAdapter.connect(api.db)
    assert select(api, grant, item['parcel_id']).status_code == 200


def test_shared_room_resolves_unique_resident_not_all_room_parcels(api):
    with api.db.write() as conn:
        conn.execute("UPDATE residents SET room_id=(SELECT id FROM rooms WHERE room_code='001') WHERE id=(SELECT resident_id FROM accounts WHERE username='bob')")
    credential(api, 'bob', OTHER_SECRET)
    alice = store(api)
    bob = store(api, phone='0000000002')
    grant = verify(api).json()
    assert [p['parcel_id'] for p in grant['parcels']] == [alice['parcel_id']]
    assert select(api, grant, bob['parcel_id']).status_code == 403
    assert select(api, grant, alice['parcel_id']).status_code == 200
    prepare_selection(api, 'bob')
    bob_grant = verify(api, body={'room_code': '001', 'totp': totp.generate_totp(OTHER_SECRET, api.clock[0])})
    assert bob_grant.status_code == 201
    assert [p['parcel_id'] for p in bob_grant.json()['parcels']] == [bob['parcel_id']]


def test_ambiguous_matches_are_rejected_before_replay_or_ownership_filtering(api):
    with api.db.write() as conn:
        conn.execute("UPDATE residents SET room_id=(SELECT id FROM rooms WHERE room_code='001') WHERE id=(SELECT resident_id FROM accounts WHERE username='bob')")
    credential(api, 'bob', SECRET)
    store(api)
    response = verify(api)
    assert response.status_code == 409 and response.json()['detail'] == 'ambiguous_resident'
    with api.db.read() as conn:
        assert conn.execute('SELECT count(*) FROM pickup_authorizations').fetchone()[0] == 0


@pytest.mark.parametrize('user', [None, 'alice', 'admin'])
def test_requires_kiosk_bearer_not_mobile_or_admin(api, user):
    assert verify(api, user=user).status_code == (401 if user is None else 403)


def test_bad_or_expired_bearer_https_and_redacted_validation(api):
    assert verify(api, extra={'Authorization': 'Bearer invalid'}).status_code == 401
    assert verify(api, https=False, extra={'X-Forwarded-Proto': 'https'}).status_code == 426
    for body in [{'room_code': '001', 'totp': 123456}, {'room_code': '001', 'totp': '12345'},
                 {'room_code': '001', 'totp': '123456', 'account_id': 1}]:
        response = verify(api, body=body)
        assert response.status_code == 422 and response.json() == {'detail': 'invalid_request'}
    assert verify(api, extra={'X-Request-ID': 'invalid'}).status_code == 422
    with api.db.write() as conn:
        conn.execute('UPDATE auth_sessions SET expires_at=0')
    assert verify(api).status_code == 401


def test_grant_bound_to_kiosk_and_token_and_owner(api):
    item = store(api)
    grant = verify(api).json()
    assert select(api, grant, item['parcel_id'], user='kiosk-two').status_code == 403
    assert select(api, grant | {'authorization_token': '0' * 64}, item['parcel_id']).status_code == 403
    assert select(api, grant, str(uuid4())).json()['detail'] == 'selected_parcel_mismatch'
    chosen = select(api, grant, item['parcel_id']).json()
    assert confirm(api, grant, chosen['transaction_id'], user='alice').status_code == 403
    assert status(api, grant, chosen['transaction_id'], user='kiosk-two').status_code == 403
    assert confirm(api, grant, str(uuid4())).status_code == 403


def test_authorization_expiry_and_safe_verification_retry(api):
    item = store(api)
    request_id = str(uuid4())
    body = {'room_code': '001', 'totp': totp.generate_totp(SECRET, api.clock[0])}
    original = verify(api, request_id=request_id, body=body)
    grant = original.json()
    api.clock[0] += 30
    retry = verify(api, request_id=request_id, body=body)
    assert retry.status_code == 201 and retry.json() == grant
    api.clock[0] = grant['expires_at']
    assert select(api, grant, item['parcel_id']).status_code == 410
    assert verify(api, request_id=request_id, body=body).status_code == 410
    with api.db.read() as conn:
        assert conn.execute('SELECT state FROM pickup_authorizations').fetchone()[0] == 'EXPIRED'
        assert conn.execute("SELECT count(*) FROM transactions WHERE kind='PICKUP'").fetchone()[0] == 0


def test_pickup_and_confirmation_retries_do_not_reopen_or_complete_without_evidence(api):
    item = store(api)
    grant = verify(api).json()
    request_id = str(uuid4())
    original = select(api, grant, item['parcel_id'], request_id=request_id)
    api.clock[0] = grant['expires_at'] + 1
    assert select(api, grant, item['parcel_id'], request_id=request_id).json() == original.json()
    tx_id = original.json()['transaction_id']
    confirmation_id = str(uuid4())
    first = confirm(api, grant, tx_id, request_id=confirmation_id)
    assert first.status_code == 200 and first.json()['completed'] is False
    assert confirm(api, grant, tx_id, request_id=confirmation_id).json() == first.json()
    with api.db.read() as conn:
        assert conn.execute("SELECT count(*) FROM commands WHERE transaction_id=? AND action='UNLOCK'", (tx_id,)).fetchone()[0] == 1
        assert conn.execute('SELECT status FROM parcels WHERE id=?', (item['parcel_id'],)).fetchone()[0] == 'PICKUP_PENDING'


def test_retry_payload_conflicts_cannot_guess_a_second_otp(api):
    store(api)
    request_id = str(uuid4())
    assert verify(api, request_id=request_id).status_code == 201
    response = verify(api, request_id=request_id, body={'room_code': '001', 'totp': '000000'})
    assert response.status_code == 409 and response.json()['detail'] == 'request_id_payload_conflict'


def test_room_rate_limit_persists_across_kiosks_and_restart(api):
    store(api)
    bad = {'room_code': '001', 'totp': str((int(totp.generate_totp(SECRET, api.clock[0])) + 1) % 1000000).zfill(6)}
    for _ in range(5):
        assert verify(api, body=bad).status_code == 403
    blocked = verify(api, user='kiosk-two')
    assert blocked.status_code == 429 and int(blocked.headers['retry-after']) > 0
    with TestClient(create_app(api.db)) as restarted:
        previous = api.client
        api.client = restarted
        assert verify(api).status_code == 429
        api.client = previous
    with api.db.read() as conn:
        rows = conn.execute('SELECT * FROM security_rate_limits').fetchall()
        assert {row['scope'] for row in rows} == {'ROOM', 'KIOSK'}
        assert all(len(row['bucket_key']) == 64 and row['bucket_key'] != '001' for row in rows)


def test_kiosk_rate_limit_blocks_rotating_rooms(api):
    for index in range(kiosk_pickup.RATE_MAX_FAILURES['KIOSK']):
        assert verify(api, body={'room_code': str(10000 + index), 'totp': '000000'}).status_code == 403
    assert verify(api).status_code == 429


def test_concurrent_verification_replay_is_atomic_across_kiosks(api):
    store(api)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda user: verify(api, user=user), ['kiosk', 'kiosk-two']))
    assert sorted(response.status_code for response in responses) == [201, 403]
    with api.db.read() as conn:
        assert conn.execute('SELECT count(*) FROM pickup_authorizations').fetchone()[0] == 1


def test_same_verification_request_concurrently_returns_one_grant(api):
    store(api)
    request_id = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: verify(api, request_id=request_id), range(2)))
    assert [response.status_code for response in responses] == [201, 201]
    assert responses[0].json() == responses[1].json()


def test_concurrent_selection_only_authorizes_one_parcel(api):
    parcels = [store(api), store(api)]
    grant = verify(api).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda item: select(api, grant, item['parcel_id']), parcels))
    assert sorted(response.status_code for response in responses) == [200, 403]
    with api.db.read() as conn:
        assert conn.execute("SELECT count(*) FROM transactions WHERE kind='PICKUP'").fetchone()[0] == 1


@pytest.mark.parametrize('change', ['revoke', 'room'])
def test_revocation_or_room_change_prevents_unused_authorization(api, change):
    item = store(api)
    grant = verify(api).json()
    with api.db.write() as conn:
        if change == 'revoke':
            row = conn.execute('SELECT account_id FROM totp_credentials WHERE id=?', (api.credential_id,)).fetchone()
            totp_credentials.revoke_credential(conn, row[0], api.credential_id, now=api.clock[0])
        else:
            conn.execute("UPDATE residents SET room_id=(SELECT id FROM rooms WHERE room_code='002') WHERE id=(SELECT resident_id FROM accounts WHERE username='alice')")
    assert select(api, grant, item['parcel_id']).status_code == 403


def test_verification_retry_is_bound_to_original_kiosk_login_session(api):
    store(api)
    request_id = str(uuid4())
    assert verify(api, request_id=request_id).status_code == 201
    with api.db.write() as conn:
        actor = conn.execute("SELECT id FROM accounts WHERE username='kiosk'").fetchone()[0]
        api.tokens['kiosk'] = issue_token(conn, actor)
        # This fixture uses a fixed security clock, including for newly issued sessions.
        conn.execute('UPDATE auth_sessions SET expires_at=9999999999 WHERE token_hash=?', (digest(api.tokens['kiosk']),))
    assert verify(api, request_id=request_id).status_code == 403


def test_verification_failure_rolls_back_step_consumption_and_grant(api, monkeypatch):
    store(api)
    original = services.identifier
    def broken():
        raise RuntimeError('synthetic grant persistence failure')
    monkeypatch.setattr(services, 'identifier', broken)
    assert verify(api).status_code == 500
    with api.db.read() as conn:
        assert conn.execute('SELECT count(*) FROM pickup_authorizations').fetchone()[0] == 0
        assert conn.execute('SELECT last_accepted_step FROM totp_credentials WHERE id=?', (api.credential_id,)).fetchone()[0] == totp.time_step(api.clock[0] - 30)
    monkeypatch.setattr(services, 'identifier', original)
    assert verify(api).status_code == 201


def test_device_offline_does_not_complete_pickup(api):
    item = store(api)
    grant = verify(api).json()
    pickup = select(api, grant, item['parcel_id']).json()
    MockDeviceAdapter(api.db, pickup).emit('OFFLINE')
    assert confirm(api, grant, pickup['transaction_id']).status_code == 409
    state = status(api, grant, pickup['transaction_id']).json()
    assert state['completed'] is False and state['status'] == 'EXCEPTION' and state['locker_state'] == 'UNKNOWN'


def test_missing_keys_fail_closed_and_legacy_routes_still_work(api, monkeypatch):
    item = store(api)
    monkeypatch.delenv(security.KEY_ENV)
    assert verify(api).status_code == 503
    assert api.client.get('/api/v1/parcels', headers=headers(api.tokens, 'alice')).status_code == 200
    assert api.client.post('/api/v1/kiosk-sessions', json={'parcel_id': item['parcel_id']}, headers=headers(api.tokens, request_id=str(uuid4()))).status_code == 201


def test_no_raw_otp_room_token_or_secret_in_security_records(api):
    store(api)
    grant = verify(api).json()
    with api.db.read() as conn:
        record = json.loads(conn.execute("SELECT response FROM security_request_records WHERE operation='kiosk_totp_verify'").fetchone()[0])
        assert not {'authorization_token', 'totp', 'secret', 'room_code'} & record['body'].keys()
        assert grant['authorization_token'] not in json.dumps(record)
        assert conn.execute('SELECT token_hash FROM pickup_authorizations').fetchone()[0] == digest(grant['authorization_token'])


def test_failed_command_rolls_back_grant_consumption_transaction_and_locker(api, monkeypatch):
    item = store(api)
    grant = verify(api).json()
    original = services.command
    def broken(*args):
        raise RuntimeError('synthetic command persistence failure')
    monkeypatch.setattr(services, 'command', broken)
    request_id = str(uuid4())
    assert select(api, grant, item['parcel_id'], request_id=request_id).status_code == 500
    with api.db.read() as conn:
        assert conn.execute('SELECT state FROM pickup_authorizations').fetchone()[0] == 'ISSUED'
        assert conn.execute("SELECT count(*) FROM transactions WHERE kind='PICKUP'").fetchone()[0] == 0
        assert conn.execute('SELECT state FROM lockers WHERE id=?', (item['locker_id'],)).fetchone()[0] == 'OCCUPIED'
    monkeypatch.setattr(services, 'command', original)
    assert select(api, grant, item['parcel_id'], request_id=request_id).status_code == 200
