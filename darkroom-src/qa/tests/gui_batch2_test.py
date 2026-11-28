"""Batch 1 offscreen GUI test (Linux/offscreen; NOT Windows or visual-fidelity proof)."""
import os, sys, shutil
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from darkroom.gui.app import MainWindow
from darkroom import persist, exporter

app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS", n)
    else: failed += 1; print("  FAIL", n, d)

rng = np.random.default_rng(5)
h, w = 300, 400
yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
base = 0.5 + 0.12 * np.sin(xx / 15) + 0.06 * np.cos(yy / 21)
tex = rng.normal(0, 0.03, (h, w))
ctex = rng.normal(0, 0.05, (h, w, 3))
rgb = np.stack([base + tex, base * 0.95 + tex, base * 0.9 + tex], -1) + ctex
rgb[145:155, 195:205] = 0.03  # dark blemish
img = Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8))
tmp = "/tmp/gui_batch2_img.png"
for e in (".darkroom.json",):
    try: os.remove(tmp + e)
    except OSError: pass
img.save(tmp)
win = MainWindow(); win.open_image(tmp)

def _grab(wn):
    from PySide6.QtGui import QImage
    q = wn.canvas._edit.toImage().convertToFormat(QImage.Format_RGB888)
    W, H = q.width(), q.height()
    return np.frombuffer(q.constBits(), dtype=np.uint8).reshape(H, q.bytesPerLine())[:, :W * 3].reshape(H, W, 3).copy()
def arr():
    win._render()
    return _grab(win)
def setrow(field, v):
    r = win.rows[field]; r.slider.setValue(int(round(v / r.scale))); win._slider_committed(r)

b0 = arr()
tests = (("LevelsBlack", 40), ("LevelsWhite", 40), ("LevelsGamma", 60), ("Brightness", 50),
         (("ColorGradeShadowSat", 80), 0))
def pair(*a):
    for f, v in a: setrow(f, v)
# levels / brightness
for field, val in (("LevelsBlack", 40), ("LevelsWhite", 40), ("LevelsGamma", 60), ("Brightness", 50)):
    check(f"row exists {field}", field in win.rows)
    setrow(field, val); a = arr(); d = float(np.abs(a.astype(int) - b0.astype(int)).mean())
    check(f"{field} changes render (mean diff {d:.2f})", d > 0.5)
    setrow(field, 0); check(f"{field} reset to baseline", np.array_equal(arr(), b0))
# direction checks
setrow("LevelsBlack", 40); m = arr().astype(float); setrow("LevelsBlack", 0)
check("levels black point darkens", m.mean() < b0.mean())
setrow("LevelsWhite", 40); m = arr().astype(float); setrow("LevelsWhite", 0)
check("levels white point brightens", m.mean() > b0.mean())
setrow("LevelsGamma", 60); m = arr().astype(float); setrow("LevelsGamma", 0)
check("levels gamma + brightens midtones", m.mean() > b0.mean())
# color balance: hue with zero sat is a no-op, with sat it casts toward that hue
for rng_, hue, sat in (("Shadow", "ColorGradeShadowHue", "ColorGradeShadowSat"),
                       ("Midtone", "ColorGradeMidtoneHue", "ColorGradeMidtoneSat"),
                       ("Highlight", "ColorGradeHighlightHue", "ColorGradeHighlightSat")):
    setrow(hue, 0); check(f"{rng_} hue alone no-op", np.array_equal(arr(), b0))
    setrow(hue, 240); check(f"{rng_} hue 240 with sat 0 no-op", np.array_equal(arr(), b0))
    setrow(sat, 100); a = arr().astype(float)
    check(f"{rng_} blue cast raises B vs R", (a[..., 2].mean() - a[..., 0].mean()) > (b0[..., 2].mean() - b0[..., 0].mean()) + 1.0,
          f"{a[...,2].mean()-a[...,0].mean()} vs {b0[...,2].mean()-b0[...,0].mean()}")
    setrow(hue, 0); setrow(sat, 0)
    check(f"{rng_} reset baseline", np.array_equal(arr(), b0))
# shadows cast stronger in dark areas than highlights cast
setrow("ColorGradeShadowHue", 240); setrow("ColorGradeShadowSat", 100); a = arr().astype(int)
lum = b0.astype(float).mean(-1); dark = lum < np.percentile(lum, 20); light = lum > np.percentile(lum, 80)
db = (a[..., 2] - b0[..., 2]); check("shadow wheel acts more on dark pixels", db[dark].mean() > db[light].mean() + 0.2, f"{db[dark].mean()} vs {db[light].mean()}")
setrow("ColorGradeShadowHue", 0); setrow("ColorGradeShadowSat", 0)
# persistence + exact undo
setrow("LevelsGamma", 30); setrow("ColorGradeMidtoneHue", 120); setrow("ColorGradeMidtoneSat", 50); want = arr(); set1 = dict(win.effective_settings())
win2 = MainWindow(); win2.open_image(tmp); got = _grab(win2)
check("relaunch restores batch2 rows pixel-identical", np.array_equal(got, want))
win._undo_last(); check("undo steps back one batch2 edit", win.effective_settings() != set1)
# arabic
win.lang = "ar"; win._apply_lang(); app.processEvents()
from darkroom.gui.app import UI_STRINGS
for en in ("Levels black", "Levels white", "Levels gamma", "Brightness", "Shadows hue", "Shadows sat", "Midtones hue", "Midtones sat", "Highlights hue", "Highlights sat"):
    row = [r for r in win.rows.values() if (r.name.property("en_label") or "") == en][0]
    check(f"arabic label {en}", any("\u0600" <= ch <= "\u06ff" for ch in row.name.text()), row.name.text())
