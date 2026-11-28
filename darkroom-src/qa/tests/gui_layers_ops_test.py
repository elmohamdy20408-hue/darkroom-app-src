"""r258 layer ops test: rename / hide / reorder, hidden layers excluded from preview AND export, persistence (Linux/offscreen; NOT Windows or visual-fidelity proof)."""
import os, sys, shutil
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from darkroom.gui.app import MainWindow
from darkroom import exporter
app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS", n)
    else: failed += 1; print("  FAIL", n, d)
rng = np.random.default_rng(5); h, w = 240, 320
xx = np.tile(np.linspace(0.1, 0.9, w, dtype=np.float32), (h, 1)); tex = rng.normal(0, 0.03, (h, w)).astype(np.float32)
rgb = np.clip(np.stack([xx + tex, xx * .95 + tex, xx * .9 + tex], -1), 0, 1)
tmp = "/tmp/gui_layers_ops_img.png"
try: os.remove(tmp + ".darkroom.json")
except OSError: pass
Image.fromarray((rgb * 255).astype(np.uint8)).save(tmp)
win = MainWindow(); win.open_image(tmp)
def exp(tag):
    d = "/tmp/gui-layers-ops-" + tag
    shutil.rmtree(d, ignore_errors=True)
    r = win.export_with_plan(exporter.ExportPlan(folder=d, fmt="PNG", include_exif=False))
    assert "error" not in r[0], r
    return np.asarray(Image.open(r[0]["path"]).convert("RGB")).astype(int)
win._render(); base = exp("base")
win.local_brush_size.setValue(20)
win.local_sliders["LocalExposure2012"].setValue(4)
BR1 = [(x / 20.0, 0.25) for x in range(4, 17)]
BR2 = [(x / 20.0, 0.75) for x in range(4, 17)]
win._local_gesture("brush", BR1); win._local_gesture("brush", BR2)
win._local_gesture("gradient", ((0.0, 0.5), (1.0, 0.5)))
check("3 layers", win.layers_list.count() == 3)
full = exp("full")
check("edits change export", np.abs(full - base).mean() > 0.3)
# rename
win.layers_list.setCurrentRow(1)
check("name edit enabled", win.layer_name_edit.isEnabled())
win.layer_name_edit.setText("Sky pass"); win.layer_name_edit.editingFinished.emit()
check("rename stored", win.local_brushes[0].get("name") == "Sky pass", win.local_brushes[0])
check("rename shown in list", "Sky pass" in win.layers_list.item(1).text(), win.layers_list.item(1).text())
check("row selection kept after rename", win.layers_list.currentRow() == 1)
win.layer_name_edit.setText(""); win.layer_name_edit.editingFinished.emit()
check("empty name restores default label", "Sky pass" not in win.layers_list.item(1).text() and "name" not in win.local_brushes[0])
win.layer_name_edit.setText("Sky pass"); win.layer_name_edit.editingFinished.emit()
# hide brush 1
win.layer_hide_btn.click()
check("hidden flag set", win.local_brushes[0].get("hidden") is True)
check("hidden label marker", "(" in win.layers_list.item(1).text(), win.layers_list.item(1).text())
check("button now says Show", win.layer_hide_btn.text() == "Show", win.layer_hide_btn.text())
hid = exp("hid1")
top = slice(int(h * .15), int(h * .35)); bot = slice(int(h * .65), int(h * .85))
win._layer_delete(); deleted = exp("del"); win._undo_last()
check("hidden brush export == same brush deleted", np.array_equal(hid, deleted), np.abs(hid - deleted).max())
check("hidden state intact after undo of delete", win.local_brushes[0].get("hidden") is True and win.layers_list.count() == 3)
win.layers_list.setCurrentRow(1)
check("visible brush: its band still edited", np.abs(hid[bot] - base[bot]).mean() > 0.3)
win.layer_hide_btn.click()
check("unhide restores export exactly", np.array_equal(exp("unhide"), full))
# hide gradient
win.layers_list.setCurrentRow(0); win.layer_hide_btn.click()
check("gradient hidden flag", win.local_gradients[0].get("hidden") is True)
eff = win.effective_settings()
check("hidden gradient not in settings", not eff.get("GradientBasedCorrections"))
win.layer_hide_btn.click()
eff = win.effective_settings()
check("visible gradient passes without name/hidden keys", eff.get("GradientBasedCorrections") and not any(k in eff["GradientBasedCorrections"][0] for k in ("hidden", "name")))
# reorder
win.layers_list.setCurrentRow(1)
check("up enabled false at group top (gradient above)", not win.layer_up_btn.isEnabled())
check("down enabled within brushes", win.layer_down_btn.isEnabled())
first = win.local_brushes[0]; second = win.local_brushes[1]
win.layer_down_btn.click()
check("move down swaps brushes", win.local_brushes[0] is second and win.local_brushes[1] is first)
check("selection follows moved layer", win.layers_list.currentRow() == 2)
check("down disabled at group end", not win.layer_down_btn.isEnabled())
win.layer_up_btn.click()
check("move up restores order", win.local_brushes[0] is first and win.local_brushes[1] is second or win.local_brushes[0]["name"] == "Sky pass")
check("reorder keeps total edit", np.abs(exp("re") - full).max() <= 2)
# undo of a hide
win.layers_list.setCurrentRow(1); win.layer_hide_btn.click(); win._undo_last()
check("undo reverts hide", not win.local_brushes[0].get("hidden"))
# persistence
win.layer_hide_btn.click()
win2 = MainWindow(); win2.open_image(tmp)
check("hidden+name persist in sidecar", win2.local_brushes and win2.local_brushes[0].get("hidden") is True and win2.local_brushes[0].get("name") == "Sky pass",
      win2.local_brushes[:1])
check("restored list shows marker", any("Sky pass" in win2.layers_list.item(i).text() for i in range(win2.layers_list.count())))
win2.close()
# dock budget: extra controls must not make the list grow beyond cap
check("list box still <= 110", win.layers_list.height() <= 110, win.layers_list.height())
for d in ("base", "full", "hid1", "del", "unhide", "re"):
    shutil.rmtree("/tmp/gui-layers-ops-" + d, ignore_errors=True)
for e in (".darkroom.json",):
    try: os.remove(tmp + e)
    except OSError: pass
print("\nRESULT passed=%d failed=%d" % (passed, failed)); sys.exit(1 if failed else 0)
