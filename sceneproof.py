"""Auto skin / auto sky mask proof (QA, not part of the app). Real MainWindow from source; two openly licensed Wikimedia Commons photos (portrait CC BY-SA 4.0, landscape CC BY-SA 3.0). Drives the real "Auto skin" / "Auto sky" buttons, a local Exposure slider and "Create mask layer", renders the saved layer and measures: change inside the mask vs outside.
Usage: python sceneproof.py <out_dir>   env: DARKROOM_PORTRAIT, DARKROOM_LANDSCAPE."""
import os, sys, time, json, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication
from darkroom.gui import app as A
from darkroom import lrrender, scenemask
log = []
def note(m):
    log.append(m); print(m, flush=True); open(os.path.join(out, 'scene-log.txt'), 'w').write('\n'.join(log))
qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS)
def pump(sec):
    end = time.time() + sec
    while time.time() < end: qa.processEvents(); time.sleep(0.02)
w = A.MainWindow(); w.resize(1500, 920); w.show(); pump(2)
plat = qa.platformName(); note('platform %s machine %s' % (plat, __import__('platform').machine()))
def shot(name):
    pump(1.5); w.grab().save(os.path.join(out, name + '.png')); note('shot ' + name)
met = {}; fails = []
def step(name, fn):
    try: fn(); note('ok ' + name)
    except Exception:
        note('FAIL ' + name + ' ' + traceback.format_exc()[-600:]); fails.append(name)
def lum(a): return (np.asarray(a, np.float32)[..., :3] / 255.0) @ np.array([.2126, .7152, .0722], np.float32)
def run(tag, path, kind, stops):
    try: os.remove(path + '.darkroom.json')
    except OSError: pass
    w.open_image(path); pump(3)
    w._titled_groups['masks'].setChecked(True); pump(1)   # the MASKS group is collapsed by default; a user expands it
    src = Image.open(path).convert('RGB'); src.thumbnail((1600, 1600))
    base = lrrender.render(w.source, w.effective_settings()).convert('RGB')
    w.local_sliders['LocalExposure2012'].setValue(int(stops * 10)); pump(0.5)
    (w.mask_auto_skin_btn if kind == 'skin' else w.mask_auto_sky_btn).click(); pump(2.5)
    from PySide6.QtWidgets import QScrollArea
    try:
        w.mask_show_cb.setChecked(True); pump(1.5)   # red overlay of the mask being built
        p = w.mask_auto_sky_btn.parent()
        while p is not None and not isinstance(p, QScrollArea): p = p.parent()
        if p is not None: p.ensureWidgetVisible(w.mask_create_btn, 0, 40)
    except Exception as e: note('overlay/scroll note: %s' % e)
    shot('s-%s-%s-preview-%s' % (tag, kind, plat))
    w.mask_show_cb.setChecked(False); pump(0.5)
    w.mask_create_btn.click(); pump(3)
    after = w._apply_local_extras(lrrender.render(w.source, w.effective_settings()).convert('RGB'), w._visible(w.local_brushes), []).convert('RGB')
    after.save(os.path.join(out, 'after-%s-%s.jpg' % (tag, plat)), quality=95)
    shot('s-%s-%s-applied-%s' % (tag, kind, plat))
    b = np.asarray(base); a = np.asarray(after)
    m = (scenemask.skin_mask if kind == 'skin' else scenemask.sky_mask)(np.asarray(base, np.float32) / 255.0)
    d = lum(a) - lum(b)
    inside = float((d * m).sum() / max(m.sum(), 1)); outm = 1 - m
    outside = float((np.abs(d) * (outm > 0.98)).sum() / max((outm > 0.98).sum(), 1))
    cover = float(m.mean() * 100)
    met[tag] = dict(kind=kind, cover_pct=round(cover, 1), inside_dluma=round(inside, 3), outside_abs_dluma=round(outside, 4))
    note('%s %s: mask covers %.1f%%, mean luma change inside %+.3f, outside |%.4f|' % (tag, kind, cover, inside, outside))
    if not (2 < cover < 70): raise RuntimeError('implausible coverage %.1f%%' % cover)
    if abs(inside) < 0.02: raise RuntimeError('layer did not change the masked area')
    if outside > 0.01: raise RuntimeError('layer leaked outside the mask')
step('skin', lambda: run('portrait', os.environ['DARKROOM_PORTRAIT'], 'skin', 0.8))
step('sky', lambda: run('landscape', os.environ['DARKROOM_LANDSCAPE'], 'sky', -0.8))
json.dump(met, open(os.path.join(out, 'scene-metrics.json'), 'w'), indent=1)
note('VERDICT ' + ('FAIL ' + ','.join(fails) if fails else 'PASS')); note('done')
pump(1.5); os._exit(0)
