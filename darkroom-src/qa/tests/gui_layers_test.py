"""B5 Layers list test: select/edit opacity+luma/delete existing local edits (Linux/offscreen; NOT Windows or visual-fidelity proof)."""
import os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from darkroom.gui.app import MainWindow
app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS", n)
    else: failed += 1; print("  FAIL", n, d)
rng = np.random.default_rng(3); h, w = 240, 320
xx = np.tile(np.linspace(0.1, 0.9, w, dtype=np.float32), (h, 1)); tex = rng.normal(0, 0.03, (h, w)).astype(np.float32)
rgb = np.clip(np.stack([xx + tex, xx * .95 + tex, xx * .9 + tex], -1), 0, 1)
tmp = "/tmp/gui_layers_img.png"
for e in (".darkroom.json",):
    try: os.remove(tmp + e)
    except OSError: pass
Image.fromarray((rgb * 255).astype(np.uint8)).save(tmp)
win = MainWindow(); win.open_image(tmp)
def grab():
    from PySide6.QtGui import QImage
    q = win.canvas._edit.toImage().convertToFormat(QImage.Format_RGB888); W, H = q.width(), q.height()
    return np.frombuffer(q.constBits(), dtype=np.uint8).reshape(H, q.bytesPerLine())[:, :W*3].reshape(H, W, 3).copy().astype(int)
def render(): win._render(); return grab()
base = render()
WIDE = [(x / 20.0, y / 10.0) for y in range(0, 11) for x in range(0, 21)]
win.local_brush_size.setValue(20)
win.local_sliders["LocalExposure2012"].setValue(4)
win._local_gesture("brush", WIDE)
win._local_gesture("gradient", ((0.0, 0.5), (1.0, 0.5)))
win._local_gesture("spot", (0.5, 0.5))
full = np.abs(render() - base).mean()
check("layers list shows 3 entries", win.layers_list.count() == 3, win.layers_list.count())
check("empty selection: sliders disabled", not win.layer_sliders["opacity"].isEnabled())
win.layers_list.setCurrentRow(1)
check("brush selected: sliders enabled, show 100/0/100", win.layer_sliders["opacity"].isEnabled() and
      [s.value() for s in win.layer_sliders.values()] == [100, 0, 100])
win.layer_sliders["opacity"].setValue(0)
check("brush opacity edit stored on the brush", win.local_brushes[0].get("opacity") == 0.0, win.local_brushes[0])
a0 = render()
win.layers_list.setCurrentRow(0)
win.layer_sliders["opacity"].setValue(0)
check("gradient opacity edit stored as CorrectionAmount", win.local_gradients[0]["CorrectionAmount"] == 0.0)
a1 = render()
check("opacity edits reduce the effect vs. full", np.abs(a1 - base).mean() < full * 0.5, (np.abs(a1 - base).mean(), full))
win.layer_sliders["opacity"].setValue(100)
win.layer_sliders["luma_min"].setValue(60)
check("gradient luma range stored", abs(win.local_gradients[0].get("LumaRangeMin", 0) - 0.6) < 1e-6, win.local_gradients[0])
win.layers_list.setCurrentRow(2)
check("spot selected: sliders disabled", not win.layer_sliders["opacity"].isEnabled())
win.layers_list.setCurrentRow(1)
check("reselect brush: slider shows its stored opacity 0", win.layer_sliders["opacity"].value() == 0)
# undo restores the previous values (history holds old dicts)
win.layer_sliders["opacity"].setValue(50)
check("brush opacity now 0.5", win.local_brushes[0].get("opacity") == 0.5)
win._undo_last()
check("undo restores brush opacity 0", win.local_brushes[0].get("opacity") == 0.0, win.local_brushes[0])
# delete
win.layers_list.setCurrentRow(2); win._layer_delete()
check("delete spot layer", len(win.local_spots) == 0 and win.layers_list.count() == 2, win.layers_list.count())
win.layers_list.setCurrentRow(1); win._layer_delete()
check("delete brush layer; list rebuilt", len(win.local_brushes) == 0 and win.layers_list.count() == 1)
win._local_clear(); render()
check("clear empties the list", win.layers_list.count() == 0)
check("empty list box stays small (<= 48 px)", win.layers_list.height() <= 48, win.layers_list.height())
win._local_gesture("gradient", ((0.0, 0.5), (1.0, 0.5))); win._local_gesture("spot", (0.5, 0.5)); render()
check("list box grows with entries but stays <= 110", 40 < win.layers_list.height() <= 110, win.layers_list.height())
print("\nRESULT passed=%d failed=%d" % (passed, failed)); sys.exit(1 if failed else 0)
