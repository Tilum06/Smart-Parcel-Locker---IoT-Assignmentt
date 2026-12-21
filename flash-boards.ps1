param(
    [string]$CentralPort = 'COM10',
    [string]$NodePort = 'COM5'
)
$ErrorActionPreference = 'Stop'
if ($CentralPort -eq $NodePort) { throw 'Central and Node must use different ports.' }
$flashTool = Join-Path $env:USERPROFILE '.platformio\penv\Scripts\platformio.exe'
if (-not (Test-Path -LiteralPath $flashTool)) { throw 'PlatformIO was not found in the user profile.' }
Write-Host 'Close Backend/Gateway and Serial Monitor before flashing.'
# The Node binds to a read-only challenge of the current Central boot.
# Start Central first, then reboot Node into that same session.
& $flashTool run -d (Join-Path $PSScriptRoot 'firmware\central-controller') -e central_yolo_uno_s3 -t upload --upload-port $CentralPort
if ($LASTEXITCODE -ne 0) { throw 'Central upload failed. Node was not flashed.' }
& $flashTool run -d (Join-Path $PSScriptRoot 'firmware\locker-node') -e locker_node_s3 -t upload --upload-port $NodePort
if ($LASTEXITCODE -ne 0) { throw 'Node upload failed.' }
Write-Host "Uploaded Central $CentralPort then Node $NodePort, with watchdog reset. Run .\run-demo.ps1 next."
