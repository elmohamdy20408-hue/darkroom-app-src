"""Project list: which photos were opened, what was open last, and a per-photo mirror of the edit state.

Edits are also written beside each photo (persist.py, <name>.darkroom.json). This module adds
 - a recent-projects list in %APPDATA%\\ElmohamdyDarkroom (or ~/.elmohamdy-darkroom) shown again on launch,
 - a mirror copy of each edit state in that folder, used when the photo's own folder is read-only or the sidecar is gone.
Nothing here deletes anything; removing a project from the list only forgets the list entry (edits and photo stay).
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

MAX_RECENT = 200


def store_dir() -> Path:
    base = os.environ.get("APPDATA")
    d = Path(base) / "ElmohamdyDarkroom" if base else Path.home() / ".elmohamdy-darkroom"
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / "edits").mkdir(exist_ok=True)
        probe = d / ".w"; probe.write_text("1"); probe.unlink()
        return d
    except OSError:  # unwritable (locked-down profile): fall back to a folder in the temp dir, never fail silently
        d = Path(tempfile.gettempdir()) / "ElmohamdyDarkroom"
        d.mkdir(parents=True, exist_ok=True); (d / "edits").mkdir(exist_ok=True)
        return d


def _list_file() -> Path:
    return store_dir() / "projects.json"


def _read() -> dict:
    try:
        d = json.loads(_list_file().read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return d
    except Exception:
        pass
    return {"items": [], "last": None}


def _write(d: dict):
    f = _list_file()
    fd, tmp = tempfile.mkstemp(prefix="projects.", dir=str(f.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, indent=1, ensure_ascii=False)
    os.replace(tmp, f)


def add(path: str, make_last: bool = True):
    path = os.path.abspath(str(path))
    d = _read()
    items = [i for i in d["items"] if i.get("path") != path]
    items.insert(0, {"path": path, "opened": time.strftime("%Y-%m-%d %H:%M:%S")})
    d["items"] = items[:MAX_RECENT]
    if make_last:
        d["last"] = path
    _write(d)


def recent(limit: int = 60, only_existing: bool = True) -> list[str]:
    out = []
    for i in _read()["items"]:
        p = i.get("path")
        if p and (not only_existing or os.path.isfile(p)):
            out.append(p)
        if len(out) >= limit:
            break
    return out


def last_open() -> str | None:
    p = _read().get("last")
    return p if p and os.path.isfile(p) else None


def forget(path: str):
    """Remove a list entry only (photo and edits are untouched)."""
    path = os.path.abspath(str(path))
    d = _read(); d["items"] = [i for i in d["items"] if i.get("path") != path]
    if d.get("last") == path: d["last"] = None
    _write(d)


def mirror_path(photo: str) -> Path:
    h = hashlib.sha1(os.path.abspath(str(photo)).encode("utf-8")).hexdigest()[:20]
    return store_dir() / "edits" / (h + ".json")


def write_mirror(photo: str, state: dict):
    t = mirror_path(photo)
    fd, tmp = tempfile.mkstemp(prefix="m.", dir=str(t.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(state, h, indent=1, sort_keys=True)
    os.replace(tmp, t)


def read_mirror(photo: str) -> dict | None:
    try:
        s = json.loads(mirror_path(photo).read_text(encoding="utf-8"))
        return s if s.get("format") == "elmohamdy-darkroom-edits" else None
    except Exception:
        return None
