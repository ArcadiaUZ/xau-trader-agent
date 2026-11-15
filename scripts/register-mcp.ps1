param(
    [string]$DemoLogin = "",
    [string]$Profile = "desktop",
    [string]$DshHome = ""
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $DshHome) {
    if ($env:DSH_HOME) { $DshHome = $env:DSH_HOME } else { $DshHome = Join-Path $env:USERPROFILE ".dsh" }
}
$patch = Join-Path $DshHome ("profiles\" + $Profile + "\cordis.patch.yml")
if (-not (Test-Path $patch)) { throw "patch file not found: $patch" }

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
Copy-Item $patch "$patch.bak-xau-$stamp"
$text = Get-Content $patch -Raw
if ($text -match "serverName:\s*xau-trader") {
    Write-Host "xau-trader MCP entry already present in $patch - nothing to do"
    return
}

$login = $DemoLogin
if (-not $login) { $login = $env:XAU_TRADER_LOGINS }

$block = @"
    - id: mcp-xau-trader
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: xau-trader
        transport: stdio
        command: cmd.exe
        args:
          - '/d'
          - '/c'
          - cd /d $repo && .venv\Scripts\python.exe -m trader.mcp_server
        env:
          PYTHONIOENCODING: utf-8
          XAU_TRADER_LOGINS: '$login'
"@

Add-Content -Path $patch -Value ""
Add-Content -Path $patch -Value "- insert:"
Add-Content -Path $patch -Value $block
Write-Host "registered mcp-xau-trader in $patch" -ForegroundColor Green
Write-Host "backup: $patch.bak-xau-$stamp"
Write-Host "restart DeepSeek Harness, then ask: 'xau_status ishlatib akkauntni ko'r'"
