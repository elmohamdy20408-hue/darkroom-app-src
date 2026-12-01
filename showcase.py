"""Showcase capture (QA, not part of the app). Real MainWindow from source on the native platform; saves real window grabs (w.grab()) of the app's features.
Usage: python showcase.py <out_dir>   (DARKROOM_PORTRAIT_DIR = folder with portrait-day.jpg / portrait-night.jpg). Each step is independent; failures are logged, never hidden."""
import os, sys, time, json, traceback
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src'))
os.environ['DARKROOM_NO_RESTORE'] = '1'
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
import numpy as np
from PIL import Image, ImageOps, ImageEnhance
from PySide6.QtWidgets import QApplication, QScrollArea
from darkroom.gui import app as A
from darkroom import lrrender
log = []
def note(m):
    log.append(m); print(m, flush=True)
    open(os.path.join(out, 'showcase-log.txt'), 'w').write('\n'.join(log))
qa = QApplication(sys.argv); qa.setStyleSheet(A.QSS)
def pump(sec):
    end = time.time() + sec
    while time.time() < end: qa.processEvents(); time.sleep(0.02)
w = A.MainWindow(); w.resize(1500, 920); w.show(); pump(2)
note('platform %s machine %s size %s' % (qa.platformName(), __import__('platform').machine(), (w.width(), w.height())))
pd = os.environ.get('DARKROOM_PORTRAIT_DIR', '')
day = os.path.join(pd, 'portrait-day.jpg'); night = os.path.join(pd, 'portrait-night.jpg')
def shot(name):
    pump(1.5); w.grab().save(os.path.join(out, name + '.png')); note('shot ' + name)
def scroll_to(widget):
    p = widget.parentWidget()
    while p is not None and not isinstance(p, QScrollArea): p = p.parentWidget()
    if p is not None: p.ensureWidgetVisible(widget, 0, 10); pump(0.8)
def expand(g):
    try:
        if hasattr(g, 'isCheckable') and g.isCheckable(): g.setChecked(True)
    except Exception: pass
    pump(0.5)
def preset(n):
    names = [p[0] for p in w._presets]; w._apply_preset_row(names.index(n)); pump(2.5)
def step(name, fn):
    try: fn(); note('ok ' + name)
    except Exception: note('FAIL ' + name + ' ' + traceback.format_exc()[-400:])
def s_open():
    for _p in (day, night):
        try: os.remove(_p + '.darkroom.json')
        except OSError: pass
    w.open_image(day); pump(3); shot('01-open-photo')
def s_presets():
    w.grab().save(os.path.join(out, 'x-before.png'))
    preset('Pro Soft Bridal'); shot('02-preset-soft-bridal')
    preset('Pro B&W Classic'); shot('03-preset-bw-classic')
    preset('Pro Night Wedding'); shot('04-preset-night-wedding')
    preset('Caramel Classic'); shot('05-preset-caramel')
def s_split():
    preset('Pro Deep Contrast'); w.split_btn.setChecked(True); pump(2); shot('06-before-after-split'); w.split_btn.setChecked(False); pump(1)
def s_colour():
    preset('Pro Natural Portrait')
    scroll_to(w.hsl_group); shot('07-hsl-colour')
    scroll_to(w.tc_group); shot('08-tone-and-grading')
    scroll_to(w.curve_group); shot('09-curve')
def s_shadow():
    ids = None
    w.shadow_list.setCurrentRow(9); pump(1); w.shadow_sliders['opacity'].setValue(90); pump(1)
    expand(w.shadow_group); scroll_to(w.shadow_group); shot('10-shadow-overlay')
    w.shadow_list.setCurrentRow(0); w.shadow_sliders['opacity'].setValue(60); pump(1)
def clear_pending():
    for _ in range(6):
        try: w._mask_remove_component()
        except Exception: break
def s_ai():
    expand(w.mask_group); scroll_to(w.mask_group); clear_pending()
    w.mask_kind_group.buttons()[4].setChecked(True); w.mask_ai_btn.setChecked(True)
    w._local_gesture('mask_ai', (0.40, 0.45)); pump(4); w._local_gesture('mask_ai', (0.55, 0.75)); pump(3); w.mask_show_cb.setChecked(True); pump(1.5)
    scroll_to(w.mask_group); shot('13-ai-select-subject'); w.mask_show_cb.setChecked(False); pump(1)
    w.local_sliders['LocalExposure2012'].setValue(3); pump(0.5)
    w._mask_create_layer(); pump(2); scroll_to(w.mask_group); shot('12-mask-layer-created')
    w.local_sliders['LocalExposure2012'].setValue(0); clear_pending()
def s_mask():
    expand(w.mask_group); scroll_to(w.mask_group); clear_pending()
    w.mask_ai_btn.setChecked(False)
    w.mask_kind_group.buttons()[0].setChecked(True); w.mask_pick_btn.setChecked(True)
    w._local_gesture('mask_pick', (0.45, 0.07)); pump(1)
    w.mask_show_cb.setChecked(True); pump(1.5)
    shot('11-colour-mask-overlay')
    w.mask_show_cb.setChecked(False); clear_pending()
def s_library():
    variants = []
    for i, (src, mode) in enumerate([(day, 'flip'), (night, 'gray'), (day, 'warm'), (night, 'crop'), (day, 'cool')]):
        im = Image.open(src).convert('RGB'); im.thumbnail((1600, 1600))
        if mode == 'flip': im = ImageOps.mirror(im)
        elif mode == 'gray': im = ImageOps.grayscale(im).convert('RGB')
        elif mode == 'warm': im = ImageEnhance.Color(im).enhance(1.3)
        elif mode == 'crop': im = im.crop((im.width // 8, im.height // 8, im.width * 7 // 8, im.height * 7 // 8))
        else: im = ImageEnhance.Brightness(im).enhance(0.8)
        p = os.path.join(out, 'lib-%d.jpg' % i); im.save(p, quality=92); variants.append(p)
    w.open_paths([day, night] + variants); pump(4)
    w._switch_module(0); pump(2)
    try: w._lib_set_rating(5)
    except Exception: note('rating skipped')
    shot('14-library-grid')
    w._switch_module(1); pump(1); w.open_image(day); pump(2)
def s_export():
    preset('Pro Soft Bridal')
    s = w.effective_settings(); base = lrrender.render(w.source, w.base_settings if hasattr(w, 'base_settings') else s)
    a = lrrender.render(w.source, s).convert('RGB'); b = lrrender.render(w.source, dict(s, Exposure2012=0, Contrast2012=0)).convert('RGB') if False else None
    a.save(os.path.join(out, '15-export-result.jpg'), quality=95); note('export size %s' % (a.size,))
def s_arabic():
    w.lang = 'ar'; w._apply_lang(); pump(2); shot('16-arabic-interface'); w.lang = 'en'; w._apply_lang(); pump(1)
for n, f in (('open', s_open), ('presets', s_presets), ('split', s_split), ('colour', s_colour), ('shadow', s_shadow), ('ai', s_ai), ('mask', s_mask), ('library', s_library), ('export', s_export), ('arabic', s_arabic)):
    step(n, f)
note('done')
os._exit(0)
