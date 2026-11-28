# Outer bounded supervisor for the stage-3 GUI workflow script (CI invokes THIS, not the script).
# Hard wall: the script child gets $BudgetMinutes; on overrun the supervisor tree-kills the child
# (taskkill itself bounded at 10s; post-kill wait bounded at 15s) and exits 124 with evidence.
# Every wait in this file is bounded; supervisor shutdown after expiry is <1 min.
param([int]$BudgetMinutes = 14, [string]$ScriptPath = '.\7-ci-gui-workflow.ps1', [string]$EvidenceDir = '.\gui-workflow\evidence',
      # Test seams (defaults are the Windows image paths used in CI; tests on Linux override them):
      [string]$ChildExe = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe",
      [string]$TaskkillExe = "$env:SystemRoot\System32\taskkill.exe",
      [double]$BudgetSecondsOverride = 0,
      [int]$PollSeconds = 30,
      [switch]$TestForceNullExit,
      [switch]$ForwardEvidenceDir)   # also pass -Evidence <EvidenceDir> to the child so both write the same dir
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
$sup = [ordered]@{childPid=$null; budgetMinutes=$BudgetMinutes; supervisorTimedOut=$false; supervisorKillFailed=$false; taskkillHung=$false; started=(Get-Date).ToString('o')}
function Write-Sup($obj, $dir) { ($obj | ConvertTo-Json -Depth 4) | Set-Content (Join-Path $dir 'supervisor-status.json') -Encoding UTF8 }
# Fail closed on a missing child script: exit 126, never a green run.
if (-not (Test-Path -LiteralPath $ScriptPath)) { $sup.childScriptMissing = $true; Write-Sup $sup $EvidenceDir; Write-Host "supervisor: child script missing: $ScriptPath"; exit 126 }
try {
  $childArgs = '-NoProfile -ExecutionPolicy Bypass -File "' + $ScriptPath + '"'
  if ($ForwardEvidenceDir) { $childArgs += ' -Evidence "' + $EvidenceDir + '"' }
  $child = Start-Process -FilePath $ChildExe -ArgumentList $childArgs -PassThru -NoNewWindow
} catch {
  $sup.childStartFailed = $true; $sup.childStartError = $_.Exception.Message; Write-Sup $sup $EvidenceDir; Write-Host 'supervisor: child failed to start'; exit 126
}
# Cache the process handle NOW: without it, Process.ExitCode can come back null after exit on Windows
# PowerShell, and `exit $null` is exit 0 (job 230: a failed child reported as success).
$null = $child.Handle
$sup.childPid = $child.Id
Write-Sup $sup $EvidenceDir
$start = Get-Date
$timedOut = $false
while (-not $child.WaitForExit($PollSeconds * 1000)) {
  Write-Host ("supervisor: child {0} running, elapsed {1:n0}s" -f $child.Id, ((Get-Date) - $start).TotalSeconds)
  $limitSec = if ($BudgetSecondsOverride -gt 0) { $BudgetSecondsOverride } else { $BudgetMinutes * 60 }
  if (((Get-Date) - $start).TotalSeconds -ge $limitSec) { $timedOut = $true; break }
}
if ($timedOut) {
  $sup.supervisorTimedOut = $true
  Write-Sup $sup $EvidenceDir   # evidence BEFORE any kill attempt
  $ws = @{}; if ($PSVersionTable.PSEdition -eq 'Desktop' -or $IsWindows) { $ws.WindowStyle = 'Hidden' }   # WindowStyle is Windows-only
  try {
    $tk = Start-Process -FilePath $TaskkillExe -ArgumentList '/PID', "$($child.Id)", '/T', '/F' -PassThru @ws
    if (-not $tk.WaitForExit(10000)) { try { $tk.Kill() } catch {}; $sup.taskkillHung = $true; Write-Sup $sup $EvidenceDir }
  } catch { $sup.taskkillStartFailed = $true; Write-Sup $sup $EvidenceDir }
  if (-not $child.WaitForExit(15000)) { $sup.supervisorKillFailed = $true; Write-Sup $sup $EvidenceDir; Write-Host 'supervisor: child did not die within bounded kill; evidence preserved'; exit 125 }
  Write-Sup $sup $EvidenceDir
  Write-Host "supervisor: child exceeded $BudgetMinutes-minute budget; tree-killed; evidence preserved"
  exit 124
}
$child.WaitForExit()   # parameterless wait finishes the exit-code bookkeeping after the bounded wait above
$child.Refresh()
$code = $child.ExitCode
if ($TestForceNullExit) { $code = $null }
$sup.childExitCode = $code
if ($null -eq $code -or $code -isnot [int]) {
  $sup.childExitCodeUnavailable = $true
  Write-Sup $sup $EvidenceDir
  Write-Host 'supervisor: child exit code unavailable; failing closed (exit 127), never treating it as success'
  exit 127
}
Write-Sup $sup $EvidenceDir
Write-Host "supervisor: child exited $code in $([int]((Get-Date) - $start).TotalSeconds)s"
exit $code
