# One script for the steps repeated at every change. Exit code 0 means that the step worked.
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\dev.ps1 test
#   ... dev.ps1 push -MessageFile msg.txt   commit and push the branch main
#   ... dev.ps1 build                       installer\...-Setup-v<version>.exe (about 5 minutes)
#   ... dev.ps1 install                     install that file and start the program
#   ... dev.ps1 check                       is the installed program the one built here, and is its log clean?
param(
    [Parameter(Mandatory = $true)][ValidateSet('test', 'push', 'build', 'install', 'check')][string]$Step,
    [string]$MessageFile
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
Set-Location $root
$env:PYTHONUTF8 = '1'
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }
$python = "$root\.venv\Scripts\python.exe"
$data = "$env:APPDATA\TDitbam-Streamer-Suite"
$program = 'C:\Program Files\TDitbam Streamer Suite'
$version = [regex]::Match((Get-Content "$root\core\version.py" -Raw), 'APP_VERSION = "([\d.]+)"').Groups[1].Value

function Stop-Step($text) { Write-Output "FAILED: $text"; exit 1 }

# Git is often only inside GitHub Desktop, in a folder that changes with every update of it.
function Find-Git {
    $found = Get-Command git.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { return $found.Source }
    $places = @("$env:ProgramFiles\Git\cmd\git.exe") + @(Get-ChildItem "$env:LOCALAPPDATA\GitHubDesktop" -Directory -Filter 'app-*' -ErrorAction SilentlyContinue |
        Sort-Object { [version]($_.Name -replace '^app-|-.*$', '') } -Descending | ForEach-Object { "$($_.FullName)\resources\app\git\cmd\git.exe" })
    $places | Where-Object { Test-Path $_ } | Select-Object -First 1
}

# Git writes progress to stderr, which PowerShell 5.1 would turn into an error: only the exit code counts.
function Invoke-Git {
    $ErrorActionPreference = 'Continue'
    & $script:git -c core.safecrlf=false @args 2>&1 | ForEach-Object { "$_" }
    if ($LASTEXITCODE -ne 0) { Write-Output "git $($args -join ' ') ended with $LASTEXITCODE"; $script:gitFailed = $true }
}

function Invoke-Test {
    $env:QT_QPA_PLATFORM = 'offscreen'
    $out = Join-Path $env:TEMP "tditbam-tests-$PID"
    New-Item -ItemType Directory $out | Out-Null
    $names = @(Get-ChildItem tests\test_*.py | ForEach-Object { 'tests.' + $_.BaseName })
    $jobs = for ($i = 0; $i -lt 6; $i++) {
        $part = for ($k = $i; $k -lt $names.Count; $k += 6) { $names[$k] }
        $job = Start-Process $python -ArgumentList (@('-m', 'unittest') + $part) -NoNewWindow -PassThru -RedirectStandardError "$out\$i.txt" -RedirectStandardOutput "$out\$i.out"
        $null = $job.Handle  # without it ExitCode stays empty
        $job
    }
    $end = (Get-Date).AddSeconds(180)
    $ran, $bad = 0, 0
    for ($i = 0; $i -lt 6; $i++) {
        $left = [Math]::Max(1, [int]($end - (Get-Date)).TotalMilliseconds)
        if (-not $jobs[$i].WaitForExit($left)) { $jobs[$i].Kill(); $jobs[$i].WaitForExit(); Write-Output "part $i took too long" }
        $text = Get-Content "$out\$i.txt" -Raw -Encoding UTF8
        $ran += [int][regex]::Match($text, '(?m)^Ran (\d+) test').Groups[1].Value
        if ($jobs[$i].ExitCode -ne 0) { $bad++; $at = $text.IndexOf('====='); Write-Output $(if ($at -ge 0) { $text.Substring($at) } else { $text }) }
    }
    Remove-Item $out -Recurse -Force
    if ($bad) { Stop-Step "$bad of 6 test parts ($ran tests ran)" }
    Write-Output "tests OK: $ran"
}

