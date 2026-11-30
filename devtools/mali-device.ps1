# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
# PowerShell 7. Build and test an isolated Android runtime with existing game data.
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('Device','Build','Pack','Install','Stage','Launch','Stop','Config','Input','Capture','Metrics','Compare')]
    [string]$Action,
    [string]$Serial,
    [ValidatePattern('^$|^[0-9A-Fa-f]{16}$')][string]$TitleId = '',
    [ValidateScript({ $_ -cmatch '\A[a-z][a-z0-9]{7,31}\z' })][string]$BenchmarkSession,
    [ValidatePattern('^$|^[a-zA-Z0-9_.]+$')][string]$Model = '',
    [ValidatePattern('^$|^[a-zA-Z0-9_.]+$')][string]$DeviceCode = '',
    [string]$Adb,
    [string]$Ndk = $env:ANDROID_NDK_HOME,
    [string]$Python,
    [string]$Output,
    [string]$Runtime,
    [string]$AssetsApk,
    [string]$ApkPath,
    [string]$SigningKey,
    [string]$ValidationLayer,
    [string]$Data,
    [switch]$ReuseInstalledData,
    [string]$ConfigFile,
    [string]$Reference,
    [switch]$Stock,
    [ValidateSet(0,30,40,60)][int]$TargetFps = 0,
    [ValidatePattern('^(?:[A-Za-z][A-Za-z0-9]*(?:\+[A-Za-z][A-Za-z0-9]*)*(?:~[0-9]{1,2}(?:\.[0-9]{1,3})?)?)$')]
    [string]$Buttons,
    [switch]$Original,
    [ValidateRange(1,64)][int]$Jobs = 8
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$repo = Split-Path $PSScriptRoot
$port = Join-Path $repo 'nxnative/dm/android'
$toolchains = Join-Path $env:APPDATA 'nx2android/toolchains'
if (!$Ndk) { $Ndk = Join-Path $toolchains 'android-ndk-r27c' }
if (!$Output) { $Output = Join-Path $repo 'build/mali-dev' }
$Output = [IO.Path]::GetFullPath($Output)
if ($Action -in 'Build','Pack','Install','Stage','Launch','Stop','Config','Input','Capture' -and !$TitleId) {
    throw 'Provide the 16-hex-character title ID via -TitleId (for example -TitleId 01006B601380E000).'
}
$TitleId = $TitleId.ToUpperInvariant()
$benchAction = $Action -in 'Pack','Install','Stage','Launch','Stop','Config','Input' -or ($Action -eq 'Capture' -and !$Original)
if ($benchAction -and ($Original -or !$BenchmarkSession)) {
    throw 'Provide a dedicated -BenchmarkSession for this action. Only Capture can use -Original.'
}
$devPackage = if ($TitleId -and $BenchmarkSession) { "org.nx2a.bench.$BenchmarkSession.t" + $TitleId.ToLowerInvariant() } else { '' }
$package = if (!$TitleId) { '' } elseif ($Original) { 'org.nx2a.t' + $TitleId.ToLowerInvariant() } else { $devPackage }
$remote = if ($package) { "/sdcard/Android/data/$package/files" } else { '' }
$apk = if ($ApkPath) { [IO.Path]::GetFullPath($ApkPath) } else { Join-Path $Output 'mali-dev.apk' }

function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE) { throw "$(Split-Path -Leaf $Exe) $($Arguments[0]) exited with status $LASTEXITCODE" }
}

function Invoke-Device([string[]]$Arguments) {
    Invoke-Checked $Adb (@('-s', $Serial) + $Arguments)
}

function Test-GameForeground {
    $focus = @(Invoke-Device @('shell', 'dumpsys window | grep mCurrentFocus || true'))
    return [bool]($focus -match ('(?:\s|\{)' + [regex]::Escape($package) + '/'))
}

