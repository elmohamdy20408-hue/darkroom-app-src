"""Auto-look proof (QA, not part of the app). Real MainWindow from source on the native platform; drives the real "Auto look for this photo" and "Invent a look for this photo" buttons on a stock wedding photo (Wikimedia Commons, no private photos), captures the ranked dialog and window grabs, exports real renders, and records clipping and skin metrics.
Usage: python lookpickproof.py <out_dir>   (DARKROOM_LP_PHOTO = path to the test photo). Each step is independent; failures are logged, never hidden."""
import os, sys, time, json, traceback, glob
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
    open(os.path.join(out, 'lookpick-log.txt'), 'w').write('\n'.join(log))
qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS)
def pump(sec):
    end = time.time() + sec
    while time.time() < end: qa.processEvents(); time.sleep(0.02)
w = A.MainWindow(); w.resize(1500, 920); w.show(); pump(2)
plat = qa.platformName()
note('platform %s machine %s size %s' % (plat, __import__('platform').machine(), (w.width(), w.height())))
photo = os.environ['DARKROOM_LP_PHOTO']
def skin(a):
    x = np.asarray(a).astype(np.float32) / 255
    L, C, h = cl._lab_to_lch(cl.srgb_to_oklab(x))
    m = (h > 35) & (h < 75) & (C > 0.04) & (L > 0.4) & (L < 0.9)
    return [round(float(np.degrees(np.angle(np.exp(1j * np.radians(h[m])).mean())) % 360), 2), round(float(C[m].mean()), 4)] if m.any() else None
def clip(a): return round(float((np.asarray(a) >= 254).any(-1).mean() * 100), 2)
def shot(name, widget=None):
    pump(1.5); (widget or w).grab().save(os.path.join(out, name + '.png')); note('shot ' + name)
met = {}
def capture(tag, pname):
    s = w.effective_settings()
    a = lrrender.render(w.source, s).convert('RGB')
    a.save(os.path.join(out, tag + '.jpg'), quality=95)
    met[tag] = dict(preset=pname, size=list(a.size), skin_hue_C=skin(a), clip_pct=clip(a),
                    mean_rgb=[round(float(x), 2) for x in np.asarray(a).reshape(-1, 3).mean(0)])
    note('export %s %s' % (tag, (a.size,)))
def wait_al(timeout=240):
    end = time.time() + timeout
    while time.time() < end:
        pump(0.5)
        if getattr(w, '_al_thread', None) is None:
            return True
    return False
def dump_ranked(tag):
    rows = getattr(w, '_al_last', [])
    lines = ['%s ranked (photo: %s):' % (tag, os.path.basename(photo))]
    for c in rows:
        lines.append('  %+.3f  %s  |  %s' % (c['score'], c['name'], '; '.join(c['reasons'])))
    note('\n'.join(lines))
    open(os.path.join(out, tag + '-ranked.txt'), 'w').write('\n'.join(lines) + '\n')
fails = []
def step(name, fn):
    try: fn(); note('ok ' + name)
    except Exception:
        note('FAIL ' + name + ' ' + traceback.format_exc()[-400:]); fails.append(name)
def s_open():
    try: os.remove(photo + '.darkroom.json')
    except OSError: pass
    w.open_image(photo); pump(3); shot('lp1-original-' + plat)
    a = lrrender.render(w.source, w.effective_settings()).convert('RGB')
    met['original'] = dict(preset=None, size=list(a.size), skin_hue_C=skin(a), clip_pct=clip(a),
                           mean_rgb=[round(float(x), 2) for x in np.asarray(a).reshape(-1, 3).mean(0)])
def s_pick():
    w._al_thread = None
    w._auto_look(False)
    if not wait_al(): raise RuntimeError('pick thread timeout')
    if not getattr(w, '_al_last', None): raise RuntimeError('no ranked presets')
    dump_ranked('pick')
    shot('lp2-pick-dialog-' + plat, w._al_dlg)
    w._al_apply_btns[0].click(); pump(2.5)
    w._al_dlg = None
    shot('lp3-applied-pick-' + plat)
    capture('after-pick-' + plat, w._al_last[0]['name'])
def s_invent():
    w._al_thread = None
    w._auto_look(True)
    if not wait_al(): raise RuntimeError('invent thread timeout')
    if not getattr(w, '_al_last', None): raise RuntimeError('no invented looks')
    dump_ranked('invent')
    shot('lp4-invent-dialog-' + plat, w._al_dlg)
    w._al_apply_btns[0].click(); pump(2.5)
    w._al_dlg = None
    shot('lp5-applied-invent-' + plat)
    capture('after-invent-' + plat, w._al_last[0]['name'])
    from darkroom import projects
    libs = glob.glob(str(projects.store_dir() / 'presets_user' / 'library-user-invented-*.json'))
    note('invented libraries saved: %d' % len(libs))
    if not libs: raise RuntimeError('invented look was not saved as a preset')
def s_verdict():
    o = met['original']['clip_pct']
    for tag in ('after-pick-' + plat, 'after-invent-' + plat):
        m = met[tag]
        note('verdict-check %s clip %.2f (original %.2f) skin %s' % (tag, m['clip_pct'], o, m['skin_hue_C']))
        if m['clip_pct'] > o + 2.0: raise RuntimeError('%s added clipping: %.2f > %.2f' % (tag, m['clip_pct'], o))
for n, f in (('open', s_open), ('pick', s_pick), ('invent', s_invent), ('verdict', s_verdict)):
    step(n, f)
json.dump(met, open(os.path.join(out, 'lookpick-metrics.json'), 'w'), indent=1)
note('VERDICT ' + ('FAIL ' + ','.join(fails) if fails else 'PASS'))
note('done')
# Windows PySide6 can segfault in process teardown with live dialogs/threads; close and settle first.
try:
    d = getattr(w, '_al_dlg', None)
    if d is not None: d.close()
except Exception: pass
pump(1.5)
os._exit(0)
