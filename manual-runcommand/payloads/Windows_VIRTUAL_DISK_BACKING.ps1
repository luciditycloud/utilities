$ErrorActionPreference='Stop'
Write-Output 'LUCIDITY_BEGIN_VIRTUAL_DISK_BACKING'
@(foreach($vd in (Get-VirtualDisk)){[PSCustomObject]@{VirtualDiskUniqueId=$vd.UniqueId;Disks=@($vd|Get-Disk|Select-Object -Property @('Number','UniqueId'));PhysicalDisks=@($vd|Get-PhysicalDisk|Select-Object -Property @('UniqueId','SerialNumber','PhysicalLocation'))}}) | ConvertTo-Json -Depth 6 -Compress
Write-Output 'LUCIDITY_END_VIRTUAL_DISK_BACKING'
