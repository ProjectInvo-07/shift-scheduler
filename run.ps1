param(
    [int]$Port = 8000
)

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

$Candidates = @(
    "C:\Users\Rahil\AppData\Local\Python\bin\python.exe",
    "C:\Users\Rahil\AppData\Local\Python\pythoncore-3.14-64\python.exe"
)

$PythonExe = $null
foreach ($c in $Candidates) {
    if (Test-Path $c) {
        $PythonExe = $c
        break
    }
}

if (-not $PythonExe) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) {
        $PythonExe = $cmd.Source
    }
}

if (-not $PythonExe) {
    Write-Error "Could not locate a working Python 3 executable."
    exit 1
}

Write-Host "Starting ShiftFlow on http://127.0.0.1:$Port using $PythonExe ..."
& $PythonExe (Join-Path $ScriptDir "server.py") $Port
