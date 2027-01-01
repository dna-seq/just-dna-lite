# Try a built Setup.exe the way a person installs and updates it, on a Windows machine with no one at it
# (release 1, condition 2).
#
#   pwsh windows/try-installer.ps1 -Setup dist\JustDNALite-<version>-Setup.exe [-From OLDER-Setup.exe] [-LogDir try-installer-logs]
#
# With -From the first install is that older version, as for a person who updates: what it left in the install folder and
# in its uninstall record is then there too.
#
# Installs silently for the current user, starts the app through its launcher, waits for the page on port 3007,
# stops it, writes a marker into its data folder and its settings, installs the same Setup.exe over it, starts it
# again and checks both markers are still there. Then uninstalls silently, which must keep both, and installs once more
# (issue 53). It does not show what a person sees (SmartScreen, the wizard, the uninstaller's question).
# Exit 0 when every check passed; each failure is printed with the start's log tail.
#
# TRY_START_TIMEOUT: seconds per start (default 1800). Listeners on 3005 to 3007 are
# stopped after each start only when CI=true.

param(
    [Parameter(Mandatory = $true)][string]$Setup,
    [string]$From = "",
    [string]$LogDir = "try-installer-logs"
)

$ErrorActionPreference = 'Stop'
$Timeout = if ($env:TRY_START_TIMEOUT) { [int]$env:TRY_START_TIMEOUT } else { 1800 }
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogDir = (Resolve-Path $LogDir).Path
$Setup = (Resolve-Path $Setup).Path
$First = if ($From) { (Resolve-Path $From).Path } else { $Setup }
$Mark = "try-installer-$([DateTimeOffset]::UtcNow.ToUnixTimeSeconds())-$PID"
$AppId = '{B9F4C2A1-7D3E-4A5B-8C1F-2E6D9A3B7C4D}_is1'
$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$AppId"

if ($env:CI -ne 'true' -and (Test-Path $UninstallKey)) {
    Write-Host "Refusing: Just DNA Lite is installed for this user, and this script writes into its data and stops"
    Write-Host "whatever runs from its folder. Run it where it is not installed, or with CI=true."
    exit 2
}

function Say([string]$Text) { Write-Host "`n== $Text" }

function Fail([string]$Text) {
    Write-Host "`nFAILED: $Text"
    Get-ChildItem -Path $LogDir -Filter 'start-*.log' -ErrorAction SilentlyContinue | ForEach-Object {
        Write-Host "--- last 60 lines of $($_.FullName)"
        Get-Content $_.FullName -Tail 60
    }
    exit 1
}

function Install-App([int]$N, [string]$Exe = $Setup) {
    $p = Start-Process -FilePath $Exe -Wait -PassThru -ArgumentList @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', "/LOG=`"$LogDir\setup-$N.log`"")
    if ($p.ExitCode -ne 0) { Fail "setup $N exited with $($p.ExitCode) (see setup-$N.log)" }
    $key = $UninstallKey
    $where = (Get-ItemProperty -Path $key -ErrorAction SilentlyContinue).InstallLocation
    if (-not $where) { Fail "setup $N left no uninstall entry for the current user ($key)" }
    return $where.TrimEnd('\')
}

# How many default modules this start has, from the app's own line. It reports and never fails the trial: a store away
# for a moment is no fault of the installer, but it must not pass unseen (issue 66).
function Report-Modules([int]$N) {
    $found = Select-String -Path (Join-Path $LogDir "start-$N.log") -Pattern 'Default modules on this computer: (\d+) of (\d+)' -ErrorAction SilentlyContinue |
        Select-Object -Last 1
    if ($found) {
        $line = $found.Matches[0].Value
        $all = $found.Matches[0].Groups[1].Value -eq $found.Matches[0].Groups[2].Value
    } else {
        $line = 'the app did not say how many default modules it has'
        $all = $false
    }
    Write-Host "start ${N}: $line"
    if (-not $all -and $env:GITHUB_ACTIONS -eq 'true') { Write-Host "::warning::start ${N}: $line" }
    if ($env:GITHUB_STEP_SUMMARY) { Add-Content -Path $env:GITHUB_STEP_SUMMARY -Value "- start ${N}: $line" }
}

function Uninstall-App([string]$App) {
    $exe = (Get-ItemProperty -Path $UninstallKey).UninstallString.Trim('"')
    $p = Start-Process -FilePath $exe -Wait -PassThru -ArgumentList @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=`"$LogDir\uninstall.log`"")
    if ($p.ExitCode -ne 0) { Fail "the uninstaller exited with $($p.ExitCode) (see uninstall.log)" }
    if (Test-Path $UninstallKey) { Fail "the uninstaller left its entry for the current user ($UninstallKey)" }
    foreach ($gone in @('just-dna-lite.bat', 'app\pyproject.toml', 'app\.venv')) {
        if (Test-Path (Join-Path $App $gone)) { Fail "the uninstaller left $gone" }
    }
}

