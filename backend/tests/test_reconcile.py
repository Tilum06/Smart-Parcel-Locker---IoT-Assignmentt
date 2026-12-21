import sqlite3

import pytest

from backend import admin_control
from backend.db import Database, SCHEMA, MIGRATION_V2, MIGRATION_V3
from backend.reconcile import reconcile_empty_lockers
from backend.schemas import DepositInput
from backend.services import allocate
from backend.state import BusinessError


def failed_deposit(db):
    with db.write() as conn:
        admin_control.initialize(conn)
        actor = conn.execute("SELECT id FROM accounts WHERE role='ADMIN'").fetchone()[0]
        result = allocate(conn, DepositInput(room_code='001', recipient_phone='0000000001', parcel_size='S'))
        conn.execute("UPDATE commands SET status='ERROR' WHERE transaction_id=?", (result['transaction_id'],))
        conn.execute("UPDATE transactions SET status='EXCEPTION' WHERE id=?", (result['transaction_id'],))
        conn.execute("UPDATE parcels SET status='EXCEPTION' WHERE id=?", (result['parcel_id'],))
        conn.execute("UPDATE lockers SET state='UNKNOWN' WHERE id='L01'")
        return actor, result


def test_cancel_failed_deposit_preserves_history_and_allows_new_allocation(system):
    db, _, _ = system
    actor, result = failed_deposit(db)
    reconcile_empty_lockers(db, actor, ['L01', 'L02'], confirmed_empty_closed=True)
    with db.write() as conn:
        assert tuple(conn.execute('SELECT status,active FROM transactions WHERE id=?',
                                 (result['transaction_id'],)).fetchone()) == ('CANCELLED', 0)
        assert conn.execute('SELECT status FROM parcels WHERE id=?', (result['parcel_id'],)).fetchone()[0] == 'CANCELLED'
        assert conn.execute('SELECT status FROM commands WHERE transaction_id=?', (result['transaction_id'],)).fetchone()[0] == 'ERROR'
        assert conn.execute("SELECT count(*) FROM event_logs WHERE event LIKE 'MANUAL_DEPOSIT_CANCELLED:%'").fetchone()[0] == 1
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
        new = allocate(conn, DepositInput(room_code='001', recipient_phone='0000000001', parcel_size='S'))
        assert new['locker_id'] == 'L01' and new['transaction_id'] != result['transaction_id']


@pytest.mark.parametrize('blocker', ['inspection', 'actor', 'pending', 'pickup', 'stored'])
def test_reconcile_rejects_unsafe_batch_without_changes(system, blocker):
    db, _, _ = system
    actor, result = failed_deposit(db)
    with db.write() as conn:
        if blocker == 'pending':
            conn.execute("UPDATE commands SET status='PENDING'")
        if blocker == 'pickup':
            conn.execute("UPDATE transactions SET kind='PICKUP'")
        if blocker == 'stored':
            conn.execute("UPDATE parcels SET status='STORED'")
    with pytest.raises(BusinessError):
        reconcile_empty_lockers(db, -1 if blocker == 'actor' else actor, ['L01', 'L02'],
                                confirmed_empty_closed=blocker != 'inspection')
    with db.read() as conn:
        assert tuple(conn.execute('SELECT status,active FROM transactions WHERE id=?',
                                 (result['transaction_id'],)).fetchone()) == ('EXCEPTION', 1)
        assert conn.execute("SELECT state FROM lockers WHERE id='L01'").fetchone()[0] == 'UNKNOWN'


def test_offline_recovery_does_not_fabricate_liveness_or_change_boot(system):
    db, _, _ = system
    actor, _ = failed_deposit(db)
    with db.write() as conn:
        conn.execute("UPDATE lockers SET online=0,boot_id='old-boot'")
    reconcile_empty_lockers(db, actor, ['L01', 'L02'], confirmed_empty_closed=True)
    with db.write() as conn:
        assert [tuple(r) for r in conn.execute('SELECT state,online,boot_id FROM lockers')] == [
            ('AVAILABLE', 0, 'old-boot'), ('AVAILABLE', 0, 'old-boot')]
        with pytest.raises(BusinessError, match='no_suitable_locker'):
            allocate(conn, DepositInput(room_code='001', recipient_phone='0000000001', parcel_size='S'))


def test_v3_migration_preserves_references_indexes_triggers_and_rolls_back(tmp_path, monkeypatch):
    db = Database(str(tmp_path / 'v3.sqlite3'))
    with db.write() as conn:
        for schema in (SCHEMA, MIGRATION_V2, MIGRATION_V3):
            for statement in schema.split(';'):
                if statement.strip():
                    conn.execute(statement)
        conn.execute('PRAGMA user_version=3')
        conn.execute("INSERT INTO rooms VALUES (1,'001')")
        conn.execute("INSERT INTO residents VALUES (1,1,'0000000001')")
        conn.execute("INSERT INTO parcels VALUES ('p',1,'S','EXCEPTION',0)")
        conn.execute("INSERT INTO transactions(id,parcel_id,locker_id,kind,status,active,created_at) VALUES ('t','p','L01','DEPOSIT','EXCEPTION',1,0)")
        conn.execute("INSERT INTO commands VALUES ('c','t','UNLOCK','ERROR',0)")
        conn.execute('CREATE INDEX custom_tx_kind ON transactions(kind)')
        conn.execute('CREATE TABLE audit_marker (value TEXT)')
        conn.execute("CREATE TRIGGER custom_tx_audit AFTER UPDATE ON transactions BEGIN INSERT INTO audit_marker VALUES (new.status); END")
    migrate = Database._migrate_v4
    def fail_after_rebuild(conn):
        migrate(conn)
        raise RuntimeError('injected migration failure')
    monkeypatch.setattr(Database, '_migrate_v4', staticmethod(fail_after_rebuild))
    with pytest.raises(RuntimeError, match='injected'):
        db.initialize()
    with db.read() as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 3
        assert conn.execute("SELECT count(*) FROM commands WHERE transaction_id='t'").fetchone()[0] == 1
    monkeypatch.undo()
    db.initialize()
    with db.write() as conn:
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
        conn.execute("UPDATE transactions SET status='CANCELLED',active=0 WHERE id='t'")
        assert conn.execute('SELECT value FROM audit_marker').fetchone()[0] == 'CANCELLED'
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='custom_tx_kind'").fetchone()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE transactions SET active=1 WHERE id='t'")
