# One real run on a throwaway Windows machine: install, join, filter, leave, uninstall.
# Never on a PC people use: it installs services and trusts the filter's certificate. Needs a Debug build with LimitedRoutes.
param([Parameter(Mandatory)] [string] $App, [Parameter(Mandatory)] [string] $Code)
$ErrorActionPreference = 'Stop'
if (-not $env:CI) { throw 'Only for a throwaway CI machine.' }
$results = [ordered]@{}
function Ask([string[]] $What) {
    $p = Start-Process $App -ArgumentList (@('--ask') + $What) -Wait -PassThru
    if ($p.ExitCode) { return @{ key = 'no answer' } }
    $lines = Get-Content pureline-state.json
    return @{ state = $lines[0] | ConvertFrom-Json; key = $lines[1] }
}
function Run([string] $What) { (Start-Process $App -ArgumentList $What -Wait -PassThru).ExitCode -eq 0 }
function WaitFor([string] $Key) {
    foreach ($i in 1..20) { $now = Ask 'state'; if ($now.key -eq $Key) { return $true }; Start-Sleep 2 }
    Write-Host "still $($now.key) $($now.state.Error)"; return $false
}
# Each call is one new request. Windows' curl also wants a revocation list, which certificates made by a filter do not have;
# browsers do not ask for one. Whether the certificate is trusted is still checked.
function Get-Page([string] $Url) { (curl.exe -sS --ssl-no-revoke --max-time 25 -o NUL -w '%{http_code} %header{x-local-image-filter}' $Url 2>&1 | Out-String).Trim() }
$picture = 'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ec/Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg/250px-Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg'
try {
    $results.installed = Run '--install'
    $results.starts_empty = (Ask 'state').state.Joined -eq $false
    $joined = Ask 'join', $Code
    $results.joined = $joined.state.Joined -eq $true -and $joined.state.Level -eq 'high'
    if (-not $results.joined) { Write-Host "join: $($joined.state.Error)" }
    $results.asks_for_approval = WaitFor 'status.approval'
    $results.not_trusted_yet = (Get-Page 'https://en.wikipedia.org/wiki/Torah') -notmatch '^200'
    $null = Ask 'trust'
    $results.on = WaitFor 'status.on'
    $results.page = (Get-Page 'https://en.wikipedia.org/wiki/Torah') -match '^200'
    $seen = Get-Page $picture; Write-Host "picture: $seen"
    $results.picture_blurred = $seen -eq '200 blur'
    $folder = "$env:ProgramData\Pureline"
    $others = (Get-Acl $folder).Access | Where-Object { $_.IdentityReference -notmatch 'SYSTEM|Administrators' }
    $results.files_protected = -not $others
    $null = Ask 'off'
    $results.off = WaitFor 'status.off'
    $results.direct_when_off = (Get-Page $picture) -eq '200'
    $null = Ask 'on'
    $results.on_again = WaitFor 'status.on'
    $left = Ask 'leave'
    $results.left = $left.state.Joined -eq $false -and -not $left.state.Error
    $results.certificate_removed = -not (Get-ChildItem Cert:\LocalMachine\Root | Where-Object Subject -match 'mitmproxy|Pureline')
}
catch { $results.error = "$($_.Exception.Message)" }
finally {
    $null = Ask 'leave'
    $results.uninstalled = (Run '--uninstall') -and -not (Get-Service 'PurelineService', 'WireGuardTunnel$Pureline' -ErrorAction SilentlyContinue) -and -not (Test-Path "$env:ProgramData\Pureline")
}
$results | ConvertTo-Json
Get-WinEvent -FilterHashtable @{ LogName = 'Application'; StartTime = (Get-Date).AddMinutes(-10) } -ErrorAction SilentlyContinue |
    Where-Object Message -match 'Pureline' | Select-Object -First 6 | ForEach-Object { $_.Message.Substring(0, [Math]::Min(700, $_.Message.Length)) }
if ($results.Values -contains $false -or $results.error) { exit 1 }