function Check-Kept([string]$After) {
    $marker = Join-Path $Src 'data\try-installer-marker.txt'
    if (-not (Test-Path $marker) -or ((Get-Content $marker -TotalCount 1).Trim() -ne $Mark)) { Fail "the data marker is gone after $After" }
    if (-not (Test-Path $envFile) -or -not (Select-String -Path $envFile -SimpleMatch "JUST_DNA_TRY_INSTALLER_MARKER=$Mark" -Quiet)) {
        Fail "the setting is gone after $After"
    }
}

function Start-App([string]$App, [int]$N) {
    $bat = Join-Path $App 'just-dna-lite.bat'
    $log = Join-Path $LogDir "start-$N.log"
    # stdin from NUL, so the launcher's `pause` after an error returns instead of waiting for a key.
    $proc = Start-Process -FilePath 'cmd.exe' -PassThru -WindowStyle Hidden -ArgumentList "/c `"`"$bat`" < NUL > `"$log`" 2>&1`""
    $waited = 0
    $up = $false
    while ($true) {
        if ($proc.HasExited) { Fail "start ${N}: the launcher exited with $($proc.ExitCode) before the page answered" }
        try {
            $r = Invoke-WebRequest -Uri 'http://localhost:3007/' -UseBasicParsing -TimeoutSec 10
            if ($r.StatusCode -eq 200 -and $r.Content -match '(?i)<html') {
                Write-Host "start ${N}: the page answered 200 after ${waited}s"
                $up = $true
            }
        } catch { }
        if ($up) {
            # The installer brings the interface built. A build that counts as stale is made again on the person's
            # computer, with a downloaded bun, and the page answers all the same (issue 70).
            if (-not (Select-String -Path $log -SimpleMatch 'UI build is up to date' -Quiet)) {
                Fail "start ${N}: the app built its interface on this computer instead of using the one in the installer"
            }
            Report-Modules $N
            return $proc
        }
        if ($waited -ge $Timeout) { Fail "start ${N}: no page on port 3007 after ${Timeout}s" }
        Start-Sleep -Seconds 10
        $waited += 10
    }
}

function Stop-App($Proc, [string]$App) {
    & taskkill.exe /PID $Proc.Id /T /F 2>&1 | Out-Null
    if ($env:CI -eq 'true') {
        $ports = @(3005, 3006, 3007)
        Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
            Where-Object { $ports -contains $_.LocalPort } |
            ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
    }
    # Anything still running from the install folder would keep its files locked against the next setup.
    # A venv's python.exe hands over to uv's own Python elsewhere, so the command line names the folder, not the path.
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($App, 'OrdinalIgnoreCase')) -or
                       ($_.CommandLine -and $_.CommandLine.IndexOf($App, [StringComparison]::OrdinalIgnoreCase) -ge 0) } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 5
    # The next start must be answered by the next app, never by this one left running.
    $still = $false
    try { Invoke-WebRequest -Uri 'http://localhost:3007/' -UseBasicParsing -TimeoutSec 5 | Out-Null; $still = $true } catch { }
    if ($still) { Fail "port 3007 still answers after the app was stopped" }
}

Say "1. install $(Split-Path $First -Leaf) for the current user"
$App = Install-App 1 $First
Write-Host "installed in $App"
$Src = Join-Path $App 'app'

Say "2. first start"
$proc = Start-App $App 1
Stop-App $proc $App

Say "3. a genome and a setting of the person's"
New-Item -ItemType Directory -Force -Path (Join-Path $Src 'data') | Out-Null
Set-Content -Path (Join-Path $Src 'data\try-installer-marker.txt') -Value $Mark -Encoding ascii
# A person who saved a setting has a .env: the template's defaults plus their line. A .env holding the line alone
# would hide the template's defaults from the second start.
$envFile = Join-Path $Src '.env'
if (-not (Test-Path $envFile)) { Copy-Item (Join-Path $Src '.env.template') $envFile }
Add-Content -Path $envFile -Value "JUST_DNA_TRY_INSTALLER_MARKER=$Mark" -Encoding ascii

Say "4. install $(Split-Path $Setup -Leaf) over $(Split-Path $First -Leaf)"
$App2 = Install-App 2
if ($App2 -ne $App) { Fail "the second setup installed into $App2, not $App" }

Say "5. second start"
$proc = Start-App $App 2
Stop-App $proc $App

Say "6. what the person had is still there"
Check-Kept "the second setup"

Say "7. uninstall with no one to ask: the app goes, the genome and the setting stay"
Uninstall-App $App
Check-Kept "the uninstall"

Say "8. an install after it finds them"
$App3 = Install-App 3
if ($App3 -ne $App) { Fail "the setup after the uninstall installed into $App3, not $App" }
Check-Kept "the setup after the uninstall"

Say "passed: installed $(Split-Path $First -Leaf), started, installed $(Split-Path $Setup -Leaf) over it, started again, uninstalled, installed again; data and settings kept"
exit 0
