# Builds WireGuard's own service library from its pinned source, and takes its signed driver library.
# Their script checks the hash of everything it downloads. Output: windowsapp/native (not in Git).
$ErrorActionPreference = 'Stop'
$commit = 'f0605c3e3dcc5ff801e19158fd6255378b99e17c' # v1.1.1
$native = Join-Path $PSScriptRoot 'native'
$source = Join-Path ($env:RUNNER_TEMP ?? $env:TEMP) 'pureline-wireguard-windows'
if (-not (Test-Path $source)) { git clone -q https://github.com/WireGuard/wireguard-windows $source }
git -C $source checkout -q $commit
if ($LASTEXITCODE) { throw 'WireGuard source not found' }
cmd /c "$source\embeddable-dll-service\build.bat"
if ($LASTEXITCODE) { throw 'WireGuard build failed' }
New-Item -ItemType Directory -Force $native | Out-Null
Copy-Item "$source\embeddable-dll-service\amd64\tunnel.dll", "$source\.deps\wireguard-nt\bin\amd64\wireguard.dll" $native
$signature = Get-AuthenticodeSignature "$native\wireguard.dll"
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'WireGuard LLC') { throw 'The driver library is not signed by WireGuard' }
