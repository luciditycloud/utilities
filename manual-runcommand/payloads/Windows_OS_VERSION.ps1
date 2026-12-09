$ErrorActionPreference='Stop'
Write-Output 'LUCIDITY_BEGIN_OS_VERSION'
$cv=Get-Item 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$os=Get-CimInstance Win32_OperatingSystem
[PSCustomObject]@{ProductName=$cv.GetValue('ProductName');Caption=$os.Caption;Version=$os.Version;BuildNumber=$os.BuildNumber;UBR=$cv.GetValue('UBR');DisplayVersion=$cv.GetValue('DisplayVersion');OSArchitecture=$os.OSArchitecture}|ConvertTo-Json -Compress
Write-Output 'LUCIDITY_END_OS_VERSION'
