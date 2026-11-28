# PyInstaller spec - Elmohamdy Darkroom PORTABLE (single-file exe, no installer, no setup).
# Build:  pyinstaller packaging/windows/ElmohamdyDarkroom-portable.spec --noconfirm
# Output: dist/ElmohamdyDarkroom-portable.exe  (one-file mode: the exe unpacks itself to a temp folder on every start)
from PyInstaller.utils.hooks import collect_all

block_cipher = None

# r262: ship presets_lib WITHOUT presets_lib/removed (archived curation records are not part of the app)
import os as _os
def _preset_datas():
    base = _os.path.abspath(_os.path.join(SPECPATH, "..", "..", "presets_lib")); out = []
    for root, dirs, files in _os.walk(base):
        rel = _os.path.relpath(root, base)
        if rel == "removed" or rel.startswith("removed" + _os.sep): continue
        for fn in files: out.append((_os.path.join(root, fn), _os.path.join("presets_lib", rel) if rel != "." else "presets_lib"))
    return out
rawpy_datas, rawpy_binaries, rawpy_hiddenimports = collect_all("rawpy")
heif_datas, heif_binaries, heif_hiddenimports = collect_all("pillow_heif")
# r272 AI select: onnxruntime native libs + the two MobileSAM ONNX models (downloaded hash-pinned by the CI script into darkroom/models/; not stored in git)
ort_datas, ort_binaries, ort_hiddenimports = collect_all("onnxruntime")
_models = _os.path.abspath(_os.path.join(SPECPATH, "..", "..", "darkroom", "models"))
model_datas = [(_models, "darkroom/models")] if _os.path.isdir(_models) else []

a = Analysis(
    ["../../run_darkroom.py"],
    pathex=["../.."],
    binaries=rawpy_binaries + heif_binaries + ort_binaries,
    datas=_preset_datas() + [ ("../../THIRD-PARTY-NOTICES.txt", "."), ("../../darkroom/assets", "darkroom/assets")] + rawpy_datas + heif_datas + ort_datas + model_datas,
    hiddenimports=["scipy.ndimage"] + rawpy_hiddenimports + heif_hiddenimports + ort_hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pandas"],
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="ElmohamdyDarkroom-portable",
    debug=False,
    strip=False,
    upx=False,              # no UPX: smaller start-up cost and fewer antivirus false positives
    runtime_tmpdir=None,
    console=False,
    icon="darkroom.ico",          # windowed app, no console
)
