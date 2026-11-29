param(
    [string]$OutputDirectory = ".\backups",
    [string]$DatabaseContainer = "ai-document-research-postgres-1",
    [string]$DatabaseName = "documind",
    [string]$DatabaseUser = "documind"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$databaseBackup = Join-Path $OutputDirectory "documind-$stamp.sql"

docker exec $DatabaseContainer pg_dump -U $DatabaseUser -d $DatabaseName > $databaseBackup
Write-Output "PostgreSQL backup: $databaseBackup"
Write-Output "Back up Docker volumes for Redis, RustFS, and Qdrant separately using managed or filesystem snapshots."
