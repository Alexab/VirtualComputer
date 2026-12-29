# Windows PowerShell 5.1, x64. No system Python, network requests or changes to network settings.
[CmdletBinding()]
param(
    [switch]$Run,
    [switch]$FilesOnly,
    [string]$OutputDirectory = (Join-Path ([IO.Path]::GetTempPath()) ('vc-acceptance-' + [guid]::NewGuid().ToString('N')))
)
$ErrorActionPreference = 'Stop'
if ($Run -and $FilesOnly) { throw 'Choose only one mode.' }
if (Test-Path -LiteralPath $OutputDirectory) { throw 'Choose a new, unused output directory.' }
$OutputDirectory = (New-Item -ItemType Directory -Path $OutputDirectory).FullName
$reportPath = Join-Path $OutputDirectory 'report.json'
Write-Output "Results: $reportPath"
$report = [ordered]@{
    schema = 1; status = 'incomplete'; started_utc = [DateTime]::UtcNow.ToString('o')
    run_requested = [bool]$Run; files = [ordered]@{}; steps = [ordered]@{}
    network = @(); runtime_before = @(); runtime_after = @(); blockers = @()
}

function Save-Report {
    $json = ConvertTo-Json -InputObject $report -Depth 12
    [IO.File]::WriteAllText($reportPath, $json, [Text.UTF8Encoding]::new($false))
}

function Read-Kit {
    $manifest = Join-Path $PSScriptRoot 'kit.json'
    $kit = Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($kit.schema -ne 1 -or $kit.candidate.package -ne '0.1.2' -or $kit.previous.package -ne '0.1.1') {
        throw 'Unexpected kit version.'
    }
    foreach ($spec in @($kit.candidate, $kit.previous)) {
        if ($spec.file -notmatch '^VirtualComputerSetup-[a-zA-Z0-9.-]+-x64\.exe$' -or
            $spec.sha256 -ne $kit.files.($spec.file)) { throw 'Expected a Full setup matching the manifest.' }
    }
    foreach ($name in @('verify_lifecycle.py', 'verify_offline.ps1', 'README.md', $kit.previous.file, $kit.candidate.file)) {
        $actual = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $name) -Algorithm SHA256).Hash.ToLowerInvariant()
        $report.files[$name] = $actual
        if ($actual -ne $kit.files.$name) { throw "SHA-256 mismatch: $name" }
    }
    $report.candidate = $kit.candidate
    $report.previous = $kit.previous
    return $kit
}

function Get-Runtime {
    foreach ($key in @('HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64',
                       'HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64')) {
        if (Test-Path -LiteralPath $key) {
            $vc = Get-ItemProperty -LiteralPath $key
            if ($vc.Installed -eq 1) {
                [ordered]@{ key = $key; version = [string]$vc.Version; major = $vc.Major; minor = $vc.Minor
                    build = $vc.Bld; supported = ($vc.Major -ge 14 -and ($vc.Minor -ge 30 -or $vc.Bld -ge 31000)) }
            }
        }
    }
}