function Resolve-PhysicalDevice {
    $modelPattern = if ($Model) { "\bmodel:$([regex]::Escape($Model))(\s|$)" } else { $null }
    $devicePattern = if ($DeviceCode) { "\bdevice:$([regex]::Escape($DeviceCode))(\s|$)" } else { $null }
    # A freshly started ADB server can return an empty list while the saved
    # wireless pairing is still being discovered on the local network.
    $attempts = if ($Serial) { 1 } else { 6 }
    for ($attempt = 1; $attempt -le $attempts; $attempt++) {
        $devices = @(Invoke-Checked $Adb @('devices', '-l'))
        $matches = @($devices | Where-Object {
            $_ -match '^\S+\s+device\s+' -and
            (!$modelPattern -or $_ -match $modelPattern) -and
            (!$devicePattern -or $_ -match $devicePattern)
        } | ForEach-Object { ($_ -split '\s+')[0] })
        if ($matches.Count -or $attempt -eq $attempts) { break }
        Start-Sleep -Milliseconds 800
    }
    if ($Serial) {
        if ($Serial -notin $matches) { throw 'The requested ADB transport is offline or does not match the physical target.' }
        return $Serial
    }
    if ($matches.Count -gt 1) {
        $paired = @($matches | Where-Object { $_ -like '*._adb-tls-connect._tcp' })
        if ($paired.Count -eq 1) {
            $hardware = @($matches | ForEach-Object {
                $value = & $Adb -s $_ shell getprop ro.serialno
                if ($LASTEXITCODE -eq 0 -and $value) { $value.Trim() }
            })
            if ($hardware.Count -eq $matches.Count -and @($hardware | Select-Object -Unique).Count -eq 1) {
                return $paired[0]
            }
        }
    }
    if ($matches.Count -ne 1) { throw "Found $($matches.Count) matching online transports. Use adb devices -l and specify -Serial when multiple are available." }
    return $matches[0]
}

function Read-Metrics([string]$Path) {
    $number = '[0-9]+(?:\.[0-9]+)?'
    $row = "(?<name>frame time|frame work|NVN submit\+present|GPU) p50 (?<p50>$number) / p95 (?<p95>$number) / max (?<max>$number) ms \((?<samples>\d+) frames\)"
    $windows = [System.Collections.Generic.List[object]]::new()
    $display = [System.Collections.Generic.List[object]]::new()
    $frameP99 = @{}
    $counts = [ordered]@{ Watchdog = 0; TextureAliases = 0; VulkanErrors = 0; Crashes = 0; ProtectionFailures = 0 }
    $driver = $null
    $lastFrame = $null
    $lastTimestamp = $null
    foreach ($line in [IO.File]::ReadLines((Resolve-Path -LiteralPath $Path).Path)) {
        if ($line -match '\[vk\] GPU (?<driver>.*)$') { $driver = $Matches.driver }
        if ($line -match "frame interval up to frame (?<frame>\d+): .*p99 (?<p99>$number) ms") {
            $frameP99[[long]$Matches.frame] = [double]$Matches.p99
        }
        if ($line -match "on-screen up to frame (?<frame>\d+): .*dropped (?<drop>\d+) \(discarded (?<discard>\d+)\), p99 (?<p99>$number) ms; .*intervals (?<samples>\d+)/(?<total>\d+), (?<fps>$number) fps, p50 (?<p50>$number) / p95 (?<p95>$number) ms$") {
            $display.Add([pscustomobject]@{
                Frame = [long]$Matches.frame; IntervalRateFps = [double]$Matches.fps
                P50ms = [double]$Matches.p50; P95ms = [double]$Matches.p95; P99ms = [double]$Matches.p99
                Samples = [int]$Matches.samples; Expected = [int]$Matches.total
                Dropped = [int]$Matches.drop; Discarded = [int]$Matches.discard
            })
        }
        if ($line -match 'timing up to frame (?<frame>\d+)') {
            $frame = [long]$Matches.frame
            $timestamp = if ($line -match "^\[dm\]\s+(?<time>$number)s\s") { [double]$Matches.time } else { $null }
            $rate = if ($null -ne $timestamp -and $null -ne $lastTimestamp -and
                        $timestamp -gt $lastTimestamp -and $frame -gt $lastFrame) {
                [math]::Round(($frame - $lastFrame) / ($timestamp - $lastTimestamp), 2)
            } else { $null }
            foreach ($entry in [regex]::Matches($line, $row)) {
                $windows.Add([pscustomobject]@{
                    Frame = $frame; Metric = $entry.Groups['name'].Value
                    P50ms = [double]$entry.Groups['p50'].Value; P95ms = [double]$entry.Groups['p95'].Value
                    MaxMs = [double]$entry.Groups['max'].Value; Samples = [int]$entry.Groups['samples'].Value
                    PresentRateFps = $rate
                })
            }
            $lastFrame = $frame
            $lastTimestamp = $timestamp
        }
        if ($line -match '\[RED\] yield watchdog:') { $counts.Watchdog++ }
        if ($line -match '\[alias\] stale read:') { $counts.TextureAliases++ }
        if ($line -match '\[vk\].*(VK_ERROR_|VUID-|validation error|vk\w+ failed: *-)') { $counts.VulkanErrors++ }
        if ($line -match 'Fatal signal|FATAL EXCEPTION|\[dm\].*\bcrashed\b') { $counts.Crashes++ }
        if ($line -match '\[RED\] dirty-page tracking: (mprotect .* failed|cannot make guest memory writable)') { $counts.ProtectionFailures++ }
    }
    foreach ($window in $windows) {
        if ($window.Metric -eq 'frame time') {
            $window | Add-Member -NotePropertyName P99ms -NotePropertyValue $frameP99[$window.Frame]
        }
    }
    [pscustomobject]@{ Driver = $driver; Counts = $counts; Windows = @($windows.ToArray()); DisplayWindows = @($display.ToArray()) }
}

