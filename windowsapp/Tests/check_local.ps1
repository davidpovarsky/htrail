# Installer, lock, update, going back, removal from the account and uninstall, against the join service on this same machine.
# The tunnel is up but nobody answers at its other end, so this also shows what leaks past it. No live server is involved.
. "$PSScriptRoot/common.ps1"
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'Requires a throwaway GitHub-hosted runner.' }
$services = 'PurelineService', 'WireGuardTunnel$Pureline'
$data = "$env:ProgramData\Pureline"
$programs = "$env:ProgramFiles\Pureline"
$entry = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Pureline'
$shortcut = "$([Environment]::GetFolderPath('CommonPrograms'))\Pureline.lnk"
if ((Get-Service $services -ErrorAction SilentlyContinue) -or (Test-Path $data) -or (Test-Path $programs) -or (Test-Path $entry)) {
    throw 'Requires a clean runner.'
}
function Refused([string[]] $What) {
    sc.exe @What | Out-Host
    return $LASTEXITCODE -eq 5
}
function MainService { Get-CimInstance Win32_Service -Filter "Name='PurelineService'" }
function Permissions([string] $Name) {
    $acl = sc.exe sdshow $Name | Where-Object { $_ -match '^[OGDS]:' }
    if (-not $acl) { throw "Cannot read permissions for $Name" }
    return $acl.Trim()
}
function AccessRules([string] $Text) {
    $acl = [Security.AccessControl.RawSecurityDescriptor]::new($Text).DiscretionaryAcl
    if (-not $acl -or $acl.Count -eq 0) { throw 'Missing service access rules' }
    # A service has no children. Combine grants to the same SID, ignoring order and inheritance metadata.
    if (-not ($acl | Where-Object AceType -ne 'AccessAllowed')) {
        $rights = @{}
        foreach ($ace in $acl) {
            if ($ace.AceFlags -band [Security.AccessControl.AceFlags]::InheritOnly) { continue }
            $sid = $ace.SecurityIdentifier.Value
            $rights[$sid] = [int]$rights[$sid] -bor $ace.AccessMask
        }
        return ($rights.Keys | Sort-Object | ForEach-Object { "$_=$($rights[$_])" }) -join ','
    }
    # For denies and special rules, order matters.
    $rules = foreach ($ace in $acl) {
        $bytes = [byte[]]::new($ace.BinaryLength)
        $ace.GetBinaryForm($bytes, 0)
        [Convert]::ToHexString($bytes)
    }
    return $rules -join ','
}
function Restored([string] $Name) {
    $before = $original[$Name]
    $after = Permissions $Name
    if ($before -cne $after) { Write-Host "$Name before $before"; Write-Host "$Name after  $after" }
    return (AccessRules $before) -ceq (AccessRules $after)
}
function AllGone {
    -not (Get-Service $services -ErrorAction SilentlyContinue) -and -not (Test-Path $data) -and
        -not (Test-Path $programs) -and -not (Test-Path $entry) -and -not (Test-Path $shortcut) -and
        -not (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run' -ErrorAction SilentlyContinue).Pureline -and
        (-not $ca -or -not (Test-Path "Cert:\LocalMachine\Root\$($ca.Thumbprint)"))
}
$root = Resolve-Path "$PSScriptRoot/.."
$feed = (New-Item -ItemType Directory -Force "$root/out/feed").FullName
$key = [Security.Cryptography.ECDsa]::Create([Security.Cryptography.ECCurve+NamedCurves]::nistP256)
$env:PURELINE_UPDATE_PRIVATE_KEY = $key.ExportPkcs8PrivateKeyPem()
$properties = '-p:PurelineJoinUrl=http://127.0.0.1:8097', '-p:PurelineUpdateUrl=http://127.0.0.1:8098/latest.json', "-p:PurelineUpdateKey=$([Convert]::ToBase64String($key.ExportSubjectPublicKeyInfo()))"
$make = @{ Configuration = 'Debug'; Properties = $properties; DownloadFolder = 'http://127.0.0.1:8098' }
& "$root/release.ps1" -Version 1.0.0 -Out "$root/out/one" @make
& "$root/release.ps1" -Version 1.0.1 -Out "$root/out/two" @make -NoInstaller
& "$root/release.ps1" -Version 1.0.2 -Out "$root/out/broken" @make -NoInstaller -ExtraFile 'broken-for-test'
& "$root/release.ps1" -Version 1.0.3 -Out "$root/out/manual" @make
Remove-Item Env:PURELINE_UPDATE_PRIVATE_KEY
$App = "$root\out\one\app\Pureline.exe"
$original = @{}
$servers = @()
try {
    $ca = New-SelfSignedCertificate -Subject 'CN=Pureline test' -CertStoreLocation Cert:\CurrentUser\My
    "-----BEGIN CERTIFICATE-----`n$([Convert]::ToBase64String($ca.RawData, 'InsertLineBreaks'))`n-----END CERTIFICATE-----" | Set-Content "$root/out/ca.pem"
    $servers += Start-Process python -PassThru -WindowStyle Hidden -ArgumentList '-B', "$root/../macapp/Tests/join_service.py", "$root/out/ca.pem", "$root/out/ready.json", '8097'
    $servers += Start-Process python -PassThru -WindowStyle Hidden -ArgumentList '-m', 'http.server', '8098', '--bind', '127.0.0.1', '--directory', $feed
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
    foreach ($name in $services) { $original[$name] = Permissions $name }
    Note locked ((Ask 'lock', '2468').state.Locked)
    if (-not $results.locked) { throw 'lock failed' }
    Note off_refused ((Ask 'off').state.Error -eq 'lock.held')
    Note uninstall_refused (-not (Run (InstalledApp) '--uninstall', '--quiet'))
    foreach ($name in $services) {
        Note "stop_$name" (Refused 'stop', $name)
        Note "disable_$name" (Refused 'config', $name, 'start=', 'disabled')
        Note "change_$name" (Refused 'description', $name, 'test')
        Note "delete_$name" (Refused 'delete', $name)
        if (-not $results["delete_$name"]) { throw "could delete $name" }
    }
    $before = TunnelProcess
    foreach ($attempt in 1..4) {
        $first = (MainService).ProcessId
        if (-not $first) { throw 'no service process' }
        Stop-Process -Id $first -Force
        Note "recovers_$attempt" (Until {
            $now = MainService
            $now.State -eq 'Running' -and $now.ProcessId -ne $first -and (Ask 'state').state.Locked
        } 12)
    }
    Note tunnel_kept_running ($before -and $before -eq (TunnelProcess))
    Note still_blocks_after_that (Until { (Beside '1.1.1.1' 443) -eq 'blocked' } 15)
    Note wrong_code ((Ask 'unlock', '1111').state.Error -eq 'lock.wrong')
    Note code_opens_lock ((Ask 'unlock', '2468').state.Locked -eq $false)
    foreach ($name in $services) { Note "code_restores_$name" (Restored $name) }
    Note locked_again ((Ask 'lock', '2468').state.Locked)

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
    Note rollback_kept_lock ((Ask 'state').state.Locked -and (Refused 'stop', 'PurelineService') -and $before -eq (TunnelProcess))
    Note older_refused (-not (Run "$root\out\one\Pureline-Setup.exe" '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'))
    # The installer already built above keeps the original signature. Give the loose copy a different one.
    $other = [Security.Cryptography.ECDsa]::Create([Security.Cryptography.ECCurve+NamedCurves]::nistP256)
    $foreign = Get-Content "$root/out/manual/latest.json" | ConvertFrom-Json
    $foreign.Signature = [Convert]::ToBase64String($other.SignData([Convert]::FromBase64String($foreign.Release), [Security.Cryptography.HashAlgorithmName]::SHA256))
    $foreign | ConvertTo-Json -Compress | Set-Content "$root/out/manual/latest.json" -NoNewline
    Copy-Item "$root/out/manual/Pureline-1.0.3.zip" "$root/out/manual/package.zip"
    Note foreign_refused (-not (Run "$root/out/manual/app/Pureline.exe" '--install') -and (Ask 'state').state.Version -eq '1.0.1')
    $log = "$env:RUNNER_TEMP\manual-install.log"
    Remove-Item -LiteralPath "$data\installer-error" -ErrorAction SilentlyContinue
    Note manual_update (Run "$root\out\manual\Pureline-Setup.exe" '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=$log")
    if (-not $results.manual_update) {
        Select-String -Path $log -Pattern 'package.zip|latest.json|exit code|error' -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_.Line }
        Get-Content "$data\installer-error" -ErrorAction SilentlyContinue | Out-Host
    }
    $after = (Ask 'state').state
    Note manual_kept_lock ($after.Version -eq '1.0.3' -and $after.Locked -and $before -eq (TunnelProcess) -and (Refused 'stop', 'PurelineService'))

    $null = Invoke-RestMethod 'http://127.0.0.1:8097/remove-all'
    Note learns_it_was_removed (Until { (Ask 'state').state.Removed } 60)
    Note removal_opens_the_lock ((Ask 'state').state.Locked -eq $false -and -not (Test-Path "$data\lock.bin"))
    foreach ($name in $services) { Note "removal_restores_$name" (Restored $name) }
    Restart-Service PurelineService
    Note still_open (Until { (Ask 'state').state.Locked -eq $false } 15)
    Note left ((Ask 'leave').state.Joined -eq $false)
    Note internet_after (Until { (Beside '1.1.1.1' 443) -eq 'open' } 15)
}
catch { Note error "$($_.Exception.Message) line $($_.InvocationInfo.ScriptLineNumber)" }
finally {
    try {
        if (Test-Path "$data\lock.bin") { $null = Ask 'unlock', '2468' }
        Note uninstalled ((Run $App '--uninstall', '--quiet') -and (Until { AllGone } 10))
    }
    catch { Note cleanup_error $_.Exception.Message; Note uninstalled $false }
    finally {
        if (-not $results.uninstalled) {
            # Only this runner's two services and the permissions saved before this test locked them.
            foreach ($name in $services) {
                if ($original[$name]) {
                    $access = [Security.AccessControl.RawSecurityDescriptor]::new($original[$name]).GetSddlForm('Access')
                    sc.exe sdset $name $access | Out-Host
                }
                sc.exe stop $name | Out-Host
            }
            Remove-Item -LiteralPath "$data\lock.bin" -Force -ErrorAction SilentlyContinue
            try { $null = Run $App '--uninstall', '--quiet' } catch { Note retry_error $_.Exception.Message }
        }
        foreach ($server in $servers) { Stop-Process -InputObject $server -Force -ErrorAction SilentlyContinue }
        if ($ca) { Remove-Item -LiteralPath "Cert:\CurrentUser\My\$($ca.Thumbprint)" -DeleteKey -ErrorAction SilentlyContinue }
        Note clean (AllGone)
    }
    Finish
}
