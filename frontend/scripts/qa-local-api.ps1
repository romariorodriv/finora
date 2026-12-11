$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$python = Join-Path $repo '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) {
  $python = Join-Path $repo '.venv/bin/python'
}
if (-not (Test-Path -LiteralPath $python)) {
  $python = (Get-Command python -ErrorAction Stop).Source
}
& $python -B (Join-Path $PSScriptRoot 'test-credit-integration.py')
exit $LASTEXITCODE
