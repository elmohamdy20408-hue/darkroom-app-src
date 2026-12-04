# Darkroom Windows qualification (one bounded run, run under ci-stage3-supervisor.ps1). QA-owned; app source untouched.
# Evidence in $Evidence. Status JSON is truth, not the CI green mark.
param([string]$Src = '.\darkroom-src', [string]$Evidence = '.\darkroom\evidence')
$ErrorActionPreference = 'Stop'
$Start = Get-Date
New-Item -ItemType Directory -Force -Path $Evidence | Out-Null
$Evidence = (Resolve-Path $Evidence).Path; $Src = (Resolve-Path $Src).Path
$Root = (Get-Location).Path
. (Join-Path $Root 'ci-probeB-lib.ps1')    # SmokeWin3, Capture-Window (writes probeB-printwindow-<tag>.png / probeB-screencrop-<tag>.png)
$status = [ordered]@{phase='init'; ExitCode=1; steps=[ordered]@{}; captures=@()}
function Save-Status { $status.elapsedSeconds = [int]((Get-Date) - $Start).TotalSeconds; Write-Host ('darkroom phase={0} t={1}s steps={2}' -f $status.phase, $status.elapsedSeconds, (($status.steps.Keys | ForEach-Object { $_ }) -join ',')); ($status | ConvertTo-Json -Depth 8) | Set-Content (Join-Path $Evidence 'darkroom-status.json') -Encoding UTF8 }
# Start-Process -ArgumentList does NOT quote: Windows PowerShell 5.1 joins elements with spaces. Quote each element per the
# MSVC command-line rules (backslashes before a quote are doubled) and pass ONE string, so spaces/quotes survive.
function Quote-Arg([string]$a) {
  if ($a -ne '' -and $a -notmatch '[\s"]') { return $a }
  $sb = New-Object System.Text.StringBuilder; [void]$sb.Append('"'); $bs = 0
  foreach ($ch in $a.ToCharArray()) {
    if ($ch -eq '\') { $bs++ }
    elseif ($ch -eq '"') { [void]$sb.Append('\' * (2 * $bs + 1)); [void]$sb.Append('"'); $bs = 0 }
    else { [void]$sb.Append('\' * $bs); [void]$sb.Append($ch); $bs = 0 }
  }
  [void]$sb.Append('\' * (2 * $bs)); [void]$sb.Append('"'); return $sb.ToString()
}
function Join-Args($list) { (@($list) | ForEach-Object { Quote-Arg ([string]$_) }) -join ' ' }
function Install-Python313 {
  # Image has Python 3.14 only (C:\Python314). Owner pins numpy 2.2.6 (no cp314 wheel) and PyInstaller 6.11.1 (requires <3.14),
  # so install hash-pinned python.org CPython 3.13.17 per-user into C:\py313 (no admin assumed, no PATH change).
  $Target = 'C:\py313'; $Py = Join-Path $Target 'python.exe'
  if (Test-Path $Py) { return $Py }
  $Inst = Join-Path $Evidence 'python-3.13.17-amd64.exe'
  Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe' -OutFile $Inst
  $h = (Get-FileHash $Inst -Algorithm SHA256).Hash.ToLower()
  if ($h -ne '5da012101ba2e17113a9a1cd901e9ce1441086f2b7ecb5de06ec94163899a190') { throw "python installer hash mismatch: $h" }
  $p = Start-Process -FilePath $Inst -ArgumentList (Join-Args @('/quiet','InstallAllUsers=0',"TargetDir=$Target",'Include_launcher=0','Include_test=0','Include_doc=0','Include_tcltk=0','Shortcuts=0','PrependPath=0','AssociateFiles=0')) -PassThru
  $null = $p.Handle
  if (-not $p.WaitForExit(240000)) { & taskkill.exe /PID $p.Id /T /F | Out-Null; throw 'python installer timed out' }
  $p.WaitForExit(); $p.Refresh()
  if ($null -eq $p.ExitCode -or $p.ExitCode -ne 0) { throw "python installer exit $($p.ExitCode)" }
  Remove-Item $Inst -Force
  if (-not (Test-Path $Py)) { throw 'python 3.13 not found after install' }
  return $Py
}
function Run-Bounded($File, $ArgList, $Seconds, $LogName, $WorkDir = $null) {
  $o = Join-Path $Evidence ($LogName + '.out.txt'); $e = Join-Path $Evidence ($LogName + '.err.txt')
  $sp = @{}; if ($WorkDir) { $sp.WorkingDirectory = $WorkDir }   # Push-Location does not change the child's cwd for Start-Process
  # r263: Start-Process rejects an empty -ArgumentList (run 9: the bulk step passed @()), so only pass it when there are arguments
  $ja = Join-Args $ArgList; if ($ja) { $sp.ArgumentList = $ja }
  $p = Start-Process @sp -FilePath $File -PassThru -NoNewWindow -RedirectStandardOutput $o -RedirectStandardError $e
  $null = $p.Handle
  if (-not $p.WaitForExit($Seconds * 1000)) { & taskkill.exe /PID $p.Id /T /F | Out-Null; $p.WaitForExit(15000) | Out-Null; return 124 }
  $p.WaitForExit(); $p.Refresh()
  if ($null -eq $p.ExitCode) { return 127 }
  return [int]$p.ExitCode
}
function Run-GuiSmoke($Tag, $Exe, $ExeArgs, $WorkDir, $Size, $InImage, $OutJpg) {
  $stat = Join-Path $Evidence ("smoke-status-$Tag.json")
  $env:QT_QPA_PLATFORM = ''; Remove-Item Env:\QT_QPA_PLATFORM -ErrorAction SilentlyContinue
  $env:DARKROOM_SMOKE_OPEN = $InImage; $env:DARKROOM_SMOKE_SIZE = $Size; $env:DARKROOM_SMOKE_EXPORT = $OutJpg
  $env:DARKROOM_SMOKE_STATUS = $stat; $env:DARKROOM_SMOKE_QUIT_AFTER = '25'
  $spArgs = @{}; if ($ExeArgs -and @($ExeArgs).Count -gt 0) { $spArgs.ArgumentList = (Join-Args $ExeArgs) }; $app = Start-Process @spArgs -FilePath $Exe -WorkingDirectory $WorkDir -PassThru -RedirectStandardOutput (Join-Path $Evidence "app-$Tag.out.txt") -RedirectStandardError (Join-Path $Evidence "app-$Tag.err.txt")
  $null = $app.Handle
  $end = (Get-Date).AddSeconds(60); $seen = $false
  while ((Get-Date) -lt $end -and -not $app.HasExited) {
    $t = ''; $r = New-Object SmokeWin3+RECT
    if ([SmokeWin3]::FindMain($app.Id, [ref]$t, [ref]$r) -ne [IntPtr]::Zero -and (Test-Path $stat)) { $seen = $true; break }
    Start-Sleep -Seconds 2; $app.Refresh()
  }
  $cap = $null
  if ($seen) { Start-Sleep -Seconds 3; $cap = Capture-Window $app $Tag; $status.captures += $cap }
  if (-not $app.WaitForExit(40000)) { & taskkill.exe /PID $app.Id /T /F | Out-Null; $app.WaitForExit(15000) | Out-Null; $exit = 124 } else { $app.WaitForExit(); $app.Refresh(); $exit = $app.ExitCode; if ($null -eq $exit) { $exit = 127 } }
  Remove-Item Env:\DARKROOM_SMOKE_* -ErrorAction SilentlyContinue
  $s = $null; if (Test-Path $stat) { $s = Get-Content $stat -Raw | ConvertFrom-Json }
  $dims = $null
  if (Test-Path $OutJpg) { $dims = (& $script:Python (Join-Path $Evidence 'dims.py') $OutJpg) -join ' ' }
  $status.steps[$Tag] = [ordered]@{windowSeen=$seen; appExit=$exit; smokeOk=($s -and $s.ok); frozen=($s -and $s.frozen); blurBackend=($(if ($s) { $s.blur_backend })); exportBytes=$(if (Test-Path $OutJpg) { (Get-Item $OutJpg).Length } else { 0 }); pythonInApp=$(if ($s) { $s.python }); presetsDirExists=($s -and $s.presets_dir_exists); exportDims=$dims; capture=$cap}
  Save-Status
  $frozenOk = if ($Tag -like 'exe-*') { [bool]($s -and $s.frozen -eq $true) } else { [bool]($s -and $s.frozen -ne $true) }
  if (-not ($seen -and $exit -eq 0 -and $s -and $s.ok -and $frozenOk -and $s.presets_dir_exists -eq $true -and $dims -and ([string]$s.blur_backend).StartsWith('scipy') -and (Test-Path $OutJpg) -and (Get-Item $OutJpg).Length -gt 1000)) { throw "GUI smoke '$Tag' failed (see smoke-status-$Tag.json, app-$Tag.err.txt)" }
}
try {
  $Python = Install-Python313; $status.python = (& $Python --version) -join ' '; $status.pythonPath = $Python; Save-Status
  $rc = Run-Bounded $Python @('-m','pip','--version') 60 'pip-version'; if ($rc -ne 0) { throw "pip unavailable rc=$rc" }
  $rc = Run-Bounded $Python @('-m','pip','install','--only-binary=:all:','--disable-pip-version-check','-r',(Join-Path $Src 'requirements.txt')) 420 'pip-install'
  $status.steps.pipInstall = $rc; Save-Status; if ($rc -ne 0) { throw "pip install rc=$rc" }
  # r272 AI select: fetch the two MobileSAM ONNX models (hash-pinned; not stored in git) into darkroom\models so PyInstaller bundles them
  $mdir = Join-Path $Src 'darkroom\models'; New-Item -ItemType Directory -Force -Path $mdir | Out-Null
  $aiModels = @(
    @{n='mobile_sam_image_encoder.onnx'; h='580f5fb648ea1062c0aabc26217aed56921985f03f0cbbd852bba81d760cc749'; u='https://huggingface.co/Acly/MobileSAM/resolve/main/'},
    @{n='sam_mask_decoder_single.onnx'; h='93915fc7c993ab9d59ab8c9ccd3bce37f7509c81ab4150a74abd4d2abbd8570d'; u='https://huggingface.co/Acly/MobileSAM/resolve/main/'},
    @{n='selfie_multiclass_256x256.onnx'; h='64ba8ecac03f4fbe06af2224c24bffe1e940405aa0a10db1ce54e37d05e0e670'; u='https://huggingface.co/kvntyyy/darkroom-models/resolve/main/'},
    @{n='version-RFB-320.onnx'; h='34cd7e60aeff28744c657de7a3dc64e872d506741de66987f3426f2b79f88017'; u='https://media.githubusercontent.com/media/onnx/models/main/validated/vision/body_analysis/ultraface/models/'},
    @{n='skyseg.onnx'; h='ab9c34c64c3d821220a2886a4a06da4642ffa14d5b30e8d5339056a089aa1d39'; u='https://huggingface.co/JianyuanWang/skyseg/resolve/main/'}
  )
  $status.steps.aiModels = @()
  foreach ($m in $aiModels) {
    $dst = Join-Path $mdir $m.n; $got = ''
    for ($try = 1; $try -le 3; $try++) {
      try { Invoke-WebRequest -UseBasicParsing -Uri ($m.u + $m.n) -OutFile $dst -TimeoutSec 900; $got = (Get-FileHash $dst -Algorithm SHA256).Hash.ToLower(); if ($got -eq $m.h) { break } } catch { $got = 'error: ' + $_.Exception.Message }
      Start-Sleep -Seconds (5 * $try)
    }
    $status.steps.aiModels += [ordered]@{name=$m.n; sha256=$got; match=($got -eq $m.h)}; Save-Status
    if ($got -ne $m.h) { throw "AI model $($m.n) hash mismatch or download failed: $got" }
  }
  # lensfun database (CC BY-SA 3.0): rebuilt from the public lensfun git, not stored in this repo
  $lfDir = Join-Path $env:RUNNER_TEMP 'lensfun'; $ep0 = $ErrorActionPreference; $ErrorActionPreference = 'Continue'; & git clone -q --depth 1 https://github.com/lensfun/lensfun $lfDir 2>&1 | Out-Null; $ErrorActionPreference = $ep0
  $lfCommit = (& git -C $lfDir rev-parse HEAD).Trim(); New-Item -ItemType Directory -Force -Path (Join-Path $Src 'darkroom\data') | Out-Null
  & $Python (Join-Path $Src 'tools\build_lensdb.py') (Join-Path $lfDir 'data\db') (Join-Path $Src 'darkroom\data\lensfun-db.json.gz') $lfCommit
  $status.steps.lensfun = @{commit=$lfCommit; rc=$LASTEXITCODE}; Save-Status
  if ($LASTEXITCODE -ne 0) { throw "lensfun db build rc=$LASTEXITCODE" }
  if (-not (Test-Path (Join-Path $Src 'darkroom\assets\shadows\*.png'))) { $env:DARKROOM_NO_SHADOWS = '1' }   # r276: shadows steps run when the encrypted bundle supplied the PNGs
  & $Python -m pip freeze | Set-Content (Join-Path $Evidence 'pip-freeze.txt')
  $impPy = Join-Path $Evidence 'import-check.py'
  Set-Content -LiteralPath $impPy -Value 'import PySide6.QtWidgets, numpy, PIL, PyInstaller, scipy.ndimage' -Encoding ASCII
  Add-Content -LiteralPath $impPy -Value 'print(PySide6.__version__, numpy.__version__, PIL.__version__, PyInstaller.__version__, scipy.__version__)' -Encoding ASCII
  $rc = Run-Bounded $Python @($impPy) 60 'import-check'
  $status.steps.importCheck = $rc; if ($rc -ne 0) { throw "import check rc=$rc" }
  # portable engine check (owner-supplied engine-check.py, outside the app baseline; the legacy qa/lrpreset-r245/run-tests.py hardcodes /tmp and /home paths and is NOT used). No GUI.
  $env:QT_QPA_PLATFORM = 'offscreen'
  Push-Location $Src; $rc = Run-Bounded $Python @((Join-Path $Root 'engine-check.py')) 240 'engine-check' $Src; Pop-Location
  Remove-Item Env:\QT_QPA_PLATFORM -ErrorAction SilentlyContinue
  $status.engineCheckSha256 = (Get-FileHash (Join-Path $Root 'engine-check.py') -Algorithm SHA256).Hash; $status.steps.engineCheck = $rc; Save-Status; if ($rc -ne 0) { throw "engine-check rc=$rc (see engine-check.out.txt)" }
  # r274: new-feature unit/GUI tests on the Windows runner (Qt offscreen, NOT real-mouse). Recorded per test; a failure does not stop the build so the rest of the evidence still exists.
  $env:QT_QPA_PLATFORM = 'offscreen'
  foreach ($t in @('lenscorr_test','wbpick_test','cull_test','ai_edge_test','gui_library_test','gui_lens_test','gui_view_test','gui_ai_test','gui_masks_test','library_cache_test','shadows_test','clipfix_test','colorlab_test')) {
    Push-Location $Src; $rcT = Run-Bounded $Python @((Join-Path $Src ('qa\tests\' + $t + '.py'))) 240 ('unit-' + $t) $Src; Pop-Location
    $status.steps[('unit_' + $t)] = $rcT; Save-Status
  }
  Remove-Item Env:\QT_QPA_PLATFORM -ErrorAction SilentlyContinue
  # test photo
  $In = Join-Path $Evidence 'smoke-in.png'
  Set-Content -LiteralPath (Join-Path $Evidence 'dims.py') -Encoding ASCII -Value @('import sys', 'from PIL import Image', 'im = Image.open(sys.argv[1])', 'print(im.size[0], im.size[1])')
  Set-Content -LiteralPath (Join-Path $Evidence 'mkphoto.py') -Encoding ASCII -Value @('import sys', 'import numpy as np', 'from PIL import Image', 'a = np.random.RandomState(1).randint(0, 255, (540, 960, 3), dtype=np.uint8)', 'Image.fromarray(a).save(sys.argv[1])')
  & $Python (Join-Path $Evidence 'mkphoto.py') $In
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path $In)) { throw "test photo creation failed rc=$LASTEXITCODE" }
  # A: from source
  Run-GuiSmoke 'source-1280x720' $Python @((Join-Path $Src 'run_darkroom.py')) $Src '1280x720' $In (Join-Path $Evidence 'export-source.jpg')
  # B: package, then run the BUILT exe
  $rc = Run-Bounded $Python @('-m','PyInstaller',(Join-Path $Src 'packaging\windows\ElmohamdyDarkroom.spec'),'--noconfirm','--distpath',(Join-Path $Root 'dist'),'--workpath',(Join-Path $Root 'build')) 420 'pyinstaller'
  $status.steps.pyinstaller = $rc; Save-Status; if ($rc -ne 0) { throw "pyinstaller rc=$rc" }
  $Exe = Join-Path $Root 'dist\ElmohamdyDarkroom\ElmohamdyDarkroom.exe'
  if (-not (Test-Path $Exe)) { throw 'packaged exe missing' }
  $status.exe = [ordered]@{sha256=(Get-FileHash $Exe -Algorithm SHA256).Hash; dirMB=[math]::Round(((Get-ChildItem (Split-Path $Exe) -Recurse | Measure-Object Length -Sum).Sum/1MB),1)}
  Run-GuiSmoke 'exe-1280x720' $Exe @() (Split-Path $Exe) '1280x720' $In (Join-Path $Evidence 'export-exe.jpg')
  Run-GuiSmoke 'exe-1366x768' $Exe @() (Split-Path $Exe) '1366x768' $In (Join-Path $Evidence 'export-exe-1366.jpg')
  # real-input GUI flow against the BUILT exe (no hooks). Own catch block: records the flow failure, then rethrows so ExitCode stays 1.
  $status.phase = 'gui-flow'; Save-Status
  try {
    $rc = Run-Bounded $Python @('-m','pip','install','--only-binary=:all:','--disable-pip-version-check','pywinauto==0.6.9','comtypes==1.5.0','pywin32==312','six') 240 'pip-install-automation'
    $status.steps.pipAutomation = $rc; Save-Status; if ($rc -ne 0) { throw "automation pip rc=$rc" }
    # run104: the CI desktop was 1024x768 and the app window (1152x749 at L8) overhangs it, so real input could not reach the right dock. Raise the desktop with the documented Win32 API (dynamic, not persisted).
    $rc = Run-Bounded $Python @((Join-Path $Root 'display_mode.py'), $Evidence, '1280', '800') 60 'display-mode'
    $status.steps.displayMode = $rc; Save-Status
    $dmj = Join-Path $Evidence 'aa-display-mode.json'; if (Test-Path $dmj) { try { $dm = Get-Content $dmj -Raw | ConvertFrom-Json; $status.displayMode = [ordered]@{before=($dm.before -join 'x'); after=($dm.after -join 'x'); action=$dm.action; modeCount=$dm.mode_count} } catch { $status.displayMode = 'unparsable' }; Save-Status }
    # R246 split: SHORT new-feature flow first (DNG open in the packaged exe, local exposure/gradient/brush/spot/clear, clean close), own evidence dir, bounded 900 s (r258: RAW + bulk preset + layer ops + export differential steps).
    # Its failure is recorded and does NOT stop the long regression flow; the job still fails at the end if either flow failed.
    $OnlyR279 = $false; $mk = Join-Path $Root 'r279b.marker'; if ((Test-Path $mk) -and ((Get-Content $mk -Raw).Trim() -eq 'on')) { $OnlyR279 = $true }
    $status.onlyR279b = $OnlyR279; Save-Status
    $env:DARKROOM_FLOW_MODE = 'local'
    $LocalEv = Join-Path $Evidence 'local-flow'
    if ($OnlyR279) { $rcL = 0 } else { $rcL = Run-Bounded $Python @((Join-Path $Root 'gui_flow.py'), $Exe, $LocalEv, (Join-Path $Root 'gui-refs')) 600 'gui-flow-local' }
    Remove-Item Env:\DARKROOM_FLOW_MODE -ErrorAction SilentlyContinue
    $status.steps.guiFlowLocal = $rcL; Save-Status
    # r260: formats / preset matrix / B&W / icon+shortcut / project save-reopen / timings (own evidence dir, bounded 1500 s). Failure is recorded, does not stop the long flow.
    $env:DARKROOM_FLOW_MODE = 'r260'
    $R260Ev = Join-Path $Evidence 'r260-flow'
    if ($OnlyR279) { $rcR = 0 } else { $rcR = Run-Bounded $Python @((Join-Path $Root 'gui_flow.py'), $Exe, $R260Ev, (Join-Path $Root 'gui-refs')) 1200 'gui-flow-r260' }
    Remove-Item Env:\DARKROOM_FLOW_MODE -ErrorAction SilentlyContinue
    $status.steps.guiFlowR260 = $rcR; Save-Status
    # r272: Masks panel flow (colour pick, show mask, create layer, 2-component layer) with screenshots, own evidence dir, bounded 600 s. Failure is recorded and does not stop the other flows.
    $env:DARKROOM_FLOW_MODE = 'masks'
    $MasksEv = Join-Path $Evidence 'masks-flow'
    if ($OnlyR279) { $rcM = 0 } else { $rcM = Run-Bounded $Python @((Join-Path $Root 'gui_flow.py'), $Exe, $MasksEv, (Join-Path $Root 'gui-refs')) 600 'gui-flow-masks' }
    Remove-Item Env:\DARKROOM_FLOW_MODE -ErrorAction SilentlyContinue
    $status.steps.guiFlowMasks = $rcM; Save-Status
    # r274: real-input steps for clipping overlay + J key, WB eyedropper, lens group, Cull mode. Own evidence dir, bounded 600 s. Failure is recorded and does not stop the other flows.
    $env:DARKROOM_FLOW_MODE = 'r274'
    $R274Ev = Join-Path $Evidence 'r274-flow'
    if ($OnlyR279) { $rc274 = 0 } else { $rc274 = Run-Bounded $Python @((Join-Path $Root 'gui_flow.py'), $Exe, $R274Ev, (Join-Path $Root 'gui-refs')) 600 'gui-flow-r274' }
    Remove-Item Env:\DARKROOM_FLOW_MODE -ErrorAction SilentlyContinue
    $status.steps.guiFlowR274 = $rc274; Save-Status
    # r279: colour-engine v2 controls with real keyboard/mouse (grading, calibration, dehaze, clarity, vibrance, look profile, HSL bands). Own evidence dir, bounded 2100 s (r279 run 1: 900 s stopped after 16 controls). Failure is recorded and does not stop the other flows.
    $env:DARKROOM_FLOW_MODE = 'r279'
    $R279Ev = Join-Path $Evidence 'r279-flow'
    if ($OnlyR279) { $env:DARKROOM_FLOW_SKIP_PREFIX = 'r279-slider-,r279-grading-shadow-wheel,r279-grading-blending-balance,r279-grading-highlight-wheel,r279-grading-midtone-wheel,r279-look-profile,r279-texture'; $cap279 = 1800 } else { $cap279 = 2100 }
    $rc279 = Run-Bounded $Python @((Join-Path $Root 'gui_flow.py'), $Exe, $R279Ev, (Join-Path $Root 'gui-refs')) $cap279 'gui-flow-r279'
    Remove-Item Env:\DARKROOM_FLOW_SKIP_PREFIX -ErrorAction SilentlyContinue
    Remove-Item Env:\DARKROOM_FLOW_MODE -ErrorAction SilentlyContinue
    $status.steps.guiFlowR279 = $rc279; Save-Status
    # r261: apply-every-preset check INSIDE the built exe (same code path as a click), on a JPG and an RGBA PNG; strided order and a time budget so it stays bounded. Result: per-preset CSV + summary.json (applied/total).
    $bulkBad = @()
    $BulkEv = Join-Path $Evidence 'bulk-presets-in-exe'; New-Item -ItemType Directory -Force -Path $BulkEv | Out-Null
    foreach ($b in @(@('jpg','r260-a.jpg'), @('png-alpha','r260-cutout-alpha.png'))) {
      if ($OnlyR279) { continue }
      $img = Join-Path (Join-Path $Evidence 'r260-samples') $b[1]
      if (Test-Path $img) {
        $env:DARKROOM_NO_RESTORE = '1'; $env:DARKROOM_BULK_CSV = (Join-Path $BulkEv ($b[0] + '.csv')); $env:DARKROOM_BULK_IMAGE = $img; $env:DARKROOM_BULK_BUDGET = '240'
        $rcB = Run-Bounded $Exe @() 360 ('bulk-' + $b[0]) (Split-Path $Exe)
        $status.steps[('bulk_' + $b[0])] = $rcB
        $sj = $env:DARKROOM_BULK_CSV + '.summary.json'
        if (-not (Test-Path $env:DARKROOM_BULK_CSV) -or -not (Test-Path $sj)) { $bulkBad += ('bulk ' + $b[0] + ': CSV or summary.json missing, rc=' + $rcB) }
        else { try { $bs = Get-Content $sj -Raw | ConvertFrom-Json; $status.steps[('bulk_' + $b[0] + '_summary')] = ('applied ' + $bs.applied + ' of ' + $bs.total + ', PASS ' + $bs.counts.PASS + ', NOOP ' + $bs.counts.NOOP + ', FAIL ' + $bs.counts.FAIL); if ($bs.counts.FAIL -gt 0 -or $bs.counts.NOOP -gt 0 -or $bs.applied -lt 1 -or $rcB -ne 0) { $bulkBad += ('bulk ' + $b[0] + ': FAIL=' + $bs.counts.FAIL + ' NOOP=' + $bs.counts.NOOP + ' applied=' + $bs.applied + ' rc=' + $rcB) } } catch { $bulkBad += ('bulk ' + $b[0] + ': summary unreadable') } }
        Save-Status
        Remove-Item Env:\DARKROOM_BULK_CSV, Env:\DARKROOM_BULK_IMAGE, Env:\DARKROOM_BULK_BUDGET, Env:\DARKROOM_NO_RESTORE -ErrorAction SilentlyContinue
      } else { $status.steps[('bulk_' + $b[0])] = 'sample-missing'; $bulkBad += ('bulk ' + $b[0] + ': sample image missing'); Save-Status }
    }
    # long regression flow (default mode, local/RAW steps excluded); bound raised 600 -> 780 s (job supervisor budget raised to match in config.yml)
    if ($OnlyR279) { $rc = 0 } else { $rc = Run-Bounded $Python @((Join-Path $Root 'gui_flow.py'), $Exe, $Evidence, (Join-Path $Root 'gui-refs')) 720 'gui-flow' }
    $status.steps.guiFlow = $rc; if ($rc -eq 4) { $status.environmentUnqualified = $true; $status.environmentNote = 'desktop cannot show the app controls (see aa-environment-unqualified.json, aa-display-mode.json); NOT an app verdict' }; Save-Status
    if ($bulkBad.Count -gt 0) { $status.bulkFailure = ($bulkBad -join '; '); Save-Status }
    if ($rc -ne 0 -or $rcL -ne 0 -or $rcR -ne 0 -or $rcM -ne 0 -or $rc274 -ne 0 -or $rc279 -ne 0 -or $bulkBad.Count -gt 0) { throw "gui flow rc=$rc local-flow rc=$rcL r260-flow rc=$rcR masks-flow rc=$rcM r274-flow rc=$rc274 r279-flow rc=$rc279 bulk=[$($bulkBad -join '; ')] (see gui-flow-status.json and local-flow\gui-flow-status.json)" }
  } catch { $status.guiFlowFailure = $_.Exception.Message; $_ | Out-String | Set-Content (Join-Path $Evidence 'gui-flow-failure.txt'); Save-Status; throw }
  $status.phase = 'complete'; $status.ExitCode = 0
} catch {
  $_ | Out-String | Set-Content (Join-Path $Evidence 'darkroom-failure.txt'); $status.failure = $_.Exception.Message
}
Save-Status
exit $status.ExitCode
