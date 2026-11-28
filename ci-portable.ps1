# r258: build the PORTABLE single-file exe (PyInstaller one-file), then smoke it from an empty folder: cold start, warm start, window seen, export, clean exit.
# Evidence: $Evidence\portable-status.json. Never fails the job on its own (the workflow step is continue-on-error); status JSON is the truth.
param([string]$Src = '.\darkroom-src', [string]$Evidence = '.\darkroom\evidence')
$ErrorActionPreference = 'Stop'
$Start = Get-Date
New-Item -ItemType Directory -Force -Path $Evidence | Out-Null
$Evidence = (Resolve-Path $Evidence).Path; $Src = (Resolve-Path $Src).Path; $Root = (Get-Location).Path
. (Join-Path $Root 'ci-probeB-lib.ps1')
$st = [ordered]@{phase='init'; ok=$false; smokes=[ordered]@{}}
function Save { $st.elapsedSeconds = [int]((Get-Date) - $Start).TotalSeconds; ($st | ConvertTo-Json -Depth 8) | Set-Content (Join-Path $Evidence 'portable-status.json') -Encoding UTF8 }
function Quote-Arg([string]$a) { if ($a -ne '' -and $a -notmatch '[\s"]') { return $a }; return '"' + ($a -replace '"', '\"') + '"' }
function Smoke($Tag, $Exe, $WorkDir, $InImage, $OutJpg) {
  $stat = Join-Path $Evidence "smoke-status-$Tag.json"; Remove-Item $stat -ErrorAction SilentlyContinue
  $env:DARKROOM_SMOKE_OPEN = $InImage; $env:DARKROOM_SMOKE_SIZE = '1280x720'; $env:DARKROOM_SMOKE_EXPORT = $OutJpg; $env:DARKROOM_SMOKE_STATUS = $stat; $env:DARKROOM_SMOKE_QUIT_AFTER = '25'
  $t0 = Get-Date
  $app = Start-Process -FilePath $Exe -WorkingDirectory $WorkDir -PassThru -RedirectStandardOutput (Join-Path $Evidence "app-$Tag.out.txt") -RedirectStandardError (Join-Path $Evidence "app-$Tag.err.txt")
  $null = $app.Handle; $end = (Get-Date).AddSeconds(90); $seen = $false; $toWindow = $null
  while ((Get-Date) -lt $end -and -not $app.HasExited) {
    $t = ''; $r = New-Object SmokeWin3+RECT
    $pids = @($app.Id); try { $kids = @($app.Id); for ($d = 0; $d -lt 3; $d++) { $kids = @(Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object { $kids -contains $_.ParentProcessId } | ForEach-Object { [int]$_.ProcessId }); $pids += $kids } } catch {}
    $found = [IntPtr]::Zero; foreach ($pp in ($pids | Select-Object -Unique)) { $t = ''; $r = New-Object SmokeWin3+RECT; $found = [SmokeWin3]::FindMain([int]$pp, [ref]$t, [ref]$r); if ($found -ne [IntPtr]::Zero) { break } }
    if ($found -ne [IntPtr]::Zero) { $toWindow = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1); if (Test-Path $stat) { $seen = $true; break } }
    Start-Sleep -Milliseconds 500; $app.Refresh()
  }
  $cap = $null; if ($seen) { Start-Sleep -Seconds 3; $cap = try { Capture-Window $app $Tag } catch { $null } }
  if (-not $app.WaitForExit(45000)) { & taskkill.exe /PID $app.Id /T /F | Out-Null; $app.WaitForExit(15000) | Out-Null; $exit = 124 } else { $app.WaitForExit(); $app.Refresh(); $exit = $app.ExitCode; if ($null -eq $exit) { $exit = 127 } }
  Remove-Item Env:\DARKROOM_SMOKE_* -ErrorAction SilentlyContinue
  $s = $null; if (Test-Path $stat) { $s = Get-Content $stat -Raw | ConvertFrom-Json }
  $bytes = if (Test-Path $OutJpg) { (Get-Item $OutJpg).Length } else { 0 }
  $ok = [bool]($seen -and $exit -eq 0 -and $s -and $s.ok -and $s.frozen -eq $true -and $s.presets_dir_exists -eq $true -and ([string]$s.blur_backend).StartsWith('scipy') -and $bytes -gt 1000)
  $st.smokes[$Tag] = [ordered]@{ok=$ok; windowSeen=$seen; secondsToWindow=$toWindow; secondsTotal=[math]::Round(((Get-Date) - $t0).TotalSeconds, 1); appExit=$exit; frozen=($s -and $s.frozen); exportBytes=$bytes; capture=$cap}
  Save; return $ok
}
try {
  $py = 'C:\py313\python.exe'
  try { $ds = Get-Content (Join-Path $Evidence 'darkroom-status.json') -Raw | ConvertFrom-Json; if ($ds.pythonPath -and (Test-Path $ds.pythonPath)) { $py = $ds.pythonPath } } catch {}
  if (-not (Test-Path $py)) { throw "python for the build not found ($py); the main run did not install it" }
  $st.python = $py; $st.phase = 'build'; Save
  $o = Join-Path $Evidence 'pyinstaller-portable.out.txt'; $e = Join-Path $Evidence 'pyinstaller-portable.err.txt'
  $pargs = (@('-m', 'PyInstaller', (Join-Path $Src 'packaging\windows\ElmohamdyDarkroom-portable.spec'), '--noconfirm', '--distpath', (Join-Path $Root 'dist-portable'), '--workpath', (Join-Path $Root 'build-portable')) | ForEach-Object { Quote-Arg $_ }) -join ' '
  $p = Start-Process -FilePath $py -ArgumentList $pargs -PassThru -NoNewWindow -RedirectStandardOutput $o -RedirectStandardError $e; $null = $p.Handle
  if (-not $p.WaitForExit(840000)) { & taskkill.exe /PID $p.Id /T /F | Out-Null; throw 'portable pyinstaller timed out (14 min)' }
  $p.WaitForExit(); $p.Refresh(); if ($p.ExitCode -ne 0) { throw "portable pyinstaller rc=$($p.ExitCode)" }
  $built = Join-Path $Root 'dist-portable\ElmohamdyDarkroom-portable.exe'; if (-not (Test-Path $built)) { throw 'portable exe missing after build' }
  New-Item -ItemType Directory -Force -Path (Join-Path $Root 'portable-out') | Out-Null
  $out = Join-Path $Root 'portable-out\Darkroom-Portable-r258.exe'; Copy-Item $built $out -Force
  $st.exe = [ordered]@{name='Darkroom-Portable-r258.exe'; bytes=(Get-Item $out).Length; mb=[math]::Round((Get-Item $out).Length / 1MB, 1); sha256=(Get-FileHash $out -Algorithm SHA256).Hash.ToLower(); signed=((Get-AuthenticodeSignature $out).Status.ToString())}
  $st.buildSeconds = [int]((Get-Date) - $Start).TotalSeconds; $st.phase = 'smoke'; Save
  # run it from an EMPTY folder, nothing else beside it: proves it needs no setup and no side files
  $clean = Join-Path $env:RUNNER_TEMP 'portable-clean'; Remove-Item $clean -Recurse -Force -ErrorAction SilentlyContinue; New-Item -ItemType Directory -Force -Path $clean | Out-Null
  $exe = Join-Path $clean 'Darkroom-Portable-r258.exe'; Copy-Item $out $exe
  $In = Join-Path $Evidence 'smoke-in.png'
  if (-not (Test-Path $In)) { & $py -c "from PIL import Image; import numpy as n; Image.fromarray((n.random.default_rng(1).random((240,320,3))*255).astype('uint8')).save(r'$In')" }
  $tmpBefore = @(Get-ChildItem $env:TEMP -Filter '_MEI*' -Directory -ErrorAction SilentlyContinue).Count
  $a = Smoke 'portable-cold' $exe $clean $In (Join-Path $Evidence 'export-portable-cold.jpg')
  $b = Smoke 'portable-warm' $exe $clean $In (Join-Path $Evidence 'export-portable-warm.jpg')
  $left = @(Get-ChildItem $clean -Force | ForEach-Object { $_.Name })
  $st.folderAfterRun = $left; $st.unpackFoldersLeftInTemp = @(Get-ChildItem $env:TEMP -Filter '_MEI*' -Directory -ErrorAction SilentlyContinue).Count - $tmpBefore
  $st.ok = [bool]($a -and $b); $st.phase = 'complete'; Save
} catch { $st.failure = $_.Exception.Message; $_ | Out-String | Set-Content (Join-Path $Evidence 'portable-failure.txt'); Save }
exit 0
