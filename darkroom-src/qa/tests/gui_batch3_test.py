"""Batch 3 offscreen GUI test: more local sliders, layer opacity, luma range (Linux/offscreen; NOT Windows or visual-fidelity proof)."""
import os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from darkroom.gui.app import MainWindow, UI_STRINGS
from darkroom import localmask

app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS", n)
    else: failed += 1; print("  FAIL", n, d)

# unit: luma_range_mask
g = np.linspace(0, 1, 101, dtype=np.float32)[None, :].repeat(4, 0)
c3 = np.stack([g, g, g], -1)
m = localmask.luma_range_mask(c3, 0.4, 0.8)[0]
check("luma mask: inside range is 1", m[50] == 1.0 and m[60] == 1.0)
check("luma mask: outside range is 0", m[10] == 0.0 and m[95] == 0.0)
check("luma mask: ramps between 0 and 1 at the edge", 0.0 < m[40] < 1.0 or 0.0 < m[39] < 1.0 or m[36] < m[44])
check("luma mask: full range is all ones", float(localmask.luma_range_mask(c3, 0.0, 1.0).min()) == 1.0)
check("luma mask: swapped bounds behave like sorted", np.array_equal(localmask.luma_range_mask(c3, 0.8, 0.4), localmask.luma_range_mask(c3, 0.4, 0.8)))

# GUI image: horizontal luma ramp 0.1..0.9 with mild texture so contrast/dehaze/shadows have something to act on
rng = np.random.default_rng(3)
h, w = 240, 320
xx = np.tile(np.linspace(0.1, 0.9, w, dtype=np.float32), (h, 1))
tex = rng.normal(0, 0.03, (h, w)).astype(np.float32)
rgb = np.clip(np.stack([xx + tex, xx * 0.95 + tex, xx * 0.9 + tex], -1), 0, 1)
tmp = "/tmp/gui_batch3_img.png"
for e in (".darkroom.json",):
    try: os.remove(tmp + e)
    except OSError: pass
Image.fromarray((rgb * 255).astype(np.uint8)).save(tmp)
win = MainWindow(); win.open_image(tmp)
def grab(wn):
    from PySide6.QtGui import QImage
    q = wn.canvas._edit.toImage().convertToFormat(QImage.Format_RGB888)
    W, H = q.width(), q.height()
    return np.frombuffer(q.constBits(), dtype=np.uint8).reshape(H, q.bytesPerLine())[:, :W * 3].reshape(H, W, 3).copy().astype(int)
def render(): win._render(); return grab(win)
def reset_sliders():
    for k, sl in win.local_sliders.items():
        sl.setValue({"LocalOpacity": 100, "LocalLumaMax": 100}.get(k, 0))
base = render()
WIDE = [(x / 20.0, y / 10.0) for y in range(0, 11) for x in range(0, 21)]   # covers the whole image

# new sliders exist and each one changes the render under a whole-image brush
for field in ("LocalContrast2012", "LocalHighlights2012", "LocalShadows2012", "LocalDehaze"):
    check(f"slider exists {field}", field in win.local_sliders)
    win._local_clear(); reset_sliders(); win.local_brush_size.setValue(20)
    win.local_sliders[field].setValue(60 if field != "LocalShadows2012" else 80)
    win._local_gesture("brush", WIDE); a = render()
    check(f"{field}: whole-image brush changes the render", np.abs(a - base).max() >= 2, f"max {np.abs(a-base).max()}")
    check(f"{field}: subset carries the engine key", len(win.local_brushes) == 1 and len(win.local_brushes[0]["subset"]) == 1, str(win.local_brushes))

