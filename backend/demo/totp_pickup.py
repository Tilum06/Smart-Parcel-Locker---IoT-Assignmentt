"""Explicit in-process demo: temporary DB/accounts/keys, HTTPS TestClient, mock device.

Nothing is added to the production HTTP surface. This does not test a real TLS
connection, Android phone or ESP32. No token, OTP, secret or password is printed.
Run: python -m backend.demo.totp_pickup --locker L02
"""
import argparse
import base64
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import kiosk_pickup, security, totp, totp_enrollment
from backend.auth import hash_password
from backend.db import Database
from backend.main import create_app
from backend.tests.mock_device import MockDeviceAdapter


def run(locker_id: str = 'L02') -> None:
    print('IN-PROCESS SIMULATION: temporary database, synthetic accounts/keys, simulated clock/device.')
    # Isolated demo only: never generate replacement keys for a persistent backend.
    config = {
        security.KEY_ENV: base64.b64encode(secrets.token_bytes(32)).decode(),
        security.KEY_ID_ENV: 'ephemeral-simulation-aes',
        totp_enrollment.FINGERPRINT_KEY_ENV: base64.b64encode(secrets.token_bytes(32)).decode(),
        totp_enrollment.FINGERPRINT_KEY_ID_ENV: 'ephemeral-simulation-mac',
    }
    password = secrets.token_urlsafe(24)
    clock = [int(time.time())]
    with TemporaryDirectory(prefix='locker-totp-') as directory, patch.dict(os.environ, config):
        db = Database(str(Path(directory) / 'simulation.sqlite3'))
        db.initialize()
        with db.write() as conn:
            room = conn.execute("INSERT INTO rooms(room_code) VALUES ('001')").lastrowid
            resident = conn.execute("INSERT INTO residents(room_id,phone) VALUES (?,'0000000001')", (room,)).lastrowid
            hashed = hash_password(password)
            conn.execute("INSERT INTO accounts(username,password_hash,role,resident_id) VALUES ('sim-resident',?,'RESIDENT',?)", (hashed, resident))
            conn.execute("INSERT INTO accounts(username,password_hash,role) VALUES ('sim-kiosk',?,'KIOSK')", (hashed,))
        with TestClient(create_app(db), base_url='https://testserver') as client, \
                patch.object(totp_enrollment, 'now_seconds', lambda: clock[0]), \
                patch.object(kiosk_pickup, 'now_seconds', lambda: clock[0]):
            MockDeviceAdapter.connect(db)

            def request(path, body=None, token=None, *, method='POST', pickup_token=None):
                headers = {'X-Request-ID': str(uuid4())}
                if token:
                    headers['Authorization'] = 'Bearer ' + token
                if pickup_token:
                    headers['X-Pickup-Token'] = pickup_token
                response = client.request(method, '/api/v1' + path, json=body, headers=headers)
                if response.status_code not in (200, 201):
                    raise RuntimeError(f'Simulation API failed ({response.status_code}): {path}')
                return response.json()

            resident_token = request('/auth/login', {'username': 'sim-resident', 'password': password})['access_token']
            kiosk_token = request('/auth/login', {'username': 'sim-kiosk', 'password': password})['access_token']
            pending = request('/me/totp/enrollments', {'password': password}, resident_token)
            request(f"/me/totp/enrollments/{pending['credential_id']}/activate",
                    {'totp': totp.generate_totp(pending['secret'], clock[0])}, resident_token)
            for _ in range(2):
                item = request('/deposits', {'room_code': '001', 'recipient_phone': '0000000001', 'parcel_size': 'S'}, kiosk_token)
                device = MockDeviceAdapter(db, item)
                device.cycle()
                request(f"/deposits/{item['parcel_id']}/confirm", token=kiosk_token)
                device.apply('LOCK')
            parcels = request('/parcels', token=resident_token, method='GET')
            assert len(parcels) == 2 and all(parcel['status'] == 'STORED' for parcel in parcels)
            print('Resident notification source: 2 STORED parcels at L01/L02.')
            # Advance only the simulated security clock past the consumed activation step.
            clock[0] = (clock[0] // 30 + 1) * 30 + 1
            grant = request('/kiosk/totp/verify', {'room_code': '001', 'totp': totp.generate_totp(pending['secret'], clock[0])}, kiosk_token)
            selected = next(parcel for parcel in grant['parcels'] if parcel['locker_id'] == locker_id)
            print('Room + resident TOTP verified. Parcel choices: L01, L02.')
            proof = {key: grant[key] for key in ('authorization_id', 'authorization_token')}
            item = request('/kiosk/pickups', proof | {'parcel_id': selected['parcel_id']}, kiosk_token)
            print(f'Selected {locker_id}: {item["status"]}; durable UNLOCK intent created.')
            state = request(f"/kiosk/pickups/{item['transaction_id']}/confirm", proof, kiosk_token)
            assert state['completed'] is False
            print('User confirmation alone: completed=False.')
            device = MockDeviceAdapter(db, item)
            device.cycle()
            state = request(f"/kiosk/pickups/{item['transaction_id']}", token=kiosk_token, method='GET', pickup_token=grant['authorization_token'])
            assert state['completed'] is False
            print('UNLOCK_APPLIED + OPEN -> CLOSED: completed=False until LOCK_APPLIED.')
            device.apply('LOCK')
            state = request(f"/kiosk/pickups/{item['transaction_id']}", token=kiosk_token, method='GET', pickup_token=grant['authorization_token'])
            assert state['completed'] is True
            print('LOCK_APPLIED and existing evidence checks: completed=True.')
            parcels = request('/parcels', token=resident_token, method='GET')
            assert sum(parcel['status'] == 'STORED' for parcel in parcels) == 1
            print('Other parcel remains STORED. No real hardware was controlled.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--locker', choices=('L01', 'L02'), default='L02')
    run(parser.parse_args().locker)
