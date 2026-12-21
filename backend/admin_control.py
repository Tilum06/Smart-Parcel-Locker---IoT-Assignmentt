"""Audited maintenance commands, separate from parcel transactions."""
import uuid

from .state import BusinessError, log, transition


def initialize(conn):
    conn.execute('CREATE TABLE IF NOT EXISTS admin_commands ('
                 'id TEXT PRIMARY KEY, rpc_key TEXT NOT NULL UNIQUE, '
                 'actor_id INTEGER NOT NULL REFERENCES accounts(id), '
                 'locker_id TEXT NOT NULL REFERENCES lockers(id), '
                 "action TEXT NOT NULL CHECK(action IN ('UNLOCK','LOCK')), "
                 "status TEXT NOT NULL CHECK(status IN ('PENDING','APPLIED','ERROR')), "
                 'created_at REAL NOT NULL)')


def authorize(conn, actor_id, rpc_id, locker_id, action, now):
    actor = conn.execute("SELECT id FROM accounts WHERE id=? AND role='ADMIN'", (actor_id,)).fetchone()
    if not actor:
        raise BusinessError(403, 'admin_not_provisioned')
    key = f'{actor_id}:{rpc_id}'
    old = conn.execute('SELECT * FROM admin_commands WHERE rpc_key=?', (key,)).fetchone()
    if old:
        if old['locker_id'] != locker_id or old['action'] != action:
            raise BusinessError(409, 'rpc_payload_conflict')
        return dict(old), False
    locker = conn.execute('SELECT * FROM lockers WHERE id=?', (locker_id,)).fetchone()
    if not locker or not locker['online']:
        raise BusinessError(409, 'device_offline')
    if conn.execute('SELECT 1 FROM transactions WHERE locker_id=? AND active=1', (locker_id,)).fetchone():
        raise BusinessError(409, 'locker_busy')
    if locker['state'] not in ('AVAILABLE', 'MAINTENANCE'):
        raise BusinessError(409, 'locker_not_empty_or_unavailable')
    if conn.execute("SELECT 1 FROM admin_commands WHERE locker_id=? AND status='PENDING'", (locker_id,)).fetchone():
        raise BusinessError(409, 'command_pending')
    if locker['state'] == 'AVAILABLE':
        transition(conn, 'lockers', locker_id, 'MAINTENANCE', None, None, locker_id)
    command_id = uuid.uuid4().hex
    conn.execute('INSERT INTO admin_commands VALUES (?,?,?,?,?,?,?)',
                 (command_id, key, actor_id, locker_id, action, 'PENDING', now))
    log(conn, None, None, locker_id, f'ADMIN_{action}_INTENT:{command_id}:actor={actor_id}')
    return dict(id=command_id, locker_id=locker_id, action=action, status='PENDING'), True


def finish(conn, command_id, status):
    row = conn.execute("SELECT * FROM admin_commands WHERE id=? AND status='PENDING'", (command_id,)).fetchone()
    if row:
        conn.execute('UPDATE admin_commands SET status=? WHERE id=?', (status, command_id))
        log(conn, None, None, row['locker_id'], f"ADMIN_{row['action']}_{status}:{command_id}")
