param([switch]$StageOnly)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $version = (Get-Content package.json -Raw | ConvertFrom-Json).version
    if (!$StageOnly) {
        & npm.cmd run electron:build -- --win nsis --publish never
        if ($LASTEXITCODE -ne 0) { throw "Build failed ($LASTEXITCODE)" }
    }

    $output = Join-Path $PSScriptRoot 'dist-electron'
    $manifest = Join-Path $output 'latest.yml'
    $yaml = Get-Content -LiteralPath $manifest -Raw
    if ($yaml -notmatch '(?m)^version:\s*([^\r\n]+)') { throw 'Missing version in latest.yml' }
    if ($Matches[1].Trim() -ne $version) { throw 'Manifest version does not match package.json' }
    if ($yaml -notmatch '(?m)^path:\s*([^\r\n]+)') { throw 'Missing installer path in latest.yml' }
    $name = $Matches[1].Trim().Trim("'").Trim('"')
    if ([IO.Path]::GetFileName($name) -ne $name) { throw 'Invalid installer path' }
    $installer = Join-Path $output $name
    if (!(Test-Path -LiteralPath $installer)) {
        $localName = "Bank Analyzer Setup $version.exe"
        $installer = Join-Path $output $localName
    }
    $blockmap = "$installer.blockmap"
    if (!(Test-Path -LiteralPath $installer) -or !(Test-Path -LiteralPath $blockmap)) {
        throw 'Installer or blockmap missing'
    }
    if ($yaml -notmatch '(?m)^sha512:\s*([^\r\n]+)') { throw 'Missing installer checksum' }
    $expected = $Matches[1].Trim()
    $stream = [IO.File]::OpenRead($installer)
    $hash = [Security.Cryptography.SHA512]::Create()
    try { $actual = [Convert]::ToBase64String($hash.ComputeHash($stream)) }
    finally { $stream.Dispose(); $hash.Dispose() }
    if ($actual -ne $expected) { throw 'Installer checksum does not match manifest' }

    $stage = Join-Path $PSScriptRoot "release-files/$version"
    New-Item -ItemType Directory -Force -Path $stage | Out-Null
    Copy-Item -LiteralPath $manifest -Destination (Join-Path $stage 'latest.yml') -Force
    Copy-Item -LiteralPath $installer -Destination (Join-Path $stage $name) -Force
    Copy-Item -LiteralPath $blockmap -Destination (Join-Path $stage "$name.blockmap") -Force
    Write-Host "Release files prepared in $stage"
} finally {
    Pop-Location
}
