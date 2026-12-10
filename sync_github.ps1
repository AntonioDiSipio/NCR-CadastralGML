param(
    [string]$Message = ("Aggiornamento " + (Get-Date -Format "yyyy-MM-dd HH:mm"))
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

git status --short
$changes = git status --porcelain
if (-not $changes) {
    Write-Host "Nessuna modifica da caricare su GitHub." -ForegroundColor Yellow
    exit 0
}

git add -A
git commit -m $Message
git push origin main
Write-Host "Sincronizzazione con GitHub completata." -ForegroundColor Green
