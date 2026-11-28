"""qa/tests/gui_ai_test.py - offscreen GUI test for r272 "AI select" (local MobileSAM via onnxruntime). Linux/Xvfb; NOT a Windows claim.
Needs onnxruntime and darkroom/models/*.onnx (skips with a clear message if absent)."""
import os, sys, json
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from darkroom import aiselect, maskops
ok, why = aiselect.availability()
if not ok:
    print("SKIP gui_ai_test: " + why); sys.exit(0)
from PySide6.QtWidgets import QApplication
from darkroom.gui.app import MainWindow
app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS " + n)
    else: failed += 1; print("  FAIL " + n + " " + str(d))
# colour chart: grey ramp, 8 solid patches, gradient below (same layout as the Windows flow chart)
W, H = 960, 540
img = np.zeros((H, W, 3), np.uint8)
img[:120] = np.linspace(0, 255, W, dtype=np.uint8)[None, :, None]
cols = [(230, 28, 28), (232, 130, 28), (232, 230, 28), (28, 204, 51), (28, 204, 204), (28, 51, 232), (153, 28, 179), (110, 110, 110)]
for i, c in enumerate(cols): img[120:260, i * 120:(i + 1) * 120] = c
gx = np.linspace(0, 1, W)[None, :, None]; gy = np.linspace(0, 1, H - 260)[:, None, None]
img[260:] = (np.array([40, 80, 230]) * (1 - gx) * (1 - gy) + np.array([220, 70, 50]) * gx * (1 - gy) + np.array([30, 190, 210]) * (1 - gx) * gy + np.array([50, 180, 50]) * gx * gy).astype(np.uint8)
import tempfile as _tf; _TD = _tf.mkdtemp(); tmp = os.path.join(_TD, "gui_ai_test_img.png")
try: os.remove(tmp + ".darkroom.json")
except OSError: pass
Image.fromarray(img).save(tmp)
win = MainWindow()
check("AI kind button exists", win.mask_group.findChild(object, "maskKindAi") is not None)
check("AI click button exists", win.mask_group.findChild(object, "maskAiClick") is not None)
win.open_image(tmp)
def render_arr():
    win._render(); q = win.canvas._edit.toImage(); w, h = q.width(), q.height()
    return np.frombuffer(q.bits(), dtype=np.uint8).reshape(h, w, 4)[:, :, :3].copy(), w, h
base, pw, ph = render_arr()
def pr(a, fx0, fx1, fy0=0.25, fy1=0.45):   # region of the preview by fractions
    return a[int(ph * fy0):int(ph * fy1), int(pw * fx0):int(pw * fx1)]
