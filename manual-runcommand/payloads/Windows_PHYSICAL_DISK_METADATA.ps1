$ErrorActionPreference='Stop'
Write-Output 'LUCIDITY_BEGIN_PHYSICAL_DISK_METADATA'
Get-PhysicalDisk|Select-Object -Property @('UniqueId','PhysicalLocation','CanPool')|ConvertTo-Json -Depth 4 -Compress
Write-Output 'LUCIDITY_END_PHYSICAL_DISK_METADATA'
