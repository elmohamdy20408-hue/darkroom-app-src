"""Full-screen culling view (r274): one photo at a time, keyboard only. Rating and flags go through darkroom.library;
the sharpness score comes from darkroom.cull. The photo file and its edits are never touched."""
from __future__ import annotations
from pathlib import Path
from PIL import Image, ImageOps
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QCheckBox, QHBoxLayout
from .. import library, cull, formats
from .widgets import to_qpixmap

SHOW_MAX = 1800

TR = {
    "title": ("Cull", "الفرز"),
    "help": ("Left/Right or A/D: previous/next   1-5 rate   0 clear   P pick   X reject   U clear flag   F: only unrated   Esc: close",
             "يسار/يمين أو A/D: السابق/التالي   1-5 تقييم   0 مسح   P اختيار   X رفض   U مسح العلامة   F: غير المقيّمة فقط   Esc: إغلاق"),
    "auto": ("Go to the next photo after rating or flagging", "الانتقال للصورة التالية بعد التقييم أو الوضع علامة"),
    "soft": ("SOFT? focus score {:.0f}", "غير واضحة؟ درجة الحدة {:.0f}"),
    "sharp": ("focus score {:.0f}", "درجة الحدة {:.0f}"),
    "empty": ("No photos to show (filter: unrated only)", "لا توجد صور للعرض (المرشح: غير المقيّمة فقط)"),
    "load_fail": ("Cannot open this photo", "تعذر فتح هذه الصورة"),
}


def tr(k, lang):
    en, ar = TR[k]
    return ar if lang == "ar" else en


class CullDialog(QDialog):
    def __init__(self, paths, lang="en", start=0, parent=None):
        super().__init__(parent)
        self.setObjectName("cullDialog")
        self.lang = lang
        self.all_paths = list(paths)
        self.only_unrated = False
        self.paths = list(self.all_paths)
        self.i = max(0, min(start, len(self.paths) - 1)) if self.paths else 0
        self.cache = {}
        self.setWindowTitle(tr("title", lang))
        lay = QVBoxLayout(self)
        self.info = QLabel(); self.info.setObjectName("cullInfo"); self.info.setAlignment(Qt.AlignCenter)
        self.info.setStyleSheet("font-size:16px;padding:4px")
        self.img = QLabel(); self.img.setObjectName("cullImage"); self.img.setAlignment(Qt.AlignCenter)
        self.img.setMinimumSize(400, 300); self.img.setStyleSheet("background:#0b0b0b")
        self.auto_cb = QCheckBox(tr("auto", lang)); self.auto_cb.setObjectName("cullAuto"); self.auto_cb.setChecked(True)
        self.auto_cb.setFocusPolicy(Qt.NoFocus)
        self.help = QLabel(tr("help", lang)); self.help.setObjectName("hint"); self.help.setWordWrap(True)
        lay.addWidget(self.info); lay.addWidget(self.img, 1); lay.addWidget(self.auto_cb); lay.addWidget(self.help)
        if lang == "ar":
            self.setLayoutDirection(Qt.RightToLeft)
        self.setFocusPolicy(Qt.StrongFocus)
        self.refresh()

    # ---- data
    def current(self):
        return self.paths[self.i] if self.paths else None

    def _load(self, p):
        if p in self.cache:
            return self.cache[p]
        try:
            im = ImageOps.exif_transpose(formats.load_any(p)).convert("RGB")
        except Exception:
            self.cache[p] = (None, 0.0); return self.cache[p]
        sc = cull.sharpness(im)
        if max(im.size) > SHOW_MAX:
            r = SHOW_MAX / max(im.size); im = im.resize((int(im.width * r), int(im.height * r)), Image.LANCZOS)
        self.cache[p] = (im, sc)
        if len(self.cache) > 6:
            self.cache.pop(next(iter(self.cache)))
        return self.cache[p]

    def refresh(self):
        p = self.current()
        if p is None:
            self.img.setPixmap(QPixmap()); self.img.setText(tr("empty", self.lang)); self.info.setText("")
            return
        im, sc = self._load(p)
        r, fl = library.get(p)
        stars = ("\u2605" * r) if r else "\u2606"
        flag = " PICK" if fl == "pick" else " REJECT" if fl == "reject" else ""
        foc = (tr("soft", self.lang) if cull.is_soft(sc) else tr("sharp", self.lang)).format(sc) if im is not None else tr("load_fail", self.lang)
        self.info.setText(f"{self.i + 1}/{len(self.paths)}   {Path(p).name}   {stars}{flag}   {foc}")
        self.info.setStyleSheet("font-size:16px;padding:4px;color:%s" % ("#b35c00" if (im is not None and cull.is_soft(sc)) else "#202020"))
        if im is not None:
            self._pix = to_qpixmap(im); self._fit()

    def _fit(self):
        if getattr(self, "_pix", None) is not None and not self._pix.isNull():
            self.img.setPixmap(self._pix.scaled(self.img.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e); self._fit()

    def go(self, d):
        if not self.paths:
            return
        self.i = max(0, min(len(self.paths) - 1, self.i + d)); self.refresh()

    def _after(self):
        if self.auto_cb.isChecked():
            if self.only_unrated and self.paths:
                p = self.current()
                if library.get(p)[0] != 0:
                    self.paths.pop(self.i)
                    self.i = min(self.i, len(self.paths) - 1)
                self.refresh()
            else:
                if self.i < len(self.paths) - 1:
                    self.i += 1
                self.refresh()
        else:
            self.refresh()

    def toggle_unrated(self):
        cur = self.current()
        self.only_unrated = not self.only_unrated
        self.paths = [p for p in self.all_paths if (not self.only_unrated) or library.get(p)[0] == 0 or p == cur]
        self.i = self.paths.index(cur) if cur in self.paths else 0
        self.refresh()

    def keyPressEvent(self, e):
        k, p = e.key(), self.current()
        if k == Qt.Key_Escape:
            self.accept(); return
        if k in (Qt.Key_Right, Qt.Key_D, Qt.Key_Space):
            self.go(1); return
        if k in (Qt.Key_Left, Qt.Key_A):
            self.go(-1); return
        if k == Qt.Key_F:
            self.toggle_unrated(); return
        if p is None:
            return
        if Qt.Key_0 <= k <= Qt.Key_5:
            library.set_rating(p, k - Qt.Key_0); self._after(); return
        if k == Qt.Key_P:
            library.set_flag(p, "pick"); self._after(); return
        if k == Qt.Key_X:
            library.set_flag(p, "reject"); self._after(); return
        if k == Qt.Key_U:
            library.set_flag(p, ""); self._after(); return
        super().keyPressEvent(e)
