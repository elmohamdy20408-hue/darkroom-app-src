# ci-installer-smoke.ps1 - Build the Inno Setup installer from the already-built
# PyInstaller dist, then prove only these four things on this runner:
#   install (silent) -> launch (installed exe starts) -> window (main window
#   title appears) -> uninstall (silent, installed exe removed).
# No other claim is made or implied. Does not touch ci-stage3-supervisor.ps1,
# ci-darkroom-run.ps1, ci-retain-dist.ps1, or anything under darkroom-src.
# Status file darkroom\evidence\installer-smoke-status.json is deliberately
# OUTSIDE the aa-MANIFEST set (it is not part of the gui-flow evidence contract).
# Bounds: every spawned process runs under its own hard timeout (Start-Process
# without -Wait, WaitForExit(ms), Kill on expiry). Those per-process limits are
# the real bounds and they sum to roughly 20 minutes worst case. The 8-minute
# deadline below is only re-checked BETWEEN steps as a stuck detector; it is not
# a total-time guarantee.
$ErrorActionPreference = 'Stop'
$deadline = (Get-Date).AddMinutes(8)
$Root = (Resolve-Path '.').Path
$status = [ordered]@{ phase = 'start'; steps = [ordered]@{}; error = $null }

function Save-Status {
  $status.phase = $script:phase
  $status | ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 (Join-Path $Root 'darkroom\evidence\installer-smoke-status.json')
}
function Guard { if ((Get-Date) -gt $deadline) { throw 'stuck detector: over 8 minutes between step boundaries' } }
function Run-Bounded([string]$Exe, [string[]]$ArgList, [int]$TimeoutMs, [string]$Tag) {
  $p = Start-Process -FilePath $Exe -ArgumentList $ArgList -PassThru
  $null = $p.Handle  # cache the handle now; without it ExitCode can come back null
  if (-not $p.WaitForExit($TimeoutMs)) {
    try { $p.Kill() } catch {}
    throw "$Tag timed out after $TimeoutMs ms (process killed)"
  }
  $p.WaitForExit()   # let async exit handling finish
  $p.Refresh()
  if ($null -eq $p.ExitCode) { return 127 }
  return $p.ExitCode
}

