"""Entry point for development runs and the Windows packaged build.

Optional QA hooks (inert unless a DARKROOM_SMOKE_* env var is set; added by Windows QA lane):
  DARKROOM_SMOKE_OPEN=<image>   open this photo ~2.5s after the window shows
  DARKROOM_SMOKE_SIZE=WxH       resize main window
  DARKROOM_SMOKE_EXPORT=<file>  render with current settings and save full-res
  DARKROOM_SMOKE_STATUS=<json>  write what happened
  DARKROOM_SMOKE_QUIT_AFTER=<s> quit event loop after N seconds (exit 0)
"""
import json, os, sys, traceback
from pathlib import Path

# Running from a PyInstaller bundle: presets land beside the exe.
if getattr(sys, "frozen", False):
    base = Path(sys._MEIPASS)
else:
    base = Path(__file__).resolve().parent
sys.path.insert(0, str(base))

if "--list-models" in sys.argv:
    # Frozen proof: list what the packaged app actually carries - the five learned models, the shadow
    # overlay set and the presets - and fail if any of them is missing or the count is wrong.
    _a = sys.argv
    _out = _a[_a.index("--out") + 1] if "--out" in _a else ""
    _want = {
        "mobile_sam_image_encoder.onnx": 28157093,
        "sam_mask_decoder_single.onnx": 16501323,
        "selfie_multiclass_256x256.onnx": 16454477,
        "version-RFB-320.onnx": 1270727,
        "skyseg.onnx": 175997079,
    }
    _mdir = Path(base) / "darkroom" / "models"
    _found = {}
    for _n in _want:
        _p = _mdir / _n
        _found[_n] = _p.stat().st_size if _p.is_file() else None
    # Shadow overlays: darkroom.shadows resolves its set next to its own module inside the bundle.
    _shadow_dir = ""
    try:
        from darkroom import shadows as _shadows
        _shadow_ids = _shadows.list_ids()
        _shadow_dir = str(_shadows.shadow_dir())
    except Exception:
        _shadow_ids = []
    # Presets: the same library files the window loads (series-*.json and library-*.json).
    try:
        import darkroom as _dr
        _plib = Path(_dr.__file__).resolve().parents[1] / "presets_lib"
    except Exception:
        _plib = Path(base) / "presets_lib"
    _presets = 0
    for _pat in ("series-*.json", "library-*.json"):
        for _f in sorted(_plib.glob(_pat)):
            try:
                _presets += len(json.loads(_f.read_text(encoding="utf-8")).get("presets") or [])
            except Exception:
                pass
    _want_shadows, _want_presets = 53, 300
    _models_ok = all(_found[_n] == _want[_n] for _n in _want)
    _res = {"frozen": bool(getattr(sys, "frozen", False)), "modelsDir": str(_mdir), "models": _found,
            "shadowOverlays": len(_shadow_ids), "shadowDir": _shadow_dir,
            "presets": _presets, "presetsDir": str(_plib),
            "ok": _models_ok and len(_shadow_ids) == _want_shadows and _presets == _want_presets}
    _txt = json.dumps(_res, indent=1)
    if _out:
        Path(_out).write_text(_txt, encoding="utf-8")
    print(_txt)
    raise SystemExit(0 if _res["ok"] else 3)

from darkroom.gui.app import main


def _smoke_main():
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from darkroom.gui import app as A
    from darkroom import lrrender
    try:
        import scipy.ndimage as _nd, scipy as _sp
        _blur = "scipy " + _sp.__version__
    except ImportError:
        _blur = "PIL fallback (scipy missing)"
    status = {"blur_backend": _blur, "frozen": bool(getattr(sys, "frozen", False)), "python": sys.version.split()[0],
              "presets_dir": str(A.PRESETS_DIR), "presets_dir_exists": A.PRESETS_DIR.is_dir(), "steps": []}
    qa = QApplication(sys.argv)
    qa.setStyleSheet(A.QSS)
    w = A.MainWindow()
    size = os.environ.get("DARKROOM_SMOKE_SIZE")
    if size:
        ww, hh = (int(x) for x in size.lower().split("x")); w.resize(ww, hh)
    w.show()

    def write():
        p = os.environ.get("DARKROOM_SMOKE_STATUS")
        if p:
            Path(p).write_text(json.dumps(status, indent=2), encoding="utf-8")

    def step():
        try:
            img = os.environ.get("DARKROOM_SMOKE_OPEN")
            if img:
                w.open_image(img); status["steps"].append("opened " + os.path.basename(img))
                status["source_size"] = [w.source.width, w.source.height]
            out = os.environ.get("DARKROOM_SMOKE_EXPORT")
            if out and w.source is not None:
                s = w.effective_settings()
                r = lrrender.render(w.source, s) if s else w.source
                r.save(out, quality=95) if out.lower().endswith((".jpg", ".jpeg")) else r.save(out)
                status["export"] = {"path": out, "size": [r.width, r.height], "bytes": os.path.getsize(out)}
                status["steps"].append("exported")
            status["window"] = [w.width(), w.height()]
            status["ok"] = True
        except Exception:
            status["ok"] = False; status["error"] = traceback.format_exc()
        write()

    QTimer.singleShot(2500, step)
    q = float(os.environ.get("DARKROOM_SMOKE_QUIT_AFTER", "0") or 0)
    if q:
        QTimer.singleShot(int(q * 1000), qa.quit)
    rc = qa.exec()
    return 3 if status.get("ok") is False else rc


if __name__ == "__main__":
    if any(k.startswith("DARKROOM_SMOKE_") for k in os.environ):
        raise SystemExit(_smoke_main())
    raise SystemExit(main())

