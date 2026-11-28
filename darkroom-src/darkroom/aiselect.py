"""darkroom.aiselect - optional local "AI select" (click an object -> mask). Runs on this computer only.

Model: MobileSAM (Zhang et al., Apache-2.0) as two ONNX files (image encoder + single-mask decoder; third-party ONNX export,
see THIRD-PARTY-NOTICES.txt), run with onnxruntime (MIT) on the CPU. No image ever leaves the computer; nothing is downloaded at run time.

A result is stored in the mask spec as a small low-resolution logit map so the mask is resolution independent, survives
save/load and is re-sampled for preview and export:
    {"kind": "ai", "lr": <base64 of zlib(uint8 logits*8+128) of lh x lw>, "lw": int, "lh": int}
The map covers exactly the image (the padding of SAM's 1024 square is cropped away).
"""
from __future__ import annotations
import base64, os, sys, zlib, threading
import numpy as np

ENCODER = "mobile_sam_image_encoder.onnx"
DECODER = "sam_mask_decoder_single.onnx"
_LOCK = threading.Lock()
_SESS: dict = {}
_CACHE: dict = {}


def model_dir() -> str:
    cands = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cands.append(os.path.join(base, "darkroom", "models"))
    cands.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "models"))
    for c in cands:
        if os.path.isfile(os.path.join(c, ENCODER)) and os.path.isfile(os.path.join(c, DECODER)):
            return c
    return cands[-1]


def availability() -> tuple[bool, str]:
    try:
        import onnxruntime  # noqa: F401
    except Exception as e:  # pragma: no cover
        return False, "onnxruntime missing (%s)" % e.__class__.__name__
    d = model_dir()
    for f in (ENCODER, DECODER):
        if not os.path.isfile(os.path.join(d, f)):
            return False, "model file missing: " + f
    return True, "ok"


def _sessions():
    with _LOCK:
        if not _SESS:
            import onnxruntime as ort
            so = ort.SessionOptions(); so.log_severity_level = 3
            d = model_dir()
            _SESS["enc"] = ort.InferenceSession(os.path.join(d, ENCODER), so, providers=["CPUExecutionProvider"])
            _SESS["dec"] = ort.InferenceSession(os.path.join(d, DECODER), so, providers=["CPUExecutionProvider"])
        return _SESS["enc"], _SESS["dec"]


def _embed(rgb: np.ndarray):
    """rgb uint8 HxWx3 -> (embedding, resized (h, w)). The image is resized to 1024 on its long edge first (the working recipe)."""
    from PIL import Image
    H, W = rgb.shape[:2]
    key = (H, W, int(rgb[::17, ::13].astype(np.int64).sum()))
    if key in _CACHE:
        return _CACHE[key]
    s = 1024.0 / max(W, H)
    w, h = max(1, int(round(W * s))), max(1, int(round(H * s)))
    r = np.asarray(Image.fromarray(rgb).resize((w, h), Image.BILINEAR), dtype=np.float32)
    enc, _ = _sessions()
    emb = enc.run(None, {"input_image": r})[0]
    if len(_CACHE) > 3:
        _CACHE.clear()
    _CACHE[key] = (emb, (h, w))
    return _CACHE[key]


def segment(rgb: np.ndarray, points: list[tuple[float, float]], labels: list[int] | None = None) -> dict:
    """points are (x, y) fractions 0..1 of the image; labels 1 = object, 0 = not object. Returns an "ai" spec (without op/invert)."""
    rgb = np.ascontiguousarray(rgb[..., :3], dtype=np.uint8)
    emb, (h, w) = _embed(rgb)
    _, dec = _sessions()
    labels = labels or [1] * len(points)
    pc = np.array([[[x * w, y * h] for x, y in points] + [[0.0, 0.0]]], dtype=np.float32)
    pl = np.array([list(map(float, labels)) + [-1.0]], dtype=np.float32)
    _m, _iou, low = dec.run(None, {"image_embeddings": emb, "point_coords": pc, "point_labels": pl,
                                   "mask_input": np.zeros((1, 1, 256, 256), np.float32), "has_mask_input": np.zeros(1, np.float32),
                                   "orig_im_size": np.array([h, w], np.float32)})
    lg = np.asarray(low)[0, 0]
    # low-res logits live on the padded 1024 square (scale 1/4): keep the valid top-left part
    lh, lw = int(np.ceil(h / 4.0)), int(np.ceil(w / 4.0))
    lg = lg[:lh, :lw]
    q = np.clip(np.round(lg * 8.0) + 128.0, 0, 255).astype(np.uint8)
    return {"kind": "ai", "lr": base64.b64encode(zlib.compress(q.tobytes(), 9)).decode("ascii"), "lw": lw, "lh": lh}


def _box(a: np.ndarray, r: int) -> np.ndarray:
    k = 2 * r + 1
    p = np.pad(a, ((r + 1, r), (r + 1, r)), mode="edge")
    c = p.cumsum(0).cumsum(1)
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / float(k * k)


def snap_to_image(m: np.ndarray, img: np.ndarray, strength: float) -> np.ndarray:
    """Pull a soft mask onto the image edges: sharpen it around 0.5, then a guided filter (He et al.) on the luminance. Plain numpy."""
    H, W = m.shape
    r = max(2, int(round(max(H, W) / 400.0)))
    g = np.asarray(img)[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    if g.max() > 1.5:
        g = g / 255.0
    h = np.clip((m - 0.5) * 3.0 + 0.5, 0.0, 1.0)
    mi, mm = _box(g, r), _box(h, r)
    a = (_box(g * h, r) - mi * mm) / (_box(g * g, r) - mi * mi + 1e-3)
    b = mm - a * mi
    out = np.clip(_box(a, r) * g + _box(b, r), 0.0, 1.0)
    st = float(np.clip(strength, 0.0, 1.0))
    return (m * (1.0 - st) + out * st).astype(np.float32)


def spec_to_mask(spec: dict, shape: tuple[int, int], img: np.ndarray | None = None) -> np.ndarray:
    """Decode an "ai" spec to a float32 0..1 mask of `shape` (H, W). ~1 px soft edge. Needs no model.
    Optional edge controls (absent = unchanged): "grow" -30..30 (+ expands, - contracts, in logit units / 2), "feather" 0..50 (softer edge),
    "snap" 0..1 (pull the edge onto the image's edges; needs `img`)."""
    from PIL import Image
    lw, lh = int(spec["lw"]), int(spec["lh"])
    q = np.frombuffer(zlib.decompress(base64.b64decode(spec["lr"])), dtype=np.uint8).reshape(lh, lw)
    lg = (q.astype(np.float32) - 128.0) / 8.0
    H, W = shape
    big = np.asarray(Image.fromarray(lg, mode="F").resize((W, H), Image.BILINEAR), dtype=np.float32)
    grow, feather = float(spec.get("grow", 0.0)), float(spec.get("feather", 0.0))
    slope = 0.75 / (1.0 + feather / 5.0)
    m = np.clip((big + grow * 0.5) * slope + 0.5, 0.0, 1.0).astype(np.float32)
    snap = float(spec.get("snap", 0.0))
    if snap > 0.0 and img is not None:
        m = snap_to_image(m, img, snap)
    return m
