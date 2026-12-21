param(
    [switch]$Check,
    [string]$SerialPort = 'COM10',
    [int]$Port = 8000,
    [string]$HostAddress = '127.0.0.1',
    [string]$Certificate,
    [string]$PrivateKey
)

$ErrorActionPreference = 'Stop'
$demoRoot = $PSScriptRoot
$demoPython = Join-Path $demoRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $demoPython)) {
    throw 'Missing .venv. Create it and install backend/requirements.txt and gateway/requirements.txt first.'
}
Push-Location $demoRoot
try {
    $demoArguments = @('-m', 'backend.run_demo', '--serial-port', $SerialPort, '--port', "$Port", '--host', $HostAddress)
    if ($Certificate) { $demoArguments += @('--ssl-certfile', $Certificate) }
    if ($PrivateKey) { $demoArguments += @('--ssl-keyfile', $PrivateKey) }
    if ($Check) { $demoArguments += '--check' }
    & $demoPython @demoArguments
    $demoExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $demoExitCode
