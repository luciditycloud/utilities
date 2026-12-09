$ErrorActionPreference='Stop'
Write-Output 'LUCIDITY_BEGIN_PARTITION_MAPPING'
Get-Partition|Select-Object -Property @('UniqueId','DriveLetter','DiskNumber')|ConvertTo-Json -Depth 4 -Compress
Write-Output 'LUCIDITY_END_PARTITION_MAPPING'
