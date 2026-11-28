"""Custom canvas + histogram widgets for Elmohamdy Darkroom (own code)."""
from __future__ import annotations

import numpy as np
from PIL import Image
from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QPainterPath, QImage, QPixmap, QPainter, QPen, QColor, QBrush
from PySide6.QtWidgets import QWidget

from .theme import CANVAS, RED, GOLD, BORDER


def to_qpixmap(img: Image.Image) -> QPixmap:
    a = np.asarray(img.convert("RGB"))
    h, w, _ = a.shape
    q = QImage(a.data, w, h, w * 3, QImage.Format_RGB888)
    return QPixmap.fromImage(q.copy())


class CanvasWidget(QWidget):
    """Photo canvas: letterboxed image with a draggable vertical before/after
    divider INSIDE the viewport (user's reference 3). Left of the divider shows
    the original, right shows the edit; drag the gold line to compare."""

    def __init__(self):
        super().__init__()
        self._orig: QPixmap | None = None
        self._edit: QPixmap | None = None
        self.split = 0.5          # 0..1, divider position as fraction of image rect
        self.split_enabled = False
        self._dragging = False
        self.setMinimumSize(320, 240)
        # 100% view: one source pixel per device pixel, pan by dragging (pixels come from a full-resolution render)
        self.zoom100 = False
        self.zoom_pix: QPixmap | None = None
        self.zoom_c = [0.0, 0.0]         # view centre in source pixels
        self._pan_last = None
        self.on_zoom_double_click = None
        # crop overlay state
        self.crop_mode = False
        self.crop_rect = [0.1, 0.1, 0.9, 0.9]   # l,t,r,b fractions of the image
        self._crop_drag = None                   # (zone, start_rect, start_pos)
        self.on_crop_changed = None
        # local-adjustment tools (R246): None or "gradient"/"brush"/"spot".
        # Gestures are reported in image-normalized coords via on_local_gesture:
        #   gradient: (mode, ((zx, zy), (fx, fy)))
        #   brush:    (mode, [(x, y), ...])
        #   spot:     (mode, (x, y))
        self.local_mode = None
        self._local_alt = False
        self.on_local_gesture = None
        self._local_points = []
        self._local_start = None

    def set_local_mode(self, mode):
        self.local_mode = mode
        self._local_points = []
        self._local_start = None
        self.setCursor(Qt.CrossCursor if mode else Qt.ArrowCursor)

    def _norm(self, x, y):
        rect = self._image_rect()
        nx = (x - rect.x()) / max(rect.width(), 1)
        ny = (y - rect.y()) / max(rect.height(), 1)
        return (min(max(nx, 0.0), 1.0), min(max(ny, 0.0), 1.0))

    def set_images(self, original: Image.Image, edited: Image.Image):
        self._orig = to_qpixmap(original)
        self._edit = to_qpixmap(edited)
        self.update()

    def clear(self):
        self._orig = self._edit = None
        self.update()

    def _image_rect(self) -> QRectF:
        if self._edit is None:
            return QRectF()
        w, h = self.width(), self.height()
        iw, ih = self._edit.width(), self._edit.height()
        r = min(w / iw, h / ih)
        nw, nh = iw * r, ih * r
        return QRectF((w - nw) / 2, (h - nh) / 2, nw, nh)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(CANVAS))
        if self._edit is None:
            p.setPen(QColor("#555"))
            p.drawText(self.rect(), Qt.AlignCenter, "Open a photo to begin")
            p.end()
            return
        if self.zoom100 and self.zoom_pix is not None:
            dpr = self.zoom_pix.devicePixelRatio() or 1.0
            pw, ph = self.zoom_pix.width() / dpr, self.zoom_pix.height() / dpr    # logical size: exactly 1 device pixel per source pixel
            cx, cy = self._clamp_center(pw, ph)
            p.drawPixmap(int(round(self.width() / 2 - cx)), int(round(self.height() / 2 - cy)), self.zoom_pix)
            p.setPen(QColor(GOLD)); p.drawText(10, 20, "100%")
            p.end()
            return
        rect = self._image_rect()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if self.split_enabled and self._orig is not None:
            split_x = rect.x() + rect.width() * self.split
            # original on the left of the divider
            p.save()
            p.setClipRect(QRectF(rect.x(), rect.y(), split_x - rect.x(), rect.height()))
            p.drawPixmap(rect, self._orig, QRectF(self._orig.rect()))
            p.restore()
            # edit on the right
            p.save()
            p.setClipRect(QRectF(split_x, rect.y(), rect.right() - split_x, rect.height()))
            p.drawPixmap(rect, self._edit, QRectF(self._edit.rect()))
            p.restore()
            pen = QPen(QColor(GOLD)); pen.setWidth(2)
            p.setPen(pen)
            p.drawLine(int(split_x), int(rect.y()), int(split_x), int(rect.bottom()))
            p.setBrush(QBrush(QColor(GOLD)))
            p.drawEllipse(int(split_x) - 5, int(rect.center().y()) - 5, 10, 10)
        else:
            p.drawPixmap(rect, self._edit, QRectF(self._edit.rect()))
        p.setPen(QPen(QColor(BORDER)))
        p.setBrush(Qt.NoBrush)
        p.drawRect(rect)
        if self.crop_mode:
            l = rect.x() + rect.width() * self.crop_rect[0]
            t = rect.y() + rect.height() * self.crop_rect[1]
            r = rect.x() + rect.width() * self.crop_rect[2]
            b = rect.y() + rect.height() * self.crop_rect[3]
            shade = QColor(0, 0, 0, 150)
            p.fillRect(QRectF(rect.x(), rect.y(), rect.width(), t - rect.y()), shade)
            p.fillRect(QRectF(rect.x(), b, rect.width(), rect.bottom() - b), shade)
            p.fillRect(QRectF(rect.x(), t, l - rect.x(), b - t), shade)
            p.fillRect(QRectF(r, t, rect.right() - r, b - t), shade)
            p.setPen(QPen(QColor(255, 255, 255, 120), 1))
            for f in (1 / 3, 2 / 3):
                gx = l + (r - l) * f
                gy = t + (b - t) * f
                p.drawLine(int(gx), int(t), int(gx), int(b))
                p.drawLine(int(l), int(gy), int(r), int(gy))
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.drawRect(int(l), int(t), int(r - l), int(b - t))
            p.setBrush(QBrush(QColor(GOLD)))
            for cx, cy in ((l, t), (r, t), (l, b), (r, b)):
                p.drawRect(int(cx) - 4, int(cy) - 4, 8, 8)
        p.end()

    def set_crop_mode(self, on: bool, rect=None):
        self.crop_mode = on
        if rect is not None:
            self.crop_rect = [float(v) for v in rect]
        self._crop_drag = None
        self.update()

    def _crop_zone(self, x, y, rect):
        l = rect.x() + rect.width() * self.crop_rect[0]
        t = rect.y() + rect.height() * self.crop_rect[1]
        r = rect.x() + rect.width() * self.crop_rect[2]
        b = rect.y() + rect.height() * self.crop_rect[3]
        H = 12
        for name, cx, cy in (("tl", l, t), ("tr", r, t), ("bl", l, b), ("br", r, b)):
            if abs(x - cx) < H and abs(y - cy) < H:
                return name
        if l + H < x < r - H and t + H < y < b - H:
            return "move"
        return None

    def _clamp_center(self, pw, ph):
        w, h = self.width(), self.height()
        cx, cy = self.zoom_c
        cx = pw / 2 if pw <= w else min(max(cx, w / 2), pw - w / 2)
        cy = ph / 2 if ph <= h else min(max(cy, h / 2), ph - h / 2)
        self.zoom_c = [cx, cy]
        return cx, cy

    def set_zoom100(self, on: bool, pix: QPixmap | None = None):
        if on and pix is not None:
            first = not self.zoom100 or self.zoom_pix is None
            self.zoom_pix = pix
            if first:
                dpr = pix.devicePixelRatio() or 1.0
                self.zoom_c = [pix.width() / dpr / 2, pix.height() / dpr / 2]
            self.zoom100 = True
            self.setCursor(Qt.OpenHandCursor)
        else:
            self.zoom100 = False
            self.zoom_pix = None
            self._pan_last = None
            self.setCursor(Qt.ArrowCursor)
        self.update()

    def mouseDoubleClickEvent(self, e):
        if not self.crop_mode and not self.local_mode and self._edit is not None and self.on_zoom_double_click:
            self.on_zoom_double_click()

    def mousePressEvent(self, e):
        if self.zoom100 and self.zoom_pix is not None:
            self._pan_last = (e.position().x(), e.position().y())
            self.setCursor(Qt.ClosedHandCursor)
            return
        if self.crop_mode and self._edit is not None:
            rect = self._image_rect()
            zone = self._crop_zone(e.position().x(), e.position().y(), rect)
            if zone:
                self._crop_drag = (zone, list(self.crop_rect),
                                   (e.position().x(), e.position().y()))
            return
        if self.local_mode and self._edit is not None:
            p = self._norm(e.position().x(), e.position().y())
            self._local_start = p
            self._local_points = [p]
            from PySide6.QtCore import Qt as _Qt
            self._local_alt = bool(self.local_mode == "clone" and (e.modifiers() & _Qt.AltModifier))
            return
        if self.split_enabled and self._edit is not None:
            rect = self._image_rect()
            split_x = rect.x() + rect.width() * self.split
            if abs(e.position().x() - split_x) < 14:
                self._dragging = True

    def mouseMoveEvent(self, e):
        if self.zoom100 and self._pan_last is not None:
            x, y = e.position().x(), e.position().y()
            self.zoom_c = [self.zoom_c[0] - (x - self._pan_last[0]), self.zoom_c[1] - (y - self._pan_last[1])]
            self._pan_last = (x, y)
            self.update()
            return
        if self.crop_mode and self._crop_drag and self._edit is not None:
            zone, start, (sx, sy) = self._crop_drag
            rect = self._image_rect()
            dx = (e.position().x() - sx) / max(rect.width(), 1)
            dy = (e.position().y() - sy) / max(rect.height(), 1)
            l, t, r, b = start
            mn = 0.05
            if zone == "move":
                wdt, hgt = r - l, b - t
                l = min(max(l + dx, 0.0), 1.0 - wdt); r = l + wdt
                t = min(max(t + dy, 0.0), 1.0 - hgt); b = t + hgt
            else:
                if "l" in zone: l = min(max(l + dx, 0.0), r - mn)
                if "r" in zone: r = max(min(r + dx, 1.0), l + mn)
                if "t" in zone: t = min(max(t + dy, 0.0), b - mn)
                if "b" in zone: b = max(min(b + dy, 1.0), t + mn)
            self.crop_rect = [l, t, r, b]
            self.update()
            return
        if self.local_mode and self._local_start is not None and self._edit is not None:
            if self.local_mode in ("brush", "clone") and not self._local_alt:
                self._local_points.append(self._norm(e.position().x(), e.position().y()))
            return
        if self._dragging and self._edit is not None:
            rect = self._image_rect()
            self.split = float(min(max((e.position().x() - rect.x()) / max(rect.width(), 1), 0.02), 0.98))
            self.update()

    def mouseReleaseEvent(self, e):
        if self.zoom100:
            self._pan_last = None
            self.setCursor(Qt.OpenHandCursor)
            return
        if self.crop_mode and self._crop_drag:
            self._crop_drag = None
            if self.on_crop_changed:
                self.on_crop_changed(tuple(round(v, 4) for v in self.crop_rect))
        if self.local_mode and self._local_start is not None:
            start, points = self._local_start, self._local_points
            self._local_start = None
            self._local_points = []
            if self.on_local_gesture:
                if self.local_mode == "gradient":
                    # endpoint from the release position: moves are tracked only
                    # for brush, and start==end would be a full-image mask
                    end = self._norm(e.position().x(), e.position().y())
                    self.on_local_gesture("gradient", (start, end))
                elif self.local_mode == "brush" and len(points) >= 2:
                    self.on_local_gesture("brush", points)
                elif self.local_mode == "mask_pick":
                    self.on_local_gesture("mask_pick", start)
                elif self.local_mode == "wb_pick":
                    self.on_local_gesture("wb_pick", start)
                elif self.local_mode == "mask_ai":
                    self.on_local_gesture("mask_ai", start)
                elif self.local_mode == "clone_source" or (self.local_mode == "clone" and self._local_alt):
                    self.on_local_gesture("clone_source", start)
                elif self.local_mode == "clone" and len(points) >= 2:
                    self.on_local_gesture("clone", points)
                elif self.local_mode == "spot":
                    self.on_local_gesture("spot", start)
        self._dragging = False

    def mouseDoubleClickEvent(self, _e):
        if self._edit is not None:
            self.split_enabled = not self.split_enabled
            self.update()