if ($Action -in 'Build','Pack','Install') {
    if (!$Python) {
        $bundled = Join-Path $Ndk 'toolchains/llvm/prebuilt/windows-x86_64/python3/python.exe'
        $Python = if (Test-Path -LiteralPath $bundled) { $bundled } else { 'python' }
    }
}
if (!$Runtime) { $Runtime = Join-Path $Output 'runtime/libdmhost.so' }

if ($Action -in 'Device','Install','Stage','Launch','Stop','Config','Input','Capture') {
    if (!$Adb) {
        $bundled = Join-Path $toolchains 'platform-tools/adb.exe'
        $Adb = if (Test-Path -LiteralPath $bundled) { $bundled } else { 'adb' }
    }
    $Serial = Resolve-PhysicalDevice
}

switch ($Action) {
    Device { $Serial }
    Build {
        New-Item -ItemType Directory -Force $Output | Out-Null
        Invoke-Checked $Python @((Join-Path $port 'build.py'), '--game', $TitleId, '--lib', '--ndk', $Ndk,
            '--jobs', "$Jobs", '--out', (Join-Path $Output 'runtime'))
    }
    Pack {
        if (!$AssetsApk) { throw 'Provide the existing generated APK via -AssetsApk.' }
        if (!$SigningKey) { $SigningKey = Join-Path $Output 'development-signing-key.json' }
        $SigningKey = [IO.Path]::GetFullPath($SigningKey)
        New-Item -ItemType Directory -Force (Split-Path $SigningKey),(Split-Path $apk) | Out-Null
        $tmp = Join-Path (Split-Path $apk) ([guid]::NewGuid().ToString() + '.apk')
        try {
            $packArgs = @((Join-Path $PSScriptRoot 'mali-pack.py'), (Join-Path $port 'apk'),
                $AssetsApk, $Runtime, $SigningKey, $tmp, $devPackage)
            if ($ValidationLayer) { $packArgs += $ValidationLayer }
            Invoke-Checked $Python $packArgs
            Move-Item -LiteralPath $tmp -Destination $apk -Force
        } finally {
            if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp }
        }
    }
    Install {
        Invoke-Checked $Python @((Join-Path $PSScriptRoot 'mali-pack.py'), '--check', $apk, $devPackage)
        Invoke-Device @('install', '-r', $apk)
        Invoke-Device @('shell', 'pm', 'path', $devPackage)
    }
    Stage {
        if ($ReuseInstalledData -and $Data) { throw 'Choose either -ReuseInstalledData or -Data.' }
        if (!(Invoke-Device @('shell', 'pm', 'path', $devPackage))) { throw 'Install the isolated development package before staging its files.' }
        if ($ReuseInstalledData) {
            $source = '/sdcard/Android/data/org.nx2a.t' + $TitleId.ToLowerInvariant() + '/files'
            Invoke-Device @('shell', "test -d '$source/RomFS' && test -f '$source/shaders.dmsv' && test -f '$source/mods/main.fixups.tsv'")
            Invoke-Device @('shell', 'mkdir', '-p', $remote)
            Invoke-Device @('shell', "cp -R '$source/RomFS' '$source/shaders.dmsv' '$source/mods' '$remote/'")
            foreach ($font in 'standard.ttf','nintendo_ext.ttf') {
                Invoke-Device @('shell', "if test -f '$source/$font'; then cp '$source/$font' '$remote/'; fi")
            }
            break
        }
        if (!$Data) { throw 'Provide the existing generated external data folder via -Data.' }
        foreach ($name in 'RomFS','shaders.dmsv','mods/main.fixups.tsv') {
            if (!(Test-Path -LiteralPath (Join-Path $Data $name))) { throw "Missing $name in the external data folder." }
        }
        Invoke-Device @('shell', 'mkdir', '-p', $remote)
        foreach ($name in 'RomFS','shaders.dmsv','standard.ttf','nintendo_ext.ttf','mods') {
            $local = Join-Path $Data $name
            if (Test-Path -LiteralPath $local) { Invoke-Device @('push', '--sync', $local, "$remote/") }
        }
    }
    Launch { Invoke-Device @('shell', 'am', 'start', '-W', '-n', "$package/android.app.NativeActivity") }
    Stop { Invoke-Device @('shell', 'am', 'force-stop', $package) }
    Config {
        if ($Stock -and $ConfigFile) { throw 'Choose either -Stock or -ConfigFile.' }
        if ($TargetFps -and !$Stock) { throw 'Use -TargetFps with -Stock to generate a stock-driver configuration.' }
        if ($Stock) {
            New-Item -ItemType Directory -Force $Output | Out-Null
            $ConfigFile = Join-Path $Output 'stock.env.txt'
            $settings = @('DM_LANG=en-US', "DM_FONT_DIR=$remote", 'DM_VK_MT_REPLAY=0', "DM_CTL=$remote/ctl.txt")
            if ($TargetFps) { $settings += "DM_FPS_PIN=$TargetFps" }
            $settings | Set-Content -LiteralPath $ConfigFile -Encoding utf8NoBOM
        }
        if (!$ConfigFile) {
            Invoke-Device @('shell', 'cat', "$remote/env.txt")
            break
        }
        $ConfigFile = (Resolve-Path -LiteralPath $ConfigFile).Path
        if (Select-String -LiteralPath $ConfigFile -Pattern '^\s*DM_SAVE\s*=' -Quiet) {
            throw 'Save protection blocks a DM_SAVE override in benchmark configuration.'
        }
        $pending = "$remote/env.$([guid]::NewGuid().ToString('N')).tmp"
        try {
            Invoke-Device @('push', $ConfigFile, $pending)
            Invoke-Device @('shell', 'mv', $pending, "$remote/env.txt")
        } finally {
            & $Adb -s $Serial shell rm -f $pending | Out-Null
        }
    }
    Input {
        if (!$Buttons) { throw 'Provide a controller step, for example -Buttons A or -Buttons LRight~1.0.' }
        Invoke-Device @('shell', "printf '%s\n' '$Buttons' >> '$remote/ctl.txt'")
    }
    Capture {
        $capture = Join-Path $Output ('capture-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
        New-Item -ItemType Directory $capture | Out-Null
        $appPid = & $Adb -s $Serial shell pidof -s $package
        if ($LASTEXITCODE -eq 0 -and $appPid -match '^\d+$') {
            Invoke-Device @('logcat', '-d', '--pid', $appPid, '-v', 'threadtime') | Set-Content "$capture/logcat.txt" -Encoding utf8
            if (Test-GameForeground) {
                $png = '/data/local/tmp/mali-' + [guid]::NewGuid().ToString('N') + '.png'
                try {
                    Invoke-Device @('shell', 'screencap', '-p', $png)
                    if (Test-GameForeground) { Invoke-Device @('pull', $png, "$capture/screen.png") }
                } finally {
                    & $Adb -s $Serial shell rm -f $png | Out-Null
                }
            }
        }
        Invoke-Device @('logcat', '-d', '-b', 'crash', '-v', 'threadtime') |
            Select-String -SimpleMatch $package -Context 2,20 | Set-Content "$capture/crash-excerpts.txt" -Encoding utf8
        foreach ($name in 'log.txt','log.prev.txt') {
            & $Adb -s $Serial shell test -f "$remote/$name"
            if ($LASTEXITCODE -eq 0) { Invoke-Device @('pull', "$remote/$name", "$capture/$name") }
        }
        if (Test-Path -LiteralPath "$capture/log.txt") {
            Read-Metrics "$capture/log.txt" | ConvertTo-Json -Depth 5 | Set-Content "$capture/metrics.json" -Encoding utf8
        }
        $capture
    }
    Metrics {
        if (!$Data) { throw 'Provide a runtime log via -Data.' }
        Read-Metrics $Data | ConvertTo-Json -Depth 5
    }
    Compare {
        if (!$Data -or !$Reference) { throw 'Provide runtime logs via -Reference (before) and -Data (after).' }
        $before = Read-Metrics $Reference
        $after = Read-Metrics $Data
        $afterByWindow = @{}
        foreach ($window in $after.Windows) { $afterByWindow["$($window.Frame):$($window.Metric)"] = $window }
        $comparison = foreach ($window in $before.Windows) {
            $other = $afterByWindow["$($window.Frame):$($window.Metric)"]
            if (!$other -or $other.Samples -ne $window.Samples) { continue }
            [pscustomobject]@{
                Frame = $window.Frame; Metric = $window.Metric; BeforeP50ms = $window.P50ms; AfterP50ms = $other.P50ms
                BeforeP95ms = $window.P95ms; AfterP95ms = $other.P95ms
                BeforePresentRateFps = $window.PresentRateFps; AfterPresentRateFps = $other.PresentRateFps
            }
        }
        [pscustomobject]@{ BeforeDriver = $before.Driver; AfterDriver = $after.Driver; BeforeCounts = $before.Counts
            AfterCounts = $after.Counts; MatchedWindows = @($comparison) } | ConvertTo-Json -Depth 5
    }
}
