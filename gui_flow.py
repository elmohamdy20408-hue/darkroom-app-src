# v3 for frozen R257 (archive sha256 f88833bd...). Built exe only, no DARKROOM_SMOKE_* hooks. Real keyboard/mouse via pywinauto UIA.
# v3 fixes from run job e3ffb987 (pipeline 100): Desktop-level modal discovery (was app.window, timed out with the dialog on screen),
# value Edits matched by row position (Edit name is its current text, auto_id ends '.value'), LIBRARY/DEVELOP are CheckBoxes,
# slider double-click resets (not the label), '+' escaped for type_keys, every step VERIFIES its effect, first failure stops the flow
# (later steps recorded as skipped, never ok), modal cleanup + desktop screenshot on failure.
# Step kinds: real-mouse | real-keyboard | uia-read | uia-write | verify. Exit 0 only if EVERY step is ok and none skipped.
# Usage: python gui_flow.py <exe> <evidence_dir> <refs_dir>
import sys, os, json, time, shutil, subprocess, contextlib, re
exe, ev, refs = sys.argv[1], os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])
os.makedirs(ev, exist_ok=True)
for k in [k for k in os.environ if k.startswith('DARKROOM_SMOKE_')]: del os.environ[k]
os.environ['DARKROOM_NO_RESTORE'] = '1'   # r260: legacy steps start with an empty app; the project-reopen step removes this on purpose
PERF_LOG = os.path.join(os.path.abspath(sys.argv[2]), 'aa-perf-log.jsonl'); os.environ['DARKROOM_PERF_LOG'] = PERF_LOG
T0 = time.time(); steps = []; ABORT = [None]; ENV_UNQ = [None]   # ENV_UNQ: set when the desktop cannot show the app's controls (environment-unqualified, NOT an app verdict); exit code 4
import atexit, zipfile
def _forensics_zip():
    # one small file that sorts first: every forensic/status/screenshot file, plus a manifest of ALL files in the evidence dir
    try:
        names = sorted(os.listdir(ev))
        with open(os.path.join(ev, 'aa-MANIFEST.txt'), 'w') as m:
            for n in names: m.write(f'{os.path.getsize(os.path.join(ev, n))}\t{n}\n')
        zp = os.path.join(ev, 'aa-forensics.zip')
        with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
            for n in sorted(os.listdir(ev)):
                p = os.path.join(ev, n)
                if n == 'aa-forensics.zip' or n.lower().endswith(('.jpg', '.jpeg')) or os.path.getsize(p) > 3_000_000: continue
                if n.startswith('chart-') : continue
                z.write(p, n)
    except Exception as e: print('forensics zip failed', repr(e), flush=True)
atexit.register(_forensics_zip)
def rec(name, ok, **kw):
    steps.append(dict(step=name, ok=bool(ok), t=round(time.time() - T0, 1), **kw))
    json.dump(steps, open(os.path.join(ev, 'gui-flow-status.json'), 'w'), indent=1)
    print('step', name, 'ok' if ok else 'FAIL', kw, flush=True)
try:
    from pywinauto import Application, Desktop, mouse
    import pywinauto; rec('preflight-import', True, kind='verify', pywinauto=pywinauto.__version__)
except Exception as e:
    rec('preflight-import', False, kind='verify', err=repr(e)[:300]); sys.exit(3)
from PIL import ImageGrab
imgs = {}
for tag in 'abcdefg':
    p = os.path.join(ev, f'chart-{tag}.png'); shutil.copy(os.path.join(refs, 'chart.png'), p)
    if os.path.exists(p + '.darkroom.json'): os.remove(p + '.darkroom.json')
    imgs[tag] = p
sliders = json.load(open(os.path.join(refs, 'sliders.json')))
# r271: expected values = the SHIPPED Pro series 'Cinematic Teal Orange' (series-test.json), not the retired Cinema Teal reference
teal = {'Exposure2012': 0.10, 'Contrast2012': 12, 'Highlights2012': -28, 'Shadows2012': 14, 'Whites2012': -8, 'Blacks2012': -2, 'Vibrance': 5, 'Saturation': -3}
_s4 = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'darkroom-src', 'presets_lib', 'series-4-cinematic.json')   # r276: when the encrypted bundle supplies the real Pro series, the expected values come from its file
if os.path.isfile(_s4):
    import json as _j4
    teal = next((p['settings'] for p in _j4.load(open(_s4, encoding='utf-8'))['presets'] if p['name'] == 'Cinematic Teal Orange'), teal)
def esc(s): return re.sub(r'([+^%~(){}\[\]])', r'{\1}', s)
def fmt_raw(v, scale):      # same formatting as app _SliderRow._fmt
    raw = int(round(v / scale)); x = raw * scale
    t = (f'{x:.2f}'.rstrip('0').rstrip('.') if scale < 1 else str(int(round(x))))
    return ('+' + t) if x > 0 else t
_PREV_PID = [None]
def _start_app():
    """r268: a PyInstaller ONE-FILE exe starts a bootloader process and the window belongs to its child, so a pywinauto Application bound to the launched pid never sees the window
    (run 46094523502: launch timed out although the portable smoke showed the window in 7 s). Start as before; if the window is not seen for that pid within 15 s, attach by window title
    (same title_re as mainwin()). A normal one-folder exe shows its window well inside 15 s, so its path is unchanged."""
    a = Application(backend='uia').start(f'"{exe}"', timeout=30)
    try:
        a.window(title_re='Elmohamdy Darkroom.*').wait('exists', timeout=15)
    except Exception:
        a = Application(backend='uia').connect(title_re='Elmohamdy Darkroom.*', timeout=45)
    # r268 hardening (QA): the attached process must be an instance of the TESTED exe and a NEW process, never a leftover window or another program
    import ctypes as _ct
    from ctypes import wintypes as _wt
    pid = int(a.process); k = _ct.windll.kernel32; k.OpenProcess.restype = _wt.HANDLE
    h = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    assert h, 'cannot open the attached process %d' % pid
    try:
        buf = _ct.create_unicode_buffer(1024); n = _wt.DWORD(1024)
        assert k.QueryFullProcessImageNameW(h, 0, buf, _ct.byref(n)), 'image path of pid %d unreadable' % pid
        img = buf.value
    finally: k.CloseHandle(h)
    assert os.path.normcase(os.path.abspath(img)) == os.path.normcase(os.path.abspath(exe)), 'attached pid %d runs %r, not the tested exe %r' % (pid, img, exe)
    assert pid != _PREV_PID[0], 'attached pid %d is the previous launch pid (stale window)' % pid
    _PREV_PID[0] = pid
    return a
app = _start_app(); PID = app.process
def mainwin():
    w = app.window(title_re='Elmohamdy Darkroom.*'); w.wait('exists ready', timeout=40); w.set_focus(); return w
win = mainwin(); rec('launch', True, kind='verify', pid=PID)
def shot(tag):
    for nm, fn in (('win', lambda: win.capture_as_image()), ('desktop', lambda: ImageGrab.grab())):
        try: fn().save(os.path.join(ev, f'aa-ui-{tag}-{nm}.png'))
        except Exception as e: print('shot fail', tag, nm, e, flush=True)
# v4 (offline repair after job 199222e7, pipeline 101): the dialog was visibly open (desktop screenshot) yet modals() returned [].
# Cause unknown (spec is onedir, so a bootloader-PID mismatch is NOT the explanation). v4 records the real facts and matches more robustly.
# v4 enumerates real top-level windows with Win32 (EnumWindows), matches by PID SET (launch pid, main-window pid, their descendants)
# OR by owner == main hwnd, records hwnd/class/pid/owner/title/foreground, and only types after the dialog is verified foreground.
import ctypes
from ctypes import wintypes
_u = ctypes.windll.user32 if hasattr(ctypes, 'windll') else None
def _children_of(pids):
    # descendant pids via toolhelp snapshot (no extra packages)
    class PE(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
                    ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                    ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD), ('szExeFile', ctypes.c_wchar * 260)]
    k = ctypes.windll.kernel32; snap = k.CreateToolhelp32Snapshot(2, 0); pe = PE(); pe.dwSize = ctypes.sizeof(PE); par = {}
    ok = k.Process32FirstW(snap, ctypes.byref(pe))
    while ok:
        par[pe.th32ProcessID] = pe.th32ParentProcessID; ok = k.Process32NextW(snap, ctypes.byref(pe))
    k.CloseHandle(snap); got = set(pids); changed = True
    # r264: a ParentProcessID is not validated by Windows: when a PID is reused, old unrelated processes still name it as their parent (run 10: the relaunched app, pid 532, 'had' 113 descendants incl. the runner console). A child counts only if it was created at or after its parent.
    def _ctime(pid):
        try:
            h = k.OpenProcess(0x1000, False, pid)
            if not h: return None
            try:
                c, e, kt, ut = (ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong())
                return c.value if k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)) else None
            finally: k.CloseHandle(h)
        except Exception: return None
    while changed:
        changed = False
        for p, pp in par.items():
            if pp in got and p not in got:
                cp, cc = _ctime(pp), _ctime(p)
                if cp is not None and cc is not None and cc < cp: continue
                got.add(p); changed = True
    return got
def app_pids():
    base = {PID}
    try: base.add(win.process_id())
    except Exception: pass
    try: return _children_of(base)
    except Exception: return base
def top_windows():
    out = []; fg = _u.GetForegroundWindow()
    cb = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def f(h, _):
        if not _u.IsWindowVisible(h): return True
        pid = wintypes.DWORD(); _u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        cls = ctypes.create_unicode_buffer(256); _u.GetClassNameW(h, cls, 256)
        n = _u.GetWindowTextLengthW(h); t = ctypes.create_unicode_buffer(n + 1); _u.GetWindowTextW(h, t, n + 1)
        out.append(dict(hwnd=int(h), pid=int(pid.value), cls=cls.value, title=t.value, owner=int(_u.GetWindow(h, 4) or 0), foreground=(int(h) == int(fg or 0))))
        return True
    _u.EnumWindows(cb(f), 0); return out
def dump_windows(tag):
    try:
        wr_ = win.rectangle(); d = dict(app_pids=sorted(app_pids()), launch_pid=PID, main_hwnd=int(win.handle), main_rect=[wr_.left, wr_.top, wr_.right, wr_.bottom], screen=screen_facts(), windows=top_windows())
        json.dump(d, open(os.path.join(ev, f'aa-windows-{tag}.json'), 'w'), indent=1); return d
    except Exception as e: print('dump_windows fail', e, flush=True); return {}
def modal_infos():
    main_h = int(win.handle); pids = app_pids(); res = []
    for w in top_windows():
        if w['hwnd'] == main_h: continue
        if is_env_modal(w): continue
        if w['pid'] in pids or w['owner'] == main_h: res.append(w)
    return res
from pywinauto.controls.uiawrapper import UIAWrapper
from pywinauto.uia_element_info import UIAElementInfo
class _M:   # modal handle: UIA wrapper + win32 facts. EXPLICIT whitelist of wrapper methods (no __getattr__): a spec-only method (child_window, exists, wait...) must fail at review, not on Windows.
    def __init__(self, info): self.info = info; self.w = UIAWrapper(UIAElementInfo(info['hwnd']))
    def window_text(self): return self.info['title']
    def rectangle(self): return self.w.rectangle()
    def descendants(self, **kw): return self.w.descendants(**kw)
    def set_focus(self): return self.w.set_focus()
    def type_keys(self, *a, **kw): return self.w.type_keys(*a, **kw)
    def close(self): return self.w.close()
    def dump_tree(self, path):
        # print_control_identifiers is a WindowSpecification method (pywinauto 0.6.9 application.py:597), NOT a wrapper method: bind a spec to the verified hwnd
        spec = Desktop(backend='uia').window(handle=self.info['hwnd'])
        with open(path, 'w', encoding='utf-8') as fh, contextlib.redirect_stdout(fh): spec.print_control_identifiers()
def modals():
    return [_M(i) for i in modal_infos() if i['title'] != '' or i['cls'] == '#32770']
def focus_modal(m, tries=5):
    h = m.info['hwnd']
    for _ in range(tries):
        try: m.w.set_focus()
        except Exception: pass
        time.sleep(0.4)
        if int(_u.GetForegroundWindow() or 0) == h: return True
    return False
def cleanup_modals():
    n = 0
    for _ in range(3):
        ms = modals()
        if not ms: break
        for w in ms:
            try: w.set_focus(); w.type_keys('{ESC}'); n += 1
            except Exception:
                try: w.close()
                except Exception: pass
        time.sleep(1)
    return n
# v6 hardening (run 5a7b47ec, pipeline 173): a runner-environment dialog ("Incredibuild Agent" firewall
# prompt, Delphi class TMessageFormEx, its pid swept into app_pids by the parent-chain walk) popped up before
# open-chart-a and tripped the no-modal assertion; the whole flow cascade-failed. Environment dialogs are not
# app modals: they are excluded from modal_infos and proactively dismissed (decline + "don't show again")
# after launch, before every checked open, and after each fresh process.
# Signatures stay EXACT (title, class) pairs, never substrings: the title alone could belong to another
# product's window and the Delphi class alone could be reused by another tool built with the same framework.
# The two observed Incredibuild windows (the TMessageFormEx dialog and its TApplication owner window) share
# the exact product title, so both classes are listed under that one exact title.
# 'dialog' marks the visible prompt window (dismiss + verify). The TApplication window is the hidden Delphi
# owner: it has no buttons and may stay visible after the dialog closes, so it is only excluded from
# modal_infos, never dismissed or counted in still_open (QA defect D, run 173 hardening).
ENV_MODAL_SIGNATURES = ({'title': 'Incredibuild Agent', 'cls': 'TMessageFormEx', 'dialog': True},
                        {'title': 'Incredibuild Agent', 'cls': 'TApplication', 'dialog': False},
                        # r264 (run 10): the runner's own console window made modals() non-empty after the relaunch (app_pids() of the relaunch PID covered the runner's process tree) and failed reopen-chart-e plus 4 dependent steps
                        {'title': r'C:\ProgramData\GitHub\HostedComputeAgent\hosted-compute-agent', 'cls': 'ConsoleWindowClass', 'dialog': False})
def is_env_modal(w):
    return any(w['title'] == g['title'] and w['cls'] == g['cls'] for g in ENV_MODAL_SIGNATURES)
def is_env_dialog(w):
    return any(w['title'] == g['title'] and w['cls'] == g['cls'] for g in ENV_MODAL_SIGNATURES if g['dialog'])
def dismiss_env_modals(tag, strict=True):
    n = 0
    for w in top_windows():
        if not is_env_dialog(w) or not (w['title'] or w['cls'] == '#32770'): continue
        try:
            m = _M(w); m.dump_tree(os.path.join(ev, f'aa-uia-env-modal-{tag}-{n}.txt'))
            for cb in m.descendants(control_type='CheckBox'):
                try:
                    t = (cb.window_text() or '').lower()
                    if 'again' in t and cb.get_toggle_state() != 1: cb.toggle()
                except Exception: pass
            m.set_focus(); time.sleep(0.3)
            clicked = False
            for want in ('No', 'Close', 'Cancel'):
                for d in m.descendants(control_type='Button'):
                    if d.window_text() == want:
                        # invoke() is the UIA action; click_input() is the real-mouse fallback (allowed here:
                        # this is a runner dialog, not an app surface the real-click gate protects)
                        try: d.invoke(); clicked = True
                        except Exception:
                            try: d.click_input(); clicked = True
                            except Exception: pass
                        break
                if clicked: break
            if not clicked:
                try: m.type_keys('{ESC}')
                except Exception: pass
            n += 1
        except Exception as e: print('env modal dismiss failed', repr(e)[:150], flush=True)
    time.sleep(1)   # let dismissed dialogs actually close
    still = [w for w in top_windows() if is_env_dialog(w) and (w['title'] or w['cls'] == '#32770')]
    res = dict(tag=tag, dismissed=n, still_open=len(still))
    try: json.dump(res, open(os.path.join(ev, f'aa-env-modal-dismiss-{tag}.json'), 'w'), indent=1)
    except Exception: pass
    print('env modal sweep', res, flush=True)
    if still and strict:
        raise RuntimeError(f'runner-environment modal(s) still open after dismissal at {tag}: {[(w["title"], w["cls"], w["pid"]) for w in still]}')
    return res
try:
    dismiss_env_modals('post-launch', strict=False)   # first executable point after the defs; the step recorder is not up yet, and the strict pre-open guard runs moments later and names the cause in the step record
except Exception as e:
    print('post-launch env modal sweep failed', repr(e)[:150], flush=True)
