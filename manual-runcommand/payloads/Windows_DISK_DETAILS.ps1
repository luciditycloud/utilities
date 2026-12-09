$ErrorActionPreference='Stop'
Write-Output 'LUCIDITY_BEGIN_DISK_DETAILS'
@(Get-Disk | Select-Object -Property @('Number','UniqueId','SerialNumber','Location','Path','Size','BusType','PartitionStyle','IsBoot','IsSystem')) | ConvertTo-Json -Depth 4 -Compress
Write-Output 'LUCIDITY_END_DISK_DETAILS'