class HistogramWidget(QWidget):
    """Real RGB histogram computed from the current render with numpy."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(110)
        self.setMinimumWidth(0)
        self._hists = None

    def set_image(self, img: Image.Image | None):
        if img is None:
            self._hists = None
        else:
            small = img.copy(); small.thumbnail((256, 256), Image.BILINEAR)
            a = np.asarray(small.convert("RGB"))
            self._hists = [np.bincount(a[..., c].ravel(), minlength=256).astype(np.float32) for c in range(3)]
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#101010"))
        p.setPen(QPen(QColor(BORDER)))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        if self._hists is None:
            p.setPen(QColor("#555")); p.drawText(self.rect(), Qt.AlignCenter, "Histogram")
            p.end(); return
        w, h = self.width(), self.height()
        peak = max(float(x.max()) for x in self._hists) or 1.0
        colors = (QColor(220, 60, 60, 170), QColor(60, 200, 60, 170), QColor(70, 120, 230, 170))
        for hist, col in zip(self._hists, colors):
            # one path per channel (256 separate drawLine calls were slow and crashed PySide offscreen)
            path = QPainterPath()
            for x in range(256):
                v = float(hist[x]) / peak
                px = float(int(x * w / 256)) + 0.5
                path.moveTo(px, float(h - 1))
                path.lineTo(px, float(int(h - 1 - v * (h - 4))))
            p.setPen(QPen(col, 1))
            p.drawPath(path)
        p.end()


LINEAR_CURVE = [(0, 0), (255, 255)]


class ToneCurveWidget(QWidget):
    """Functional master tone curve editor (own code).

    Points are (x, y) pairs in 0..255 input/output space, matching the
    engine's ToneCurvePV2012 field. Drag a point to reshape; double-click
    empty space adds a point; right-click removes one (endpoints fixed).
    on_commit(points) fires once per completed gesture with a fresh list.
    """

    # int payload: -1 none, else index of the active (dragged/last-hit) point
    pointSelected = Signal(int)

    def __init__(self, on_commit=None):
        super().__init__()
        self.setMinimumSize(140, 150)
        from PySide6.QtWidgets import QSizePolicy as _SP
        self.setSizePolicy(_SP.Expanding, _SP.Fixed)
        self._pts: list[list[float]] = [[0.0, 0.0], [64.0, 64.0], [128.0, 128.0], [192.0, 192.0], [255.0, 255.0]]
        self._drag = -1
        self._on_commit = on_commit
        self.setMouseTracking(False)

    # -- mapping helpers --------------------------------------------------
    PAD = 5  # px margin so endpoints at x=0/255 stay fully inside the widget

    def _to_px(self, x, y, w, h):
        w2, h2 = w - 2 * self.PAD, h - 2 * self.PAD
        return self.PAD + x / 255.0 * w2, self.PAD + h2 - y / 255.0 * h2

    def _from_px(self, px, py, w, h):
        w2, h2 = w - 2 * self.PAD, h - 2 * self.PAD
        return (px - self.PAD) / w2 * 255.0, (h2 - (py - self.PAD)) / h2 * 255.0

    def points(self) -> list[tuple[float, float]]:
        return [(round(p[0], 1), round(p[1], 1)) for p in self._pts]

    def endpoints(self) -> list[tuple[float, float]]:
        """Pinned first and last points, readout order (black point, white point)."""
        pts = sorted(self._pts, key=lambda p: p[0])
        return [(round(pts[0][0]), round(pts[0][1])), (round(pts[-1][0]), round(pts[-1][1]))]

    def selected_point(self) -> tuple[float, float] | None:
        """The active (dragged or last-clicked) point in curve space, or None."""
        if 0 <= self._drag < len(self._pts):
            p = self._pts[self._drag]
            return round(p[0]), round(p[1])
        return None

    def is_linear(self) -> bool:
        return all(abs(p[0] - p[1]) < 0.6 for p in self._pts)

    def set_points(self, pts):
        try:
            arr = [[float(a), float(b)] for a, b in pts]
            if len(arr) >= 2:
                arr.sort(key=lambda p: p[0])
                self._pts = arr
                self.update()
        except (TypeError, ValueError):
            pass

    def reset_linear(self):
        self._pts = [[0.0, 0.0], [64.0, 64.0], [128.0, 128.0], [192.0, 192.0], [255.0, 255.0]]
        self.update()

    # -- painting ---------------------------------------------------------
    def paintEvent(self, _e):
        import numpy as np
        p = QPainter(self)
        w, h = self.width() - 1, self.height() - 1
        p.fillRect(self.rect(), QColor("#101010"))
        p.setPen(QPen(QColor(BORDER)))
        p.setBrush(Qt.NoBrush)
        x0, y0 = self._to_px(0, 0, w, h)
        x1, y1 = self._to_px(255, 255, w, h)
        p.drawRect(int(x0), int(y0), int(x1 - x0), int(y1 - y0))
        p.setPen(QPen(QColor("#242424")))
        for f in (1 / 3, 2 / 3):
            x0, y0 = self._to_px(0, f * 255, w, h)
            x1, y1 = self._to_px(255, f * 255, w, h)
            p.drawLine(int(x0), int(y0), int(x1), int(y1))
            x0, y0 = self._to_px(f * 255, 0, w, h)
            x1, y1 = self._to_px(f * 255, 255, w, h)
            p.drawLine(int(x0), int(y0), int(x1), int(y1))
        p.setPen(QPen(QColor("#303030")))
        p.drawLine(*self._to_px(0, 0, w, h), *self._to_px(255, 255, w, h))  # linear diagonal reference
        arr = np.array(self._pts, dtype=np.float32)
        arr = arr[np.argsort(arr[:, 0])]
        xs = np.linspace(0, 255, 128)
        ys = np.interp(xs, arr[:, 0], arr[:, 1])
        p.setPen(QPen(QColor(RED), 2))
        prev = None
        for x, y in zip(xs, ys):
            px, py = self._to_px(x, y, w, h)
            if prev is not None:
                p.drawLine(int(prev[0]), int(prev[1]), int(px), int(py))
            prev = (px, py)
        for i, (x, y) in enumerate(self._pts):
            px, py = self._to_px(x, y, w, h)
            p.setBrush(QBrush(QColor(GOLD) if i == self._drag else QColor("#d8d8d8")))
            p.setPen(QPen(QColor("#000")))
            p.drawEllipse(int(px) - 4, int(py) - 4, 8, 8)
        p.end()

    # -- editing ----------------------------------------------------------
    def _hit(self, px, py, w, h):
        for i, (x, y) in enumerate(self._pts):
            cx, cy = self._to_px(x, y, w, h)
            if abs(px - cx) < 9 and abs(py - cy) < 9:
                return i
        return -1

    def _emit_selected(self):
        self.pointSelected.emit(self._drag)

    def mousePressEvent(self, e):
        w, h = self.width() - 1, self.height() - 1
        pos = e.position()
        if e.button() == Qt.LeftButton:
            self._drag = self._hit(pos.x(), pos.y(), w, h)
            self.update()
            self._emit_selected()
        elif e.button() == Qt.RightButton:
            i = self._hit(pos.x(), pos.y(), w, h)
            if 0 < i < len(self._pts) - 1:
                del self._pts[i]
                self._drag = -1
                self.update()
                self._emit_selected()
                self._commit()

    def mouseMoveEvent(self, e):
        if self._drag < 0:
            return
        w, h = self.width() - 1, self.height() - 1
        pos = e.position()
        x, y = self._from_px(pos.x(), pos.y(), w, h)
        y = min(max(y, 0.0), 255.0)
        i = self._drag
        lo = self._pts[i - 1][0] + 1 if i > 0 else 0.0
        hi = self._pts[i + 1][0] - 1 if i < len(self._pts) - 1 else 255.0
        x = min(max(x, lo), hi)
        if i == 0:
            x = 0.0
        elif i == len(self._pts) - 1:
            x = 255.0
        self._pts[i] = [x, y]
        self.update()
        self._emit_selected()

    def mouseReleaseEvent(self, _e):
        if self._drag >= 0:
            self._drag = -1
            self.update()
            self._commit()

    def mouseDoubleClickEvent(self, e):
        w, h = self.width() - 1, self.height() - 1
        pos = e.position()
        if self._hit(pos.x(), pos.y(), w, h) >= 0:
            return
        x, y = self._from_px(pos.x(), pos.y(), w, h)
        self._pts.append([min(max(x, 1.0), 254.0), min(max(y, 0.0), 255.0)])
        self._pts.sort(key=lambda p: p[0])
        self.update()
        self._commit()

    def _commit(self):
        if self._on_commit:
            self._on_commit(self.points())
