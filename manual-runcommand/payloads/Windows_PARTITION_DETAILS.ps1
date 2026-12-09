$ErrorActionPreference='Stop'
Write-Output 'LUCIDITY_BEGIN_PARTITION_DETAILS'
@(foreach($p in (Get-Partition)){ $v=$p|Get-Volume -ErrorAction SilentlyContinue; [PSCustomObject]@{DiskNumber=$p.DiskNumber;PartitionNumber=$p.PartitionNumber;Size=$p.Size;Type=[string]$p.Type;AccessPaths=@($p.AccessPaths);VolumeUniqueId=$v.UniqueId;VolumePath=$v.Path} })|ConvertTo-Json -Depth 6 -Compress
Write-Output 'LUCIDITY_END_PARTITION_DETAILS'
