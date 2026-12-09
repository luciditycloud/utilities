#requires -Version 7.2
# Pass the same --options shown by --help. Keep the complete package together.
$ErrorActionPreference = 'Stop'
$core = Join-Path $PSScriptRoot 'lucidity_azure_publiccloud_assessment.py'
if (Get-Command python3 -ErrorAction SilentlyContinue) {
    & python3 $core @args
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $core @args
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python $core @args
} else {
    throw 'Python 3.9+ is required. Install it through your approved IT process.'
}
exit $LASTEXITCODE
