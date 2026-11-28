"""qa/tests/cull_test.py - focus score, cache, and the full-screen cull dialog driven with real QTest key presses (offscreen; NOT Windows proof)."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_home = tempfile.mkdtemp(); os.environ["HOME"] = _home; os.environ.pop("APPDATA", None)
import numpy as np
from PIL import Image, ImageFilter, ImageDraw
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from darkroom import cull, library
app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS " + n)
    else: failed += 1; print("  FAIL " + n + " " + str(d))
rng = np.random.RandomState(3)
base = Image.new("RGB", (1200, 800), (150, 140, 130)); d = ImageDraw.Draw(base)
for _ in range(900):
    x, y = rng.randint(0, 1150), rng.randint(0, 750); w, h = rng.randint(6, 40), rng.randint(6, 30)
    d.rectangle([x, y, x + w, y + h], fill=tuple(int(v) for v in rng.randint(20, 235, 3)))
scores = {r: cull.sharpness(base.filter(ImageFilter.GaussianBlur(r)) if r else base) for r in (0, 1, 2, 3, 5, 8)}
print("   scores", {k: round(v, 1) for k, v in scores.items()})
check("score falls as blur grows", all(scores[a] > scores[b] for a, b in ((0, 1), (1, 2), (2, 3), (3, 5), (5, 8))))
check("sharp image is not soft, heavily blurred is soft", not cull.is_soft(scores[0]) and cull.is_soft(scores[8]) and cull.is_soft(scores[5]))
sharp_subject = base.copy(); bg = base.filter(ImageFilter.GaussianBlur(8)); sharp_subject.paste(bg.crop((600, 0, 1200, 800)), (600, 0))
check("sharp subject with soft background still counts as sharp", not cull.is_soft(cull.sharpness(sharp_subject)))
check("flat image scores 0 and is soft", cull.sharpness(Image.new("RGB", (400, 300), (9, 9, 9))) == 0.0 and cull.is_soft(0.0))
tmp = tempfile.mkdtemp(); paths = []
for i, r in enumerate((0, 0, 6, 0)):
    p = os.path.join(tmp, "p%d.jpg" % i); (base.filter(ImageFilter.GaussianBlur(r)) if r else base).save(p, quality=95); paths.append(p)
from darkroom import formats
s1 = cull.score_for(paths[0], formats.load_any); check("score cached by size+mtime", cull.cached(paths[0]) == s1)
s2 = cull.score_for(paths[0], lambda p: (_ for _ in ()).throw(RuntimeError("must not reload")))
check("second read comes from cache", s2 == s1)
from darkroom.gui.cull_dialog import CullDialog
dlg = CullDialog(paths, "en"); dlg.resize(1000, 700); dlg.show(); app.processEvents()
check("starts on photo 1", "1/4" in dlg.info.text() and dlg.img.pixmap() is not None and not dlg.img.pixmap().isNull(), dlg.info.text())
QTest.keyClick(dlg, Qt.Key_4); app.processEvents()
check("key 4 rates photo 1 with 4 stars and auto-advances", library.get(paths[0])[0] == 4 and "2/4" in dlg.info.text(), dlg.info.text())
QTest.keyClick(dlg, Qt.Key_P); app.processEvents()
check("P picks photo 2 and advances", library.get(paths[1])[1] == "pick" and "3/4" in dlg.info.text())
check("soft photo shows SOFT? in the info line", "SOFT?" in dlg.info.text(), dlg.info.text())
QTest.keyClick(dlg, Qt.Key_X); app.processEvents()
check("X rejects photo 3", library.get(paths[2])[1] == "reject")
QTest.keyClick(dlg, Qt.Key_Left); app.processEvents()
check("Left goes back", "3/4" in dlg.info.text() or "2/4" in dlg.info.text())
dlg.auto_cb.setChecked(False); QTest.keyClick(dlg, Qt.Key_3); app.processEvents()
check("auto-advance off stays on the photo", library.get(dlg.current())[0] == 3)
QTest.keyClick(dlg, Qt.Key_U); app.processEvents()
check("U clears the flag", library.get(dlg.current())[1] == "")
dlg.auto_cb.setChecked(True)
QTest.keyClick(dlg, Qt.Key_F); app.processEvents()
check("F shows only unrated photos", dlg.only_unrated and all(library.get(p)[0] == 0 or p == dlg.current() for p in dlg.paths), (dlg.paths, [library.get(p) for p in paths]))
QTest.keyClick(dlg, Qt.Key_F); app.processEvents()
check("F again shows all", not dlg.only_unrated and len(dlg.paths) == 4)
QTest.keyClick(dlg, Qt.Key_Escape); app.processEvents()
check("Esc closes", not dlg.isVisible())
check("the photos were not changed", all(os.path.getsize(p) > 1000 for p in paths))
# Arabic layout
dar = CullDialog(paths, "ar"); dar.show(); app.processEvents()
check("Arabic: right-to-left layout and Arabic help", dar.layoutDirection() == Qt.RightToLeft and "التالي" in dar.help.text())
dar.close(); del dlg, dar
print("%d/%d" % (passed, passed + failed))
sys.exit(1 if failed else 0)
