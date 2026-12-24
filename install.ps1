# Installs Luna on Windows 10 or 11, or updates it. Safe to run again: what is already there is kept.
# Luna runs in WSL, the Linux of Windows made by Microsoft: this is where her commands can be isolated.
#
#   In PowerShell:  irm https://raw.githubusercontent.com/tmege/luna/main/install.ps1 | iex
#   From a copy of the project (git clone), Luna is taken from that copy:
#                   powershell -ExecutionPolicy Bypass -File install.ps1 [-Check] [-NoVoice] [-NoDocs] [-NoBrowser]
param([switch]$Check, [switch]$NoVoice, [switch]$NoDocs, [switch]$NoBrowser, [string]$Distro = "Ubuntu")

function Install-Luna {
    param([switch]$Check, [switch]$NoVoice, [switch]$NoDocs, [switch]$NoBrowser, [string]$Distro)
    $ErrorActionPreference = "Stop"
    $env:WSL_UTF8 = "1"  # otherwise wsl.exe answers in UTF-16
    $script = "https://raw.githubusercontent.com/tmege/luna/main/install.sh"
    $problems = 0

    function Step($text) { Write-Host "`n* $text" -ForegroundColor Magenta }
    function Good($text) { Write-Host "  [ok] $text" -ForegroundColor Green }
    function Info($text) { Write-Host "  - $text" }
    function Bad($text) { Write-Host "  [x] $text" -ForegroundColor Red }
    # Runs wsl.exe and returns its lines; the exit code is in $LASTEXITCODE.
    function Wsl-Lines {
        $ErrorActionPreference = "Continue"
        & wsl.exe @args 2>$null | ForEach-Object { ("$_" -replace "`0", "").Trim() } | Where-Object { $_ }
    }

    Step "Checking this computer"
    $build = [Environment]::OSVersion.Version.Build
    if ($build -ge 19041) { Good "Windows build $build" }
    else { Bad "Windows build $build is too old: run Windows Update (Windows 10 version 2004 or later is needed)."; $problems++ }
    if ([Environment]::Is64BitOperatingSystem) { Good "64-bit system" } else { Bad "A 64-bit Windows is needed."; $problems++ }

    $computer = Get-CimInstance Win32_ComputerSystem
    $memory = [math]::Round($computer.TotalPhysicalMemory / 1GB)
    if ($memory -ge 16) { Good "$memory GB of memory" } else { Bad "$memory GB of memory: Luna needs at least 16 GB."; $problems++ }
    $drive = $env:SystemDrive.TrimEnd(":")
    $free = [math]::Floor((Get-PSDrive $drive).Free / 1GB)
    if ($free -ge 30) { Good "$free GB free on the disk" } else { Bad "$free GB free on ${drive}: about 30 GB needed."; $problems++ }

    $virtual = $computer.HypervisorPresent -or ((Get-CimInstance Win32_Processor | Select-Object -First 1).VirtualizationFirmwareEnabled)
    if ($virtual) { Good "Virtualization is on" }
    else { Bad "Virtualization is off: turn it on in the BIOS/UEFI settings of the computer (Intel VT-x or AMD SVM), then run this again."; $problems++ }

    $wsl = $false
    if (Get-Command wsl.exe -ErrorAction SilentlyContinue) { Wsl-Lines --status | Out-Null; $wsl = ($LASTEXITCODE -eq 0) }
    if ($wsl) { Good "WSL" } else { Info "WSL: missing, it will be installed" }
    $installed = $false
    if ($wsl) { $installed = (@(Wsl-Lines --list --quiet) -contains $Distro) }
    if ($installed) { Good "$Distro" } else { Info "${Distro}: missing, it will be installed" }

    if ($problems) { Bad "$problems problem(s) to solve first. Nothing was changed."; return }
    if ($Check) {
        if ($installed) {
            Info "Now checking inside $Distro, if Luna is already there:"
            & wsl.exe -d $Distro --cd ~ --exec bash -lc 'test -f luna/install.sh && bash luna/install.sh --check || echo not installed yet'
        }
        return
    }

    if (-not $wsl -or -not $installed) {
        Step "Installing WSL and $Distro (Windows asks for your permission)"
        $p = Start-Process wsl.exe -ArgumentList "--install", "-d", $Distro, "--no-launch" -Verb RunAs -Wait -PassThru
        if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) {
            Bad "WSL was not installed (code $($p.ExitCode)). See https://aka.ms/wslinstall, then run this again."
            return
        }
        Wsl-Lines --status | Out-Null
        if ($LASTEXITCODE -ne 0 -or $p.ExitCode -eq 3010 -or -not (@(Wsl-Lines --list --quiet) -contains $Distro)) {
            Step "Restart the computer, then run the same command again: the installation will go on."
            return
        }
    }

    # WSL only gives Linux half of the memory, too little for a computer of 16 GB.
    $settings = Join-Path $env:USERPROFILE ".wslconfig"
    if ($memory -lt 24) {
        $share = [math]::Floor($memory * 0.75)
        if (-not (Test-Path $settings)) {
            [IO.File]::WriteAllText($settings, "[wsl2]`r`nmemory=${share}GB`r`n", [Text.Encoding]::ASCII)
            Info "Linux may now use $share GB of memory: $settings"
            if ($wsl) {
                $answer = Read-Host "  WSL must restart to apply it, which closes what is running in it. Restart it now? (y/N)"
                if ($answer -match "^(y|o)") { & wsl.exe --shutdown } else { Info "Restart the computer, then run the same command again."; return }
            }
        }
        elseif (-not (Select-String -Quiet -Path $settings -Pattern "^\s*memory\s*=")) {
            Info "If memory is missing below, add the line  memory=${share}GB  under [wsl2] in $settings, then run: wsl --shutdown"
        }
    }

    # WSL 1 has neither graphics card nor isolation.
    $line = @(Wsl-Lines --list --verbose) | Where-Object { $_ -match "(^|\s)$([regex]::Escape($Distro))\s" } | Select-Object -First 1
    if ($line -match "\s1$") {
        Info "Converting $Distro to WSL 2, a few minutes"
        & wsl.exe --set-version $Distro 2
        if ($LASTEXITCODE -ne 0) { Bad "The conversion failed: read the message above."; return }
    }

    $user = @(Wsl-Lines -d $Distro --exec id -un) | Select-Object -Last 1
    if (-not $user -or $user -eq "root") {
        Step "Creating your Linux account"
        Info "Choose a name and a password. Nothing shows while you type the password: this is normal."
        Info "When the line ends with a `$ sign, type:  exit"
        & wsl.exe -d $Distro
        $user = @(Wsl-Lines -d $Distro --exec id -un) | Select-Object -Last 1
        if (-not $user -or $user -eq "root") { Bad "No Linux account was created. Run this again."; return }
    }
    Good "Linux account: $user"

    Step "Installing Luna inside $Distro (it asks for your Linux password)"
    $options = @()
    if ($NoVoice) { $options += "--no-voice" }
    if ($NoDocs) { $options += "--no-docs" }
    if ($NoBrowser) { $options += "--no-browser" }
    & wsl.exe -d $Distro --cd ~ --exec bash -lc "command -v curl >/dev/null && command -v git >/dev/null || { sudo apt-get update -qq && sudo apt-get install -y -qq curl git ca-certificates; }"
    if ($LASTEXITCODE -ne 0) { Bad "curl and git could not be installed in $Distro."; return }
    if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot ".git"))) {
        # Cloned again inside Linux: faster there, and Windows may have changed the line endings of its copy.
        Info "Using the copy in $PSScriptRoot"
        $source = @(Wsl-Lines -d $Distro --exec wslpath -a $PSScriptRoot) | Select-Object -Last 1
        if (-not $source) { Bad "$Distro cannot read $PSScriptRoot. Put the copy in a folder of the C: drive."; return }
        Wsl-Lines -d $Distro --cd ~ --exec test -d luna/.git | Out-Null
        if ($LASTEXITCODE -eq 0) { & wsl.exe -d $Distro --cd ~ --exec git -C luna pull --ff-only $source HEAD }
        else { & wsl.exe -d $Distro --cd ~ --exec git clone $source luna }
        if ($LASTEXITCODE -ne 0) { Bad "The copy could not be transferred to ${Distro}: read the message above."; return }
        & wsl.exe -d $Distro --cd ~ --exec bash luna/install.sh @options
    }
    else {
        & wsl.exe -d $Distro --cd ~ --exec bash -lc "set -o pipefail; curl -fsSL $script | bash -s -- $($options -join ' ')"
    }
    if ($LASTEXITCODE -ne 0) { Bad "The installation stopped: read the message above, then run the same command again. It will resume."; return }

    Step "The luna command"
    $home_ = @(Wsl-Lines -d $Distro --cd ~ --exec pwd) | Select-Object -Last 1
    $folder = Join-Path $env:LOCALAPPDATA "Luna"
    New-Item -ItemType Directory -Force $folder | Out-Null
    # --exec: what you type is passed as it is, no shell reads it. The final "\." protects the quote in C:\
    $launcher = "@echo off`r`nwsl.exe -d $Distro --cd `"%CD%\.`" --exec $home_/.local/bin/luna %*`r`n"
    [IO.File]::WriteAllText((Join-Path $folder "luna.cmd"), $launcher, [Text.Encoding]::ASCII)
    $path = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $path) { $path = "" }
    if (($path -split ";") -notcontains $folder) {
        [Environment]::SetEnvironmentVariable("Path", ($path.TrimEnd(";") + ";" + $folder).TrimStart(";"), "User")
        Info "Added $folder to your PATH"
    }
    Good (Join-Path $folder "luna.cmd")
    Step "Luna is installed"
    Info "Open a new terminal window, go to a folder (cd, then the path of the folder), then type: luna"
}

Install-Luna -Check:$Check -NoVoice:$NoVoice -NoDocs:$NoDocs -NoBrowser:$NoBrowser -Distro $Distro
