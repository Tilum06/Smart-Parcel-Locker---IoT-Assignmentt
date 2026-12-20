# Local demo launcher; credentials stay encrypted in ignored gateway.local.json.
[CmdletBinding()]
param(
    [string]$ConfigPath = '',
    [switch]$ConfigureOnly
)

$ErrorActionPreference = 'Stop'
if (!$ConfigPath) { $ConfigPath = Join-Path $PSScriptRoot 'gateway.local.json' }
if (!(Test-Path -LiteralPath $ConfigPath -PathType Leaf)) { throw "Missing local configuration: $ConfigPath" }
$ConfigPath = (Resolve-Path -LiteralPath $ConfigPath).Path
$config = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
if (!(Test-Path -LiteralPath $config.PythonPath -PathType Leaf)) { throw 'Configured Python interpreter not found.' }
if (!(Test-Path -LiteralPath $config.DatabasePath -PathType Leaf)) { throw 'Existing demo database not found; no new database will be created.' }
if ($config.BaudRate -ne 115200) { throw 'Current Gateway requires baud 115200.' }
if ($config.Host -ne '127.0.0.1') { throw 'Backend must bind 127.0.0.1; expose HTTPS only through the local Tailscale proxy.' }
if ([int]$config.Port -lt 1 -or [int]$config.Port -gt 65535) { throw 'Invalid Backend port.' }
# Refuse a stale listener before opening Serial or issuing a session. A second
# instance on another interface must not mask the old localhost proxy settings.
$keySettings = @(
    @{ Key='LOCKER_TOTP_ENCRYPTION_KEY'; Id='LOCKER_TOTP_ENCRYPTION_KEY_ID'; SecretField='TotpEncryptionKeyEncrypted'; IdField='TotpEncryptionKeyId' },
    @{ Key='LOCKER_SECURITY_FINGERPRINT_KEY'; Id='LOCKER_SECURITY_FINGERPRINT_KEY_ID'; SecretField='SecurityFingerprintKeyEncrypted'; IdField='SecurityFingerprintKeyId' }
)
$environmentNames = @('LOCKER_DB_PATH', 'LOCKER_SERIAL_PORT', 'LOCKER_GATEWAY_KIOSK_TOKEN', 'LOCKER_DEMO_KIOSK_USERNAME', 'LOCKER_GATEWAY_LOG_PATH', 'LOCKER_ENABLE_ESPNOW') + @($keySettings | ForEach-Object { $_.Key; $_.Id })
$previousEnvironment = @{}
foreach ($name in $environmentNames) { $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }

