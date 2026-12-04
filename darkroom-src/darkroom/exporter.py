"""Export pipeline: input normalization (orientation + ICC), naming, resize,
format/quality, sanitized metadata, atomic no-overwrite writes.

Pure logic lives here so it is fully testable headless; the dialog in
darkroom/gui only collects choices into an ExportPlan and calls export_one().

Honest scope (v1):
- Output color space is sRGB and we MEAN it: every input is normalized first
  (normalize_input). sRGB-tagged input passes through; other tagged spaces
  (Adobe RGB, Display P3, ...) are converted to sRGB via littlecms (PIL
  ImageCms); an unreadable/unsupported profile raises UnsupportedColorSpace
  instead of silently mislabeling; untagged input is assumed sRGB and the
  receipt says so.
- EXIF orientation is baked into pixels at load (exif_transpose), never left
  as a flag the export could double-apply.
- Metadata copy-back is a SANITIZED subset (make/model/date/exposure): no
  embedded thumbnail (PIL tobytes() drops IFD1), orientation reset to 1,
  pixel dimensions updated to the export size, GPS location stripped unless
  the caller explicitly opts in (include_gps).
- Existing files are never overwritten, never raced, and never seen partial:
  the image is written to a completed temp file in the destination folder,
  then published with os.link(), which fails loudly on collision (EEXIST)
  instead of overwriting; the temp is then unlinked. Direct destination
  writing is NOT used, so no reader can observe a half-written export under
  its final name.
"""
from __future__ import annotations

import io
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

SUPPORTED_FORMATS = ("JPEG", "PNG")

# EXIF tag ids
_ORIENTATION = 0x0112
_GPS_IFD = 0x8825
_EXIF_IFD = 0x8769
_PIXEL_X = 0xA002
_PIXEL_Y = 0xA003
# main-IFD tags we keep on copy-back (identity + timestamp only)
_SAFE_MAIN = (0x010F, 0x0110, 0x0132)          # Make, Model, DateTime


class UnsupportedColorSpace(Exception):
    """Input carries an ICC profile we cannot read or convert; refuse rather
    than mislabel the output as sRGB."""


_srgb_profile = None
_srgb_bytes = None


def _srgb():
    global _srgb_profile, _srgb_bytes
    if _srgb_profile is None:
        _srgb_profile = ImageCms.createProfile("sRGB")
        _srgb_bytes = ImageCms.ImageCmsProfile(_srgb_profile).tobytes()
    return _srgb_profile


def srgb_icc_bytes() -> bytes:
    _srgb()
    return _srgb_bytes


def normalize_input(img: Image.Image) -> tuple[Image.Image, dict]:
    """Bake orientation and convert to sRGB. Returns (image, info)."""
    img = ImageOps.exif_transpose(img)          # bakes EXIF orientation into pixels
    icc = img.info.get("icc_profile")
    if not icc:
        return img.convert("RGB"), {"input_profile": None, "converted": False, "assumed_srgb": True}
    try:
        prof = ImageCms.getOpenProfile(io.BytesIO(icc))
        name = ImageCms.getProfileName(prof).strip()
    except Exception as e:
        raise UnsupportedColorSpace(f"unreadable ICC profile: {e}") from e
    if "srgb" in name.lower():
        return img.convert("RGB"), {"input_profile": name, "converted": False, "assumed_srgb": False}
    try:
        out = ImageCms.profileToProfile(img.convert("RGB"), prof, _srgb(), outputMode="RGB")
    except Exception as e:
        raise UnsupportedColorSpace(f"cannot convert profile '{name}' to sRGB: {e}") from e
    return out, {"input_profile": name, "converted": True, "assumed_srgb": False}