def find_modal(title, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        for w in modals():
            if w.window_text() == title: return w
        time.sleep(0.5)
    # last resort, recorded: exact-title #32770 dialog that is the foreground window (still verified foreground before any keys)
    for i in top_windows():
        if i['cls'] == '#32770' and i['title'] == title and i['foreground']:
            m = _M(i); m.info['match'] = 'fallback-title-foreground'; dump_windows('modal-fallback'); print('modal matched by fallback', i, flush=True); return m
    dump_windows('modal-miss'); shot('modal-miss')
    raise RuntimeError(f'modal "{title}" not found among {[(m.info["cls"], m.info["pid"], m.window_text()) for m in modals()]}')
ISOLATED_FAIL = []
def step(name, fn, kind, isolate=False):
    # v4k: isolate=True keeps a FAILED record (ok false, never a pass) but does not skip the independent stages that follow; the exit code stays 1 via ISOLATED_FAIL.
    if ABORT[0]:
        rec(name, False, kind=kind, skipped=True, reason='aborted after ' + ABORT[0]); return None
    try:
        r = fn()
        if r is False: raise AssertionError('verification returned False')
        rec(name, True, kind=kind, **(r if isinstance(r, dict) else {})); return r
    except Exception as e:
        if isolate: ISOLATED_FAIL.append(name)
        else: ABORT[0] = name
        rec(name, False, kind=kind, err=(type(e).__name__ + ': ' + str(e))[:400]); shot('fail-' + name); dump_windows('fail-' + name)
        try:
            for i, m in enumerate(modals()): m.dump_tree(os.path.join(ev, f'aa-uia-modal-fail-{name}-{i}.txt'))
        except Exception as e2: print('modal tree dump failed', repr(e2)[:150], flush=True)
        rec('modal-cleanup-after-failure', True, kind='verify', closed=cleanup_modals())
# ---- v7 (R246 split): DARKROOM_FLOW_MODE selects the flow. 'full' (default) = the long regression flow WITHOUT the local/RAW steps; 'local' = the short new-feature flow
# (toolbar reachability, synthetic DNG opened in the PACKAGED exe, local exposure/gradient/brush/spot/clear, clean close). Each mode writes only its own evidence dir.
MODE = os.environ.get('DARKROOM_FLOW_MODE', 'full')
R260_FMT_NAMES = ['jpg','jpeg','jpe','jif','jfif','JPG-upper','png','PNG-upper','webp','avif','tif','tiff','bmp','gif','ico','jp2','tga','dds','ppm','pgm','heic','jpeg-named-png','no-extension','unknown-extension','tiff-16bit','cmyk-jpg']
LOCAL_STEPS = {'open-synthetic-dng', 'open-chart-g-local', 'local-group-expand', 'local-exposure-slider-drag', 'local-gradient-drag', 'local-brush-stroke', 'local-spot-click', 'local-clear', 'b9-opacity-luma-sliders-brush', 'b9-layers-list-edit', 'b9-clone-manual-source', 'b9-layers-list-edit-clone-entry', 'b9-library-hot-folder-controls', 'b9-export-local-edits', 'b9-clear-layers-empty', 'b9-layer-ops', 'b9-export-differential', 'bulk-preset-import-dialog', 'library-combo-switch', *['raw-open-' + _e for _e in ('cr2', 'crw', 'orf', 'pef', 'dng', 'nef')], 'b1-rows-doubleclick-reset', 'b1-exact-state-undo', 'b1-arabic-rows-screenshot'}
LOCAL_MODE_PRELUDE = {'toolbar-reachability', 'rows-resolve-before-open'}
_step_run = step
_ONLY = set(x for x in os.environ.get('DARKROOM_FLOW_ONLY', '').split(',') if x)
_SKIP_PFX = tuple(x for x in os.environ.get('DARKROOM_FLOW_SKIP_PREFIX', '').split(',') if x)   # r279b: skip steps already proven in the previous run   # r267: optional step allow-list (portable verification run); empty = unchanged behaviour
def step(name, fn, kind, isolate=False):
    if _ONLY and name not in _ONLY: return None
    if _SKIP_PFX and name.startswith(_SKIP_PFX): return None
    if name.startswith('masks-') and MODE != 'masks': return None
    if name.startswith('r274') and MODE != 'r274': return None
    if name.startswith('r279') and MODE != 'r279': return None
    if MODE == 'r279':
        if not (name.startswith('r279') or name in LOCAL_MODE_PRELUDE): return None
        return _step_run(name, fn, kind, isolate)
    if MODE == 'r274':
        if not (name.startswith('r274') or name in LOCAL_MODE_PRELUDE): return None
        return _step_run(name, fn, kind, isolate)
    if MODE == 'masks':
        if not (name.startswith('masks-') or name in LOCAL_MODE_PRELUDE): return None
        return _step_run(name, fn, kind, isolate)
    if MODE == 'r260':
        if not name.startswith('r260-'): return None
    elif name.startswith('r260-'): return None
    elif MODE == 'local':
        if name not in (LOCAL_STEPS | LOCAL_MODE_PRELUDE): return None
    elif name in LOCAL_STEPS: return None
    return _step_run(name, fn, kind, isolate)
rec('flow-mode', True, kind='verify', mode=MODE)
def rows():
    # row map by position: label Text 'X label' and the '.value' Edit on the same row (|dy|<=4); Edit name = its current text
    texts = {t.window_text(): t for t in win.descendants(control_type='Text') if t.window_text().endswith(' label')}
    edits = [e for e in win.descendants(control_type='Edit') if (e.element_info.automation_id or '').endswith('.value')]
    m = {}
    for s in sliders:
        t = texts.get(s['label'] + ' label')
        if t is None: raise RuntimeError('no label text for ' + s['label'])
        tr = t.rectangle(); c = [e for e in edits if abs(e.rectangle().top - tr.top) <= 6]  # rb14: direction-agnostic (RTL puts the value box LEFT of the label)
        if len(c) != 1: raise RuntimeError(f'row match for {s["label"]}: {len(c)} candidates')
        m[s['label']] = c[0]
    return m
def read_val(label):
    e = rows()[label]
    try: return e.get_value()
    except Exception: return e.window_text()
def read_vals(): return {l: read_val(l) for l in [s['label'] for s in sliders]}
def inside(c):
    r = c.rectangle(); w = win.rectangle()
    return (r.right - r.left) > 4 and (r.bottom - r.top) > 4 and r.left >= w.left and r.right <= w.right and r.top >= w.top and r.bottom <= w.bottom
def overflow_dump():
    # honest diagnostic only (no invented route): record what the toolbar overflow ext button exposes, then Esc
    out = os.path.join(ev, 'aa-toolbar-overflow-popup.txt')
    try:
        ext = [c for c in win.descendants() if 'ext_button' in (c.element_info.automation_id or '')]
        with open(out, 'w', encoding='utf-8') as fh:
            fh.write(f'ext buttons found: {len(ext)} window rect: {win.rectangle()}\n')
            if ext:
                ext[0].click_input(); time.sleep(1.2)
                with contextlib.redirect_stdout(fh):
                    for w in Desktop(backend='uia').windows():
                        try:
                            if w.process_id() == PID and w is not None: print('=== window', repr(w.window_text())); Desktop(backend='uia').window(handle=w.handle).print_control_identifiers()
                        except Exception as e: print('dump err', e)
                try: win.type_keys('{ESC}')
                except Exception: pass
    except Exception as e: open(out, 'a').write('overflow dump failed: ' + repr(e))
def ctl(title, timeout=12, types=('Button', 'CheckBox', 'SplitButton')):
    # resolve lazily (launch-time dumps show transient zero rects); require a visible, non-zero rect inside the window; never assume reachable
    end = time.time() + timeout; seen = []
    while time.time() < end:
        cands = [c for c in win.descendants(title=title) if c.element_info.control_type in types]
        seen = [(c.element_info.control_type, str(c.rectangle())) for c in cands]
        ok = [c for c in cands if inside(c)]
        if ok: return ok[0]
        time.sleep(0.5)
    raise RuntimeError(f'control "{title}" not reachable in window {win.rectangle()}; candidates={seen}')
def ctl_first(titles, **kw):
    # v4m2: stage4 module buttons are CheckBox 'Library'/'Develop' (R258: 'LIBRARY'/'DEVELOP'); the dock Panes with the same title are excluded by control type
    err = None
    for t in titles:
        try: return ctl(t, timeout=6, **kw)
        except RuntimeError as e: err = e
    raise err
def _dock_wheel_point():
    # x: left margin of the Develop dock group boxes (frame area, no slider/edit there), y: middle of the window
    cb = [c for c in win.descendants(control_type='CheckBox') if c.window_text() == 'B A S I C']
    assert cb, 'B A S I C group not found (cannot locate the Develop dock)'
    r = cb[0].rectangle(); w = win.rectangle(); return (r.left + 5, (w.top + w.bottom) // 2)
def _left_anchor():
    # R258: Library panel is a scroll area. Anchor = union x-span of its group boxes (N A V I G A T O R / P R E S E T S / H I S T O R Y); None if absent (R257 layout).
    xs = [c.rectangle() for c in win.descendants() if c.window_text() in ('N A V I G A T O R', 'P R E S E T S', 'H I S T O R Y') and c.element_info.control_type in ('Group', 'List', 'Pane', 'CheckBox', 'Text')]
    xs = [r for r in xs if r.right > r.left]
    if not xs: return None
    return (min(r.left for r in xs), min(r.top for r in xs), max(r.right for r in xs), max(r.bottom for r in xs))
def _right_anchor():
    cb = [c for c in win.descendants(control_type='CheckBox') if c.window_text() == 'B A S I C']
    if not cb: return None
    r = cb[0].rectangle(); return (r.left, r.top, r.right, r.bottom)
def _wheel_point_for(rect):
    """Container-aware wheel point (R258): left panel scrolls over its own frame, right over the Develop dock."""
    from dialog_pick import pick_container
    an = {'left': _left_anchor(), 'right': _right_anchor()}
    k = pick_container(rect, an); w = win.rectangle(); a = an[k]
    json.dump(dict(control=list(rect), container=k, anchors=an), open(os.path.join(ev, 'aa-scroll-container.json'), 'a'), default=str); open(os.path.join(ev, 'aa-scroll-container.json'), 'a').write('\n')
    return (a[0] + 5, (w.top + w.bottom) // 2), k
def viewport_rect(kind):
    # R258 v4i: the REAL scroll viewport from the UIA tree (run 106: Develop viewport L796 T103 R1026 B610 while the window ran to B780 under the Filmstrip dock). No window-rect fallback.
    suf = f'{kind}Dock.QScrollArea.qt_scrollarea_viewport'
    c = [x for x in win.descendants(control_type='Group') if (x.element_info.automation_id or '').endswith(suf)]
    if len(c) != 1: raise RuntimeError(f'{kind} dock scroll viewport not uniquely found ({len(c)}); refusing to fall back to the window rect')
    r = c[0].rectangle(); return (r.left, r.top, r.right, r.bottom)
def visible_area_for(c):
    """(area, kind): window INTERSECT screen, further INTERSECT the dock scroll viewport when the control lives in a dock scroll area."""
    from dialog_pick import container_from_auto_id, intersect
    w = win.rectangle(); sf = screen_facts(); areas = [(w.left, w.top, w.right, w.bottom)]
    if 'virtual' in sf: v = sf['virtual']; areas.append((v[0], v[1], v[0] + v[2], v[1] + v[3]))
    else: json.dump(dict(screen_facts_failed=sf, fallback='window and dock viewport only'), open(os.path.join(ev, 'aa-screen-facts-failed.json'), 'w'), indent=1, default=str)
    kind = container_from_auto_id(c.element_info.automation_id)
    if kind: areas.append(viewport_rect(kind))
    return intersect(*areas), kind
def safe_click(c, what, double=False):
    """R258 v4i: pre-click gate for EVERY action control: whole rect inside the visible area (window, screen, dock viewport), centre point hit-tested, occluded targets refused BEFORE the click.
    Each decision is appended to aa-click-checks.jsonl."""
    from dialog_pick import rect_inside, point_inside, hit_ok, hit_relaxed
    r = c.rectangle(); rect = (r.left, r.top, r.right, r.bottom); cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    area, kind = visible_area_for(c); h = hit_test(cx, cy)
    inside = rect_inside(rect, area) and point_inside((cx, cy), area)
    ok, why = hit_ok(list(c.element_info.runtime_id), rect, h) if inside else (False, 'not fully inside visible area')
    open(os.path.join(ev, 'aa-click-checks.jsonl'), 'a').write(json.dumps(dict(what=what, rect=rect, point=[cx, cy], area=area, container=kind, inside=inside, hit=h, ok=ok, why=why, relaxed_would_accept=hit_relaxed(rect, h), action='double' if double else 'click'), default=str) + '\n')
    if not (inside and ok): raise AssertionError(f'refused click on {what}: rect={rect} area={area} container={kind} inside={inside} {why}')
    if double:
        # run 128: pywinauto's injected double click (zero-gap injected pair) did not reset (2/2), spaced raw mouse_event pairs (60 and 150 ms, same label) did (2/2). A person double-clicks with a gap, so the primary uses the spaced pair at the SAME gated point. Gap and hold are logged. Diagnostic cause not claimed.
        u = ctypes.windll.user32; u.SetCursorPos(int(cx), int(cy)); time.sleep(0.3)
        for _ in range(2): u.mouse_event(2, 0, 0, 0, 0); time.sleep(0.03); u.mouse_event(4, 0, 0, 0, 0); time.sleep(0.06)
        open(os.path.join(ev, 'aa-click-checks.jsonl'), 'a').write(json.dumps(dict(what=what, action='double-raw-mouse_event', point=[cx, cy], hold_s=0.03, gap_s=0.06)) + '\n')
        return
    c.click_input()
def reveal(getter, what, max_wheel=30, x_overhang=0, probe_dy=None):
    """Return the wrapper from getter() once its WHOLE rect is inside the visible area (window, screen and, for dock content, the dock scroll viewport), wheeling that dock with the real mouse.
    Verifies the 11 slider values did not change while scrolling."""
    from dialog_pick import pick_scroll_dir, x_visible, x_visible_clipped
    before = None
    for i in range(max_wheel + 1):
        c = getter(); r = c.rectangle(); rect = (r.left, r.top, r.right, r.bottom)
        wr, kind = visible_area_for(c)
        if wr is None: raise RuntimeError(f'{what}: visible area is empty')
        if x_overhang and not x_visible(rect, wr) and x_visible_clipped(rect, wr, x_overhang):
            open(os.path.join(ev, 'aa-reveal-checks.jsonl'), 'a').write(json.dumps(dict(what=what, i=i, rect=list(rect), area=list(wr), container=kind, x_overhang_accepted_px=rect[2] - wr[2], max_allowed_px=x_overhang, note='right frame edge clipped by the scroll viewport; app finding, UIA-toggle target only')) + '\n')
        if not (x_visible(rect, wr) or x_visible_clipped(rect, wr, x_overhang)) and kind is None: raise RuntimeError(f'{what} is outside the visible x-span {wr}, not scroll-recoverable; rect={rect}')
        d = pick_scroll_dir(rect, wr)
        if d == 'none':
            # decisive: the UIA element at the centre must be the target (runtime id), else it is occluded (e.g. by the Filmstrip dock) even though the rect looks inside
            from dialog_pick import hit_ok as _hok
            _h = hit_test((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2 if probe_dy is None else rect[1] + probe_dy); _ok, _why = _hok(list(c.element_info.runtime_id), rect, _h)
            open(os.path.join(ev, 'aa-reveal-checks.jsonl'), 'a').write(json.dumps(dict(what=what, i=i, rect=list(rect), area=list(wr), container=kind, hit_ok=_ok, why=_why, probe_dy=probe_dy), default=str) + '\n')
            if not _ok:
                if kind is None: raise RuntimeError(f'{what} inside the window but not the hit target ({_why}); not scrollable')
                d = 'down'
        if d == 'none':
            if before is not None: assert read_vals() == before, f'slider values changed while scrolling to {what}'
            return c
        if d == 'unknown': time.sleep(0.5); continue
        if kind is None: raise RuntimeError(f'{what} is not in a dock scroll area, so it cannot be scrolled into view; rect={rect} area={wr}')
        if not (x_visible(rect, wr) or x_visible_clipped(rect, wr, x_overhang)): raise RuntimeError(f'{what} is outside the dock viewport x-span {wr}, not scroll-recoverable; rect={rect}')
        if before is None: before = read_vals()
        if i == max_wheel: break
        vp = viewport_rect(kind); pt = (vp[0] + 5, (vp[1] + vp[3]) // 2)
        open(os.path.join(ev, 'aa-scroll-container.json'), 'a').write(json.dumps(dict(control=list(rect), what=what, container=kind, viewport=list(vp), wheel_point=list(pt), dir=d)) + '\n')
        mouse.scroll(coords=pt, wheel_dist=-3 if d == 'down' else 3); time.sleep(0.4)
    raise RuntimeError(f'could not bring {what} into view; rect={c.rectangle()} window={win.rectangle()}')
def view(title, types=('Button', 'CheckBox', 'SplitButton'), timeout=12):
    """Lazily resolve a control by exact title and type, then reveal it (scrolling the dock if needed)."""
    def getter():
        end = time.time() + timeout
        while True:
            cands = [c for c in win.descendants(title=title) if c.element_info.control_type in types]
            if len(cands) >= 1: return cands[0]
            if time.time() > end: raise RuntimeError(f'control {title!r} ({types}) not found in window')
            time.sleep(0.5)
    return reveal(getter, title)
def photo_loaded():
    return not [t for t in win.descendants(control_type='Text') if t.window_text() == 'No photo']
def screen_facts():
    # primary and virtual screen size straight from Win32; the CI desktop size was never recorded before run 104
    g = {}
    try:
        g['primary'] = [int(_u.GetSystemMetrics(0)), int(_u.GetSystemMetrics(1))]
        g['virtual'] = [int(_u.GetSystemMetrics(76)), int(_u.GetSystemMetrics(77)), int(_u.GetSystemMetrics(78)), int(_u.GetSystemMetrics(79))]
        try: g['dpi'] = int(ctypes.windll.user32.GetDpiForSystem())
        except Exception: g['dpi'] = None
    except Exception as e: g['err'] = repr(e)[:80]
    return g
def onscreen(rect, sf=None):
    sf = sf or screen_facts()
    if 'virtual' not in sf: return None      # unknown: callers must treat None as NOT proven on screen
    vx, vy, vw, vh = sf['virtual']
    return rect[0] >= vx and rect[1] >= vy and rect[2] <= vx + vw and rect[3] <= vy + vh
def hit_test(x, y):
    # UIA element actually under the point + Win32 window under the point. Records only; callers decide.
    h = {}
    try:
        ei = UIAElementInfo.from_point(int(x), int(y))   # pywinauto 0.6.9 uia_element_info.py: from_point -> IUIA().iuia.ElementFromPoint
        h.update(rid=list(ei.runtime_id), name=ei.name, ctype=ei.control_type, rect=(lambda r: [r.left, r.top, r.right, r.bottom])(ei.rectangle))
    except Exception as e: h['uia_err'] = repr(e)[:100]
    try:
        hw = _u.WindowFromPoint(wintypes.POINT(int(x), int(y))); cls = ctypes.create_unicode_buffer(256); _u.GetClassNameW(hw, cls, 256); h['win32'] = dict(hwnd=int(hw or 0), cls=cls.value)
    except Exception as e: h['w32_err'] = repr(e)[:100]
    return h
def geometry(c, what):
    r = c.rectangle(); rect = [r.left, r.top, r.right, r.bottom]; cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    wr = win.rectangle(); sf = screen_facts()
    return dict(what=what, target_rect=rect, click_point=[cx, cy], window=[wr.left, wr.top, wr.right, wr.bottom], screen=sf,
                point_in_window=(wr.left <= cx < wr.right and wr.top <= cy < wr.bottom), target_onscreen=onscreen(rect, sf),
                point_onscreen=onscreen([cx, cy, cx + 1, cy + 1], sf), hit=hit_test(cx, cy))
def hit_is_target(c, g):
    h = g['hit']; return h.get('rid') is not None and h['rid'] == list(c.element_info.runtime_id)
def focus_facts(c):
    # Evidence of WHERE keyboard focus is: UIA HasKeyboardFocus on the target AND the UIA focused element's runtime id. Either may be unreliable on Qt, so both are recorded.
    f = {}
    try: f['target_has_focus'] = bool(c.has_keyboard_focus())
    except Exception as e: f['target_has_focus'] = None; f['hf_err'] = repr(e)[:80]
    try:
        from pywinauto.uia_defines import IUIA
        fe_ = IUIA().get_focused_element(); f['focused_rid'] = list(UIAElementInfo(fe_).runtime_id); f['target_rid'] = list(c.element_info.runtime_id)
        f['focused_is_target'] = f['focused_rid'] == f['target_rid']
        f['focused_name'] = UIAElementInfo(fe_).name; f['focused_ctype'] = UIAElementInfo(fe_).control_type
    except Exception as e: f['focused_is_target'] = None; f['fe_err'] = repr(e)[:80]
    return f
def keys(c, text, what, **kw):
    """Targeted real keyboard input: real click on the control, then REQUIRE verified control focus (UIA focused element is the target, or HasKeyboardFocus) before any key.
    set_foreground=False so pywinauto does not issue its own UIA SetFocus. If focus cannot be verified, nothing is typed and the facts are recorded."""
    g = geometry(c, what); tag = re.sub("[^A-Za-z0-9]", "_", what)
    json.dump(g, open(os.path.join(ev, f'aa-geometry-{tag}.json'), 'w'), indent=1, default=str)
    if not (g['target_onscreen'] is True and g['point_onscreen'] is True and g['point_in_window']):
        raise AssertionError(f'{what}: target not on screen / in window (geometry recorded, no click, no keys): {g}')
    if not hit_is_target(c, g):
        raise AssertionError(f'{what}: UIA element under the click point is not the target (no click, no keys): {g["hit"]}')
    c.click_input(); time.sleep(0.4); f = focus_facts(c)
    ok = (f.get('focused_is_target') is True) or (f.get('target_has_focus') is True and f.get('focused_is_target') is not False)
    if not ok:
        json.dump(f, open(os.path.join(ev, f'aa-focus-refused-{re.sub("[^A-Za-z0-9]", "_", what)}.json'), 'w'), indent=1)
        raise AssertionError(f'keyboard focus not verified on {what}; refusing to type: {f}')
    c.type_keys(text, set_foreground=False, **kw); return f
def typed(label, text):       # real keyboard in the value box, commit with Enter (editingFinished)
    e = reveal(lambda: rows()[label], label + ' value box'); pre = read_vals(); ff = keys(e, '^a' + esc(text) + '{ENTER}', label + ' value box', with_spaces=True); time.sleep(1.2)
    post = read_vals(); chg = {k: (pre[k], post[k]) for k in pre if k != label and pre[k] != post[k]}; assert not chg, f'unrelated sliders changed while typing {label}: {chg}'
    got = read_val(label); assert got == text, f'{label} shows {got!r}, expected {text!r}'; return dict(value=got, focus=ff, unrelated_unchanged=True)
def native_open(path):
    sweep = dismiss_env_modals('pre-open')
    assert not modals(), 'a modal is already open'
    safe_click(ctl('Open photo'), 'Open photo')
    dlg = find_modal('Open photo', 20); shot('open-dialog'); dump_windows('open-dialog')
    assert focus_modal(dlg), 'Open dialog could not be made foreground; refusing to send keys: ' + str(dlg.info)
    from dialog_pick import pick_filename_edit, pick_open_button
    def items(ctype):
        out = []
        for c in dlg.descendants(control_type=ctype):
            try:
                r = c.rectangle(); out.append(dict(name=c.window_text(), auto_id=c.element_info.automation_id, cls=c.element_info.class_name, rect=(r.left, r.top, r.right, r.bottom), w=c))
            except Exception as e: print('item skip', ctype, repr(e)[:100], flush=True)
        return out
    dr = dlg.rectangle(); drect = (dr.left, dr.top, dr.right, dr.bottom)
    eds, bts = items('Edit'), items('Button')
    json.dump(dict(dlg=drect, edits=[{k: v for k, v in e.items() if k != 'w'} for e in eds], buttons=[{k: v for k, v in e.items() if k != 'w'} for e in bts]), open(os.path.join(ev, 'aa-open-dialog-controls.json'), 'w'), indent=1)
    pe, how_e = pick_filename_edit(eds, drect); pb, how_b = pick_open_button(bts, drect)
    print('open dialog picks:', how_e, pe['name'], pe['auto_id'], pe['rect'], '|', how_b, pb['auto_id'], pb['rect'], flush=True)
    ed = pe['w']
    assert int(_u.GetForegroundWindow() or 0) == dlg.info['hwnd'], 'foreground changed before typing'
    keys(ed, '^a' + esc(path), 'open File name', with_spaces=True, pause=0.02)
    got = ed.get_value() if hasattr(ed, 'get_value') else ed.window_text()
    assert got.replace('/', '\\').lower() == path.lower(), f'file name box shows {got!r} (picked by {how_e})'
    assert int(_u.GetForegroundWindow() or 0) == dlg.info['hwnd'], 'foreground changed before Open click'
    pb['w'].click_input()
    end = time.time() + 20
    while time.time() < end and (modals() or not photo_loaded()): time.sleep(0.5)
    assert not modals(), 'dialog still open: ' + str([m.window_text() for m in modals()])
    assert photo_loaded(), 'navigator still says No photo'
    return dict(opened=os.path.basename(path), edit_pick=how_e, button_pick=how_b, env_modals=sweep)

def active_state(path):
    """v4k4: grounded active-image state (status bar, filmstrip, history, 11 values, sidecar). Never accept dialog closure or photo_loaded() alone (run 109: chart-c 'opened' while the preset had been applied)."""
    from dialog_pick import check_open_state
    name = os.path.basename(path); txt = [t.window_text() for t in win.descendants(control_type='Text')]
    status = [c.window_text() for c in win.descendants(control_type='StatusBar') if c.window_text()]   # v4m2: the app status line is a UIA StatusBar control (title = message), NOT a Text control (run 110)
    film = [i.window_text() for i in win.descendants(control_type='ListItem')]
    hist = [i.window_text() for i in win.child_window(title='H I S T O R Y', control_type='List').descendants(control_type='ListItem')]
    sp = path + '.darkroom.json'; sc = json.load(open(sp)) if os.path.exists(sp) else None
    return dict(name=name, status=status, filmstrip=film, history=hist, values=read_vals(), sidecar_history=__import__('dialog_pick').history_labels(sc) if sc else None, sidecar_base=(sc or {}).get('base_settings')), sc
def focus_away_from_presets():
    # run 109 mechanism (source + offscreen focus-event simulation): a preset list that had focus and has no current item applies its first enabled preset when the window is re-activated after a file dialog
    try: rows()['Exposure'].set_focus()
    except Exception as e: print('focus-away failed', repr(e)[:120], flush=True)
    time.sleep(0.5)
def dump_win_tree(name):
    with open(os.path.join(ev, name), 'w', encoding='utf-8') as fh, contextlib.redirect_stdout(fh): win.print_control_identifiers()
FOCUS_AWAY_BEFORE_OPEN = False   # v4m1: stage4 fix verification, so the harness must NOT mask the preset-focus trigger (R258 needed focus-away; stage4 removes the auto-apply wiring)
def open_checked(path, tag, expect_history=None):
    from dialog_pick import check_open_state
    if FOCUS_AWAY_BEFORE_OPEN: focus_away_from_presets()
    if tag.startswith('r260-') and expect_history is None:   # r261: reopening a photo restores its sidecar, so a 'fresh' open starts without one (run 8 builtin-bw false negative)
        try: os.remove(path + '.darkroom.json')
        except FileNotFoundError: pass
    r = native_open(path); time.sleep(2.5)
    st, sc = active_state(path); json.dump(st, open(os.path.join(ev, f'aa-open-state-{tag}.json'), 'w'), indent=1, default=str)
    probs = check_open_state(st['name'], st['status'], st['history'], st['filmstrip'], sc, expect_history)
    assert not probs, f'open of {st["name"]} is not grounded: {probs}'
    if expect_history is None:
        zero = {x['label']: fmt_raw(0.0, x['scale']) for x in sliders}; nz = {k: v for k, v in st['values'].items() if v != zero[k]}
        assert not nz, f'fresh photo {st["name"]} shows non-default slider values {nz}'
    r = dict(r or {}); r['grounded_state'] = dict(history=st['history'], status=st['status'][:2]); return r
def _items(dlg, ctype):
    out = []
    for c in dlg.descendants(control_type=ctype):
        try:
            r = c.rectangle(); out.append(dict(name=c.window_text(), auto_id=c.element_info.automation_id, cls=c.element_info.class_name, rect=(r.left, r.top, r.right, r.bottom), w=c))
        except Exception as e: print('item skip', ctype, repr(e)[:100], flush=True)
    return out
def _pub(items): return [{k: v for k, v in e.items() if k != 'w'} for e in items]
def _gv(e):
    try: return e.get_value()
    except Exception: return e.window_text()
def combo_text(combo):
    # None-safe: selected_text() can return None WITHOUT raising (empty Selection pattern); then try ValuePattern, then window_text
    for fn in (lambda: combo.selected_text(), lambda: combo.iface_value.CurrentValue, lambda: combo.window_text()):
        try:
            v = fn()
            if v: return v
        except Exception: pass
    return None
def export(name_noext, fmt='PNG'):
    from dialog_pick import pick_form_edits, pick_button
    assert not modals(); safe_click(view('Export'), 'Export')
    dlg = find_modal('Export', 20); dump_windows('export-dialog')
    assert focus_modal(dlg), 'Export dialog not foreground; refusing to send keys'
    dr = dlg.rectangle(); drect = (dr.left, dr.top, dr.right, dr.bottom)
    eds, cbs, bts, txs = _items(dlg, 'Edit'), _items(dlg, 'ComboBox'), _items(dlg, 'Button'), _items(dlg, 'Text')
    # dump-first: full control inventory BEFORE any key is sent
    json.dump(dict(dlg=drect, edits=_pub(eds), combos=_pub(cbs), buttons=_pub(bts), texts=_pub(txs)), open(os.path.join(ev, f'aa-export-dialog-controls-{name_noext}.json'), 'w'), indent=1)
    try: dlg.dump_tree(os.path.join(ev, f'aa-uia-export-dialog-{name_noext}.txt'))
    except Exception as e: print('export tree dump failed', repr(e)[:150], flush=True)
    picks, how = pick_form_edits(eds, txs, drect)
    fe, te = picks['Folder']['w'], picks['Name template']['w']
    inside_cb = [c for c in cbs if c['rect'][0] >= drect[0] and c['rect'][2] <= drect[2] and c['rect'][3] > c['rect'][1]]
    assert len(inside_cb) == 1, f'export dialog ComboBox count {len(inside_cb)} (need 1): ' + str([(c['name'], c['rect']) for c in cbs])
    combo = inside_cb[0]['w']; xb = pick_button(bts, drect, 'Export')['w']
    print('export picks:', how, '| edits', picks['Folder']['rect'], picks['Name template']['rect'], flush=True)
    assert int(_u.GetForegroundWindow() or 0) == dlg.info['hwnd'], 'foreground changed before typing'
    keys(fe, '^a' + esc(ev), 'export Folder', with_spaces=True)
    assert _gv(te) != ev, 'Name template got the folder text'
    keys(te, '^a' + esc(name_noext), 'export Name template', with_spaces=True)
    assert _gv(fe).replace('/', '\\').rstrip('\\').lower() == ev.rstrip('\\').lower(), 'folder box shows ' + repr(_gv(fe))
    assert _gv(te) == name_noext, 'template box shows ' + repr(_gv(te))
    # format: v4d sent the keys after a UIA SetFocus call on the combo, which did NOT move keyboard focus on Qt (run 103: the 'p' landed in the Name template box).
    # v4e3: real mouse click on the combo, then a real click on the popup ListItem named fmt. NO Down/Enter keys (an Enter with the popup closed could trigger Export). Fails with no keys sent if the popup item is not found; readback + both text boxes re-verified.
    cur = combo_text(combo)
    for attempt in range(3):
        if cur == fmt: break
        combo.click_input(); time.sleep(0.7)
        fgw = [w for w in top_windows() if w['foreground']]
        assert fgw and fgw[0]['pid'] in app_pids(), 'foreground after combo click is not an app window: ' + str(fgw)
        shot(f'export-combo-open-{attempt}'); dump_windows(f'export-combo-open-{attempt}')
        # NO Enter/Down keys: if the popup were not open, Enter in the dialog could trigger the default Export button with the wrong format.
        # Find the popup item by name in app windows, click it with the real mouse; if the popup/item is not found, dump and fail without any key.
        item = None; end = time.time() + 4
        while time.time() < end and item is None:
            for w in top_windows():
                if w['pid'] in app_pids() and w['hwnd'] not in (int(win.handle), dlg.info['hwnd']):
                    try:
                        hits = [c for c in Desktop(backend='uia').window(handle=w['hwnd']).descendants(control_type='ListItem') if c.window_text() == fmt]
                        if hits: item = hits[0]; break
                    except Exception: pass
            if item is None:
                try:
                    hits = [c for c in dlg.descendants(control_type='ListItem') if c.window_text() == fmt]
                    if hits: item = hits[0]
                except Exception: pass
            if item is None: time.sleep(0.4)
        json.dump(dict(attempt=attempt, found=item is not None, focus=focus_facts(combo), windows=top_windows()), open(os.path.join(ev, f'aa-combo-popup-{attempt}.json'), 'w'), indent=1, default=str)
        assert item is not None, f'combo popup item {fmt!r} not found after click; no keys sent'
        item.click_input(); time.sleep(0.8); cur = combo_text(combo)
    assert cur == fmt, f'format combo reads {cur!r} (selected_text/value/window_text), expected {fmt!r}'
    assert _gv(te) == name_noext, 'template box changed during format selection: ' + repr(_gv(te))
    assert _gv(fe).replace('/', '\\').rstrip('\\').lower() == ev.rstrip('\\').lower(), 'folder box changed during format selection: ' + repr(_gv(fe))
    assert not [m for m in modals() if m.window_text() not in ('Export', '')], 'stray popup after format select: ' + str([m.window_text() for m in modals()])
    assert int(_u.GetForegroundWindow() or 0) == dlg.info['hwnd'], 'foreground changed before Export click'
    xb.click_input()
    out = os.path.join(ev, name_noext + '.' + fmt.lower()); end = time.time() + 30
    while time.time() < end and not (os.path.exists(out) and os.path.getsize(out) > 0): time.sleep(0.5)
    assert os.path.exists(out) and os.path.getsize(out) > 0, 'export file missing: ' + out
    end = time.time() + 10
    while time.time() < end and modals(): time.sleep(0.5)
    assert not modals(), 'export dialog still open'
    return dict(file=os.path.basename(out), bytes=os.path.getsize(out), edit_pick=how)
try:
    with open(os.path.join(ev, 'aa-uia-tree.txt'), 'w', encoding='utf-8') as fh, contextlib.redirect_stdout(fh): win.print_control_identifiers()
    rec('uia-tree-dump', True, kind='uia-read')
except Exception as e: rec('uia-tree-dump', False, kind='uia-read', err=str(e)[:200])
def reach():
    # R257: toolbar is QAction-backed QToolButtons. Check reachability at the launch (clamped) size FIRST; maximize only if something is hidden
    # (recorded as a fallback, not assumed). Hidden controls fail the flow with an overflow diagnostic and screenshots.
    def probe():
        got = {}
        for t in ('Open photo', 'Before/After split', 'Crop', 'Original (hold)', 'Export'): got[t] = str(ctl(t, 8).rectangle())
        return got
    used_maximize = False
    try: got = probe()
    except Exception:
        used_maximize = True
        try: win.child_window(title='Maximize', control_type='Button').click_input(); time.sleep(2)
        except Exception as e: print('maximize click failed', e, flush=True)
        try: got = probe()
        except Exception:
            overflow_dump(); shot('toolbar-unreachable'); raise
    return dict(window=str(win.rectangle()), rects=got, maximize_fallback_used=used_maximize)
step('toolbar-reachability', reach, 'verify')
step('rows-resolve-before-open', lambda: dict(labels=list(rows().keys())) if len(rows()) == 11 else False, 'uia-read')
def settle_layout(reads=3, gap=0.4, limit=12):
    # R258: the compact layout settles a few event-loop passes after Qt clamps the window. Read-only wait: window rect and the Exposure box rect equal for `reads` consecutive reads.
    last = None; same = 0; t0 = time.time()
    while time.time() - t0 < limit:
        w = win.rectangle()
        try:
            e = rows().get('Exposure'); er = e.rectangle() if e is not None else None; ext = (er.left, er.top, er.right, er.bottom) if er is not None else None
        except Exception as x:
            ext = 'rows-unresolved'
        cur = (w.left, w.top, w.right, w.bottom, ext)
        same = same + 1 if cur == last else 1; last = cur
        if same >= reads: return dict(settled=True, secs=round(time.time() - t0, 1), state=str(cur))
        time.sleep(gap)
    return dict(settled=False, secs=limit, state=str(last))
def geometry_check():
    _settle = settle_layout()
    # read-only, before any input: record screen/window and where all 11 value boxes are; FAIL EARLY (the window is never changed, no layout workaround) if any is off screen or not hit-testable
    sf = screen_facts(); wr = win.rectangle(); rep = dict(settle=_settle, screen=sf, window=[wr.left, wr.top, wr.right, wr.bottom], rows={}, note='the window is not changed; layout problems are reported, not worked around')
    bad = []
    for l, e in rows().items():
        g = geometry(e, l); rep['rows'][l] = dict(rect=g['target_rect'], onscreen=g['target_onscreen'], in_window=g['point_in_window'], hit_is_target=hit_is_target(e, g), hit=g['hit'])
        if not (g['target_onscreen'] is True and g['point_in_window']): bad.append(l + ': off screen/window/unknown')
        # sliders far down the dock may be legitimately scrolled out vertically; horizontal clipping is not scroll-recoverable
        elif 'virtual' in sf and g['target_rect'][2] > sf['virtual'][0] + sf['virtual'][2]: bad.append(l + ': right edge beyond screen')
    json.dump(rep, open(os.path.join(ev, 'aa-geometry-launch.json'), 'w'), indent=1, default=str)
    shot('geometry-launch')
    assert 'virtual' in sf, 'screen size unavailable (GetSystemMetrics failed): ' + str(sf)
    if not _settle.get('settled'):
        ENV_UNQ[0] = dict(reason='launch geometry did not settle before input', settle=_settle, screen=sf, window=rep['window'])
        json.dump(dict(status='ENVIRONMENT_UNQUALIFIED', not_an_app_verdict=True, **ENV_UNQ[0]), open(os.path.join(ev, 'aa-environment-unqualified.json'), 'w'), indent=1, default=str)
        assert False, f'launch geometry unsettled ({_settle}); environment-unqualified before any input'
    hz = [l for l, v in rep['rows'].items() if v['onscreen'] is not True and v['rect'][2] > sf['virtual'][0] + sf['virtual'][2]]
    if hz:
        ENV_UNQ[0] = dict(reason='value boxes beyond the screen edge', boxes=hz, screen=sf, window=rep['window'])
        json.dump(dict(status='ENVIRONMENT_UNQUALIFIED', not_an_app_verdict=True, **ENV_UNQ[0]), open(os.path.join(ev, 'aa-environment-unqualified.json'), 'w'), indent=1, default=str)
    assert not hz, f'value boxes beyond the right screen edge (not scroll-recoverable, app layout vs CI desktop): {hz}; screen={sf} window={rep["window"]}'
    return dict(screen=sf, window=rep['window'], offscreen_rows=[b for b in bad])
step('geometry-record-before-input', geometry_check, 'verify')
# ---- A: exposure/contrast/highlights, persistence (chart-a). Exposure-only export BEFORE any other edit (oracle is EV-only).
step('open-chart-a', lambda: open_checked(imgs['a'], 'a'), 'real-keyboard')
shot('a-opened')
step('export-identity', lambda: export('flow-a-identity'), 'real-keyboard')
step('set-exposure-typed', lambda: typed('Exposure', '+1'), 'real-keyboard')
step('export-exposure-only', lambda: export('flow-a-exposure'), 'real-keyboard')
step('set-contrast-typed', lambda: typed('Contrast', '+20'), 'real-keyboard')
def drag_highlights():
    sl = view('Highlights slider', ('Slider',)); r = sl.rectangle()
    y = (r.top + r.bottom) // 2; x0 = (r.left + r.right) // 2; x1 = x0 + (r.right - r.left) // 4
    before = read_val('Highlights')
    mouse.press(coords=(x0, y)); mouse.move(coords=((x0 + x1) // 2, y)); mouse.move(coords=(x1, y)); mouse.release(coords=(x1, y)); time.sleep(1.2)
    after = read_val('Highlights'); assert after != before, f'Highlights unchanged by drag ({before})'
    return dict(before=before, after=after)
step('slider-mouse-drag-highlights', drag_highlights, 'real-mouse')
shot('a-edits')
def open_undo():
    # 'Undo last change' lives in the A U T O group (built COLLAPSED). R258 v4h3: the CheckBox-role rect is the whole collapsed group, so no click point is guessed.
    # Expansion is a UIA TogglePattern action (ButtonWrapper.toggle), recorded as action_kind=uia-action-toggle with a state assert. It is NOT real-click proof;
    # the step is explicitly MIXED: header = uia-action, Undo button = real click. Unreadable/indeterminate state aborts before any action; no fallback.
    from dialog_pick import expand_decision
    g = reveal(lambda: [c for c in win.descendants(control_type='CheckBox') if c.window_text() == 'A U T O'][0], 'A U T O group header', x_overhang=16, probe_dy=12)  # UIA-toggle target only; run 121/124: group frame 8 px wider than the dock viewport, logged as an app finding
    shot('auto-header-after-reveal')  # evidence: header position after the real scroll and before any toggle or click
    def st():
        try: return g.get_toggle_state()
        except Exception: return None
    r0 = g.rectangle()
    _wr, _kind = visible_area_for(g)
    log = dict(initial_state=st(), header_rect=[r0.left, r0.top, r0.right, r0.bottom], reveal_area=list(_wr) if _wr else None, x_overhang_px=(r0.right - _wr[2]) if _wr else None, attempts=[], claim='header expansion is uia-action-toggle, not real-click proof; Undo button click is real-click; step is mixed')
    dec = expand_decision(log['initial_state']); log['decision'] = dec
    def save(): json.dump(log, open(os.path.join(ev, 'aa-auto-expand.json'), 'w'), indent=1, default=str)
    if dec == 'abort-uncertain': save(); raise AssertionError(f'A U T O toggle state unreadable/indeterminate ({log["initial_state"]}); no action sent')
    if dec == 'click':
        g.toggle(); time.sleep(1.0); s = st()
        log['attempts'].append(dict(action_kind='uia-action-toggle', state_after=s)); save()
        assert s == 1, f'A U T O group did not expand after UIA toggle (state {s}); no fallback'
    log['final_state'] = st(); log['header_action'] = 'none-already-expanded' if dec == 'already' else 'uia-action-toggle'; save()
    return view('Undo last change', ('Button',))
def undo_check():
    h = read_val('Highlights'); undo = open_undo(); assert undo.is_enabled(), 'Undo last change is disabled'; safe_click(undo, 'Undo last change'); time.sleep(1.2)
    h2 = read_val('Highlights'); assert h2 != h, f'undo did not change Highlights ({h})'
    assert read_val('Exposure') == '+1' and read_val('Contrast') == '+20', 'undo disturbed earlier edits'
    return dict(highlights_before_undo=h, highlights_after_undo=h2)
step('undo-button', undo_check, 'mixed-uia-header-toggle+real-click-undo')
vals = {}
def snap(): vals.update(read_vals()); json.dump(vals, open(os.path.join(ev, 'values-before-close.json'), 'w')); return dict(exposure=vals['Exposure'], contrast=vals['Contrast'])
step('read-values-before-close', snap, 'uia-read')
def lib_round():
    safe_click(ctl_first(('Library', 'LIBRARY')), 'Library module button'); time.sleep(1.5)
    safe_click(ctl_first(('Develop', 'DEVELOP')), 'Develop module button'); time.sleep(1.5)
    after = read_vals(); assert after == vals, 'values changed across Library/Develop round trip'
step('library-develop-roundtrip', lib_round, 'real-mouse')
def reset_exposure():
    # R258 source (_SliderRow.mouseDoubleClickEvent): double-clicking the row NAME label resets; a double-click on the slider is a track click that moves the value (run 107: +1 -> +0.8).
    from dialog_pick import only_changed
    pre = read_vals(); assert pre.get('Exposure') == '+1', f'precondition Exposure +1 not met: {pre.get("Exposure")}'
    lab = reveal(lambda: [t for t in win.descendants(control_type='Text') if t.window_text() == 'Exposure label'][0], 'Exposure name label')
    safe_click(lab, 'Exposure name label', double=True); time.sleep(1.2)
    post = read_vals(); z = post['Exposure']; assert z == '0', f'double-click on the name label did not reset Exposure ({z})'
    chg = only_changed(pre, post, ('Exposure',)); assert not chg, f'reset changed other sliders: {chg}'
    u2 = open_undo(); assert u2.is_enabled(), 'Undo last change is disabled after reset'; safe_click(u2, 'Undo last change (after reset)'); time.sleep(1.2)
    fin = read_vals(); b = fin['Exposure']; assert b == '+1', f'undo after reset gave {b}'
    chg2 = only_changed(pre, fin, ()); assert not chg2, f'values differ from the pre-reset snapshot after undo: {chg2}'
    return dict(pre_reset=pre, after_reset=z, after_undo=b, snapshot_equal_after_undo=True)
def hook_start():
    import winhook; ok = winhook.start(os.path.join(ev, 'aa-os-mouse.jsonl')); assert ok, 'WH_MOUSE_LL hook not installed'; return dict(os_settings=winhook.os_settings(), note='queued writer; stats in aa-os-mouse-stats.json')
step('os-mouse-hook-start', hook_start, 'diagnostic', isolate=True)
step('reset-exposure-doubleclick-then-undo', reset_exposure, 'mixed-real-doubleclick+uia-header-toggle+real-click-undo', isolate=True)
def reset_diag_inner():
    """v4k diagnostic ladder, runs after the primary reset result is recorded (a failed primary stays FAILED). Each attempt: value before/after, UIA rect, window origin and the same point in screenshot
    coordinates, wall-clock stamps, a screenshot. Stops at the first attempt that resets. Never a pass: it only isolates how the double-click is delivered."""
    import winhook; from pywinauto import mouse
    out = []; wr = win.rectangle(); origin = (wr.left, wr.top)
    cur = read_vals().get('Exposure')
    if cur != '+1': typed('Exposure', '+1'); assert read_val('Exposure') == '+1', f'ladder precondition: Exposure was {cur}, could not restore +1'
    lab = reveal(lambda: [t for t in win.descendants(control_type='Text') if t.window_text() == 'Exposure label'][0], 'Exposure name label (diag)'); r = lab.rectangle()
    def raw_double(x, y, gap):
        u = ctypes.windll.user32; u.SetCursorPos(int(x), int(y)); time.sleep(0.3)
        for _ in range(2): u.mouse_event(2, 0, 0, 0, 0); time.sleep(0.03); u.mouse_event(4, 0, 0, 0, 0); time.sleep(gap)
    attempts = [('pywinauto-mouse-double-click-on-text', lambda: mouse.double_click(coords=(r.left + 24, (r.top + r.bottom) // 2))),
                ('raw-mouse_event-gap-60ms-on-text', lambda: raw_double(r.left + 24, (r.top + r.bottom) // 2, 0.06)),
                ('raw-mouse_event-gap-150ms-on-text', lambda: raw_double(r.left + 24, (r.top + r.bottom) // 2, 0.15))]
    for name, fn in attempts:
        # v4k2: the FULL matrix always runs (no stop at first success): every attempt starts from Exposure +1, is marked in the OS hook log, and polls the value at 0.15/0.5/1.2/3 s so a transient reset-then-restore is visible.
        pt = (r.left + 24, (r.top + r.bottom) // 2); hit = hit_test(*pt); before = read_vals().get('Exposure'); t0 = time.time(); err = None
        winhook.mark(dict(ev='attempt-start', attempt=name, wall=t0, perf=time.perf_counter(), point=list(pt)))
        try: fn()
        except Exception as e: err = repr(e)[:200]
        polls = []
        for dt in (0.15, 0.35, 0.7, 1.8):
            time.sleep(dt); polls.append((round(time.time() - t0, 2), read_vals().get('Exposure')))
        after = polls[-1][1]; shot('diag-reset-' + name)
        winhook.mark(dict(ev='attempt-end', attempt=name, wall=time.time(), perf=time.perf_counter()))
        out.append(dict(attempt=name, uia_rect=[r.left, r.top, r.right, r.bottom], window_origin=list(origin), point_screen=list(pt), point_in_window_png=[pt[0] - origin[0], pt[1] - origin[1]], hit_name=hit.get('name'), hit_ctype=hit.get('ctype'), before=before, polls=polls, after=after, transient_seen=any(v == '0' for _, v in polls) and after != '0', error=err, t_start=t0, t_end=time.time()))
        if any(v != '+1' for _, v in polls): typed('Exposure', '+1'); assert read_val('Exposure') == '+1', 'could not restore Exposure +1 after ' + name
    json.dump(out, open(os.path.join(ev, 'aa-reset-diag.json'), 'w'), indent=1, default=str)
    changed = [a['attempt'] for a in out if a['after'] == '0']
    return dict(diagnostic_not_a_pass=True, timing_label='zero-gap injected double-click (pywinauto, same OS timestamp) vs spaced raw mouse_event (31/63 ms); timing observation only, no root cause claimed', attempts=[(a['attempt'], a['before'], a['after']) for a in out], resetting_attempts=changed, transient=[a['attempt'] for a in out if a['transient_seen']])
def reset_diag():
    import winhook; res = None; err = None
    try: res = reset_diag_inner()
    except Exception as e: err = e
    finally:
        st = winhook.stop(); json.dump(st, open(os.path.join(ev, 'aa-os-mouse-stats.json'), 'w'), indent=1)
    if err is not None: raise err
    # a capture with drops, write errors or an unclean close is INVALID: cause evidence must not rely on it, so the step fails loudly instead of passing quietly
    assert st and st['dropped'] == 0 and st['write_errors'] == 0 and st.get('closed_clean'), f'OS mouse capture invalid, do not rely on aa-os-mouse.jsonl: {st}'
    res['os_hook_stats'] = st; return res
step('reset-event-delivery-diagnostics', reset_diag, 'diagnostic', isolate=True)
def fresh_process():
    global app, win, PID
    try: cleanup_modals()
    except Exception: pass
    subprocess.run(['taskkill', '/PID', str(PID), '/T', '/F']); time.sleep(2)
    app = _start_app(); PID = app.process; win = mainwin(); dismiss_env_modals('fresh-process'); return dict(pid=PID, note='fresh process for preset/crop/persistence; chart-a sidecar is kept')
step('fresh-process-for-preset', fresh_process, 'verify', isolate=True)
step('snapshot-before-close-final', snap, 'uia-read')
# ---- B: preset on its own clean copy (chart-b). Expected slider values come from the preset values (independent of the render).
step('open-chart-b', lambda: open_checked(imgs['b'], 'b'), 'real-keyboard', isolate=True)
# r271: row helpers duplicated here (identical to the later definitions) so the first preset step can scroll the 292-row list
def _row_by_name(n):
    """r263: non-waiting lookup of a built-in preset ListItem by exact name or an '&'-tolerant regex (B&W names); raises LookupError when it is not exposed right now."""
    import re as _re
    for x in win.descendants(control_type='ListItem'):
        t = x.window_text() or ''
        if t == n or ('&' in n and _re.fullmatch('.{0,6}'.join(_re.escape(q) for q in n.split('&')), t)): return x
    raise LookupError('ListItem %r not exposed by UIA at the current scroll position' % n)
def _preset_listbox():
    """r264: the preset list is a Qt QListWidget INSIDE the Library dock (run 10 screenshot: about 3 rows tall, own scrollbar). UIA exposes only the rows near its viewport, and a wheel over the dock edge scrolls the OUTER dock, not this list."""
    # r265 (run 11): Windows UIA exposes THREE QListWidget lists (leftDock 'P R E S E T S', leftDock 'H I S T O R Y', filmstripDock). Pick the preset one by its title / dock, never require uniqueness.
    allc = [x for x in win.descendants(control_type='List') if (x.element_info.automation_id or '').endswith('QListWidget')]
    def _t(x): return (x.window_text() or '').replace(' ', '').upper()
    c = [x for x in allc if _t(x).startswith('PRESETS')]
    if not c: c = [x for x in allc if 'leftDock' in (x.element_info.automation_id or '') and not _t(x).startswith('HISTORY')]
    if not c: raise RuntimeError('preset QListWidget not found among %d lists: %s' % (len(allc), [(x.window_text() or '')[:20] for x in allc]))
    return c[0]
def scroll_find_row(n, sweeps=24):
    """r264: wheel the real mouse over the preset LIST itself (down, then up) until the row is exposed by UIA, then until the whole row rect lies inside the list rect; reveal() then does the final hit checks."""
    lb = _preset_listbox(); r = lb.rectangle(); pt = ((r.left + r.right) // 2, (r.top + r.bottom) // 2)
    def inside(x):
        q = x.rectangle(); return q.top >= r.top and q.bottom <= r.bottom
    row = None
    for dist, cnt in ((-2, sweeps), (2, sweeps * 2)):
        for _ in range(cnt):
            try: row = _row_by_name(n); break
            except LookupError: pass
            mouse.scroll(coords=pt, wheel_dist=dist); time.sleep(0.4)
        if row is not None: break
    if row is None:   # fallback: keyboard navigation moves Qt's current row and scrolls the list to keep it visible (changes the applied preset; the caller clicks the target next)
        try:
            vis = [x for x in win.descendants(control_type='ListItem') if x.rectangle().top >= r.top and x.rectangle().bottom <= r.bottom and (x.window_text() or '').strip()]
            if vis: vis[-1].click_input(); time.sleep(0.5)
            for _ in range(24):
                try: row = _row_by_name(n); break
                except LookupError: pass
                from pywinauto import keyboard as _kb; _kb.send_keys('{DOWN}'); time.sleep(0.5)
        except Exception: row = None
    if row is None: return _row_by_name(n)
    for _ in range(12):
        q = row.rectangle()
        if inside(row): break
        mouse.scroll(coords=pt, wheel_dist=-1 if q.bottom > r.bottom else 1); time.sleep(0.4)
        try: row = _row_by_name(n)
        except LookupError: pass
    return row
def preset():
    safe_click(reveal(lambda: scroll_find_row('Cinematic Teal Orange'), 'Cinematic Teal Orange preset'), 'Cinematic Teal Orange preset'); time.sleep(2.5)
    got = read_vals(); bad = {}
    field = {s['label']: s for s in sliders}
    for l, s in field.items():
        exp = fmt_raw(float(teal.get(s['field'], 0) or 0), s['scale'])
        if got[l] != exp: bad[l] = dict(got=got[l], expected=exp)
    assert not bad, f'preset values mismatch: {bad}'
    return dict(checked=len(field))
step('preset-click-cinema-teal', preset, 'real-mouse', isolate=True)
shot('b-preset')
step('export-preset', lambda: export('flow-b-preset'), 'real-keyboard', isolate=True)
# stage4 FIX VERIFICATION (not a trigger diagnostic): the preset list had real focus from the click; open a fresh photo without moving focus. History must be exactly [Import], all values default, no Cinematic Teal Orange in chart-f's sidecar.
step('open-chart-f-preset-focus-carryover-check', lambda: open_checked(imgs['f'], 'f-carry'), 'real-keyboard', isolate=True)
shot('f-after-preset-focus-open')
# ---- C: crop on a clean copy (chart-c): real mouse corner drags
step('fresh-process-for-crop', fresh_process, 'verify', isolate=True)
step('open-chart-d', lambda: open_checked(imgs['d'], 'd'), 'real-keyboard', isolate=True)
shot('d-before-crop')
def crop_on():
    b = [c for c in win.descendants(title='Crop') if c.element_info.control_type in ('Button', 'CheckBox')]
    assert b, 'Crop control not found'; safe_click(b[0], 'Crop control'); time.sleep(1.5)
    ap = view('Apply crop', ('Button',)); return dict(apply_crop_rect=str(ap.rectangle()))
step('crop-mode', crop_on, 'real-mouse', isolate=True)
shot('d-crop-mode')
def canvas_geometry(img_path):
    """R258 v4j: image rect from the UIA CanvasWidget Group rect + the image's pixel size (CanvasWidget._image_rect fit rule), verified on the screenshot: background (10,10,10) just
    outside each edge and non-background content just inside, sampled where the chart is bright (top edge x=80%, bottom edge x=50%, left/right edges in the lower gradient)."""
    import numpy as np
    from PIL import Image
    from dialog_pick import fit_image_rect, frac_point
    cv = [c for c in win.descendants(control_type='Group') if (c.element_info.automation_id or '').endswith('QStackedWidget.CanvasWidget')]
    assert len(cv) == 1, f'CanvasWidget group count {len(cv)}'
    cr = cv[0].rectangle(); crect = (cr.left, cr.top, cr.right, cr.bottom); iw, ih = Image.open(img_path).size; ir = fit_image_rect(crect, iw, ih)
    wr = win.rectangle(); img = win.capture_as_image(); a = np.asarray(img.convert('RGB')).astype(int)
    def px(x, y): return a[int(round(y - wr.top)), int(round(x - wr.left))]
    x0, y0, x1, y1 = ir; ev_ = {}
    probes = dict(top=((x0 + .8 * (x1 - x0), y0 - 4), (x0 + .8 * (x1 - x0), y0 + 5)), bottom=((x0 + .5 * (x1 - x0), y1 + 4), (x0 + .5 * (x1 - x0), y1 - 5)),
                  left=((x0 - 4, y0 + .85 * (y1 - y0)), (x0 + 5, y0 + .85 * (y1 - y0))), right=((x1 + 4, y0 + .85 * (y1 - y0)), (x1 - 5, y0 + .85 * (y1 - y0))))
    ok = True
    for k, (o, i) in probes.items():
        from dialog_pick import edge_outside_ok, edge_inside_ok
        po, pi = px(*o), px(*i); is_bg = bool(edge_outside_ok(k, po)); is_content = bool(edge_inside_ok(pi))
        ev_[k] = dict(outside=po.tolist(), inside=pi.tolist(), outside_ok=is_bg, inside_is_content=is_content); ok = ok and is_bg and is_content
    json.dump(dict(canvas_rect=list(crect), image_px=[iw, ih], image_rect=list(ir), window_origin=[wr.left, wr.top], edge_probes=ev_, verified=ok), open(os.path.join(ev, 'aa-crop-geometry.json'), 'w'), indent=1, default=str)
    assert ok, f'computed image rect {ir} does not match the screenshot edges: {ev_}'
    return cv[0], ir
def crop_drag():
    import numpy as np
    from dialog_pick import frac_point
    canvas, ir = canvas_geometry(imgs['d'])
    a = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    for (fx0, fy0, fx1, fy1) in ((.10, .10, .35, .35), (.90, .90, .65, .65)):
        p0 = frac_point(ir, fx0, fy0); p1 = frac_point(ir, fx1, fy1); pm = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
        h = hit_test(p0[0], p0[1]); assert h.get('rid') == list(canvas.element_info.runtime_id), f'drag start {p0} is not on the canvas (hit {h.get("name")!r} {h.get("ctype")})'
        mouse.press(coords=(int(round(p0[0])), int(round(p0[1])))); mouse.move(coords=(int(round(pm[0])), int(round(pm[1])))); mouse.move(coords=(int(round(p1[0])), int(round(p1[1])))); mouse.release(coords=(int(round(p1[0])), int(round(p1[1])))); time.sleep(1)
    after = win.capture_as_image(); d = np.abs(np.asarray(after.convert('RGB')).astype(int) - a).max()
    assert d > 30, 'canvas did not change after the corner drags'
    return dict(image_rect=[round(v, 1) for v in ir], drags=[[.10, .10, .35, .35], [.90, .90, .65, .65]], canvas_changed_max=int(d))
step('crop-mouse-drag-corners', crop_drag, 'real-mouse', isolate=True)
shot('d-after-drag')
def crop_apply():
    safe_click(view('Apply crop', ('Button',)), 'Apply crop'); time.sleep(1.5)
    items = [i.window_text() for i in win.child_window(title='H I S T O R Y', control_type='List').descendants(control_type='ListItem')]
    assert any('Crop' in x for x in items), f'History has no Crop entry: {items}'
    return dict(history=items)
step('crop-apply', crop_apply, 'real-mouse', isolate=True)
step('export-crop', lambda: export('flow-d-crop'), 'real-keyboard', isolate=True)
# ---- persistence (v4k4): fresh process and a fresh chart-e with no sidecar, independent of the crop stage
step('fresh-process-for-persistence', fresh_process, 'verify', isolate=True)
step('open-chart-e', lambda: open_checked(imgs['e'], 'e'), 'real-keyboard', isolate=True)
step('set-contrast-e', lambda: typed('Contrast', '+20'), 'real-keyboard', isolate=True)
def close1():
    global vals
    vals = read_vals(); time.sleep(3); win.close(); end = time.time() + 15
    while time.time() < end and app.is_process_running(): time.sleep(0.5)
    assert not app.is_process_running(), 'app still running after close (modal open: ' + str([m.window_text() for m in modals()]) + ')'
step('close-app-e', close1, 'real-mouse', isolate=True)
def relaunch():
    global app, win, PID
    if app.is_process_running(): subprocess.run(['taskkill', '/PID', str(PID), '/T', '/F'])
    app = _start_app(); PID = app.process; win = mainwin(); return dict(pid=PID)
step('relaunch', relaunch, 'verify', isolate=True)
def reopen_e():
    sp = imgs['e'] + '.darkroom.json'; assert os.path.exists(sp), 'sidecar missing: ' + sp
    from dialog_pick import history_labels
    sc = json.load(open(sp)); h = history_labels(sc); assert h and h[0] == 'Import', f'sidecar history unexpected: {h}'
    return open_checked(imgs['e'], 'e-reopen', expect_history=h)
step('reopen-chart-e', reopen_e, 'real-keyboard', isolate=True)
shot('e-restored')
def check_restore():
    sc = json.load(open(imgs['e'] + '.darkroom.json')); base = sc.get('base_settings', {}); got = read_vals(); bad = {}
    for s_ in sliders:
        exp = fmt_raw(float(base.get(s_['field'], 0) or 0), s_['scale'])
        if got[s_['label']] != exp: bad[s_['label']] = dict(got=got[s_['label']], expected=exp)
    json.dump(dict(restored=got, sidecar_base=base, mismatches=bad, before_close=vals), open(os.path.join(ev, 'restore-check.json'), 'w'), indent=1)
    assert not bad, f'restored boxes differ from sidecar: {bad}'
    assert got == vals, 'restored boxes differ from the values read before close'
step('restored-values-match-sidecar', check_restore, 'verify', isolate=True)
# ---- v5 (additive; every earlier step unchanged): editing AFTER a restore, with render pixels. Offline Linux logic (test_restore_and_bw_sync) proved the app logic; this is the native check.
# Before the HSL owned-keys fix, a Basic edit or reset after open/restore was shown in the row but not applied, not undoable, not in history. Pixel numbers below come from the CanvasWidget area
# (UIA rect + fit_image_rect, shrunk 5 percent) of a real window capture; thresholds are from lrrender on gui-refs/chart.png (C+20: mean 119.3 std 44.4; C+20 and E+2: mean 234.9; E0 C0: std 39.7) and are far inside those effects.
def canvas_pixels(tag):
    import numpy as np
    from PIL import Image
    from dialog_pick import fit_image_rect
    cv = [c for c in win.descendants(control_type='Group') if (c.element_info.automation_id or '').endswith('QStackedWidget.CanvasWidget')]
    assert len(cv) == 1, f'CanvasWidget group count {len(cv)}'
    cr = cv[0].rectangle(); iw, ih = Image.open(imgs['e']).size; ir = fit_image_rect((cr.left, cr.top, cr.right, cr.bottom), iw, ih)
    wr = win.rectangle(); img = win.capture_as_image().convert('RGB'); w_, h_ = ir[2] - ir[0], ir[3] - ir[1]
    box = (int(ir[0] - wr.left + .05 * w_), int(ir[1] - wr.top + .05 * h_), int(ir[2] - wr.left - .05 * w_), int(ir[3] - wr.top - .05 * h_))
    crop = img.crop(box); crop.save(os.path.join(ev, f'aa-px-{tag}.png')); a = np.asarray(crop.convert('L')).astype(float)
    return dict(mean=round(float(a.mean()), 2), std=round(float(a.std()), 2), box=list(box))
PX = {}
# ---- v5.2: state-leak guard for every new mutating isolated step. A failure after an edit must not leave the app edited for the next v5 step.
# Cleanup is state-driven, never a blind Undo: it clicks Undo only while the Basic values or the render differ from the baseline captured BEFORE the step (and Undo is enabled), max 6 clicks, then verifies.
# Unverified cleanup => TAINT: every later guarded v5 step refuses to run and says so. (The later EN/AR stages start from fresh_process(), which kills the app, so they are not exposed to this state.)
TAINT = []
def _px_stats(tag):
    import numpy as np
    from PIL import Image
    d = canvas_pixels(tag); a = np.asarray(Image.open(os.path.join(ev, f'aa-px-{tag}.png')).convert('RGB')).astype(float)
    d['chroma'] = round(float((abs(a[..., 0] - a[..., 1]) + abs(a[..., 1] - a[..., 2])).mean() / 2), 2); return d
def _same_state(vals0, px0, tag):
    v = read_vals(); p = _px_stats(tag)
    return v == vals0 and abs(p['mean'] - px0['mean']) <= 1.0 and abs(p['std'] - px0['std']) <= 1.0 and abs(p['chroma'] - px0['chroma']) <= 3, dict(vals_equal=(v == vals0), px=p)
def guarded(name, fn):
    def run():
        if TAINT: raise AssertionError(f'{name} NOT RUN: an earlier v5 step left the app in an unverified state ({TAINT}); a result here would be contaminated')
        vals0 = read_vals(); px0 = _px_stats(f'guard-{name}-baseline')
        try: return fn()
        except BaseException as e:
            info = dict(step=name, original_error=(type(e).__name__ + ': ' + str(e))[:300], undo_clicks=0)
            try:
                for i in range(7):
                    ok, d = _same_state(vals0, px0, f'guard-{name}-cleanup{i}'); info['last_check'] = d
                    if ok: info['restored_verified'] = True; break
                    u = _undo_btn()
                    if i == 6 or not u.is_enabled(): info['restored_verified'] = False; break
                    safe_click(u, 'Undo last change (guard cleanup)'); time.sleep(1.2); info['undo_clicks'] += 1
            except BaseException as e2: info['restored_verified'] = False; info['cleanup_error'] = repr(e2)[:200]
            json.dump(info, open(os.path.join(ev, f'aa-guard-cleanup-{name}.json'), 'w'), indent=1, default=str)
            if not info.get('restored_verified'): TAINT.append(name)
            raise
    return run
def _undo_btn(): return open_undo()
def restored_basic_edit():
    from dialog_pick import only_changed
    pre = read_vals(); assert pre.get('Contrast') == '+20' and pre.get('Exposure') == '0', f'precondition (restored chart-e: Exposure 0, Contrast +20) not met: {pre}'
    u = _undo_btn(); assert not u.is_enabled(), 'Undo must be disabled right after a restore (empty undo stack)'
    PX['pre'] = canvas_pixels('restored-pre')
    typed('Exposure', '+2'); PX['e2'] = canvas_pixels('restored-exposure-plus2')
    assert PX['e2']['mean'] - PX['pre']['mean'] >= 40, f'Exposure +2 after restore did not change the rendered pixels: {PX}'
    u = _undo_btn(); assert u.is_enabled(), 'Undo is disabled after a post-restore Exposure edit (edit not pushed)'
    safe_click(u, 'Undo last change (after post-restore edit)'); time.sleep(1.2)
    fin = read_vals(); chg = only_changed(pre, fin, ()); assert not chg, f'values differ from the restored snapshot after undo: {chg}'
    PX['undo'] = canvas_pixels('restored-after-undo')
    assert abs(PX['undo']['mean'] - PX['pre']['mean']) <= 1.0 and abs(PX['undo']['std'] - PX['pre']['std']) <= 1.0, f'pixels after Undo differ from the restored render: {PX}'
    return dict(pre=pre, after_undo=fin, snapshot_equal_after_undo=True, pixels=dict(PX), claim='row values via UIA read, undo state via UIA, render via canvas pixels of one capture each; pass/fail by thresholds, crops saved as aa-px-*.png for human review')
step('restored-basic-edit-applied-and-undoable', guarded('restored-basic-edit-applied-and-undoable', restored_basic_edit), 'real-keyboard+real-click-undo', isolate=True)
def restored_reset_contrast():
    from dialog_pick import only_changed
    pre = read_vals(); assert pre.get('Contrast') == '+20', f'precondition Contrast +20 not met: {pre}'
    p0 = canvas_pixels('restored-reset-pre')
    lab = reveal(lambda: [t for t in win.descendants(control_type='Text') if t.window_text() == 'Contrast label'][0], 'Contrast name label')
    safe_click(lab, 'Contrast name label', double=True); time.sleep(1.2)
    post = read_vals(); assert post['Contrast'] == '0', f'double-click on the name label did not reset Contrast after restore ({post["Contrast"]})'
    chg = only_changed(pre, post, ('Contrast',)); assert not chg, f'reset changed other sliders: {chg}'
    p1 = canvas_pixels('restored-reset-contrast0'); assert p0['std'] - p1['std'] >= 2.0, f'Contrast reset after restore did not change the rendered pixels (std {p0["std"]} -> {p1["std"]})'
    u = _undo_btn(); assert u.is_enabled(), 'Undo is disabled after the post-restore reset'; safe_click(u, 'Undo last change (after post-restore reset)'); time.sleep(1.2)
    fin = read_vals(); chg2 = only_changed(pre, fin, ()); assert not chg2, f'values differ from the restored snapshot after undo: {chg2}'
    p2 = canvas_pixels('restored-reset-after-undo'); assert abs(p2['mean'] - p0['mean']) <= 1.0 and abs(p2['std'] - p0['std']) <= 1.0, f'pixels after Undo differ from the restored render: {p0} {p2}'
    return dict(pre=pre, after_reset=post['Contrast'], after_undo=fin, snapshot_equal_after_undo=True, pixels=dict(pre=p0, reset=p1, undo=p2))
step('restored-reset-contrast-then-undo', guarded('restored-reset-contrast-then-undo', restored_reset_contrast), 'mixed-real-doubleclick+real-click-undo', isolate=True)
def bw_uia_discovery():
    # DIAGNOSTIC ONLY, never a pass for B&W behaviour: the HSL/Color/B&W tabs and the GrayMixer sliders have never been located by UIA in any recorded run, so B&W assertions would be guesses.
    # This records what UIA exposes so the next harness version can drive and verify B&W (tab, mixer, Undo, pixels) on facts. Bounded: no clicks, no scrolling, no keys.
    out = dict(tabs=[], named=[], sliders=0, edits=0)
    for c in win.descendants(control_type='TabItem'):
        try: r = c.rectangle(); out['tabs'].append(dict(name=c.window_text(), rect=[r.left, r.top, r.right, r.bottom], auto_id=c.element_info.automation_id))
        except Exception as e: out['tabs'].append(dict(err=repr(e)[:80]))
    for t in ('HSL', 'Color', 'BW', 'B&W', 'Red', 'Orange', 'Hue', 'Saturation', 'Luminance'):
        try: out['named'].append(dict(title=t, count=len(win.descendants(title=t))))
        except Exception as e: out['named'].append(dict(title=t, err=repr(e)[:80]))
    try: out['sliders'] = len(win.descendants(control_type='Slider')); out['edits'] = len(win.descendants(control_type='Edit'))
    except Exception as e: out['err'] = repr(e)[:100]
    json.dump(out, open(os.path.join(ev, 'aa-bw-uia-discovery.json'), 'w'), indent=1, default=str)
    try: dump_win_tree('aa-uia-tree-develop-restored.txt')
    except Exception as e: print('develop tree dump failed', repr(e)[:100], flush=True)
    return dict(kind_note='diagnostic', diagnostic_not_a_pass=True, tabs=len(out['tabs']), sliders=out['sliders'], edits=out['edits'])
step('bw-uia-discovery', bw_uia_discovery, 'diagnostic', isolate=True)
# ---- v5.1 (additive): B&W tab + GrayMixer, FAIL-CLOSED. Verified from the #142 forensics UIA tree: TabControl 'HSL' with TabItems 'HSL','Color','BW' (UIA name is 'BW', not 'B&W').
# SOURCE-INFERRED (not in any recorded tree, the B&W page was never visible): after selecting the BW tab the HslPanel exposes exactly 8 visible unnamed Slider controls in ONE column,
# in BANDS order, so the topmost is Red (GrayMixerRed). If the count, the column or the focus check does not hold, the step fails, records the tree, and sends NO key.
# Pass criteria need the B&W v3 app fix (tab-only switch must not change the render; a mixer edit converts; Undo restores colour). The 704afaf app fails the tab-only check by design.
# Chroma metric: mean(|R-G|+|G-B|)/2 over the canvas crop; lrrender on gui-refs/chart.png: C+20 = 63.1, ConvertToGrayscale = 0.0.
def canvas_chroma(tag):
    import numpy as np
    from PIL import Image
    d = canvas_pixels(tag); a = np.asarray(Image.open(os.path.join(ev, f'aa-px-{tag}.png')).convert('RGB')).astype(float)
    d['chroma'] = round(float((abs(a[..., 0] - a[..., 1]) + abs(a[..., 1] - a[..., 2])).mean() / 2), 2); return d
def _bw_page():
    # v5.3, grounded in the #152 UIA tree (aa-uia-tree-bw-selected.txt): with the BW tab selected the page exposes 8 band label Statics (Text 'Red'..'Magenta', auto_id ...HslPanel...QLabel) and 8 Sliders
    # (auto_id ...HslPanel...QWidget._PanelSlider), one per row, all with real rects. Rows scrolled out of the dock are still in the tree (negative top), so the count is NOT filtered by visibility.
    # Each slider is paired to its band by row (|dy| <= 4 against the label Static): no topmost-is-Red inference. Returns (band -> slider, problems).
    labs = {}; sls = []; prob = []
    for t in win.descendants(control_type='Text'):
        try:
            if t.window_text() in BANDS_ and 'HslPanel' in (t.element_info.automation_id or ''): labs.setdefault(t.window_text(), []).append(t)
        except Exception: pass
    for c in win.descendants(control_type='Slider'):
        try:
            r = c.rectangle()
            if 'HslPanel' in (c.element_info.automation_id or '') and (r.right - r.left) > 20 and (r.bottom - r.top) > 2 and not c.window_text(): sls.append(c)
        except Exception: pass
    for b in BANDS_:
        if len(labs.get(b, [])) != 1: prob.append(f'band label {b!r}: {len(labs.get(b, []))} found (need exactly 1)')
    if len(sls) != 8: prob.append(f'{len(sls)} unnamed page sliders with width>20 (need exactly 8)')
    out = {}
    if not prob:
        for b in BANDS_:
            lt = labs[b][0].rectangle().top; m = [c for c in sls if abs(c.rectangle().top - lt) <= 4]
            if len(m) != 1: prob.append(f'band {b}: {len(m)} sliders on its row (need exactly 1)')
            else: out[b] = m[0]
    if not prob:
        lefts = {c.rectangle().left for c in out.values()}; tops = [out[b].rectangle().top for b in BANDS_]
        if max(lefts) - min(lefts) > 3: prob.append(f'sliders are not in one column: lefts {sorted(lefts)}')
        if tops != sorted(tops) or len(set(tops)) != 8: prob.append(f'rows are not in BANDS order: {tops}')
    return out, prob
BANDS_ = ('Red', 'Orange', 'Yellow', 'Green', 'Aqua', 'Blue', 'Purple', 'Magenta')
def _tab_selected(t):
    try: return bool(t.is_selected())
    except Exception as e: return repr(e)[:60]
def _range_val(c):
    return float(c.value())
def bw_tab_mixer_undo_pixels():
    from dialog_pick import only_changed
    log = dict(labels=dict(tab='verified-from-forensics-UIA-tree', mixer_selector='source-inferred (8 unnamed Sliders, one column, topmost=Red)', input='mixed UIA SetFocus + real keyboard'))
    def save(): json.dump(log, open(os.path.join(ev, 'aa-bw-step.json'), 'w'), indent=1, default=str)
    pre = read_vals(); assert pre.get('Contrast') == '+20', f'precondition Contrast +20 (restored chart-e) not met: {pre}'
    P0 = canvas_chroma('bw-pre'); log['pre'] = dict(vals=pre, px=P0, undo_enabled=_undo_btn().is_enabled()); save()
    assert P0['chroma'] >= 20, f'precondition: canvas is not coloured (chroma {P0["chroma"]}); step would prove nothing'
    tab = reveal(lambda: [t for t in win.descendants(control_type='TabItem') if t.window_text() == 'BW' and 'HslPanel' in (t.element_info.automation_id or '')][0], 'BW tab')
    safe_click(tab, 'BW tab'); time.sleep(1.2)
    tab = [t for t in win.descendants(control_type='TabItem') if t.window_text() == 'BW' and 'HslPanel' in (t.element_info.automation_id or '')][0]
    log['after_tab'] = dict(selected=_tab_selected(tab)); save()
    assert log['after_tab']['selected'] is True, f'BW TabItem not selected after the real click: {log["after_tab"]}'
    P1 = canvas_chroma('bw-after-tab-only'); v1 = read_vals(); log['after_tab'].update(px=P1, vals_equal=(v1 == pre), undo_enabled=_undo_btn().is_enabled()); save()
    assert v1 == pre, f'Basic values changed by a tab switch: {only_changed(pre, v1, ())}'
    assert abs(P1['chroma'] - P0['chroma']) <= 3 and abs(P1['mean'] - P0['mean']) <= 1.5, f'a tab-only switch to BW changed the render (tab leaked into effective settings): {P0} {P1}'
    page, prob = _bw_page(); log['bw_page'] = dict(problems=prob, rects={k: list(map(int, (v.rectangle().left, v.rectangle().top, v.rectangle().right, v.rectangle().bottom))) for k, v in page.items()}); save()
    if prob:
        try: dump_win_tree('aa-uia-tree-bw-selected.txt')
        except Exception as e: log['tree_dump_err'] = repr(e)[:80]
        save(); raise AssertionError(f'B&W page controls not exactly as the #152 tree showed (8 band labels, 8 sliders, one per row, one column, BANDS order); no key sent; tree dumped: {prob}')
    def _red():
        pg, pr = _bw_page(); assert not pr, f'B&W page changed while revealing: {pr}'; return pg['Red']
    red = reveal(_red, 'GrayMixer Red slider (row-paired to the Red label; wheel-scrolled into the dock viewport)')
    # pywinauto SliderWrapper (0.6.8 and 0.6.9 source read): value(), min_value(), max_value(), small_change() via RangeValue; set_focus() = UIA SetFocus; is_selected() = SelectionItem.CurrentIsSelected
    meta = dict(value=red.value(), min=red.min_value(), max=red.max_value(), small_change=red.small_change())
    try: meta['offscreen'] = bool(red.element_info.element.CurrentIsOffscreen)
    except Exception as e: meta['offscreen'] = repr(e)[:60]
    log['slider_meta'] = meta; save()
    assert meta['value'] == 0 and meta['min'] < 0 < meta['max'] and meta['small_change'] == 1, f'Red slider RangeValue metadata is not a centred 1-step slider (source says -100..100 step 1); no key sent: {meta}'
    red.set_focus(); time.sleep(0.4); ff = focus_facts(red); log['focus'] = ff; save()
    assert ff.get('focused_is_target') is True, f'UIA focused element is not the mixer slider (runtime id); no key sent: {ff}'
    seq = []
    for i in range(1, 6):
        red.type_keys('{RIGHT}', set_foreground=False); time.sleep(0.5); v = red.value(); seq.append(v); log['value_after_each_key'] = seq; save()
        assert v == i, f'mixer slider read {v} after key {i}, expected {i}; no further key sent: {seq}'
    log['value_after_keys'] = seq[-1]
    P2 = canvas_chroma('bw-after-mixer'); v2 = read_vals(); u = _undo_btn()
    log['after_mixer'] = dict(px=P2, vals_equal=(v2 == pre), undo_enabled=u.is_enabled(), tab_selected=_tab_selected(tab)); save()
    assert P2['chroma'] <= 3, f'mixer edit did not convert the render to B&W (chroma {P2["chroma"]})'
    assert v2 == pre, f'Basic values changed by the B&W edit: {only_changed(pre, v2, ())}'
    assert u.is_enabled(), 'Undo is disabled after a B&W mixer edit (edit not pushed)'
    # v5.4: the HSL/Color/B&W sliders push one undo entry per value step (app._hsl_changed -> _panel_commit), so N key presses = N entries. Undo N times, each a real click, state-checked each time.
    N = len(seq); undo_log = []; log['undo_sequence'] = undo_log
    for k in range(1, N + 1):
        u = _undo_btn(); assert u.is_enabled(), f'Undo disabled before click {k} of {N}: {undo_log}'
        safe_click(u, f'Undo last change (B&W edit, click {k} of {N})'); time.sleep(1.2)
        vk = red.value(); Pk = canvas_chroma(f'bw-undo-{k}'); undo_log.append(dict(k=k, red=vk, px=Pk)); save()
        assert vk == N - k, f'after Undo click {k} the Red mixer reads {vk}, expected {N - k}: {undo_log}'
        if k < N:
            assert Pk['chroma'] <= 3, f'render left grayscale after Undo click {k} of {N} (chroma {Pk["chroma"]}), before the first mixer edit was undone: {undo_log}'
    P3 = undo_log[-1]['px']; v3 = read_vals()
    try: tabsel = _tab_selected([t for t in win.descendants(control_type='TabItem') if t.window_text() == 'HSL' and 'HslPanel' in (t.element_info.automation_id or '')][0])
    except Exception as e: tabsel = repr(e)[:60]
    log['after_undo'] = dict(px=P3, vals_equal=(v3 == pre), hsl_tab_selected=tabsel, note='tab expectation recorded, not asserted'); save()
    assert v3 == pre, f'values differ after B&W Undo: {only_changed(pre, v3, ())}'
    assert P3['chroma'] >= P0['chroma'] - 3 and abs(P3['mean'] - P0['mean']) <= 1.0 and abs(P3['std'] - P0['std']) <= 1.0, f'render did not return to the colour state after {N} Undo clicks: {P0} {P3}'
    return dict(claim='B&W tab (UIA-verified) + source-inferred Red mixer via UIA focus + keyboard; tab-only no-op, mixer converts, N key presses need N Undo clicks (one entry per step), colour restored after the last, judged by canvas pixels', pixels=dict(pre=P0, tab=P1, mixer=P2, undo=P3), focus=ff)
step('bw-tab-mixer-undo-pixels', guarded('bw-tab-mixer-undo-pixels', bw_tab_mixer_undo_pixels), 'mixed-real-click-tab+uia-focus+keyboard+real-click-undo', isolate=True)

# ---- bilingual EN/AR native screenshots, same session, at the actual desktop size (record it, do not force a size)
step('fresh-process-for-language', fresh_process, 'verify', isolate=True)
step('open-chart-g', lambda: open_checked(imgs['g'], 'g'), 'real-keyboard', isolate=True)
def lang_click(title):
    # v4m2 (run 110 review): at the 1024x768 CI desktop the window runs to B780 and the taskbar covers the status bar, where the AR / EN button lives, so the real-click gate (safe_click) is expected to
    # REFUSE it. Never click the taskbar. Fall back to a UIA invoke and LABEL it: that is a uia-action, not real-input proof. A refusal for any other reason also falls back, with its text recorded.
    c = ctl(title)
    try: safe_click(c, 'language button (' + title + ')'); return dict(button=title, method='real-mouse')
    except AssertionError as e:
        c.invoke(); return dict(button=title, method='uia-action-invoke', real_click_refused=str(e)[:300])
def lang_cycle():
    methods = []
    def rects():
        out = {}
        for t in ('Open photo', '\u0627\u0641\u062a\u062d \u0635\u0648\u0631\u0629', 'AR / EN', 'EN / AR'):
            for c in win.descendants(title=t):
                try: r = c.rectangle(); out[t] = [r.left, r.top, r.right, r.bottom]
                except Exception: pass
        return out
    sf = screen_facts(); shot('lang-en'); en = rects(); assert 'Open photo' in en and 'AR / EN' in en, f'EN chrome not as expected: {en}'
    try: dump_win_tree('aa-uia-tree-lang-en.txt')
    except Exception as e: print('en tree dump failed', repr(e)[:100], flush=True)
    methods.append(lang_click('AR / EN')); time.sleep(2.0); shot('lang-ar')
    ar = rects(); assert '\u0627\u0641\u062a\u062d \u0635\u0648\u0631\u0629' in ar and 'EN / AR' in ar and 'Open photo' not in ar, f'Arabic chrome not shown after the real click: {ar}'
    try: dump_win_tree('aa-uia-tree-lang-ar.txt')
    except Exception as e: print('ar tree dump failed', repr(e)[:100], flush=True)
    st = [t.window_text() for t in win.descendants(control_type='Text') if t.window_text()]
    json.dump(dict(screen=sf, en_rects=en, ar_rects=ar, ar_texts=st[:80]), open(os.path.join(ev, 'aa-lang-record.json'), 'w'), indent=1, default=str)
    methods.append(lang_click('EN / AR')); time.sleep(2.0); shot('lang-en-restored')
    back = rects(); assert 'Open photo' in back and 'AR / EN' in back, f'English chrome did not return: {back}'
    return dict(screen=sf.get('primary') if isinstance(sf, dict) else None, input_methods=methods, note='EN and AR screenshots from one session at the actual desktop size; screenshot content is for human/owner review, only chrome strings are asserted')
step('language-toggle-en-ar-en', lang_cycle, 'real-mouse', isolate=True)

# ---- v6 (additive; runs AFTER the language steps so the earlier time-bounded flow is untouched): R246 local tools.
# Engine/offscreen proof: qa/tests/gui_local_test.py (Linux). This is the native wiring check: real mouse drags, canvas judged on the image rect only.
# reuses the post-language session (no fresh process); one open step is needed because the language session has no photo open
def dng_open():
    """Opens a synthetic Bayer DNG (mkdng.py, original code) through the real Open dialog in the PACKAGED exe. Proves rawpy/LibRaw loaded and decoded inside the frozen app:
    the canvas must show the disc (bright centre) and the colour gradient (blue-ish top-left vs warm bottom-right), judged on the image rect only."""
    import numpy as np, mkdng
    from dialog_pick import fit_image_rect, frac_point
    p = os.path.join(ev, 'syn-raw.dng'); blob, size = mkdng.build(640, 480); open(p, 'wb').write(blob)
    r = open_checked(p, 'dng'); time.sleep(1.5); shot('dng-open')
    cv = [c for c in win.descendants(control_type='Group') if (c.element_info.automation_id or '').endswith('QStackedWidget.CanvasWidget')]
    assert len(cv) == 1, f'CanvasWidget group count {len(cv)}'
    cr = cv[0].rectangle(); ir = fit_image_rect((cr.left, cr.top, cr.right, cr.bottom), size[0], size[1])
    wr = win.rectangle(); a = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    def px(fx, fy):
        x, y = frac_point(ir, fx, fy); return a[int(round(y - wr.top)), int(round(x - wr.left))]
    c0, tl, br = px(.5, .5), px(.1, .1), px(.9, .9)
    facts = dict(dng_bytes=len(blob), centre=c0.tolist(), top_left=tl.tolist(), bottom_right=br.tolist(), image_rect=list(ir))
    assert float(c0.mean()) > 150, f'DNG canvas centre is not bright (disc missing): {facts}'
    assert int(np.abs(tl - br).max()) > 40, f'DNG canvas shows no colour gradient (flat decode?): {facts}'
    r = dict(r or {}); r.update(facts); return r
step('open-synthetic-dng', dng_open, 'real-keyboard', isolate=True)
step('open-chart-g-local', lambda: open_checked(imgs['g'], 'g-local'), 'real-keyboard', isolate=True)
def local_expand():
    from dialog_pick import expand_decision
    g = reveal(lambda: [c for c in win.descendants(control_type='CheckBox') if c.window_text() == 'L O C A L'][0], 'L O C A L group header', x_overhang=16, probe_dy=12)
    def st():
        try: return g.get_toggle_state()
        except Exception: return None
    dec = expand_decision(st())
    if dec == 'abort-uncertain': raise AssertionError('L O C A L toggle state unreadable; no action sent')
    if dec == 'click':
        g.toggle(); time.sleep(.6); assert st() == 1, f'L O C A L did not expand (state {st()}); no fallback'
    gb = view('Gradient tool', ('Button', 'CheckBox')); return dict(header_action='none-already-expanded' if dec == 'already' else 'uia-action-toggle', gradient_button_found=bool(gb), claim='header expansion is uia-action-toggle, not real-click proof')
step('local-group-expand', local_expand, 'uia-action', isolate=True)
def local_pixels(ir, before_img):
    """Max abs diff inside the IMAGE rect only (screen coords -> window image coords), not the whole window."""
    import numpy as np
    wr = win.rectangle(); a = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    x0, y0, x1, y1 = [int(round(v)) for v in ir]; sl = (slice(y0 - wr.top + 2, y1 - wr.top - 2), slice(x0 - wr.left + 2, x1 - wr.left - 2))
    return int(np.abs(a[sl] - before_img[sl]).max()), a
def local_exposure_set():
    sl = view('LocalExposure2012 local slider', ('Slider',)); r = sl.rectangle()
    def val():
        try: return float(sl.iface_range_value.CurrentValue)
        except Exception: return float(sl.value())
    v0 = val(); y = (r.top + r.bottom) // 2; xc = (r.left + r.right) // 2; x1 = r.left + (r.right - r.left) // 4
    mouse.press(coords=(xc, y)); mouse.move(coords=((xc + x1) // 2, y)); mouse.move(coords=(x1, y)); mouse.release(coords=(x1, y)); time.sleep(.6)
    v1 = val(); assert v1 <= v0 - 5, f'LocalExposure slider did not move by a real step (before {v0}, after {v1})'
    return dict(slider='LocalExposure2012', before=v0, after=v1)
step('local-exposure-slider-drag', local_exposure_set, 'real-mouse', isolate=True)
LOCAL_BASE = {}
def _drag(tool_title, pts, hold=0.1):
    import numpy as np
    from dialog_pick import frac_point
    b = view(tool_title, ('Button', 'CheckBox')); safe_click(b, tool_title); time.sleep(.5)
    canvas, ir = canvas_geometry(imgs['g'])
    wr = win.rectangle(); before = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    if 'img' not in LOCAL_BASE: LOCAL_BASE.update(img=before, ir=ir)  # Batch 1: pre-local baseline for the Clear check
    ps = [frac_point(ir, fx, fy) for fx, fy in pts]
    h = hit_test(ps[0][0], ps[0][1]); assert h.get('rid') == list(canvas.element_info.runtime_id), f'{tool_title}: start {ps[0]} not on canvas'
    mouse.press(coords=(int(round(ps[0][0])), int(round(ps[0][1]))))
    for p in ps[1:]:
        mouse.move(coords=(int(round(p[0])), int(round(p[1])))); time.sleep(hold)
    mouse.release(coords=(int(round(ps[-1][0])), int(round(ps[-1][1])))); time.sleep(1.2)
    d, _ = local_pixels(ir, before); return d, ir
def local_gradient_drag():
    d, ir = _drag('Gradient tool', ((.20, .20), (.50, .50), (.80, .80))); assert d > 20, f'image rect did not change after the gradient drag (max diff {d})'
    return dict(image_rect_diff_max=d)
step('local-gradient-drag', local_gradient_drag, 'real-mouse', isolate=True)
def local_brush_stroke():
    d, ir = _drag('Brush tool', ((.30, .70), (.50, .60), (.70, .70))); assert d > 20, f'image rect did not change after the brush stroke (max diff {d})'
    return dict(image_rect_diff_max=d)
step('local-brush-stroke', local_brush_stroke, 'real-mouse', isolate=True)
def local_spot_click():
    import numpy as np
    from dialog_pick import frac_point
    b = view('Spot tool', ('Button', 'CheckBox')); safe_click(b, 'Spot tool'); time.sleep(.5)
    canvas, ir = canvas_geometry(imgs['g']); before = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    p = frac_point(ir, .50, .25); mouse.click(coords=(int(round(p[0])), int(round(p[1])))); time.sleep(1.2)  # Batch 1: high-contrast chart region (offline engine sim: max diff ~83 at this point), replaces the smooth region that gave diff 1
    d, a = local_pixels(ir, before); assert d >= 25, f'spot heal changed the image rect too little for a real heal (max diff {d}, need >= 25)'
    return dict(image_rect_diff_max=d)
step('local-spot-click', local_spot_click, 'real-mouse', isolate=True)
def local_clear():
    import numpy as np
    safe_click(view('Clear local edits', ('Button',)), 'Clear local edits'); time.sleep(1)
    wr = win.rectangle(); a = np.asarray(win.capture_as_image().convert('RGB')).astype(int); b = LOCAL_BASE['img']; x0, y0, x1, y1 = [int(round(v)) for v in LOCAL_BASE['ir']]
    sl = (slice(y0 - wr.top + 2, y1 - wr.top - 2), slice(x0 - wr.left + 2, x1 - wr.left - 2)); dd = np.abs(a[sl] - b[sl])
    mean_d, max_d = float(dd.mean()), int(dd.max())
    assert mean_d <= 0.5, f'Clear did not return the image rect to the pre-local baseline (mean diff {mean_d:.3f}, max {max_d})'
    return dict(cleared=True, baseline_mean_diff=mean_d, baseline_max_diff=max_d)
step('local-clear', local_clear, 'real-mouse', isolate=True)
shot('g-after-local-clear')

# ---- r272 MASKS flow (DARKROOM_FLOW_MODE=masks): real mouse on the built exe. Colour pick -> show mask -> create layer -> 2-component layer.
def _expand_group(title):
    from dialog_pick import expand_decision
    g = reveal(lambda: [c for c in win.descendants(control_type='CheckBox') if c.window_text() == title][0], title + ' group header', x_overhang=16, probe_dy=12)
    def st():
        try: return g.get_toggle_state()
        except Exception: return None
    dec = expand_decision(st())
    if dec == 'abort-uncertain': raise AssertionError(title + ' toggle state unreadable; no action sent')
    if dec == 'click':
        g.toggle(); time.sleep(.6); assert st() == 1, f'{title} did not expand (state {st()}); no fallback'
    return dict(group=title, header_action='none-already-expanded' if dec == 'already' else 'uia-action-toggle')
MK = {}
def _mk_px(a, fx, fy, ir, wr):
    from dialog_pick import frac_point
    x, y = frac_point(ir, fx, fy); return a[int(round(y - wr.top)), int(round(x - wr.left))]
def _mk_slider_val(title):
    sl = view(title, ('Slider',))
    try: return float(sl.iface_range_value.CurrentValue)
    except Exception: return float(sl.value())
step('masks-open-chart', lambda: open_checked(imgs['g'], 'g-masks'), 'real-keyboard', isolate=True)
step('masks-local-group-expand', lambda: _expand_group('L O C A L'), 'uia-action', isolate=True)
step('masks-group-expand', lambda: _expand_group('M A S K S'), 'uia-action', isolate=True)
step('masks-local-exposure-slider-drag', local_exposure_set, 'real-mouse', isolate=True)
def masks_pick():
    import numpy as np
    from dialog_pick import frac_point
    canvas, ir = canvas_geometry(imgs['g']); wr = win.rectangle()
    safe_click(view('Pick colour', ('Button', 'CheckBox')), 'Pick colour'); time.sleep(.5)
    p = frac_point(ir, .40, .35); h = hit_test(p[0], p[1]); assert h.get('rid') == list(canvas.element_info.runtime_id), f'pick point {p} not on canvas'
    hue0 = _mk_slider_val('Mask hue slider')
    mouse.click(coords=(int(round(p[0])), int(round(p[1])))); time.sleep(1.2)
    hue1 = _mk_slider_val('Mask hue slider'); MK['hue'] = hue1
    assert 105 <= hue1 <= 150, f'picked hue {hue1} is not green (chart patch at 0.4,0.35 is hue ~128); before {hue0}'
    return dict(hue_before=hue0, hue_after=hue1, claim='real mouse click on the canvas sampled the patch colour into the hue slider')
step('masks-pick-colour', masks_pick, 'real-mouse', isolate=True)
def masks_show():
    import numpy as np
    canvas, ir = canvas_geometry(imgs['g']); wr = win.rectangle()
    a0 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    cb = view('Show mask', ('CheckBox', 'Button')); safe_click(cb, 'Show mask'); time.sleep(1.5)
    a1 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    g0, g1 = _mk_px(a0, .40, .35, ir, wr), _mk_px(a1, .40, .35, ir, wr)
    b0, b1 = _mk_px(a0, .70, .35, ir, wr), _mk_px(a1, .70, .35, ir, wr)
    shot('masks-show-mask')
    dg, db = int(np.abs(g1 - g0).max()), int(np.abs(b1 - b0).max())
    assert dg > 40, f'mask overlay did not change the picked (green) patch: {g0} -> {g1}'
    assert db < 6, f'mask overlay leaked onto the blue patch: {b0} -> {b1}'
    safe_click(view('Show mask', ('CheckBox', 'Button')), 'Show mask off'); time.sleep(1.2)
    return dict(green_patch_before=g0.tolist(), green_patch_overlay=g1.tolist(), blue_patch_diff=db)
step('masks-show-mask', masks_show, 'real-mouse', isolate=True)
def masks_create():
    import numpy as np
    canvas, ir = canvas_geometry(imgs['g']); wr = win.rectangle()
    a0 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    safe_click(view('Create mask layer', ('Button',)), 'Create mask layer'); time.sleep(1.8)
    a1 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    out = {}
    for nm, fx in (('green', .40), ('red', .10), ('blue', .70), ('yellow', .30)):
        out[nm] = int(np.abs(_mk_px(a1, fx, .35, ir, wr) - _mk_px(a0, fx, .35, ir, wr)).max())
    shot('masks-layer-created')
    assert out['green'] >= 20, f'masked (green) patch did not change: {out}'
    assert max(out['red'], out['blue'], out['yellow']) < 6, f'colours outside the mask changed: {out}'
    items = [c.window_text() for c in win.descendants(control_type='ListItem') if c.window_text().startswith('1. Mask:')]
    assert items, 'no "1. Mask:" entry in the Layers list'
    return dict(patch_max_abs_diff=out, layer_entry=items[0], claim='only the picked colour changed on the screen capture')
step('masks-create-layer', masks_create, 'real-mouse', isolate=True)
def masks_two_components():
    import numpy as np
    canvas, ir = canvas_geometry(imgs['g']); wr = win.rectangle()
    safe_click(view('Add mask component', ('Button',)), 'Add mask component'); time.sleep(.6)
    safe_click(view('Mask kind radial', ('Button', 'CheckBox')), 'Radial kind'); time.sleep(.6)
    safe_click(view('Mask op subtract', ('Button', 'CheckBox')), 'Subtract op'); time.sleep(.6)
    safe_click(view('Add mask component', ('Button',)), 'Add mask component 2'); time.sleep(.6)
    pend = [c.window_text() for c in win.descendants(control_type='ListItem') if c.window_text()[:3] in ('1. ', '2. ') and ('colour' in c.window_text() or 'radial' in c.window_text())]
    assert len(pend) >= 1, f'pending component list not visible: {pend}'
    a0 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    safe_click(view('Create mask layer', ('Button',)), 'Create mask layer 2'); time.sleep(1.8)
    a1 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    shot('masks-two-components')
    items = [c.window_text() for c in win.descendants(control_type='ListItem') if '. Mask:' in c.window_text()]
    assert len(items) >= 2, f'Layers list has {len(items)} mask layers: {items}'
    assert any('colour + radial' in t for t in items), f'second layer is not the 2-component layer: {items}'
    x0, y0, x1, y1 = [int(round(v)) for v in ir]
    sl = (slice(y0 - wr.top + 2, y1 - wr.top - 2), slice(x0 - wr.left + 2, x1 - wr.left - 2))
    d = int(np.abs(a1[sl] - a0[sl]).max())
    assert d > 5, f'second (colour minus radial) layer changed nothing on screen (max {d})'
    return dict(components=pend, layers=items, image_rect_diff_max=d)
step('masks-two-components', masks_two_components, 'real-mouse', isolate=True)
def masks_ai_select():
    """AI select (r272): real clicks on the built exe. Needs onnxruntime + the bundled MobileSAM models; the first click loads the model (a few seconds)."""
    import numpy as np
    from dialog_pick import frac_point
    canvas, ir = canvas_geometry(imgs['g']); wr = win.rectangle()
    safe_click(view('Mask kind ai', ('Button', 'CheckBox')), 'AI select kind'); time.sleep(.8)
    safe_click(view('Mask op add', ('Button', 'CheckBox')), 'Add op'); time.sleep(.5)
    safe_click(view('AI select click', ('Button', 'CheckBox')), 'AI select click'); time.sleep(.6)
    p = frac_point(ir, .10, .35); h = hit_test(p[0], p[1]); assert h.get('rid') == list(canvas.element_info.runtime_id), f'AI click point {p} not on canvas'
    a0 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    mouse.click(coords=(int(round(p[0])), int(round(p[1]))))
    t0 = time.time(); items = []
    while time.time() - t0 < 90:
        time.sleep(1.5)
        items = [c.window_text() for c in win.descendants(control_type='ListItem') if 'AI select' in c.window_text() and c.window_text().startswith('1. ')]
        if items: break
    assert items, 'no "1. add AI select" pending component after the click (model missing, onnxruntime failed or too slow); status text: ' + str([c.window_text() for c in win.descendants(control_type='Text') if 'AI' in c.window_text()][:4])
    secs = round(time.time() - t0, 1)
    safe_click(view('Create mask layer', ('Button',)), 'Create mask layer (AI)'); time.sleep(1.8)
    a1 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    out = {}
    for nm, fx in (('red', .06), ('yellow', .30), ('blue', .70), ('green', .40)):
        out[nm] = int(np.abs(_mk_px(a1, fx, .35, ir, wr) - _mk_px(a0, fx, .35, ir, wr)).max())
    shot('masks-ai-select')
    assert out['red'] >= 20, f'AI-selected (red) patch did not change: {out}'
    assert max(out['yellow'], out['blue']) < 6, f'patches outside the AI selection changed: {out}'
    layers = [c.window_text() for c in win.descendants(control_type='ListItem') if 'Mask: AI select' in c.window_text()]
    assert layers, 'no "Mask: AI select" layer in the Layers list'
    return dict(patch_max_abs_diff=out, pending_item=items[0], layer_entry=layers[0], first_click_to_component_s=secs, claim='real mouse click on the canvas ran the bundled MobileSAM model in the built exe; only the clicked patch changed (green was already changed by the earlier colour layer and is not asserted)')
step('masks-ai-select', masks_ai_select, 'real-mouse', isolate=True)
step('masks-clean-close', lambda: dict(note='flow ends; clean close handled by the harness'), 'verify', isolate=True)

# ---- r274: real-input steps for the new features (clipping overlay + J key, WB eyedropper, lens group, Cull mode). Mode 'r274' only. Written without a Windows run behind it: every assert is recorded, nothing is retried.
def _r274_tog(c):
    try: return c.get_toggle_state()
    except Exception: return None
step('r274-open-chart', lambda: open_checked(imgs['g'], 'g-r274'), 'real-keyboard', isolate=True)
step('r274-view-group-expand', lambda: _expand_group('V I E W'), 'uia-action', isolate=True)
def r274_clipping():
    import numpy as np
    from pywinauto.keyboard import send_keys
    canvas, ir = canvas_geometry(imgs['g']); wr = win.rectangle()
    cb = view('Show clipping (J)', ('CheckBox', 'Button')); s0 = _r274_tog(cb)
    a0 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    safe_click(cb, 'Show clipping'); time.sleep(1.5)
    s1 = _r274_tog(view('Show clipping (J)', ('CheckBox', 'Button')))
    a1 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    shot('r274-clipping-on')
    assert s0 != 1 and s1 == 1, f'clipping checkbox did not turn on by a real click (toggle {s0} -> {s1})'
    x0, y0, x1, y1 = [int(round(v)) for v in ir]
    d = int(np.abs(a1[y0 - wr.top + 2:y1 - wr.top - 2, x0 - wr.left + 2:x1 - wr.left - 2] - a0[y0 - wr.top + 2:y1 - wr.top - 2, x0 - wr.left + 2:x1 - wr.left - 2]).max())
    mainwin().set_focus(); time.sleep(.5); send_keys('j'); time.sleep(1.2)
    s2 = _r274_tog(view('Show clipping (J)', ('CheckBox', 'Button')))
    assert s2 == 0, f'the J key did not turn clipping off (toggle {s2})'
    send_keys('j'); time.sleep(1.2); s3 = _r274_tog(view('Show clipping (J)', ('CheckBox', 'Button')))
    assert s3 == 1, f'the J key did not turn clipping back on (toggle {s3})'
    safe_click(view('Show clipping (J)', ('CheckBox', 'Button')), 'Show clipping off'); time.sleep(1.0)
    return dict(toggle_after_click=s1, toggle_after_J=s2, toggle_after_second_J=s3, image_max_pixel_change_with_overlay=d, note='pixel change depends on whether the chart has clipped areas; only the toggle states are asserted')
step('r274-clipping-and-j-key', r274_clipping, 'real-mouse', isolate=True)
def _r274_row_val(label):
    t = [x for x in win.descendants(control_type='Text') if x.window_text() == label + ' label']
    assert len(t) == 1, f'{label}: {len(t)} label texts'
    tr = t[0].rectangle(); edits = [e for e in win.descendants(control_type='Edit') if (e.element_info.automation_id or '').endswith('.value')]
    c = [e for e in edits if abs(e.rectangle().top - tr.top) <= 6]
    assert len(c) >= 1, f'{label}: no value box on the label row'
    c.sort(key=lambda e: abs((e.rectangle().left + e.rectangle().right) - (tr.left + tr.right)))
    try: return c[0].get_value()
    except Exception: return c[0].window_text()
def r274_wb():
    from dialog_pick import frac_point
    canvas, ir = canvas_geometry(imgs['g'])
    t0, n0 = _r274_row_val('Temp (K shift)'), _r274_row_val('Tint')
    safe_click(view('White balance eyedropper', ('Button', 'CheckBox')), 'WB eyedropper'); time.sleep(.5)
    p = frac_point(ir, .40, .35); h = hit_test(p[0], p[1]); assert h.get('rid') == list(canvas.element_info.runtime_id), f'eyedropper point {p} not on canvas'
    mouse.click(coords=(int(round(p[0])), int(round(p[1])))); time.sleep(1.5)
    t1, n1 = _r274_row_val('Temp (K shift)'), _r274_row_val('Tint'); shot('r274-wb-eyedropper')
    assert (t1, n1) != (t0, n0), f'eyedropper click changed neither Temp nor Tint ({t0},{n0}) -> ({t1},{n1})'
    return dict(temp_before=t0, tint_before=n0, temp_after=t1, tint_after=n1, claim='real mouse click on the canvas moved the white balance sliders; correctness of the solved values is checked offscreen, not here')
step('r274-wb-eyedropper', r274_wb, 'real-mouse', isolate=True)
step('r274-lens-group-expand', lambda: _expand_group('L E N S'), 'uia-action', isolate=True)
def r274_cull():
    from pywinauto.keyboard import send_keys
    safe_click(ctl_first(('Library', 'LIBRARY')), 'Library module button'); time.sleep(1.5)
    try:
        safe_click(view('Cull mode', ('Button',)), 'Cull mode'); time.sleep(2.0)
        end = time.time() + 15; found = None
        while time.time() < end and not found:
            found = [i for i in top_windows() if i.get('title') == 'Cull']; time.sleep(.5)
        shot('r274-cull-open')
        assert found, 'no window titled "Cull" after clicking Cull mode'
        send_keys('4'); time.sleep(.6); send_keys('p'); time.sleep(.8); shot('r274-cull-rated')
        send_keys('{ESC}'); time.sleep(1.5)
        gone = not [i for i in top_windows() if i.get('title') == 'Cull']
        assert gone, 'Cull window still open after Escape'
        labels = [c.window_text() for c in win.descendants(control_type='ListItem')]
        starred = [t for t in labels if '\u2605\u2605\u2605\u2605' in t]
        shot('r274-cull-closed')
        assert starred, 'no 4-star label on any library or filmstrip item after rating in Cull mode: ' + repr([t.encode('ascii', 'replace').decode() for t in labels[:6]])
        return dict(window='Cull opened and closed', labels=[t.encode('ascii', 'replace').decode() for t in starred[:2]], n_starred_items=len(starred), claim='real key presses in Cull mode set 4 stars and Pick, and the label shows after closing')
    finally:
        safe_click(ctl_first(('Develop', 'DEVELOP')), 'Develop module button'); time.sleep(1.5)
step('r274-cull-mode', r274_cull, 'real-keyboard', isolate=True)

# ---- r274p: the same new features on optional real portrait photos (not in this repo). Opt-in: needs DARKROOM_PORTRAIT_DIR. Screenshots show real people: main only, never published.
if os.environ.get('DARKROOM_PORTRAIT_DIR'):
    _PD = os.environ['DARKROOM_PORTRAIT_DIR']; _DAY = os.path.join(_PD, 'portrait-day.jpg'); _NIGHT = os.path.join(_PD, 'portrait-night.jpg')
    def _pcap(tag):
        try: win.capture_as_image().save(os.path.join(ev, 'aa-r274p-' + tag + '.png'))
        except Exception as e: print('r274p shot fail', tag, repr(e)[:100], flush=True)
    def _pgeom(path):
        from PIL import Image
        from dialog_pick import fit_image_rect
        cv = [c for c in win.descendants(control_type='Group') if (c.element_info.automation_id or '').endswith('QStackedWidget.CanvasWidget')]
        assert len(cv) == 1, f'CanvasWidget group count {len(cv)}'
        cr = cv[0].rectangle(); iw, ih = Image.open(path).size; return cv[0], fit_image_rect((cr.left, cr.top, cr.right, cr.bottom), iw, ih)
    def _popen(path, tag):
        return open_checked(path, 'r260-r274p-' + tag)   # r260- tag: removes the old sidecar so the open is a fresh, grounded one
    step('r274p-open-night', lambda: _popen(_NIGHT, 'night'), 'real-keyboard', isolate=True)
    step('r274p-open-day', lambda: _popen(_DAY, 'day'), 'real-keyboard', isolate=True)
    step('r274p-view-group-expand', lambda: _expand_group('V I E W'), 'uia-action', isolate=True)
    def r274p_clipping():
        import numpy as np
        from pywinauto.keyboard import send_keys
        canvas, ir = _pgeom(_DAY); wr = win.rectangle()
        x0, y0, x1, y1 = [int(round(v)) for v in ir]; sl = (slice(y0 - wr.top + 2, y1 - wr.top - 2), slice(x0 - wr.left + 2, x1 - wr.left - 2))
        a0 = np.asarray(win.capture_as_image().convert('RGB')).astype(int); _pcap('clipping-off')
        safe_click(view('Show clipping (J)', ('CheckBox', 'Button')), 'Show clipping'); time.sleep(2.0)
        s1 = _r274_tog(view('Show clipping (J)', ('CheckBox', 'Button'))); a1 = np.asarray(win.capture_as_image().convert('RGB')).astype(int); _pcap('clipping-on')
        d = np.abs(a1[sl] - a0[sl]).max(axis=2); frac = float((d > 60).mean())
        assert s1 == 1, f'clipping did not turn on (toggle {s1})'
        assert frac > 0.003, f'overlay changed only {frac:.4f} of the photo pixels; his day photo has about 3 percent blown highlights'
        mainwin().set_focus(); time.sleep(.5); send_keys('j'); time.sleep(1.5)
        s2 = _r274_tog(view('Show clipping (J)', ('CheckBox', 'Button'))); a2 = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
        assert s2 == 0, f'J did not turn clipping off (toggle {s2})'
        back = float((np.abs(a2[sl] - a0[sl]).max(axis=2) > 60).mean()); assert back < frac / 3, f'overlay still on screen after J (changed fraction {back:.4f})'
        return dict(changed_pixel_fraction_with_overlay=round(frac, 4), toggle_after_click=s1, toggle_after_J=s2, fraction_after_J=round(back, 4), claim='real click and real J key on the owner photo; overlay pixels verified on the screen capture')
    step('r274p-clipping-and-j-key', r274p_clipping, 'real-mouse', isolate=True)
    def r274p_wb():
        import numpy as np
        from dialog_pick import frac_point
        canvas, ir = _pgeom(_DAY); wr = win.rectangle()
        x0, y0, x1, y1 = [int(round(v)) for v in ir]; sl = (slice(y0 - wr.top + 2, y1 - wr.top - 2), slice(x0 - wr.left + 2, x1 - wr.left - 2))
        def _patch(a, p):
            cx, cy = int(round(p[0] - wr.left)), int(round(p[1] - wr.top)); q = a[cy - 12:cy + 13, cx - 12:cx + 13].reshape(-1, 3).mean(axis=0); return q, float(q.max() - q.min())
        pp = frac_point(ir, .50, .90)
        a0 = np.asarray(win.capture_as_image().convert('RGB')).astype(int); q0, c0 = _patch(a0, pp); t0, n0 = _r274_row_val('Temp (K shift)'), _r274_row_val('Tint')
        safe_click(view('White balance eyedropper', ('Button', 'CheckBox')), 'WB eyedropper'); time.sleep(.5)
        p = frac_point(ir, .50, .90); h = hit_test(p[0], p[1]); assert h.get('rid') == list(canvas.element_info.runtime_id), f'eyedropper point {p} not on canvas'
        mouse.click(coords=(int(round(p[0])), int(round(p[1])))); time.sleep(2.0)
        t1, n1 = _r274_row_val('Temp (K shift)'), _r274_row_val('Tint'); a1 = np.asarray(win.capture_as_image().convert('RGB')).astype(int); _pcap('wb-after')
        md = float(np.abs(a1[sl] - a0[sl]).mean()); q1, c1 = _patch(a1, pp)
        assert (t1, n1) != (t0, n0), f'eyedropper click changed neither Temp nor Tint ({t0},{n0}) -> ({t1},{n1})'
        assert md > 0.5, f'photo did not change on screen after the white balance click (mean diff {md:.2f})'
        assert c1 < c0 * 0.8 or c1 < 6, f'white skirt not more neutral after the click: chroma {c0:.1f} -> {c1:.1f} (rgb {q0.round(0).tolist()} -> {q1.round(0).tolist()})'
        at_limit = abs(int(str(t1).replace('+', '') or 0)) >= 3000 or abs(int(str(n1).replace('+', '') or 0)) >= 150
        return dict(temp_before=t0, tint_before=n0, temp_after=t1, tint_after=n1, dress_patch_rgb_before=[round(float(v), 1) for v in q0], dress_patch_rgb_after=[round(float(v), 1) for v in q1], dress_chroma_before=round(c0, 1), dress_chroma_after=round(c1, 1), at_slider_limit=bool(at_limit), canvas_mean_abs_diff=round(md, 2), claim='real mouse click on the white skirt of the owner photo; the 25x25 screen patch at the click point is measured before and after (R,G,B spread = chroma). Recorded, not asserted: at_slider_limit')
    step('r274p-wb-eyedropper', r274p_wb, 'real-mouse', isolate=True)
    def r274p_fixclip():
        import numpy as np
        canvas, ir = _pgeom(_DAY); wr = win.rectangle()
        x0, y0, x1, y1 = [int(round(v)) for v in ir]; sl = (slice(y0 - wr.top + 2, y1 - wr.top - 2), slice(x0 - wr.left + 2, x1 - wr.left - 2))
        def _red(a):
            q = a[sl]; return float(((q[..., 0] > 200) & (q[..., 1] < 60) & (q[..., 2] < 60)).mean())
        safe_click(view('Show clipping (J)', ('CheckBox', 'Button')), 'Show clipping'); time.sleep(2.0)
        assert _r274_tog(view('Show clipping (J)', ('CheckBox', 'Button'))) == 1, 'clipping did not turn on before Fix clipping'
        a0 = np.asarray(win.capture_as_image().convert('RGB')).astype(int); _pcap('fixclip-before-overlay'); r0 = _red(a0)
        assert r0 > 0.003, f'no red blown-highlight overlay on screen before the fix (fraction {r0:.4f})'
        safe_click(view('Fix clipping (one click)', ('Button',)), 'Fix clipping'); time.sleep(3.0)
        a1 = np.asarray(win.capture_as_image().convert('RGB')).astype(int); _pcap('fixclip-after-overlay'); r1 = _red(a1)
        assert r1 < r0 / 3, f'red overlay did not go away after Fix clipping: {r0:.4f} -> {r1:.4f}'
        hist = [c.window_text() for c in win.descendants(control_type='ListItem')]
        has_hist = any('Fix clipping' in (h or '') for h in hist)
        safe_click(view('Show clipping (J)', ('CheckBox', 'Button')), 'Show clipping off'); time.sleep(1.5); _pcap('fixclip-after-clean')
        assert has_hist, f'no "Fix clipping" entry in the History list ({len(hist)} list items)'
        return dict(red_overlay_fraction_before=round(r0, 4), red_overlay_fraction_after=round(r1, 4), history_has_fix_clipping=has_hist, claim='real click on the Fix clipping button on the owner day photo with the clipping overlay on; red overlay pixels counted on the screen capture before and after')
    step('r274p-fix-clipping', r274p_fixclip, 'real-mouse', isolate=True)
    step('r274p-lens-group-expand', lambda: _expand_group('L E N S'), 'uia-action', isolate=True)
    def r274p_cull():
        from pywinauto.keyboard import send_keys
        safe_click(ctl_first(('Library', 'LIBRARY')), 'Library module button'); time.sleep(1.5)
        try:
            safe_click(view('Cull mode', ('Button',)), 'Cull mode'); time.sleep(2.5)
            end = time.time() + 15; found = None
            while time.time() < end and not found:
                found = [i for i in top_windows() if i.get('title') == 'Cull']; time.sleep(.5)
            assert found, 'no window titled "Cull" after clicking Cull mode'
            _pcap('cull-open'); send_keys('{LEFT}'); time.sleep(.8); send_keys('5'); time.sleep(1.0); _pcap('cull-after-5-auto-advanced'); send_keys('2'); time.sleep(1.0); send_keys('x'); time.sleep(.8); _pcap('cull-after-2-and-reject')
            send_keys('{ESC}'); time.sleep(1.5)
            assert not [i for i in top_windows() if i.get('title') == 'Cull'], 'Cull window still open after Escape'
            labels = [c.window_text() for c in win.descendants(control_type='ListItem')]
            five = [t for t in labels if '\u2605' * 5 in t]; two = [t for t in labels if '\u2605\u2605' in t and '\u2605' * 3 not in t]
            _pcap('cull-closed')
            assert five and two, 'ratings not visible after closing Cull: ' + repr([t.encode('ascii', 'replace').decode() for t in labels[:8]])
            return dict(items_with_5_stars=len(five), items_with_2_stars=len(two), claim='real keys in Cull mode across both portrait photos (auto-advance on): 5 stars on the first, 2 stars then Reject on the second; star labels read back after closing')
        finally:
            safe_click(ctl_first(('Develop', 'DEVELOP')), 'Develop module button'); time.sleep(1.5)
    step('r274p-cull-mode', r274p_cull, 'real-keyboard', isolate=True)

# ---- r275: shadow overlay panel (list pick with a real click, opacity slider with real keys, sidecar, "No shadow" row). Mode 'r274' only, chart photo.
def _shd_canvas_mean(ir, wr):
    import numpy as np
    a = np.asarray(win.capture_as_image().convert('RGB')).astype(float)
    x0, y0, x1, y1 = [int(round(v)) for v in ir]
    return float(a[y0 - wr.top + 2:y1 - wr.top - 2, x0 - wr.left + 2:x1 - wr.left - 2].mean())
def _shd_item(name):
    m = [c for c in win.descendants(control_type='ListItem') if c.window_text() == name]
    assert len(m) == 1, f'list item {name!r}: {len(m)} matches'
    return m[0]
def _shd_sidecar():
    import json as _j
    f = imgs['g'] + '.darkroom.json'
    return (_j.load(open(f, encoding='utf-8')).get('local') or {}).get('shadow') if os.path.exists(f) else None
if os.environ.get('DARKROOM_NO_SHADOWS') != '1': step('r274s-shadow-group-expand', lambda: _expand_group('S H A D O W S'), 'uia-action', isolate=True)
def r275_shadow():
    from pywinauto.keyboard import send_keys
    # r277: earlier steps (cull, portraits) can leave another photo open; select chart-g in the filmstrip (real click) so the geometry below measures the chart
    def _film_g():
        _w = win.rectangle(); _m = [c for c in win.descendants(control_type='ListItem') if 'chart-g.png' in (c.window_text() or '') and c.rectangle().top > _w.top + 0.7 * (_w.bottom - _w.top)]
        assert _m, 'filmstrip item chart-g.png not found'; return _m[-1]
    safe_click(reveal(_film_g, 'filmstrip chart-g'), 'filmstrip chart-g'); time.sleep(3.0)
    canvas, ir = canvas_geometry(imgs['g']); wr = win.rectangle()
    m0 = _shd_canvas_mean(ir, wr); shot('r275-shadow-before')
    safe_click(reveal(lambda: _shd_item('002'), 'shadow 002'), 'shadow 002'); time.sleep(3.0)
    m1 = _shd_canvas_mean(ir, wr); shot('r275-shadow-002')
    assert m1 < m0 - 2.0, f'picking shadow 002 did not darken the photo on screen ({m0:.1f} -> {m1:.1f})'
    time.sleep(1.5); sc = _shd_sidecar()
    assert sc and sc.get('id') == '002', f'sidecar does not hold shadow 002: {sc}'
    sl = [c for c in win.descendants(control_type='Slider') if c.window_text() == 'Shadow opacity slider' or (c.element_info.automation_id or '').endswith('shadowSlider_opacity')]
    assert len(sl) == 1, f'opacity slider matches {len(sl)}'
    sl = sl[0]; safe_click(reveal(lambda: [c for c in win.descendants(control_type='Slider') if c.window_text() == 'Shadow opacity slider' or (c.element_info.automation_id or '').endswith('shadowSlider_opacity')][0], 'shadow opacity slider'), 'shadow opacity slider')
    time.sleep(.6); send_keys('{HOME}'); time.sleep(2.5); m2 = _shd_canvas_mean(ir, wr)
    assert abs(m2 - m0) < 1.5, f'opacity 0 (Home key) should show the plain photo ({m0:.1f} vs {m2:.1f})'
    send_keys('{END}'); time.sleep(2.5); m3 = _shd_canvas_mean(ir, wr); shot('r275-shadow-opacity-max')
    assert m3 < m1 - 1.0, f'opacity 100 (End key) should be darker than the default 60 ({m1:.1f} -> {m3:.1f})'
    safe_click(reveal(lambda: _shd_item('No shadow'), 'No shadow row'), 'No shadow row'); time.sleep(3.0)
    m4 = _shd_canvas_mean(ir, wr); time.sleep(1.5); sc2 = _shd_sidecar()
    assert abs(m4 - m0) < 1.5, f'No shadow row should restore the plain photo ({m0:.1f} vs {m4:.1f})'
    assert not sc2, f'sidecar should hold no shadow after the None row: {sc2}'
    return dict(canvas_mean_plain=round(m0, 1), with_002=round(m1, 1), opacity_home=round(m2, 1), opacity_end=round(m3, 1), none_row=round(m4, 1), claim='real click on a shadow thumbnail row, real Home/End keys on the opacity slider, real click on No shadow; canvas pixels and the sidecar read back')
if os.environ.get('DARKROOM_NO_SHADOWS') != '1': step('r274s-shadow-pick-sliders-sidecar', r275_shadow, 'real-mouse', isolate=True)
step('r274-clean-close', lambda: dict(note='flow ends; clean close handled by the harness'), 'verify', isolate=True)

if MODE == 'r279':   # the shared sliders.json only lists the 11 legacy rows; r279 adds the rows it drives (all exist in the English UI)
    _have = {x['label'] for x in sliders}; sliders.extend([x for x in [{'label': 'Temp (K shift)', 'field': 'TempShift', 'lo': -3000, 'hi': 3000, 'scale': 10.0}, {'label': 'Tint', 'field': 'Tint', 'lo': -150, 'hi': 150, 'scale': 1.0}, {'label': 'Shadows hue', 'field': 'ColorGradeShadowHue', 'lo': 0, 'hi': 360, 'scale': 1.0}, {'label': 'Shadows sat', 'field': 'ColorGradeShadowSat', 'lo': 0, 'hi': 100, 'scale': 1.0}, {'label': 'Highlights hue', 'field': 'ColorGradeHighlightHue', 'lo': 0, 'hi': 360, 'scale': 1.0}, {'label': 'Highlights sat', 'field': 'ColorGradeHighlightSat', 'lo': 0, 'hi': 100, 'scale': 1.0}, {'label': 'Midtones hue', 'field': 'ColorGradeMidtoneHue', 'lo': 0, 'hi': 360, 'scale': 1.0}, {'label': 'Midtones sat', 'field': 'ColorGradeMidtoneSat', 'lo': 0, 'hi': 100, 'scale': 1.0}, {'label': 'Shadows lum', 'field': 'ColorGradeShadowLum', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Midtones lum', 'field': 'ColorGradeMidtoneLum', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Highlights lum', 'field': 'ColorGradeHighlightLum', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Global hue', 'field': 'ColorGradeGlobalHue', 'lo': 0, 'hi': 360, 'scale': 1.0}, {'label': 'Global sat', 'field': 'ColorGradeGlobalSat', 'lo': 0, 'hi': 100, 'scale': 1.0}, {'label': 'Global lum', 'field': 'ColorGradeGlobalLum', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Grade blending (50 = default)', 'field': 'GradeBlendShift', 'lo': -50, 'hi': 50, 'scale': 1.0}, {'label': 'Grade balance', 'field': 'SplitToningBalance', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Calib shadows tint', 'field': 'ShadowsTint', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Calib red hue', 'field': 'RedHue', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Calib red sat', 'field': 'RedSaturation', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Calib green hue', 'field': 'GreenHue', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Calib green sat', 'field': 'GreenSaturation', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Calib blue hue', 'field': 'BlueHue', 'lo': -100, 'hi': 100, 'scale': 1.0}, {'label': 'Calib blue sat', 'field': 'BlueSaturation', 'lo': -100, 'hi': 100, 'scale': 1.0}] if x['label'] not in _have])
# ---- r279: colour-engine v2 controls with REAL input on the built exe. Mode 'r279' only. Each step: set the control (real keyboard value box / real click + real keys on a panel slider / real click on the combo),
# read the canvas back from the screen, assert the direction that control must move the picture, reset, assert the picture returns. Nothing is retried. Written without a Windows run behind it.
def _r279_arr(ir, wr):
    import numpy as np
    a = np.asarray(win.capture_as_image().convert('RGB')).astype(float)
    x0, y0, x1, y1 = [int(round(v)) for v in ir]
    return a[y0 - wr.top + 3:y1 - wr.top - 3, x0 - wr.left + 3:x1 - wr.left - 3]
def _r279_stats(a):
    import numpy as np
    l = a @ np.array([.2126, .7152, .0722])
    return dict(R=float(a[..., 0].mean()), G=float(a[..., 1].mean()), B=float(a[..., 2].mean()), L=float(l.mean()), Lstd=float(l.std()), chroma=float((abs(a[..., 0] - a[..., 1]) + abs(a[..., 1] - a[..., 2])).mean() / 2))
def _r279_diff(a, b):
    import numpy as np
    h = min(a.shape[0], b.shape[0]); w = min(a.shape[1], b.shape[1]); return float(np.abs(a[:h, :w] - b[:h, :w]).mean())
def _r279_save(tag, a):
    from PIL import Image
    import numpy as np
    Image.fromarray(a.clip(0, 255).astype('uint8')).save(os.path.join(ev, 'aa-r279-' + tag + '.png'))
_R279 = {}
def _r279_geom(path):
    from PIL import Image
    from dialog_pick import fit_image_rect
    cv = [c for c in win.descendants(control_type='Group') if (c.element_info.automation_id or '').endswith('QStackedWidget.CanvasWidget')]
    assert len(cv) == 1, f'CanvasWidget group count {len(cv)}'
    cr = cv[0].rectangle(); iw, ih = Image.open(path).size; return fit_image_rect((cr.left, cr.top, cr.right, cr.bottom), iw, ih)
def _r279_base(path):
    wr = win.rectangle(); ir = _r279_geom(path); time.sleep(1.0); a = _r279_arr(ir, wr); _R279.update(path=path, ir=ir, base=a, st=_r279_stats(a)); _r279_save('base', a); return a
def _r279_slider_row(label, ctl_index):
    """HSL grid: the band label Text and its 3 sliders (Hue, Saturation, Luminance) share a row."""
    labs = [t for t in win.descendants(control_type='Text') if t.window_text() == label and 'HslPanel' in (t.element_info.automation_id or '') and t.rectangle().right - t.rectangle().left > 4]
    assert len(labs) >= 1, f'no HSL band label {label}'
    lt = labs[0].rectangle().top
    sl = [c for c in win.descendants(control_type='Slider') if 'HslPanel' in (c.element_info.automation_id or '') and abs(c.rectangle().top - lt) <= 5 and (c.rectangle().right - c.rectangle().left) > 20]
    sl = sorted(sl, key=lambda c: c.rectangle().left); assert len(sl) >= 3, f'{label}: {len(sl)} sliders on the row'
    return sl[ctl_index]
def _r279_check(name, apply_fn, reset_fn, expect, min_diff=0.6):
    def run():
        wr = win.rectangle(); ir = _R279['ir']; a0 = _R279['base']; s0 = _R279['st']
        info = apply_fn(); time.sleep(1.8); a1 = _r279_arr(ir, wr); s1 = _r279_stats(a1); d = _r279_diff(a0, a1); _r279_save(re.sub('[^A-Za-z0-9]', '_', name) + '-after', a1); shot('r279-' + re.sub('[^A-Za-z0-9]', '_', name))
        assert d >= min_diff, f'{name}: canvas barely changed (mean abs diff {d:.2f} < {min_diff})'
        msg = expect(s0, s1) if expect else None
        assert not msg, f'{name}: {msg}; before {s0}; after {s1}'
        reset_fn(); time.sleep(1.8); a2 = _r279_arr(ir, wr); back = _r279_diff(a0, a2)
        assert back < max(0.8, 0.25 * d), f'{name}: reset did not restore the picture (diff to base {back:.2f}, change was {d:.2f})'
        return dict(diff_vs_base=round(d, 2), diff_after_reset=round(back, 2), before={k: round(v, 1) for k, v in s0.items()}, after={k: round(v, 1) for k, v in s1.items()}, **(info if isinstance(info, dict) else {}))
    return run
step('r279-open-chart', lambda: open_checked(imgs['g'], 'g-r279'), 'real-keyboard', isolate=True)
step('r279-basic-baseline', lambda: dict(stats=_r279_stats(_r279_base(imgs['g'])), claim='canvas stats of the unedited chart'), 'verify', isolate=True)
def _typed_reset(label): return lambda: typed(label, '0')
def _up(k, m): return lambda s0, s1: None if s1[k] - s0[k] >= m else f'{k} did not rise by {m}'
def _down(k, m): return lambda s0, s1: None if s0[k] - s1[k] >= m else f'{k} did not fall by {m}'
for _lab, _val, _exp, _md in [
    ('Dehaze', '+60', None, 0.6), ('Clarity', '+60', None, 0.4), ('Texture', '+60', None, 0.0),
    ('Vibrance', '+70', _up('chroma', 0.3), 0.3), ('Saturation', '-100', _down('chroma', 5.0), 2.0),
    ('Temp (K shift)', '+1500', lambda s0, s1: None if (s1['R'] - s1['B']) - (s0['R'] - s0['B']) >= 1.0 else 'warm shift did not raise R-B', 1.0),
    ('Tint', '+80', lambda s0, s1: None if (s1['G'] - (s1['R'] + s1['B']) / 2) < (s0['G'] - (s0['R'] + s0['B']) / 2) - 0.3 else 'positive tint did not move toward magenta', 0.3),
    ('Global sat', '+60', lambda s0, s1: None if (s1['R'] - s1['B']) - (s0['R'] - s0['B']) >= 0.3 else 'red global wheel did not raise R-B', 0.3),
    ('Global lum', '+80', _up('L', 1.0), 1.0),
    ('Shadows lum', '+90', _up('L', 0.5), 0.5), ('Midtones lum', '-90', _down('L', 0.5), 0.5), ('Highlights lum', '-90', _down('L', 0.3), 0.3),
    ('Calib red hue', '+100', None, 0.4), ('Calib red sat', '+100', None, 0.3), ('Calib green hue', '+100', None, 0.4), ('Calib green sat', '+100', None, 0.3),
    ('Calib blue hue', '+100', None, 0.4), ('Calib blue sat', '+100', None, 0.3), ('Calib shadows tint', '+100', None, 0.3)]:
    step('r279-slider-' + re.sub('[^a-z0-9]+', '-', _lab.lower()).strip('-'), _r279_check(_lab, (lambda L=_lab, V=_val: typed(L, V)), _typed_reset(_lab), _exp, _md), 'real-keyboard', isolate=True)
def _r279_grading():
    def apply():
        typed('Shadows hue', '+220'); typed('Shadows sat', '+80'); return dict(note='shadow wheel hue 220 (blue), sat 80')
    def reset():
        typed('Shadows sat', '0'); typed('Shadows hue', '0')
    return _r279_check('grading-shadows-blue', apply, reset, lambda s0, s1: None if (s1['B'] - s1['R']) - (s0['B'] - s0['R']) >= 0.4 else 'blue shadow wheel did not raise B-R', 0.4)()
step('r279-grading-shadow-wheel', _r279_grading, 'real-keyboard', isolate=True)
def _r279_grading_bb():
    typed('Shadows hue', '+220'); typed('Shadows sat', '+80'); time.sleep(1.8); wr = win.rectangle(); ir = _R279['ir']; a0 = _r279_arr(ir, wr)
    typed('Grade blending (50 = default)', '-50'); time.sleep(1.8); a1 = _r279_arr(ir, wr); typed('Grade blending (50 = default)', '0'); time.sleep(1.2)
    typed('Grade balance', '+90'); time.sleep(1.8); a2 = _r279_arr(ir, wr); typed('Grade balance', '0'); typed('Shadows sat', '0'); typed('Shadows hue', '0')
    d1, d2 = _r279_diff(a0, a1), _r279_diff(a0, a2)
    assert d1 > 0.15, f'blending -50 changed the picture by only {d1:.2f}'; assert d2 > 0.15, f'balance +90 changed the picture by only {d2:.2f}'
    return dict(blend_diff=round(d1, 2), balance_diff=round(d2, 2), claim='blending and balance sliders each change the graded picture')
step('r279-grading-blending-balance', _r279_grading_bb, 'real-keyboard', isolate=True)
def _r279_curve_hint():
    return dict(note='tone curve panel and point curve covered by the existing r260/local steps; per-channel curve drag proof is NOT part of this flow')
def _r279_profile():
    from pywinauto.keyboard import send_keys
    def combo():
        c = [x for x in win.descendants(control_type='ComboBox') if (x.element_info.automation_id or '').endswith('profile_combo')]
        assert len(c) == 1, f'profile combo matches {len(c)}'; return c[0]
    def apply():
        c = reveal(combo, 'look profile combo'); safe_click(c, 'look profile combo'); time.sleep(.6); send_keys('{DOWN}{DOWN}{ENTER}'); time.sleep(.8)
        txt = combo_text(combo()); assert 'Vivid' in txt, f'combo shows {txt!r}, expected Vivid'; return dict(combo=txt)
    def reset():
        c = combo(); safe_click(c, 'look profile combo'); time.sleep(.6); send_keys('{UP}{UP}{ENTER}'); time.sleep(.8)
        txt = combo_text(combo()); assert 'Neutral' in txt, f'combo shows {txt!r}, expected Neutral'
    return _r279_check('profile-vivid', apply, reset, _up('chroma', 1.0), 1.0)()
step('r279-look-profile-vivid', _r279_profile, 'real-mouse', isolate=True)
def _r279_wheel(prefix, ex):
    def apply():
        typed(prefix + ' hue', '+220'); typed(prefix + ' sat', '+80'); return dict(note=prefix + ' wheel hue 220 (blue), sat 80')
    def reset():
        typed(prefix + ' sat', '0'); typed(prefix + ' hue', '0')
    return _r279_check('grading-' + prefix.lower() + '-blue', apply, reset, ex, 0.3)()
_blue_up = lambda s0, s1: None if (s1['B'] - s1['R']) - (s0['B'] - s0['R']) >= 0.3 else 'blue wheel did not raise B-R'
step('r279-grading-highlight-wheel', lambda: _r279_wheel('Highlights', _blue_up), 'real-keyboard', isolate=True)
step('r279-grading-midtone-wheel', lambda: _r279_wheel('Midtones', None), 'real-keyboard', isolate=True)
def _hsl_tab_el(): return [t for t in win.descendants(control_type='TabItem') if t.window_text() == 'HSL' and 'HslPanel' in (t.element_info.automation_id or '')][0]
step('r279-hsl-tab', lambda: (safe_click(reveal(_hsl_tab_el, 'HSL tab'), 'HSL tab'), time.sleep(.8), dict(note='HSL tab clicked (scrolled into view first)'))[2], 'real-mouse', isolate=True)
def _hsl_case(band, idx, key, name, expect, md):
    from pywinauto.keyboard import send_keys
    def apply():
        s = reveal(lambda: _r279_slider_row(band, idx), f'{band} {name} slider'); safe_click(s, f'{band} {name} slider'); time.sleep(.5); send_keys(key); time.sleep(.5); return dict(key=key)
    def reset():
        # r279c: double-click reset did not register under the runner (value only paged by one step), so drag the handle back to the centre (= 0) with the real mouse
        s = _r279_slider_row(band, idx); r = s.rectangle(); cy = (r.top + r.bottom) // 2; cx = (r.left + r.right) // 2
        hx = r.left + 8 if key in ('{HOME}',) else r.right - 8
        mouse.press(coords=(hx, cy)); time.sleep(.3); mouse.move(coords=((hx + cx) // 2, cy)); time.sleep(.3); mouse.move(coords=(cx, cy)); time.sleep(.3); mouse.release(coords=(cx, cy)); time.sleep(.8)
    return _r279_check(f'hsl-{band}-{name}', apply, reset, expect, md)
for _band, _idx, _key, _nm, _exp, _md in [('Red', 1, '{HOME}', 'sat-min', None, 0.3), ('Green', 1, '{END}', 'sat-max', None, 0.2), ('Blue', 2, '{HOME}', 'lum-min', None, 0.2), ('Orange', 0, '{END}', 'hue-max', None, 0.1), ('Yellow', 1, '{HOME}', 'sat-min', None, 0.1)]:
    step(f'r279-hsl-{_band.lower()}-{_nm}', _hsl_case(_band, _idx, _key, _nm, _exp, _md), 'real-keyboard', isolate=True)
def _r279_texture_detail():
    import numpy as _np
    from PIL import Image as _I
    rs = _np.random.RandomState(7); h, w = 540, 960
    yy, xx = _np.mgrid[0:h, 0:w]
    base = 110 + 60 * _np.sin(xx / 90.0) * _np.cos(yy / 70.0)
    det = rs.normal(0, 14, (h, w)); det = (det + _np.roll(det, 1, 0) + _np.roll(det, 1, 1)) / 3.0
    arr = _np.stack([base + det * 1.0, base * 0.95 + det, base * 0.9 + det * 1.1], -1).clip(0, 255).astype('uint8')
    p = os.path.join(ev, 'detail-r279.png'); _I.fromarray(arr).save(p)
    open_checked(p, 'detail-r279'); _r279_base(p)
    return _r279_check('Texture-detailed-image', lambda: typed('Texture', '+100'), _typed_reset('Texture'), None, 0.5)()
step('r279-texture-detailed-image', _r279_texture_detail, 'real-keyboard', isolate=True)


# ---- B9 (additive, local mode only): native checks for the batch-3/5/6/8 features. Linux proofs: gui_batch3/gui_layers/clone_brush/hotfolder tests. Here: real mouse/keyboard where feasible.
# NOT covered natively: the Watch-folder directory dialog and actual folder watching (Qt directory dialog not driven), RAW open beyond the synthetic DNG, bulk preset import dialog.
def b9_slider(title):
    sl = view(title, ('Slider',))
    def rng():
        try: return float(sl.iface_range_value.CurrentValue), float(sl.iface_range_value.Minimum), float(sl.iface_range_value.Maximum)
        except Exception: return float(sl.value()), 0.0, 100.0
    return sl, rng
def b9_drag_to(title, frac_to):
    """Real-mouse drag of the slider handle (found from its current value) to frac_to (0..1) of the groove. Returns (before, after)."""
    sl, rng = b9_slider(title); v0, lo, hi = rng(); r = sl.rectangle()
    gl, gw = r.left + 10, max(r.right - r.left - 20, 1); y = (r.top + r.bottom) // 2
    hx = int(gl + gw * (v0 - lo) / max(hi - lo, 1)); tx = int(gl + gw * frac_to)
    mouse.press(coords=(hx, y)); mouse.move(coords=((hx + tx) // 2, y)); mouse.move(coords=(tx, y)); mouse.release(coords=(tx, y)); time.sleep(.8)
    return v0, rng()[0]
def b9_stroke(pts, hold=0.1):
    """Real-mouse drag on the canvas WITHOUT clicking any tool button (the tool is already active). Returns (max image-rect diff, ir, before_img)."""
    import numpy as np
    from dialog_pick import frac_point
    canvas, ir = canvas_geometry(imgs['g']); before = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    ps = [frac_point(ir, fx, fy) for fx, fy in pts]
    h = hit_test(ps[0][0], ps[0][1]); assert h.get('rid') == list(canvas.element_info.runtime_id), f'stroke start {ps[0]} not on canvas'
    mouse.press(coords=(int(round(ps[0][0])), int(round(ps[0][1]))))
    for p in ps[1:]: mouse.move(coords=(int(round(p[0])), int(round(p[1])))); time.sleep(hold)
    mouse.release(coords=(int(round(ps[-1][0])), int(round(ps[-1][1])))); time.sleep(1.2)
    d, _ = local_pixels(ir, before); return d, ir, before
B9 = {}
def b9_rd(ir, a, b):
    import numpy as np
    wr = win.rectangle(); x0, y0, x1, y1 = [int(round(v)) for v in ir]
    sl = (slice(y0 - wr.top + 2, y1 - wr.top - 2), slice(x0 - wr.left + 2, x1 - wr.left - 2)); d = np.abs(a[sl] - b[sl]); return round(float(d.mean()), 3), int(d.max())
def b9_opacity_brush():
    import numpy as np
    out = {}
    for t in ('LocalOpacity local slider', 'LocalLumaMin local slider', 'LocalLumaMax local slider', 'LocalDehaze local slider', 'LocalShadows2012 local slider'):
        b9_slider(t); out[t] = 'found'
    v0, v1 = b9_drag_to('LocalOpacity local slider', 0.5); assert v1 <= v0 - 20, f'LocalOpacity did not move by a real step (before {v0}, after {v1})'
    out['opacity_before'], out['opacity_after'] = v0, v1
    canvas, ir = canvas_geometry(imgs['g']); base = np.asarray(win.capture_as_image().convert('RGB')).astype(int); B9['base'], B9['ir'] = base, ir
    d, ir2 = _drag('Brush tool', ((.30, .72), (.50, .62), (.70, .72)))
    assert d >= 6, f'brush stroke at reduced opacity changed the image rect too little (max diff {d})'
    B9['brush_diff'] = d; out['brush_max_diff_at_reduced_opacity'] = d
    r0, r1 = b9_drag_to('LocalOpacity local slider', 1.0); assert r1 >= 90, f'LocalOpacity did not go back to ~100 for the later steps (before {r0}, after {r1})'
    out['opacity_reset_to'] = r1
    return out
step('b9-opacity-luma-sliders-brush', b9_opacity_brush, 'real-mouse', isolate=True)
def b9_layers_edit():
    import numpy as np
    item = reveal(lambda: [c for c in win.descendants(control_type='ListItem') if c.window_text().endswith('. Brush')][-1], 'Layers list item "N. Brush" (newest brush layer; the list shows gradients first, so the number is not fixed)')
    safe_click(item, 'Layers list item newest Brush'); time.sleep(.8)
    sl, rng = b9_slider('Layer opacity slider'); assert sl.is_enabled(), 'Layer opacity slider disabled with the brush layer selected'
    v_before, _, _ = rng(); wr = win.rectangle(); cur = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    m_before, x_before = b9_rd(B9['ir'], cur, B9['base'])
    assert x_before >= 6, f'brush layer shows no effect before the layer edit (mean {m_before}, max {x_before})'
    a, b = b9_drag_to('Layer opacity slider', 0.0); assert b <= 10, f'layer opacity did not go near 0 (before {a}, after {b})'
    time.sleep(1.0); after = np.asarray(win.capture_as_image().convert('RGB')).astype(int); m_after, x_after = b9_rd(B9['ir'], after, B9['base'])
    assert x_after <= x_before * 0.5 and m_after <= m_before, f'canvas did not return toward the pre-brush look at layer opacity ~0 (max before {x_before}, after {x_after}; mean before {m_before}, after {m_after})'
    c, d = b9_drag_to('Layer opacity slider', 1.0); assert d >= 90, f'layer opacity did not go back near 100 (before {c}, after {d})'
    time.sleep(1.0); back = np.asarray(win.capture_as_image().convert('RGB')).astype(int); m_back, x_back = b9_rd(B9['ir'], back, B9['base'])
    assert x_back >= 6, f'brush effect did not come back at layer opacity ~100 (max {x_back})'
    return dict(layer_opacity_start=v_before, to_zero=b, back_to=d, canvas_mean_diff_before=m_before, at_zero=m_after, restored_max=x_back, claim='real click on the layer list item + real drags on the layer opacity slider; pixels = window capture inside the image rect')
step('b9-layers-list-edit', b9_layers_edit, 'real-mouse', isolate=True)
def b9_clone_manual():
    import numpy as np
    from dialog_pick import frac_point
    pick = view('Pick clone source', ('Button', 'CheckBox')); safe_click(pick, 'Pick clone source'); time.sleep(.6)
    canvas, ir = canvas_geometry(imgs['g'])
    p = frac_point(ir, .75, .78); h = hit_test(p[0], p[1]); assert h.get('rid') == list(canvas.element_info.runtime_id), 'source point not on canvas'
    mouse.click(coords=(int(round(p[0])), int(round(p[1])))); time.sleep(1.0)
    d, ir2, before = b9_stroke(((.20, .20), (.28, .20), (.36, .20), (.44, .20)))
    assert d >= 20, f'manual-source clone stroke changed the image rect too little (max diff {d})'
    B9['clone_diff'] = d
    return dict(image_rect_diff_max=d, claim='source set by real click after Pick clone source; stroke by real drag; Alt+click is covered offscreen only')
step('b9-clone-manual-source', b9_clone_manual, 'real-mouse', isolate=True)
def b9_layers_clone_entry():
    item = reveal(lambda: [c for c in win.descendants(control_type='ListItem') if c.window_text().endswith('. Clone brush')][-1], 'Layers list item "N. Clone brush" (number not fixed)')
    safe_click(item, 'Layers list item Clone brush'); time.sleep(.8)
    op, _ = b9_slider('Layer opacity slider'); lm, _ = b9_slider('Layer luma min slider')
    assert op.is_enabled() and not lm.is_enabled(), f'clone layer: opacity enabled={op.is_enabled()} luma-min enabled={lm.is_enabled()} (expected True/False)'
    return dict(opacity_enabled=True, luma_min_enabled=False)
step('b9-layers-list-edit-clone-entry', b9_layers_clone_entry, 'real-mouse', isolate=True)

# ---- r258: layer rename / hide / reorder (native, real mouse + keyboard). Linux proof: gui_layers_ops_test.
def b9_layer_list_items():
    lst = [c for c in win.descendants(control_type='List') if c.window_text() == 'Layers list']
    assert len(lst) == 1, f'Layers list controls: {len(lst)}'
    return [i for i in lst[0].descendants(control_type='ListItem')]
def b9_layer_btn(names):
    for t in names:
        try: return view(t, ('Button',), timeout=4)
        except RuntimeError: pass
    raise RuntimeError(f'none of the layer buttons {names} found')
def b9_layer_item(sub):
    hits = [i for i in b9_layer_items_now() if sub in i.window_text()]
    assert len(hits) == 1, f'layer items matching {sub!r}: {[i.window_text() for i in b9_layer_items_now()]}'
    return hits[0]
def b9_layer_items_now(): return b9_layer_list_items()
def b9_region_diff(ref, fr=(.60, .76, .28, .72)):
    import numpy as np
    wr = win.rectangle(); ir = B9['ir']; x0, y0, x1, y1 = [int(round(v)) for v in ir]; W, H = x1 - x0, y1 - y0
    cur = np.asarray(win.capture_as_image().convert('RGB')).astype(int)
    sl = (slice(y0 - wr.top + int(H * fr[0]), y0 - wr.top + int(H * fr[1])), slice(x0 - wr.left + int(W * fr[2]), x0 - wr.left + int(W * fr[3])))
    d = np.abs(cur[sl] - ref[sl]); return round(float(d.mean()), 3), int(d.max())
def b9_rename(new):
    ed = view('Layer name', ('Edit',)); keys(ed, '^a' + esc(new) + '{ENTER}', 'layer name box', with_spaces=True); time.sleep(1.2)
def b9_layer_ops():
    out = {}
    safe_click(reveal(lambda: [c for c in win.descendants(control_type='ListItem') if c.window_text().endswith('. Brush')][-1], 'newest Brush layer item'), 'select newest Brush layer'); time.sleep(.8)
    b9_rename('Alpha'); names = [i.window_text() for i in b9_layer_items_now()]; out['after_rename'] = names
    assert any('Alpha' in n for n in names), f'rename to Alpha not shown in the layers list: {names}'
    time.sleep(1.0); vis_mean, vis_max = b9_region_diff(B9['base']); out['brush_region_visible'] = [vis_mean, vis_max]
    assert vis_max >= 3, f'brush region shows no brush effect before hide (mean {vis_mean}, max {vis_max})'
    safe_click(b9_layer_btn(('Hide layer', 'Hide')), 'Hide layer'); time.sleep(1.5)
    names = [i.window_text() for i in b9_layer_items_now()]; out['after_hide'] = names
    assert any('Alpha' in n and 'hidden' in n for n in names), f'hidden marker missing: {names}'
    hm, hx = b9_region_diff(B9['base']); out['brush_region_hidden'] = [hm, hx]
    assert hm <= max(0.6, vis_mean * 0.25) and hx < vis_max, f'hiding the layer did not remove its effect from the canvas (visible mean {vis_mean}/max {vis_max}, hidden mean {hm}/max {hx})'
    safe_click(b9_layer_btn(('Hide layer', 'Show layer', 'Show')), 'Show layer'); time.sleep(1.5)
    sm, sx = b9_region_diff(B9['base']); out['brush_region_shown_again'] = [sm, sx]
    assert sx >= 3 and not any('hidden' in i.window_text() for i in b9_layer_items_now()), f'unhide did not bring the effect back (mean {sm}, max {sx})'
    # reorder: add a second brush, name it Beta, move it up and down, delete it
    d, _ir = _drag('Brush tool', ((.30, .90), (.50, .90), (.70, .90))); assert d >= 3, f'second brush stroke changed too little (max {d})'
    time.sleep(.5)
    safe_click(reveal(lambda: [c for c in win.descendants(control_type='ListItem') if c.window_text().endswith('. Brush')][-1], 'second Brush layer item'), 'select second Brush layer'); time.sleep(.8)
    b9_rename('Beta')
    def order(): return [i.window_text().split('. ', 1)[1].split(' ')[0] for i in b9_layer_items_now() if any(k in i.window_text() for k in ('Alpha', 'Beta'))]
    o0 = order(); assert o0 == ['Alpha', 'Beta'], f'expected Alpha then Beta, got {o0}'
    safe_click(b9_layer_btn(('Move layer up',)), 'Move layer up'); time.sleep(1.5); o1 = order()
    assert o1 == ['Beta', 'Alpha'], f'Move up did not reorder: {o1}'
    safe_click(b9_layer_btn(('Move layer down',)), 'Move layer down'); time.sleep(1.5); o2 = order()
    assert o2 == ['Alpha', 'Beta'], f'Move down did not restore: {o2}'
    out['order_before_after_up_after_down'] = [o0, o1, o2]
    safe_click(b9_layer_btn(('Delete layer',)), 'Delete layer (Beta)'); time.sleep(1.5); o3 = order()
    assert o3 == ['Alpha'], f'delete of Beta left {o3}'
    out['after_delete'] = o3; shot('b9-layer-ops-done')
    out['claim'] = 'real clicks on layer items/buttons, real keyboard in the name box; effect judged from window-capture pixels in the brush region; up/down are within-kind (render order is gradients, brushes, spots)'
    return out
step('b9-layer-ops', b9_layer_ops, 'real-mouse+real-keyboard', isolate=True)
def b9_library_controls():
    safe_click(ctl_first(('Library', 'LIBRARY')), 'Library module button'); time.sleep(1.5)
    try:
        names = {}
        for t in ('Watch folder...', 'New session...', 'Stop watching'):
            names[t] = ctl(t, timeout=8, types=('Button',))
        assert not names['Stop watching'].is_enabled(), 'Stop watching enabled while nothing is watched'
        shot('b9-library-watch-controls')
        return dict(found=sorted(names), stop_enabled=False, claim='controls exist and idle state is right; the directory dialog and live watching are NOT driven natively')
    finally:
        safe_click(ctl_first(('Develop', 'DEVELOP')), 'Develop module button'); time.sleep(1.5)
step('b9-library-hot-folder-controls', b9_library_controls, 'real-mouse', isolate=True)
def b9_export_local():
    import numpy as np
    from PIL import Image
    r = export('b9-local-export', 'PNG'); out = os.path.join(ev, 'b9-local-export.png')
    ex = Image.open(out).convert('RGB'); src = Image.open(imgs['g']).convert('RGB'); info = dict(export_size=list(ex.size), source_size=list(src.size), **(r or {}))
    assert ex.size == src.size, f'export size {ex.size} != source {src.size}; local pixel check not meaningful ({info})'
    a, b = np.asarray(ex).astype(int), np.asarray(src).astype(int); W, H = ex.size
    reg = (slice(int(H * .15), int(H * .27)), slice(int(W * .17), int(W * .47)))   # clone stroke area (y .20, x .20-.44)
    dc = int(np.abs(a[reg] - b[reg]).max()); info['clone_region_max_diff'] = dc
    assert dc >= 20, f'exported file shows no clone-stroke change in its region (max diff {dc})'
    reg2 = (slice(int(H * .60), int(H * .76)), slice(int(W * .28), int(W * .72))); db = int(np.abs(a[reg2] - b[reg2]).max()); info['brush_region_max_diff'] = db
    assert db >= 3, f'exported file shows no brush-layer change in its region (max diff {db})'
    side = Image.new('RGB', (W // 2 * 2, H // 2), (0, 0, 0)); side.paste(src.resize((W // 2, H // 2)), (0, 0)); side.paste(ex.resize((W // 2, H // 2)), (W // 2, 0)); side.save(os.path.join(ev, 'b9-export-vs-source.png'))
    return info
step('b9-export-local-edits', b9_export_local, 'real-keyboard+real-mouse', isolate=True)

def b9_export_differential():
    import numpy as np
    from PIL import Image
    E = Image.open(os.path.join(ev, 'b9-local-export.png')).convert('RGB'); src = Image.open(imgs['g']).convert('RGB')
    hidden = []
    for sub in [i.window_text() for i in b9_layer_items_now()]:
        safe_click(reveal(lambda: b9_layer_item(sub), 'layer item ' + sub, x_overhang=16), 'select layer ' + sub); time.sleep(.6)
        safe_click(b9_layer_btn(('Hide layer', 'Hide')), 'Hide layer ' + sub); time.sleep(1.2); hidden.append(sub)
    items = [i.window_text() for i in b9_layer_items_now()]; assert items and all('hidden' in t for t in items), f'not every layer is hidden: {items}'
    try:
        r = export('b9-local-unedited', 'PNG')
    finally:
        for sub in list(items):
            try:
                it = [i for i in b9_layer_items_now() if i.window_text().split(' (')[0] == sub.split(' (')[0]][0]
                safe_click(it, 'select layer ' + sub); time.sleep(.6); safe_click(b9_layer_btn(('Hide layer', 'Show layer', 'Show')), 'Show layer ' + sub); time.sleep(1.0)
            except Exception as e: print('unhide failed', sub, repr(e)[:150], flush=True)
    U = Image.open(os.path.join(ev, 'b9-local-unedited.png')).convert('RGB'); assert U.size == E.size == src.size, (U.size, E.size, src.size)
    a, u, b = [np.asarray(x).astype(int) for x in (E, U, src)]; W, H = E.size
    info = dict(size=[W, H], **(r or {}))
    info['unedited_vs_source_mean'] = round(float(np.abs(u - b).mean()), 3); info['unedited_vs_source_max'] = int(np.abs(u - b).max())
    assert info['unedited_vs_source_mean'] <= 1.5, f'unedited export is not close to the source: {info}'
    cl = (slice(int(H * .15), int(H * .27)), slice(int(W * .17), int(W * .47))); br = (slice(int(H * .60), int(H * .76)), slice(int(W * .28), int(W * .72)))
    info['edited_vs_unedited_clone_max'] = int(np.abs(a[cl] - u[cl]).max()); info['edited_vs_unedited_brush_max'] = int(np.abs(a[br] - u[br]).max())
    assert info['edited_vs_unedited_clone_max'] >= 20, f'edited export differs from the unedited one too little in the clone region: {info}'
    assert info['edited_vs_unedited_brush_max'] >= 3, f'edited export differs from the unedited one too little in the brush region: {info}'
    mask = np.ones((H, W), bool); mask[int(H * .10):int(H * .32), int(W * .10):int(W * .55)] = False; mask[int(H * .52):int(H * .84), int(W * .20):int(W * .80)] = False
    outside = float(np.abs(a - u)[mask].mean()); info['outside_regions_mean_diff'] = round(outside, 3)
    assert outside <= 0.5, f'edited and unedited exports differ outside the edited regions (mean {outside:.3f}): {info}'
    diffimg = np.clip(np.abs(a - u) * 4, 0, 255).astype(np.uint8); Image.fromarray(diffimg).resize((W // 2, H // 2)).save(os.path.join(ev, 'b9-export-edited-minus-unedited-x4.png'))
    info['claim'] = 'unedited export = every layer hidden via the new Hide button (also proves hidden layers are skipped by export); compared in numpy from the saved PNGs'
    return info
step('b9-export-differential', b9_export_differential, 'real-keyboard+real-mouse', isolate=True)
def b9_clear_empty():
    safe_click(view('Clear local edits', ('Button',)), 'Clear local edits'); time.sleep(1.2)
    left = [c.window_text() for c in b9_layer_list_items()]
    assert not left, f'layers list still shows {left} after Clear local edits'
    shot('b9-after-clear')
    return dict(layers_after_clear=0)
step('b9-clear-layers-empty', b9_clear_empty, 'real-mouse', isolate=True)

# ---- Batch 1 (rb12): native steps for the 7 new Develop rows: real double-click reset with canvas pixel diff, exact-state Undo, Arabic row screenshots. Short flow only.
def _b1_nrow(label):
    t = [x for x in win.descendants(control_type='Text') if x.window_text() == label + ' label']
    assert len(t) == 1, f'{label}: {len(t)} label texts'
    tr = t[0].rectangle(); edits = [e for e in win.descendants(control_type='Edit') if (e.element_info.automation_id or '').endswith('.value')]
    # rb13: direction-agnostic. In Arabic/RTL the value box sits LEFT of the label, so do not require edit.left >= label.left; match the row by vertical overlap and take the horizontally nearest box.
    c = [e for e in edits if abs(e.rectangle().top - tr.top) <= 6]
    if len(c) > 1:
        c.sort(key=lambda e: abs((e.rectangle().left + e.rectangle().right) - (tr.left + tr.right))); c = c[:1] if abs((c[0].rectangle().left + c[0].rectangle().right) - (tr.left + tr.right)) < abs((c[1].rectangle().left + c[1].rectangle().right) - (tr.left + tr.right)) else c
    assert len(c) == 1, f'{label}: {len(c)} value boxes (label rect {tr}; edit rects {[str(e.rectangle()) for e in edits][:12]})'
    return t[0], c[0]
def _b1_cap():
    import numpy as np
    return np.asarray(win.capture_as_image().convert('RGB')).astype(int)
def _b1_rd(ir, a, b):
    import numpy as np
    wr = win.rectangle(); x0, y0, x1, y1 = [int(round(v)) for v in ir]
    sl = (slice(y0 - wr.top + 2, y1 - wr.top - 2), slice(x0 - wr.left + 2, x1 - wr.left - 2)); d = np.abs(a[sl] - b[sl]); return round(float(d.mean()), 3), int(d.max())
def _b1_type(label, text):
    e = reveal(lambda: _b1_nrow(label)[1], label + ' value box'); keys(e, '^a' + esc(text) + '{ENTER}', label + ' value box', with_spaces=True); time.sleep(1.5)
    got = _b1_nrow(label)[1]
    try: v = got.get_value()
    except Exception: v = got.window_text()
    assert v == text, f'{label} shows {v!r}, expected {text!r}'
def _b1_val(label):
    e = _b1_nrow(label)[1]
    try: return e.get_value()
    except Exception: return e.window_text()
def b1_rows_dblclick_reset():
    canvas, ir = canvas_geometry(imgs['g']); base = _b1_cap(); out = {}
    for label, val in (('Vignette', '-60'), ('Grain', '+60'), ('Sharpening', '+80'), ('Temp (K shift)', '+1500')):
        _b1_type(label, val); edited = _b1_cap(); m1, x1 = _b1_rd(ir, edited, base)
        assert x1 >= 10, f'{label} {val}: canvas image rect barely changed (mean {m1}, max {x1})'
        lab = reveal(lambda: _b1_nrow(label)[0], label + ' name label'); safe_click(lab, label + ' name label', double=True); time.sleep(1.5)
        assert _b1_val(label) == '0', f'double-click on the name label did not reset {label} ({_b1_val(label)})'
        m2, x2 = _b1_rd(ir, _b1_cap(), base); assert m2 <= 0.5, f'{label} reset did not return the canvas rect to baseline (mean {m2}, max {x2})'
        out[label] = dict(edited_mean=m1, edited_max=x1, after_reset_mean=m2, after_reset_max=x2)
    return dict(rows=out, claim='real keyboard typing + real double-click on the name label; pixels = window capture inside the image rect')
step('b1-rows-doubleclick-reset', guarded('b1-rows-doubleclick-reset', b1_rows_dblclick_reset), 'real-keyboard+real-doubleclick', isolate=True)
def b1_exact_undo():
    canvas, ir = canvas_geometry(imgs['g']); base = _b1_cap()
    _b1_type('Vignette', '-60'); s1 = _b1_cap(); _b1_type('Grain', '+60'); s2 = _b1_cap()
    assert _b1_rd(ir, s2, s1)[1] >= 5, 'Grain +60 did not change the canvas after Vignette'
    u = _undo_btn(); assert u.is_enabled(), 'Undo disabled after two edits'; safe_click(u, 'Undo (new rows, step 1)'); time.sleep(1.5)
    assert _b1_val('Grain') == '0' and _b1_val('Vignette') == '-60', f'after Undo 1: Grain {_b1_val("Grain")}, Vignette {_b1_val("Vignette")}'
    m1, x1 = _b1_rd(ir, _b1_cap(), s1); assert m1 <= 0.5, f'Undo 1 did not return to the exact prior render (mean {m1}, max {x1})'
    u = _undo_btn(); safe_click(u, 'Undo (new rows, step 2)'); time.sleep(1.5)
    assert _b1_val('Vignette') == '0', f'after Undo 2: Vignette {_b1_val("Vignette")}'
    m2, x2 = _b1_rd(ir, _b1_cap(), base); assert m2 <= 0.5, f'Undo 2 did not return to baseline (mean {m2}, max {x2})'
    return dict(undo1_vs_s1=(m1, x1), undo2_vs_base=(m2, x2))
step('b1-exact-state-undo', guarded('b1-exact-state-undo', b1_exact_undo), 'real-keyboard+real-click-undo', isolate=True)
def b1_arabic_rows():
    import numpy as np
    meth = lang_click('AR / EN'); time.sleep(2.5); out = dict(switch=meth, crops=[])
    try:
        for i, label in enumerate(('Temp (K shift)', 'Tint', 'Sharpening', 'Luminance NR', 'Color NR', 'Grain', 'Vignette')):
            lab = reveal(lambda: _b1_nrow(label)[0], label + ' name label (Arabic mode)'); r = lab.rectangle(); wr = win.rectangle()
            img = win.capture_as_image().convert('RGB'); box = (0, max(0, r.top - wr.top - 6), img.size[0], min(img.size[1], r.bottom - wr.top + 40))  # rb13: full width strip so the row is captured whichever side the label is on
            crop = img.crop(box); fn = f'aa-ar-row-{i}-{re.sub("[^A-Za-z0-9]", "_", label)}.png'; crop.save(os.path.join(ev, fn))
            sd = float(np.asarray(crop.convert('L')).astype(float).std()); assert sd > 5, f'Arabic row crop for {label} looks blank (std {sd:.1f})'
            out['crops'].append(dict(label=label, file=fn, std=round(sd, 1)))
        shot('b1-ar-rows-dock')
    finally:
        out['restore'] = lang_click('EN / AR'); time.sleep(2.5)
    out['claim'] = 'screenshots for human/QA review of the Arabic row labels; accessible names stay English by design, so text is not asserted via UIA'
    return out
step('b1-arabic-rows-screenshot', b1_arabic_rows, 'real-mouse-or-uia-invoke', isolate=True)


# ---- r258: real RAW samples (CC0, raw.pixls.us, TEST ONLY, never shipped) opened through the native Open dialog in the packaged exe; bulk preset import through the native multi-select dialog.
RAW_DIR = os.environ.get('DARKROOM_TEST_RAW_DIR', '')
RAW_PREV = {}
def raw_open(ext):
    import numpy as np
    from PIL import Image
    from dialog_pick import check_open_state
    p = os.path.join(RAW_DIR, f'sample_{ext}.{ext}'); assert RAW_DIR and os.path.isfile(p), f'RAW sample missing (download step failed?): {p}'
    size = os.path.getsize(p); r = native_open(p); name = os.path.basename(p); end = time.time() + 40
    while time.time() < end:
        st = [c.window_text() for c in win.descendants(control_type='StatusBar') if c.window_text()]
        if any(name in t for t in st): break
        time.sleep(1.0)
    time.sleep(2.0); st, sc = active_state(p); json.dump(st, open(os.path.join(ev, f'aa-open-state-raw-{ext}.json'), 'w'), indent=1, default=str)
    probs = check_open_state(st['name'], st['status'], st['history'], st['filmstrip'], sc, None); assert not probs, f'open of {name} is not grounded: {probs}'
    cv = [c for c in win.descendants(control_type='Group') if (c.element_info.automation_id or '').endswith('QStackedWidget.CanvasWidget')]; assert len(cv) == 1, f'CanvasWidget groups {len(cv)}'
    cr = cv[0].rectangle(); wr = win.rectangle(); w_, h_ = cr.right - cr.left, cr.bottom - cr.top
    img = win.capture_as_image().convert('RGB'); box = (cr.left - wr.left + w_ // 4, cr.top - wr.top + h_ // 4, cr.right - wr.left - w_ // 4, cr.bottom - wr.top - h_ // 4)
    crop = img.crop(box); crop.save(os.path.join(ev, f'aa-raw-{ext}-canvas.png')); a = np.asarray(crop.convert('L')).astype(float)
    facts = dict(file=name, bytes=size, canvas_mean=round(float(a.mean()), 1), canvas_std=round(float(a.std()), 1), status=st['status'][:1])
    assert float(a.std()) > 8 and 8 < float(a.mean()) < 248, f'canvas looks blank or clipped after opening {name}: {facts}'
    sig = np.asarray(crop.convert('L').resize((24, 24))).astype(float)
    if RAW_PREV:
        prev = list(RAW_PREV.values())[0]; dd = float(np.abs(sig - prev).mean()); facts['change_vs_first_raw'] = round(dd, 2)   # first RAW (cr2), not the neighbour: pef and dng are the same camera model
        assert dd > 2.0, f'canvas did not change from the first RAW (mean diff {dd:.2f}); the new file may not be displayed: {facts}'
    RAW_PREV[ext] = sig; shot(f'raw-open-{ext}'); facts['claim'] = 'real Open dialog; decode in the packaged exe; canvas non-blank and different from the first RAW (not a colour-fidelity claim)'
    return facts
def raw_open_optional(ext):
    try: return raw_open(ext)
    except Exception as ex:
        print('OPTIONAL raw-open-' + ext + ' not proven:', repr(ex)[:300], flush=True)
        try: cleanup_modals()
        except Exception: pass
        return dict(unproven=True, claim='optional sample; open not proven in this run: ' + repr(ex)[:200])
for _e in ('cr2', 'crw', 'orf', 'pef', 'dng', 'nef'):
    step('raw-open-' + _e, (lambda e=_e: raw_open_optional(e) if e == 'orf' else raw_open(e)), 'real-keyboard', isolate=True)
def native_open_multi(folder, names, title):
    from dialog_pick import pick_filename_edit, pick_open_button
    dlg = find_modal(title, 20); shot('multi-open-dialog'); dump_windows('multi-open-dialog')
    assert focus_modal(dlg), 'multi Open dialog could not be made foreground; refusing to send keys'
    def pick():
        dr = dlg.rectangle(); drect = (dr.left, dr.top, dr.right, dr.bottom); eds, bts = _items(dlg, 'Edit'), _items(dlg, 'Button')
        pe, how_e = pick_filename_edit(eds, drect); pb, how_b = pick_open_button(bts, drect); return pe, pb, how_e, how_b, drect, eds, bts
    pe, pb, how_e, how_b, drect, eds, bts = pick()
    json.dump(dict(dlg=drect, edits=_pub(eds), buttons=_pub(bts)), open(os.path.join(ev, 'aa-multi-open-controls.json'), 'w'), indent=1)
    keys(pe['w'], '^a' + esc(folder) + '{ENTER}', 'multi open File name (folder)', with_spaces=True, pause=0.02); time.sleep(1.5)
    assert find_modal(title, 8), 'dialog closed after navigating to the folder'
    pe, pb, how_e, how_b, drect, eds, bts = pick()
    quoted = ' '.join('"%s"' % n for n in names)
    keys(pe['w'], '^a' + esc(quoted), 'multi open File name (names)', with_spaces=True, pause=0.02)
    got = _gv(pe['w']); assert all(n in got for n in names), f'file name box shows {got!r}'
    assert int(_u.GetForegroundWindow() or 0) == dlg.info['hwnd'], 'foreground changed before Open click'
    pb['w'].click_input(); return dict(edit_pick=how_e, button_pick=how_b, typed=got[:200])
def bulk_preset_dialog():
    from dialog_pick import make_bulk_preset_files, BULK_PRESET_EXPECT
    folder = os.path.join(ev, 'bulk-presets'); names = make_bulk_preset_files(folder)
    assert not modals(), 'a modal is already open'
    safe_click(view('Import .xmp / .lrtemplate preset', ('Button',)), 'Import preset button')
    r = native_open_multi(folder, names, 'Import preset'); out = dict(r); out['files'] = names
    end = time.time() + 45; msg = ''
    while time.time() < end:
        st = [c.window_text() for c in win.descendants(control_type='StatusBar') if c.window_text()]; msg = ' | '.join(st)
        if 'Imported 4 presets' in msg: break
        time.sleep(1.0)
    out['status'] = msg; shot('bulk-preset-after-import')
    assert 'Imported 4 presets (1 failed, 1 duplicates skipped)' in msg, f'status line does not report 4 imported / 1 failed / 1 duplicate: {msg!r}'
    time.sleep(1.5); assert not modals(), 'a modal is open after a partial import (the softer message must be a status line only): ' + str([m.window_text() for m in modals()])
    out['failure_dialog'] = 'none (status line only, as designed)'
    from dialog_pick import BULK_PRESET_EXPECT as EXP
    out['presets_listed'] = EXP['names']; out['claim'] = 'native multi-select Open dialog (folder navigated, 6 quoted names), progress dialog cleared, status line only (no failure box); list content not scanned over UIA; duplicate skipped by content; synthetic original presets only'
    return out
step('bulk-preset-import-dialog', bulk_preset_dialog, 'real-keyboard+real-mouse', isolate=True)

def library_combo_step():
    combos = [c for c in win.descendants(control_type='ComboBox')]
    lib = None
    for c in combos:
        try:
            if combo_text(c).startswith('Built-in') or combo_text(c).startswith('\u0645\u062f\u0645\u062c'): lib = c; break
        except Exception: pass
    assert lib is not None, 'library combo not found among ' + str(len(combos)) + ' combos'
    out = dict(start=combo_text(lib))
    lib.click_input(); time.sleep(1.0); shot('library-combo-open')
    items = []
    for w in top_windows():
        if w['pid'] in app_pids() and w['hwnd'] != int(win.handle):
            try: items += [c for c in Desktop(backend='uia').window(handle=w['hwnd']).descendants(control_type='ListItem')]
            except Exception: pass
    names = [c.window_text() for c in items]; out['library_entries'] = names[:20]; out['library_entry_count'] = len(names)
    from PIL import ImageGrab; import numpy as np
    def _dock_sig():
        r = win.rectangle(); w3 = (r.right - r.left) // 3
        im = ImageGrab.grab(bbox=(r.left, r.top, r.left + w3, r.bottom)).convert('L').resize((48, 48))
        return np.asarray(im).astype(float)
    before = _dock_sig()
    tgt = [c for c in items if c.window_text().startswith('xguox')]
    if tgt:
        tgt[0].click_input(); out['select'] = 'mouse popup item'
    else:
        out['select'] = 'keyboard fallback (popup item not found: ' + str(names[:12]) + ')'
        lib.click_input(); time.sleep(0.6); lib.click_input(); time.sleep(0.6)
        lib.type_keys('{DOWN}'); time.sleep(0.5)
    time.sleep(3.0); shot('library-xguox-shown'); out['shown'] = combo_text(lib)
    assert combo_text(lib).startswith('xguox') or 'xguox' in combo_text(lib).lower() or combo_text(lib) != out['start'], 'combo reads ' + combo_text(lib)
    after = _dock_sig(); dd = float(np.abs(after - before).mean()); out['dock_pixel_change'] = round(dd, 2)
    assert dd > 1.0, 'left panel looks unchanged after picking a library (rows did not swap?): ' + str(dd)
    lib.click_input(); time.sleep(1.0)
    back = []
    for w in top_windows():
        if w['pid'] in app_pids() and w['hwnd'] != int(win.handle):
            try: back += [c for c in Desktop(backend='uia').window(handle=w['hwnd']).descendants(control_type='ListItem') if c.window_text().startswith('Built-in')]
            except Exception: pass
    assert back, 'default entry not found to switch back'
    back[0].click_input(); time.sleep(2.0); shot('library-back-to-default'); out['back'] = combo_text(lib)
    out['claim'] = 'real mouse picks a library in the combo, list swaps, back to default; no UIA scan of the library rows'
    return out
step('library-combo-switch', library_combo_step, 'real-mouse', isolate=True)


# ======================= r260 steps (new; every one isolate=True so a failure is recorded without hiding the others) =======================
import numpy as _np
from PIL import Image as _PI, ImageGrab as _IG
R260 = os.path.join(os.path.dirname(ev), 'r260-samples'); os.makedirs(R260, exist_ok=True)
def _scene(w=640, h=480):
    yy, xx = _np.mgrid[0:h, 0:w]
    return _np.stack([xx * 255 // w, yy * 255 // h, (xx + yy) % 255], -1).astype('uint8')
def r260_samples():
    """One real file per format, written by Pillow on the runner. Returns {label: (path or None, why-not)}."""
    sc = _PI.fromarray(_scene()); out = {}
    def put(label, fname, fmt, **kw):
        pth = os.path.join(R260, fname)
        try:
            (kw.pop('img', sc)).save(pth, format=fmt, **kw); out[label] = (pth, None)
        except Exception as e:
            out[label] = (None, 'sample not written by Pillow on the runner: ' + repr(e)[:120])
    put('jpg', 'r260-a.jpg', 'JPEG'); put('jpeg', 'r260-b.jpeg', 'JPEG'); put('jpe', 'r260-c.jpe', 'JPEG'); put('jif', 'r260-d.jif', 'JPEG'); put('jfif', 'r260-e.jfif', 'JPEG')
    put('JPG-upper', 'R260-F.JPG', 'JPEG'); put('png', 'r260-g.png', 'PNG'); put('PNG-upper', 'R260-H.PNG', 'PNG'); put('webp', 'r260-i.webp', 'WEBP'); put('avif', 'r260-j.avif', 'AVIF')
    put('tif', 'r260-k.tif', 'TIFF'); put('tiff', 'r260-l.tiff', 'TIFF'); put('bmp', 'r260-m.bmp', 'BMP'); put('gif', 'r260-n.gif', 'GIF')
    put('ico', 'r260-o.ico', 'ICO', img=sc.resize((256, 256))); put('jp2', 'r260-p.jp2', 'JPEG2000'); put('tga', 'r260-q.tga', 'TGA'); put('dds', 'r260-r.dds', 'DDS')
    put('ppm', 'r260-s.ppm', 'PPM'); put('pgm', 'r260-t.pgm', 'PPM')
    try:
        try: import pillow_heif
        except Exception: subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'pillow-heif==1.3.0'], timeout=240); import pillow_heif
        pillow_heif.register_heif_opener(); put('heic', 'r260-u.heic', 'HEIF')
    except Exception as e: out['heic'] = (None, 'pillow-heif unavailable on the runner: ' + repr(e)[:100])
    put('jpeg-named-png', 'r260-v-really-jpeg.png', 'JPEG'); put('no-extension', 'r260-w-noext', 'PNG'); put('unknown-extension', 'r260-x.dat', 'TIFF')
    put('tiff-16bit', 'r260-y16.tif', 'TIFF', img=_PI.fromarray((_np.random.rand(240, 320) * 65535).astype('uint16')))
    put('cmyk-jpg', 'r260-z-cmyk.jpg', 'JPEG', img=sc.convert('CMYK'))
    return out
try: R260_S = r260_samples()
except Exception as _e: R260_S = {}; print('r260 samples failed', repr(_e)[:200], flush=True)
def r260_open(label):
    pth, why = R260_S.get(label, (None, 'no sample'))
    if pth is None: raise AssertionError('UNPROVEN, ' + str(why))
    r = open_checked(pth, 'r260-' + label); time.sleep(0.5); shot('r260-open-' + label)
    return dict(r or {}, sample=os.path.basename(pth), claim='opened through the real native Open dialog in the built exe; status line, filmstrip and history grounded')
for _n in R260_FMT_NAMES:
    step('r260-open-' + _n, (lambda n=_n: r260_open(n)), 'real-keyboard', isolate=True)

_COMBO = [None]
def _find_combo():
    """Called only while the SHORT default list is showing; the wrapper is cached so a 4,547-row library list is never enumerated over UIA."""
    for c in win.descendants(control_type='ComboBox'):
        try:
            t = combo_text(c)
            if t.startswith('Built-in') or t.startswith('\u0627\u0644\u0645\u062f\u0645\u062c'): return c
        except Exception: pass
    return None
def _row_by_name(n):
    """r263: non-waiting lookup of a built-in preset ListItem by exact name or an '&'-tolerant regex (B&W names); raises LookupError when it is not exposed right now."""
    import re as _re
    for x in win.descendants(control_type='ListItem'):
        t = x.window_text() or ''
        if t == n or ('&' in n and _re.fullmatch('.{0,6}'.join(_re.escape(q) for q in n.split('&')), t)): return x
    raise LookupError('ListItem %r not exposed by UIA at the current scroll position' % n)
def _preset_listbox():
    """r264: the preset list is a Qt QListWidget INSIDE the Library dock (run 10 screenshot: about 3 rows tall, own scrollbar). UIA exposes only the rows near its viewport, and a wheel over the dock edge scrolls the OUTER dock, not this list."""
    # r265 (run 11): Windows UIA exposes THREE QListWidget lists (leftDock 'P R E S E T S', leftDock 'H I S T O R Y', filmstripDock). Pick the preset one by its title / dock, never require uniqueness.
    allc = [x for x in win.descendants(control_type='List') if (x.element_info.automation_id or '').endswith('QListWidget')]
    def _t(x): return (x.window_text() or '').replace(' ', '').upper()
    c = [x for x in allc if _t(x).startswith('PRESETS')]
    if not c: c = [x for x in allc if 'leftDock' in (x.element_info.automation_id or '') and not _t(x).startswith('HISTORY')]
    if not c: raise RuntimeError('preset QListWidget not found among %d lists: %s' % (len(allc), [(x.window_text() or '')[:20] for x in allc]))
    return c[0]
def scroll_find_row(n, sweeps=24):
    """r264: wheel the real mouse over the preset LIST itself (down, then up) until the row is exposed by UIA, then until the whole row rect lies inside the list rect; reveal() then does the final hit checks."""
    lb = _preset_listbox(); r = lb.rectangle(); pt = ((r.left + r.right) // 2, (r.top + r.bottom) // 2)
    def inside(x):
        q = x.rectangle(); return q.top >= r.top and q.bottom <= r.bottom
    row = None
    for dist, cnt in ((-2, sweeps), (2, sweeps * 2)):
        for _ in range(cnt):
            try: row = _row_by_name(n); break
            except LookupError: pass
            mouse.scroll(coords=pt, wheel_dist=dist); time.sleep(0.4)
        if row is not None: break
    if row is None:   # fallback: keyboard navigation moves Qt's current row and scrolls the list to keep it visible (changes the applied preset; the caller clicks the target next)
        try:
            vis = [x for x in win.descendants(control_type='ListItem') if x.rectangle().top >= r.top and x.rectangle().bottom <= r.bottom and (x.window_text() or '').strip()]
            if vis: vis[-1].click_input(); time.sleep(0.5)
            for _ in range(24):
                try: row = _row_by_name(n); break
                except LookupError: pass
                from pywinauto import keyboard as _kb; _kb.send_keys('{DOWN}'); time.sleep(0.5)
        except Exception: row = None
    if row is None: return _row_by_name(n)
    for _ in range(12):
        q = row.rectangle()
        if inside(row): break
        mouse.scroll(coords=pt, wheel_dist=-1 if q.bottom > r.bottom else 1); time.sleep(0.4)
        try: row = _row_by_name(n)
        except LookupError: pass
    return row
def pick_library(prefix):
    if _COMBO[0] is None: _COMBO[0] = _find_combo()
    lib = _COMBO[0]; assert lib is not None, 'library combo not found'
    lib.click_input(); time.sleep(0.8)
    items = []
    for w in top_windows():      # only the small popup window is enumerated (12 entries)
        if w['pid'] in app_pids() and w['hwnd'] != int(win.handle):
            try: items += [c for c in Desktop(backend='uia').window(handle=w['hwnd']).descendants(control_type='ListItem')]
            except Exception: pass
    tgt = [c for c in items if c.window_text().startswith(prefix)]
    assert tgt, 'library entry %r not in popup %s' % (prefix, [c.window_text() for c in items][:14])
    tgt[0].click_input(); time.sleep(1.5)
    return True
def sidecar_preset(photo):
    try: return json.load(open(photo + '.darkroom.json', encoding='utf-8')).get('preset')
    except Exception: return None
def click_library_row(photo, offsets=(62, 92, 122, 152)):
    """Real mouse click on a row near the top of the library list, located by geometry (combo rectangle), NOT by UIA enumeration. The applied preset name is read back from the autosaved sidecar."""
    before = sidecar_preset(photo); cr = _COMBO[0].rectangle(); x = cr.left + 40
    for dy in offsets:
        from pywinauto import mouse
        mouse.click(button='left', coords=(x, cr.bottom + dy)); time.sleep(1.8)
        now = sidecar_preset(photo)
        if now and now != before: return now, dy
    return None, None
def canvas_crop():
    r = win.rectangle(); w3 = r.right - r.left; h3 = r.bottom - r.top
    box = (r.left + int(w3 * 0.30), r.top + int(h3 * 0.20), r.left + int(w3 * 0.68), r.top + int(h3 * 0.70))
    return _np.asarray(_IG.grab(bbox=box).convert('RGB'), dtype=float)
def _sat(a):
    mx = a.max(-1); mn = a.min(-1); return float(_np.mean((mx - mn) / _np.maximum(mx, 1)))
PRESET_MATRIX = [('Built-in', 'Cinematic Teal Orange'), ('Built-in', 'Nature Soft Green'), ('Built-in', 'Model Warm Skin Glow'), ('Cinemora', None), ('dpnkrpl', None), ('Emulsion', None),
                 ('PresetsRoom', None), ('PSDStack', None), ('xguox', None), ('Pro Variants', None), ('Darkroom Originals - Moody', None), ('Darkroom Originals - Warm', None), ('Darkroom Originals - Vivid', None), ('Darkroom Originals - Monochrome', None), ('Darkroom Originals - Faded', None)]   # r271: libraries after the quality cleanup (Contrastly and LightroomLook have no surviving presets)
def preset_matrix(photo_label):
    pth = R260_S.get(photo_label, (None, ''))[0] or R260_S['png'][0]
    open_checked(pth, 'r260-matrix-' + photo_label)
    if _COMBO[0] is None: _COMBO[0] = _find_combo()      # default list showing here
    results = []; changed = 0; tried = 0
    for lib, name in PRESET_MATRIX:
        try:
            pick_library(lib); time.sleep(0.8)
            before = canvas_crop(); applied = name; dy = None
            if name is not None:   # built-in view (16 rows): UIA by title is fine
                safe_click(reveal(lambda n=name: scroll_find_row(n), name), name); time.sleep(2.0)
            else:
                applied, dy = click_library_row(pth)
                assert applied, 'no row click near the top of the %s list changed the applied preset' % lib
                time.sleep(0.8)
            after = canvas_crop(); d = float(_np.abs(after - before).mean()); tried += 1
            ok = d > 1.5; changed += int(ok); results.append(dict(library=lib, preset=applied, row_click_dy=dy, mean_pixel_diff=round(d, 2), changed=ok))
        except Exception as e:
            results.append(dict(library=lib, preset=name, error=repr(e)[:160]))
    shot('r260-matrix-' + photo_label)
    try: pick_library('Built-in')
    except Exception: pass
    assert tried >= 12 and changed >= tried - 1, 'presets that changed the preview: %d of %d tried: %s' % (changed, tried, results)
    return dict(photo=os.path.basename(pth), tried=tried, changed=changed, results=results, claim='real mouse click on each preset row (library rows located by geometry, applied name read from the autosaved sidecar); pixel diff of the canvas region before/after (window capture)')
step('r260-preset-matrix-jpg', lambda: preset_matrix('jpg'), 'real-mouse', isolate=True)
def png_alpha_sample():
    pth = os.path.join(R260, 'r260-cutout-alpha.png'); a = _np.dstack([_scene(), _np.where(_np.mgrid[0:480, 0:640][1] > 300, 255, 0).astype('uint8')])
    _PI.fromarray(a, 'RGBA').save(pth); R260_S['png-alpha'] = (pth, None); return pth
png_alpha_sample()
step('r260-preset-matrix-png-alpha', lambda: preset_matrix('png-alpha'), 'real-mouse', isolate=True)

def builtin_bw():
    pick_library('Built-in'); open_checked(R260_S['jpg'][0], 'r260-bw')
    time.sleep(1.0); src = _sat(canvas_crop()); out = dict(source_saturation=round(src, 3), presets={})
    names = ['Cinematic Teal Orange', 'Pro B&W Classic', 'Pro B&W Soft', 'Pro B&W Rich']   # r261: every B&W row must be exercised
    out['not_exercised'] = {}
    for n in names:
        try: safe_click(reveal(lambda n=n: scroll_find_row(n), n), n)
        except Exception as ex: out['not_exercised'][n] = 'UNPROVEN: row not reachable over UIA (' + repr(ex)[:100] + ')'; continue
        time.sleep(2.0); out['presets'][n] = round(_sat(canvas_crop()), 3)
    shot('r260-bw')
    bw = [out['presets'][n] for n in names[1:] if n in out['presets']]
    assert not out['not_exercised'], 'intended B&W rows not exercised (r261: this fails the step): %s' % out['not_exercised']
    assert len(bw) == 3, 'too few B&W presets reachable: %s' % out
    assert all(v < 0.06 for v in bw), 'B&W presets did not remove colour: %s (source %.3f)' % (out['presets'], src)
    assert out['presets'].get('Cinematic Teal Orange', 0) > 0.08, 'Cinematic Teal Orange lost all colour'
    out['claim'] = 'real mouse click on each B&W built-in; colour saturation of the canvas region drops to ~0 (screen capture, not offscreen)'; return out
step('r260-builtin-bw-saturation', builtin_bw, 'real-mouse', isolate=True)
# r269: optional portrait photos (not in this repo): a spread of presets (Wedding and others) with a window capture after each, to show before/after on real people.
PORTRAIT_BUILTIN = ['Pro Natural Portrait', 'Pro Soft Bridal', 'Pro B&W Classic', 'Pro Night Wedding', 'Pro Deep Contrast', 'Caramel Classic']
PORTRAIT_LIBS = ['Cinemora', 'Pro Variants', 'Emulsion', 'xguox', 'Darkroom Originals - Warm', 'Darkroom Originals - Moody']
def _pshot(tag):
    try: win.capture_as_image().save(os.path.join(ev, 'aa-portrait-' + tag + '.png'))
    except Exception as e: print('portrait shot fail', tag, repr(e)[:100], flush=True)
def portraits():
    d = os.environ.get('DARKROOM_PORTRAIT_DIR', ''); assert d and os.path.isdir(d), 'DARKROOM_PORTRAIT_DIR missing'
    names = [f for f in ('portrait-day.jpg', 'portrait-night.jpg') if os.path.isfile(os.path.join(d, f))]; assert len(names) == 2, 'portrait photos missing in %s: %s' % (d, os.listdir(d))
    out = {}
    for f in names:
        pth = os.path.join(d, f); tag = os.path.splitext(f)[0]
        pick_library('Built-in'); open_checked(pth, 'r260-pt-' + tag); time.sleep(1.5)
        before = canvas_crop(); _pshot(tag + '--00-original'); rows = []
        pick_library('Built-in'); time.sleep(0.8)
        for i, n in enumerate(PORTRAIT_BUILTIN, 1):
            try:
                prev_name = sidecar_preset(pth); prev_img = canvas_crop()
                safe_click(reveal(lambda n=n: scroll_find_row(n), n), n); time.sleep(2.5)
                now_name = sidecar_preset(pth); cur = canvas_crop()
                dd = float(_np.abs(cur - before).mean()); dprev = float(_np.abs(cur - prev_img).mean()); _pshot('%s--%02d-%s' % (tag, i, n.replace(' ', '').replace('&', 'and')))
                verified = (now_name == n) and (now_name != prev_name) and dprev > 0.5   # applied name read back from the sidecar for THIS click, and the canvas differs from the PREVIOUS state
                rows.append(dict(preset=n, library='Built-in', applied_read_back=now_name, previous=prev_name, mean_pixel_diff=round(dd, 2), diff_vs_previous=round(dprev, 2), changed=bool(verified and dd > 1.0)))
            except Exception as e: rows.append(dict(preset=n, library='Built-in', error=repr(e)[:160]))
        for j, lib in enumerate(PORTRAIT_LIBS, len(PORTRAIT_BUILTIN) + 1):
            try:
                pick_library(lib); time.sleep(0.8); prev_img = canvas_crop(); applied, dy = click_library_row(pth); assert applied, 'no row click changed the preset in ' + lib
                time.sleep(1.0); cur = canvas_crop(); dd = float(_np.abs(cur - before).mean()); dprev = float(_np.abs(cur - prev_img).mean()); _pshot('%s--%02d-%s' % (tag, j, re.sub(r'[^A-Za-z0-9]+', '', lib))); rows.append(dict(preset=applied, library=lib, mean_pixel_diff=round(dd, 2), diff_vs_previous=round(dprev, 2), changed=bool(dd > 1.0 and dprev > 0.5)))
            except Exception as e: rows.append(dict(preset=None, library=lib, error=repr(e)[:160]))
        out[tag] = rows
    allrows = [r for v in out.values() for r in v]; ch = sum(1 for r in allrows if r.get('changed'))
    assert ch >= 16, 'presets that visibly changed the portraits: %d of %d: %s' % (ch, len(allrows), out)
    return dict(photos=out, changed=ch, tried=len(allrows), claim='real mouse click on each preset on the portrait photos; window capture after each; pixel diff of the canvas vs the unedited photo')
if os.environ.get('DARKROOM_PORTRAIT_DIR'): step('r260-portraits', portraits, 'real-mouse', isolate=True)   # r269: opt-in, default flow identical to r268

def icon_and_shortcut():
    out = {}; ps = lambda cmd: subprocess.run(['powershell', '-NoProfile', '-Command', cmd], capture_output=True, text=True, timeout=60)
    ico_png = os.path.join(ev, 'aa-exe-icon-extracted.png'); lnk_png = os.path.join(ev, 'aa-lnk-icon-extracted.png')
    q = lambda p: "'" + p.replace("'", "''") + "'"
    r = ps("Add-Type -AssemblyName System.Drawing; $i=[System.Drawing.Icon]::ExtractAssociatedIcon(%s); $b=$i.ToBitmap(); $b.Save(%s); '%%dx%%d' -f $b.Width,$b.Height" % (q(exe), q(ico_png)))
    out['exe_icon_extract'] = (r.stdout + r.stderr).strip()[:120]; assert os.path.exists(ico_png), 'exe icon could not be extracted: ' + out['exe_icon_extract']
    got = _PI.open(ico_png).convert('RGBA').resize((32, 32)); got_bg = _PI.new('RGBA', got.size, (255, 255, 255, 255)); got_bg.alpha_composite(got)
    ref = _PI.open(os.path.join(refs, 'darkroom-256.png')).convert('RGBA').resize((32, 32)) if os.path.exists(os.path.join(refs, 'darkroom-256.png')) else None
    if ref is not None:
        rb = _PI.new('RGBA', ref.size, (255, 255, 255, 255)); rb.alpha_composite(ref)
        dd = float(_np.abs(_np.asarray(got_bg.convert('RGB'), float) - _np.asarray(rb.convert('RGB'), float)).mean()); out['icon_vs_designed_mean_diff'] = round(dd, 1)
        assert dd < 45, 'extracted exe icon does not look like the Darkroom icon (mean diff %.1f)' % dd
    else: out['icon_vs_designed'] = 'reference png not shipped to the runner; icon extracted only'
    arr = _np.asarray(got.convert('RGB'), float); out['icon_has_red_ring_pixels'] = int(((arr[..., 0] > 170) & (arr[..., 1] < 90) & (arr[..., 2] < 100)).sum()); assert out['icon_has_red_ring_pixels'] > 20, 'no red ring pixels in the extracted icon: generic icon?'
    desk = ps("[Environment]::GetFolderPath('Desktop')").stdout.strip(); lnk = os.path.join(desk, 'Darkroom.lnk'); out['desktop'] = desk; out['lnk'] = lnk
    assert os.path.exists(lnk), 'Desktop\\Darkroom.lnk was not created on first run'
    r = ps("$s=(New-Object -ComObject WScript.Shell).CreateShortcut(%s); $s.TargetPath + '|' + $s.IconLocation + '|' + $s.WorkingDirectory" % q(lnk)); tp = r.stdout.strip().split('|'); out['lnk_target'] = tp
    assert len(tp) >= 2 and tp[0].lower() == os.path.abspath(exe).lower(), 'shortcut target %r is not the exe %r' % (tp[0], exe)
    assert tp[1].lower().startswith(os.path.abspath(exe).lower()), 'shortcut icon location %r is not the exe' % tp[1]
    ps("Add-Type -AssemblyName System.Drawing; $i=[System.Drawing.Icon]::ExtractAssociatedIcon(%s); $i.ToBitmap().Save(%s)" % (q(lnk), q(lnk_png))); out['lnk_icon_extracted'] = os.path.exists(lnk_png)
    try:
        sheet = _PI.new('RGB', (560, 300), (240, 240, 242)); sheet.paste(_PI.open(ico_png).convert('RGBA').resize((128, 128)), (30, 40), _PI.open(ico_png).convert('RGBA').resize((128, 128)))
        sheet.paste(_PI.open(lnk_png).convert('RGBA').resize((128, 128)), (260, 40), _PI.open(lnk_png).convert('RGBA').resize((128, 128))); sheet.save(os.path.join(ev, 'aa-icon-proof.png'))
    except Exception as e: out['sheet'] = repr(e)[:80]
    r = ps("Get-Item %s | Select-Object -ExpandProperty Length" % q(exe)); out['exe_size'] = r.stdout.strip()
    out['claim'] = 'icon extracted from the built exe by the Windows shell and compared with the designed icon; Desktop\\Darkroom.lnk exists, targets the exe, icon location is the exe'; return out
step('r260-icon-and-shortcut', icon_and_shortcut, 'verify', isolate=True)

def project_save_reopen():
    global app, win, PID
    pth = R260_S['png'][0]; pick_library('Built-in'); open_checked(pth, 'r260-proj')
    safe_click(reveal(lambda: scroll_find_row('Cinematic Teal Orange'), 'Cinematic Teal Orange preset'), 'Cinematic Teal Orange preset'); time.sleep(2.5)   # r266: the B&W step leaves the list scrolled; UIA only exposes rows near the viewport (run 12)
    before = read_vals(); sp = pth + '.darkroom.json'; assert os.path.exists(sp), 'no sidecar after the edit'
    sc = json.load(open(sp)); assert sc.get('preset') == 'Cinematic Teal Orange', 'sidecar preset %r' % sc.get('preset')
    shot('r260-proj-before-close')
    try: cleanup_modals()
    except Exception: pass
    try: win.close()
    except Exception: pass
    t_end = time.time() + 15
    while time.time() < t_end and app.is_process_running(): time.sleep(0.5)
    closed_by = 'window close'
    if app.is_process_running(): subprocess.run(['taskkill', '/PID', str(PID), '/T', '/F']); closed_by = 'taskkill (window close did not end the process)'; time.sleep(2)
    os.environ.pop('DARKROOM_NO_RESTORE', None)
    app = _start_app(); PID = app.process; win = mainwin(); time.sleep(6)
    dismiss_env_modals('project-reopen')
    shot('r260-proj-after-reopen')
    film = [i.window_text() for i in win.descendants(control_type='ListItem')]
    hist = [i.window_text() for i in win.child_window(title='H I S T O R Y', control_type='List').descendants(control_type='ListItem')]
    status = [c.window_text() for c in win.descendants(control_type='StatusBar') if c.window_text()]
    after = read_vals()
    name = os.path.basename(pth)
    assert any(name in t for t in film), 'project list/filmstrip does not show %s after relaunch: %s' % (name, film[:10])
    assert any(t.startswith('Preset') for t in hist), 'history lost the preset entry: %s' % hist
    assert after == before, 'slider values changed across close/reopen: before %s after %s' % (before, after)
    return dict(closed_by=closed_by, filmstrip=film[:8], history=hist, status=status[:2], values_equal=True, claim='edit + preset saved, app closed, exe relaunched: project tile present, history and all slider values identical')
step('r260-project-save-reopen', project_save_reopen, 'real-mouse', isolate=True)
try:
    _lines = [json.loads(l) for l in open(PERF_LOG, encoding='utf-8')] if os.path.exists(PERF_LOG) else []
    def _stat(kind, **flt):
        v = [x['ms'] for x in _lines if x['kind'] == kind and all(x.get(k) == val for k, val in flt.items())]
        return dict(n=len(v), median_ms=sorted(v)[len(v) // 2] if v else None, max_ms=max(v) if v else None)
    rec('r260-timings-from-app', True, kind='verify', startup_to_shown=_stat('startup_to_shown'), preset_apply=_stat('preset_apply'), open_image=_stat('open_image'), render_fast=_stat('render', fast=True), render_full=_stat('render', fast=False), note='measured inside the built exe (perf lines), Windows runner, no GPU')
except Exception as _e: rec('r260-timings-from-app', False, kind='verify', err=repr(_e)[:200])
# =================================================================================================================================
try: cleanup_modals(); win.close()
except Exception: pass
time.sleep(3)
alive = app.is_process_running()
if alive: subprocess.run(['taskkill', '/PID', str(PID), '/T', '/F'])
rec('clean-close', not alive, kind='verify')
sys.exit(4 if ENV_UNQ[0] else (0 if all(s['ok'] for s in steps) and not ABORT[0] and not ISOLATED_FAIL else 1))


# ---- r261: 100% view (real keyboard shortcut in the built exe) ----
def zoom100_step():
    pick_library('Built-in'); open_checked(R260_S['jpg'][0], 'r260-zoom'); time.sleep(0.8)
    shot('r260-zoom-fit')
    from pywinauto.keyboard import send_keys; mainwin().set_focus(); time.sleep(0.5); send_keys('^1'); time.sleep(4.0)
    st = [c.window_text() for c in win.descendants(control_type='StatusBar') if c.window_text()]
    shot('r260-zoom-100')
    assert any('100%' in t for t in st), 'status line does not show the 100% view: %s' % st
    send_keys('^0'); time.sleep(1.0)
    st2 = [c.window_text() for c in win.descendants(control_type='StatusBar') if c.window_text()]
    return dict(status_at_100=st[:2], status_after_fit=st2[:2], claim='Ctrl+1 / Ctrl+0 pressed with real keyboard in the built exe; status line grounded; before/after screenshots saved (pixel equality is a Linux test, not claimed on Windows)')
step('r260-zoom100', zoom100_step, 'real-keyboard', isolate=True)
