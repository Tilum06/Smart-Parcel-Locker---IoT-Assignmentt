param(
    [string]$SerialPort,
    [int]$Port = 8010,
    [string]$HostAddress = '127.0.0.1',
    [string]$MqttDemoDevice,
    [string]$AllowOrigin
)
$ErrorActionPreference = 'Stop'
$filmingPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $filmingPython)) { throw 'Create .venv and install backend/gateway requirements first.' }
$filmingArgs = @('-m', 'filming', '--host', $HostAddress, '--port', "$Port")
if ($SerialPort) { $filmingArgs += @('--serial-port', $SerialPort) }
if ($MqttDemoDevice) { $filmingArgs += @('--mqtt-demo-device', $MqttDemoDevice) }
if ($AllowOrigin) { $filmingArgs += @('--allow-origin', $AllowOrigin) }
Push-Location $PSScriptRoot
try {
    & $filmingPython @filmingArgs
    $filmingExitCode = $LASTEXITCODE
} finally { Pop-Location }
exit $filmingExitCode
