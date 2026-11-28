Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public class SmokeWin3 {
 public delegate bool EnumProc(IntPtr h, IntPtr p);
 [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr p);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
 [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h,StringBuilder t,int n);
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h,IntPtr dc,uint flags);
 public struct RECT { public int Left, Top, Right, Bottom; }
 public static IntPtr FindMain(uint pid, out string title, out RECT rect) {
   IntPtr found = IntPtr.Zero; string t = ""; RECT rr = new RECT();
   EnumWindows((h,p) => {
     uint wpid; GetWindowThreadProcessId(h, out wpid);
     if (wpid != pid || !IsWindowVisible(h)) return true;
     var sb = new StringBuilder(512); GetWindowText(h, sb, 512);
     if (sb.Length == 0) return true;
     found = h; t = sb.ToString(); GetWindowRect(h, out rr); return false;
   }, IntPtr.Zero);
   title = t; rect = rr; return found;
 }
}
'@

function Capture-Window($App, $Tag) {
  $title = ''; $rect = New-Object SmokeWin3+RECT
  $hwnd = [SmokeWin3]::FindMain($App.Id, [ref]$title, [ref]$rect)
  if ($hwnd -eq [IntPtr]::Zero) { return [ordered]@{tag=$Tag; windowFound=$false} }
  $w = [Math]::Max(1, $rect.Right - $rect.Left); $h = [Math]::Max(1, $rect.Bottom - $rect.Top)
  $info = [ordered]@{tag=$Tag; windowFound=$true; windowTitle=$title; windowRect=@($rect.Left,$rect.Top,$rect.Right,$rect.Bottom)}
  try {
    $bmp = New-Object Drawing.Bitmap $w, $h
    $g = [Drawing.Graphics]::FromImage($bmp)
    $dc = $g.GetHdc()
    $ok = [SmokeWin3]::PrintWindow($hwnd, $dc, 2)
    if (-not $ok) { $null = [SmokeWin3]::PrintWindow($hwnd, $dc, 0) }
    $g.ReleaseHdc($dc); $g.Dispose()
    $Shot = Join-Path $Evidence ('probeB-printwindow-' + $Tag + '.png')
    $bmp.Save($Shot, [Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
    $info.printWindow = $Shot
  } catch { $info.printWindowError = $_.Exception.Message }
  try {
    $screen = New-Object Drawing.Bitmap 1280, 720
    $sg = [Drawing.Graphics]::FromImage($screen)
    $sg.CopyFromScreen(0, 0, 0, 0, $screen.Size)
    $crop = New-Object Drawing.Bitmap $w, $h
    $cg = [Drawing.Graphics]::FromImage($crop)
    $cg.DrawImage($screen, (New-Object Drawing.Rectangle 0,0,$w,$h), (New-Object Drawing.Rectangle $rect.Left,$rect.Top,$w,$h), [Drawing.GraphicsUnit]::Pixel)
    $CropPath = Join-Path $Evidence ('probeB-screencrop-' + $Tag + '.png')
    $crop.Save($CropPath, [Drawing.Imaging.ImageFormat]::Png)
    $cg.Dispose(); $crop.Dispose(); $sg.Dispose(); $screen.Dispose()
    $info.screenCrop = $CropPath
  } catch { $info.screenCropError = $_.Exception.Message }
  return $info
}

function Test-BlackFrame($Path) {
  $bmp = [Drawing.Bitmap]::FromFile($Path)
  $w = $bmp.Width; $h = $bmp.Height
  $black = 0; $n = 0
  for ($y = 0; $y -lt $h; $y += 7) {
    for ($x = 0; $x -lt $w; $x += 7) {
      $p = $bmp.GetPixel($x, $y); $n++
      if ($p.R -lt 16 -and $p.G -lt 16 -and $p.B -lt 16) { $black++ }
    }
  }
  $bmp.Dispose()
  return [ordered]@{samples=$n; nearBlack=$black; nearBlackFraction=[math]::Round($black / [double]$n, 3)}
}