@dataclass
class ExportPlan:
    folder: str
    name_template: str = "{name}-edit"     # tokens: {name} {date} {seq}
    fmt: str = "JPEG"                       # JPEG | PNG
    quality: int = 90                       # JPEG only, 1-100
    resize_long_edge: int | None = None     # pixels; None = original size
    include_exif: bool = True               # sanitized subset, JPEG only
    include_gps: bool = False               # location: explicit opt-in only
    sequence_start: int = 1
    fit: str = ""                           # "" | ig_portrait (1080x1350) | ig_square (1080x1080) | ig_story (1080x1920)
    fit_mode: str = "crop"                  # crop (fill the frame, centre crop) | pad (whole photo, white borders)
    screen_sharpen: bool = False            # light output sharpening for phone screens (after the resize)


FIT_SIZES = {"ig_portrait": (1080, 1350), "ig_square": (1080, 1080), "ig_story": (1080, 1920)}


def fit_to(img: Image.Image, fit: str, mode: str = "crop") -> Image.Image:
    """Instagram-ready frame. crop: centre-crop to the frame's aspect ratio, then scale to the frame (a photo smaller than the
    frame is scaled up to it). pad: the whole photo on a white canvas of the frame size (scaled down only)."""
    if fit not in FIT_SIZES:
        return img
    tw, th = FIT_SIZES[fit]
    if mode == "pad":
        r = min(tw / img.width, th / img.height, 1.0)
        im = img.resize((max(1, round(img.width * r)), max(1, round(img.height * r))), Image.LANCZOS) if r < 1.0 else img
        canvas = Image.new("RGB", (tw, th), (255, 255, 255))
        canvas.paste(im, ((tw - im.width) // 2, (th - im.height) // 2))
        return canvas
    ar = tw / th
    if img.width / img.height > ar:
        nw = round(img.height * ar); x = (img.width - nw) // 2; img = img.crop((x, 0, x + nw, img.height))
    else:
        nh = round(img.width / ar); y = (img.height - nh) // 2; img = img.crop((0, y, img.width, y + nh))
    if img.size != (tw, th):
        img = img.resize((tw, th), Image.LANCZOS)   # exact frame size; a smaller photo is scaled up (Lanczos)
    return img


def screen_sharpen(img: Image.Image) -> Image.Image:
    from PIL import ImageFilter
    return img.filter(ImageFilter.UnsharpMask(radius=0.8, percent=55, threshold=2))


def _safe_part(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "-", s).strip().strip(".")
    return s or "photo"


def render_name(template: str, photo_path: str, seq: int, when: datetime | None = None) -> str:
    stem = Path(photo_path).stem
    when = when or datetime.now()
    name = (template
            .replace("{name}", stem)
            .replace("{date}", when.strftime("%Y-%m-%d"))
            .replace("{seq}", str(seq)))
    return _safe_part(name)


def resize_for(img: Image.Image, long_edge: int | None) -> Image.Image:
    if not long_edge or long_edge <= 0:
        return img
    cur = max(img.size)
    if cur <= long_edge:
        return img                      # never upscale on export
    r = long_edge / cur
    return img.resize((max(1, round(img.width * r)), max(1, round(img.height * r))), Image.LANCZOS)


def _sanitized_exif(source_path: str, out_size: tuple[int, int], include_gps: bool) -> bytes | None:
    """Build a minimal, truthful EXIF block from the original: identity +
    exposure info only, orientation normalized, dimensions of THIS export,
    no thumbnail (PIL tobytes drops IFD1), GPS only when explicitly allowed."""
    try:
        with Image.open(source_path) as src:
            src_exif = src.getexif()
            if not src_exif:
                return None
            exif = Image.Exif()
            for tag in _SAFE_MAIN:
                if tag in src_exif:
                    exif[tag] = src_exif[tag]
            exif[_ORIENTATION] = 1                    # pixels are already transposed
            try:
                ifd = src_exif.get_ifd(_EXIF_IFD)
            except Exception:
                ifd = {}
            new_ifd = {k: v for k, v in ifd.items()
                       if k in (0x8827, 0x829A, 0x829D, 0x8822, 0x9003, 0x920A, 0xA434)}
            # ISO, ExposureTime, FNumber, ExposureProgram, DateTimeOriginal, FocalLength, LensModel
            new_ifd[_PIXEL_X] = out_size[0]
            new_ifd[_PIXEL_Y] = out_size[1]
            if new_ifd:
                exif.get_ifd(_EXIF_IFD).update(new_ifd)
            if include_gps:
                try:
                    gps = src_exif.get_ifd(_GPS_IFD)
                    if gps:
                        exif.get_ifd(_GPS_IFD).update(dict(gps))
                except Exception:
                    pass
            # GPS stays absent otherwise: a fresh Exif never carries IFD1 thumbnail
            return exif.tobytes()
    except Exception:
        return None


def _save_exclusive(img: Image.Image, base_path: Path, fmt: str, kwargs: dict,
                    max_tries: int = 1000) -> Path:
    """Publish a completed temp file under a fresh name, atomically and
    without overwrite: os.link() creates the final name in one filesystem op
    and raises FileExistsError on any collision, so an existing export can
    never be overwritten or raced, and no reader ever sees a partial file
    under the final name. A failed write removes only our own temp."""
    import tempfile as _tf
    tmp_fd, tmp_name = _tf.mkstemp(prefix=base_path.name + ".tmp-", dir=str(base_path.parent))
    try:
        with os.fdopen(tmp_fd, "wb") as f:
            img.save(f, format=fmt, **kwargs)
        for n in range(max_tries):
            candidate = base_path if n == 0 else base_path.with_name(
                f"{base_path.stem}-{n}{base_path.suffix}")
            try:
                os.link(tmp_name, candidate)         # atomic publish, EEXIST-safe
                return candidate
            except FileExistsError:
                continue
        raise OSError(f"could not find a free name after {max_tries} tries near {base_path}")
    except BaseException:
        raise
    finally:
        try:
            os.unlink(tmp_name)                      # our temp, created by us
        except OSError:
            pass


def export_one(img: Image.Image, plan: ExportPlan, photo_path: str, seq: int = 1,
               when: datetime | None = None, source_path: str | None = None) -> dict:
    """Write one already-sRGB image per the plan. Returns a receipt dict."""
    if plan.fmt not in SUPPORTED_FORMATS:
        raise ValueError(f"unsupported format: {plan.fmt}")
    out = img.convert("RGB")
    if plan.fit:
        out = fit_to(out, plan.fit, plan.fit_mode)
    else:
        out = resize_for(out, plan.resize_long_edge)
    if plan.screen_sharpen:
        out = screen_sharpen(out)
    ext = ".jpg" if plan.fmt == "JPEG" else ".png"
    base = Path(plan.folder) / (_safe_part(render_name(plan.name_template, photo_path, seq, when)) + ext)
    Path(plan.folder).mkdir(parents=True, exist_ok=True)
    kwargs: dict = {}
    if plan.fmt == "JPEG":
        kwargs["quality"] = max(1, min(100, int(plan.quality)))
        kwargs["icc_profile"] = srgb_icc_bytes()
        if plan.include_exif and source_path:
            ex = _sanitized_exif(source_path, out.size, plan.include_gps)
            if ex:
                kwargs["exif"] = ex
    else:
        kwargs["icc_profile"] = srgb_icc_bytes()
    target = _save_exclusive(out, base, plan.fmt, kwargs)
    return {
        "path": str(target),
        "size": [out.width, out.height],
        "bytes": target.stat().st_size,
        "format": plan.fmt,
        "quality": plan.quality if plan.fmt == "JPEG" else None,
        "exif_copied": bool(kwargs.get("exif")),
        "gps_included": bool(plan.include_gps and kwargs.get("exif")),
        "icc": "sRGB",
        "resized": out.size != img.size,
        "fit": plan.fit or None,
    }
