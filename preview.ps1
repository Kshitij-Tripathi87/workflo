param(
    [ValidateSet('setup','start','stop','restart','status')][string]$Action = 'setup',
    [string[]]$Repository,
    [string]$Model
)
$ErrorActionPreference = 'Stop'
$folder = Join-Path $env:LOCALAPPDATA 'WorkfloPreview'
$python = Join-Path $folder 'venv\Scripts\python.exe'
$launcher = Join-Path $PSScriptRoot 'scripts\preview.py'
function Invoke-PreviewCommand([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Workflo command failed ($LASTEXITCODE) using $Executable" }
}
if ($Action -eq 'setup') {
    if (-not $Repository -and -not (Test-Path (Join-Path $PSScriptRoot '.git')) -and -not (Test-Path (Join-Path $folder 'config.json'))) {
        $Repository = @(Read-Host 'Enter the full path to a trusted local Git checkout')
    }
    foreach ($path in $Repository) {
        if (-not $path -or -not (Test-Path -LiteralPath (Join-Path $path '.git'))) {
            throw 'Choose a Git checkout root with a .git directory or file.'
        }
    }
    foreach ($tool in 'git','node','npm.cmd','py') {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Install $tool and reopen PowerShell." }
    }
    Invoke-PreviewCommand node @('-e','if (Number(process.versions.node.split(String.fromCharCode(46))[0]) < 22) process.exit(1)')
    Invoke-PreviewCommand py @('-3.12','-c','import sys; sys.exit(sys.version_info < (3,11))')
    if (Test-Path $python) { Invoke-PreviewCommand $python @($launcher,'stop') }
    else { Invoke-PreviewCommand py @('-3.12','-m','venv',(Join-Path $folder 'venv')) }
    Invoke-PreviewCommand $python @('-m','pip','install','-r',(Join-Path $PSScriptRoot 'scripts\preview-requirements.txt'))
    Push-Location (Join-Path $PSScriptRoot 'apps\dashboard')
    $old = $env:WORKFLO_PREVIEW
    try {
        $env:WORKFLO_PREVIEW = '1'
        Invoke-PreviewCommand npm.cmd @('ci','--no-audit','--no-fund')
        Invoke-PreviewCommand npm.cmd @('run','build')
    } finally { $env:WORKFLO_PREVIEW = $old; Pop-Location }
    $Action = 'start'
}
if (-not (Test-Path $python)) { throw 'Run .\preview.ps1 setup first.' }
$options = @($launcher,$Action)
foreach ($path in $Repository) { $options += @('--repo',(Resolve-Path -LiteralPath $path).Path) }
if ($Model) { $options += @('--model',$Model) }
Invoke-PreviewCommand $python $options