function Record-Network([string]$Stage, [switch]$Routes) {
    $cards = @([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
        Where-Object { $_.NetworkInterfaceType -ne 'Loopback' } |
        ForEach-Object { [ordered]@{ type = $_.NetworkInterfaceType.ToString(); status = $_.OperationalStatus.ToString() } })
    $up = @($cards | Where-Object { $_.status -eq 'Up' }).Count
    $defaults = $null
    if ($Routes) {
        $defaults = @(Get-NetRoute -PolicyStore ActiveStore |
            Where-Object { $_.DestinationPrefix -in @('0.0.0.0/0', '::/0') }).Count
    }
    $available = [Net.NetworkInformation.NetworkInterface]::GetIsNetworkAvailable()
    $report.network += [ordered]@{ utc = [DateTime]::UtcNow.ToString('o'); stage = $Stage; adapters = $cards
        up = $up; network_available = $available; default_routes = $defaults }
    if (($up -gt 0 -or $available -or $defaults -gt 0) -and 'network' -notin $report.blockers) {
        $report.blockers += 'network'
    }
    Save-Report
}

function Test-Environment {
    if ($env:OS -ne 'Windows_NT' -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Use x64 PowerShell on x64 Windows.' }
    $os = Get-CimInstance -ClassName Win32_OperatingSystem
    $report.os = [ordered]@{ caption = $os.Caption; version = $os.Version; build = $os.BuildNumber
        architecture = $env:PROCESSOR_ARCHITECTURE; powershell = $PSVersionTable.PSVersion.ToString() }
    if ($os.ProductType -ne 1 -or $os.Version -notlike '10.*' -or -not [Environment]::UserInteractive) {
        $report.blockers += 'interactive_windows_10_or_11_required'
    }
    $report.runtime_before = @(Get-Runtime)
    if ($report.runtime_before.Count) { $report.blockers += 'preinstalled_vc_runtime' }
    # Do not execute Store app aliases. Report only counts, never personal paths.
    $python = @(Get-Command python.exe, python3.exe, py.exe -CommandType Application -All -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notlike '*\Microsoft\WindowsApps\*' })
    $registered = @('HKLM:\SOFTWARE\Python', 'HKLM:\SOFTWARE\WOW6432Node\Python', 'HKCU:\SOFTWARE\Python' |
        Where-Object { Test-Path -LiteralPath $_ })
    $report.python_before = [ordered]@{ commands = $python.Count; registry_keys = $registered.Count }
    if ($python.Count -or $registered.Count) { $report.blockers += 'preinstalled_python' }
    Record-Network 'before' -Routes
}

function Invoke-Stage([string]$Stage, [string]$Executable, [string[]]$Arguments) {
    $report.steps[$Stage] = [ordered]@{ started_utc = [DateTime]::UtcNow.ToString('o'); exit_code = $null }
    Save-Report
    # Windows PowerShell 5.1 sometimes loses ExitCode on Start-Process -PassThru.
    # Keep the original .NET process handle and drain both pipes while sampling.
    $start = [Diagnostics.ProcessStartInfo]::new($Executable, ($Arguments -join ' '))
    $start.WorkingDirectory = $root
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.WindowStyle = 'Hidden'
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = $start.StandardErrorEncoding = [Text.Encoding]::UTF8
    $process = [Diagnostics.Process]::Start($start)
    try {
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        while (-not $process.WaitForExit(5000)) { Record-Network $Stage }
        $process.WaitForExit()
        $code = $process.ExitCode
        $report.steps[$Stage].exit_code = $code
        [IO.File]::WriteAllText((Join-Path $OutputDirectory "$Stage.stdout.log"), $stdout.Result)
        [IO.File]::WriteAllText((Join-Path $OutputDirectory "$Stage.stderr.log"), $stderr.Result)
    } finally { $process.Dispose() }
    $report.steps[$Stage].finished_utc = [DateTime]::UtcNow.ToString('o')
    Record-Network $Stage -Routes
    if ($code -ne 0) { throw "$Stage exited with $code." }
}

function Invoke-Setup([string]$Action) {
    $options = @('/quiet', '/noarp', '/mode=own', ('"/dir=' + $program + '"'),
        ('"/user=' + $root + '\work"'), ('"/startmenu=' + $root + '\menu"'),
        "/action=$Action", ('"/log=' + $OutputDirectory + '\' + $Action + '.log"'))
    Invoke-Stage $Action $installer $options
}

function Invoke-Acceptance {
    $root = Join-Path ([IO.Path]::GetTempPath()) ('vc offline ' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $root | Out-Null
    $program = Join-Path $root 'program'
    $installer = Join-Path $PSScriptRoot $kit.candidate.file
    $previous = Join-Path $PSScriptRoot $kit.previous.file
    $python = Join-Path $program 'python\python.exe'
    $probePath = Join-Path $root 'desktop.py'
    $probe = @'
from pathlib import Path
import json
import os
import sys
os.environ['VCOMPUTER_EXIT'] = '1'
os.environ['VCOMPUTER_NO_SOUND'] = '1'
import vcomputer as vc
import pygame
assert Path(vc.__file__).resolve().is_relative_to(Path(sys.executable).resolve().parent)
vc.start(mode=vc.MODE_GFX, width=160, height=120, scale=2, threaded=False, disk='disk')
vc.gfx.fill_rect(5, 5, 45, 43, vc.GREEN)
vc.vsync(3)
assert pygame.display.get_driver() == 'windows'
surface = pygame.display.get_surface()
fg, bg = list(surface.get_at((30, 30))), list(surface.get_at((1, 1)))
assert fg != bg
print(json.dumps(dict(package=vc.__version__, python=sys.version.split()[0], driver=pygame.display.get_driver(),
                      foreground=fg, background=bg)))
'@
    [IO.File]::WriteAllText($probePath, $probe)
    Invoke-Setup 'install'
    try {
        $report.runtime_after = @(Get-Runtime)
        if (-not @($report.runtime_after | Where-Object { $_.supported }).Count) { throw 'VC++ runtime was not registered.' }
        Invoke-Stage 'desktop' $python @('-I', '-X', 'utf8', ('"' + $probePath + '"'))
        $report.desktop = Get-Content -LiteralPath (Join-Path $OutputDirectory 'desktop.stdout.log') -Tail 1 | ConvertFrom-Json
        if ($report.desktop.package -ne $kit.candidate.package -or $report.desktop.python -ne $kit.candidate.python) {
            throw 'Unexpected package or Python version.'
        }
        if ($report.blockers.Count) { throw 'The offline condition was lost.' }
        $verify = Join-Path $PSScriptRoot 'verify_lifecycle.py'
        $logs = Join-Path $OutputDirectory 'lifecycle'
        Invoke-Stage 'lifecycle' $python @('-I', '-X', 'utf8', ('"' + $verify + '"'), '--installer',
            ('"' + $installer + '"'), '--previous', ('"' + $previous + '"'), '--evidence-dir', ('"' + $logs + '"'))
        $life = Get-Content -LiteralPath (Join-Path $logs 'lifecycle.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        $report.lifecycle = $life
        if ($life.status -ne 'passed' -or $life.steps.previous.installed.package -ne $kit.previous.package -or
            $life.steps.upgrade.installed.package -ne $kit.candidate.package -or
            $life.steps.repair.installed.package -ne $kit.candidate.package -or
            $life.steps.upgrade.installed.setup -ne $kit.candidate.setup) { throw 'Unexpected lifecycle versions.' }
    } finally {
        Invoke-Setup 'uninstall'
    }
    if (Test-Path -LiteralPath $program) { throw 'Test installation was not removed.' }
    if ($report.blockers.Count) { throw 'The offline condition was lost.' }
}

$exitCode = 1
try {
    Save-Report
    $kit = Read-Kit
    if ($FilesOnly) {
        $report.status = 'files_verified'
        $exitCode = 0
    } else {
        Test-Environment
        if ($report.blockers.Count) {
            $report.status = 'blocked'
            $exitCode = 2
        } elseif (-not $Run) {
            $report.status = 'ready'
            $exitCode = 0
        } else {
            Invoke-Acceptance
            $report.status = 'passed'
            $exitCode = 0
        }
    }
} catch {
    $report.status = 'failed'
    $report.error = $_.Exception.Message
    Write-Output $report.error
} finally {
    $report.finished_utc = [DateTime]::UtcNow.ToString('o')
    $report.exit_code = $exitCode
    Save-Report
}
Write-Output ("Status: " + $report.status + " " + ($report.blockers -join ', '))
exit $exitCode
