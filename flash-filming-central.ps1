param([string]$SerialPort = 'COM10')
$ErrorActionPreference = 'Stop'
$filmingPlatformio = Join-Path $env:USERPROFILE '.platformio\penv\Scripts\platformio.exe'
if (-not (Test-Path -LiteralPath $filmingPlatformio)) { throw 'PlatformIO was not found.' }
Write-Host 'FILMING ONLY: stop Backend/Gateway and Serial Monitor before flashing.'
Write-Host 'This target has no ESP-NOW or servo control. Node firmware is not changed.'
& $filmingPlatformio run -d (Join-Path $PSScriptRoot 'firmware\central-controller') -e central_filming_demo -t upload --upload-port $SerialPort
if ($LASTEXITCODE -ne 0) { throw 'Filming Central upload failed.' }
Write-Host "Demo firmware uploaded. Run .\run-filming.ps1 -SerialPort $SerialPort next."