function Invoke-Push {
    if (-not $MessageFile -or -not (Test-Path $MessageFile)) { Stop-Step 'give -MessageFile with the commit message' }
    $script:git, $script:gitFailed = (Find-Git), $false
    if (-not $git) { Stop-Step 'git was not found' }
    if ((Invoke-Git branch --show-current) -ne 'main') { Stop-Step 'the branch is not main' }
    Invoke-Git fetch -q origin
    if ($gitFailed) { Stop-Step 'GitHub does not answer' }
    if ((Invoke-Git rev-list --count HEAD..origin/main) -ne '0') { Stop-Step 'GitHub has newer commits: pull first' }
    # New files only from the source folders; the owner's notes in the main folder stay out.
    Invoke-Git add -u
    Invoke-Git add core gui optimizer tests tools docs
    if (Invoke-Git diff --cached --name-only) {
        Invoke-Git diff --cached --stat
        Invoke-Git commit -q -F (Resolve-Path $MessageFile).Path
        if ($gitFailed) { Stop-Step 'nothing was pushed' }
    }
    Invoke-Git push -q origin main
    Invoke-Git fetch -q origin
    $here, $there = (Invoke-Git rev-parse HEAD), (Invoke-Git rev-parse origin/main)
    if ($gitFailed -or $here -ne $there) { Stop-Step "GitHub has $there, here is $here" }
    Write-Output "pushed: $here"
}

function Invoke-Build {
    powershell -NoProfile -ExecutionPolicy Bypass -File "$root\build_release.ps1"
    if ($LASTEXITCODE -ne 0) { Stop-Step "build_release.ps1 ended with $LASTEXITCODE" }
    $setup = Get-Item "$root\installer\TDitbam-Streamer-Suite-Setup-v$version.exe"
    Write-Output "built: $($setup.Name), $($setup.LastWriteTime)"
}

function Invoke-Install {
    $setup = "$root\installer\TDitbam-Streamer-Suite-Setup-v$version.exe"
    if (-not (Test-Path $setup)) { Stop-Step "$setup is missing: build first" }
    $want = [regex]::Match((Get-Content ($setup -replace '\.exe$', '-SHA256.txt') -Raw), '[0-9A-Fa-f]{64}').Value
    if ((Get-FileHash $setup).Hash -ne $want) { Stop-Step 'SHA-256 does not match' }
    $job = Start-Process $setup -ArgumentList '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/MERGETASKS=!vbcable' -Verb RunAs -PassThru
    $job.WaitForExit()
    if ($job.ExitCode -ne 0) { Stop-Step "the installer ended with $($job.ExitCode)" }
    Write-Output "installed: $((Get-Item "$program\StreamerSuite.exe").VersionInfo.FileVersion)"
    # Through Explorer, so that it starts as the signed-in user does it.
    if (-not (Get-Process StreamerSuite -ErrorAction SilentlyContinue)) { explorer.exe "$program\StreamerSuite.exe" }
}

function Invoke-Check {
    $file = (Get-Item "$program\StreamerSuite.exe").VersionInfo.FileVersion
    if ($file -ne "$version.0") { Stop-Step "version $file is installed, not $version" }
    $pages = "$program\parts\gui\qt\qml"
    $differ = @(Get-ChildItem "$root\gui\qt\qml" -Recurse -File | Where-Object {
        $other = $_.FullName.Replace("$root\gui\qt\qml", $pages)
        -not (Test-Path $other) -or (Get-FileHash $other).Hash -ne (Get-FileHash $_.FullName).Hash })
    if ($differ) { Stop-Step "other page files are installed: $($differ.Name -join ', ')" }
    $end = (Get-Date).AddSeconds(20)
    while (-not ($app = Get-Process StreamerSuite -ErrorAction SilentlyContinue | Select-Object -First 1) -and (Get-Date) -lt $end) { Start-Sleep 1 }
    if (-not $app) { Stop-Step 'the program is not running' }
    # The program writes its log once a minute.
    $log, $lines = "$data\logs\log.txt", @()
    $end = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $end) {
        # A copy that starts itself again as administrator leaves: look at the one that stays.
        $now = Get-Process StreamerSuite -ErrorAction SilentlyContinue | Sort-Object StartTime | Select-Object -Last 1
        if ($now) { $app = $now }
        if ((Test-Path $log) -and (Get-Item $log).LastWriteTime -gt $app.StartTime) { $lines = @(Get-Content $log -Encoding UTF8); break }
        Start-Sleep 3
    }
    $app.Refresh()
    if ($app.HasExited -or -not $app.Responding) { Stop-Step 'the program stopped or does not answer' }
    if (-not $lines) { Stop-Step 'the program wrote no log' }
    $bad = @($lines | Where-Object { $_ -match '\[(WARNING|ERROR|CRITICAL)\]|^Traceback' })
    Write-Output "running: $version, $($lines.Count) log lines, $($bad.Count) warnings or errors"
    $bad | Select-Object -First 20
}

switch ($Step) {
    'test' { Invoke-Test }
    'push' { Invoke-Push }
    'build' { Invoke-Build }
    'install' { Invoke-Install }
    'check' { Invoke-Check }
}
exit 0
