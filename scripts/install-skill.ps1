param(
    [string]$DshHome = ""
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $DshHome) {
    if ($env:DSH_HOME) { $DshHome = $env:DSH_HOME } else { $DshHome = Join-Path $env:USERPROFILE ".dsh" }
}
$target = Join-Path $DshHome "skills\xau-trader"
if (Test-Path $target) { Remove-Item -Recurse -Force $target }
New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item -Recurse -Force (Join-Path $repo "skills\xau-trader\*") $target
if (-not (Test-Path (Join-Path $target "SKILL.md"))) { throw "skill copy failed" }
Write-Host "skill installed: $target" -ForegroundColor Green
Write-Host "The skill catalog is watched - a new session (or the next model step) picks it up without a restart."
Write-Host "Alternative: copy the folder into <project>\.dsh\skills\xau-trader for a single project."
