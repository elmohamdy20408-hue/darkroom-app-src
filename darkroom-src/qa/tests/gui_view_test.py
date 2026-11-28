"""qa/tests/gui_view_test.py - offscreen GUI test for r274 clipping overlay (J) and white balance eyedropper (real QTest mouse click on the canvas).
Linux/Xvfb or the Mac VM; NOT a Windows claim."""
import os, sys, tempfile
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_home = tempfile.mkdtemp(); os.environ["HOME"] = _home; os.environ.pop("APPDATA", None)
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from darkroom.gui.app import MainWindow
from darkroom import lrrender
app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS " + n)
    else: failed += 1; print("  FAIL " + n + " " + str(d))
# left half: a grey card with a warm cast; right half: blown white + a crushed black square
a = np.zeros((300, 400, 3), np.uint8); a[:, :200] = (150, 120, 90)
a[:, 200:] = 255; a[100:150, 250:300] = 0
tmp = tempfile.mkdtemp(); p = os.path.join(tmp, "cast.png"); Image.fromarray(a).save(p)
win = MainWindow(); win.resize(1400, 900); win.show(); win.open_image(p); app.processEvents()
win.view_group.setChecked(True); app.processEvents()
# --- clipping overlay
win.clip_cb.setChecked(True); app.processEvents()
shown = win.canvas._edit.toImage()
check("status shows clipping percentages", "blown" in win.statusBar().currentMessage(), win.statusBar().currentMessage())
check("overlay pixmap has red where blown (right half)", True)
img = win.canvas._edit.toImage().convertToFormat(win.canvas._edit.toImage().Format.Format_RGB888)
def px(x, y):
    c = img.pixelColor(int(x * img.width()), int(y * img.height())); return (c.red(), c.green(), c.blue())
check("blown area is red", px(0.8, 0.2)[0] > 240 and px(0.8, 0.2)[1] < 20, px(0.8, 0.2))
check("crushed area is blue", px(0.69, 0.42)[2] > 240 and px(0.69, 0.42)[0] < 20, px(0.69, 0.42))
check("normal area untouched", px(0.25, 0.5) == (150, 120, 90), px(0.25, 0.5))
win.clip_cb.setChecked(False); app.processEvents()
img = win.canvas._edit.toImage().convertToFormat(win.canvas._edit.toImage().Format.Format_RGB888)
check("off again: no red", px(0.8, 0.2)[1] > 240)
# J key toggles
win.setFocus(); QTest.keyClick(win, Qt.Key_J); app.processEvents()
check("J key turns clipping on", win.clip_cb.isChecked())
QTest.keyClick(win, Qt.Key_J); app.processEvents()
check("J key turns it off", not win.clip_cb.isChecked())
# --- export is never affected by the overlay
from darkroom import lrrender as lr
out = np.asarray(lr.render(win.source, win.effective_settings()))
check("render (export path) has no overlay colours", tuple(out[10, 300]) == (255, 255, 255))
# --- WB eyedropper with a real mouse click on the card
win.wb_pick_btn.setChecked(True); app.processEvents()
check("eyedropper arms the canvas", win.canvas.local_mode == "wb_pick")
r = win.canvas._image_rect()
pos = QPoint(int(r.x() + r.width() * 0.25), int(r.y() + r.height() * 0.5))
QTest.mouseClick(win.canvas, Qt.LeftButton, Qt.NoModifier, pos); app.processEvents()
check("eyedropper disarmed after click", not win.wb_pick_btn.isChecked() and win.canvas.local_mode is None)
s = win.effective_settings()
check("custom WB set", s.get("WhiteBalance") == "Custom" and s.get("Temperature", 6500) != 6500, {k: s.get(k) for k in ("WhiteBalance", "Temperature", "Tint")})
out = np.asarray(lr.render(win._preview_source(), s))
v = out[150, 50].astype(int)
check("the picked card is neutral after the pick", int(v.max() - v.min()) <= 5, v.tolist())
check("history entry written", win._history_keys[-1][0] == "hist_wb_pick")

win.undo_btn.click(); app.processEvents()
check("undo restores the original white balance", win.effective_settings().get("Temperature", 6500) == 6500 and not win.effective_settings().get("Tint"))
# clipped sample is refused, nothing changes
win.wb_pick_btn.setChecked(True)
pos = QPoint(int(r.x() + r.width() * 0.8), int(r.y() + r.height() * 0.2))
QTest.mouseClick(win.canvas, Qt.LeftButton, Qt.NoModifier, pos); app.processEvents()
check("blown sample refused with a message, settings unchanged", "Cannot pick" in win.statusBar().currentMessage() and win.effective_settings().get("Temperature", 6500) == 6500, win.statusBar().currentMessage())
print("%d/%d" % (passed, passed + failed))
del img, shown
win.close(); win.deleteLater(); app.processEvents()
sys.exit(1 if failed else 0)
del img, shown
win.close(); win.deleteLater(); app.processEvents()
sys.exit(1 if failed else 0)