Push-Location -LiteralPath $PSScriptRoot
try {
    $env:LOCKER_DB_PATH = $config.DatabasePath
    $env:LOCKER_SERIAL_PORT = $config.SerialPort
    $env:LOCKER_DEMO_KIOSK_USERNAME = $config.KioskUsername
    $env:LOCKER_ENABLE_ESPNOW = if ($config.EnableEspNow) { '1' } else { '0' }
    $env:LOCKER_GATEWAY_LOG_PATH = Join-Path $PSScriptRoot '.pio/gateway-runtime/serial.log'
    $resolvedKeys = @()
    foreach ($setting in $keySettings) {
        $key = [Environment]::GetEnvironmentVariable($setting.Key, 'Process')
        $keyId = [Environment]::GetEnvironmentVariable($setting.Id, 'Process')
        if ($config.($setting.SecretField)) {
            $saved = [System.Net.NetworkCredential]::new('', (ConvertTo-SecureString $config.($setting.SecretField))).Password
            if ($key -and $key -ne $saved) { throw "Conflicting key configuration for $($setting.Key); refusing to rotate keys." }
            $key = $saved
            if ($keyId -and $keyId -ne $config.($setting.IdField)) { throw 'Conflicting stored key ID; refusing to rotate keys.' }
            $keyId = $config.($setting.IdField)
        }
        $resolvedKeys += @{ Setting=$setting; Value=$key; Identifier=$keyId }
    }
    if (@($resolvedKeys | Where-Object { !$_.Value -or !$_.Identifier }).Count) {
        # Bootstrap only an unused security store. Existing credentials/requests
        # require their original keys; never replace lost keys with new values.
        $checkUnused = @'
import os, sqlite3
from pathlib import Path
with sqlite3.connect(Path(os.environ['LOCKER_DB_PATH']).as_uri() + '?mode=ro', uri=True) as c:
    used = c.execute('SELECT count(*) FROM totp_credentials WHERE secret_ciphertext IS NOT NULL').fetchone()[0]
    used += c.execute('SELECT count(*) FROM security_request_records').fetchone()[0]
    if used:
        raise RuntimeError('Original Backend keys required; refusing to replace keys for existing security data')
'@
        $checkUnused | & $config.PythonPath -
        if ($LASTEXITCODE -ne 0) { throw 'Restore the existing Backend keys before starting.' }
    }
    foreach ($entry in $resolvedKeys) {
        if (!$entry.Value) {
            $bytes = New-Object byte[] 32
            $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
            try { $generator.GetBytes($bytes) } finally { $generator.Dispose() }
            $entry.Value = [Convert]::ToBase64String($bytes)
        }
        if (!$entry.Identifier) { $entry.Identifier = 'local-' + [Guid]::NewGuid().ToString('N') }
        $decoded = [Convert]::FromBase64String($entry.Value)
        if ($decoded.Length -ne 32 -or [Convert]::ToBase64String($decoded) -ne $entry.Value) { throw 'Backend key must encode exactly 32 random bytes.' }
        $setting = $entry.Setting
        $encrypted = ConvertFrom-SecureString (ConvertTo-SecureString -String $entry.Value -AsPlainText -Force)
        $config | Add-Member -NotePropertyName $setting.SecretField -NotePropertyValue $encrypted -Force
        $config | Add-Member -NotePropertyName $setting.IdField -NotePropertyValue $entry.Identifier -Force
        [Environment]::SetEnvironmentVariable($setting.Key, $entry.Value, 'Process')
        [Environment]::SetEnvironmentVariable($setting.Id, $entry.Identifier, 'Process')
    }
    $config | ConvertTo-Json | Set-Content -LiteralPath $ConfigPath -Encoding UTF8
    $validateKeys = @'
import os
from backend import security, totp_enrollment
from backend.db import Database
aes_id, _ = security._load_key()
mac_id, _ = totp_enrollment._mac_key()
with Database(os.environ['LOCKER_DB_PATH']).read() as c:
    for row in c.execute('SELECT * FROM totp_credentials WHERE secret_ciphertext IS NOT NULL'):
        encrypted = security.EncryptedSecret(row['secret_ciphertext'], row['secret_nonce'], row['encryption_key_id'])
        security.decrypt_secret(encrypted, account_id=row['account_id'], credential_id=row['id'])
    if c.execute('SELECT 1 FROM security_request_records WHERE fingerprint_key_id!=? LIMIT 1', (mac_id,)).fetchone():
        raise RuntimeError('Stored fingerprint key ID does not match configured key')
print('Backend encryption and fingerprint keys validated; secrets are not logged.')
'@
    $validateKeys | & $config.PythonPath -
    if ($LASTEXITCODE -ne 0) { throw 'Backend key validation failed; refusing to start with incompatible keys.' }
    if ($ConfigureOnly) { return }
    $portProbe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Parse('127.0.0.1'), [int]$config.Port)
    try { $portProbe.Start() }
    catch { throw "Localhost port $($config.Port) is already in use. Stop the existing Backend/Gateway before restarting." }
    finally { $portProbe.Stop() }
    $token = $null
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    if ($config.KioskTokenEncrypted -and [long]$config.KioskTokenExpiresAt -gt ($now + 60)) {
        try {
            $protectedToken = ConvertTo-SecureString -String $config.KioskTokenEncrypted
            $token = [System.Net.NetworkCredential]::new('', $protectedToken).Password
        } catch {
            $token = $null
        }
    }
    if (!$token) {
        # Same demo provisioning as the successful manual run. No password reset,
        # data seeding, simulator startup, or application logic changes.
        $issueSession = @'
import json
import os
import sqlite3
import time
from pathlib import Path
from backend.auth import issue_token
from backend.db import Database

path = Path(os.environ['LOCKER_DB_PATH']).resolve()
with sqlite3.connect(path.as_uri() + '?mode=rw', uri=True) as connection:
    marker = connection.execute('SELECT marker FROM demo_meta').fetchone()
    if not marker or marker[0] != 'smart-parcel-locker-development-only-v1':
        raise RuntimeError('Refusing an unmarked demo database')
db = Database(str(path))
with db.write() as connection:
    account = connection.execute("SELECT id FROM accounts WHERE username=? AND role='KIOSK'",
                                 (os.environ['LOCKER_DEMO_KIOSK_USERNAME'],)).fetchone()
    if account is None:
        raise RuntimeError('Existing demo KIOSK account missing')
    token = issue_token(connection, account['id'])
print(json.dumps({'token': token, 'expires_at': int(time.time()) + 3600}))
'@
        $sessionJson = $issueSession | & $config.PythonPath -
        if ($LASTEXITCODE -ne 0) { throw 'Could not issue a local demo KIOSK session.' }
        $session = $sessionJson | ConvertFrom-Json
        $token = $session.token
        $config.KioskTokenEncrypted = ConvertFrom-SecureString (ConvertTo-SecureString -String $token -AsPlainText -Force)
        $config.KioskTokenExpiresAt = $session.expires_at
        $config | ConvertTo-Json | Set-Content -LiteralPath $ConfigPath -Encoding UTF8
    }
    $env:LOCKER_GATEWAY_KIOSK_TOKEN = $token
    Write-Host "Starting Backend + Gateway: $($config.SerialPort) / 115200; existing demo DB; ESP-NOW enabled=$($config.EnableEspNow); no simulator."
    Write-Host "Backend: http://127.0.0.1:$($config.Port)/docs"
    Write-Host 'HTTPS terminates at Tailscale Serve; trust forwarded headers only from 127.0.0.1.'
    Write-Host "Redacted Serial log: $env:LOCKER_GATEWAY_LOG_PATH"
    Write-Host 'Press Ctrl+C to stop and release the COM port. Close Serial Monitor before starting.'
    & $config.PythonPath -m uvicorn gateway.app:create_app --factory --workers 1 --host 127.0.0.1 --port $config.Port --no-access-log --proxy-headers --forwarded-allow-ips 127.0.0.1
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne 130 -and $LASTEXITCODE -ne -1073741510) {
        throw "Backend + Gateway exited with code $LASTEXITCODE."
    }
} finally {
    foreach ($name in $environmentNames) { [Environment]::SetEnvironmentVariable($name, $previousEnvironment[$name], 'Process') }
    $token = $null
    $session = $null
    $sessionJson = $null
    $resolvedKeys = $null
    $key = $null
    $saved = $null
    Pop-Location
}
