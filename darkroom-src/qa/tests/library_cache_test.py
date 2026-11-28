"""qa/tests/library_cache_test.py - ratings cache + bulk writes (r274). Pure Python, no GUI. Linux/Mac VM/Windows runnable; the Windows CI result is the only Windows claim."""
import os, sys, json, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
_home = tempfile.mkdtemp(); os.environ["HOME"] = _home; os.environ["APPDATA"] = _home; os.environ["XDG_DATA_HOME"] = _home
from darkroom import library
P = [os.path.join(_home, "p%d.jpg" % i) for i in range(400)]
fails = []
def check(n, c, d=""):
    print(("PASS " if c else "FAIL ") + n + ((" - " + d) if d else ""), flush=True)
    if not c: fails.append(n)
# bulk rating = one write
n_writes = [0]; _w = library._write
def counting(d): n_writes[0] += 1; _w(d)
library._write = counting
library.set_ratings(P, 3); check("set_ratings on 400 photos does exactly one write", n_writes[0] == 1, str(n_writes[0]))
check("all 400 rated 3", all(library.get(p) == (3, "") for p in P))
library.set_flags(P[:10], "pick"); check("set_flags: one more write", n_writes[0] == 2)
check("flag applied and rating kept", library.get(P[0]) == (3, "pick") and library.get(P[11]) == (3, ""))
library.set_ratings(P, 0); library.set_flags(P, "")
check("clearing removes entries (file does not grow)", json.loads(open(library._file(), encoding="utf-8").read())["items"] == {})
library._write = _w
# cache: one parse per filter pass
parses = [0]; _lj = json.loads
def cj(*a, **k): parses[0] += 1; return _lj(*a, **k)
library.json.loads = cj
library.set_ratings(P, 4)
parses[0] = 0; library._cache["sig"] = None
r = [library.passes(p, "r3") for p in P]; check("filter over 400 photos parses the file once", parses[0] == 1, str(parses[0]))
check("filter result right", all(r))
library.json.loads = _lj
# external change is seen (mtime/size changes)
time.sleep(0.02)
d = json.loads(open(library._file(), encoding="utf-8").read()); d["items"][os.path.abspath(P[5])]["rating"] = 1
open(library._file(), "w", encoding="utf-8").write(json.dumps(d, indent=1))
check("an external edit of ratings.json is picked up", library.get(P[5])[0] == 1)
# caller cannot corrupt the cache by mutating what _edit returns
e = library._edit(); e["items"].clear()
check("editing a copy does not change the cache", library.get(P[6])[0] == 4)
# missing/corrupt file
os.remove(library._file()); check("missing file reads as empty", library.get(P[0]) == (0, ""))
open(library._file(), "w").write("{not json"); library._cache["sig"] = None
check("corrupt file reads as empty and set still works", library.get(P[0]) == (0, "")); library.set_ratings([P[0]], 2); check("recovers after a write", library.get(P[0]) == (2, ""))
# timing at 5000
Q = [os.path.join(_home, "q%d.jpg" % i) for i in range(5000)]
library.set_ratings(Q, 3)
t = time.time(); [library.passes(p, "r3") for p in Q]; dt_plain = time.time() - t
t = time.time()
with library.snapshot():
    res = [library.passes(p, "r3") for p in Q]
dt = time.time() - t
check("5000-photo filter inside snapshot() under 1 s (plain per-call pass took %.2f s here: a file stat per photo, 9 s on the Windows runner)" % dt_plain, dt < 1.0 and all(res), "%.3f s" % dt)
with library.snapshot():
    check("snapshot sees a write made inside it", (library.set_ratings([Q[0]], 1), library.get(Q[0])[0])[1] == 1)
t = time.time(); library.set_ratings(Q, 5); dt = time.time() - t
check("rating 5000 photos at once under 1 s", dt < 1.0, "%.3f s" % dt)
print("library_cache_test: %s" % ("ALL PASS" if not fails else "FAILED %s" % fails)); sys.exit(1 if fails else 0)
