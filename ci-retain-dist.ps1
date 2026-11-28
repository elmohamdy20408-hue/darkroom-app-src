# Artifact retention for the Darkroom qualification job (versioned, additive; the frozen runner is untouched).
# Runs after the supervised step with when: always. It never fails the job: every problem is written to retained\IDENTITY.txt and the script exits 0.
# Order matters: the exe hash is written FIRST, independent of any zip problem.
# The zip is built in retain-work\ (NOT published) and moved into retained\ only after it verifies, so a failed or partial zip can never be uploaded.
$ErrorActionPreference = 'Continue'
$sw = [Diagnostics.Stopwatch]::StartNew()
$Out = 'retained'; $Work = 'retain-work'; $Id = Join-Path $Out 'IDENTITY.txt'
$status = 'unset'
function Put([string]$line) { try { Add-Content -Path $Id -Value $line -Encoding ASCII } catch { }; Write-Host $line }
function Finish { Put ('status ' + $status); Put ('elapsed_seconds ' + [int]$sw.Elapsed.TotalSeconds); exit 0 }
try { New-Item -ItemType Directory -Force -Path $Out | Out-Null; New-Item -ItemType Directory -Force -Path $Work | Out-Null; Set-Content -Path $Id -Value ('retention_script_version 4') -Encoding ASCII } catch { Write-Host ('setup error ' + $_.Exception.Message); $status = 'setup_error'; Finish }
try { Put ('source_head ' + ((& git rev-parse HEAD) -join '')) } catch { Put ('source_head ERROR ' + $_.Exception.Message) }
$Dist = 'dist\ElmohamdyDarkroom'; $Exe = Join-Path $Dist 'ElmohamdyDarkroom.exe'
if (-not (Test-Path $Exe)) { $status = 'no_dist_exe_at_job_end'; Finish }
$post = $null
try { $post = (Get-FileHash $Exe -Algorithm SHA256).Hash; Put ('exe_sha256_post ' + $post) } catch { Put ('exe_sha256_post ERROR ' + $_.Exception.Message) }
$pre = $null
try {
  $st = Get-Content 'darkroom\evidence\darkroom-status.json' -Raw | ConvertFrom-Json
  $pre = [string]$st.exe.sha256
  if ($pre) { Put ('exe_sha256_pre_from_darkroom_status ' + $pre) } else { Put 'exe_sha256_pre_from_darkroom_status UNAVAILABLE no_exe_sha256_field' }
} catch { Put ('exe_sha256_pre_from_darkroom_status UNAVAILABLE ' + $_.Exception.Message) }
if ($pre -and $post) { if ([string]::Equals($pre, $post, [StringComparison]::OrdinalIgnoreCase)) { Put 'exe_hash_pre_post MATCH' } else { Put 'exe_hash_pre_post MISMATCH' } } else { Put 'exe_hash_pre_post UNCOMPARABLE' }

