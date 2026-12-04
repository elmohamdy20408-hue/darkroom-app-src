"""Export dialog: collects an ExportPlan, shows the exact target name live,
runs single or batch export. Pure choices only - every option maps to tested
exporter behavior (no offered-but-unimplemented switches)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QSlider, QSpinBox,
                               QVBoxLayout, QWidget)

from .. import exporter


class ExportDialog(QDialog):
    def __init__(self, parent, default_folder: str, photo_name: str):
        super().__init__(parent)
        self.setWindowTitle("Export")
        self.setMinimumWidth(460)
        self._folder = default_folder
        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.folder_edit = QLineEdit(self._folder)
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        fr = QHBoxLayout(); fr.addWidget(self.folder_edit, 1); fr.addWidget(browse)
        fw = QWidget(); fw.setLayout(fr)
        form.addRow("Folder", fw)

        self.template = QLineEdit("{name}-edit")
        form.addRow("Name template", self.template)

        self.fmt = QComboBox(); self.fmt.addItems(["JPEG", "PNG"])
        form.addRow("Format", self.fmt)

        self.quality = QSlider(Qt.Horizontal)
        self.quality.setRange(1, 100); self.quality.setValue(90)
        self.quality_val = QLabel("90")
        self.quality.valueChanged.connect(lambda v: self.quality_val.setText(str(v)))
        qr = QHBoxLayout(); qr.addWidget(self.quality, 1); qr.addWidget(self.quality_val)
        qw = QWidget(); qw.setLayout(qr)
        form.addRow("JPEG quality", qw)

        self.long_edge = QSpinBox()
        self.long_edge.setRange(0, 40000)
        self.long_edge.setSpecialValueText("Original size")
        self.long_edge.setValue(0)
        self.long_edge.setSuffix(" px")
        form.addRow("Long edge", self.long_edge)

        self.fit = QComboBox()
        self.fit.addItem("None (use long edge)", ""); self.fit.addItem("Instagram portrait 4:5 (1080x1350)", "ig_portrait")
        self.fit.addItem("Instagram square 1:1 (1080x1080)", "ig_square"); self.fit.addItem("Instagram story 9:16 (1080x1920)", "ig_story")
        form.addRow("Instagram", self.fit)
        self.fit_mode = QComboBox(); self.fit_mode.addItem("Fill the frame (centre crop)", "crop"); self.fit_mode.addItem("Whole photo (white borders)", "pad")
        form.addRow("Frame", self.fit_mode)
        self.sharpen = QCheckBox("Sharpen for phone screens (light)")
        form.addRow("", self.sharpen)
        self.exif = QCheckBox("Include camera metadata (make, model, date, exposure)")
        self.exif.setChecked(True)
        form.addRow("Metadata", self.exif)
        self.gps = QCheckBox("Include location (GPS) - privacy sensitive, off by default")
        self.gps.setChecked(False)
        form.addRow("", self.gps)

        self.color = QLabel("sRGB output - input profiles are converted on open")
        form.addRow("Color space", self.color)

        lay.addLayout(form)
        self.preview = QLabel("")
        self.preview.setObjectName("value")
        lay.addWidget(self.preview)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Export")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)

        self.fit.currentIndexChanged.connect(lambda *_: self.long_edge.setEnabled(not self.fit.currentData()))
        for w in (self.template, self.fmt, self.long_edge, self.folder_edit):
            if isinstance(w, QLineEdit):
                w.textChanged.connect(self._update_preview)
            elif isinstance(w, QComboBox):
                w.currentTextChanged.connect(self._update_preview)
            else:
                w.valueChanged.connect(self._update_preview)
        self._photo_name = photo_name
        self._update_preview()

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Export folder", self._folder)
        if d:
            self._folder = d
            self.folder_edit.setText(d)

    def plan(self) -> exporter.ExportPlan:
        return exporter.ExportPlan(
            folder=self.folder_edit.text() or self._folder,
            name_template=self.template.text() or "{name}-edit",
            fmt=self.fmt.currentText(),
            quality=self.quality.value(),
            resize_long_edge=self.long_edge.value() or None,
            include_exif=self.exif.isChecked(),
            include_gps=self.gps.isChecked(),
            fit=self.fit.currentData() or "",
            fit_mode=self.fit_mode.currentData() or "crop",
            screen_sharpen=self.sharpen.isChecked(),
        )

    def _update_preview(self, *_):
        try:
            p = self.plan()
            name = exporter.render_name(p.name_template, self._photo_name, 1)
            ext = ".jpg" if p.fmt == "JPEG" else ".png"
            self.preview.setText(f"First file: {name}{ext}")
        except Exception as e:
            self.preview.setText(f"Template error: {e}")
