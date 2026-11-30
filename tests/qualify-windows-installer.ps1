param([Parameter(Mandatory)][string]$Manager)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$managerPath = (Resolve-Path -LiteralPath $Manager).Path
$version = python -c "import sys,tomllib; print(tomllib.load(open(sys.argv[1],'rb'))['package']['version'])" (Join-Path $repo 'plenty.toml')
if ($LASTEXITCODE -ne 0) { throw 'Could not read the manager package version' }

$work = Join-Path ([IO.Path]::GetTempPath()) ("manager qualification " + [Guid]::NewGuid())
$originalHome = $env:PLENTY_MANAGER_HOME
try {
    $name = "plenty-manager-$version-x86_64-pc-windows-msvc"
    $package = New-Item -ItemType Directory -Path (Join-Path $work $name) -Force
    Copy-Item -LiteralPath $managerPath -Destination (Join-Path $package.FullName 'plenty-manager.exe')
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
    if ((Get-FileHash -LiteralPath $managerPath).Hash -ne (Get-FileHash -LiteralPath $installed).Hash) {
        throw 'Installed manager differs from the packaged executable'
    }
    foreach ($tool in 'plenty.exe', 'plentyc.exe') {
        if (!(Test-Path -LiteralPath (Join-Path $bin $tool) -PathType Leaf)) { throw "Missing $tool proxy" }
    }
} finally {
    $env:PLENTY_MANAGER_HOME = $originalHome
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
}
