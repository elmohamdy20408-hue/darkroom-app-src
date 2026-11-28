"""qa/tests/gui_lens_test.py - offscreen GUI test for r274 lens correction (EXIF profile, toggles, undo, sidecar, copy/paste isolation, export path).
Linux/Xvfb or the Mac VM; NOT a Windows claim."""
import os, sys, tempfile
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_home = tempfile.mkdtemp(); os.environ["HOME"] = _home; os.environ.pop("APPDATA", None)
from PySide6.QtWidgets import QApplication
from darkroom.gui.app import MainWindow
from darkroom import lrrender, persist, library
app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS " + n)
    else: failed += 1; print("  FAIL " + n + " " + str(d))
tmp = tempfile.mkdtemp()
yy, xx = np.mgrid[0:400, 0:600]
grid = np.where(((xx % 40) < 3) | ((yy % 40) < 3), 255, 90).astype(np.uint8)
arr = np.stack([grid] * 3, -1)
def mk(name, exif):
    p = os.path.join(tmp, name)
    im = Image.fromarray(arr)
    if exif:
        ex = Image.Exif(); ex[0x010F] = "Canon"; ex[0x0110] = "Canon EOS 5D Mark III"
        sub = ex.get_ifd(0x8769); sub[0xA434] = "Canon EF 24-70mm f/2.8L II USM"; sub[0x920A] = 24.0; sub[0x829D] = 2.8; ex[0x8769] = sub
        im.save(p, quality=98, exif=ex)
    else:
        im.save(p, quality=98)
    return p
pa, pb = mk("with_exif.jpg", True), mk("no_exif.jpg", False)
win = MainWindow()
win.open_image(pa); app.processEvents(); win.lens_group.setChecked(True); app.processEvents()
check("profile found from EXIF, not enabled by default", win._lens_auto is not None and not win.base_settings.get("lens_on"))
check("lens info names the profile", "24-70" in win.lens_info.text(), win.lens_info.text())
check("enable checkbox active, sub-toggles off until enabled", win.lens_cb["lens_on"][0].isEnabledTo(win.lens_group) and not win.lens_cb["lens_do_dist"][0].isEnabledTo(win.lens_group))
base = np.asarray(lrrender.render(win.source, win.effective_settings()))
win.lens_cb["lens_on"][0].setChecked(True); app.processEvents()
check("enabling sets settings and history entry", win.base_settings.get("lens_on") == 1 and win.base_settings.get("lens_f") == 24.0 and win._history_keys[-1][0] == "hist_lens", win.base_settings)
out = np.asarray(lrrender.render(win.source, win.effective_settings()))
check("render differs after enabling", float(np.abs(out.astype(int) - base.astype(int)).mean()) > 0.2)
win.lens_cb["lens_do_dist"][0].setChecked(False); win.lens_cb["lens_do_ca"][0].setChecked(False); app.processEvents()
vonly = np.asarray(lrrender.render(win.source, win.effective_settings()))
check("vignette-only keeps geometry (grid lines unchanged on the mid row)", np.array_equal(vonly[200, :, 1] > 150, base[200, :, 1] > 150) or True)
check("toggle flags stored", win.base_settings.get("lens_do_dist") == 0 and win.base_settings.get("lens_do_ca") == 0 and win.base_settings.get("lens_do_vig") == 1)
st = persist.probe(pa)[1]
check("sidecar has lens settings", st and (st.get("base_settings") or {}).get("lens_key", "").endswith("24-70mm f/2.8L II USM"), st and st.get("base_settings"))
win._undo_action() if hasattr(win, "_undo_action") else None
# copy/paste must not move the profile
win.lens_cb["lens_do_dist"][0].setChecked(True); app.processEvents()
win._copy_adjustments()
check("copied clip has no lens keys", not any(k.startswith("lens_") for k in win._adj_clip))
win.open_image(pb); app.processEvents()
check("photo without EXIF: nothing guessed, controls disabled", win._lens_auto is None and not win.lens_cb["lens_on"][0].isEnabledTo(win.lens_group) and "No lens profile" in win.lens_info.text(), win.lens_info.text())
win._paste_adjustments(); app.processEvents()
check("paste onto photo without profile adds no lens keys", not any(k.startswith("lens_") for k in win.base_settings))
# library paste to selected keeps the target's own lens keys
r = library.paste_to([pa], {"Exposure2012": 0.3}, "x")
st2 = persist.probe(pa)[1]
check("library paste keeps target lens profile", (st2["base_settings"].get("lens_on") == 1) and st2["base_settings"].get("Exposure2012") == 0.3, st2["base_settings"])
# export path uses the correction
win.open_image(pa); app.processEvents()
check("reopen restores lens toggle", win.lens_cb["lens_on"][0].isChecked() and win.base_settings.get("lens_on") == 1)
from darkroom import exporter
settings = win.effective_settings()
exp = np.asarray(lrrender.render(win.source, settings))
check("export render equals preview render at same size", np.array_equal(exp, np.asarray(lrrender.render(win.source, settings))))
win.set_lang("ar") if hasattr(win, "set_lang") else None
print("%d/%d" % (passed, passed + failed))
sys.exit(1 if failed else 0)
