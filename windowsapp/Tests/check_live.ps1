# One real run with all traffic through the live server: join, browse, lock, leave, uninstall. Needs a Debug build and a fresh code.
param([Parameter(Mandatory)] [string] $App, [Parameter(Mandatory)] [string] $Code, [Parameter(Mandatory)] [string] $Server)
. "$PSScriptRoot/common.ps1"
$picture = 'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ec/Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg/250px-Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg'
function Get-Page([string] $Url) { (curl.exe -sSL --max-time 25 -o NUL -w '%{http_code} %header{x-local-image-filter}' $Url 2>&1 | Out-String).Trim() }
# A real browser, driven the standard way. Returns each page's title, or what went wrong.
function Browse([string] $Driver, [string] $Name, [string] $Key, [string[]] $Arguments, [string[]] $Urls) {
    $process = Start-Process $Driver -ArgumentList '--port=9515' -PassThru -WindowStyle Hidden
    try {
        $body = @{ capabilities = @{ alwaysMatch = @{ browserName = $Name; $Key = @{ args = $Arguments }; timeouts = @{ pageLoad = 40000 } } } } | ConvertTo-Json -Depth 6
        $null = Until { try { (Invoke-RestMethod http://127.0.0.1:9515/status -TimeoutSec 2).value.ready } catch { $false } } 15
        $at = "http://127.0.0.1:9515/session/$((Invoke-RestMethod http://127.0.0.1:9515/session -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 60).value.sessionId)"
        foreach ($url in $Urls) {
            try {
                $null = Invoke-RestMethod "$at/url" -Method Post -Body (@{ url = $url } | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 60
                "$url => $((Invoke-RestMethod "$at/title").value)"
            } catch { $why = "$($_.ErrorDetails.Message)$($_.Exception.Message)" -replace '\s+', ' '; "$url => FAILED $($why.Substring(0, [Math]::Min(200, $why.Length)))" }
        }
        $null = Invoke-RestMethod $at -Method Delete
    } catch { "$Name => FAILED $($_.Exception.Message)" }
    finally { Stop-Process $process -Force -ErrorAction SilentlyContinue }
}
$sites = 'https://www.google.com/', 'https://www.youtube.com/', 'https://www.ynet.co.il/', 'https://www.gov.il/', 'https://github.com/', 'https://www.microsoft.com/', 'https://he.wikipedia.org/'
try {
    # What the same sites answer without the filter: some refuse data centres, and that is not the filter's doing.
    $direct = @{}; $sites | ForEach-Object { $direct[$_] = (Get-Page $_).Split(' ')[0] }
    Note installed (Run $App '--install')
    $App = InstalledApp
    $joined = Ask 'join', $Code
    Note joined ($joined.state.Joined -eq $true -and $joined.state.Level -eq 'high')
    if (-not $results.joined) { throw "join: $($joined.state.Error)" }
    Note asks_for_approval (WaitFor 'status.approval')
    Note not_trusted_yet ((Get-Page 'https://en.wikipedia.org/wiki/Torah') -notmatch '^200')
    $null = Ask 'trust'
    Note on (WaitFor 'status.on')
    Note all_through_the_server ((curl.exe -s --max-time 20 https://api.ipify.org) -eq $Server)
    Note nothing_beside_it ((Beside '1.1.1.1' 443) -eq 'blocked')
    $seen = Get-Page $picture
    Note picture_blurred ($seen -eq '200 blur')
    # With Windows' own check for revoked certificates, which failed when only Wikipedia went through the tunnel.
    $worse = foreach ($site in $sites) { $answer = Get-Page $site; Write-Host "$site before $($direct[$site]) now $answer"; if ($answer.Split(' ')[0] -ne $direct[$site]) { $site } }
    Note pages (-not $worse)
    $browsers = [ordered]@{
        edge = Browse "$env:EDGEWEBDRIVER\msedgedriver.exe" 'MicrosoftEdge' 'ms:edgeOptions' '--headless=new' $sites
        chrome = Browse "$env:CHROMEWEBDRIVER\chromedriver.exe" 'chrome' 'goog:chromeOptions' '--headless=new' $sites
        firefox = Browse "$env:GECKOWEBDRIVER\geckodriver.exe" 'firefox' 'moz:firefoxOptions' '-headless' $sites
    }
    foreach ($name in $browsers.Keys) { $browsers[$name] | Out-Host; Note $name (@($browsers[$name] | Where-Object { $_ -match 'FAILED|Privacy error|Warning: ' }).Count -eq 0) }
    # Not passed or failed, only told: programs that bring their own list of trusted certificates, and Windows itself.
    foreach ($program in @(
        @('PowerShell', { (Invoke-WebRequest https://www.microsoft.com -TimeoutSec 25).StatusCode }), @('git', { git ls-remote https://github.com/git/git HEAD 2>&1 }),
        @('Node', { node -e "fetch('https://example.com').then(r=>console.log(r.status),e=>console.log(e.cause?.code))" }),
        @('Python', { python -c "import urllib.request as u;print(u.urlopen('https://example.com',timeout=20).status)" 2>&1 | Select-Object -Last 1 }),
        @('winget', { winget search --id Mozilla.Firefox --exact --disable-interactivity --accept-source-agreements 2>&1 | Select-Object -Last 1 }),
        @('Windows Update', { (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher().Search('IsInstalled=0').ResultCode })))
    { try { Write-Host "program $($program[0]): $(& $program[1])" } catch { Write-Host "program $($program[0]): FAILED $($_.Exception.Message)" } }

    Note account_heard_outside (Until { Test-Path "$env:ProgramData\Pureline\account.json" } 40)
    Note locked ((Ask 'lock', '2468').state.Locked)
    Note off_refused ((Ask 'off').state.Error -eq 'lock.held')
    Note unlocked (-not (Ask 'unlock', '2468').state.Locked)
    $null = Ask 'off'
    Note off (WaitFor 'status.off')
    Note direct_when_off ((Get-Page $picture) -eq '200')
    $null = Ask 'on'
    Note on_again (WaitFor 'status.on')
    $left = Ask 'leave'
    Note left ($left.state.Joined -eq $false -and -not $left.state.Error)
    Note certificate_removed (-not (Get-ChildItem Cert:\LocalMachine\Root | Where-Object Subject -match 'mitmproxy|Pureline'))
}
catch { Note error "$($_.Exception.Message) line $($_.InvocationInfo.ScriptLineNumber)" }
finally {
    $null = Ask 'unlock', '2468'
    $null = Ask 'leave'
    Note uninstalled ((Run $App '--uninstall', '--quiet') -and -not (Get-Service 'PurelineService', 'WireGuardTunnel$Pureline' -ErrorAction SilentlyContinue) -and -not (Test-Path "$env:ProgramData\Pureline"))
    Finish
}
