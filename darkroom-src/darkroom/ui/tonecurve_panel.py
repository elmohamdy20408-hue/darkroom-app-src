"""tonecurve_panel.py - Tone Curve panel (stage 3), bilingual EN/AR.

Lightroom arrangement: two modes (Parametric / Point), emitting the flat crs
dict that darkroom.lrrender.render() understands. Slider ranges and neutrals
come from darkroom.contract (single source of truth).

What is INTERACTIVE vs NUMERIC:
- Parametric: four region sliders (Highlights/Lights/Darks/Shadows) and two
  split sliders (Shadow/Highlight split) - interactive sliders.
- Point curve, interactive (CurveWidget): left-click on empty space adds a
  point, left-drag moves a point, right-click removes an interior point.
  Endpoints keep x = 0 / 255 (only their y moves); interior points cannot cross
  their neighbours.
- Point curve, numeric (point table): each point's input/output 0..255 can be
  typed exactly; "Add point" / "Remove point" buttons. Both views edit the same
  point list for the selected channel (RGB / Red / Green / Blue).
- Named curve preset (Linear / Medium Contrast / Strong Contrast) loads the
  engine's named points into the RGB curve.
- Targeted-adjustment tool: STUB only (disabled button), follow-up stage.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QSlider, QSizePolicy, QSpinBox,
                               QTableWidget,
                               QTabWidget, QVBoxLayout, QWidget)

from darkroom.contract import CONTRACT, ENUM_FIELDS

PARAMETRIC = ("ParametricHighlights", "ParametricLights", "ParametricDarks", "ParametricShadows")
SPLITS = ("ParametricShadowSplit", "ParametricHighlightSplit")
CHANNELS = ("ToneCurvePV2012", "ToneCurvePV2012Red", "ToneCurvePV2012Green", "ToneCurvePV2012Blue")
IDENTITY = [[0, 0], [255, 255]]
NAMED_POINTS = {  # mirrors lrrender._NAMED_CURVES (checked by tonecurve_test)
    "Linear": IDENTITY,
    "Medium Contrast": [[0, 0], [64, 54], [128, 128], [192, 202], [255, 255]],
    "Strong Contrast": [[0, 0], [64, 40], [128, 128], [192, 216], [255, 255]],
}

# Real bilingual strings: {key: (en, ar)}
STRINGS = {
    "tone_curve": ("Tone Curve", "منحنى الدرجات"),
    "parametric": ("Parametric", "بارامتري"),
    "point": ("Point", "نقطي"),
    "ParametricHighlights": ("Highlights", "الإضاءات العالية"),
    "ParametricLights": ("Lights", "الفواتح"),
    "ParametricDarks": ("Darks", "الدواكن"),
    "ParametricShadows": ("Shadows", "الظلال"),
    "ParametricShadowSplit": ("Shadow Split", "حد الظلال"),
    "ParametricHighlightSplit": ("Highlight Split", "حد الإضاءات العالية"),
    "channel": ("Channel", "القناة"),
    "ToneCurvePV2012": ("RGB", "RGB"),
    "ToneCurvePV2012Red": ("Red", "الأحمر"),
    "ToneCurvePV2012Green": ("Green", "الأخضر"),
    "ToneCurvePV2012Blue": ("Blue", "الأزرق"),
    "curve": ("Curve", "المنحنى"),
    "Linear": ("Linear", "خطي"),
    "Medium Contrast": ("Medium Contrast", "تباين متوسط"),
    "Strong Contrast": ("Strong Contrast", "تباين قوي"),
    "input": ("Input", "الدخل"),
    "output": ("Output", "الخرج"),
    "selected": ("Selected", "المحددة"),
    "endpoints": ("Ends", "الطرفان"),
    "add_point": ("Add point", "إضافة نقطة"),
    "remove_point": ("Remove point", "حذف نقطة"),
    "targeted": ("Targeted Adjustment (coming later)", "أداة التعديل الموجه (لاحقاً)"),
}


def tr(key: str, lang: str = "en") -> str:
    en, ar = STRINGS[key]
    return ar if lang == "ar" else en


def _pairs(points):
    """Accept [[x, y], ...], the flat form [x0, y0, x1, y1, ...] and the .xmp form ["x,y", ...]."""
    pts = list(points)
    if pts and isinstance(pts[0], str):
        good = []
        for q in pts:   # a blank or malformed entry (some packs carry one) is skipped, never fatal
            try:
                xy = tuple(float(t) for t in str(q).replace(";", ",").split(",")[:2])
            except ValueError:
                continue
            if len(xy) == 2:
                good.append(xy)
        pts = good
    elif pts and not isinstance(pts[0], (list, tuple)):
        pts = [(pts[i], pts[i + 1]) for i in range(0, len(pts) - 1, 2)]
    return pts


def _clean(points) -> list[list[int]]:
    points = _pairs(points)
    pts = sorted(([int(round(x)), int(round(y))] for x, y in points), key=lambda p: p[0])
    out: list[list[int]] = []
    for x, y in pts:
        x, y = max(0, min(255, x)), max(0, min(255, y))
        if out and out[-1][0] == x:
            out[-1] = [x, y]
        else:
            out.append([x, y])
    return out


class _PanelSlider(QSlider):
    """Stage-4 polish: numeric readout label next to the slider and
    double-click resets it to the neutral 0."""

    def __init__(self, lo: int, hi: int):
        super().__init__(Qt.Horizontal)
        self.setRange(lo, hi)
        self.setValue(0)
        # Shrinking horizontally: must fit the compact right dock at a 1008 px
        # window (responsive_test); vertically Minimum so the parametric tab's
        # full slider grid is never cropped (stage-4 fix item 7).
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.setMinimumWidth(0)
        self.readout = QLabel("0")
        self.readout.setObjectName("value")
        self.readout.setMinimumWidth(26)
        self.valueChanged.connect(lambda v: self.readout.setText(f"{v:+d}" if v else "0"))

    def mouseDoubleClickEvent(self, e):  # noqa: N802 (Qt override)
        self.setValue(0)  # valueChanged -> panel _on_slide -> settingsChanged
        super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e):  # noqa: N802 (Qt override)
        # keyboard reset for a focused slider (double-click needs a fast second click that not every mouse/driver delivers): 0 or Delete -> neutral 0
        if e.key() in (Qt.Key_0, Qt.Key_Delete) and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            self.setValue(0)
            e.accept()
            return
        super().keyPressEvent(e)


def _wrap(slider: QSlider) -> QWidget:
    """Slider + its numeric readout in one row."""
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(2)
    lay.addWidget(slider, 1)
    lay.addWidget(slider.readout)
    return row


class CurveWidget(QWidget):
    """Interactive point-curve editor in 0..255 space."""

    pointsChanged = Signal(list)
    selectionChanged = Signal(int)  # index of the selected point, -1 = none
    HIT = 8  # px pick radius
    PAD = 6  # px margin so endpoint points at x=0/255 are never clipped

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        # 120 wide: fits the compact right dock at a 1008 px window
        # (responsive_test); minimum height 150 keeps 1-unit y resolution for
        # the QTest interaction tests while letting the whole panel fit the
        # right dock's 463 px viewport at 1280x720 (stage-4 addendum item 7).
        self.setMinimumSize(120, 150)
        self._pts = [list(p) for p in IDENTITY]
        self._drag: int | None = None
        self._sel = -1

    def selected(self) -> int:
        return self._sel

    def endpoints(self) -> tuple[tuple[int, int], tuple[int, int]]:
        return tuple(self._pts[0]), tuple(self._pts[-1])

    def points(self) -> list[list[int]]:
        return [list(p) for p in self._pts]

    def set_points(self, pts, emit: bool = False):
        self._pts = _clean(pts) if pts and len(pts) >= 2 else [list(p) for p in IDENTITY]
        self.update()
        if emit:
            self.pointsChanged.emit(self.points())

    # geometry: widget px <-> curve 0..255 (y up)
    def to_px(self, x: float, y: float) -> QPointF:
        w = max(self.width() - 1 - 2 * self.PAD, 1)
        h = max(self.height() - 1 - 2 * self.PAD, 1)
        return QPointF(self.PAD + x / 255.0 * w, self.PAD + (1 - y / 255.0) * h)

    def to_val(self, px: float, py: float) -> tuple[int, int]:
        w = max(self.width() - 1 - 2 * self.PAD, 1)
        h = max(self.height() - 1 - 2 * self.PAD, 1)
        x = (px - self.PAD) / w * 255.0
        y = (1 - (py - self.PAD) / h) * 255.0
        return int(round(max(0, min(255, x)))), int(round(max(0, min(255, y))))

    def _hit(self, pos) -> int | None:
        for i, (x, y) in enumerate(self._pts):
            p = self.to_px(x, y)
            if abs(p.x() - pos.x()) <= self.HIT and abs(p.y() - pos.y()) <= self.HIT:
                return i
        return None

    def mousePressEvent(self, e):
        pos = e.position()
        i = self._hit(pos)
        if e.button() == Qt.RightButton:
            if i is not None and 0 < i < len(self._pts) - 1:
                del self._pts[i]
                self._sel = -1
                self.selectionChanged.emit(-1)
                self.update()
                self.pointsChanged.emit(self.points())
            return
        if e.button() != Qt.LeftButton:
            return
        if i is None:
            x, y = self.to_val(pos.x(), pos.y())
            if any(p[0] == x for p in self._pts) or x in (0, 255):
                return
            self._pts.append([x, y])
            self._pts.sort(key=lambda p: p[0])
            i = next(k for k, p in enumerate(self._pts) if p[0] == x)
            self.pointsChanged.emit(self.points())
        self._drag = i
        if self._sel != i:
            self._sel = i
            self.selectionChanged.emit(i)
        self.update()

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        i = self._drag
        x, y = self.to_val(e.position().x(), e.position().y())
        if i == 0:
            x = 0
        elif i == len(self._pts) - 1:
            x = 255
        else:
            x = max(self._pts[i - 1][0] + 1, min(self._pts[i + 1][0] - 1, x))
        self._pts[i] = [x, y]
        self.update()
        self.pointsChanged.emit(self.points())

    def mouseReleaseEvent(self, e):
        self._drag = None

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(32, 32, 32))
        p.setPen(QPen(QColor(70, 70, 70), 1))
        for k in range(1, 4):
            p.drawLine(self.to_px(k * 255 / 4, 0), self.to_px(k * 255 / 4, 255))
            p.drawLine(self.to_px(0, k * 255 / 4), self.to_px(255, k * 255 / 4))
        p.setPen(QPen(QColor(230, 230, 230), 2))
        for a, b in zip(self._pts, self._pts[1:]):
            p.drawLine(self.to_px(*a), self.to_px(*b))
        p.setBrush(QColor(255, 255, 255))
        for i, (x, y) in enumerate(self._pts):
            p.drawEllipse(self.to_px(x, y), 4, 4)
        if 0 <= self._sel < len(self._pts):
            p.setPen(QPen(QColor(255, 200, 60), 2))
            p.setBrush(Qt.NoBrush)
            cx, cy = self.to_px(*self._pts[self._sel])
            p.drawEllipse(QPointF(cx, cy), 7, 7)
        p.end()


class ToneCurvePanel(QWidget):
    """Parametric + point tone curve; emits settingsChanged(dict of crs fields)."""

    settingsChanged = Signal(dict)

    def __init__(self, lang: str = "en", parent: QWidget | None = None):
        super().__init__(parent)
        self.lang = lang
        self._sliders: dict[str, QSlider] = {}
        self._labels: dict[str, QLabel] = {}
        self._curves: dict[str, list[list[int]]] = {ch: [list(p) for p in IDENTITY] for ch in CHANNELS}
        self._name = ENUM_FIELDS["ToneCurveName2012"][1]
        self._suspend = False

        root = QVBoxLayout(self)
        self._title = QLabel(tr("tone_curve", lang))
        root.addWidget(self._title)
        self._tabs = QTabWidget()
        root.addWidget(self._tabs)
        self._tabs.addTab(self._build_parametric(), tr("parametric", lang))
        self._tabs.addTab(self._build_point(), tr("point", lang))
        self._targeted = QPushButton(tr("targeted", lang))
        self._targeted.setEnabled(False)  # stub: follow-up stage
        self._targeted.setMinimumWidth(0)  # allow compact right dock
        root.addWidget(self._targeted)

    # -- builders ------------------------------------------------------
    def _build_parametric(self) -> QWidget:
        w = QWidget()
        grid = QGridLayout(w)
        grid.setContentsMargins(2, 2, 2, 2)
        grid.setHorizontalSpacing(4)
        for r, field in enumerate(PARAMETRIC + SPLITS):
            _t, lo, hi, neutral, _v = CONTRACT[field]
            lbl = QLabel(tr(field, self.lang))
            s = QSlider(Qt.Horizontal)
            s.setRange(int(lo), int(hi))
            s.setValue(int(neutral))
            s.valueChanged.connect(lambda _v, f=field: self._emit())
            # Numeric readout beside each parametric slider (fix item 7):
            # signed value, double-click resets to the neutral.
            readout = QLabel(f"{int(neutral):+d}" if int(neutral) else "0")
            readout.setObjectName("value")
            readout.setMinimumWidth(30)
            readout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            s.valueChanged.connect(
                lambda v, rl=readout: rl.setText(f"{v:+d}" if v else "0"))
            s.setMinimumHeight(22)
            s.setToolTip(tr(field, self.lang))
            self._sliders[field] = s
            self._labels[field] = lbl
            grid.addWidget(lbl, r, 0)
            grid.addWidget(s, r, 1)
            grid.addWidget(readout, r, 2)
        return w

    def _build_point(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QGridLayout()
        self._channel_lbl = QLabel(tr("channel", self.lang))
        self._channel = QComboBox()
        for ch in CHANNELS:
            self._channel.addItem(tr(ch, self.lang), ch)
        self._curve_lbl = QLabel(tr("curve", self.lang))
        self._named = QComboBox()
        for name in ENUM_FIELDS["ToneCurveName2012"][0]:
            self._named.addItem(tr(name, self.lang), name)
        top.addWidget(self._channel_lbl, 0, 0)
        top.addWidget(self._channel, 0, 1)
        top.addWidget(self._curve_lbl, 1, 0)
        top.addWidget(self._named, 1, 1)
        for combo in (self._channel, self._named):
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
        lay.addLayout(top)

        self.curve = CurveWidget()
        lay.addWidget(self.curve, 1)
        # Visible numeric readout: selected point (x, y) + both endpoints
        # (addendum item 8). Updated on selection, drag and point-list reload.
        self._readout = QLabel()
        self._readout.setObjectName("value")
        self._readout.setMinimumWidth(0)
        lay.addWidget(self._readout)
        self.curve.selectionChanged.connect(lambda _i: self._update_readout())

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([tr("input", self.lang), tr("output", self.lang)])
        lay.addWidget(self.table)
        btns = QHBoxLayout()
        self._add_btn = QPushButton(tr("add_point", self.lang))
        self._rm_btn = QPushButton(tr("remove_point", self.lang))
        btns.addWidget(self._add_btn)
        btns.addWidget(self._rm_btn)
        lay.addLayout(btns)

        self._channel.currentIndexChanged.connect(self._load_channel)
        self._named.currentIndexChanged.connect(self._named_changed)
        self.curve.pointsChanged.connect(self._curve_edited)
        self._add_btn.clicked.connect(self._add_point)
        self._rm_btn.clicked.connect(self._remove_point)
        self._load_channel()
        self._update_readout()
        return w

    # -- point curve plumbing --------------------------------------------
    def _update_readout(self):
        (x0, y0), (x1, y1) = self.curve.endpoints()
        sel = self.curve.selected()
        txt = f"{tr('endpoints', self.lang)}: {x0}→{y0} · 255→{y1}"
        if 0 <= sel < len(self.curve.points()):
            px, py = self.curve.points()[sel]
            txt += f"   |   {tr('selected', self.lang)}: ({px}, {py})"
        self._readout.setText(txt)

    def current_channel(self) -> str:
        return self._channel.currentData()

    def _load_channel(self, *_):
        pts = self._curves[self.current_channel()]
        self._suspend = True
        try:
            self.curve.set_points(pts)
            self._fill_table(pts)
        finally:
            self._suspend = False
        self._update_readout()

    def _fill_table(self, pts):
        self.table.setRowCount(len(pts))
        last = len(pts) - 1
        for r, (x, y) in enumerate(pts):
            for c, val in enumerate((x, y)):
                sb = QSpinBox()
                sb.setRange(0, 255)
                sb.setValue(val)
                if c == 0 and r in (0, last):
                    sb.setEnabled(False)  # endpoint inputs fixed at 0 / 255
                sb.valueChanged.connect(self._table_edited)
                self.table.setCellWidget(r, c, sb)

    def _table_points(self) -> list[list[int]]:
        return [[self.table.cellWidget(r, 0).value(), self.table.cellWidget(r, 1).value()]
                for r in range(self.table.rowCount())]

    def _store(self, pts):
        self._curves[self.current_channel()] = _clean(pts)

    def _curve_edited(self, pts):
        if self._suspend:
            return
        self._store(pts)
        self._suspend = True
        try:
            self._fill_table(self._curves[self.current_channel()])
        finally:
            self._suspend = False
        self._update_readout()
        self._emit()

    def _table_edited(self, *_):
        if self._suspend:
            return
        self._store(self._table_points())
        self._suspend = True
        try:
            self.curve.set_points(self._curves[self.current_channel()])
        finally:
            self._suspend = False
        self._emit()

    def set_point(self, row: int, x: int, y: int):
        """Numeric edit of one point (same path as typing into the table)."""
        self.table.cellWidget(row, 0).setValue(x)
        self.table.cellWidget(row, 1).setValue(y)

    def _add_point(self):
        pts = self._curves[self.current_channel()]
        gaps = [(b[0] - a[0], i) for i, (a, b) in enumerate(zip(pts, pts[1:]))]
        width, i = max(gaps)
        if width < 2:
            return
        a, b = pts[i], pts[i + 1]
        x = (a[0] + b[0]) // 2
        y = int(round(a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])))
        self._store(pts + [[x, y]])
        self._load_channel()
        self._emit()

    def _remove_point(self):
        pts = self._curves[self.current_channel()]
        if len(pts) <= 2:
            return
        row = self.table.currentRow()
        if not 0 < row < len(pts) - 1:
            row = len(pts) - 2
        self._store(pts[:row] + pts[row + 1:])
        self._load_channel()
        self._emit()

    def _named_changed(self, *_):
        self._name = self._named.currentData()
        self._curves["ToneCurvePV2012"] = [list(p) for p in NAMED_POINTS[self._name]]
        if self.current_channel() == "ToneCurvePV2012":
            self._load_channel()
        self._emit()

    # -- public API ---------------------------------------------------
    def settings(self) -> dict:
        out: dict = {}
        for field in PARAMETRIC:
            v = self._sliders[field].value()
            if v:
                out[field] = float(v)
        for field in SPLITS:
            v = self._sliders[field].value()
            if v != CONTRACT[field][3]:
                out[field] = float(v)
        if self._name != ENUM_FIELDS["ToneCurveName2012"][1]:
            out["ToneCurveName2012"] = self._name
        for ch in CHANNELS:
            if self._curves[ch] != IDENTITY:
                out[ch] = [list(p) for p in self._curves[ch]]
        return out

    def set_settings(self, values: dict):
        """Load a flat crs dict; unknown keys ignored."""
        self._suspend = True
        try:
            for field in PARAMETRIC + SPLITS:
                self._sliders[field].setValue(int(round(float(values.get(field, CONTRACT[field][3])))))
            name = values.get("ToneCurveName2012", ENUM_FIELDS["ToneCurveName2012"][1])
            idx = self._named.findData(name)
            self._named.setCurrentIndex(max(idx, 0))
            self._name = self._named.currentData()
            for ch in CHANNELS:
                pts = values.get(ch)
                if ch == "ToneCurvePV2012" and not pts:
                    pts = NAMED_POINTS[self._name]
                self._curves[ch] = _clean(pts) if pts and len(_pairs(pts)) >= 2 else [list(p) for p in IDENTITY]
            self._load_channel()
        finally:
            self._suspend = False
        self._emit()

    def set_lang(self, lang: str):
        self.lang = lang
        self._title.setText(tr("tone_curve", lang))
        self._tabs.setTabText(0, tr("parametric", lang))
        self._tabs.setTabText(1, tr("point", lang))
        for field, lbl in self._labels.items():
            lbl.setText(tr(field, lang))
        for i, ch in enumerate(CHANNELS):
            self._channel.setItemText(i, tr(ch, lang))
        for i in range(self._named.count()):
            self._named.setItemText(i, tr(self._named.itemData(i), lang))
        self._channel_lbl.setText(tr("channel", lang))
        self._curve_lbl.setText(tr("curve", lang))
        self.table.setHorizontalHeaderLabels([tr("input", lang), tr("output", lang)])
        self._add_btn.setText(tr("add_point", lang))
        self._rm_btn.setText(tr("remove_point", lang))
        self._targeted.setText(tr("targeted", lang))
        self._update_readout()

    def _emit(self):
        if not self._suspend:
            self.settingsChanged.emit(self.settings())

