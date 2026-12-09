$ErrorActionPreference='Stop'
Write-Output 'LUCIDITY_BEGIN_LOGICAL_DRIVE_CAPACITY'
Get-CimInstance Win32_LogicalDisk|Select-Object -Property @('DeviceId','FreeSpace','Size')|ConvertTo-Json -Depth 4 -Compress
Write-Output 'LUCIDITY_END_LOGICAL_DRIVE_CAPACITY'
