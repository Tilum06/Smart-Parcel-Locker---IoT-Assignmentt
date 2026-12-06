"""Resident enrollment integration tests; keys and secrets are synthetic/public fixtures."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from backend import security, totp, totp_enrollment as enrollment
from backend.auth import digest, hash_password, issue_token
from backend.db import Database
from backend.main import create_app


BASE = '/api/v1/me/totp'
PASSWORD = 'synthetic-test-password'
TEST_SECRET = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'


@pytest.fixture
def api(system, monkeypatch):
    db, client, tokens = system
    clock = [1800000005]
    monkeypatch.setattr(enrollment, 'now_seconds', lambda: clock[0])
    monkeypatch.setattr(totp, 'generate_secret', lambda: TEST_SECRET)
    monkeypatch.setenv(security.KEY_ENV, base64.b64encode(bytes(range(32))).decode())
    monkeypatch.setenv(security.KEY_ID_ENV, 'api-test-key')
    monkeypatch.setenv(enrollment.FINGERPRINT_KEY_ENV, base64.b64encode(bytes(reversed(range(32)))).decode())
    monkeypatch.setenv(enrollment.FINGERPRINT_KEY_ID_ENV, 'api-test-mac-key')
    with db.write() as conn:
        conn.execute('UPDATE auth_sessions SET expires_at=9999999999')
    return SimpleNamespace(db=db, client=client, tokens=tokens, clock=clock)


def request(api, method='GET', suffix='', body=None, user='alice', request_id=None,
            include_request_id=True, https=True, extra_headers=None):
    headers = {'Authorization': 'Bearer ' + api.tokens[user]} if user else {}
    if method == 'POST' and include_request_id:
        headers['X-Request-ID'] = request_id or str(uuid4())
    headers.update(extra_headers or {})
    scheme = 'https' if https else 'http'
    response = api.client.request(method, f'{scheme}://testserver{BASE}{suffix}', json=body, headers=headers)
    assert response.headers['cache-control'] == 'no-store'
    return response


def enroll(api, **kwargs):
    return request(api, 'POST', '/enrollments', {'password': PASSWORD}, **kwargs)


def activate(api, pending, **kwargs):
    return request(api, 'POST', f"/enrollments/{pending['credential_id']}/activate",
                   {'totp': totp.generate_totp(pending['secret'], api.clock[0])}, **kwargs)


def revoke(api, pending, active=False, **kwargs):
    body = {'password': PASSWORD}
    if active:
        body['totp'] = totp.generate_totp(pending['secret'], api.clock[0])
    return request(api, 'POST', f"/{pending['credential_id']}/revoke", body, **kwargs)


def snapshot(api):
    with api.db.read() as conn:
        return {table: [dict(row) for row in conn.execute(f'SELECT * FROM {table} ORDER BY rowid')]
                for table in ('totp_credentials', 'security_events', 'security_rate_limits', 'security_request_records')}


def another_session(api):
    with api.db.write() as conn:
        account_id = conn.execute("SELECT id FROM accounts WHERE username='alice'").fetchone()[0]
        token = issue_token(conn, account_id)
        conn.execute('UPDATE auth_sessions SET expires_at=9999999999 WHERE token_hash=?', (digest(token),))
    api.tokens['alice-second'] = token


def test_successful_enrollment_activation_and_safe_status(api):
    before = request(api).json()
    assert before['state'] == 'NOT_ENROLLED' and before['credential_id'] is None
    assert before['algorithm'] == 'SHA1' and before['digits'] == 6
    assert before['period_seconds'] == 30 and before['window_steps'] == 0
    response = enroll(api)
    assert response.status_code == 201
    pending = response.json()
    assert pending['state'] == 'PENDING' and pending['source'] == 'backend'
    assert len(totp.decode_base32(pending['secret'])) == 20
    assert pending['expires_at'] == api.clock[0] + 600
    status = request(api).json()
    assert status['credential_id'] == pending['credential_id']
    assert not {'secret', 'account_id', 'secret_ciphertext', 'secret_nonce', 'encryption_key_id',
                'setup_token_hash', 'last_accepted_step'} & status.keys()
    active = activate(api, pending)
    assert active.status_code == 200 and active.json()['state'] == 'ACTIVE'
    assert active.json()['pickup_available_from'] == 1800000030
    with api.db.read() as conn:
        row = conn.execute('SELECT * FROM totp_credentials').fetchone()
        assert row['last_accepted_step'] == 60000000
        assert row['setup_token_hash'] is None


@pytest.mark.parametrize('suffix,body', [
    ('/enrollments', {'password': PASSWORD}),
    ('/enrollments/00000000-0000-0000-0000-000000000001/activate', {'totp': '123456'}),
    ('/00000000-0000-0000-0000-000000000001/revoke', {'password': PASSWORD}),
])
def test_mutations_require_request_id(api, suffix, body):
    response = request(api, 'POST', suffix, body, include_request_id=False)
    assert response.status_code == 422 and response.json() == {'detail': 'invalid_request'}
    assert snapshot(api)['totp_credentials'] == []


@pytest.mark.parametrize('user,expected', [(None, 401), ('admin', 403), ('kiosk', 403)])
def test_authentication_and_resident_role_required(api, user, expected):
    assert request(api, user=user).status_code == expected
    assert enroll(api, user=user).status_code == expected
    assert snapshot(api)['totp_credentials'] == []


def test_invalid_expired_and_logged_out_bearers(api):
    api.tokens['invalid'] = 'invalid-test-token'
    assert enroll(api, user='invalid').status_code == 401
    pending = enroll(api).json()
    api.client.post('/api/v1/auth/logout', headers={'Authorization': 'Bearer ' + api.tokens['alice']}).raise_for_status()
    assert activate(api, pending).status_code == 401
    with api.db.write() as conn:
        conn.execute('UPDATE auth_sessions SET expires_at=0')
    assert enroll(api, user='bob').status_code == 401


def test_wrong_password_and_client_account_claims_do_not_create_credentials(api):
    response = request(api, 'POST', '/enrollments', {'password': 'wrong-password'})
    assert response.status_code == 403 and response.json()['detail'] == 'reauthentication_failed'
    response = request(api, 'POST', '/enrollments', {'password': PASSWORD, 'account_id': 2})
    assert response.status_code == 422 and PASSWORD not in response.text
    assert snapshot(api)['totp_credentials'] == []


def test_duplicate_pending_and_active_enrollments(api):
    pending = enroll(api).json()
    duplicate = enroll(api)
    assert duplicate.status_code == 409 and duplicate.json()['detail'] == 'totp_enrollment_pending'
    assert activate(api, pending).status_code == 200
    duplicate = enroll(api)
    assert duplicate.status_code == 409 and duplicate.json()['detail'] == 'totp_already_active'
    assert len(snapshot(api)['totp_credentials']) == 1


def test_expired_enrollment_and_secret_retry_are_rejected(api):
    request_id = str(uuid4())
    pending = enroll(api, request_id=request_id).json()
    api.clock[0] = pending['expires_at'] - 1
    assert enroll(api, request_id=request_id).json() == pending
    api.clock[0] += 1
    expired = activate(api, pending)
    assert expired.status_code == 410 and expired.json()['detail'] == 'enrollment_expired'
    retry = enroll(api, request_id=request_id)
    assert retry.status_code == 410 and 'secret' not in retry.json()
    replacement = enroll(api)
    assert replacement.status_code == 201 and replacement.json()['credential_id'] != pending['credential_id']
    old = snapshot(api)['totp_credentials'][0]
    assert old['state'] == 'EXPIRED' and old['secret_ciphertext'] is None


def test_same_account_and_same_enrollment_session_required(api):
    request_id = str(uuid4())
    pending = enroll(api, request_id=request_id).json()
    assert activate(api, pending, user='bob').status_code == 404
    assert revoke(api, pending, user='bob').status_code == 404
    another_session(api)
    retry = enroll(api, user='alice-second', request_id=request_id)
    assert retry.status_code == 403 and retry.json()['detail'] == 'invalid_setup_session'
    assert 'secret' not in retry.json()
    activation = activate(api, pending, user='alice-second')
    assert activation.status_code == 403 and activation.json()['detail'] == 'invalid_setup_session'
    assert activate(api, pending).status_code == 200


def test_incorrect_and_previous_step_activation_codes(api):
    pending = enroll(api).json()
    actual = totp.generate_totp(pending['secret'], api.clock[0])
    wrong = str((int(actual) + 1) % 1000000).zfill(6)
    url = f"/enrollments/{pending['credential_id']}/activate"
    response = request(api, 'POST', url, {'totp': wrong})
    assert response.status_code == 403
    api.clock[0] = 1800000030
    assert request(api, 'POST', url, {'totp': actual}).status_code == 403
    assert request(api).json()['state'] == 'PENDING'
    assert activate(api, pending).status_code == 200


@pytest.mark.parametrize('otp', [123456, '12345', '１２３４５６', '123456\n', None])
def test_malformed_otp_is_redacted(api, otp):
    pending = enroll(api).json()
    response = request(api, 'POST', f"/enrollments/{pending['credential_id']}/activate", {'totp': otp})
    assert response.status_code == 422 and response.json() == {'detail': 'invalid_request'}
    assert snapshot(api)['totp_credentials'][0]['last_accepted_step'] is None


def test_pending_cancellation_requires_password_but_not_otp(api):
    enrollment_id = str(uuid4())
    pending = enroll(api, request_id=enrollment_id).json()
    url = f"/{pending['credential_id']}/revoke"
    assert request(api, 'POST', url, {'password': 'wrong-password'}).status_code == 403
    assert revoke(api, pending).status_code == 200
    stored = snapshot(api)['totp_credentials'][0]
    assert stored['state'] == 'REVOKED' and stored['secret_ciphertext'] is None
    assert enroll(api, request_id=enrollment_id).status_code == 410
    assert enroll(api).status_code == 201


def test_active_revocation_requires_password_and_fresh_nonreplayed_totp(api):
    pending = enroll(api).json()
    assert activate(api, pending).status_code == 200
    same_step = revoke(api, pending, active=True)
    assert same_step.status_code == 403 and same_step.json()['detail'] == 'totp_verification_failed'
    assert revoke(api, pending).status_code == 403
    api.clock[0] = 1800000030
    url = f"/{pending['credential_id']}/revoke"
    otp = totp.generate_totp(pending['secret'], api.clock[0])
    assert request(api, 'POST', url, {'password': 'wrong-password', 'totp': otp}).status_code == 403
    request_id = str(uuid4())
    revoked = revoke(api, pending, active=True, request_id=request_id)
    assert revoked.status_code == 200 and revoked.json()['state'] == 'REVOKED'
    original = revoked.json()
    row = snapshot(api)['totp_credentials'][0]
    assert row['last_accepted_step'] == 60000001 and row['secret_ciphertext'] is None
    api.clock[0] += 30
    retry = request(api, 'POST', url, {'password': PASSWORD, 'totp': otp}, request_id=request_id)
    assert retry.status_code == 200 and retry.json() == original
    assert snapshot(api)['totp_credentials'][0]['last_accepted_step'] == 60000001


def test_safe_retries_do_not_repeat_activation_or_disclose_secret_after_activation(api):
    enrollment_id, activation_id = str(uuid4()), str(uuid4())
    pending = enroll(api, request_id=enrollment_id).json()
    assert enroll(api, request_id=enrollment_id).json() == pending
    otp = totp.generate_totp(pending['secret'], api.clock[0])
    active = activate(api, pending, request_id=activation_id)
    assert active.status_code == 200
    api.clock[0] += 60
    retry = request(api, 'POST', f"/enrollments/{pending['credential_id']}/activate",
                    {'totp': otp}, request_id=activation_id)
    assert retry.status_code == 200 and retry.json() == active.json()
    assert enroll(api, request_id=enrollment_id).status_code == 410
    other = activate(api, pending)
    assert other.status_code == 409
    events = snapshot(api)['security_events']
    assert sum(event['event'] == 'TOTP_ACTIVATED' for event in events) == 1
    assert snapshot(api)['totp_credentials'][0]['last_accepted_step'] == 60000000


def test_enrollment_retry_reauthenticates_current_password(api):
    request_id = str(uuid4())
    enroll(api, request_id=request_id).raise_for_status()
    with api.db.write() as conn:
        conn.execute("UPDATE accounts SET password_hash=? WHERE username='alice'",
                     (hash_password('new-synthetic-password'),))
    retry = enroll(api, request_id=request_id)
    assert retry.status_code == 403 and 'secret' not in retry.json()


def test_request_id_conflicts_are_not_a_rate_limit_bypass(api):
    request_id = str(uuid4())
    enroll(api, request_id=request_id).raise_for_status()
    for _ in range(5):
        response = request(api, 'POST', '/enrollments', {'password': 'wrong-password'}, request_id=request_id)
        assert response.status_code == 409
    assert enroll(api).status_code == 429
    assert snapshot(api)['security_rate_limits'][0]['failure_count'] == 5


def test_persistent_account_rate_limit_cooldown_and_other_account_isolation(api):
    for _ in range(5):
        assert request(api, 'POST', '/enrollments', {'password': 'wrong-password'}).status_code == 403
    blocked = enroll(api)
    assert blocked.status_code == 429 and blocked.headers['retry-after'] == '900'
    row = snapshot(api)['security_rate_limits'][0]
    assert row['scope'] == 'CREDENTIAL_MANAGEMENT' and len(row['bucket_key']) == 64
    with TestClient(create_app(Database(api.db.path))) as restarted:
        response = restarted.post('https://testserver' + BASE + '/enrollments', json={'password': PASSWORD},
                                  headers={'Authorization': 'Bearer ' + api.tokens['alice'], 'X-Request-ID': str(uuid4())})
        assert response.status_code == 429 and response.headers['cache-control'] == 'no-store'
    assert enroll(api, user='bob').status_code == 201
    api.clock[0] += 900
    assert enroll(api).status_code == 201
    assert request(api, 'POST', '/enrollments', {'password': 'wrong-password'}).status_code == 403
    assert snapshot(api)['security_rate_limits'][0]['failure_count'] == 1


def test_retries_of_failed_request_count_once_and_otp_failures_share_account_limit(api):
    failed_id = str(uuid4())
    for _ in range(3):
        assert request(api, 'POST', '/enrollments', {'password': 'wrong-password'}, request_id=failed_id).status_code == 403
    assert snapshot(api)['security_rate_limits'][0]['failure_count'] == 1
    pending = enroll(api).json()
    actual = totp.generate_totp(pending['secret'], api.clock[0])
    wrong = str((int(actual) + 1) % 1000000).zfill(6)
    for _ in range(4):
        assert request(api, 'POST', f"/enrollments/{pending['credential_id']}/activate", {'totp': wrong}).status_code == 403
    assert activate(api, pending).status_code == 429
    assert snapshot(api)['totp_credentials'][0]['state'] == 'PENDING'


@pytest.mark.parametrize('same_id', [False, True])
def test_concurrent_enrollment_is_single_credential(api, same_id):
    request_id = str(uuid4()) if same_id else None
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: enroll(api, request_id=request_id), range(2)))
    assert sorted(response.status_code for response in responses) == ([201, 201] if same_id else [201, 409])
    if same_id:
        assert responses[0].json() == responses[1].json()
    assert len(snapshot(api)['totp_credentials']) == 1


def test_concurrent_activation_retry_consumes_step_once(api):
    pending = enroll(api).json()
    request_id = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: activate(api, pending, request_id=request_id), range(2)))
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    assert sum(row['event'] == 'TOTP_ACTIVATED' for row in snapshot(api)['security_events']) == 1


def test_concurrent_revocation_retry_consumes_fresh_step_once(api):
    pending = enroll(api).json()
    activate(api, pending).raise_for_status()
    api.clock[0] = 1800000030
    request_id = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: revoke(api, pending, active=True, request_id=request_id), range(2)))
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    state = snapshot(api)
    assert state['totp_credentials'][0]['last_accepted_step'] == 60000001
    assert sum(row['event'] == 'TOTP_REVOKED' for row in state['security_events']) == 1


@pytest.mark.parametrize('key_value', [None, 'invalid'])
def test_missing_or_invalid_aes_key_fails_closed_without_breaking_status(api, monkeypatch, key_value):
    if key_value is None:
        monkeypatch.delenv(security.KEY_ENV)
    else:
        monkeypatch.setenv(security.KEY_ENV, key_value)
    response = enroll(api)
    assert response.status_code == 503 and response.json() == {'detail': 'totp_service_unavailable'}
    assert snapshot(api)['totp_credentials'] == []
    assert request(api).status_code == 200


@pytest.mark.parametrize('variable', [enrollment.FINGERPRINT_KEY_ENV, enrollment.FINGERPRINT_KEY_ID_ENV])
def test_missing_fingerprint_configuration_fails_closed(api, monkeypatch, variable):
    monkeypatch.delenv(variable)
    assert enroll(api).status_code == 503
    assert snapshot(api)['totp_credentials'] == []
    assert request(api).status_code == 200


@pytest.mark.parametrize('variable,value', [
    (enrollment.FINGERPRINT_KEY_ENV, 'not-base64!'),
    (enrollment.FINGERPRINT_KEY_ENV, base64.b64encode(bytes(16)).decode()),
    (enrollment.FINGERPRINT_KEY_ID_ENV, '../invalid'),
])
def test_invalid_fingerprint_configuration_fails_closed(api, monkeypatch, variable, value):
    monkeypatch.setenv(variable, value)
    assert enroll(api).status_code == 503
    assert snapshot(api)['totp_credentials'] == []


def test_retry_with_unconfigured_fingerprint_key_id_fails_closed(api, monkeypatch):
    request_id = str(uuid4())
    enroll(api, request_id=request_id).raise_for_status()
    before = snapshot(api)
    monkeypatch.setenv(enrollment.FINGERPRINT_KEY_ID_ENV, 'different-key-id')
    response = enroll(api, request_id=request_id)
    assert response.status_code == 503 and 'secret' not in response.json()
    assert snapshot(api) == before


def test_secret_retries_and_active_revocation_fail_closed_on_wrong_aes_key(api, monkeypatch):
    request_id = str(uuid4())
    pending = enroll(api, request_id=request_id).json()
    monkeypatch.setenv(security.KEY_ENV, base64.b64encode(bytes(reversed(range(32)))).decode())
    assert enroll(api, request_id=request_id).status_code == 503
    assert activate(api, pending).status_code == 503
    monkeypatch.setenv(security.KEY_ENV, base64.b64encode(bytes(range(32))).decode())
    assert activate(api, pending).status_code == 200
    api.clock[0] = 1800000030
    monkeypatch.delenv(security.KEY_ENV)
    assert revoke(api, pending, active=True).status_code == 503
    assert request(api).json()['state'] == 'ACTIVE'


def test_pending_cancellation_can_clear_secret_without_aes_key(api, monkeypatch):
    pending = enroll(api).json()
    monkeypatch.delenv(security.KEY_ENV)
    assert revoke(api, pending).status_code == 200
    assert snapshot(api)['totp_credentials'][0]['secret_ciphertext'] is None


def test_no_secret_password_otp_or_access_token_leaks_into_records_or_logs(api, caplog):
    pending = enroll(api).json()
    otp = totp.generate_totp(pending['secret'], api.clock[0])
    assert activate(api, pending).status_code == 200
    with api.db.read() as conn:
        dump = '\n'.join(conn.iterdump())
        records = [dict(row) for row in conn.execute('SELECT * FROM security_request_records')]
    for sensitive in [pending['secret'], PASSWORD, api.tokens['alice']]:
        assert sensitive not in dump and sensitive not in caplog.text
    assert totp.decode_base32(pending['secret']).hex().upper() not in dump
    for record in records:
        metadata = json.loads(record['response'])
        assert 'secret' not in metadata['body'] and 'totp' not in metadata['body']
        assert record['response_ciphertext'] is None and record['response_nonce'] is None
        assert record['payload_hash'] != digest(PASSWORD)
    assert otp not in caplog.text
    invalid = request(api, 'POST', '/enrollments', {'password': PASSWORD * 20})
    assert invalid.status_code == 422 and PASSWORD not in invalid.text


@pytest.mark.parametrize('operation', ['enroll', 'activate', 'revoke'])
def test_idempotency_write_failure_rolls_back_lifecycle_and_activation_step(api, operation):
    pending = None
    if operation != 'enroll':
        pending = enroll(api).json()
    if operation == 'revoke':
        activate(api, pending).raise_for_status()
        api.clock[0] = 1800000030
    before = snapshot(api)
    with api.db.write() as conn:
        conn.execute("CREATE TRIGGER fail_request_record BEFORE INSERT ON security_request_records "
                     "BEGIN SELECT RAISE(ABORT, 'private failure text'); END")
    response = enroll(api) if operation == 'enroll' else (
        activate(api, pending) if operation == 'activate' else revoke(api, pending, active=True))
    assert response.status_code == 409 and response.json() == {'detail': 'resource_conflict'}
    assert snapshot(api) == before


def test_https_required_and_untrusted_forwarded_header_is_not_accepted(api):
    assert request(api, https=False).status_code == 426
    response = enroll(api, https=False, extra_headers={'X-Forwarded-Proto': 'https'})
    assert response.status_code == 426 and snapshot(api)['totp_credentials'] == []


def test_unexpected_errors_are_redacted_and_transaction_is_rolled_back(api, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise RuntimeError(TEST_SECRET + PASSWORD)

    monkeypatch.setattr(enrollment.credentials, 'create_pending_credential', fail)
    response = enroll(api)
    assert response.status_code == 500 and response.json() == {'detail': 'internal_error'}
    assert TEST_SECRET not in caplog.text and PASSWORD not in caplog.text
    assert snapshot(api)['totp_credentials'] == []
