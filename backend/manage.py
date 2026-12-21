"""Run from repository root: python -m backend.manage --help."""
import argparse
import getpass
import os
from .auth import hash_password
from .db import Database, SCHEMA_VERSION


def main() -> None:
    parser = argparse.ArgumentParser(description='Phase 1 database administration')
    parser.add_argument('--db', default=os.getenv('LOCKER_DB_PATH', 'backend/data/locker.sqlite3'))
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('init')
    account = sub.add_parser('create-account')
    account.add_argument('--username', required=True)
    account.add_argument('--role', choices=['ADMIN', 'KIOSK'], required=True)
    sub.add_parser('demo', help='Create fake room 001 and resident; asks for a password')
    recovery = sub.add_parser('reconcile-empty', help='Cancel failed deposits after physical inspection; preserves history')
    recovery.add_argument('--locker', choices=['L01', 'L02'], action='append', required=True)
    recovery.add_argument('--admin-id', type=int, required=True)
    recovery.add_argument('--confirm-empty-closed', action='store_true', required=True)
    args = parser.parse_args()
    db = Database(args.db)
    if args.action == 'reconcile-empty':
        from pathlib import Path
        from .run_demo import backup_database
        print(f'Backup: {backup_database(Path(args.db).resolve())}')
    db.initialize()
    if args.action == 'reconcile-empty':
        from .reconcile import reconcile_empty_lockers
        from .state import BusinessError
        try:
            ids = reconcile_empty_lockers(db, args.admin_id, args.locker,
                                         confirmed_empty_closed=args.confirm_empty_closed)
        except BusinessError as exc:
            parser.error(exc.code)
        print(f'AVAILABLE: {", ".join(ids)}. Failed deposit history retained as CANCELLED.')
        print('Restart Backend/Gateway and return Central to Home before a new deposit.')
        return
    if args.action == 'init':
        print(f'Schema v{SCHEMA_VERSION} initialized; existing data retained. Liveness requires trusted integration.')
        return
    password = getpass.getpass('Password (at least 12 characters): ')
    if len(password) < 12 or len(password) > 128:
        parser.error('Password must be 12–128 characters')
    if password != getpass.getpass('Repeat password: '):
        parser.error('Passwords differ')
    with db.write() as conn:
        if args.action == 'create-account':
            created = conn.execute('INSERT INTO accounts(username,password_hash,role) VALUES (?,?,?)',
                                   (args.username, hash_password(password), args.role))
            account_id = created.lastrowid
        else:
            conn.execute("INSERT OR IGNORE INTO rooms(room_code) VALUES ('001')")
            room_id = conn.execute("SELECT id FROM rooms WHERE room_code='001'").fetchone()[0]
            cursor = conn.execute('INSERT INTO residents(room_id,phone) VALUES (?,?)', (room_id, '0000000001'))
            conn.execute('INSERT INTO accounts(username,password_hash,role,resident_id) VALUES (?,?,?,?)',
                         ('demo-resident', hash_password(password), 'RESIDENT', cursor.lastrowid))
    if args.action == 'create-account':
        print(f'Created {args.role} account id={account_id}. Lockers remain offline.')
    else:
        print('Created account. Demo phone is synthetic; lockers remain offline.')


if __name__ == '__main__':
    main()
