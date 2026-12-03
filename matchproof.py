"""Match-look proof (QA, not part of the app). Real MainWindow from source; stock target photo and two openly licensed reference photos (Wikimedia Commons: night city CC BY 2.0, concert CC0). Drives the real match flow (_match_look_from, the same call the button's file dialog makes), reviews the candidates dialog, clicks Apply, and measures how close the graded photo gets to the reference, plus clipping.
Usage: python matchproof.py <out_dir>   env: DARKROOM_LP_PHOTO (target), DARKROOM_REF_A, DARKROOM_REF_B."""
import os, sys, time, json, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication
from darkroom.gui import app as A
from darkroom import matchlook, lrrender, lookpick
from darkroom.auto_v2 import analyze
log = []
def note(m):
    log.append(m); print(m, flush=True); open(os.path.join(out, 'match-log.txt'), 'w').write('\n'.join(log))
qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS)
def pump(sec):
    end = time.time() + sec
    while time.time() < end: qa.processEvents(); time.sleep(0.02)
w = A.MainWindow(); w.resize(1500, 920); w.show(); pump(2)
plat = qa.platformName(); note('platform %s machine %s' % (plat, __import__('platform').machine()))
photo = os.environ['DARKROOM_LP_PHOTO']
def clip(a): return round(float((np.asarray(a) >= 254).any(-1).mean() * 100), 2)
def shot(name, widget=None):
    pump(1.5); (widget or w).grab().save(os.path.join(out, name + '.png')); note('shot ' + name)
met = {}; fails = []
def step(name, fn):
    try: fn(); note('ok ' + name)
    except Exception:
        note('FAIL ' + name + ' ' + traceback.format_exc()[-500:]); fails.append(name)
def s_open():
    try: os.remove(photo + '.darkroom.json')
    except OSError: pass
    w.open_image(photo); pump(3); shot('m1-target-' + plat)
def one(tag, ref_path):
    ref = Image.open(ref_path).convert('RGB')
    src = Image.open(photo).convert('RGB')
    tgt = analyze(lookpick._probe(ref))
    d0 = matchlook.distance(analyze(lookpick._probe(src)), tgt)
    w._al_thread = None
    w._match_look_from(ref_path)
    end = time.time() + 240
    while time.time() < end and getattr(w, '_al_thread', None) is not None: pump(0.5)
    r = getattr(w, '_al_last', None)
    if not r: raise RuntimeError('no match candidates for ' + tag)
    lines = ['%s candidates:' % tag] + ['  %.3f %s dist %.2f -> %.2f | %s' % (c['score'], c['name'], c['distance_before'], c['distance_after'], '; '.join(c['reasons'])) for c in r]
    note('\n'.join(lines)); open(os.path.join(out, tag + '-candidates.txt'), 'w').write('\n'.join(lines) + '\n')
    shot('m2-%s-dialog-%s' % (tag, plat), w._al_dlg)
    w._al_apply_btns[0].click(); pump(3)
    shot('m3-%s-applied-%s' % (tag, plat))
    a = lrrender.render(w.source, w.effective_settings()).convert('RGB')
    a.save(os.path.join(out, 'after-%s-%s.jpg' % (tag, plat)), quality=95)
    d1 = matchlook.distance(analyze(lookpick._probe(a)), tgt)
    c0, c1 = clip(src), clip(a)
    met[tag] = dict(d_before=round(d0, 3), d_after=round(d1, 3), clip_before=c0, clip_after=c1, cand=r[0]['name'])
    note('%s: distance %.2f -> %.2f (applied render), clip %.2f -> %.2f' % (tag, d0, d1, c0, c1))
    if d1 > d0 * 0.8: raise RuntimeError('%s: applied look did not get 20%% closer (%.2f -> %.2f)' % (tag, d0, d1))
    if c1 > c0 + 2.0: raise RuntimeError('%s: added clipping' % tag)
def s_a(): one('nightcity', os.environ['DARKROOM_REF_A'])
def s_b():
    w.open_image(photo); pump(2.5)
    one('concert', os.environ['DARKROOM_REF_B'])
for n, f in (('open', s_open), ('match-a', s_a), ('match-b', s_b)): step(n, f)
json.dump(met, open(os.path.join(out, 'match-metrics.json'), 'w'), indent=1)
note('VERDICT ' + ('FAIL ' + ','.join(fails) if fails else 'PASS')); note('done')
pump(1.5); os._exit(0)
