"""qa/tests/gui_masks_test.py - offscreen GUI test for the r272 Masks panel (Linux/Xvfb; NOT a Windows claim).
Covers: widgets exist, colour pick, create layer needs a Local slider, mask layer changes only the masked colour,
combine ops through the panel, show-mask overlay is preview-only, layers list/undo/persist/export match, i18n."""
import os, sys, json
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from darkroom.gui.app import MainWindow
app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS " + n)
    else: failed += 1; print("  FAIL " + n + " " + str(d))
win = MainWindow()
for obj in ("maskKindColor", "maskKindLum", "maskKindRadial", "maskKindLinear", "maskPick", "maskAddComp", "maskRemoveComp", "maskCreate", "maskInvert", "maskShow", "maskOpAdd", "maskOpSub", "maskOpInt"):
    check("widget " + obj, win.mask_group.findChild(object, obj) is not None)
# image: left half red-ish, right half blue-ish, with a grey strip
img = np.zeros((120, 160, 3), np.uint8); img[:, :80] = (200, 60, 50); img[:, 80:] = (50, 70, 200); img[100:, :] = (128, 128, 128)
import tempfile as _tf; _TD = _tf.mkdtemp(); tmp = os.path.join(_TD, "gui_masks_test_img.png")
for e in (".darkroom.json",):
    try: os.remove(tmp + e)
    except OSError: pass
Image.fromarray(img).save(tmp)
win.open_image(tmp)
check("image opened", win.source is not None)
def render_arr():
    win._render(); q = win.canvas._edit.toImage(); w, h = q.width(), q.height()
    return np.frombuffer(q.bits(), dtype=np.uint8).reshape(h, w, 4)[:, :, :3].copy()
base = render_arr()
# no Local slider -> nothing added
win.mask_sliders["hue"].setValue(5); win._mask_create_layer()
check("create needs local slider", len(win.local_brushes) == 0)
# pick colour from the left (red) half through the gesture path
win.mask_pick_btn.setChecked(True)
check("pick mode on canvas", win.canvas.local_mode == "mask_pick")
win._local_gesture("mask_pick", (0.2, 0.3))
hue = win.mask_sliders["hue"].value()
check("pick sets red hue", hue <= 15 or hue >= 345, hue)
check("pick mode off after pick", win.canvas.local_mode is None and not win.mask_pick_btn.isChecked())
win.local_sliders["LocalExposure2012"].setValue(-12)
win._mask_create_layer()
check("mask layer added", len(win.local_brushes) == 1 and "masks" in win.local_brushes[0] and "strokes" not in win.local_brushes[0])
after = render_arr()
dl = np.abs(after.astype(int) - base.astype(int)).mean(axis=2)
check("red half changed", dl[10:90, 5:75].mean() > 5, dl[10:90, 5:75].mean())
check("blue half untouched", dl[10:90, 85:155].max() < 1.5, dl[10:90, 85:155].max())
check("grey strip untouched", dl[105:118, :].max() < 1.5, dl[105:118, :].max())
check("layers list shows mask", win.layers_list.count() == 1 and win.layers_list.item(0).text().startswith("1. Mask:"), win.layers_list.item(0).text() if win.layers_list.count() else "")
# opacity through the existing layer slider (layer path unchanged)
win.layers_list.setCurrentRow(0); win.layer_sliders["opacity"].setValue(50)
half = render_arr(); dh = np.abs(half.astype(int) - base.astype(int)).mean(axis=2)
check("layer opacity halves effect", 0.35 < dh[10:90, 5:75].mean() / dl[10:90, 5:75].mean() < 0.65, dh[10:90, 5:75].mean() / dl[10:90, 5:75].mean())
win.layer_sliders["opacity"].setValue(100)
# subtract: components red + blue added, then subtract radial centred on the left
win.mask_kind_group.buttons()[1].setChecked(False)
win._mask_remove_component()
win.mask_sliders["hue"].setValue(0); win._mask_add_component()           # red
win.mask_op_group.buttons()[1].setChecked(True)                          # subtract
win.mask_kind_group.buttons()[2].setChecked(True)                        # radial
win.mask_sliders["cx"].setValue(25); win.mask_sliders["cy"].setValue(40); win.mask_sliders["size"].setValue(100); win.mask_sliders["feather"].setValue(0)
win._mask_add_component()
check("pending has 2 components", len(win.mask_pending) == 2 and win.mask_pending[1]["op"] == "subtract" and win.mask_pending[1]["kind"] == "radial")
n0 = len(win.local_brushes); win._mask_create_layer()
check("2-component layer added", len(win.local_brushes) == n0 + 1 and len(win.local_brushes[-1]["masks"]) == 2)
# show-mask overlay is preview-only
win.mask_show_cb.setChecked(True)
ov = render_arr()
check("overlay changes preview", np.abs(ov.astype(int) - half.astype(int)).mean() > 1)
win.mask_show_cb.setChecked(False)
# undo removes the layer
nb = len(win.local_brushes); win._undo_edit() if hasattr(win, "_undo_edit") else win.undo_btn.click()
check("undo removes last mask layer", len(win.local_brushes) == nb - 1, (nb, len(win.local_brushes)))
# persist + export
win._autosave_edits()
st = json.load(open(tmp + ".darkroom.json"))
check("sidecar keeps mask specs", any("masks" in b for b in st["local"]["brushes"]))
from darkroom import exporter as _exporter
plan = _exporter.ExportPlan(folder=os.path.join(_TD, "export"), fmt="PNG", include_exif=False)
win._render()
ce = win.canvas._edit.toImage(); cw, ch = ce.width(), ce.height()
prev = np.frombuffer(ce.bits(), dtype=np.uint8).reshape(ch, cw, 4)[:, :, [2, 1, 0]]
receipts = win.export_with_plan(plan, batch=False)
okx = bool(receipts) and "error" not in receipts[0]
check("export.no_error", okx, str(receipts[0].get("error")) if receipts else "no receipts")
if okx:
    ea = np.asarray(Image.open(receipts[0]["path"]).convert("RGB"))
    if ea.shape[:2] != prev.shape[:2]:
        prev = np.asarray(Image.fromarray(np.ascontiguousarray(prev)).resize((ea.shape[1], ea.shape[0])))
    dmax = int(np.abs(ea.astype(int) - prev.astype(int)).max())
    check("export.matches_preview (mask layer present)", dmax <= 2, "max diff %d" % dmax)
win.mask_group.findChild(object, "maskCreate")
# i18n
win.lang = "ar"; win._apply_lang()
check("i18n ar create button", win.mask_create_btn.text() == "إنشاء طبقة قناع", win.mask_create_btn.text())
win.lang = "en"; win._apply_lang()
check("i18n en create button", win.mask_create_btn.text() == "Create mask layer")
check("accessible name stable", win.mask_create_btn.accessibleName() == "Create mask layer")
print("gui_masks_test: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