try {
  # 1. Preconditions: dist must exist from the supervisor step
  $script:phase = 'preconditions'
  $DistExe = Join-Path $Root 'dist\ElmohamdyDarkroom\ElmohamdyDarkroom.exe'
  if (-not (Test-Path $DistExe)) { throw "dist exe missing at $DistExe" }
  $status.steps.distPresent = 0; Save-Status; Guard

  # 2. chocolatey must already exist on the runner image
  $script:phase = 'choco-check'
  if (-not (Get-Command choco -ErrorAction SilentlyContinue)) { throw 'choco not found on PATH; the windows-server-2022-gui image was expected to provide it' }
  $status.steps.chocoPresent = 0; Save-Status; Guard

  # 3. Inno Setup, version pinned; choco gets its own execution timeout
  $script:phase = 'install-inno'
  $InnoVersion = '6.7.1'
  $rc = Run-Bounded 'choco' @('install','innosetup','--version', $InnoVersion,'-y','--no-progress','--limitoutput','--execution-timeout=240') 300000 'choco-install-inno'
  if ($rc -ne 0) { throw "choco install innosetup failed: $rc" }
  $iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
  if (-not (Test-Path $iscc)) { throw "ISCC.exe not found at $iscc" }
  $status.innoSetupVersion = $InnoVersion
  $status.isccFileVersion = (Get-Item $iscc).VersionInfo.FileVersion
  $status.steps.innoInstall = 0; Save-Status; Guard

  # 4. Compile installer. /DRepoRoot is passed unquoted: the runner repo path
  #    (C:\Users\circleci\project) contains no spaces; quoting would be needed
  #    if that ever changes.
  $script:phase = 'compile'
  $rc = Run-Bounded $iscc @("/DRepoRoot=$Root",'/DAppVersion=ci',(Join-Path $Root 'installer\ElmohamdyDarkroom.iss')) 420000 'iscc-compile'
  if ($rc -ne 0) { throw "iscc failed: $rc" }
  $setup = Get-ChildItem (Join-Path $Root 'installer-out\ElmohamdyDarkroom-Setup-*.exe') | Select-Object -First 1
  if (-not $setup) { throw "setup exe not produced under $Root\installer-out" }
  $status.steps.compile = 0
  $status.setupExe = $setup.FullName
  $status.setupBytes = $setup.Length
  Save-Status; Guard

  # 5. Custody: hash + copy into retained\installer (picked up by the existing darkroom-retained store_artifacts)
  $script:phase = 'retain'
  New-Item -ItemType Directory -Force (Join-Path $Root 'retained\installer') | Out-Null
  Copy-Item $setup.FullName (Join-Path $Root 'retained\installer\')
  (Get-FileHash $setup.FullName -Algorithm SHA256).Hash | Set-Content -Encoding ascii (Join-Path $Root 'retained\installer\INSTALLER-SHA256.txt')
  $status.steps.retain = 0; Save-Status; Guard

  # 6. Silent install (bounded)
  $script:phase = 'install'
  $rc = Run-Bounded $setup.FullName @('/VERYSILENT','/NORESTART','/SUPPRESSMSGBOXES') 300000 'silent-install'
  if ($rc -ne 0) { throw "silent install exit $rc" }
  $installed = Join-Path $env:LOCALAPPDATA 'Programs\ElmohamdyDarkroom\ElmohamdyDarkroom.exe'
  if (-not (Test-Path $installed)) { throw "installed exe missing at $installed" }
  $status.steps.silentInstall = 0; Save-Status; Guard

  # 7. Launch installed exe, require the main window, close gracefully
  $script:phase = 'launch-installed'
  $proc = Start-Process -FilePath $installed -PassThru
  $null = $proc.Handle  # same ExitCode-null guard as Run-Bounded
  $seen = $false
  for ($i = 0; $i -lt 24; $i++) {
    Start-Sleep -Seconds 5; $proc.Refresh()
    if ($proc.HasExited) { throw "installed exe exited early: $($proc.ExitCode)" }
    if ($proc.MainWindowHandle -ne 0 -and $proc.MainWindowTitle -like '*Darkroom*') { $seen = $true; break }
  }
  $status.windowSeen = $seen
  $status.windowTitle = "$($proc.MainWindowTitle)"
  $proc.CloseMainWindow() | Out-Null
  if (-not $proc.WaitForExit(30000)) { try { $proc.Kill() } catch {}; $status.forcedKill = $true }
  $proc.WaitForExit()
  $proc.Refresh()
  if ($null -eq $proc.ExitCode) { $status.appExit = '127' } else { $status.appExit = "$($proc.ExitCode)" }
  if (-not $seen) { throw 'installed exe main window not seen within 120 s' }
  $status.steps.launchInstalled = 0; Save-Status; Guard

  # 8. Silent uninstall (bounded); the Inno uninstaller relaunches itself from
  #    temp, so the spawned process returning is NOT proof of removal: poll.
  $script:phase = 'uninstall'
  $uninst = Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Programs\ElmohamdyDarkroom\unins*.exe') | Select-Object -First 1
  if (-not $uninst) { throw 'uninstaller not found' }
  $rc = Run-Bounded $uninst.FullName @('/VERYSILENT','/NORESTART','/SUPPRESSMSGBOXES') 120000 'silent-uninstall'
  if ($rc -ne 0) { throw "uninstall exit $rc" }
  $gone = $false
  for ($i = 0; $i -lt 15; $i++) {
    Start-Sleep -Seconds 2
    if (-not (Test-Path $installed)) { $gone = $true; break }
  }
  $status.installExeGone = $gone
  if (-not $gone) { throw 'installed exe still present 30 s after silent uninstall' }
  $status.steps.silentUninstall = 0
  $script:phase = 'complete'
  Save-Status
  exit 0
} catch {
  $status.error = $_.Exception.Message
  Save-Status
  Write-Host "INSTALLER-SMOKE FAILED [$($script:phase)]: $($_.Exception.Message)"
  exit 1
}