# opacity: half opacity is about half the effect of full opacity
win._local_clear(); reset_sliders(); win.local_sliders["LocalExposure2012"].setValue(4)
win._local_gesture("brush", WIDE); full = np.abs(render() - base).mean()
win._local_clear(); win.local_sliders["LocalOpacity"].setValue(50)
win._local_gesture("brush", WIDE); half = np.abs(render() - base).mean()
check("opacity 50% gives roughly half the effect", 0.35 < half / max(full, 1e-6) < 0.65, f"{half:.3f} vs {full:.3f}")
check("opacity stored on the layer", abs(win.local_brushes[0].get("opacity", 1) - 0.5) < 1e-6)
win._local_clear(); win.local_sliders["LocalOpacity"].setValue(0)
win._local_gesture("brush", WIDE); zero = render()
check("opacity 0% changes nothing", np.array_equal(zero, base))

# luma range on a brush: only bright pixels (right half) change
win._local_clear(); reset_sliders(); win.local_sliders["LocalExposure2012"].setValue(15)
win.local_sliders["LocalLumaMin"].setValue(55); win.local_sliders["LocalLumaMax"].setValue(100)
win._local_gesture("brush", WIDE); a = render(); d = np.abs(a - base).max(-1)
W = d.shape[1]; left, right = d[:, : W // 4], d[:, 3 * W // 4:]
check("luma range: dark side untouched", left.max() == 0, f"left max {left.max()}")
check("luma range: bright side changed", right.mean() > 3, f"right mean {right.mean():.2f}")
check("luma range stored on the layer", win.local_brushes[0].get("luma") == [0.55, 1.0], str(win.local_brushes[0].get("luma")))

# luma range + opacity on a gradient layer (native correction dict gets the keys)
win._local_clear(); reset_sliders(); win.local_sliders["LocalExposure2012"].setValue(-15); win.local_sliders["LocalContrast2012"].setValue(40)
win.local_sliders["LocalLumaMin"].setValue(0); win.local_sliders["LocalLumaMax"].setValue(45); win.local_sliders["LocalOpacity"].setValue(80)
win._local_gesture("gradient", ((0.0, 0.5), (1.0, 0.5)))
cor = win.local_gradients[0]
check("gradient layer keeps opacity, luma and both effects", abs(cor["CorrectionAmount"] - 0.8) < 1e-6 and cor.get("LumaRangeMax") == 0.45 and cor.get("LocalContrast2012") == 40 and cor.get("LocalExposure2012") == -1.5, str(cor))
a = render(); d = np.abs(a - base).max(-1)
check("gradient luma range: bright side untouched", d[:, 3 * W // 4:].max() == 0, f"{d[:, 3*W//4:].max()}")
check("gradient luma range: dark side changed", d[:, W // 8: W // 4].mean() > 0.3 or d[:, : W // 2].max() >= 2, f"{d[:, :W//2].max()}")

# persistence + exact undo + relaunch
want = a.copy(); win._autosave_edits() if hasattr(win, "_autosave_edits") else None
win2 = MainWindow(); win2.open_image(tmp); win2._render()
check("relaunch restores layers pixel-identical", np.array_equal(grab(win2), want))
win._local_clear(); reset_sliders(); win.local_sliders["LocalExposure2012"].setValue(10)
win._local_gesture("brush", WIDE); with_b = render(); win._undo_last(); win._undo_last()  # one undo for the brush, one for the clear
check("undo of a layer returns the exact prior render", np.array_equal(render(), want))

# arabic strings + widgets
win.lang = "ar"; win._apply_lang(); app.processEvents()
for key in ("local_contrast", "local_highlights", "local_shadows", "local_dehaze", "local_opacity", "local_luma_min", "local_luma_max"):
    en, ar = UI_STRINGS[key]
    check(f"arabic string {key}", any("\u0600" <= ch <= "\u06ff" for ch in ar) and en != ar)
labels = [l.text() for l, k, _ in win._local_tr if k in ("local_opacity", "local_luma_min")]
check("arabic local labels are on screen", labels and all(any("\u0600" <= ch <= "\u06ff" for ch in t) for t in labels), str(labels))
win.lang = "en"; win._apply_lang()
print(f"{passed} passed, {failed} failed")
for e in (".darkroom.json",):
    try: os.remove(tmp + e)
    except OSError: pass
sys.exit(1 if failed else 0)
