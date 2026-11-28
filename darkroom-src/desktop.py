"""Windows desktop shortcut (Desktop\\Darkroom.lnk) and taskbar identity. No-ops elsewhere."""
from __future__ import annotations

import os
import subprocess
import sys

APP_ID = "Elmohamdy.Darkroom.1"
LNK_NAME = "Darkroom.lnk"


def set_app_id():
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def exe_path() -> str:
    return sys.executable if getattr(sys, "frozen", False) else ""


def desktop_dir() -> str:
    ps = os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
    try:  # honours OneDrive-redirected desktops
        out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True, timeout=8, creationflags=0x08000000).stdout.strip()
        if out and os.path.isdir(out):
            return out
    except Exception:
        pass
    return ps


def marker_path() -> str:
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "ElmohamdyDarkroom", "shortcut-created.txt")


def create_shortcut(target: str | None = None, desktop: str | None = None) -> str:
    """Create the .lnk. Returns its path; raises RuntimeError on failure."""
    if sys.platform != "win32":
        raise RuntimeError("desktop shortcuts are Windows only")
    target = target or exe_path()
    if not target:
        raise RuntimeError("shortcut needs the packaged exe")
    desktop = desktop or desktop_dir()
    lnk = os.path.join(desktop, LNK_NAME)
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:DR_LNK);"
              "$s.TargetPath=$env:DR_TARGET;$s.WorkingDirectory=(Split-Path $env:DR_TARGET);"
              "$s.IconLocation=$env:DR_TARGET+',0';$s.Description='Elmohamdy Darkroom';$s.Save()")
    env = dict(os.environ, DR_LNK=lnk, DR_TARGET=target)
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env, capture_output=True, text=True,
                       timeout=15, creationflags=0x08000000)
    if r.returncode != 0 or not os.path.isfile(lnk):
        raise RuntimeError((r.stderr or r.stdout or "powershell failed").strip()[:200])
    return lnk


def _first_run_worker():
    mk = marker_path()
    try:
        lnk = create_shortcut()
        os.makedirs(os.path.dirname(mk), exist_ok=True)
        open(mk, "w").write(lnk)
    except Exception:
        pass


def first_run_shortcut():
    """Create the shortcut once, silently, the first time the packaged app runs. It runs in a background thread
    (PowerShell can take seconds), so start-up is never blocked. Never recreated if the user deletes it."""
    if sys.platform != "win32" or not exe_path():
        return None
    if os.path.exists(marker_path()):
        return None
    import threading
    t = threading.Thread(target=_first_run_worker, name="darkroom-shortcut", daemon=True)
    t.start()
    return t