win.mask_kind_group.buttons()[4].setChecked(True)
check("AI kind selected", win.mask_kind == "ai" and win.mask_stack.currentIndex() == 4)
win.mask_ai_btn.setChecked(True)
check("canvas in mask_ai mode", win.canvas.local_mode == "mask_ai")
check("no component before click", win._mask_specs_for_view() == [] and win._mask_current_spec() is None)
win._mask_add_component(); check("Add component without click adds nothing", len(win.mask_pending) == 0)
win._local_gesture("mask_ai", (0.06, 0.35))   # red patch
check("click adds one pending ai component", len(win.mask_pending) == 1 and win.mask_pending[0]["kind"] == "ai" and win.mask_pending[0]["op"] == "add", win.mask_pending[:1])
check("pending list text", win.mask_pending_list.count() == 1 and "AI select" in win.mask_pending_list.item(0).text(), win.mask_pending_list.item(0).text() if win.mask_pending_list.count() else "")
m = maskops.build_mask(np.zeros((ph, pw, 3), np.float32), win.mask_pending)
yy = slice(int(ph * 0.25), int(ph * 0.45))
inside = float(m[yy, int(pw * 0.01):int(pw * 0.115)].mean()); outside = float(m[yy, int(pw * 0.14):].max())
check("mask covers the red patch", inside > 0.95, inside)
check("mask does not leak to other patches", outside < 0.05, outside)
check("create needs a local slider", (win._mask_create_layer() or True) and len(win.local_brushes) == 0)
win.local_sliders["LocalExposure2012"].setValue(-12)
win._mask_create_layer()
check("ai layer added", len(win.local_brushes) == 1 and win.local_brushes[0]["masks"][0]["kind"] == "ai" and win.local_brushes[0]["name"] == "Mask: AI select", win.local_brushes[-1].get("name"))
after, _, _ = render_arr()
d = np.abs(after.astype(int) - base.astype(int)).mean(axis=2)
dd = d[yy]
check("red patch changed", dd[:, int(pw * 0.01):int(pw * 0.115)].mean() > 5, dd[:, int(pw * 0.01):int(pw * 0.115)].mean())
check("other patches untouched", dd[:, int(pw * 0.14):].max() < 1.5, dd[:, int(pw * 0.14):].max())
check("gradient below untouched", d[int(ph * 0.55):].max() < 1.5, d[int(ph * 0.55):].max())
# subtract: a second click on the same patch with Subtract gives an empty mask
win.mask_op_group.buttons()[1].setChecked(True)
win._local_gesture("mask_ai", (0.06, 0.35)); win._local_gesture("mask_ai", (0.06, 0.35))
specs = win._mask_specs_for_view()
m2 = maskops.build_mask(np.zeros((ph, pw, 3), np.float32), [dict(specs[0], op="add"), dict(specs[1], op="subtract")])
check("add + subtract of the same click leaves only a 1px soft edge", float(m2.mean()) < 0.001 and float(m2.max()) <= 0.26, (float(m2.mean()), float(m2.max())))
check("two pending components", len(win.mask_pending) == 2 and win.mask_pending[1]["op"] == "subtract")
win._mask_remove_component(); win._mask_remove_component()
# show-mask overlay is preview-only
win.mask_op_group.buttons()[0].setChecked(True)
win._local_gesture("mask_ai", (0.31, 0.35)); win.mask_show_cb.setChecked(True)
ov, _, _ = render_arr(); do = np.abs(ov.astype(int) - after.astype(int)).mean(axis=2)
check("overlay marks the yellow patch", do[yy, int(pw * 0.26):int(pw * 0.36)].mean() > 20, do[yy, int(pw * 0.26):int(pw * 0.36)].mean())
win.mask_show_cb.setChecked(False)
win._mask_remove_component()
# undo + persist + export
nb = len(win.local_brushes); win._undo_edit() if hasattr(win, "_undo_edit") else win.undo_btn.click()
check("undo removes the ai layer", len(win.local_brushes) == nb - 1, (nb, len(win.local_brushes)))
win._mask_ai_at(0.06, 0.35); win._mask_create_layer(); win._autosave_edits()
st = json.load(open(tmp + ".darkroom.json"))
bs = [b for b in st["local"]["brushes"] if "masks" in b]
check("sidecar keeps the ai spec", len(bs) == 1 and bs[0]["masks"][0]["kind"] == "ai" and len(bs[0]["masks"][0]["lr"]) > 100)
check("sidecar size sane", len(json.dumps(st)) < 400000, len(json.dumps(st)))
from darkroom import exporter as _exporter
plan = _exporter.ExportPlan(folder=os.path.join(_TD, "export"), fmt="PNG", include_exif=False)
cur, _, _ = render_arr()
receipts = win.export_with_plan(plan, batch=False)
okx = bool(receipts) and "error" not in receipts[0]
check("export.no_error", okx, str(receipts[0].get("error")) if receipts else "no receipts")
if okx:
    ea = np.asarray(Image.open(receipts[0]["path"]).convert("RGB"))
    prev = cur
    if ea.shape[:2] != prev.shape[:2]:
        prev = np.asarray(Image.fromarray(np.ascontiguousarray(prev)).resize((ea.shape[1], ea.shape[0])))
    base_full = img
    de = np.abs(ea.astype(int) - base_full.astype(int)).mean(axis=2)
    ry = slice(int(ea.shape[0] * 0.25), int(ea.shape[0] * 0.45))
    check("export: red patch changed at full size", de[ry, int(ea.shape[1] * 0.01):int(ea.shape[1] * 0.115)].mean() > 5, de[ry, :100].mean())
    check("export: other patches untouched", de[ry, int(ea.shape[1] * 0.14):].max() < 2.5, de[ry, int(ea.shape[1] * 0.14):].max())
# i18n
win.lang = "ar"; win._apply_lang()
check("i18n ar AI kind", win.mask_stack.parent() is not None and any(b.text() == "تحديد ذكي" for b in win.mask_kind_group.buttons()), [b.text() for b in win.mask_kind_group.buttons()])
win.lang = "en"; win._apply_lang()
check("i18n en AI kind", any(b.text() == "AI select" for b in win.mask_kind_group.buttons()))
check("accessible names stable", win.mask_ai_btn.accessibleName() == "AI select click" and [b.accessibleName() for b in win.mask_kind_group.buttons()][4] == "Mask kind ai")
print("gui_ai_test: %d passed, %d failed" % (passed, failed)); sys.exit(1 if failed else 0)
