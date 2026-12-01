param(
    [int]$Camera = 0
)

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$guiUrl = 'http://127.0.0.1:8765'

try {
    $existing = Invoke-WebRequest -Uri ($guiUrl + '/api/state') -UseBasicParsing -TimeoutSec 2
    if ($existing.StatusCode -eq 200) {
        Start-Process $guiUrl
        return
    }
} catch {
    # Start a new local server below.
}

$pythonCommand = Get-Command python -ErrorAction SilentlyContinue

if (-not $pythonCommand) {
    throw 'Python was not found. Install Python 3.10 or newer and add it to PATH.'
}

$pythonExe = $pythonCommand.Source

& $pythonExe (Join-Path $projectRoot 'code_parsing_commands\dialogue_web.py') --open --camera $Camera
