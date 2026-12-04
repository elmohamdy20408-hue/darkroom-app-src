# PyInstaller spec - Elmohamdy Darkroom (Windows build)
# Build:  pyinstaller packaging/windows/ElmohamdyDarkroom.spec --noconfirm
# Output: dist/ElmohamdyDarkroom/ElmohamdyDarkroom.exe (one-folder mode)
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

# rawpy (RAW decode, R246): native libraw binaries + module data must be
# collected explicitly; PyInstaller has no built-in hook for rawpy.
rawpy_datas, rawpy_binaries, rawpy_hiddenimports = collect_all("rawpy")
heif_datas, heif_binaries, heif_hiddenimports = collect_all("pillow_heif")
# r272 AI select: onnxruntime native libs + the two MobileSAM ONNX models (downloaded hash-pinned by the CI script into darkroom/models/; not stored in git)
ort_datas, ort_binaries, ort_hiddenimports = collect_all("onnxruntime")
_models = _os.path.abspath(_os.path.join(SPECPATH, "..", "..", "darkroom", "models"))
# r281: the exe is never built without its models. A missing or wrong-sized model fails the build here,
# so a download or hash problem goes red instead of shipping an exe that cannot run the learned masks.
_REQUIRED_MODELS = {
    "mobile_sam_image_encoder.onnx": 28157093,
    "sam_mask_decoder_single.onnx": 16501323,
    "selfie_multiclass_256x256.onnx": 16454477,
    "version-RFB-320.onnx": 1270727,
    "skyseg.onnx": 175997079,
}
_missing = [n for n, sz in _REQUIRED_MODELS.items() if not _os.path.isfile(_os.path.join(_models, n)) or _os.path.getsize(_os.path.join(_models, n)) != sz]
if _missing:
    raise SystemExit("refusing to build without models: " + ", ".join(_missing))
model_datas = [(_models, "darkroom/models")]

a = Analysis(
    ["../../run_darkroom.py"],
    pathex=["../.."],
    binaries=rawpy_binaries + heif_binaries + ort_binaries,
    datas=_preset_datas() + [ ("../../THIRD-PARTY-NOTICES.txt", "."), ("../../darkroom/assets", "darkroom/assets")] + rawpy_datas + heif_datas + ort_datas + model_datas,
    hiddenimports=["scipy.ndimage"] + rawpy_hiddenimports + heif_hiddenimports + ort_hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pandas"],   # scipy is a HARD dependency (lrrender._blur), must be bundled
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ElmohamdyDarkroom",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon="darkroom.ico",          # windowed app, no console
    # icon="app.ico",       # TODO: ME logo .ico once Mahmoud's logo file is recovered
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="ElmohamdyDarkroom",
)


# Batch 1: also place THIRD-PARTY-NOTICES.txt at the dist folder root (next to
# the exe), not only inside the PyInstaller internal data directory.
import os as _os, shutil as _shutil
_root = _os.path.join(DISTPATH, "ElmohamdyDarkroom")
if _os.path.isdir(_root):
    _shutil.copy(_os.path.abspath(_os.path.join(SPECPATH, "..", "..", "THIRD-PARTY-NOTICES.txt")),
                 _os.path.join(_root, "THIRD-PARTY-NOTICES.txt"))
