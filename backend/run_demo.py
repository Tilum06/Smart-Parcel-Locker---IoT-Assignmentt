"""One-process demo launcher. Upgrade the existing DB forward; never reset lockers."""
import argparse
import base64
from contextlib import closing
from datetime import datetime, timezone
import getpass
import importlib.util
import os
from pathlib import Path
import secrets
import sqlite3
import sys

from .auth import hash_password
from .db import Database, SCHEMA_VERSION

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / 'backend/data/locker.sqlite3'
SECURITY_FILE = ROOT / '.env.demo'
SECURITY_KEYS = ('LOCKER_TOTP_ENCRYPTION_KEY', 'LOCKER_TOTP_ENCRYPTION_KEY_ID',
                 'LOCKER_SECURITY_FINGERPRINT_KEY', 'LOCKER_SECURITY_FINGERPRINT_KEY_ID')


def inspect_database(path):
    """No implicit SQLite file creation, no private field values in the result."""
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        version = conn.execute('PRAGMA user_version').fetchone()[0]
        if not 1 <= version <= SCHEMA_VERSION:
            raise ValueError(f'Database schema {version} is unsupported; expected 1..{SCHEMA_VERSION}.')
        result = {'version': version,
                  'admins': conn.execute("SELECT id,username FROM accounts WHERE role='ADMIN' ORDER BY id").fetchall(),
                  'kiosks': conn.execute("SELECT id,username FROM accounts WHERE role='KIOSK' ORDER BY id").fetchall()}
        if version >= 2:
            result['encryption_ids'] = [r[0] for r in conn.execute(
                'SELECT DISTINCT encryption_key_id FROM totp_credentials WHERE secret_ciphertext IS NOT NULL')]
            result['fingerprint_ids'] = [r[0] for r in conn.execute(
                'SELECT DISTINCT fingerprint_key_id FROM security_request_records')]
            # Rate-limit bucket identifiers also depend on the original fingerprint key.
            result['rate_count'] = conn.execute('SELECT count(*) FROM security_rate_limits').fetchone()[0]
        else:
            result.update(encryption_ids=[], fingerprint_ids=[], rate_count=0)
        return result


def backup_database(path):
    backup_dir = path.parent / 'backups'
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
    target = backup_dir / f'{path.stem}-before-demo-{stamp}.sqlite3'
    # SQLite backup includes committed WAL content; copying the main file alone does not.
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as source:
        with closing(sqlite3.connect(target)) as destination:
            source.backup(destination)
    return target


def load_security_file(path):
    result = {}
    if path.exists():
        for raw in path.read_text(encoding='utf-8').splitlines():
            if not raw.strip() or raw.lstrip().startswith('#'):
                continue
            key, separator, value = raw.partition('=')
            if not separator or key.strip() not in SECURITY_KEYS or key.strip() in result:
                raise ValueError('Invalid .env.demo configuration. Expected security KEY=value entries only.')
            result[key.strip()] = value.strip()
    return result


def prepare_security(info, path=SECURITY_FILE):
    saved = load_security_file(path)
    configured = {key: os.getenv(key) or saved.get(key) for key in SECURITY_KEYS}
    if saved and not all(configured.values()):
        raise ValueError('Incomplete .env.demo file. Restore its original key configuration; no keys were replaced.')
    needed_old_keys = bool(info['encryption_ids'] or info['fingerprint_ids'] or info['rate_count'])
    if needed_old_keys and not all(configured.values()):
        raise ValueError('Existing security data requires the original four security key/ID variables. '
                         'Restore them from your existing deployment; no replacement keys were generated.')
    if not needed_old_keys:
        for key, key_id in ((SECURITY_KEYS[0], SECURITY_KEYS[1]), (SECURITY_KEYS[2], SECURITY_KEYS[3])):
            if bool(configured[key]) != bool(configured[key_id]):
                raise ValueError(f'Configure both {key} and {key_id}, or leave both unset.')
            if not configured[key]:
                configured[key] = base64.b64encode(secrets.token_bytes(32)).decode('ascii')
                configured[key_id] = 'demo-' + secrets.token_hex(8)
    for key_id, stored in ((SECURITY_KEYS[1], info['encryption_ids']),
                           (SECURITY_KEYS[3], info['fingerprint_ids'])):
        if any(value != configured[key_id] for value in stored):
            raise ValueError('Security key ID does not match existing data; restore the original configuration.')
    if configured[SECURITY_KEYS[0]] == configured[SECURITY_KEYS[2]]:
        raise ValueError('Encryption and fingerprint keys must be separate.')
    # Validate with the existing implementation; never print key material.
    previous = {key: os.environ.get(key) for key in SECURITY_KEYS}
    os.environ.update(configured)
    try:
        from .security import _load_key
        from .totp_enrollment import _mac_key
        _load_key()
        _mac_key()
    except ValueError:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        raise ValueError('Invalid security key configuration; no values were logged.') from None
    # Persist only generated keys. Externally supplied keys remain externally managed.
    generated = {key: value for key, value in configured.items() if not previous[key]}
    if generated and not path.exists():
        with path.open('x', encoding='utf-8') as stream:
            stream.write('# Local demo security keys. Keep this file across restarts. Never commit/share.\n')
            for key in SECURITY_KEYS:
                if key in generated:
                    stream.write(key + '=' + generated[key] + '\n')


