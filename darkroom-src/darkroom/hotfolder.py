"""hotfolder.py - folder watching for tether-style capture (feature batch B8).

HONEST SCOPE: this is a hot folder, not camera control. Camera software (or a
card copy) writes files into a folder; Darkroom notices new photos once they
have finished writing and adds them to the library. No camera SDK, no live
view, no shutter control. Polling (not OS events) so it works on network and
camera-tether drives alike; a file counts as ready when its size is non-zero
and unchanged across two polls.
"""
from __future__ import annotations

import os
import re

from . import rawio

from . import formats as _formats
IMAGE_EXTS = _formats.ALL_EXTS


def is_photo(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in IMAGE_EXTS and not name.startswith(".")


_RESERVED = frozenset({"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)})


def safe_session_name(name: str) -> str:
    """Folder-safe session name; raises ValueError when nothing usable remains
    or when the name is a Windows reserved device name (CON, NUL, COM1, ...)."""
    n = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(name)).strip().strip(".").strip()
    if not n:
        raise ValueError("empty session name")
    if n.split(".")[0].strip().upper() in _RESERVED:
        raise ValueError("'%s' is a reserved Windows name" % n)
    return n[:80]


def create_session(root: str, name: str) -> str:
    """Create <root>/<name> (never overwrites: an existing folder is reused) and return its path."""
    path = os.path.join(root, safe_session_name(name))
    os.makedirs(path, exist_ok=True)
    return path


class HotFolder:
    def __init__(self, folder: str, include_existing: bool = False):
        if not os.path.isdir(folder):
            raise NotADirectoryError(folder)
        self.folder = folder
        self._done: dict[str, tuple] = {}     # path -> (size, mtime_ns) when it was reported
        self._pending: dict[str, tuple] = {}  # path -> signature seen on the previous poll
        if not include_existing:
            for p in self._scan():
                sig = self._sig(p)
                if sig:
                    self._done[p] = sig

    def _scan(self) -> list[str]:
        try:
            names = sorted(os.listdir(self.folder))
        except OSError:
            return []
        return [os.path.join(self.folder, n) for n in names
                if is_photo(n) and os.path.isfile(os.path.join(self.folder, n))]

    @staticmethod
    def _sig(p: str):
        try:
            st = os.stat(p)
            return (st.st_size, st.st_mtime_ns)
        except OSError:
            return None

    def forget(self, path: str):
        """Make a path eligible again (e.g. it failed to load while still being written)."""
        self._done.pop(path, None)
        self._pending.pop(path, None)

    def poll(self) -> list[str]:
        """Return photo paths that are new OR were overwritten (size/mtime changed) and have
        stayed unchanged for two consecutive polls. Oldest first."""
        ready = []
        for p in self._scan():
            sig = self._sig(p)
            if sig is None or self._done.get(p) == sig:
                continue
            if sig[0] > 0 and self._pending.get(p) == sig:
                ready.append(p)
            else:
                self._pending[p] = sig
        for p in ready:
            self._done[p] = self._pending.pop(p)
        ready.sort(key=lambda p: (self._done[p][1], p))
        return ready
