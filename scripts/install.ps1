param(
    [string]$DemoLogin = "",
    [string]$Python = "",
    [switch]$SkipTests
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
Write-Host "== xau-trader-agent install ==" -ForegroundColor Cyan
Write-Host "repo: $repo"

$uv = Get-Command uv -ErrorAction SilentlyContinue
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $Python -and -not $uv -and -not $py) {
    throw "Python 3.10+ not found. Install Python or uv, or pass -Python <path to python.exe>."
}

if (-not (Test-Path "$repo\.venv\Scripts\python.exe")) {
    Write-Host "creating .venv ..."
    if ($uv) { & $uv.Source venv .venv }
    elseif ($Python) { & $Python -m venv .venv }
    else { & $py.Source -m venv .venv }
} else {
    Write-Host ".venv already exists"
}
$vpy = "$repo\.venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { throw "venv creation failed: $vpy not found" }

Write-Host "installing dependencies ..."
if ($uv) {
    & $uv.Source pip install --python $vpy -e .
} else {
    & $vpy -m pip install --upgrade pip
    & $vpy -m pip install -e .
}

if (-not (Test-Path "$repo\.env")) {
    Copy-Item "$repo\.env.example" "$repo\.env"
    Write-Host "created .env from .env.example"
}
if ($DemoLogin) {
    $envText = Get-Content "$repo\.env" -Raw
    $envText = [regex]::Replace($envText, "(?m)^XAU_TRADER_LOGINS=.*$", "XAU_TRADER_LOGINS=$DemoLogin")
    Set-Content -Path "$repo\.env" -Value $envText -Encoding utf8
    Write-Host "XAU_TRADER_LOGINS set to $DemoLogin"
}

if (-not $SkipTests) {
    Write-Host "running dry-run decision tests ..."
    & $vpy "$repo\tests\loop_test.py"
    if ($LASTEXITCODE -ne 0) { throw "loop_test failed - check that MetaTrader 5 is running and logged in" }
}

Write-Host ""
Write-Host "next steps:" -ForegroundColor Green
Write-Host "  1) .\scripts\install-skill.ps1     # add the skill to ~/.dsh/skills"
Write-Host "  2) .\scripts\register-mcp.ps1      # add the MCP server to DeepSeek Harness, then restart DSH"
Write-Host "  3) .\.venv\Scripts\python.exe -m trader.loop --no-render    # one dry-run tick"
