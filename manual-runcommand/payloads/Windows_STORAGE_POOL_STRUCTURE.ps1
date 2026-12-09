$ErrorActionPreference='Stop'
Write-Output 'LUCIDITY_BEGIN_STORAGE_POOL_STRUCTURE'
$out=foreach($vd in (Get-VirtualDisk -ErrorAction SilentlyContinue)){$pool=$vd|Get-StoragePool -ErrorAction SilentlyContinue;[PSCustomObject]@{PoolName=$pool.FriendlyName;VirtualDiskUniqueId=$vd.UniqueId;VirtualDiskName=$vd.FriendlyName;PhysicalDisks=@($pool|Get-PhysicalDisk -ErrorAction SilentlyContinue|Select-Object -Property @('UniqueId','PhysicalLocation'))}}
@($out)|ConvertTo-Json -Depth 6 -Compress
Write-Output 'LUCIDITY_END_STORAGE_POOL_STRUCTURE'
