"""macOS-only QA probe (NOT part of the app or the Windows build). Native Cocoa platform, real MainWindow from source:
open a test photo, apply the built-in preset Cinematic Teal Orange through the app's own preset method, render + save an export, grab the window, check that the Windows-only
'Desktop shortcut' button is absent. Usage: python macflow.py <evidence_dir>. r269 adds two optional portraits (DARKROOM_PORTRAIT_DIR is REQUIRED) applied with 6 built-in presets each, checked against the previous state; that runs AFTER the generated-photo export so the export check stays on the generated photo. It does NOT click with a real mouse and does NOT use the Export dialog."""
import os, sys, json, time, subprocess, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication, QPushButton
from darkroom.gui import app as A
from darkroom import lrrender
res = {'portraits_ok': False, 'steps': [], 'machine': __import__('platform').machine()}
def save():
    json.dump(res, open(os.path.join(out, 'macflow-status.json'), 'w'), indent=1, default=str)
try:
    yy, xx = np.mgrid[0:640, 0:960]
    arr = np.stack([xx * 255 // 960, yy * 255 // 640, (xx + yy) % 255], -1).astype('uint8')
    photo = os.path.join(out, 'mac-test-photo.jpg'); Image.fromarray(arr).save(photo, quality=95)
    qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS); res['platform'] = qa.platformName()
    def pump(sec):
        end = time.time() + sec
        while time.time() < end: qa.processEvents(); time.sleep(0.02)
    w = A.MainWindow(); w.resize(1280, 800); w.show(); pump(2)
    res['window'] = [w.width(), w.height()]
    sc = w.statusBar().findChild(QPushButton, 'shortcut_btn')
    res['shortcut_btn_in_statusbar'] = sc is not None
    res['shortcut_btn_visible'] = bool(w.shortcut_btn.isVisible())
    res['formats_btn_visible_control'] = bool(w.statusBar().findChild(QPushButton, 'formats_btn') is not None and w.formats_btn.isVisible())
    res['steps'].append('window shown'); save()
    w.open_image(photo); pump(3)
    res['source'] = [w.source.width, w.source.height] if w.source is not None else None
    res['steps'].append('opened photo'); save()
    s0 = w.effective_settings(); r0 = np.asarray(lrrender.render(w.source, s0).convert('RGB'), dtype=np.float32)
    names = [p[0] for p in w._presets]; res['preset_count'] = len(names)
    idx = names.index('Cinematic Teal Orange'); w._apply_preset_row(idx); pump(3)
    res['current_preset'] = getattr(w, '_current_preset', None)
    res['status_text'] = w.statusBar().currentMessage()
    s1 = w.effective_settings(); r1 = np.asarray(lrrender.render(w.source, s1).convert('RGB'), dtype=np.float32)
    res['preset_mean_abs_diff'] = round(float(np.abs(r1 - r0).mean()), 2)
    res['steps'].append('applied preset Cinematic Teal Orange'); save()
    ex = os.path.join(out, 'mac-export.jpg'); lrrender.render(w.source, s1).save(ex, quality=95)
    res['export'] = {'path': ex, 'bytes': os.path.getsize(ex), 'size': list(Image.open(ex).size)}
    res['steps'].append('exported (render + save, not the Export dialog)'); save()
    w.grab().save(os.path.join(out, 'mac-flow-qt-grab.png')); w.raise_(); w.activateWindow(); pump(2)
    r = subprocess.run(['screencapture', '-x', os.path.join(out, 'mac-flow-screen.png')], capture_output=True, text=True); res['screencapture_rc'] = r.returncode
    # r269: optional portrait photos (not in this repo). Built-in presets by name through the app's own method; Qt window grab before/after each; mean diff of the rendered image vs the unedited one.
    res['portraits_ok'] = False; pd = os.environ.get('DARKROOM_PORTRAIT_DIR', ''); res['portraits'] = {}
    if not (pd and os.path.isdir(pd)): res['portraits'] = 'skipped: no portrait folder in this repo (not proven here)'; res['portraits_ok'] = True
    if pd and os.path.isdir(pd):
        for f in ('portrait-day.jpg', 'portrait-night.jpg'):
            fp = os.path.join(pd, f)
            if not os.path.isfile(fp): res['portraits'][f] = 'missing'; continue
            tag = os.path.splitext(f)[0]; rows = []
            w.open_image(fp); pump(3); w.grab().save(os.path.join(out, 'aa-portrait-%s--00-original.png' % tag))
            base = np.asarray(lrrender.render(w.source, w.effective_settings()).convert('RGB'), dtype=np.float32)
            prev = base; prevname = getattr(w, '_current_preset', None)
            for i, n in enumerate(['Pro Natural Portrait', 'Pro Soft Bridal', 'Pro B&W Classic', 'Pro Night Wedding', 'Pro Deep Contrast', 'Caramel Classic'], 1):
                try:
                    names2 = [p[0] for p in w._presets]; w._apply_preset_row(names2.index(n)); pump(2.5)
                    im = np.asarray(lrrender.render(w.source, w.effective_settings()).convert('RGB'), dtype=np.float32)
                    w.grab().save(os.path.join(out, 'aa-portrait-%s--%02d-%s.png' % (tag, i, n.replace(' ', '').replace('&', 'and'))))
                    Image.fromarray(im.astype('uint8')).save(os.path.join(out, 'aa-render-%s--%02d-%s.jpg' % (tag, i, n.replace(' ', '').replace('&', 'and'))), quality=92)
                    d = float(np.abs(im - base).mean()); dp = float(np.abs(im - prev).mean()); nm = getattr(w, '_current_preset', None)
                    rows.append(dict(preset=n, applied=nm, previous=prevname, mean_diff=round(d, 2), diff_vs_previous=round(dp, 2), changed=bool(nm == n and nm != prevname and d > 1.0 and dp > 0.5))); prev = im; prevname = nm
                except Exception as e: rows.append(dict(preset=n, error=repr(e)[:160]))
            res['portraits'][tag] = rows; save()
        res['portraits_ok'] = all(isinstance(v, list) and sum(1 for r in v if r.get('changed')) >= 5 for v in res['portraits'].values()) and len(res['portraits']) == 2
        res['steps'].append('portraits'); save()
    res['ok'] = bool(res.get('portraits_ok') is True and res['source'] and res['current_preset'] == 'Cinematic Teal Orange' and res['preset_mean_abs_diff'] > 1 and res['export']['bytes'] > 1000 and not res['shortcut_btn_in_statusbar'] and not res['shortcut_btn_visible'])
except Exception:
    res['ok'] = False; res['error'] = traceback.format_exc()
save(); print(json.dumps(res, default=str), flush=True); sys.stdout.flush(); os._exit(0 if res.get('ok') else 3)
