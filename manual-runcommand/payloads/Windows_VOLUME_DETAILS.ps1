$ErrorActionPreference='Stop'
Write-Output 'LUCIDITY_BEGIN_VOLUME_DETAILS'
@(Get-Volume | Where-Object {$null -ne $_.Size -and $_.Size -gt 0} | Select-Object -Property @('UniqueId','Path','DriveLetter','FileSystemType','Size','SizeRemaining')) | ConvertTo-Json -Depth 4 -Compress
Write-Output 'LUCIDITY_END_VOLUME_DETAILS'
