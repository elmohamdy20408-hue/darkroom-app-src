"""Reel preset proof (QA, not part of the app). Real MainWindow from source on the native platform; applies the Reel Looks presets (library-reel-teal-amber, learned from the Instagram reel) through the app's own preset path, captures real window grabs and real exports, and records skin-tone and clipping metrics.
Usage: python reelproof.py <out_dir>   (DARKROOM_REEL_PHOTO = path to the test photo). Each step is independent; failures are logged, never hidden."""
import os, sys, time, json, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication
from darkroom.gui import app as A
from darkroom import lrrender, colorlab as cl
log = []
def note(m):
    log.append(m); print(m, flush=True)
    open(os.path.join(out, 'reelproof-log.txt'), 'w').write('\n'.join(log))
qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS)
def pump(sec):
    end = time.time() + sec
    while time.time() < end: qa.processEvents(); time.sleep(0.02)
w = A.MainWindow(); w.resize(1500, 920); w.show(); pump(2)
plat = qa.platformName()
note('platform %s machine %s size %s' % (plat, __import__('platform').machine(), (w.width(), w.height())))
photo = os.environ['DARKROOM_REEL_PHOTO']
def skin(a):
    x = np.asarray(a).astype(np.float32) / 255
    L, C, h = cl._lab_to_lch(cl.srgb_to_oklab(x))
    m = (h > 35) & (h < 75) & (C > 0.04) & (L > 0.4) & (L < 0.9)
    return [round(float(np.degrees(np.angle(np.exp(1j * np.radians(h[m])).mean())) % 360), 2), round(float(C[m].mean()), 4)] if m.any() else None
def clip(a): return round(float((np.asarray(a) >= 254).any(-1).mean() * 100), 2)
def shot(name):
    pump(1.5); w.grab().save(os.path.join(out, name + '.png')); note('shot ' + name)
def preset(n):
    names = [p[0] for p in w._presets]
    w._apply_preset_row(names.index(n)); pump(2.5)
met = {}
def capture(tag, pname):
    s = w.effective_settings()
    a = lrrender.render(w.source, s).convert('RGB')
    a.save(os.path.join(out, tag + '.jpg'), quality=95)
    met[tag] = dict(preset=pname, size=list(a.size), skin_hue_C=skin(a), clip_pct=clip(a),
                    mean_rgb=[round(float(x), 2) for x in np.asarray(a).reshape(-1, 3).mean(0)])
    note('export %s %s' % (tag, (a.size,)))
def step(name, fn):
    try: fn(); note('ok ' + name)
    except Exception: note('FAIL ' + name + ' ' + traceback.format_exc()[-400:])
def s_open():
    try: os.remove(photo + '.darkroom.json')
    except OSError: pass
    w.open_image(photo); pump(3); shot('r1-original-' + plat)
    a = lrrender.render(w.source, w.effective_settings()).convert('RGB')
    met['original'] = dict(preset=None, size=list(a.size), skin_hue_C=skin(a), clip_pct=clip(a),
                           mean_rgb=[round(float(x), 2) for x in np.asarray(a).reshape(-1, 3).mean(0)])
def s_full():
    preset('Teal Amber Low-key'); shot('r2-teal-amber-full-' + plat)
    capture('reel-full-' + plat, 'Teal Amber Low-key')
def s_soft():
    preset('Teal Amber Low-key Soft'); shot('r3-teal-amber-soft-' + plat)
    capture('reel-soft-' + plat, 'Teal Amber Low-key Soft')
for n, f in (('open', s_open), ('full', s_full), ('soft', s_soft)):
    step(n, f)
json.dump(met, open(os.path.join(out, 'reel-metrics.json'), 'w'), indent=1)
note('done')
os._exit(0)
