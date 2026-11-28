# Raise the CI desktop resolution for the real-input GUI flow (run104: desktop was 1024x768, Darkroom window 1152x749 at L8, value boxes beyond x=1023).
# Documented basis: Win32 EnumDisplaySettingsW / ChangeDisplaySettingsExW (Microsoft docs), same approach as the Qt Squish KB set_res.py. DYNAMIC change only (flags 0,
# no CDS_UPDATEREGISTRY: not persisted, the VM is discarded after the job). Lists every supported mode first, tests with CDS_TEST, applies the smallest sufficient one.
# Usage: python display_mode.py <evidence_dir> [min_w min_h]    Exit 0 always; the result is in aa-display-mode.json (the GUI flow's geometry step is the gate).
import sys, os, json, ctypes
from ctypes import wintypes
CANDIDATES = [(1280, 800), (1280, 1024), (1440, 900), (1600, 900), (1680, 1050), (1600, 1200), (1920, 1080), (1920, 1200)]
def pick_mode(modes, min_w, min_h, candidates=CANDIDATES):
    """modes: iterable of (w, h, bpp). Returns the smallest-area candidate (w,h) that is in modes at 32 bpp and >= min size, else None."""
    have = {(w, h) for (w, h, bpp) in modes if bpp == 32}
    ok = [c for c in candidates if c in have and c[0] >= min_w and c[1] >= min_h]
    return min(ok, key=lambda c: (c[0] * c[1], c)) if ok else None
class DEVMODEW(ctypes.Structure):
    _fields_ = [('dmDeviceName', wintypes.WCHAR * 32), ('dmSpecVersion', wintypes.WORD), ('dmDriverVersion', wintypes.WORD), ('dmSize', wintypes.WORD),
                ('dmDriverExtra', wintypes.WORD), ('dmFields', wintypes.DWORD), ('dmPositionX', ctypes.c_int32), ('dmPositionY', ctypes.c_int32),
                ('dmDisplayOrientation', wintypes.DWORD), ('dmDisplayFixedOutput', wintypes.DWORD), ('dmColor', ctypes.c_short), ('dmDuplex', ctypes.c_short),
                ('dmYResolution', ctypes.c_short), ('dmTTOption', ctypes.c_short), ('dmCollate', ctypes.c_short), ('dmFormName', wintypes.WCHAR * 32),
                ('dmLogPixels', wintypes.WORD), ('dmBitsPerPel', wintypes.DWORD), ('dmPelsWidth', wintypes.DWORD), ('dmPelsHeight', wintypes.DWORD),
                ('dmDisplayFlags', wintypes.DWORD), ('dmDisplayFrequency', wintypes.DWORD), ('dmICMMethod', wintypes.DWORD), ('dmICMIntent', wintypes.DWORD),
                ('dmMediaType', wintypes.DWORD), ('dmDitherType', wintypes.DWORD), ('dmReserved1', wintypes.DWORD), ('dmReserved2', wintypes.DWORD),
                ('dmPanningWidth', wintypes.DWORD), ('dmPanningHeight', wintypes.DWORD)]
CDS_TEST = 0x2; DISP_CHANGE_SUCCESSFUL = 0; ENUM_CURRENT = -1
DM_PELSWIDTH, DM_PELSHEIGHT, DM_BITSPERPEL = 0x80000, 0x100000, 0x40000
def main(ev, min_w=1280, min_h=800):
    u = ctypes.windll.user32; res = dict(requested_min=[min_w, min_h])
    def metrics(): return [int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1))]
    res['before'] = metrics()
    dm = DEVMODEW(); dm.dmSize = ctypes.sizeof(DEVMODEW)
    cur = u.EnumDisplaySettingsW(None, ENUM_CURRENT, ctypes.byref(dm)); res['current_enum_ok'] = bool(cur)
    res['current'] = [int(dm.dmPelsWidth), int(dm.dmPelsHeight), int(dm.dmBitsPerPel), int(dm.dmDisplayFrequency)]
    modes = []; i = 0
    while True:
        m = DEVMODEW(); m.dmSize = ctypes.sizeof(DEVMODEW)
        if not u.EnumDisplaySettingsW(None, i, ctypes.byref(m)): break
        modes.append((int(m.dmPelsWidth), int(m.dmPelsHeight), int(m.dmBitsPerPel))); i += 1
    res['modes'] = sorted(set(modes)); res['mode_count'] = len(res['modes'])
    choice = pick_mode(modes, min_w, min_h); res['choice'] = choice
    if choice and metrics()[0] >= min_w and metrics()[1] >= min_h:
        res['action'] = 'already sufficient'
    elif choice:
        t = DEVMODEW(); t.dmSize = ctypes.sizeof(DEVMODEW); u.EnumDisplaySettingsW(None, ENUM_CURRENT, ctypes.byref(t))
        t.dmPelsWidth, t.dmPelsHeight, t.dmBitsPerPel = choice[0], choice[1], 32; t.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_BITSPERPEL
        test = u.ChangeDisplaySettingsExW(None, ctypes.byref(t), None, CDS_TEST, None); res['cds_test'] = int(test)
        if test == DISP_CHANGE_SUCCESSFUL:
            res['cds_apply'] = int(u.ChangeDisplaySettingsExW(None, ctypes.byref(t), None, 0, None))
            import time; time.sleep(3)
        res['action'] = 'applied' if res.get('cds_apply') == 0 else 'not applied'
    else: res['action'] = 'no sufficient supported mode listed'
    res['after'] = metrics()
    try:
        from PIL import ImageGrab; res['grab_size'] = list(ImageGrab.grab().size)
    except Exception as e: res['grab_err'] = repr(e)[:80]
    os.makedirs(ev, exist_ok=True); json.dump(res, open(os.path.join(ev, 'aa-display-mode.json'), 'w'), indent=1); print(json.dumps(res)); return 0
if __name__ == '__main__':
    a = sys.argv; sys.exit(main(a[1], *(int(x) for x in a[2:4])))
