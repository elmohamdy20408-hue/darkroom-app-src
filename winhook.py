"""R258 v4k3 diagnostic: low-level mouse hook logger for the HARNESS process.
The hook callback only does a non-blocking put on a bounded queue (no file I/O, no JSON, no locks that can block). A writer thread drains the queue to JSONL. Drops are COUNTED, never silent:
stats() reports captured/dropped/written/write_errors and the caller must treat dropped>0 or write_errors>0 as an invalid capture.
Claim limits: it records what was injected (type, injected flag, OS time, position). It does not show whether Windows made WM_LBUTTONDBLCLK or whether Qt delivered a double-click."""
import json, queue, threading, time
WH_MOUSE_LL = 14; LLMHF_INJECTED = 1
NAMES = {0x200: 'move', 0x201: 'ldown', 0x202: 'lup', 0x203: 'ldbl', 0x204: 'rdown', 0x205: 'rup', 0x20A: 'wheel'}
def decode(msg, x, y, flags, time_ms):
    return dict(msg=NAMES.get(msg, hex(msg)), x=x, y=y, injected=bool(flags & LLMHF_INJECTED), os_time_ms=time_ms)
class EventSink:
    """Bounded queue + writer thread. offer() never blocks and never does I/O. flush() waits until everything queued so far is written. close() flushes and joins."""
    def __init__(self, path, maxsize=4096, write=None):
        self.path = path; self.q = queue.Queue(maxsize=maxsize); self.captured = 0; self.dropped = 0; self.written = 0; self.write_errors = 0
        self._write = write or (lambda line: self._fh.write(line)); self._fh = None if write else open(path, 'a', buffering=1)
        self._stop = object(); self._t = threading.Thread(target=self._run, daemon=True); self._t.start()
    def offer(self, rec):
        try: self.q.put_nowait(rec); self.captured += 1
        except queue.Full: self.dropped += 1
    def _run(self):
        while True:
            rec = self.q.get()
            try:
                if rec is self._stop: return
                if isinstance(rec, threading.Event): rec.set(); continue
                try: self._write(json.dumps(rec, default=str) + '\n'); self.written += 1
                except Exception: self.write_errors += 1
            finally: self.q.task_done()
    def flush(self, timeout=5.0):
        ev = threading.Event(); end = time.time() + timeout
        while time.time() < end:
            try: self.q.put(ev, timeout=0.05); break
            except queue.Full: pass
        return ev.wait(max(0.0, end - time.time()))
    def mark(self, rec):
        """Blocking put for harness markers (called from the harness thread, never from the hook callback)."""
        self.q.put(rec); self.captured += 1
    def close(self, timeout=5.0):
        ok = self.flush(timeout); self.q.put(self._stop); self._t.join(timeout)
        if self._fh:
            try: self._fh.flush(); self._fh.close()
            except Exception: self.write_errors += 1
        return ok and not self._t.is_alive()
    def stats(self): return dict(captured=self.captured, dropped=self.dropped, written=self.written, write_errors=self.write_errors, queue_left=self.q.qsize())
class _State: sink = None; tid = None; hook = None; thread = None; cb = None
def os_settings():
    import ctypes; u = ctypes.windll.user32
    return dict(double_click_ms=u.GetDoubleClickTime(), dbl_dx=u.GetSystemMetrics(36), dbl_dy=u.GetSystemMetrics(37), swap_buttons=bool(u.GetSystemMetrics(23)))
def start(path):
    import ctypes; from ctypes import wintypes
    class MSLL(ctypes.Structure):
        _fields_ = [('pt', wintypes.POINT), ('mouseData', wintypes.DWORD), ('flags', wintypes.DWORD), ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_void_p)]
    _State.sink = EventSink(path); _State.sink.mark(dict(ev='os-settings', **os_settings()))
    CB = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    u = ctypes.windll.user32; u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]; u.CallNextHookEx.restype = ctypes.c_ssize_t
    sink = _State.sink
    def proc(n, w, l):
        if n >= 0 and w in NAMES and w != 0x200:   # moves are not logged: volume
            s = ctypes.cast(l, ctypes.POINTER(MSLL)).contents; d = decode(w, s.pt.x, s.pt.y, s.flags, s.time); d['perf'] = time.perf_counter(); sink.offer(d)
        return u.CallNextHookEx(None, n, w, l)
    _State.cb = CB(proc); ready = threading.Event()
    def run():
        _State.tid = ctypes.windll.kernel32.GetCurrentThreadId(); _State.hook = u.SetWindowsHookExW(WH_MOUSE_LL, _State.cb, None, 0); ready.set(); m = wintypes.MSG()
        try:
            while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0: pass
        finally:
            if _State.hook: u.UnhookWindowsHookEx(_State.hook)
    _State.thread = threading.Thread(target=run, daemon=True); _State.thread.start(); ready.wait(5)
    if not _State.hook: stop(); return False
    return True
def mark(rec):
    if _State.sink: _State.sink.mark(rec)
def stop():
    """Idempotent. Unhooks, flushes and closes the sink; returns the stats dict (dropped/write_errors must be zero for a valid capture)."""
    import ctypes
    try:
        if _State.tid: ctypes.windll.user32.PostThreadMessageW(_State.tid, 0x12, 0, 0)
        if _State.thread: _State.thread.join(3)
    finally:
        s = _State.sink; st = None
        if s: ok = s.close(); st = s.stats(); st['closed_clean'] = ok
        _State.sink = None; _State.tid = None; _State.hook = None; _State.thread = None
    return st
