"""hsl_panel.py - HSL / Color Mixer / B&W panel (stage 2), bilingual AR/EN.

Lightroom-like arrangement: three mode tabs (HSL / Color / B&W), 8 color bands
x Hue / Saturation / Luminance sliders (B&W tab: GrayMixer sliders), real
bilingual strings (English + Arabic), no machine translation at runtime.
Emits `settingsChanged` with the flat crs field dict understood by
darkroom.lrrender.render(). Targeted-adjustment tool is a stub (follow-up).
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QSlider,
                               QTabWidget, QVBoxLayout, QWidget)

from darkroom.ui.tonecurve_panel import _PanelSlider, _wrap

BANDS = ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")
PROPS = ("Hue", "Saturation", "Luminance")
HSL_RANGE = 100  # crs HSL sliders: -100..100
LR_HUE_MAX = 120  # crs Hue mixer is actually -120..120 in Lightroom

# Real bilingual strings: {key: (en, ar)}
STRINGS = {
    "hsl": ("HSL", "HSL"),
    "color": ("Color", "اللون"),
    "bw": ("B&W", "أبيض وأسود"),
    "hue": ("Hue", "درجة اللون"),
    "saturation": ("Saturation", "التشبع"),
    "luminance": ("Luminance", "الإضاءة"),
    "targeted": ("Targeted Adjustment", "أداة التعديل الموجه"),
    "convert_bw": ("Convert to B&W", "تحويل إلى أبيض وأسود"),
    "red": ("Red", "الأحمر"),
    "orange": ("Orange", "البرتقالي"),
    "yellow": ("Yellow", "الأصفر"),
    "green": ("Green", "الأخضر"),
    "aqua": ("Aqua", "الأزرق المخضر"),
    "blue": ("Blue", "الأزرق"),
    "purple": ("Purple", "البنفسجي"),
    "magenta": ("Magenta", "الأرجواني"),
}


def tr(key: str, lang: str = "en") -> str:
    en, ar = STRINGS[key]
    return ar if lang == "ar" else en


def field_name(prop: str, band: str) -> str:
    return f"{prop}Adjustment{band}"


class HslPanel(QWidget):
    """Mode tabs x band rows; keeps slider values and emits settingsChanged."""

    settingsChanged = Signal(dict)  # every value step (live preview)
    settingsCommitted = Signal(dict)  # one per slider interaction: on release for a drag, at once for a key/wheel/programmatic step

    def __init__(self, lang: str = "en", parent: QWidget | None = None):
        super().__init__(parent)
        self.lang = lang
        self._values: dict[str, float] = {}
        self._sliders: dict[str, _PanelSlider] = {}
        self._suspend = False
        self._gray = False  # committed B&W mode: set by a user B&W-mixer edit or by a loaded state, NOT by which tab is visible

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self._tabs = QTabWidget()
        self._tabs.setDocumentMode(True)
        root.addWidget(self._tabs)

        self._tab_hsl = self._build_hsl_tab()
        self._tab_color = self._build_color_tab()
        self._tab_bw = self._build_bw_tab()
        self._tabs.addTab(self._tab_hsl, tr("hsl", lang))
        self._tabs.addTab(self._tab_color, tr("color", lang))
        self._tabs.addTab(self._tab_bw, tr("bw", lang))

    # -- tab builders -------------------------------------------------
    def _build_hsl_tab(self) -> QWidget:
        w = QWidget()
        grid = QGridLayout(w)
        grid.setVerticalSpacing(2)
        grid.setHorizontalSpacing(2)
        for c, prop in enumerate(PROPS):
            grid.addWidget(QLabel(tr(prop.lower(), self.lang)), 0, c + 1)
        for r, band in enumerate(BANDS, start=1):
            grid.addWidget(QLabel(tr(band.lower(), self.lang)), r, 0)
            for c, prop in enumerate(PROPS):
                grid.addWidget(self._slider(prop, band), r, c + 1)
        return w

    def _build_color_tab(self) -> QWidget:
        # Color mode: one band at a time, Sat/Hue/Lum rows (Lightroom Color).
        # Own sliders per row sharing the same crs field as the HSL grid
        # (re-wrapping the HSL slider would reparent it out of that grid).
        w = QWidget()
        grid = QGridLayout(w)
        self._color_band = QComboBox()
        for band in BANDS:
            self._color_band.addItem(tr(band.lower(), self.lang), band)
        grid.addWidget(QLabel(tr("color", self.lang)), 0, 0)
        grid.addWidget(self._color_band, 0, 1)
        self._color_rows = {}
        self._color_labels = {}
        for r, prop in enumerate(PROPS, start=1):
            lbl = QLabel(tr(prop.lower(), self.lang))
            field = field_name(prop, BANDS[0])
            s = _PanelSlider(-LR_HUE_MAX if prop == "Hue" else -HSL_RANGE,
                             LR_HUE_MAX if prop == "Hue" else HSL_RANGE)
            s.valueChanged.connect(lambda v, f=field: self._on_slide(f, v))
            s.valueChanged.connect(lambda v, f=field: self._sliders[f].setValue(v))
            s.sliderReleased.connect(self._emit_committed)
            self._color_rows[prop] = s
            self._color_labels[prop] = lbl
            grid.addWidget(lbl, r, 0)
            grid.addWidget(_wrap(s), r, 1)
        self._color_band.currentIndexChanged.connect(self._color_band_changed)
        return w

    def _build_bw_tab(self) -> QWidget:
        w = QWidget()
        grid = QGridLayout(w)
        grid.addWidget(QLabel(tr("convert_bw", self.lang)), 0, 0, 1, 2)
        for r, band in enumerate(BANDS, start=1):
            grid.addWidget(QLabel(tr(band.lower(), self.lang)), r, 0)
            grid.addWidget(self._slider("Gray", band), r, 1)
        return w

    # -- slider plumbing ----------------------------------------------
    def _slider(self, prop: str, band: str) -> QWidget:
        field = field_name(prop, band) if prop != "Gray" else f"GrayMixer{band}"
        s = _PanelSlider(-LR_HUE_MAX if prop == "Hue" else -HSL_RANGE,
                         LR_HUE_MAX if prop == "Hue" else HSL_RANGE)
        s.valueChanged.connect(lambda v, f=field: self._on_slide(f, v))
        s.sliderReleased.connect(self._emit_committed)
        self._sliders[field] = s
        return _wrap(s)

    def _on_slide(self, field: str, value: int):
        if not self._suspend and field.startswith("GrayMixer"):
            self._gray = True
        if value == 0:
            self._values.pop(field, None)
        else:
            self._values[field] = float(value)
        if not self._suspend:
            self.settingsChanged.emit(self.settings())
            if not self._dragging():  # keyboard / wheel / click / reset: one step is one interaction
                self.settingsCommitted.emit(self.settings())

    def _dragging(self) -> bool:
        # the Color tab mirrors each value into the HSL-tab slider, so look at every slider, not only the sender
        return any(s.isSliderDown() for s in list(self._sliders.values()) + list(self._color_rows.values()))

    def _emit_committed(self):
        if not self._suspend:
            self.settingsCommitted.emit(self.settings())

    def _color_band_changed(self, idx: int):
        band = self._color_band.itemData(idx)
        self._suspend = True
        try:
            for prop in PROPS:
                self._color_rows[prop].setValue(int(self._values.get(field_name(prop, band), 0)))
        finally:
            self._suspend = False

    # -- public API ----------------------------------------------------
    def settings(self) -> dict:
        out = dict(self._values)
        if self._gray:  # B&W mode (state), not the visible tab: viewing the B&W tab alone must not change render/export
            out["ConvertToGrayscale"] = True
        return out

    def set_settings(self, values: dict):
        """Load a flat crs dict; unknown keys ignored, sliders sync."""
        self._suspend = True
        try:
            # only the fields this panel owns: a flat crs dict also carries Basic fields (Exposure2012, ...) which MainWindow.effective_settings() would otherwise
            # re-apply on top of the Basic sliders (stale values after Undo / history jump / preset)
            self._values = {k: float(v) for k, v in values.items()
                            if k in self._sliders and isinstance(v, (int, float)) and not isinstance(v, bool)}
            for field, s in self._sliders.items():
                s.setValue(int(self._values.get(field, 0)))
            # B&W mode is state: it follows the settings being loaded (Undo / history jump / preset / restore) and the visible tab is moved to match
            gray = bool(values.get("ConvertToGrayscale"))
            self._gray = gray
            if gray and self._tabs.currentIndex() != 2:
                self._tabs.setCurrentIndex(2)
            elif not gray and self._tabs.currentIndex() == 2:
                self._tabs.setCurrentIndex(0)
            idx = self._color_band.currentIndex()
            self._color_band_changed(idx)
        finally:
            self._suspend = False
        self.settingsChanged.emit(self.settings())

    def set_lang(self, lang: str):
        self.lang = lang
        self._tabs.setTabText(0, tr("hsl", lang))
        self._tabs.setTabText(1, tr("color", lang))
        self._tabs.setTabText(2, tr("bw", lang))
        # Column headers and row labels (HSL tab + Color combo + B&W rows).
        hsl_grid = self._tab_hsl.layout()
        for c, prop in enumerate(PROPS):
            item = hsl_grid.itemAtPosition(0, c + 1)
            if item is not None:
                item.widget().setText(tr(prop.lower(), lang))
        for r, band in enumerate(BANDS, start=1):
            item = hsl_grid.itemAtPosition(r, 0)
            if item is not None:
                item.widget().setText(tr(band.lower(), lang))
            bw_item = self._tab_bw.layout().itemAtPosition(r, 0)
            if bw_item is not None:
                bw_item.widget().setText(tr(band.lower(), lang))
        for i in range(self._color_band.count()):
            self._color_band.setItemText(i, tr(BANDS[i].lower(), lang))
        for prop, lbl in self._color_labels.items():
            lbl.setText(tr(prop.lower(), lang))
        item = self._tab_bw.layout().itemAtPosition(0, 0)
        if item is not None:
            item.widget().setText(tr("convert_bw", lang))
        item = self._tab_color.layout().itemAtPosition(0, 0)
        if item is not None:
            item.widget().setText(tr("color", lang))
