"""Learned skin / hair / clothes / sky mask proof (QA, not part of the app). Real MainWindow from source.

Drives the real Auto skin / Auto hair / Auto clothes / Auto sky buttons on two openly licensed Wikimedia
Commons photos, applies a local Exposure change through the created mask layer and measures the change
inside the mask vs outside it. Also proves the sky model's one-time download contract: with an empty model
folder the mask must refuse and say it needs the download, then the fetch must verify and produce a mask.

Usage: python feat4proof.py <out_dir>   env: DARKROOM_PORTRAIT, DARKROOM_LANDSCAPE
"""
import os, sys, time, json, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication
from darkroom.gui import app as A
from darkroom import lrrender, aimask, maskops
log = []
def note(m):
    log.append(m); print(m, flush=True); open(os.path.join(out, 'feat4-log.txt'), 'w').write('\n'.join(log))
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
def mask_for(kind, base):
    return maskops.build_mask(np.asarray(base, np.float32) / 255.0, [{"kind": kind, "op": "add"}])

def run(tag, path, kind, stops):
    try: os.remove(path + '.darkroom.json')
    except OSError: pass
    w.open_image(path); pump(3)
    w._titled_groups['masks'].setChecked(True); pump(1)
    base = lrrender.render(w.source, w.effective_settings()).convert('RGB')
    w.local_sliders['LocalExposure2012'].setValue(int(stops * 10)); pump(0.5)
    btn = {'skin': w.mask_auto_skin_btn, 'hair': w.mask_auto_hair_btn,
           'clothes': w.mask_auto_clothes_btn, 'sky': w.mask_auto_sky_btn}[kind]
    btn.click(); pump(3)
    w.mask_show_cb.setChecked(True); pump(1.5)
    shot('f-%s-%s-preview-%s' % (tag, kind, plat))
    w.mask_show_cb.setChecked(False); pump(0.5)
    w.mask_create_btn.click(); pump(3)
    after = w._apply_local_extras(lrrender.render(w.source, w.effective_settings()).convert('RGB'), w._visible(w.local_brushes), []).convert('RGB')
    after.save(os.path.join(out, 'after-%s-%s.jpg' % (tag, plat)), quality=95)
    shot('f-%s-%s-applied-%s' % (tag, kind, plat))
    b = np.asarray(base); a = np.asarray(after)
    m = mask_for(kind, base)
    d = lum(a) - lum(b)
    inside = float((d * m).sum() / max(m.sum(), 1)); outm = 1 - m
    outside = float((np.abs(d) * (outm > 0.98)).sum() / max((outm > 0.98).sum(), 1))
    cover = float(m.mean() * 100)
    met['%s-%s' % (tag, kind)] = dict(cover_pct=round(cover, 2), inside_dluma=round(inside, 3), outside_abs_dluma=round(outside, 4))
    note('%s %s: mask covers %.2f%%, mean luma change inside %+.3f, outside |%.4f|' % (tag, kind, cover, inside, outside))
    if not (0.05 < cover < 85): raise RuntimeError('implausible coverage %.2f%%' % cover)
    if abs(inside) < 0.02: raise RuntimeError('layer did not change the masked area')
    if outside > 0.01: raise RuntimeError('layer leaked outside the mask')

def download_contract(landscape):
    """No model on disk -> refuse with the size, never a silent weak mask. Then fetch, verify, and use it."""
    a = np.asarray(Image.open(landscape).convert('RGB').resize((640, 427)), np.float32) / 255.0
    old = os.environ.get('DARKROOM_MODEL_DIR')
    os.environ['DARKROOM_MODEL_DIR'] = os.path.join(out, 'empty-models')
    import importlib; importlib.reload(aimask)
    try:
        maskops.build_mask(a, [{"kind": "sky", "op": "add"}])
        raise RuntimeError('sky built a mask with no model on disk (silent fallback)')
    except aimask.NeedsDownload as e:
        note('sky with no model: refused as designed (%s)' % e)
    if old: os.environ['DARKROOM_MODEL_DIR'] = old
    else: os.environ.pop('DARKROOM_MODEL_DIR', None)
    importlib.reload(aimask)
    p = aimask.fetch_sky(progress=lambda d, t: None)
    note('sky model fetched and sha256-verified: %s (%d bytes)' % (p, p.stat().st_size))
    m = maskops.build_mask(a, [{"kind": "sky", "op": "add"}])
    cov = float((m > 0.5).mean())
    met['sky-fetch'] = dict(cover_pct=round(cov * 100, 2))
    note('sky after fetch: covers %.2f%%' % (cov * 100))
    if not (2 < cov * 100 < 90): raise RuntimeError('sky mask implausible after fetch: %.2f%%' % (cov * 100))

step('download-contract', lambda: download_contract(os.environ['DARKROOM_LANDSCAPE']))
step('skin', lambda: run('portrait', os.environ['DARKROOM_PORTRAIT'], 'skin', 0.8))
step('hair', lambda: run('portrait', os.environ['DARKROOM_PORTRAIT'], 'hair', 0.8))
step('clothes', lambda: run('portrait', os.environ['DARKROOM_PORTRAIT'], 'clothes', 0.8))
step('sky', lambda: run('landscape', os.environ['DARKROOM_LANDSCAPE'], 'sky', -0.8))
json.dump(met, open(os.path.join(out, 'feat4-metrics.json'), 'w'), indent=1)
note('VERDICT ' + ('FAIL ' + ','.join(fails) if fails else 'PASS')); note('done')
pump(1.5); os._exit(0)
