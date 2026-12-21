import json

from fastapi.testclient import TestClient
import pytest

from filming.app import create_app
from filming.scenario import Scenario, ScenarioError
from gateway.protocol import encode, decode


def packet(kind='HELLO', boot='demo-central', request='request-1', **payload):
    return dict(protocol_version=1, message_type=kind, source_node_id=1, target_node_id=0,
                request_id=request, transaction_id='', locker_id='', boot_id=boot,
                sequence=1, payload=payload)


@pytest.fixture
def scene():
    clock = [100.0]
    scenario = Scenario(clock=lambda: clock[0], seed_parcel=False)
    scenario.advance()
    return scenario, clock


def test_scripted_keypad_deposit_and_pickup_correlate_without_actuator_commands(scene):
    scenario, clock = scene
    hello = scenario.handle(packet(filming_demo=True))
    assert hello[0]['message_type'] == 'HELLO_ACK'
    request = packet('REQUEST', operation='DEPOSIT', room_code='0531', recipient_phone='0000000001', parcel_size='S')
    scenario.handle(request)
    messages = scenario.advance()
    assert messages[0]['payload']['status'] == 'ALLOCATED'
    assert messages[0]['locker_id'] == 'L01'
    scenario.handle(request)  # Serial duplicate must not create a second parcel.
    assert len(scenario.snapshot()['parcels']) == 1
    clock[0] += 30
    messages += scenario.advance()
    assert scenario.snapshot()['lockers'][0]['door'] == 'OPEN'
    assert scenario.snapshot()['parcels'][0]['status'] == 'DEPOSITING'
    assert not any(m['message_type'] == 'STATUS' for m in messages)
    confirmation = packet('REQUEST', request='confirm-1', operation='DEPOSIT_CONFIRM')
    confirmation.update(transaction_id=messages[0]['transaction_id'], locker_id='L01')
    scenario.handle(confirmation)
    scenario.handle(confirmation)  # Duplicate # confirmation cannot finish twice.
    clock[0] += .5
    messages += scenario.advance()
    assert scenario.snapshot()['parcels'][0]['status'] == 'STORED'
    scenario.handle(packet('REQUEST', request='pickup-1', operation='PICKUP_VERIFY', room_code='0531', pickup_code='246810'))
    authorized = scenario.advance()
    assert authorized[0]['payload']['status'] == 'AUTHORIZED'
    assert authorized[0]['payload']['app_selected'] is True
    clock[0] += 5
    messages += authorized + scenario.advance()
    snapshot = scenario.snapshot()
    assert snapshot['parcels'][0]['status'] == 'COMPLETED'
    assert snapshot['lockers'][0]['state'] == 'AVAILABLE'
    assert len(snapshot['notifications']) == 2
    for message in hello + messages:
        assert message['message_type'] != 'COMMAND'
        assert decode(encode(message).rstrip(b'\n')) == message
    deposit_statuses = [m for m in messages if m['message_type'] == 'STATUS' and m['transaction_id'] == messages[0]['transaction_id']]
    assert [(m['request_id'], m['payload']['status']) for m in deposit_statuses] == [('confirm-1', 'COMPLETED')]


def test_app_pickup_updates_serial_display_and_cloud_from_same_state(scene):
    scenario, clock = scene
    scenario.handle(packet(filming_demo=True))
    scenario.deposit('0531', '0000000001', 'M')
    scenario.confirm_deposit(scenario.snapshot()['parcels'][0]['id'])
    clock[0] += 5
    scenario.advance()
    parcel = scenario.snapshot()['parcels'][0]
    assert parcel['locker_id'] == 'L02'
    scenario.pickup('0531', parcel['pickup_code'], parcel_id=parcel['id'])
    clock[0] += 5
    messages = scenario.advance()
    assert messages[-1]['payload']['scenario_status'] == 'PICKUP_COMPLETED'
    telemetry = scenario.telemetry()
    assert telemetry['l02_state'] == 'AVAILABLE'
    assert telemetry['transaction_count'] == 2
    assert telemetry['demo_mode'] is telemetry['simulated'] is True
    for value in ('0531', '0000000001', '246810', 'pickup_code', 'room_code', 'recipient_phone'):
        assert value not in json.dumps(telemetry)


def test_firmware_marker_busy_wrong_code_and_wrong_room(scene):
    scenario, clock = scene
    with pytest.raises(ScenarioError, match='firmware'):
        scenario.handle(packet(candidate_contract='central-v1'))
    assert scenario.boot == ''
    scenario.handle(packet(filming_demo=True))
    scenario.deposit('0531', '0000000001', 'S')
    with pytest.raises(ScenarioError, match='already'):
        scenario.deposit('0531', '0000000001', 'S')
    clock[0] += 5
    scenario.advance()
    scenario.confirm_deposit(scenario.snapshot()['parcels'][0]['id'])
    clock[0] += 1
    scenario.advance()
    for room, code in [('0531', '000000'), ('9999', '246810')]:
        with pytest.raises(ScenarioError, match='demo pickup code'):
            scenario.pickup(room, code)
    assert scenario.snapshot()['parcels'][0]['status'] == 'STORED'
    with pytest.raises(ScenarioError, match='never sends'):
        scenario.envelope('COMMAND', {'action': 'UNLOCK'})