def prepare_database(path, admin_id=None, kiosk_id=None):
    db = Database(str(path))
    db.initialize()  # Forward-only migration; existing rows and credential keys are retained.
    with db.write() as conn:
        admin = conn.execute("SELECT id FROM accounts WHERE role='ADMIN' "
                             'AND (? IS NULL OR id=?) ORDER BY id LIMIT 1', (admin_id, admin_id)).fetchone()
        if not admin:
            raise ValueError('No matching ADMIN account. Create one with backend.manage create-account first.')
        kiosk = conn.execute("SELECT id FROM accounts WHERE role='KIOSK' "
                             'AND (? IS NULL OR id=?) ORDER BY id LIMIT 1', (kiosk_id, kiosk_id)).fetchone()
        if not kiosk and kiosk_id is not None:
            raise ValueError('Configured KIOSK account ID is invalid.')
        if not kiosk:
            # This account represents the local trusted Serial service, never a resident.
            # Its random password is never logged, returned or sent to an ESP32.
            kiosk_id = conn.execute('INSERT INTO accounts(username,password_hash,role) VALUES (?,?,?)',
                                    ('serial-service-' + secrets.token_hex(6),
                                     hash_password(secrets.token_urlsafe(32)), 'KIOSK')).lastrowid
        else:
            kiosk_id = kiosk[0]
        return admin[0], kiosk_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Read-only check; no prompts, DB writes or hardware I/O')
    parser.add_argument('--serial-port', default='COM10')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--database', type=Path, default=DEFAULT_DB)
    parser.add_argument('--ssl-certfile', default=os.getenv('LOCKER_SSL_CERTFILE'))
    parser.add_argument('--ssl-keyfile', default=os.getenv('LOCKER_SSL_KEYFILE'))
    args = parser.parse_args()
    path = args.database.resolve()
    try:
        for module in ('uvicorn', 'serial', 'paho.mqtt.client', 'cryptography'):
            if importlib.util.find_spec(module) is None:
                raise ValueError('Missing dependencies. Install backend/requirements.txt and gateway/requirements.txt.')
        if not 1 <= args.port <= 65535:
            raise ValueError('Port must be 1..65535.')
        info = inspect_database(path)
        if not info['admins']:
            raise ValueError('No ADMIN account exists in this database.')
        if bool(args.ssl_certfile) != bool(args.ssl_keyfile):
            raise ValueError('Configure both TLS certificate and private key.')
        print(f'Database: {path} (schema v{info["version"]}; target v{SCHEMA_VERSION})')
        print(f'Central: {args.serial_port}; Backend + Gateway: one process, port {args.port}')
        if args.check:
            print('CHECK OK: dependencies and database version are compatible. No database/hardware changes.')
            print('Serial/MQTT, key configuration and device operation still need a live run.')
            return 0
        token = os.getenv('COREIOT_ACCESS_TOKEN', '').strip() or getpass.getpass('CoreIoT Device Access Token (hidden): ').strip()
        if not token:
            raise ValueError('CoreIoT Device Access Token is required.')
        backup = backup_database(path)
        print(f'Backup: {backup}')
        prepare_security(info, SECURITY_FILE)
        admin_id, kiosk_id = prepare_database(path,
            int(os.environ['LOCKER_COREIOT_ADMIN_ACCOUNT_ID']) if os.getenv('LOCKER_COREIOT_ADMIN_ACCOUNT_ID') else None,
            int(os.environ['LOCKER_KIOSK_ACCOUNT_ID']) if os.getenv('LOCKER_KIOSK_ACCOUNT_ID') else None)
        os.environ.update(LOCKER_DB_PATH=str(path), LOCKER_GATEWAY_ENABLED='1',
                          LOCKER_SERIAL_PORT=args.serial_port, COREIOT_ACCESS_TOKEN=token,
                          LOCKER_COREIOT_ADMIN_ACCOUNT_ID=str(admin_id), LOCKER_KIOSK_ACCOUNT_ID=str(kiosk_id))
        print(f'Using existing data. ADMIN ID={admin_id}; KIOSK service ID={kiosk_id}. No locker/parcel reset.')
        scheme = 'https' if args.ssl_certfile else 'http'
        print(f'API: {scheme}://{args.host}:{args.port}/docs | Open your CoreIoT dashboard separately.')
        print('Ctrl+C stops Backend + Gateway. Devices must supply fresh status; no simulated online/success.')
        import uvicorn
        uvicorn.run('backend.main:app', host=args.host, port=args.port, workers=1,
                    ssl_certfile=args.ssl_certfile, ssl_keyfile=args.ssl_keyfile)
        return 0
    except (ValueError, OSError, sqlite3.Error, EOFError) as exc:
        # Do not echo exception messages from secret parsing/network libraries.
        if isinstance(exc, ValueError):
            print(f'Cannot start demo: {exc}', file=sys.stderr)
        else:
            print(f'Cannot start demo ({type(exc).__name__}). Check the DB path, configuration and dependencies.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
