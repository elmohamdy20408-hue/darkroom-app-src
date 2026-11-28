"""darkroom.library - star ratings, pick/reject flags, library filters, and applying copied settings to other photos.

Ratings and flags live in ratings.json in the app data folder (projects.store_dir()), keyed by absolute photo path. The photo file and its
edit sidecar are never changed by rating or flagging. Applying copied adjustments to other photos writes only their edit sidecars
(persist.py), keeps each photo's own crop and local edits, and refuses to overwrite a corrupt or newer sidecar.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone

from . import persist, projects

FLAGS = ("", "pick", "reject")
FILTERS = ("all", "pick", "not_reject", "reject", "r1", "r2", "r3", "r4", "r5", "unrated")


def _file():
    return projects.store_dir() / "ratings.json"


_cache = {"sig": None, "data": None, "frozen": 0}


class snapshot:
    """with library.snapshot(): ... reads ratings.json once and answers every get/passes/label inside the block from memory, with no per-photo file stat
    (on Windows a file stat costs about 1.8 ms, which made a 5000-photo filter take 9 s even with the parse cache). Writes inside the block clear it as usual."""
    def __enter__(self):
        _read(); _cache["frozen"] += 1
        return self

    def __exit__(self, *a):
        _cache["frozen"] = max(0, _cache["frozen"] - 1)
        return False


def _sig():
    try:
        st = os.stat(_file())
        return (str(_file()), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(_file()), None, None)


def _read() -> dict:
    """Parsed ratings, cached in memory and re-read only when the file's path, mtime or size changed (so a filter over thousands of photos parses the file once, not once per photo).
    Callers that modify the result must go through _write; a cached dict is never handed out for mutation (a deep copy is made by _edit)."""
    if _cache["frozen"] and _cache["data"] is not None:
        return _cache["data"]
    sig = _sig()
    if _cache["sig"] == sig and _cache["data"] is not None:
        return _cache["data"]
    d = {"items": {}}
    try:
        x = json.loads(_file().read_text(encoding="utf-8"))
        if isinstance(x, dict) and isinstance(x.get("items"), dict):
            d = x
    except Exception:
        pass
    _cache["sig"], _cache["data"] = sig, d
    return d


def _edit() -> dict:
    import copy
    return copy.deepcopy(_read())


def _write(d: dict):
    f = _file()
    fd, tmp = tempfile.mkstemp(prefix="ratings.", dir=str(f.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, indent=1, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, f)
    _cache["sig"], _cache["data"] = None, None


def _key(path) -> str:
    return os.path.abspath(str(path))


def get(path) -> tuple[int, str]:
    e = _read()["items"].get(_key(path)) or {}
    r = int(e.get("rating", 0) or 0)
    fl = e.get("flag", "") or ""
    return (r if 0 <= r <= 5 else 0), (fl if fl in FLAGS else "")


def _apply(d: dict, path, field: str, value):
    k = _key(path); e = d["items"].setdefault(k, {})
    e[field] = value
    if not e.get("rating") and not e.get("flag"):
        d["items"].pop(k, None)


def set_rating(path, rating: int):
    set_ratings([path], rating)


def set_flag(path, flag: str):
    set_flags([path], flag)


def set_ratings(paths, rating: int):
    """Rate many photos with ONE read and ONE write."""
    rating = max(0, min(5, int(rating)))
    d = _edit()
    for p in paths:
        _apply(d, p, "rating", rating)
    _write(d)


def set_flags(paths, flag: str):
    """Flag many photos with ONE read and ONE write."""
    if flag not in FLAGS:
        raise ValueError("unknown flag %r" % (flag,))
    d = _edit()
    for p in paths:
        _apply(d, p, "flag", flag)
    _write(d)


def passes(path, flt: str) -> bool:
    r, fl = get(path)
    if flt == "all":
        return True
    if flt == "pick":
        return fl == "pick"
    if flt == "reject":
        return fl == "reject"
    if flt == "not_reject":
        return fl != "reject"
    if flt == "unrated":
        return r == 0
    if flt.startswith("r") and flt[1:].isdigit():
        return r >= int(flt[1:])
    raise ValueError("unknown filter %r" % (flt,))


def label(path) -> str:
    """Short text for a tile: stars and flag."""
    r, fl = get(path)
    return ("\u2605" * r) + (" PICK" if fl == "pick" else " REJECT" if fl == "reject" else "")


def paste_to(paths, clip: dict, label_text: str = "Applied copied adjustments") -> dict:
    """Write the copied global settings into each photo's sidecar without opening it. Returns {"done": [...], "skipped": [(path, reason)]}.
    Each photo keeps its own crop and local edits; the sidecar gets one history entry."""
    done, skipped = [], []
    for p in paths:
        try:
            status, st = persist.probe(p)
            if status in ("corrupt", "newer"):
                skipped.append((p, status + " sidecar")); continue
            st = st or {}
            old_hist = []
            for h in st.get("history") or []:
                old_hist.append((h.get("label", "Edit"), dict(h.get("base") or {}), dict(h.get("crop") or {})))
            keys = [(h.get("key"), tuple(h.get("args") or ())) for h in (st.get("history") or [])]
            crop = dict(st.get("crop_settings") or {})
            new_base = {k: v for k, v in clip.items() if not k.startswith("lens_")}
            new_base.update({k: v for k, v in (st.get("base_settings") or {}).items() if k.startswith("lens_")})   # a lens profile belongs to one photo, never copied
            old_hist.append((label_text, dict(new_base), dict(crop))); keys.append(("hist_paste_adj", ()))
            size = tuple(st.get("photo", {}).get("size") or ()) or None
            persist.save(p, new_base, crop, old_hist, None, size, history_keys=keys, local=st.get("local") or {})
            done.append(p)
        except Exception as e:  # one bad photo must not stop the others
            skipped.append((p, "%s: %s" % (e.__class__.__name__, str(e)[:80])))
    return {"done": done, "skipped": skipped}
