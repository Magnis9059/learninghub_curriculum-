param(
    [string]$Message = "chore: update curriculum cron engine"
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

python -m pytest -v
git add -A
$pending = git status --porcelain
if (-not $pending) {
    Write-Host "No changes to commit. Syncing branch with origin/main..."
    git push origin main
    exit 0
}

git commit -m $Message
git push origin main
Write-Host "Successfully pushed update to https://github.com/Magnis9059/learninghub_curriculum-.git"
