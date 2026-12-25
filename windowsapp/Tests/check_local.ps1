# Installer, lock, update, going back, removal from the account and uninstall, against the join service on this same machine.
# The tunnel is up but nobody answers at its other end, so this also shows what leaks past it. No live server is involved.
. "$PSScriptRoot/common.ps1"
$root = Resolve-Path "$PSScriptRoot/.."
$feed = (New-Item -ItemType Directory -Force "$root/out/feed").FullName
$key = [Security.Cryptography.ECDsa]::Create([Security.Cryptography.ECCurve+NamedCurves]::nistP256)
$env:PURELINE_UPDATE_PRIVATE_KEY = $key.ExportPkcs8PrivateKeyPem()
$properties = '-p:PurelineJoinUrl=http://127.0.0.1:8097', '-p:PurelineUpdateUrl=http://127.0.0.1:8098/latest.json', "-p:PurelineUpdateKey=$([Convert]::ToBase64String($key.ExportSubjectPublicKeyInfo()))"
$make = @{ Configuration = 'Debug'; Properties = $properties; DownloadFolder = 'http://127.0.0.1:8098' }
& "$root/release.ps1" -Version 1.0.0 -Out "$root/out/one" @make
& "$root/release.ps1" -Version 1.0.1 -Out "$root/out/two" @make -NoInstaller
& "$root/release.ps1" -Version 1.0.2 -Out "$root/out/broken" @make -NoInstaller -ExtraFile 'broken-for-test'
$App = "$root\out\one\app\Pureline.exe"
$ca = New-SelfSignedCertificate -Subject 'CN=Pureline test' -CertStoreLocation Cert:\CurrentUser\My
"-----BEGIN CERTIFICATE-----`n$([Convert]::ToBase64String($ca.RawData, 'InsertLineBreaks'))`n-----END CERTIFICATE-----" | Set-Content "$root/out/ca.pem"
$servers = @(
    Start-Process python -PassThru -WindowStyle Hidden -ArgumentList '-B', "$root/../macapp/Tests/join_service.py", "$root/out/ca.pem", "$root/out/ready.json", '8097'
    Start-Process python -PassThru -WindowStyle Hidden -ArgumentList '-m', 'http.server', '8098', '--bind', '127.0.0.1', '--directory', $feed)
try {
    Note installed (Run "$root\out\one\Pureline-Setup.exe" '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
    $code = (Get-Content "$root/out/ready.json" | ConvertFrom-Json).codes[0]
    Note starts_empty ((Ask 'state').state.Joined -eq $false)
    Note internet_before ((Beside '1.1.1.1' 443) -eq 'open')
    Note joined ((Ask 'join', $code).state.Joined)
    Note tunnel_up (Until { (Get-NetAdapter Pureline -ErrorAction SilentlyContinue).Status -eq 'Up' })
    Note nothing_leaks (Until { (Beside '1.1.1.1' 443) -eq 'blocked' } 15)
    Note names_do_not_leak ((Beside '10.1.0.77' 53) -eq 'blocked')
    Note home_network_works ((Beside '10.1.0.77' 9100) -ne 'blocked')
    Note never_says_on ((Ask 'state').key -ne 'status.on')
    Note locks_only_when_approved ((Ask 'lock', '2468').state.Error -eq 'lock.notReady')
    $null = Ask 'trust'
    Note locked ((Ask 'lock', '2468').state.Locked)
    Note off_refused ((Ask 'off').state.Error -eq 'lock.held')
    Note uninstall_refused (-not (Run (InstalledApp) '--uninstall', '--quiet'))
    # Not Stop-Service: the app may start the connection again before Stop-Service has seen it stopped, and then that fails.
    $first = TunnelProcess
    sc.exe stop 'WireGuardTunnel$Pureline' | Out-Host
    Note comes_back_when_stopped (Until { $now = TunnelProcess; $now -and $now -ne $first } 30)
    Note still_blocks_after_that (Until { (Beside '1.1.1.1' 443) -eq 'blocked' } 15)
    Note wrong_code ((Ask 'unlock', '1111').state.Error -eq 'lock.wrong')

    $before = TunnelProcess
    Copy-Item "$root/out/two/Pureline-1.0.1.zip", "$root/out/two/latest.json" $feed
    Note updated (Until { (Ask 'state').state.Version -eq '1.0.1' } 90)
    Note filtering_did_not_stop ($before -and $before -eq (TunnelProcess))
    Note still_locked ((Ask 'state').state.Locked)
    Note listed_as_new (Until { (InstalledApp) -match '\\1\.0\.1\\' } 20)
    Copy-Item "$root/out/broken/Pureline-1.0.2.zip", "$root/out/broken/latest.json" $feed -Force
    Note broken_update_was_tried (Until { (ServicePath) -match '\\1\.0\.2\\' } 60)
    Note went_back (Until { (ServicePath) -match '\\1\.0\.1\\' -and (Ask 'state').state.Version -eq '1.0.1' } 120)
    Note still_listed ((InstalledApp) -match '\\1\.0\.1\\')

    $null = Invoke-RestMethod 'http://127.0.0.1:8097/remove-all'
    Note learns_it_was_removed (Until { (Ask 'state').state.Removed } 60)
    Note removal_opens_the_lock (-not (Ask 'state').state.Locked)
    Note left (-not (Ask 'leave').state.Joined)
    Note internet_after (Until { (Beside '1.1.1.1' 443) -eq 'open' } 15)
}
catch { Note error "$($_.Exception.Message) line $($_.InvocationInfo.ScriptLineNumber)" }
finally {
    Note uninstalled ((Run (InstalledApp) '--uninstall', '--quiet') -and -not (Get-Service 'PurelineService', 'WireGuardTunnel$Pureline' -ErrorAction SilentlyContinue) -and -not (Test-Path "$env:ProgramData\Pureline"))
    Stop-Process $servers -Force -ErrorAction SilentlyContinue
    Finish
}
