"""qa/tests/gui_library_test.py - offscreen GUI test for r274 library ratings / flags / filter and applying copied adjustments to selected photos.
Linux/Xvfb or the Mac VM; NOT a Windows claim."""
import os, sys, json, tempfile
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_home = tempfile.mkdtemp(); os.environ["HOME"] = _home; os.environ.pop("APPDATA", None)   # isolated ratings store
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from darkroom.gui.app import MainWindow
from darkroom import library, persist
app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS " + n)
    else: failed += 1; print("  FAIL " + n + " " + str(d))
tmp = tempfile.mkdtemp(); paths = []
for i, col in enumerate(((200, 60, 60), (60, 200, 60), (60, 60, 200), (120, 120, 120))):
    p = os.path.join(tmp, "p%d.png" % i); Image.fromarray(np.full((120, 160, 3), col, np.uint8)).save(p); paths.append(p)
win = MainWindow()
win.open_paths(paths); app.processEvents()
check("4 tiles in library and filmstrip", win.library_grid.count() == 4 and win.filmstrip.count() == 4, (win.library_grid.count(), win.filmstrip.count()))
check("tile text has no marker before rating", all("\u2605" not in win.library_grid.item(j).text() for j in range(4)))
# rating via the combo on a selection of two tiles
win.library_grid.item(1).setSelected(True); win.library_grid.item(2).setSelected(True)
win.lib_rating_combo.setCurrentIndex(4); win.lib_rating_combo.activated.emit(4)
check("rating 4 stored for both", library.get(paths[1])[0] == 4 and library.get(paths[2])[0] == 4, (library.get(paths[1]), library.get(paths[2])))
check("tile text shows stars", "\u2605\u2605\u2605\u2605" in win.library_grid.item(1).text() and "\u2605\u2605\u2605\u2605" in win.filmstrip.item(2).text())
win.library_grid.clearSelection(); win.library_grid.item(3).setSelected(True)
win.lib_reject_btn.click()
check("reject stored", library.get(paths[3])[1] == "reject" and "REJECT" in win.library_grid.item(3).text())
win.library_grid.clearSelection(); win.library_grid.item(1).setSelected(True); win.lib_pick_btn.click()
check("pick stored", library.get(paths[1])[1] == "pick")
# filters
def visible(lst): return [j for j in range(lst.count()) if not lst.item(j).isHidden()]
def setf(key):
    i = win.lib_filter_combo.findData(key); win.lib_filter_combo.setCurrentIndex(i); app.processEvents()
setf("pick"); check("filter picks -> only photo 1", visible(win.library_grid) == [1] and visible(win.filmstrip) == [1], visible(win.library_grid))
setf("not_reject"); check("filter not rejected hides photo 3", visible(win.library_grid) == [0, 1, 2], visible(win.library_grid))
setf("reject"); check("filter rejected -> photo 3", visible(win.library_grid) == [3])
setf("r4"); check("filter 4 stars or more -> photos 1,2", visible(win.library_grid) == [1, 2])
setf("unrated"); check("filter unrated -> photos 0,3", visible(win.library_grid) == [0, 3])
setf("all"); check("filter all -> 4 visible", visible(win.library_grid) == [0, 1, 2, 3])
# persists across a new window (same store)
w2 = MainWindow(); check("ratings reload from the store", library.get(paths[2]) == (4, "") and library.get(paths[1]) == (4, "pick"))
# plain-key shortcuts only on the library widget
win.library_grid.clearSelection(); win.library_grid.item(0).setSelected(True)
win._lib_set_rating(2); check("set_rating(2) on tile 0", library.get(paths[0])[0] == 2)
win._lib_set_rating(0); check("rating 0 clears", library.get(paths[0])[0] == 0)
# copy adjustments from the open photo, apply to selected others (not opened)
win.open_image(paths[0]); app.processEvents()
win.base_settings = dict(win.base_settings, Contrast2012=25, Vibrance=18); win._sync_sliders_from(win.base_settings); win._autosave_edits()
win._copy_adjustments()
check("clip has the set values", win._adj_clip.get("Contrast2012") == 25 and win._adj_clip.get("Vibrance") == 18)
# photo 2 has its own crop and a pre-existing sidecar that must keep its crop
persist.save(paths[2], {"Exposure2012": 0.4}, {"CropTop": 0.1, "CropLeft": 0.1, "CropBottom": 0.9, "CropRight": 0.9})
open(persist.sidecar_path(paths[3]), "w").write("{not json")     # corrupt sidecar must be skipped, not overwritten
win.library_grid.clearSelection()
for j in (1, 2, 3): win.library_grid.item(j).setSelected(True)
r = win._lib_paste_selected()
check("2 done, 1 skipped (corrupt)", len(r["done"]) == 2 and len(r["skipped"]) == 1 and r["skipped"][0][0] == paths[3], r)
s2 = persist.load(paths[2])
check("photo 2 got the settings", s2["base_settings"].get("Contrast2012") == 25 and "Exposure2012" not in s2["base_settings"], s2["base_settings"])
check("photo 2 kept its crop", s2["crop_settings"].get("CropTop") == 0.1, s2["crop_settings"])
check("photo 2 history entry added", len(s2["history"]) == 1 and s2["history"][0]["key"] == "hist_paste_adj", s2["history"])
check("photo 3 corrupt sidecar untouched", open(persist.sidecar_path(paths[3])).read() == "{not json")
check("photo 1 (no sidecar before) now has one", persist.load(paths[1])["base_settings"].get("Vibrance") == 18)
check("original image files unchanged", all(Image.open(p).size == (160, 120) for p in paths))
# open photo 1 and confirm the pasted edits are really what loads
win.open_image(paths[1]); app.processEvents()
check("opening photo 1 loads the pasted edits", win.base_settings.get("Contrast2012") == 25, win.base_settings.get("Contrast2012"))
# i18n
win.lang = "ar"; win._apply_lang(); check("ar pick button", win.lib_pick_btn.text() == "مختارة", win.lib_pick_btn.text())
win.lang = "en"; win._apply_lang(); check("en pick button", win.lib_pick_btn.text() == "Pick")
check("filter combo keeps 10 entries", win.lib_filter_combo.count() == len(library.FILTERS))
print("gui_library_test: %d passed, %d failed" % (passed, failed)); sys.exit(1 if failed else 0)