# v3 addition: publish the raw exe itself plus a standalone sha file, so custody needs a ~9 MB transfer instead of the ~101 MB zip.
# Never fatal: any problem is recorded in IDENTITY.txt and the script continues; the zip publish below is unchanged.
try {
  $ExeOut = Join-Path $Out 'ElmohamdyDarkroom.exe'
  Copy-Item -Path $Exe -Destination $ExeOut -Force -ErrorAction Stop
  $csha = (Get-FileHash $ExeOut -Algorithm SHA256).Hash
  $clen = (Get-Item $ExeOut).Length
  if ($post -and [string]::Equals($csha, $post, [StringComparison]::OrdinalIgnoreCase)) { Put ('exe_published retained/ElmohamdyDarkroom.exe bytes ' + $clen + ' sha256_match_post MATCH') }
  else { Put ('exe_published retained/ElmohamdyDarkroom.exe bytes ' + $clen + ' sha256_match_post MISMATCH') }
  try { Set-Content -Path (Join-Path $Out 'EXE-SHA256.txt') -Value ($post + '  ElmohamdyDarkroom.exe') -Encoding ASCII } catch { Put ('exe_sha_file ERROR ' + $_.Exception.Message) }
} catch { Put ('exe_publish ERROR ' + $_.Exception.Message) }
try { Put ('dist_files ' + (Get-ChildItem $Dist -Recurse -File | Measure-Object).Count) } catch { Put ('dist_files ERROR ' + $_.Exception.Message) }
# v6 addition (R247): THIRD-PARTY-NOTICES.txt must sit in the dist root (not only inside _internal). Never fatal.
try { $nt = Join-Path $Dist 'THIRD-PARTY-NOTICES.txt'; if (Test-Path $nt) { Put ('dist_root_notices PRESENT bytes ' + (Get-Item $nt).Length + ' sha256 ' + (Get-FileHash $nt -Algorithm SHA256).Hash) } else { Put 'dist_root_notices MISSING' } } catch { Put ('dist_root_notices ERROR ' + $_.Exception.Message) }
# v4 addition (R246): list the RAW stack inside the packaged dist (rawpy / LibRaw files with sizes) so RAW packaging is checkable without downloading the zip. Never fatal.
try {
  $DistFull = (Resolve-Path $Dist).Path
  $raw = @(Get-ChildItem $DistFull -Recurse -File | Where-Object { $_.FullName -match '(?i)rawpy|libraw' })
  Put ('dist_raw_entries ' + $raw.Count)
  foreach ($f in ($raw | Select-Object -First 40)) { Put ('dist_raw_file ' + $f.FullName.Substring($DistFull.Length).TrimStart('\') + ' bytes ' + $f.Length) }
} catch { Put ('dist_raw_entries ERROR ' + $_.Exception.Message) }
$job = $null; $Partial = $null; $Final = $null
try {
  $Partial = Join-Path (Resolve-Path $Work).Path 'ElmohamdyDarkroom-dist.zip.partial'; $Final = Join-Path (Resolve-Path $Out).Path 'ElmohamdyDarkroom-dist.zip'; $DistAbs = (Resolve-Path $Dist).Path
  if (Test-Path $Partial) { Remove-Item $Partial -Force }
  $job = Start-Job -ScriptBlock { param($src, $dst)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($src, $dst, [IO.Compression.CompressionLevel]::Fastest, $true) } -ArgumentList $DistAbs, $Partial
} catch { Put ('zip_start_error ' + $_.Exception.Message); $status = 'zip_start_error'; Finish }
$limit = 240; $done = $false
while ($sw.Elapsed.TotalSeconds -lt $limit) {
  if ($job.State -ne 'Running') { $done = $true; break }
  Start-Sleep -Seconds 5; Write-Host ('zipping ' + [int]$sw.Elapsed.TotalSeconds + 's')
}
if (-not $done) {
  try { Stop-Job $job -ErrorAction SilentlyContinue } catch { }
  try { Remove-Job $job -Force -ErrorAction SilentlyContinue } catch { }
  try { Remove-Item $Partial -Force -ErrorAction Stop } catch { Put ('partial_cleanup_error ' + $_.Exception.Message + ' (partial is outside retained and is not published)') }
  $status = 'zip_timeout_after_seconds ' + $limit; Finish
}
$jstate = [string]$job.State; $err = $null
try { Receive-Job $job -ErrorAction SilentlyContinue -ErrorVariable err | Out-Null } catch { }
try { Remove-Job $job -Force -ErrorAction SilentlyContinue } catch { }
if ($jstate -ne 'Completed' -or ($err -and $err.Count -gt 0) -or -not (Test-Path $Partial)) {
  try { Remove-Item $Partial -Force -ErrorAction SilentlyContinue } catch { }
  $status = 'zip_failed job_state ' + $jstate + ' ' + (($err | Out-String) -replace '\s+', ' '); Finish
}
try {
  $pz = Get-Item $Partial; $psha = (Get-FileHash $Partial -Algorithm SHA256).Hash; Put ('zip_bytes ' + $pz.Length); Put ('zip_sha256 ' + $psha)
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  $za = $null; $n = -1; $elen = -1
  try { $za = [IO.Compression.ZipFile]::OpenRead($Partial); $n = $za.Entries.Count; $e = $za.Entries | Where-Object { $_.FullName -like '*ElmohamdyDarkroom.exe' } | Select-Object -First 1; if ($e) { $elen = $e.Length }; try { $ne = $za.Entries | Where-Object { $_.FullName -like '*THIRD-PARTY-NOTICES.txt' -and (($_.FullName -split '[\\/]').Count -le 2) } | Select-Object -First 1; if ($ne) { Put ('zip_root_notices PRESENT entry ' + $ne.FullName + ' bytes ' + $ne.Length) } else { Put 'zip_root_notices MISSING' }; $nall = @($za.Entries | Where-Object { $_.FullName -like '*THIRD-PARTY-NOTICES.txt' }); Put ('zip_notices_all_entries ' + (($nall | ForEach-Object { $_.FullName }) -join ' | ')) } catch { Put ('zip_root_notices ERROR ' + $_.Exception.Message) } } finally { if ($za) { $za.Dispose() } }
  $flen = (Get-Item $Exe).Length
  Put ('zip_entries ' + $n); Put ('zip_exe_entry_bytes ' + $elen + ' file_bytes ' + $flen)
  if (-not ($elen -eq $flen -and $n -gt 0)) { try { Remove-Item $Partial -Force -ErrorAction SilentlyContinue } catch { }; $status = 'zip_verify_mismatch'; Finish }
  if (Test-Path $Final) { Remove-Item $Final -Force }
  Move-Item -Path $Partial -Destination $Final -Force -ErrorAction Stop
  $fsha = (Get-FileHash $Final -Algorithm SHA256).Hash
  if ([string]::Equals($fsha, $psha, [StringComparison]::OrdinalIgnoreCase) -and (Test-Path $Final)) { Put ('zip_published retained/ElmohamdyDarkroom-dist.zip'); $status = 'ok' }
  else { try { Remove-Item $Final -Force -ErrorAction SilentlyContinue } catch { }; $status = 'zip_publish_hash_mismatch' }
} catch { try { Remove-Item $Final -Force -ErrorAction SilentlyContinue } catch { }; $status = 'zip_verify_error ' + $_.Exception.Message }
Finish
