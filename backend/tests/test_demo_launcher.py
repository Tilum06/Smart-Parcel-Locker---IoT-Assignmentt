"""Launcher checks use temporary databases; never attach hardware or a real broker."""
import os
from pathlib import Path
import sqlite3
import sys

import pytest

from backend.db import Database, SCHEMA_VERSION
from backend import run_demo


def snapshot(path):
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {name: conn.execute('SELECT * FROM "' + name + '" ORDER BY rowid').fetchall() for name in tables}


@pytest.fixture
def clear_security(monkeypatch):
    for key in run_demo.SECURITY_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_v2_prepare_keeps_existing_rows_and_account_ids(system):
    db, _, _ = system
    before = snapshot(db.path)
    info = run_demo.inspect_database(Path(db.path))
    admin, kiosk = run_demo.prepare_database(Path(db.path))
    assert admin == info['admins'][0][0] and kiosk == info['kiosks'][0][0]
    assert snapshot(db.path) == before
    with db.read() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION


def test_new_local_kiosk_keeps_original_admin(tmp_path):
    path = tmp_path / 'existing.sqlite3'
    db = Database(str(path))
    db.initialize()
    with db.write() as conn:
        conn.execute("INSERT INTO accounts(id,username,password_hash,role) VALUES (1,'existing-admin','unchanged-hash','ADMIN')")
    admin, kiosk = run_demo.prepare_database(path)
    assert admin == 1 and kiosk != admin
    assert run_demo.prepare_database(path) == (admin, kiosk)
    with db.read() as conn:
        assert conn.execute('SELECT password_hash FROM accounts WHERE id=1').fetchone()[0] == 'unchanged-hash'


def test_backup_includes_committed_wal_content(tmp_path):
    path = tmp_path / 'wal.sqlite3'
    db = Database(str(path))
    db.initialize()
    conn = db.connect()
    try:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute("INSERT INTO rooms(room_code) VALUES ('009')")
        backup = run_demo.backup_database(path)
        assert snapshot(backup) == snapshot(path)
        assert backup != path
    finally:
        conn.close()


def test_rejects_unknown_newer_schema_without_changes(tmp_path):
    path = tmp_path / 'newer.sqlite3'
    with sqlite3.connect(path) as conn:
        conn.execute('PRAGMA user_version=99')
    with pytest.raises(ValueError, match='unsupported'):
        run_demo.inspect_database(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 99


def test_generated_keys_survive_restart_without_replacement(tmp_path, clear_security, monkeypatch):
    info = dict(encryption_ids=[], fingerprint_ids=[], rate_count=0)
    path = tmp_path / '.env.demo'
    run_demo.prepare_security(info, path)
    original = path.read_bytes()
    configured = {key: os.environ[key] for key in run_demo.SECURITY_KEYS}
    for key in run_demo.SECURITY_KEYS:
        monkeypatch.delenv(key)
    run_demo.prepare_security(info, path)
    assert path.read_bytes() == original
    assert all(os.environ[key] == value for key, value in configured.items())


def test_existing_security_data_never_generates_replacement_keys(tmp_path, clear_security):
    path = tmp_path / '.env.demo'
    info = dict(encryption_ids=['original-key'], fingerprint_ids=[], rate_count=0)
    with pytest.raises(ValueError, match='original four'):
        run_demo.prepare_security(info, path)
    assert not path.exists()


def test_rate_limit_data_also_requires_original_configuration(tmp_path, clear_security):
    with pytest.raises(ValueError, match='original four'):
        run_demo.prepare_security(dict(encryption_ids=[], fingerprint_ids=[], rate_count=1), tmp_path / '.env.demo')


def test_check_is_read_only_and_does_not_start_server(system, monkeypatch, capsys):
    db, _, _ = system
    before = snapshot(db.path)
    monkeypatch.setattr(sys, 'argv', ['run_demo', '--check', '--database', db.path])
    monkeypatch.setattr(run_demo.getpass, 'getpass', lambda _: pytest.fail('must not prompt'))
    monkeypatch.setattr(run_demo, 'backup_database', lambda _: pytest.fail('must not back up or mutate'))
    assert run_demo.main() == 0
    assert snapshot(db.path) == before
    assert 'CHECK OK' in capsys.readouterr().out


def test_launcher_uses_one_process_and_explicit_db_not_stale_env(system, tmp_path, monkeypatch, clear_security):
    import uvicorn
    db, _, _ = system
    before = snapshot(db.path)
    monkeypatch.setattr(sys, 'argv', ['run_demo', '--database', db.path, '--serial-port', 'COM10'])
    monkeypatch.setattr(run_demo, 'SECURITY_FILE', tmp_path / '.env.demo')
    monkeypatch.setenv('LOCKER_DB_PATH', str(tmp_path / 'wrong-v1.sqlite3'))
    monkeypatch.setenv('COREIOT_ACCESS_TOKEN', 'synthetic-test-token')
    monkeypatch.delenv('LOCKER_COREIOT_ADMIN_ACCOUNT_ID', raising=False)
    monkeypatch.delenv('LOCKER_KIOSK_ACCOUNT_ID', raising=False)
    # Track launcher environment changes so pytest restores them after the test.
    for key in ('LOCKER_GATEWAY_ENABLED', 'LOCKER_SERIAL_PORT'):
        monkeypatch.setenv(key, os.getenv(key, ''))
    seen = []
    monkeypatch.setattr(uvicorn, 'run', lambda *a, **kw: seen.append((a, kw)))
    assert run_demo.main() == 0
    assert seen[0][0] == ('backend.main:app',)
    assert seen[0][1]['workers'] == 1
    assert os.environ['LOCKER_DB_PATH'] == str(Path(db.path).resolve())
    assert os.environ['LOCKER_SERIAL_PORT'] == 'COM10'
    assert snapshot(db.path) == before
    assert not (tmp_path / 'wrong-v1.sqlite3').exists()
