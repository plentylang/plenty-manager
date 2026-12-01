param(
    [Parameter(Mandatory)][string]$Manager,
    [string]$CompilerSource,
    [string]$Out
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$managerPath = (Resolve-Path -LiteralPath $Manager).Path
$version = python -c "import sys,tomllib; print(tomllib.load(open(sys.argv[1],'rb'))['package']['version'])" (Join-Path $repo 'plenty.toml')
if ($LASTEXITCODE -ne 0) { throw 'Could not read the manager package version' }

$work = Join-Path ([IO.Path]::GetTempPath()) ("manager qualification " + [Guid]::NewGuid())
$originalHome = $env:PLENTY_MANAGER_HOME
$originalLocalAppData = $env:LOCALAPPDATA
try {
    $name = "plenty-manager-$version-x86_64-pc-windows-msvc"
    $package = New-Item -ItemType Directory -Path (Join-Path $work $name) -Force
    Copy-Item -LiteralPath $managerPath -Destination (Join-Path $package.FullName 'plenty-manager.exe')
    if ($Out) {
        $compilerRepo = (Resolve-Path -LiteralPath $CompilerSource).Path
        $build = Split-Path -Parent $managerPath
        foreach ($file in 'README.md', 'LICENSE-MIT', 'LICENSE-APACHE') {
            Copy-Item -LiteralPath (Join-Path $repo $file) -Destination $package.FullName
        }
        $receipt = Get-Content -Raw -LiteralPath (Join-Path $build 'build.json') | ConvertFrom-Json
        $revision = git -C $compilerRepo rev-parse HEAD
        if ($LASTEXITCODE -ne 0) { throw 'Could not identify bootstrap compiler source' }
        $receipt | Add-Member -NotePropertyName compiler_revision -NotePropertyValue $revision
        $receipt | ConvertTo-Json | Set-Content -Encoding utf8 -LiteralPath (Join-Path $package.FullName 'build.json')
        $notices = Join-Path $package.FullName 'THIRD-PARTY-NOTICES.md'
        python -X utf8 (Join-Path $compilerRepo 'scripts/release/third_party_notices.py') --repo $compilerRepo --target x86_64-pc-windows-msvc --out $notices
        if ($LASTEXITCODE -ne 0) { throw 'Could not generate runtime notices' }
        $rustRoot = rustc --print sysroot
        if ($LASTEXITCODE -ne 0) { throw 'Could not locate the Rust sysroot' }
        $docs = Join-Path $rustRoot 'share/doc/rust'
        $licenses = New-Item -ItemType Directory -Force -Path (Join-Path $package.FullName 'licenses/rust')
        Copy-Item -LiteralPath (Join-Path $docs 'COPYRIGHT-library.html') -Destination $licenses.FullName
        $texts = @(Get-ChildItem -LiteralPath (Join-Path $docs 'licenses') -Filter '*.txt')
        if (-not $texts.Count) { throw 'Missing Rust license texts' }
        $texts | Copy-Item -Destination $licenses.FullName
    }
    $archive = Join-Path $work "$name.zip"
    Compress-Archive -LiteralPath $package.FullName -DestinationPath $archive
    python (Join-Path $repo 'scripts/render-installers.py') $version $work
    if ($LASTEXITCODE -ne 0) { throw 'Installer generation failed' }

    # Replace only the download. The generated installer checks the digest,
    # expands the real ZIP and invokes its executable.
    $expectedUrl = "https://github.com/plentylang/plenty-manager/releases/download/v$version/$name.zip"
    function Invoke-WebRequest {
        param([switch]$UseBasicParsing, [string]$Uri, [string]$OutFile)
        if ($Uri -cne $expectedUrl) { throw "Unexpected download URL $Uri" }
        Copy-Item -LiteralPath $fixture -Destination $OutFile
    }

    $env:PLENTY_MANAGER_HOME = Join-Path $work 'manager home'
    $installer = Join-Path $work 'install.ps1'
    $fixture = Join-Path $work 'corrupt.zip'
    [IO.File]::WriteAllText($fixture, 'wrong archive')
    try {
        & $installer
        throw 'Installer accepted a corrupt archive'
    } catch {
        if ($_.Exception.Message -ne 'Downloaded manager archive failed SHA-256 verification') { throw }
    }
    if (Test-Path -LiteralPath $env:PLENTY_MANAGER_HOME) { throw 'Corrupt archive reached setup' }

    $fixture = $archive
    & $installer
    $bin = Join-Path $env:PLENTY_MANAGER_HOME 'bin'
    $installed = Join-Path $bin 'plenty-manager.exe'
    $digest = (Get-FileHash -LiteralPath $managerPath).Hash
    foreach ($tool in 'plenty-manager.exe', 'plenty.exe', 'plentyc.exe') {
        if ((Get-FileHash -LiteralPath (Join-Path $bin $tool)).Hash -ne $digest) {
            throw "Installed $tool differs from the packaged executable"
        }
    }
    & $installed --version
    if ($LASTEXITCODE -ne 0) { throw 'Installed manager could not start' }

    # Resume a partial install, accepting identical executables already present.
    Remove-Item -LiteralPath (Join-Path $bin 'plentyc.exe')
    & $installer
    if ((Get-FileHash -LiteralPath (Join-Path $bin 'plentyc.exe')).Hash -ne $digest) {
        throw 'Retry did not restore the missing proxy'
    }
    $other = Join-Path $bin 'plenty.exe'
    [IO.File]::WriteAllText($other, 'keep this file')
    & $managerPath setup
    if ($LASTEXITCODE -eq 0 -or [IO.File]::ReadAllText($other) -ne 'keep this file') {
        throw 'Setup accepted or replaced a conflicting executable'
    }
    if (@(Get-ChildItem -LiteralPath $bin -Force -Filter '.publish-*').Count -ne 0) {
        throw 'Setup left staged files behind'
    }
    # Direct download and launch defaults to the current user's local app data.
    Remove-Item Env:PLENTY_MANAGER_HOME
    $env:LOCALAPPDATA = Join-Path $work 'local app data'
    $bootstrap = Join-Path (Split-Path -Parent $managerPath) 'plenty-manager-init.exe'
    & $bootstrap
    if ($LASTEXITCODE -ne 0) { throw 'Direct bootstrap failed' }
    $defaultBin = Join-Path $env:LOCALAPPDATA 'plenty-manager/bin'
    foreach ($tool in 'plenty-manager.exe', 'plenty.exe', 'plentyc.exe') {
        if ((Get-FileHash -LiteralPath (Join-Path $defaultBin $tool)).Hash -ne $digest) {
            throw "Direct bootstrap installed an unexpected $tool"
        }
    }
    if ($Out) {
        $dist = New-Item -ItemType Directory -Force -Path $Out
        foreach ($file in $archive, $bootstrap) {
            $leaf = Split-Path -Leaf $file
            Copy-Item -LiteralPath $file -Destination $dist.FullName
            $sha = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
            "$sha *$leaf" | Set-Content -Encoding ascii -LiteralPath (Join-Path $dist.FullName "$leaf.sha256")
        }
        Copy-Item -LiteralPath $installer -Destination $dist.FullName
    }
} finally {
    $env:PLENTY_MANAGER_HOME = $originalHome
    $env:LOCALAPPDATA = $originalLocalAppData
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
}
