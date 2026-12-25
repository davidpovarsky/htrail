# Shared by the checks on a throwaway machine. $App is a Debug build, which has --ask.
$ErrorActionPreference = 'Stop'
if (-not $env:CI) { throw 'Only for a throwaway CI machine: this takes over all of its browsing.' }
$results = [ordered]@{}
function Note([string] $Name, $Value) { $results[$Name] = $Value; Write-Host "$(Get-Date -Format HH:mm:ss) $Name = $Value" }
function Ask([string[]] $What) {
    $p = Start-Process $App -ArgumentList (@('--ask') + $What) -Wait -PassThru
    if ($p.ExitCode) { return @{ key = 'no answer' } }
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
function Run([string] $File, [string[]] $What) { (Start-Process $File -ArgumentList $What -Wait -PassThru).ExitCode -eq 0 }
function InstalledApp { (Get-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Pureline).DisplayIcon }
function TunnelProcess { (Get-CimInstance Win32_Service -Filter "Name='WireGuardTunnel`$Pureline'").ProcessId }
function ServicePath { (Get-CimInstance Win32_Service -Filter "Name='PurelineService'").PathName }
# If the check hangs with the tunnel up, the machine could not even report that.
$guard = Start-Process pwsh -PassThru -WindowStyle Hidden -ArgumentList '-Command', 'Start-Sleep 720; Stop-Service PurelineService -Force; Stop-Service ''WireGuardTunnel$Pureline'' -Force'
# What a connection on the ordinary network card gets: 'open', 'blocked' (by the firewall, at once), 'silent', or another error.
function Beside([string] $Address, [int] $Port) {
    $card = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.InterfaceAlias -ne 'Pureline' })[0]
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
    Stop-Process $guard -Force -ErrorAction SilentlyContinue
    $results | ConvertTo-Json
    Get-WinEvent -FilterHashtable @{ LogName = 'Application'; StartTime = (Get-Date).AddMinutes(-12) } -ErrorAction SilentlyContinue |
        Where-Object Message -match 'Pureline' | Select-Object -First 10 | ForEach-Object { "$($_.TimeCreated) $($_.Message.Substring(0, [Math]::Min(700, $_.Message.Length)))" }
    if ($results.Values -contains $false -or $results.error) { exit 1 }
}
