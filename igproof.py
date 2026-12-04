"""Instagram export proof (QA, not part of the app). Real MainWindow + the real ExportDialog widgets from source, one openly licensed Wikimedia Commons photo (landscape, CC BY-SA 3.0) with a real edit applied. Exports 4:5, 1:1, 9:16 (crop) and 4:5 (whole photo, white borders) through the real export path, then reads the files back: exact size, sRGB profile, no GPS, screen sharpening measurably crisper.
Usage: python igproof.py <out_dir>   env: DARKROOM_LANDSCAPE."""
import os, sys, time, json, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
import numpy as np
from PIL import Image, ImageFilter
from PySide6.QtWidgets import QApplication
from darkroom.gui import app as A
from darkroom.gui.export_dialog import ExportDialog
from darkroom import cull
log = []
def note(m):
    log.append(m); print(m, flush=True); open(os.path.join(out, 'ig-log.txt'), 'w').write('\n'.join(log))
qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS)
def pump(sec):
    end = time.time() + sec
    while time.time() < end: qa.processEvents(); time.sleep(0.02)
w = A.MainWindow(); w.resize(1500, 920); w.show(); pump(2)
plat = qa.platformName(); note('platform %s machine %s' % (plat, __import__('platform').machine()))
photo = os.environ['DARKROOM_LANDSCAPE']
try: os.remove(photo + '.darkroom.json')
except OSError: pass
w.open_image(photo); pump(3)
b = dict(w.base_settings); b['Exposure2012'] = 0.25; b['Vibrance'] = 15; w.base_settings = b
w._render(); pump(1)
exp = os.path.join(out, 'exports'); os.makedirs(exp, exist_ok=True)
met = {}; fails = []
def step(name, fn):
    try: fn(); note('ok ' + name)
    except Exception:
        note('FAIL ' + name + ' ' + traceback.format_exc()[-600:]); fails.append(name)
def go(tag, fit, mode, sharpen):
    dlg = ExportDialog(w, exp, photo)
    dlg.folder_edit.setText(exp); dlg.template.setText('ig-' + tag)
    dlg.fit.setCurrentIndex(dlg.fit.findData(fit)); dlg.fit_mode.setCurrentIndex(dlg.fit_mode.findData(mode)); dlg.sharpen.setChecked(sharpen)
    dlg.quality.setValue(92)
    if tag == 'portrait-crop':
        dlg.show(); pump(1.5); dlg.grab().save(os.path.join(out, 'i1-export-dialog-%s.png' % plat))
    plan = dlg.plan(); dlg.close()
    r = w.export_with_plan(plan, batch=False)[0]
    if 'error' in r: raise RuntimeError(r['error'])
    im = Image.open(r['path']); icc = bool(im.info.get('icc_profile')); exif = im.getexif()
    gps = bool(exif.get_ifd(0x8825)) if exif else False
    met[tag] = dict(size=list(im.size), icc=icc, gps=gps, sharp=round(cull.sharpness(im.convert('RGB')), 1), bytes=r['bytes'])
    note('%s -> %s %s icc=%s gps=%s' % (tag, r['path'], im.size, icc, gps))
    return im
def s_all():
    a = go('portrait-crop', 'ig_portrait', 'crop', False)
    c = go('square-crop', 'ig_square', 'crop', False)
    d = go('story-crop', 'ig_story', 'crop', False)
    e = go('portrait-pad', 'ig_portrait', 'pad', False)
    f = go('portrait-crop-sharp', 'ig_portrait', 'crop', True)
    for tag, want in (('portrait-crop', (1080, 1350)), ('square-crop', (1080, 1080)), ('story-crop', (1080, 1920)), ('portrait-pad', (1080, 1350)), ('portrait-crop-sharp', (1080, 1350))):
        if tuple(met[tag]['size']) != want: raise RuntimeError('%s size %s != %s' % (tag, met[tag]['size'], want))
        if not met[tag]['icc']: raise RuntimeError(tag + ' has no ICC profile')
        if met[tag]['gps']: raise RuntimeError(tag + ' carries GPS')
    if not met['portrait-crop-sharp']['sharp'] > met['portrait-crop']['sharp'] * 1.05: raise RuntimeError('screen sharpen not measurably crisper: %s vs %s' % (met['portrait-crop-sharp']['sharp'], met['portrait-crop']['sharp']))
    px = np.asarray(e.convert('RGB'))
    if not (px[2, 2] > 250).all(): raise RuntimeError('pad frame corner is not white')
    sheet = Image.new('RGB', (4 * 330, 480), (30, 30, 30)); x = 0
    for im in (a, c, d, e):
        t = im.copy(); t.thumbnail((320, 470)); sheet.paste(t, (x + 5, 5)); x += 330
    sheet.save(os.path.join(out, 'i2-exports-sheet-%s.png' % plat)); note('shot sheet')
step('ig', s_all)
json.dump(met, open(os.path.join(out, 'ig-metrics.json'), 'w'), indent=1)
note('VERDICT ' + ('FAIL ' + ','.join(fails) if fails else 'PASS')); note('done')
pump(1.5); os._exit(0)
