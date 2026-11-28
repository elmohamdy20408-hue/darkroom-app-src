"""Non-destructive edit persistence via JSON sidecars.

The original photo file is NEVER modified. Every photo's edit state lives
beside it as ``<filename>.darkroom.json`` (e.g. ``IMG_01.jpg.darkroom.json``),
the same habit as Lightroom's XMP sidecars for non-catalog files.

Schema is versioned. A sidecar from a NEWER app version refuses to load
(returns None via ``load``'s strict=False path) instead of guessing, so a
future format can never be silently misread. ``crop_settings`` is part of v1
even when empty so the format survives the crop feature merge without a bump.

A Lightroom-compatible crs-XMP writer can sit next to ``save`` later; the
state dict this module produces is the single source both serializers use.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

FORMAT = "elmohamdy-darkroom-edits"
VERSION = 1
SUFFIX = ".darkroom.json"


class IncompatibleSidecar(Exception):
    """Raised by save() when an existing sidecar is corrupt or from a newer
    app version; autosave must never destroy edits it cannot read."""


def sidecar_path(photo_path: str | Path) -> Path:
    p = Path(photo_path)
    return p.with_name(p.name + SUFFIX)


def has_sidecar(photo_path: str | Path) -> bool:
    return sidecar_path(photo_path).is_file()


def make_state(base_settings: dict, crop_settings: dict | None = None,
               history: list | None = None, preset: str | None = None,
               photo_size: tuple[int, int] | None = None,
               history_keys: list | None = None,
               local: dict | None = None) -> dict:
    """Build the serializable edit-state dict (single source for any writer).

    ``history_keys`` is a parallel list of ``(key, args)`` per history entry:
    the stable, language-independent catalog key used for every decision
    (autosave guard, import-entry test, relabelling). Display text may be
    translated freely; the key is what round-trips through the sidecar.
    Legacy entries without a key keep their label and stay loadable.
    """
    keys = list(history_keys) if history_keys else []
    hist = []
    for i, entry in enumerate(history or []):
        # entries are (label, base) on R255d or (label, base, crop) after crop merges
        label = entry[0]
        base = dict(entry[1]) if len(entry) > 1 and entry[1] else {}
        crop = dict(entry[2]) if len(entry) > 2 and entry[2] else {}
        item = {"label": str(label), "base": base, "crop": crop}
        if i < len(keys):
            key, args = keys[i]
            if key is not None:
                item["key"] = str(key)
                item["args"] = [str(a) for a in (args or ())]
        hist.append(item)
    return {
        "format": FORMAT,
        "version": VERSION,
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "photo": {"size": list(photo_size)} if photo_size else {},
        "preset": preset,
        "base_settings": dict(base_settings or {}),
        "crop_settings": dict(crop_settings or {}),
        "local": {
            "gradients": list((local or {}).get("gradients") or []),
            "brushes": list((local or {}).get("brushes") or []),
            "spots": list((local or {}).get("spots") or []),
            "shadow": dict((local or {}).get("shadow") or {}),
        },
        "history": hist,
    }


def probe(photo_path: str | Path) -> tuple[str, dict | None]:
    """Classify the sidecar without changing anything.

    Returns ("absent", None) | ("ok", state) | ("corrupt", None) | ("newer", None).
    corrupt/newer must NEVER be auto-overwritten: they may hold edits a newer
    app wrote or a half-recovered file the user can still rescue.
    """
    target = sidecar_path(photo_path)
    if not target.is_file():
        return "absent", None
    try:
        state = json.loads(target.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return "corrupt", None
    if state.get("format") != FORMAT:
        return "corrupt", None
    if int(state.get("version", 0)) > VERSION:
        return "newer", None
    return "ok", state


def save(photo_path: str | Path, base_settings: dict, crop_settings: dict | None = None,
         history: list | None = None, preset: str | None = None,
         photo_size: tuple[int, int] | None = None, force: bool = False,
         history_keys: list | None = None, local: dict | None = None) -> Path:
    """Atomically write the sidecar (tmp file + replace; never a half-written file).

    Refuses to overwrite a corrupt or newer-version sidecar unless force=True:
    an autosave must never destroy edits it cannot read.
    """
    target = sidecar_path(photo_path)
    if not force:
        status, _ = probe(photo_path)
        if status in ("corrupt", "newer"):
            raise IncompatibleSidecar(f"refusing to overwrite {status} sidecar: {target}")
    state = make_state(base_settings, crop_settings, history, preset, photo_size,
                       history_keys, local)
    fd, tmp = tempfile.mkstemp(prefix=target.name + ".", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, sort_keys=True)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return target


def load(photo_path: str | Path, strict: bool = False) -> dict | None:
    """Read the sidecar. None when absent or from a newer/incompatible version.

    strict=True raises ValueError on a present-but-incompatible sidecar so a
    caller that must not lose edits can refuse loudly instead.
    """
    status, state = probe(photo_path)
    if status == "ok":
        return state
    if strict and status in ("corrupt", "newer"):
        raise ValueError(f"{status} sidecar: {sidecar_path(photo_path)}")
    return None


def apply_state(window, state: dict) -> int:
    """Restore a loaded state onto a MainWindow. Returns number of history entries.

    Only touches edit state (settings/history/undo); never the photo file.
    """
    window.base_settings = dict(state.get("base_settings") or {})
    window._current_preset = state.get("preset")
    window.crop_settings = dict(state.get("crop_settings") or {})
    window._history.clear()
    window.history_list.clear()
    if hasattr(window, "_history_keys"):
        window._history_keys.clear()
    n = 0
    for h in state.get("history") or []:
        window._history.append((h.get("label", "Edit"), dict(h.get("base") or {}), dict(h.get("crop") or {})))
        # key/args: legacy sidecars have neither -> (None, ()) so the stored
        # label keeps being shown and no decision ever depends on display text.
        key = h.get("key")
        args = tuple(str(a) for a in (h.get("args") or ())) if key else ()
        if hasattr(window, "_history_keys"):
            window._history_keys.append((key, args))
        window.history_list.addItem(str(h.get("label", "Edit")))
        n += 1
    if hasattr(window, "_retranslate_history"):
        window._retranslate_history()
    window._undo.clear()
    window.undo_btn.setEnabled(False)
    loc = state.get("local") or {}
    if hasattr(window, "local_gradients"):
        window.local_gradients = list(loc.get("gradients") or [])
        window.local_brushes = list(loc.get("brushes") or [])
        window.local_spots = list(loc.get("spots") or [])
    if hasattr(window, "_shadow_sync_ui"):
        window.shadow = dict(loc.get("shadow") or {})
        window._shadow_sync_ui()
    if hasattr(window, "_sync_sliders_from"):
        window._sync_sliders_from(window.base_settings)
    return n
