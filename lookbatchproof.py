"""Batch auto-look proof (QA, not part of the app). Real MainWindow from source; drives the real "Auto look for these photos" button on a SET built from one stock photo (Wikimedia Commons, no private photos): the original, a darker copy, a brighter copy and a left crop. The set is variants of ONE photo, not four independent shoots. Checks: set look chosen, sidecars written for the non-open photos, an already-edited photo left alone, no added clipping.
Usage: python lookbatchproof.py <out_dir>   (DARKROOM_LP_PHOTO = path to the test photo)."""
import os, sys, time, json, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
import numpy as np
from PIL import Image, ImageEnhance
from PySide6.QtWidgets import QApplication
from darkroom.gui import app as A
from darkroom import lrrender, persist
log = []
def note(m):
    log.append(m); print(m, flush=True); open(os.path.join(out, 'lookbatch-log.txt'), 'w').write('\n'.join(log))
qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS)
def pump(sec):
    end = time.time() + sec
    while time.time() < end: qa.processEvents(); time.sleep(0.02)
w = A.MainWindow(); w.resize(1500, 920); w.show(); pump(2)
plat = qa.platformName(); note('platform %s machine %s' % (plat, __import__('platform').machine()))
src = Image.open(os.environ['DARKROOM_LP_PHOTO']).convert('RGB'); src.thumbnail((1600, 1600))
setdir = os.path.join(out, 'set'); os.makedirs(setdir, exist_ok=True)
paths = []
for nm, im in (('a-original', src), ('b-darker', ImageEnhance.Brightness(src).enhance(0.62)),
               ('c-brighter', ImageEnhance.Brightness(src).enhance(1.08)),
               ('d-crop', src.crop((0, 0, int(src.width * .62), src.height)))):
    p = os.path.join(setdir, nm + '.jpg'); im.save(p, quality=95); paths.append(p)
    try: os.remove(p + '.darkroom.json')
    except OSError: pass
def clip(a): return round(float((np.asarray(a) >= 254).any(-1).mean() * 100), 2)
met = {}; fails = []
def shot(name, widget=None):
    pump(1.5); (widget or w).grab().save(os.path.join(out, name + '.png')); note('shot ' + name)
def step(name, fn):
    try: fn(); note('ok ' + name)
    except Exception:
        note('FAIL ' + name + ' ' + traceback.format_exc()[-500:]); fails.append(name)
def s_open():
    for p in paths: w.open_image(p); pump(1.5)
    w.open_image(paths[0]); pump(2)
    note('filmstrip count %d' % w.filmstrip.count())
    if w.filmstrip.count() < 4: raise RuntimeError('filmstrip did not hold the set')
    shot('lb1-set-open-' + plat)
def s_batch():
    # one photo already edited by the user must be left alone
    persist.save(paths[3], {'Exposure2012': 0.1}, None, [], 'user edit', None)
    for j in range(w.filmstrip.count()): w.filmstrip.item(j).setSelected(True)
    w._ab_thread = None
    w._auto_look_batch()
    end = time.time() + 300
    while time.time() < end and getattr(w, '_ab_thread', None) is not None: pump(0.5)
    note('status: ' + w.statusBar().currentMessage())
    res = getattr(w, '_ab_last', None)
    if not res or not res['picks']: raise RuntimeError('no batch result')
    lines = ['set look: %s  coherence %.2f  distinct %d' % (res['set_look'], res['coherence'], res['distinct_looks'])]
    for p in res['picks']:
        lines.append('  %s -> %s (%.2f) own %s (%.2f) kept_set=%s' % (os.path.basename(p['key']), p['name'], p['score'], p['own_name'], p['own_score'], p['kept_set_look']))
    note('\n'.join(lines)); open(os.path.join(out, 'lookbatch-result.txt'), 'w').write('\n'.join(lines) + '\n')
    met['result'] = dict(set_look=res['set_look'], coherence=res['coherence'], distinct=res['distinct_looks'])
    shot('lb2-batch-dialog-' + plat, w._ab_dlg)
    w._ab_apply_btn.click(); pump(3)
    shot('lb3-applied-' + plat)
    sc = [os.path.exists(p + '.darkroom.json') for p in paths]
    note('sidecars %s' % sc)
    met['sidecars'] = sc
    if not (sc[1] and sc[2]): raise RuntimeError('non-open photos got no sidecar')
    st = persist.load(paths[3])
    if (st or {}).get('preset') != 'user edit': raise RuntimeError('already-edited photo was overwritten')
    if res['distinct_looks'] > 2: raise RuntimeError('set not coherent: %d distinct looks' % res['distinct_looks'])
def s_clip():
    for p in paths[:3]:
        st = persist.load(p)
        im = Image.open(p).convert('RGB'); o = clip(im)
        a = lrrender.render(im, (st or {}).get('base_settings') or {}).convert('RGB'); c = clip(a)
        a.save(os.path.join(out, 'after-' + os.path.basename(p)), quality=95)
        note('clip %s original %.2f after %.2f' % (os.path.basename(p), o, c))
        if c > o + 2.0: raise RuntimeError('added clipping on ' + p)
for n, f in (('open', s_open), ('batch', s_batch), ('clip', s_clip)): step(n, f)
json.dump(met, open(os.path.join(out, 'lookbatch-metrics.json'), 'w'), indent=1)
note('VERDICT ' + ('FAIL ' + ','.join(fails) if fails else 'PASS')); note('done')
try:
    d = getattr(w, '_ab_dlg', None)
    if d is not None: d.close()
except Exception: pass
pump(1.5); os._exit(0)
