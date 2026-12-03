"""Taste-learning proof (QA, not part of the app). Real MainWindow from source on a stock photo set (Wikimedia Commons, no private photos: the original plus darker/brighter copies, i.e. variants of ONE photo).
Drives the real Auto look + Apply, nudges Saturation/Temperature with the real sliders' state, lets the real autosave path record the nudge, then re-runs Auto look and compares rankings. Also drives the real "Forget my taste" button.
Usage: python tasteproof.py <out_dir>   (DARKROOM_LP_PHOTO = stock photo)."""
import os, sys, time, json, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
import numpy as np
from PIL import Image, ImageEnhance
from PySide6.QtWidgets import QApplication
from darkroom.gui import app as A
from darkroom import lookpick, taste, lrrender
from darkroom.auto_v2 import analyze
log = []
def note(m):
    log.append(m); print(m, flush=True); open(os.path.join(out, 'taste-log.txt'), 'w').write('\n'.join(log))
qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS)
def pump(sec):
    end = time.time() + sec
    while time.time() < end: qa.processEvents(); time.sleep(0.02)
w = A.MainWindow(); w.resize(1500, 920); w.show(); pump(2)
plat = qa.platformName(); note('platform %s machine %s' % (plat, __import__('platform').machine()))
taste.reset()
src = Image.open(os.environ['DARKROOM_LP_PHOTO']).convert('RGB'); src.thumbnail((1600, 1600))
setdir = os.path.join(out, 'set'); os.makedirs(setdir, exist_ok=True)
paths = []
for nm, im in (('a-original', src), ('b-darker', ImageEnhance.Brightness(src).enhance(0.8)), ('c-brighter', ImageEnhance.Brightness(src).enhance(1.05))):
    p = os.path.join(setdir, nm + '.jpg'); im.save(p, quality=95); paths.append(p)
    try: os.remove(p + '.darkroom.json')
    except OSError: pass
def shot(name, widget=None):
    pump(1.5); (widget or w).grab().save(os.path.join(out, name + '.png')); note('shot ' + name)
def run_auto():
    w._al_thread = None; w._auto_look(False)
    end = time.time() + 240
    while time.time() < end and getattr(w, '_al_thread', None) is not None: pump(0.5)
    r = getattr(w, '_al_last', None)
    if not r: raise RuntimeError('no ranking')
    return r
met = {}; fails = []
def step(name, fn):
    try: fn(); note('ok ' + name)
    except Exception:
        note('FAIL ' + name + ' ' + traceback.format_exc()[-500:]); fails.append(name)
def dump(tag, r):
    lines = ['%s ranking:' % tag] + ['  %+.3f (taste %+.3f) %s | %s' % (c['score'], c.get('taste_bias', 0), c['name'], '; '.join(c['reasons'])) for c in r]
    note('\n'.join(lines)); open(os.path.join(out, tag + '-ranking.txt'), 'w').write('\n'.join(lines) + '\n')
def s_base():
    w.open_image(paths[0]); pump(3)
    r = run_auto(); dump('before', r)
    met['before'] = [(c['name'], c['score'], c.get('taste_bias', 0)) for c in r]
    if any(abs(c.get('taste_bias', 0)) > 1e-9 for c in r): raise RuntimeError('bias present before any learning')
    shot('t1-baseline-' + plat); w._al_dlg.close()
def s_train():
    for p in paths:
        w.open_image(p); pump(2.5)
        r = run_auto()
        w._al_apply_btns[0].click(); pump(2.5)
        # real-slider-state nudge: richer colour and a touch cooler
        b = dict(w.base_settings); b['Saturation'] = float(b.get('Saturation', 0)) + 30; b['Temperature'] = float(b.get('Temperature', 5500)) - 150
        w.base_settings = b; w._sync_sliders_from(b); w._render(); pump(1.5)
        w._autosave_soon(); w._flush_autosave(); pump(1)
        note('trained on %s: events=%s' % (os.path.basename(p), taste.load().get('events')))
    prof = taste.load(); met['profile'] = prof; note('profile ' + json.dumps(prof))
    if prof['events'] < 3: raise RuntimeError('profile has %d events' % prof['events'])
    if prof['mean'][1] <= 0: raise RuntimeError('saturation preference not learned: %s' % prof['mean'])
    shot('t2-after-training-' + plat)
def s_after():
    w.open_image(paths[0]); pump(3)
    r = run_auto(); dump('after', r)
    met['after'] = [(c['name'], c['score'], c.get('taste_bias', 0)) for c in r]
    biases = [c.get('taste_bias', 0) for c in r]
    if max(abs(b) for b in biases) < 0.05: raise RuntimeError('taste bias negligible %s' % biases)
    shot('t3-ranking-after-' + plat, w._al_dlg)
    # does the bias point the learned way? compare saturation delta of the most- and least-boosted candidates among those returned
    probe = lookpick._probe(Image.open(paths[0]).convert('RGB')); bef = analyze(probe)
    ds = {c['name']: taste.vec(bef, analyze(lrrender.render(probe, c['settings'])))[1] for c in r}
    hi = max(r, key=lambda c: c.get('taste_bias', 0)); lo = min(r, key=lambda c: c.get('taste_bias', 0))
    note('highest-bias %s dSat %.3f; lowest-bias %s dSat %.3f' % (hi['name'], ds[hi['name']], lo['name'], ds[lo['name']]))
    met['direction'] = dict(hi=hi['name'], hi_dsat=ds[hi['name']], lo=lo['name'], lo_dsat=ds[lo['name']])
    if hi is not lo and ds[hi['name']] < ds[lo['name']]: raise RuntimeError('bias points away from the learned saturation preference')
    b0 = {n: s for n, s, _ in met['before']}
    note('rank before: %s' % [n for n, _, _ in met['before']]); note('rank after: %s' % [n for n, _, _ in met['after']])
    w._al_dlg.close()
def s_forget():
    w.auto_group.setChecked(True); pump(1)
    if not w.taste_btn.isEnabled(): raise RuntimeError('Forget button not enabled with the AUTO panel open')
    shot('t3b-auto-panel-' + plat)
    w.taste_btn.click(); pump(1)
    if os.path.exists(os.path.join(str(__import__('darkroom.projects', fromlist=['x']).store_dir()), 'taste.json')): raise RuntimeError('taste.json still there')
    note('note after forget: ' + w.taste_note.text())
    if 'learning' not in w.taste_note.text(): raise RuntimeError('UI still shows learned taste')
    shot('t4-forgotten-' + plat)
for n, f in (('baseline', s_base), ('train', s_train), ('after', s_after), ('forget', s_forget)): step(n, f)
json.dump(met, open(os.path.join(out, 'taste-metrics.json'), 'w'), indent=1)
note('VERDICT ' + ('FAIL ' + ','.join(fails) if fails else 'PASS')); note('done')
pump(1.5); os._exit(0)
