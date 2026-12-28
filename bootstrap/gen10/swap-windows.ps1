param(
    [Parameter(Mandatory)][ValidateSet('activate','rollback')][string]$Action,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$Digest
)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$cli=Join-Path $env:LOCALAPPDATA 'MNCS-Gen10\bin\mncs-gen10.exe'
if ($Action -eq 'rollback') {
    if ((Get-FileHash $cli).Hash -ne $Digest) { throw 'Active release changed' }
    [IO.File]::Replace("$cli.previous",$cli,"$cli.rejected")
    exit 0
}
if ((Get-FileHash $cli).Hash -eq $Digest) {
    Write-Output 'unchanged'
    exit 0
}
$incoming=Join-Path $HOME "mncs-fabric-worker\native\$Digest"
$staged="$cli.$([guid]::NewGuid()).tmp"
try {
    Copy-Item -LiteralPath $incoming -Destination $staged
    if ((Get-FileHash $staged).Hash -ne $Digest) { throw 'Candidate digest mismatch' }
    [IO.File]::Replace($staged,$cli,"$cli.previous")
} finally {
    if (Test-Path -LiteralPath $staged) { Remove-Item -LiteralPath $staged }
}
Write-Output 'activated'
