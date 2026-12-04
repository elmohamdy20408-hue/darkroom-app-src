"""darkroom.aimask - learned skin / hair / clothes / sky masks.

Two ONNX models, CPU only, no GPU, no cloud:

  selfie_multiclass_256x256.onnx  MediaPipe multiclass selfie segmenter, Apache-2.0, 16.45 MB, BUNDLED.
      classes: 0 background, 1 hair, 2 body-skin, 3 face-skin, 4 clothes, 5 others
  skyseg.onnx  U^2-Net sky segmentation (xiongzhu666), MIT, 175.99 MB, FETCHED ON FIRST USE with a
      SHA-256 check and an explicit size shown to the user. Cached, so it downloads once ever.

The old heuristic in scenemask stays in the code as a hole filler inside the model's own sky mask
(and as the fallback if onnxruntime is not installed at all), never as a silent substitute for it:
callers ask `sky_ready()` and tell the user when the one-time download has not happened yet.
"""
from __future__ import annotations
import hashlib
import os
import threading
from pathlib import Path

import numpy as np

SELFIE_NAME = "selfie_multiclass_256x256.onnx"
SELFIE_SHA = "64ba8ecac03f4fbe06af2224c24bffe1e940405aa0a10db1ce54e37d05e0e670"
SELFIE_BYTES = 16454477
SKY_NAME = "skyseg.onnx"
SKY_SHA = "ab9c34c64c3d821220a2886a4a06da4642ffa14d5b30e8d5339056a089aa1d39"
SKY_BYTES = 175997079
SKY_URL = "https://huggingface.co/JianyuanWang/skyseg/resolve/main/skyseg.onnx"
SELFIE_URL = "https://huggingface.co/kvntyyy/darkroom-models/resolve/main/selfie_multiclass_256x256.onnx"
FACE_URL = "https://media.githubusercontent.com/media/onnx/models/main/validated/vision/body_analysis/ultraface/models/version-RFB-320.onnx"
SKY_LICENSE = "MIT (xiongzhu666/Sky-Segmentation-and-Post-processing)"
FACE_NAME = "version-RFB-320.onnx"
FACE_SHA = "34cd7e60aeff28744c657de7a3dc64e872d506741de66987f3426f2b79f88017"
FACE_BYTES = 1270727
FACE_LICENSE = "MIT (Linzaer/Ultra-Light-Fast-Generic-Face-Detector-1MB)"

_WORK = 512
_lock = threading.Lock()
_sessions: dict[str, object] = {}


class NeedsDownload(Exception):
    """Raised when a model is not on disk yet. The caller shows the size and offers the download."""

    def __init__(self, bytes_: int = SKY_BYTES, url: str = SKY_URL, label: str = "sky"):
        self.bytes = bytes_
        self.url = url
        self.label = label
        super().__init__("%s model not downloaded yet (%.1f MB)" % (label, bytes_ / 1e6))


