# Makes everything one version needs: Pureline-Setup.exe for people, and for updates a package with a signed latest.json.
# PURELINE_UPDATE_PRIVATE_KEY (PEM, P-256) signs latest.json; its public half goes in PurelineUpdateKey. Without it there is no update package.
# PURELINE_SIGN is the command that puts a code signature on a file, with {file} in it. Without it Windows warns about the installer.
param([Parameter(Mandatory)] [version] $Version, [string] $Out = 'out', [string] $DownloadFolder, [string] $Configuration = 'Release',
    [string[]] $Properties = @(), [string] $ExtraFile, [switch] $NoInstaller)
$ErrorActionPreference = 'Stop'
$folder = (New-Item -ItemType Directory -Force $Out).FullName
$app = Join-Path $folder 'app'
if (Test-Path $app) { Remove-Item -Recurse $app }
dotnet publish "$PSScriptRoot/Pureline" -c $Configuration -r win-x64 --self-contained "-p:Version=$Version" @Properties -o $app -v q
if ($LASTEXITCODE) { throw 'build failed' }
if ($ExtraFile) { New-Item "$app/$ExtraFile" | Out-Null }
function Sign([string] $File) {
    if (-not $env:PURELINE_SIGN) { return }
    cmd /c $env:PURELINE_SIGN.Replace('{file}', "`"$File`"")
    if ($LASTEXITCODE -or (Get-AuthenticodeSignature $File).Status -ne 'Valid') { throw "not signed: $File" }
}
Sign "$app/Pureline.exe"
Sign "$app/Pureline.dll"
Sign "$app/tunnel.dll"
$signed = @()
if ($env:PURELINE_UPDATE_PRIVATE_KEY) {
    $package = "Pureline-$Version.zip"
    if (Test-Path "$folder/$package") { Remove-Item "$folder/$package" }
    [IO.Compression.ZipFile]::CreateFromDirectory($app, "$folder/$package")
    $release = [Text.Encoding]::UTF8.GetBytes((@{ Version = "$Version"; Url = "$DownloadFolder/$package"; Sha256 = (Get-FileHash "$folder/$package").Hash } | ConvertTo-Json -Compress))
    $key = [Security.Cryptography.ECDsa]::Create()
    $key.ImportFromPem($env:PURELINE_UPDATE_PRIVATE_KEY)
    $signature = $key.SignData($release, [Security.Cryptography.HashAlgorithmName]::SHA256)
    @{ Release = [Convert]::ToBase64String($release); Signature = [Convert]::ToBase64String($signature) } | ConvertTo-Json -Compress | Set-Content "$folder/latest.json" -NoNewline
    $signed = @("/DPackage=$folder/$package")
}
if (-not $NoInstaller) {
    & "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" /Q "/DVersion=$Version" "/DApp=$app" "/DOut=$folder" @signed "$PSScriptRoot/installer.iss"
    if ($LASTEXITCODE) { throw 'installer failed' }
    Sign "$folder/Pureline-Setup.exe"
}
