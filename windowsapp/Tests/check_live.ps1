# One real run with all traffic through the live server: join, browse, lock, leave, uninstall. Needs a Debug build and a fresh code.
param([Parameter(Mandatory)] [string] $App, [Parameter(Mandatory)] [string] $Code, [Parameter(Mandatory)] [string] $Server)
. "$PSScriptRoot/common.ps1"
$picture = 'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ec/Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg/250px-Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg'
function Get-Page([string] $Url) { (curl.exe -sSL --max-time 25 -o NUL -w '%{http_code} %header{x-local-image-filter}' $Url 2>&1 | Out-String).Trim() }
# Real browsers, driven the standard way, at the same time. Each page's title and times, or what went wrong.
$browse = {
    param([string] $Driver, [string] $Name, [string] $Key, [string] $Argument, [int] $Port, [string[]] $Urls)
    $process = Start-Process $Driver -ArgumentList "--port=$Port" -PassThru -WindowStyle Hidden
    try {
        # 'none': a page that never finishes must still tell how far it came.
        $body = @{ capabilities = @{ alwaysMatch = @{ browserName = $Name; $Key = @{ args = @($Argument) }; pageLoadStrategy = 'none' } } } | ConvertTo-Json -Depth 6
        foreach ($i in 1..20) { try { if ((Invoke-RestMethod "http://127.0.0.1:$Port/status" -TimeoutSec 2).value.ready) { break } } catch { }; Start-Sleep -Milliseconds 500 }
        $at = "http://127.0.0.1:$Port/session/$((Invoke-RestMethod "http://127.0.0.1:$Port/session" -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 60).value.sessionId)"
        $look = @{ args = @(); script = 'const n=performance.getEntriesByType("navigation")[0]||{};const open=[...document.querySelectorAll("img,script[src],iframe")].filter(e=>e.tagName=="IMG"&&!e.complete&&e.loading!="lazy").map(e=>e.currentSrc.split("/")[2]);' +
            'return {host:location.hostname,kind:document.contentType,title:document.title,state:document.readyState,shown:Math.round(n.domContentLoadedEventEnd||0),done:Math.round(n.loadEventEnd||0),files:performance.getEntriesByType("resource").length,open:[...new Set(open)].slice(0,6).join(","),slow:performance.getEntriesByType("resource").sort((a,b)=>b.duration-a.duration).slice(0,3).map(r=>Math.round(r.duration)+" "+r.name.split("/")[2]).join(", ")}' } | ConvertTo-Json
        foreach ($url in $Urls) {
            $seen = $null
            try {
                # A page that is still loading would make the next one fail.
                # Firefox reports the page it stopped as an error of this step; that says nothing about the next site.
                try { $null = Invoke-RestMethod "$at/url" -Method Post -Body '{"url":"about:blank"}' -ContentType 'application/json' -TimeoutSec 60 } catch { }
                Start-Sleep 1
                $go = @{ Uri = "$at/url"; Method = 'Post'; Body = (@{ url = $url } | ConvertTo-Json); ContentType = 'application/json'; TimeoutSec = 60 }
                # Firefox may still be stopping the page before; that is told, and tried once more.
                try { $null = Invoke-RestMethod @go } catch { if ("$($_.ErrorDetails.Message)" -notmatch 'NS_BINDING_ABORTED') { throw }; "$Name $url aborted once"; Start-Sleep 3; $null = Invoke-RestMethod @go }
                $end = (Get-Date).AddSeconds(45); $domain = (([uri]$url).Host -split '\.', 2)[1]
                do { Start-Sleep -Milliseconds 700
                    try { $now = (Invoke-RestMethod "$at/execute/sync" -Method Post -Body $look -ContentType 'application/json' -TimeoutSec 20).value; if ("$($now.host)".EndsWith($domain)) { $seen = $now } } catch { }
                } while ((Get-Date) -lt $end -and "$($seen.state)" -ne 'complete')
                # Once the filter answered a whole page with a picture; its title looked like a page's.
                if (-not $seen.shown -or -not $seen.title -or $seen.kind -ne 'text/html') { "$Name $url FAILED state $($seen.state) kind $($seen.kind) title $($seen.title) files $($seen.files)" }
                else { "$Name $url '$($seen.title)' shown $($seen.shown) ms, $(if ($seen.done) { "done $($seen.done) ms" } else { "NOT DONE, open: $($seen.open)" }), $($seen.files) files, slowest: $($seen.slow)" }
            } catch { "$Name $url FAILED $("$($_.ErrorDetails.Message)$($_.Exception.Message)" -replace '\s+', ' ')" }
        }
        $null = Invoke-RestMethod $at -Method Delete
    } catch { "$Name FAILED $($_.Exception.Message)" }
    finally { Stop-Process $process -Force -ErrorAction SilentlyContinue }
}
# Windows Update for real: look, and download the smallest update it offers. Its servers refuse a filter in between.
$update = {
    param([bool] $Download)
    try {
        $session = New-Object -ComObject Microsoft.Update.Session
        $found = $session.CreateUpdateSearcher().Search('IsInstalled=0')
        "UPDATE search result $($found.ResultCode), $($found.Updates.Count) offered"
        foreach ($warning in $found.Warnings) { "UPDATE warning 0x$('{0:X8}' -f $warning.HResult) context $($warning.Context) $($warning.Message)" }
        $small = $found.Updates | Where-Object { -not $_.IsDownloaded } | Sort-Object MaxDownloadSize | Select-Object -First 1
        if ($Download -and $small) {
            if (-not $small.EulaAccepted) { $small.AcceptEula() }
            $list = New-Object -ComObject Microsoft.Update.UpdateColl; $null = $list.Add($small)
            $loader = $session.CreateUpdateDownloader(); $loader.Updates = $list
            "UPDATE download result $($loader.Download().ResultCode) of $($small.Title), up to $([Math]::Round($small.MaxDownloadSize / 1MB, 1)) MB"
        }
    } catch { "UPDATE FAILED $($_.Exception.Message)" }
}
function Get-Update([bool] $Download) {
    $job = Start-Job $update -ArgumentList $Download
    if (-not (Wait-Job $job -Timeout 180)) { 'UPDATE no end after 180 seconds' }
    Receive-Job $job; Remove-Job $job -Force
}
function Start-Browsers {
    @(@("$env:EDGEWEBDRIVER\msedgedriver.exe", 'MicrosoftEdge', 'ms:edgeOptions', '--headless=new', 9515),
      @("$env:CHROMEWEBDRIVER\chromedriver.exe", 'chrome', 'goog:chromeOptions', '--headless=new', 9516),
      @("$env:GECKOWEBDRIVER\geckodriver.exe", 'firefox', 'moz:firefoxOptions', '-headless', 9517)) |
        ForEach-Object { Start-ThreadJob $browse -ArgumentList ($_ + , $sites) } | Receive-Job -Wait -AutoRemoveJob
}
$sites = 'https://www.google.com/', 'https://www.youtube.com/', 'https://www.ynet.co.il/', 'https://www.gov.il/', 'https://github.com/', 'https://www.microsoft.com/', 'https://he.wikipedia.org/'
try {
    # What the same sites answer without the filter: some refuse data centres, and that is not the filter's doing.
    $direct = @{}; $sites | ForEach-Object { $direct[$_] = (Get-Page $_).Split(' ')[0] }
    Write-Host '--- without the filter'; Start-Browsers | Out-Host; Get-Update $false | Out-Host
    Note installed (Run $App '--install')
    $App = InstalledApp
    $joined = Ask 'join', $Code
    Note joined ($joined.state.Joined -eq $true -and $joined.state.Level -eq 'high')
    if (-not $results.joined) { throw "join: $($joined.state.Error)" }
    Note asks_for_approval (WaitFor 'status.approval')
    Note not_trusted_yet ((Get-Page 'https://en.wikipedia.org/wiki/Torah') -notmatch '^200')
    $null = Ask 'trust'
    Note on (WaitFor 'status.on')
    # Windows' own curl insists on a list of revoked certificates, which the app fetches from the filter after joining.
    Note revocation_list (Until { (Get-Page 'https://api.ipify.org') -match '^200' } 45)
    Note all_through_the_server ((curl.exe -s --max-time 20 https://api.ipify.org) -eq $Server)
    Note nothing_beside_it ((Beside '1.1.1.1' 443) -eq 'blocked')
    $seen = Get-Page $picture
    Note picture_blurred ($seen -eq '200 blur')
    $worse = foreach ($site in $sites) { $answer = Get-Page $site; Write-Host "$site before $($direct[$site]) now $answer"; if ($answer -notmatch '^200' -and $answer.Split(' ')[0] -ne $direct[$site]) { $site } }
    Note pages (-not $worse)
    Write-Host '--- with the filter'
    $pages_seen = Start-Browsers; $pages_seen | Out-Host
    foreach ($name in 'MicrosoftEdge', 'chrome', 'firefox') { $own = @($pages_seen | Where-Object { $_ -like "$name *" }); Note $name (($own -notmatch 'aborted once').Count -eq $sites.Count -and -not ($own -match "FAILED|Privacy error|Warning: ")) }
    # Not passed or failed, only told: programs that bring their own list of trusted certificates.
    foreach ($program in @(
        @('PowerShell', { (Invoke-WebRequest https://www.microsoft.com -TimeoutSec 25).StatusCode }), @('git', { git ls-remote https://github.com/git/git HEAD 2>&1 }),
        @('Node', { node -e "fetch('https://example.com').then(r=>console.log(r.status),e=>console.log(e.cause?.code))" }),
        @('Python', { python -c "import urllib.request as u;print(u.urlopen('https://example.com',timeout=20).status)" 2>&1 | Select-Object -Last 1 }),
        @('winget', { winget search --id Mozilla.Firefox --exact --disable-interactivity --accept-source-agreements 2>&1 | Select-Object -Last 1 })))
    { try { Write-Host "program $($program[0]): $(& $program[1])" } catch { Write-Host "program $($program[0]): FAILED $($_.Exception.Message)" } }

    Clear-DnsClientCache
    $updates = @(Get-Update $true); $updates | Out-Host
    # Which of the names Windows just used the filter refuses (502).
    (Get-DnsClientCache).Entry | Where-Object { $_ -match 'microsoft|windows|msft' } | Sort-Object -Unique | ForEach-Object {
        Write-Host "update name $_ https $(curl.exe -sk --ssl-no-revoke --max-time 8 -o NUL -w '%{http_code}' "https://$_/") http $(curl.exe -s --max-time 8 -o NUL -w '%{http_code}' "http://$_/")" }
    Note windows_update ([bool]($updates -match 'search result 2') -and -not ($updates -match 'FAILED|no end|download result [^2]'))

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
    Note revocation_list_removed (-not (certutil.exe -store CA | Select-String 'CRL.*' -Context 0, 3 | Where-Object { "$_" -match 'mitmproxy|Pureline' }))
    Note certificate_removed (-not (Get-ChildItem Cert:\LocalMachine\Root | Where-Object Subject -match 'mitmproxy|Pureline'))
}
catch { Note error "$($_.Exception.Message) line $($_.InvocationInfo.ScriptLineNumber)" }
finally {
    $null = Ask 'unlock', '2468'
    $null = Ask 'leave'
    Note uninstalled ((Run $App '--uninstall', '--quiet') -and -not (Get-Service 'PurelineService', 'WireGuardTunnel$Pureline' -ErrorAction SilentlyContinue) -and -not (Test-Path "$env:ProgramData\Pureline"))
    Finish
}