win.lang = "en"; win._apply_lang()
# copy / apply adjustments (clipboard inside the app; global develop settings only)
win.lang = "en"; win._apply_lang()
setrow("LevelsGamma", 30); setrow("Brightness", 20); win.hsl_panel._sliders["SaturationAdjustmentRed"].setValue(40); win.hsl_panel._sliders["GrayMixerBlue"].setValue(30)
win._hsl_changed(None); win._copy_adjustments(); clip_px = arr().copy()
check("clipboard holds HSL + B&W edit", win._adj_clip.get("SaturationAdjustmentRed") == 40 and win._adj_clip.get("GrayMixerBlue") == 30 and win._adj_clip.get("ConvertToGrayscale"), str({k: v for k, v in win._adj_clip.items() if "Red" in k or "Gray" in k}))
check("paste button enabled after copy", win.paste_adj_btn.isEnabled())
check("clipboard holds the edited rows", win._adj_clip.get("LevelsGamma") == 30 and win._adj_clip.get("Brightness") == 20, str(win._adj_clip))
img2 = Image.fromarray((np.clip(rgb[::-1].copy() * 0.8 + 0.05, 0, 1) * 255).astype(np.uint8)); tmp2 = "/tmp/gui_batch2_img2.png"; img2.save(tmp2)
for e in (".darkroom.json",):
    try: os.remove(tmp2 + e)
    except OSError: pass
win.open_image(tmp2); app.processEvents(); win._render(); basep = _grab(win).copy()
check("clipboard survives opening another photo", win._adj_clip is not None and win.paste_adj_btn.isEnabled())
win._current_preset = "x"; win._paste_adjustments(); after = _grab(win).copy()
check("apply changes the second photo", not np.array_equal(after, basep))
check("apply carries the HSL edit and panel shows it", win.base_settings.get("SaturationAdjustmentRed") == 40 and win.hsl_panel.settings().get("SaturationAdjustmentRed") == 40 and win.hsl_panel.settings().get("GrayMixerBlue") == 30 and win._current_preset is None)
check("apply set the same row values", win.base_settings.get("LevelsGamma") == 30 and win.base_settings.get("Brightness") == 20)
nh = len(win._history); win._undo_last(); check("undo after apply is exact", np.array_equal(_grab(win), basep))
check("apply made one history entry", nh >= 1 and win._history_keys[-1][0] == "hist_paste_adj")
win.lang = "ar"; win._apply_lang(); app.processEvents()
check("arabic copy/apply button text", all(any("\u0600" <= ch <= "\u06ff" for ch in b.text()) for b in (win.copy_adj_btn, win.paste_adj_btn)))
win.lang = "en"; win._apply_lang()
try: os.remove(tmp2 + ".darkroom.json")
except OSError: pass
def _open2():
    try: os.remove(tmp2 + ".darkroom.json")  # fresh baseline: no sidecar state from earlier cases
    except OSError: pass
    win.open_image(tmp2)
# stale-key regression (QA v4 fail): after Apply, panel values must be resettable to 0 / identity
def _stale_case(name, setup, reset, key):
    _open2(); win._render(); b0p = _grab(win).copy(); b0s = {k: v for k, v in win.effective_settings().items()}
    setup(); win._render(); on = _grab(win).copy()
    check(f"{name}: edit visible", not np.array_equal(on, b0p))
    win._copy_adjustments(); _open2(); win._render(); win._paste_adjustments()
    check(f"{name}: applied key present", key in win.effective_settings())
    reset(); win._render(); back = _grab(win).copy()
    check(f"{name}: reset to 0 returns effective settings to baseline", key not in win.effective_settings(), str(win.effective_settings().get(key)))
    check(f"{name}: reset to 0 returns pixels to baseline", np.array_equal(back, b0p))
    win._undo_last() if False else None
def _fresh(): _open2(); win._render()
hp = win.hsl_panel; tp = win.tc_panel
def _setup_hsl(): hp._sliders["SaturationAdjustmentRed"].setValue(40); win._hsl_changed(None)
def _reset_hsl(): hp._sliders["SaturationAdjustmentRed"].setValue(0); win._hsl_changed(None)
_stale_case("HSL", _setup_hsl, _reset_hsl, "SaturationAdjustmentRed")
def _setup_bw(): hp._sliders["GrayMixerBlue"].setValue(30); win._hsl_changed(None)
def _reset_bw(): hp._sliders["GrayMixerBlue"].setValue(0); hp._gray = False; win._hsl_changed(None)  # B&W mode is state (not a slider): leaving it is a separate switch
_stale_case("B&W", _setup_bw, _reset_bw, "GrayMixerBlue")
def _setup_tc(): tp._sliders["ParametricDarks"].setValue(40); win._tc_changed(None)
def _reset_tc(): tp._sliders["ParametricDarks"].setValue(0); win._tc_changed(None)
_stale_case("tone-curve panel", _setup_tc, _reset_tc, "ParametricDarks")
# a preset leaves the same stale-key hole closed: apply an HSL preset row, then reset the slider
_open2(); win._render(); b0p = _grab(win).copy()
win._presets = [("t", {"SaturationAdjustmentRed": 40.0})] + list(win._presets); win._apply_preset_row(0); win._render()
check("preset: HSL value applied", win.effective_settings().get("SaturationAdjustmentRed") == 40.0)
hp._sliders["SaturationAdjustmentRed"].setValue(0); win._hsl_changed(None); win._render()
check("preset: reset to 0 returns pixels to baseline", np.array_equal(_grab(win), b0p), str(win.effective_settings()))
print(f"{passed} passed, {failed} failed")
for e in (".darkroom.json",):
    try: os.remove(tmp + e)
    except OSError: pass
sys.exit(1 if failed else 0)