def model_dir() -> Path:
    d = Path(os.environ.get("DARKROOM_MODEL_DIR") or (Path.home() / ".darkroom" / "models"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def selfie_path() -> Path:
    return Path(__file__).with_name("models") / SELFIE_NAME


def face_path() -> Path:
    return Path(__file__).with_name("models") / FACE_NAME


def sky_path() -> Path:
    return model_file("sky")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def onnx_available() -> bool:
    try:
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def model_ready(kind: str) -> bool:
    kind = _model_key(kind)
    p = model_file(kind)
    return p.exists() and p.stat().st_size == MODEL_INFO[kind][2]


def sky_ready() -> bool:
    p = model_file("sky")
    return p.exists() and p.stat().st_size == SKY_BYTES


def fetch_sky(progress=None) -> Path:
    """Download the sky model once, verify the SHA-256, keep it. Raises NeedsDownload on any failure."""
    import urllib.request
    p = sky_path()
    if sky_ready():
        return p
    tmp = p.with_suffix(".part")
    try:
        req = urllib.request.Request(SKY_URL, headers={"User-Agent": "darkroom/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or SKY_BYTES)
            done = 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                done += len(b)
                if progress:
                    progress(done, max(total, SKY_BYTES))
        if tmp.stat().st_size != SKY_BYTES or _sha256(tmp) != SKY_SHA:
            tmp.unlink(missing_ok=True)
            raise NeedsDownload()
        tmp.replace(p)
        return p
    except NeedsDownload:
        raise
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise NeedsDownload() from e


MODEL_INFO = {
    "selfie": (SELFIE_NAME, SELFIE_SHA, SELFIE_BYTES, SELFIE_URL),
    "face": (FACE_NAME, FACE_SHA, FACE_BYTES, FACE_URL),
    "sky": (SKY_NAME, SKY_SHA, SKY_BYTES, SKY_URL),
}


_SEG_MODEL = {"skin": "selfie", "hair": "selfie", "clothes": "selfie"}


def _model_key(kind: str) -> str:
    """skin / hair / clothes are three classes of the one selfie multiclass model."""
    return _SEG_MODEL.get(kind, kind)


def model_file(kind: str) -> Path:
    """Where a model lives: the bundled copy inside the package if it is there, else the cache directory."""
    kind = _model_key(kind)
    name = MODEL_INFO[kind][0]
    bundled = Path(__file__).with_name("models") / name
    if bundled.exists() and bundled.stat().st_size == MODEL_INFO[kind][2]:
        return bundled
    return model_dir() / name


def fetch_model(kind: str, progress=None) -> Path:
    """Fetch a model once with a size + SHA-256 check. Bundled builds never get here."""
    import urllib.request
    kind = _model_key(kind)
    name, sha, nbytes, url = MODEL_INFO[kind]
    p = model_file(kind)
    if p.exists() and p.stat().st_size == nbytes and _sha256(p) == sha:
        return p
    tmp = p.with_suffix(".part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "darkroom/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or nbytes)
            done = 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                done += len(b)
                if progress:
                    progress(done, max(total, nbytes))
        if tmp.stat().st_size != nbytes or _sha256(tmp) != sha:
            tmp.unlink(missing_ok=True)
            raise NeedsDownload(nbytes, url)
        tmp.replace(p)
        return p
    except NeedsDownload:
        raise
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise NeedsDownload(nbytes, url) from e


def _session(kind: str):
    import onnxruntime as ort
    kind = _model_key(kind)
    with _lock:
        s = _sessions.get(kind)
        if s is None:
            path = model_file(kind)
            if not (path.exists() and path.stat().st_size == MODEL_INFO[kind][2]):
                raise NeedsDownload(MODEL_INFO[kind][2], MODEL_INFO[kind][3], kind)
            s = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
            _sessions[kind] = s
        return s


def _small(c: np.ndarray, size: int):
    from PIL import Image
    c = np.clip(np.asarray(c, np.float32)[..., :3], 0, 1)
    H, W = c.shape[:2]
    s = size / float(max(H, W))
    if s >= 1.0:
        return c, 1.0
    im = Image.fromarray((c * 255 + 0.5).astype(np.uint8)).resize((max(1, int(W * s)), max(1, int(H * s))), Image.BILINEAR)
    return np.asarray(im, np.float32) / 255.0, s


def _up(m: np.ndarray, shape, c: np.ndarray, snap: float = 0.8) -> np.ndarray:
    from PIL import Image
    from .aiselect import snap_to_image
    H, W = shape
    big = np.asarray(Image.fromarray(m.astype(np.float32), mode="F").resize((W, H), Image.BILINEAR), np.float32)
    k = 1600.0 / max(H, W)
    if k < 1.0:
        sm = np.asarray(Image.fromarray(big, mode="F").resize((int(W * k), int(H * k)), Image.BILINEAR), np.float32)
        cs = np.asarray(Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8)).resize((int(W * k), int(H * k)), Image.BILINEAR), np.float32) / 255.0
        sm = snap_to_image(sm, cs, snap)
        return np.clip(np.asarray(Image.fromarray(sm, mode="F").resize((W, H), Image.BILINEAR), np.float32), 0, 1)
    return np.clip(snap_to_image(np.clip(big, 0, 1), np.clip(c, 0, 1), snap), 0, 1).astype(np.float32)


def _softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max(-1, keepdims=True)
    e = np.exp(x)
    return e / e.sum(-1, keepdims=True)


def _box(a: np.ndarray, r: int) -> np.ndarray:
    k = 2 * r + 1
    p = np.pad(a, ((r + 1, r), (r + 1, r)), mode="edge")
    s = p.cumsum(0).cumsum(1)
    return (s[k:, k:] - s[:-k, k:] - s[k:, :-k] + s[:-k, :-k]) / float(k * k)


def _clean(m: np.ndarray, min_frac: float = 0.002) -> np.ndarray:
    """Drop specks and islands: keep the largest few connected pieces, fill pinholes, soften."""
    b = (m > 0.5).astype(np.float32)
    k = max(1, int(max(b.shape) / 160.0))
    small = b[::k, ::k]
    H, W = small.shape
    lab = np.zeros(small.shape, np.int32)
    cur = 0
    areas: dict[int, int] = {}
    from collections import deque
    for i in range(H):
        for j in range(W):
            if small[i, j] and lab[i, j] == 0:
                cur += 1
                q = deque([(i, j)])
                lab[i, j] = cur
                n = 0
                while q:
                    y, x = q.popleft()
                    n += 1
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        y1, x1 = y + dy, x + dx
                        if 0 <= y1 < H and 0 <= x1 < W and small[y1, x1] and lab[y1, x1] == 0:
                            lab[y1, x1] = cur
                            q.append((y1, x1))
                areas[cur] = n
    if not areas:
        return np.zeros_like(m)
    keep = [c for c, n in areas.items() if n >= min_frac * H * W]
    if not keep:
        keep = [max(areas, key=areas.get)]
    from PIL import Image
    out = np.zeros(small.shape, np.float32)
    for c in keep:
        out[lab == c] = 1.0
    big = np.asarray(Image.fromarray(out, mode="F").resize((b.shape[1], b.shape[0]), Image.BILINEAR), np.float32)
    big = (big > 0.5).astype(np.float32)
    big = np.maximum(big, (_box(big, 2) > 0.85).astype(np.float32))
    return np.clip(_box(big, 1) * 1.2, 0, 1)


def _colour_gate(c: np.ndarray, m: np.ndarray, tau: float = 0.20) -> np.ndarray:
    """Keep only pixels close to the mask's own median colour (stops hair/clothes spilling onto a background)."""
    core = m > 0.8
    if core.sum() < 30:
        core = m > 0.5
    if core.sum() < 30:
        return m * 0.0
    med = np.median(c[core], axis=0)
    return m * ((np.abs(c - med).max(-1) < tau).astype(np.float32))


def person_masks(c: np.ndarray) -> dict[str, np.ndarray]:
    """skin / hair / clothes masks from the bundled selfie model. Empty arrays when no person is found."""
    c = np.clip(np.asarray(c, np.float32)[..., :3], 0, 1)
    shape = c.shape[:2]
    s, _ = _small(c, 256)
    from PIL import Image
    x = (np.asarray(Image.fromarray((s * 255 + 0.5).astype(np.uint8)).resize((256, 256), Image.BILINEAR), np.float32) / 255.0 * 2 - 1)[None]
    sess = _session("selfie")
    out = sess.run([sess.get_outputs()[0].name], {sess.get_inputs()[0].name: x})[0][0]
    p = _softmax(out)
    up = lambda m: _up(m, shape, c)
    skin = np.clip(p[..., 2] + p[..., 3], 0, 1)
    person = np.clip(p[..., 1:].sum(-1), 0, 1)
    has_person = float((person > 0.5).mean()) > 0.002
    skin_full = up(skin)
    face_full = up(p[..., 3])
    res_whole = False
    # correction: a detected face overrides a near-zero FACE-skin result (monochrome, sepia, blown highlights,
    # a face in shadow while the arms are lit)
    if float((face_full > 0.5).mean()) < 0.012:
        try:
            boxes = face_boxes(c, 0.6)
            if not boxes:
                boxes = [b for b in face_boxes(c, 0.4)
                         if (b[3] - b[1]) * (b[4] - b[2]) < 0.09 and 0.45 < (b[3] - b[1]) / max(b[4] - b[2], 1e-6) < 2.0]
            if boxes:
                if _face_luma(c, boxes) < 0.16:
                    # a silhouette: there is no skin tone to mask, so mask the whole person instead and say so
                    whole = np.clip(p[..., 1] + p[..., 2] + p[..., 3] + p[..., 4], 0, 1)
                    whole_full = up(whole)
                    if float((whole_full > 0.5).mean()) > 0.01:
                        res_whole = True
                        skin_full = np.maximum(skin_full, whole_full)
                        boxes = []
                    else:
                        res_whole = False
                else:
                    res_whole = False
                seed = _face_seed(c, boxes, skin_full) if boxes else np.zeros_like(skin_full)
                if float((seed > 0.5).mean()) > 0.002:
                    skin_full = np.maximum(skin_full, seed)
                    res_faces = len(boxes)
                else:
                    res_faces = 0
            else:
                res_faces = 0
        except Exception:
            res_faces = 0
    else:
        res_faces = 0
    res = {"skin": skin_full, "faces": res_faces, "whole_person": res_whole}
    c256 = np.asarray(Image.fromarray((c * 255 + 0.5).astype(np.uint8)).resize((256, 256), Image.BILINEAR), np.float32) / 255.0
    res["hair"] = up(_colour_gate(c256, p[..., 1] * ((person > 0.5) | (p[..., 1] > 0.9)))) if has_person else np.zeros(shape, np.float32)
    res["clothes"] = up(_colour_gate(c256, p[..., 4] * ((person > 0.5) | (p[..., 4] > 0.9)))) if has_person else np.zeros(shape, np.float32)
    res["person"] = float((person > 0.5).mean())
    return {k: _clean(v) if isinstance(v, np.ndarray) else v for k, v in res.items()}


def _looks_like_page(c: np.ndarray, m: np.ndarray | None = None) -> bool:
    """Paper, not sky: when the candidate mask covers most of the frame and the frame is text or a blank page
    (dense fine edges, low saturation, near-uniform brightness), the sky model is wrong. Return True -> no sky."""
    if m is not None and float((m > 0.5).mean()) < 0.85:
        return False
    y = 0.299 * c[..., 0] + 0.587 * c[..., 1] + 0.114 * c[..., 2]
    mx = c.max(-1); mn = c.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-4)
    bright = float(((y > 0.82) & (sat < 0.14)).mean())
    gx = np.abs(np.diff(y, axis=1))[:-1, :]
    gy = np.abs(np.diff(y, axis=0))[:, :-1]
    edge = float(((gx + gy) > 0.08).mean())
    mean_sat = float(sat.mean())
    if bright > 0.55 and mean_sat < 0.25:
        return True
    if edge > 0.06 and mean_sat < 0.25:
        return True
    if float(y.mean()) < 0.22:          # a night frame: a full-frame "sky" there is a deep-sky photo, not a sky to replace
        return True
    return False


def sky_mask(c: np.ndarray, allow_heuristic_fill: bool = True) -> np.ndarray:
    """Sky mask from the fetched skyseg model. Raises NeedsDownload when it is not on disk yet."""
    c = np.clip(np.asarray(c, np.float32)[..., :3], 0, 1)
    shape = c.shape[:2]
    if not sky_ready():
        raise NeedsDownload()
    s, _ = _small(c, 320)
    from PIL import Image
    x = np.asarray(Image.fromarray((s * 255 + 0.5).astype(np.uint8)).resize((320, 320), Image.BILINEAR), np.float32) / 255.0
    x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
    sess = _session("sky")
    out = sess.run([sess.get_outputs()[0].name], {sess.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0][0, 0]
    peak = float(out.max())
    out = (out - out.min()) / max(out.max() - out.min(), 1e-6)
    m = _up(out, shape, c)
    if peak < 0.35 or _looks_like_page(c, m):
        return np.zeros(shape, np.float32)          # no confident sky: say nothing rather than guess
    m = _clean(m)
    if allow_heuristic_fill and m.max() > 0.5:
        from . import scenemask
        h = scenemask.sky_mask(c)
        m = np.clip(np.maximum(m, _clean(h) * (_box((m > 0.5).astype(np.float32), 3) > 0.2)), 0, 1)
    return m.astype(np.float32)


def face_boxes(c: np.ndarray, thr: float = 0.6) -> list[tuple[float, float, float, float, float]]:
    """Face boxes (conf, x0, y0, x1, y1) normalised 0..1, biggest first. Works on colour and on monochrome."""
    from PIL import Image
    c = np.clip(np.asarray(c, np.float32)[..., :3], 0, 1)
    im = Image.fromarray((c * 255 + 0.5).astype(np.uint8)).resize((320, 240), Image.BILINEAR)
    x = np.asarray(im, np.float32)[:, :, ::-1]
    x = (x - 127.0) / 128.0
    sess = _session("face")
    sc, bx = sess.run(None, {sess.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0:2]
    sc = sc[0]
    conf = np.exp(sc[:, 1]) / np.exp(sc).sum(1)
    out = []
    for i in np.where(conf > thr)[0]:
        x0, y0, x1, y1 = bx[0][i]
        out.append((float(conf[i]), float(np.clip(x0, 0, 1)), float(np.clip(y0, 0, 1)), float(np.clip(x1, 0, 1)), float(np.clip(y1, 0, 1))))
    out.sort(key=lambda t: -(t[3] - t[1]) * (t[4] - t[2]))
    # drop duplicates (UltraFace fires a few anchors per face)
    kept = []
    for b in out:
        if all(abs(b[1] - k[1]) > 0.04 or abs(b[2] - k[2]) > 0.04 for k in kept):
            kept.append(b)
    return kept[:8]


def _face_luma(c: np.ndarray, boxes) -> float:
    """Mean luminance of the biggest face box: near zero means a true silhouette with no visible skin."""
    H, W = c.shape[:2]
    y = 0.299 * c[..., 0] + 0.587 * c[..., 1] + 0.114 * c[..., 2]
    for conf, x0, y0, x1, y1 in boxes:
        ix0, iy0, ix1, iy1 = int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)
        if ix1 - ix0 >= 6 and iy1 - iy0 >= 6:
            h, w = iy1 - iy0, ix1 - ix0
            cy0, cy1 = iy0 + h // 4, iy1 - h // 4
            cx0, cx1 = ix0 + w // 4, ix1 - w // 4
            return float(y[cy0:cy1, cx0:cx1].mean())
    return 1.0


def _face_seed(c: np.ndarray, boxes, model_skin: np.ndarray) -> np.ndarray:
    """Skin seed from a detected face: the model's own skin inside the box, else a face-oval tone region."""
    H, W = c.shape[:2]
    seed = np.zeros((H, W), np.float32)
    y = 0.299 * c[..., 0] + 0.587 * c[..., 1] + 0.114 * c[..., 2]
    for conf, x0, y0, x1, y1 in boxes:
        ix0, iy0, ix1, iy1 = int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)
        if ix1 - ix0 < 4 or iy1 - iy0 < 4:
            continue
        box_skin = model_skin[iy0:iy1, ix0:ix1]
        if float((box_skin > 0.5).mean()) > 0.05:
            seed[iy0:iy1, ix0:ix1] = np.maximum(seed[iy0:iy1, ix0:ix1], box_skin)
            continue
        # monochrome / blown highlights: an oval over the face, minus the dark features (eyes, brows, mouth)
        yy, xx = np.mgrid[iy0:iy1, ix0:ix1]
        cy, cx = (iy1 - iy0) / 2.0, (ix1 - ix0) / 2.0
        ry, rx = (iy1 - iy0) * 0.46, (ix1 - ix0) * 0.40
        oval = (((yy - iy0 - cy) / ry) ** 2 + ((xx - ix0 - cx) / rx) ** 2) <= 1.0
        tone = y[iy0:iy1, ix0:ix1]
        med = float(np.median(tone))
        keep = oval & (tone > 0.55 * med)
        seed[iy0:iy1, ix0:ix1] = np.maximum(seed[iy0:iy1, ix0:ix1], keep.astype(np.float32) * 0.75)
    return seed