def test_reset_discards_old_scheduled_effects(scene):
    scenario, clock = scene
    scenario.deposit('0531', '0000000001', 'S')
    scenario.reset()
    clock[0] += 20
    scenario.advance()
    assert scenario.snapshot()['parcels'] == []
    assert all(slot['state'] == 'AVAILABLE' for slot in scenario.snapshot()['lockers'])


def test_filming_api_has_no_production_routes_db_or_hardware(scene, monkeypatch):
    import sqlite3
    def forbidden(*args, **kwargs):
        raise AssertionError('Filming must not connect to any SQLite database')
    monkeypatch.setattr(sqlite3, 'connect', forbidden)
    scenario, clock = scene
    headers = {'X-Filming-Control': '1'}
    with TestClient(create_app(scenario=scenario, start_transport=False)) as client:
        assert client.get('/api/v1/parcels').status_code == 404
        assert client.get('/').status_code == 200
        assert client.get('/demo/state').json()['demo_mode'] is True
        body = dict(room_code='0531', recipient_phone='0000000001', parcel_size='S')
        assert client.post('/demo/deposit', json=body).status_code == 403
        assert client.post('/demo/deposit', json=body, headers=headers | {'Origin': 'https://unexpected.example'}).status_code == 403
        assert client.post('/demo/deposit', json=body, headers=headers).status_code == 200
        depositing = client.get('/demo/state').json()['parcels'][0]
        assert client.post('/demo/deposits/' + depositing['id'] + '/confirm', json={}, headers=headers).status_code == 200
        clock[0] += 5
        scenario.advance()
        stored = client.get('/demo/state').json()['parcels'][0]
        assert client.post('/demo/pickup', json={'room_code': '0531', 'code': stored['pickup_code'], 'parcel_id': stored['id']}, headers=headers).status_code == 200
        clock[0] += 5
        scenario.advance()
        assert client.get('/demo/state').json()['parcels'][0]['status'] == 'COMPLETED'
        assert client.post('/demo/reset', json={}, headers=headers).json()['parcels'] == []


def test_pending_scene_not_rebound_to_new_central_boot(scene):
    scenario, clock = scene
    scenario.handle(packet(filming_demo=True))
    scenario.handle(packet('REQUEST', operation='DEPOSIT', room_code='0531', recipient_phone='0000000001', parcel_size='S'))
    with pytest.raises(ScenarioError, match='reset'):
        scenario.handle(packet(boot='new-central', filming_demo=True))
    scenario.reset()
    scenario.handle(packet(boot='new-central', filming_demo=True))
    clock[0] += 10
    assert scenario.snapshot()['parcels'] == []


def test_default_resident_0531_has_seeded_l01_parcel_and_reset_restores_it():
    clock = [100.0]
    scenario = Scenario(clock=lambda: clock[0])
    snapshot = scenario.snapshot()
    assert len(snapshot['parcels']) == 1
    parcel = snapshot['parcels'][0]
    assert (parcel['room_code'], parcel['locker_id'], parcel['status'], parcel['pickup_code']) == (
        '0531', 'L01', 'STORED', '246810')
    assert scenario.telemetry()['l01_state'] == 'OCCUPIED'
    scenario.handle(packet(filming_demo=True))
    scenario.handle(packet('REQUEST', operation='PICKUP_VERIFY', room_code='0531', pickup_code='246810'))
    clock[0] += 5
    scenario.advance()
    assert scenario.snapshot()['parcels'][0]['status'] == 'COMPLETED'
    assert scenario.telemetry()['l01_state'] == 'AVAILABLE'
    scenario.reset()
    assert len(scenario.snapshot()['parcels']) == 1
    assert scenario.snapshot()['parcels'][0]['status'] == 'STORED'
    assert scenario.snapshot()['parcels'][0]['pickup_code'] == '246810'


def test_wrong_deposit_confirmation_does_not_finish_or_change_scene(scene):
    scenario, clock = scene
    scenario.handle(packet(filming_demo=True))
    scenario.handle(packet('REQUEST', operation='DEPOSIT', room_code='0531', recipient_phone='0000000001', parcel_size='M'))
    allocated = scenario.advance()[0]
    wrong = packet('REQUEST', request='wrong-confirm', operation='DEPOSIT_CONFIRM')
    wrong.update(transaction_id=allocated['transaction_id'], locker_id='L01')
    assert scenario.handle(wrong)[0]['payload']['status'] == 'REJECTED'
    with pytest.raises(ScenarioError, match='matching deposit'):
        scenario.confirm_deposit('not-the-parcel')
    clock[0] += 60
    scenario.advance()
    assert scenario.snapshot()['parcels'][0]['status'] == 'DEPOSITING'
    assert scenario.snapshot()['deposit_confirmation']['waiting'] is True
    assert scenario.snapshot()['notifications'] == []
