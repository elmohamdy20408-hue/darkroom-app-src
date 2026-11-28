"""One-click "Fix clipping": measures blown highlights and crushed shadows on the rendered preview (the same thresholds as the clipping overlay),
then moves the Highlights / Whites / Exposure and Shadows / Blacks sliders step by step until the overlay is (nearly) clear or the sliders reach safe limits.
Non-destructive: it only returns slider values; the caller applies them as one undo step and one history entry."""
from __future__ import annotations
import numpy as np
from PIL import Image
from . import lrrender, wbpick

TARGET = 0.002          # stop when <= 0.2% of pixels are blown / crushed
MAX_SIDE = 640
# order of the moves: (key, step, limit). Exposure is last and capped so the look is not changed much.
HI_STEPS = [("Highlights2012", -20.0, -100.0), ("Whites2012", -20.0, -100.0), ("Exposure2012", -0.1, -0.6)]
LO_STEPS = [("Shadows2012", 20.0, 100.0), ("Blacks2012", 15.0, 60.0), ("Exposure2012", 0.1, 0.4)]


def measure(img: Image.Image) -> tuple[float, float]:
    a = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    _o, blown, crushed = wbpick.clipping_overlay(a)
    return blown, crushed


def _small(img: Image.Image) -> Image.Image:
    img = img.convert("RGB")
    if max(img.size) > MAX_SIDE:
        img = img.copy(); img.thumbnail((MAX_SIDE, MAX_SIDE), Image.BILINEAR)
    return img


def solve(image: Image.Image, settings: dict, max_rounds: int = 40) -> dict:
    """settings = the photo's current global settings. Returns {"changes": {key: value}, "before": (blown, crushed), "after": (blown, crushed), "limited": [...]}.
    'changes' holds ONLY the keys that moved (absolute new values). Source pixels that are already pure white or black in the file cannot be recovered
    and are reported through 'after'."""
    src = _small(image)
    cur = dict(settings or {})
    start = dict(cur)
    b0, c0 = measure(lrrender.render(src, cur))
    blown, crushed = b0, c0
    limited = []
    state = {"hi": 0, "lo": 0}
    for _ in range(max_rounds):
        moved = False
        for side, steps, frac in (("hi", HI_STEPS, blown), ("lo", LO_STEPS, crushed)):
            if frac <= TARGET:
                continue
            i = state[side]
            while i < len(steps):
                key, step, limit = steps[i]
                v = float(cur.get(key, 0.0))
                nv = v + step
                if (step < 0 and nv < limit) or (step > 0 and nv > limit):
                    nv = limit
                if abs(nv - v) < 1e-9:
                    i += 1; continue
                trial = dict(cur); trial[key] = round(nv, 3)
                nb, nc = measure(lrrender.render(src, trial))
                # accept the move only if it helps its own side and does not push the other side over the target
                other_bad = (nc > max(TARGET, c0 + 0.002)) if side == "hi" else (nb > max(TARGET, b0 + 0.002))
                own_better = (nb < blown - 1e-5) if side == "hi" else (nc < crushed - 1e-5)
                if own_better and not other_bad:
                    cur = trial; blown, crushed = nb, nc; moved = True
                    break
                i += 1   # this slider no longer helps, go to the next one
            state[side] = i
            if i >= len(steps) and (blown if side == "hi" else crushed) > TARGET:
                limited.append(side)
        if not moved:
            break
    changes = {k: v for k, v in cur.items() if start.get(k) != v}
    return {"changes": changes, "before": (b0, c0), "after": (blown, crushed), "limited": sorted(set(limited))}


def fix_paths(paths, loader, label_text: str = "Fix clipping") -> dict:
    """Batch: solve each photo on its own saved edits and write its sidecar (like paste_to). loader(path) -> PIL image.
    Returns {"done": [(path, result)], "skipped": [(path, reason)]}."""
    from . import persist
    done, skipped = [], []
    for p in paths:
        try:
            status, st = persist.probe(p)
            if status in ("corrupt", "newer"):
                skipped.append((p, status + " sidecar")); continue
            st = st or {}
            base = dict(st.get("base_settings") or {})
            res = solve(loader(p), base)
            if not res["changes"]:
                done.append((p, res)); continue
            hist = [(h.get("label", "Edit"), dict(h.get("base") or {}), dict(h.get("crop") or {})) for h in (st.get("history") or [])]
            keys = [(h.get("key"), tuple(h.get("args") or ())) for h in (st.get("history") or [])]
            crop = dict(st.get("crop_settings") or {})
            new_base = dict(base); new_base.update(res["changes"])
            hist.append((label_text, dict(new_base), dict(crop))); keys.append(("hist_fix_clip", ()))
            size = tuple(st.get("photo", {}).get("size") or ()) or None
            persist.save(p, new_base, crop, hist, None, size, history_keys=keys, local=st.get("local") or {})
            done.append((p, res))
        except Exception as e:
            skipped.append((p, "%s: %s" % (e.__class__.__name__, str(e)[:80])))
    return {"done": done, "skipped": skipped}
