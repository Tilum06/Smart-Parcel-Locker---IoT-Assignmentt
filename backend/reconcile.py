"""Local, audited recovery after an operator checks empty, closed lockers."""
from .state import BusinessError, log


def reconcile_empty_lockers(db, actor_id, locker_ids, *, confirmed_empty_closed=False):
    if not confirmed_empty_closed:
        raise BusinessError(409, 'physical_inspection_required')
    ids = tuple(dict.fromkeys(locker_ids))
    if not ids or any(locker not in ('L01', 'L02') for locker in ids):
        raise BusinessError(422, 'invalid_locker')
    with db.write() as conn:
        if not conn.execute("SELECT 1 FROM accounts WHERE id=? AND role='ADMIN'", (actor_id,)).fetchone():
            raise BusinessError(403, 'admin_required')
        from .admin_control import initialize
        initialize(conn)
        # Validate the entire batch before changing anything.
        for locker in ids:
            row = conn.execute('SELECT state,online FROM lockers WHERE id=?', (locker,)).fetchone()
            if not row:
                raise BusinessError(404, 'locker_not_found')
            # Offline recovery is allowed after explicit physical inspection.
            # Keep online unchanged: allocation still waits for fresh hardware status.
            if row['state'] not in ('UNKNOWN', 'MAINTENANCE', 'AVAILABLE'):
                raise BusinessError(409, 'locker_not_recoverable')
            if conn.execute("SELECT 1 FROM transactions t JOIN parcels p ON p.id=t.parcel_id "
                            "WHERE t.locker_id=? AND p.status IN ('STORED','PICKUP_PENDING')", (locker,)).fetchone():
                raise BusinessError(409, 'stored_parcel_requires_reconciliation')
            if conn.execute("SELECT 1 FROM admin_commands WHERE locker_id=? AND status='PENDING'", (locker,)).fetchone():
                raise BusinessError(409, 'command_pending')
            if conn.execute("SELECT 1 FROM commands c JOIN transactions t ON t.id=c.transaction_id "
                            "WHERE t.locker_id=? AND t.active=1 AND c.status='PENDING'", (locker,)).fetchone():
                raise BusinessError(409, 'command_pending')
            if conn.execute("SELECT 1 FROM transactions WHERE locker_id=? AND active=1 "
                            "AND (status!='EXCEPTION' OR kind!='DEPOSIT')", (locker,)).fetchone():
                raise BusinessError(409, 'transaction_not_recoverable')
        for locker in ids:
            for tx in conn.execute('SELECT * FROM transactions WHERE locker_id=? AND active=1', (locker,)).fetchall():
                parcel = conn.execute('SELECT status FROM parcels WHERE id=?', (tx['parcel_id'],)).fetchone()
                if parcel['status'] != 'EXCEPTION':
                    raise BusinessError(409, 'parcel_not_recoverable')
                conn.execute("UPDATE transactions SET status='CANCELLED',active=0 WHERE id=?", (tx['id'],))
                conn.execute("UPDATE parcels SET status='CANCELLED' WHERE id=?", (tx['parcel_id'],))
                log(conn, tx['parcel_id'], tx['id'], locker,
                    f'MANUAL_DEPOSIT_CANCELLED:actor={actor_id}', 'EXCEPTION', 'CANCELLED')
            old = conn.execute('SELECT state FROM lockers WHERE id=?', (locker,)).fetchone()[0]
            conn.execute("UPDATE lockers SET state='AVAILABLE' WHERE id=?", (locker,))
            log(conn, None, None, locker, f'MANUAL_EMPTY_CLOSED_RECONCILE:actor={actor_id}', old, 'AVAILABLE')
    return ids
