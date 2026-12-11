param([switch]$SkipInstaller)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program exited with code $LASTEXITCODE" }
}

Invoke-Checked python @('-m', 'venv', '.build-venv')
$buildPython = Join-Path $PSScriptRoot '.build-venv\Scripts\python.exe'
Invoke-Checked $buildPython @('-m', 'pip', 'install', '-r', 'requirements-build.txt')
$env:QT_QPA_PLATFORM = 'offscreen'
Invoke-Checked $buildPython @('-m', 'unittest', 'discover', '-s', 'tests', '-v')
Invoke-Checked $buildPython @('-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile',
    '--windowed', '--name', 'GloriaSyncManager', 'main.py')

$originalLocalData = $env:LOCALAPPDATA
$smokeData = Join-Path ([System.IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
try {
    $env:LOCALAPPDATA = $smokeData
    $smoke = Start-Process -FilePath '.\dist\GloriaSyncManager.exe' -ArgumentList '--background' -Wait -PassThru
    if ($smoke.ExitCode -ne 0 -or -not (Test-Path (Join-Path $smokeData 'Gloria Sync Manager\gloria.sqlite3'))) {
        throw 'Packaged background smoke test failed.'
    }
} finally {
    $env:LOCALAPPDATA = $originalLocalData
    if (Test-Path $smokeData) { Remove-Item -LiteralPath $smokeData -Recurse }
}
if (-not $SkipInstaller) {
    $compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    $compilerPath = if ($compiler) { $compiler.Source } else {
        Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
    }
    Invoke-Checked $compilerPath @('GloriaSetup.iss')
}
