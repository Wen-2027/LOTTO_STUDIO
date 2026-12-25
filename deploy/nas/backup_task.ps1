# The scheduled backup on the Owner's PC (README, "backup"). ASCII only: Windows
# PowerShell 5.1 reads a file without BOM in the local code page.
# It never asks, never retries and returns the exit code of owner_pc.py, which keeps the
# result of each backup in backup_log.jsonl; backup_task.log also has what stopped earlier.
param(
    [Parameter(Mandatory)][string]$Tool,
    [Parameter(Mandatory)][string]$Nas,
    [Parameter(Mandatory)][int]$Port,
    [Parameter(Mandatory)][string]$To,
    [Parameter(Mandatory)][string]$Key
)

function Write-Log([string]$Text) {
    Add-Content -LiteralPath (Join-Path $To 'backup_task.log') -Encoding UTF8 -Value (
        '{0:yyyy-MM-dd HH:mm:ss} {1}' -f (Get-Date), $Text)
}

# Another project uses the NAS from 19:15 to 20:15. A fetch may take 30 minutes at most.
function Test-Reserved {
    $clock = (Get-Date).TimeOfDay
    $clock -ge [timespan]'18:45' -and $clock -lt [timespan]'20:15'
}

$code = 1
try {
    if (Test-Reserved) { Write-Log 'waiting for 20:15' }
    while (Test-Reserved) { Start-Sleep -Seconds 30 }
    $said = & py -3.12 -I -B $Tool backup --ssh $Nas --port $Port --to $To --key $Key 2>&1 |
        ForEach-Object { "$_" }
    $code = $LASTEXITCODE
}
catch { $said = "$_" }
Write-Log ("exit $code " + ($said -join ' / '))
exit $code
