# Shared by the checks on a throwaway machine. $App is a Debug build, which has --ask.
$ErrorActionPreference = 'Stop'
if (-not $env:CI) { throw 'Only for a throwaway CI machine: this takes over all of its browsing.' }
$results = [ordered]@{}
# While the tunnel is up the machine may lose GitHub, and with it what was printed; the file is shown by a later step.
Start-Transcript "$env:RUNNER_TEMP/check.log" | Out-Null
# Not Start-Process -Wait: that also waits for everything the program started.
function Start-Limited([string] $File, [string[]] $What, [int] $Seconds) {
    $p = Start-Process $File -ArgumentList $What -PassThru
    $null = $p.Handle  # without it the exit code is lost
    if ($p.WaitForExit($Seconds * 1000)) { return $p.ExitCode }
    Write-Host "no end after $Seconds seconds: $File $What"; $p.Kill($true); return -1
}
function Note([string] $Name, $Value) { $results[$Name] = $Value; Write-Host "$(Get-Date -Format HH:mm:ss) $Name = $Value" }
function Ask([string[]] $What) {
    if ((Start-Limited $App (@('--ask') + $What) 95) -ne 0) { return @{ key = 'no answer' } }
    $lines = Get-Content pureline-state.json
    return @{ state = $lines[0] | ConvertFrom-Json; key = $lines[1] }
}
function Until([scriptblock] $Condition, [int] $Seconds = 40) {
    $end = (Get-Date).AddSeconds($Seconds)
    do { if (& $Condition) { return $true }; Start-Sleep -Milliseconds 700 } while ((Get-Date) -lt $end)
    $now = Ask 'state'; Write-Host "still $($now.key) $($now.state.Error)"
    return $false
}
function WaitFor([string] $Key) { Until { (Ask 'state').key -eq $Key } }
function Run([string] $File, [string[]] $What) { (Start-Limited $File $What 150) -eq 0 }
function InstalledApp { (Get-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Pureline).DisplayIcon }
function TunnelProcess { (Get-CimInstance Win32_Service -Filter "Name='WireGuardTunnel`$Pureline'").ProcessId }
function ServicePath { (Get-CimInstance Win32_Service -Filter "Name='PurelineService'").PathName }
# What a connection on the ordinary network card gets: 'open', 'blocked' (by the firewall, at once), 'silent', or another error.
function Beside([string] $Address, [int] $Port) {
    # Not Get-NetIPConfiguration: it fails altogether when one card of the machine is listed twice.
    $card = Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Where-Object InterfaceAlias -ne 'Pureline' | Sort-Object RouteMetric | Select-Object -First 1
    if (-not $card) { throw 'No ordinary network card with a way out.' }
    $socket = [Net.Sockets.Socket]::new('InterNetwork', 'Stream', 'Tcp')
    $socket.SetSocketOption('IP', 31, [Net.IPAddress]::HostToNetworkOrder([int]$card.InterfaceIndex))
    try { if ($socket.ConnectAsync($Address, $Port).Wait(3000)) { 'open' } else { 'silent' } }
    catch {
        $code = "$($_.Exception.GetBaseException().SocketErrorCode)"
        if ($code -eq 'AccessDenied') { 'blocked' } else { $code }
    }
    finally { $socket.Dispose() }
}
function Finish {
    Get-Service 'PurelineService', 'WireGuardTunnel$Pureline' -ErrorAction SilentlyContinue | Format-Table Name, Status | Out-Host
    $results | ConvertTo-Json
    Get-WinEvent -FilterHashtable @{ LogName = 'Application'; StartTime = (Get-Date).AddMinutes(-12) } -ErrorAction SilentlyContinue |
        Where-Object Message -match 'Pureline' | Select-Object -First 10 | ForEach-Object { "$($_.TimeCreated) $($_.Message.Substring(0, [Math]::Min(700, $_.Message.Length)))" }
    if ($results.Values -contains $false -or $results.error) { exit 1 }
}
