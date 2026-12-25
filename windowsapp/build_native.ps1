# Builds WireGuard's own service library from its pinned source, and takes its signed driver library.
# Only the three downloads this library needs, with the versions and hashes from WireGuard's build.bat:
# the full script also fetches unrelated tools, and one of those servers was down. Output: windowsapp/native (not in Git).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$commit = 'f0605c3e3dcc5ff801e19158fd6255378b99e17c' # v1.1.1
$downloads = @(
    @('go', 'https://go.dev/dl/go1.27.1.windows-amd64.zip', 'a3911b5e0e1b1053f25ed0675f4c1c6aad1e2bfcf253df2b9be4caabd2edd95d'),
    @('mingw', 'https://download.wireguard.com/windows-toolchain/distfiles/llvm-mingw-20260311-ucrt-x86_64.zip', 'dd4c67d98959479c7be2fb6709ba074475991590848cb9d0eb2620be06b182e1'),
    @('driver', 'https://download.wireguard.com/wireguard-nt/wireguard-nt-1.1.zip', 'dceb30a9bc4be48cce0f74160fc88a585a2c2627366e8f846fc6658f9038dace'))
$native = Join-Path $PSScriptRoot 'native'
$work = Join-Path ($env:RUNNER_TEMP ?? $env:TEMP) 'pureline-native'
$source = Join-Path $work 'source'
New-Item -ItemType Directory -Force $native, $work | Out-Null
if (-not (Test-Path $source)) { git clone -q https://github.com/WireGuard/wireguard-windows $source }
git -C $source checkout -q --force $commit
if ($LASTEXITCODE) { throw 'WireGuard source not found' }
Copy-Item "$PSScriptRoot\home_network.go" "$source\tunnel\firewall\"
$rules = "$source\tunnel\firewall\blocker.go"
$text = [IO.File]::ReadAllText($rules)
$place = "err = permitDHCPIPv4(session, baseObjects, 12)"
if ($text.Split($place).Count -ne 2) { throw 'WireGuard''s firewall changed; look at home_network.go again' }
[IO.File]::WriteAllText($rules, $text.Replace($place, "err = permitHomeNetwork(session, baseObjects, 12)`n`t`t`tif err != nil {`n`t`t`t`treturn wrapErr(err)`n`t`t`t}`n`n`t`t`t$place"))
foreach ($item in $downloads) {
    $name, $url, $hash = $item
    $folder = Join-Path $work $name
    if (Test-Path $folder) { continue }
    $zip = "$folder.zip"
    Invoke-WebRequest $url -OutFile $zip -MaximumRetryCount 3 -RetryIntervalSec 5
    if ((Get-FileHash $zip).Hash -ne $hash) { throw "$name does not match its hash" }
    New-Item -ItemType Directory "$folder.new" | Out-Null
    tar -xf $zip -C "$folder.new"
    if ($LASTEXITCODE) { throw "$name could not be opened" }
    Move-Item "$folder.new" $folder
    Remove-Item $zip
}
$env:GOROOT = "$work\go\go"
$env:GOPATH = "$work\gopath"
$env:GOTOOLCHAIN = 'local'
$env:GOOS = 'windows'; $env:GOARCH = 'amd64'; $env:CGO_ENABLED = '1'
$env:CGO_CFLAGS = '-O3 -Wall -Wno-unused-function -Wno-switch -std=gnu11 -DWINVER=0x0A00'
$env:CC = 'x86_64-w64-mingw32-gcc'
$env:PATH = "$env:GOROOT\bin;$((Get-ChildItem "$work\mingw" -Directory)[0].FullName)\bin;$env:PATH"
go -C $source build -buildmode c-shared '-ldflags=-w -s' -trimpath -o "$native\tunnel.dll" ./embeddable-dll-service
if ($LASTEXITCODE) { throw 'WireGuard build failed' }
Remove-Item "$native\tunnel.h" -ErrorAction SilentlyContinue
Copy-Item (Get-ChildItem "$work\driver" -Recurse -Filter wireguard.dll | Where-Object { $_.Directory.Name -eq 'amd64' }).FullName $native
$signature = Get-AuthenticodeSignature "$native\wireguard.dll"
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'WireGuard LLC') { throw 'The driver library is not signed by WireGuard' }
Get-ChildItem $native | Select-Object Name, Length
