"""Best-of-bursts proof (QA, not part of the app). Real MainWindow from source. Builds a folder from two openly licensed Wikimedia Commons photos: for each, a SYNTHETIC burst of 4 frames (small shifts; one blurred, one darkened), plus a third photo as a single shot. This tests the grouping and the pick, not real bursts. Drives the real "Best of bursts" button, then "Best = Pick, others = Reject", and reads the library flags back.
Usage: python bestproof.py <out_dir>   env: DARKROOM_PORTRAIT, DARKROOM_LANDSCAPE, DARKROOM_SINGLE."""
import os, sys, time, json, random, traceback, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
from PIL import Image, ImageFilter, ImageEnhance
from PySide6.QtWidgets import QApplication, QPushButton
from darkroom.gui import app as A
from darkroom import library
log = []
def note(m):
    log.append(m); print(m, flush=True); open(os.path.join(out, 'best-log.txt'), 'w').write('\n'.join(log))
qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS)
def pump(sec):
    end = time.time() + sec
    while time.time() < end: qa.processEvents(); time.sleep(0.02)
w = A.MainWindow(); w.resize(1500, 920); w.show(); pump(2)
plat = qa.platformName(); note('platform %s machine %s' % (plat, __import__('platform').machine()))
random.seed(5)
d = tempfile.mkdtemp(prefix='bursts_'); t = 1.9e9; names = {}
def ld(p):
    im = Image.open(p).convert('RGB'); im.thumbnail((1400, 1400)); return im
for tag, env in (('a', 'DARKROOM_PORTRAIT'), ('b', 'DARKROOM_LANDSCAPE')):
    im = ld(os.environ[env]); W, H = im.size
    for k in range(4):
        dx, dy = random.randint(0, int(W * .03)), random.randint(0, int(H * .03))
        f = im.crop((dx, dy, W - int(W * .03) + dx, H - int(H * .03) + dy)).resize((W, H))
        if k == 1: f = f.filter(ImageFilter.GaussianBlur(4))
        if k == 2: f = ImageEnhance.Brightness(f).enhance(0.45)
        p = os.path.join(d, '%s_f%d.jpg' % (tag, k)); f.save(p, quality=92); os.utime(p, (t, t)); t += 1
    t += 90
sp = os.path.join(d, 'z_single.jpg'); ld(os.environ['DARKROOM_SINGLE']).save(sp, quality=92); os.utime(sp, (t, t))
for p in os.listdir(d):
    for ext in ('.darkroom.json',):
        try: os.remove(os.path.join(d, p + ext))
        except OSError: pass
met = {}; fails = []
def shot(name, widget=None):
    pump(1.5); (widget or w).grab().save(os.path.join(out, name + '.png')); note('shot ' + name)
def step(name, fn):
    try: fn(); note('ok ' + name)
    except Exception:
        note('FAIL ' + name + ' ' + traceback.format_exc()[-600:]); fails.append(name)
def s_run():
    w.open_paths([d]); pump(4)
    for b in w.findChildren(QPushButton):
        if b.text() == 'Library' and b.isVisible():
            b.click(); break
    pump(2); shot('b1-library-' + plat)
    w._best_groups = None
    w.lib_best_btn.click(); pump(6)
    g = w._best_groups
    if g is None: raise RuntimeError('button did nothing')
    sizes = sorted(len(x['paths']) for x in g)
    note('groups sizes %s' % sizes); met['group_sizes'] = sizes
    if sizes != [4, 4]: raise RuntimeError('expected two bursts of 4, got %s' % sizes)
    bests = sorted(os.path.basename(x['best']) for x in g); met['best'] = bests; note('best frames %s' % bests)
    if not all(b.split('_')[1] in ('f0.jpg', 'f3.jpg') for b in bests): raise RuntimeError('best is a blurred or dark frame: %s' % bests)
    shot('b2-dialog-' + plat, w._best_dlg)
    w._best_btn_both.click(); pump(2)
    flags = {n: library.get(os.path.join(d, n))[1] for n in sorted(os.listdir(d)) if n.endswith('.jpg')}
    met['flags'] = flags; note('flags %s' % flags)
    if flags['z_single.jpg'] != '': raise RuntimeError('single shot was flagged')
    if sum(1 for v in flags.values() if v == 'pick') != 2 or sum(1 for v in flags.values() if v == 'reject') != 6: raise RuntimeError('wrong flag counts')
    shot('b3-flagged-' + plat)
step('best', s_run)
json.dump(met, open(os.path.join(out, 'best-metrics.json'), 'w'), indent=1)
note('VERDICT ' + ('FAIL ' + ','.join(fails) if fails else 'PASS')); note('done')
pump(1.5); os._exit(0)
