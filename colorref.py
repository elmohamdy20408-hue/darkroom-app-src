# r279 colour reference run (Linux, no GUI): old engine (v1) vs new engine (v2) on the private portraits, plus the darktable default render of the same files as an independent neutral reference.
# darktable here is only a reference for "does a neutral render look the same"; matched per-slider darktable renders need binary module params and were NOT built. No Lightroom comparison.
import os, sys, json, subprocess, time
sys.path.insert(0, os.path.join(os.getcwd(), 'darkroom-src'))
import numpy as np
from PIL import Image, ImageDraw
from darkroom import lrrender, colorlab as cl
pd = sys.argv[1]; out = sys.argv[2]; os.makedirs(out, exist_ok=True)
TESTS = [('HSL orange sat -60 + blue lum -50', {'SaturationAdjustmentOrange': -60, 'LuminanceAdjustmentBlue': -50}),
 ('HSL green hue +40 sat +50', {'HueAdjustmentGreen': 40, 'SaturationAdjustmentGreen': 50}),
 ('HSL red sat +60 hue -20', {'SaturationAdjustmentRed': 60, 'HueAdjustmentRed': -20}),
 ('Temp 5200K tint +20', {'WhiteBalance': 'Custom', 'Temperature': 5200, 'Tint': 20}),
 ('Temp 7800K tint -15', {'WhiteBalance': 'Custom', 'Temperature': 7800, 'Tint': -15}),
 ('Grading shadows teal / highlights orange', {'ColorGradeShadowHue': 200, 'ColorGradeShadowSat': 35, 'ColorGradeHighlightHue': 40, 'ColorGradeHighlightSat': 30}),
 ('Grading midtone warm + balance +40 blend 70', {'ColorGradeMidtoneHue': 35, 'ColorGradeMidtoneSat': 30, 'SplitToningBalance': 40, 'ColorGradeBlending': 70}),
 ('Vibrance +60', {'Vibrance': 60}), ('Saturation +40', {'Saturation': 40}),
 ('Dehaze +50', {'Dehaze': 50}), ('Dehaze -40', {'Dehaze': -40}), ('Clarity +60 texture +40', {'Clarity2012': 60, 'Texture': 40}),
 ('Curve S + red curve', {'ToneCurvePV2012': [0, 0, 64, 48, 192, 210, 255, 255], 'ToneCurvePV2012Red': [0, 0, 128, 138, 255, 255]}),
 ('Calibration red hue +40 blue sat +40', {'RedHue': 40, 'BlueSaturation': 40}),
 ('Profile Portrait', {'CameraProfile': 'Portrait'}), ('Profile Vivid', {'CameraProfile': 'Vivid'}), ('Profile Landscape', {'CameraProfile': 'Landscape'})]
def skin(a):
    x = np.asarray(a).astype(np.float32) / 255; L, C, h = cl._lab_to_lch(cl.srgb_to_oklab(x)); m = (h > 35) & (h < 75) & (C > 0.04) & (L > 0.4) & (L < 0.9)
    return (round(float(np.degrees(np.angle(np.exp(1j * np.radians(h[m])).mean())) % 360), 2), round(float(C[m].mean()), 4)) if m.any() else (None, None)
def clip(a): return round(float((np.asarray(a) >= 254).any(-1).mean() * 100), 2)
met = {}; facts = {'darktable': None}
try:
    facts['darktable'] = subprocess.run(['darktable-cli', '--version'], capture_output=True, text=True, timeout=60).stdout.strip().splitlines()[:2]
except Exception as e: facts['darktable'] = 'missing: ' + repr(e)[:80]
for nm in ('portrait-day.jpg', 'portrait-night.jpg'):
    src = Image.open(os.path.join(pd, nm)).convert('RGB'); src.thumbnail((900, 900)); tag = nm.split('.')[0]; src.save(os.path.join(out, tag + '-src.png'))
    dt = None; dtp = os.path.join(out, tag + '-darktable-default.png')
    try:
        r = subprocess.run(['darktable-cli', os.path.join(out, tag + '-src.png'), dtp, '--core', '--configdir', '/tmp/dtc', '--library', ':memory:'], capture_output=True, text=True, timeout=240)
        facts[tag + '_darktable_rc'] = r.returncode
        if os.path.exists(dtp): dt = Image.open(dtp).convert('RGB').resize(src.size)
    except Exception as e: facts[tag + '_darktable_err'] = repr(e)[:100]
    if dt is not None:
        d = np.abs(np.asarray(dt).astype(int) - np.asarray(src).astype(int)); facts[tag + '_darktable_default_vs_source_meanabs'] = round(float(d.mean()), 2); facts[tag + '_darktable_skin_hue_C'] = skin(dt)
    W, H = src.size; cols = 4 if dt is not None else 3; rows = []
    met[tag] = {'_source_skin_hue_C': skin(src), '_source_clip_pct': clip(src)}
    for name, s in TESTS:
        t = time.time(); a = lrrender.render(src, dict(s, ColorEngine='v1')); t1 = time.time() - t; t = time.time(); b = lrrender.render(src, dict(s, ColorEngine='v2')); t2 = time.time() - t
        met[tag][name] = dict(v1_clip=clip(a), v2_clip=clip(b), v1_skin=skin(a), v2_skin=skin(b), v1_s=round(t1, 2), v2_s=round(t2, 2), v1_v2_meanabs=round(float(np.abs(np.asarray(a).astype(int) - np.asarray(b).astype(int)).mean()), 2))
        row = Image.new('RGB', (W * cols, H + 16), (20, 20, 20)); row.paste(src, (0, 16)); row.paste(a, (W, 16)); row.paste(b, (2 * W, 16))
        if dt is not None: row.paste(dt, (3 * W, 16))
        ImageDraw.Draw(row).text((4, 2), name + ' | original | old engine v1 | new engine v2' + (' | darktable default render (no edits)' if dt is not None else ''), fill=(255, 255, 255)); rows.append(row)
    for i in range(0, len(rows), 4):
        chunk = rows[i:i + 4]; g = Image.new('RGB', (chunk[0].size[0], sum(r.size[1] for r in chunk))); y = 0
        for r in chunk: g.paste(r, (0, y)); y += r.size[1]
        g.save(os.path.join(out, f'{tag}-grid-{i // 4 + 1}.jpg'), quality=88)
json.dump(dict(metrics=met, facts=facts), open(os.path.join(out, 'colorref.json'), 'w'), indent=1); print(json.dumps(facts))
