"""lookbatch.py - one coherent look for a whole set of photos (offline, measured).

Each photo is ranked with darkroom.lookpick.pick_for_photo. The set then gets a
"set look": the preset with the best summed score over all photos. A photo keeps
the set look unless its own top pick beats the set look's score on that photo by
more than MARGIN, so a wedding set stays consistent but a photo the set look
would damage still gets its own pick. Nothing is applied here; the caller reviews.

batch_pick(photos, presets, margin=0.35, progress=None, cancel=None)
    photos: [(key, PIL image)]   presets: [(name, settings)]
    -> {"set_look": name or None, "picks": [{"key","name","settings","score","own_name","own_score","kept_set_look"}],
        "coherence": share of photos on the set look (0..1), "distinct_looks": int}
"""
from __future__ import annotations
from . import lookpick

MARGIN = 0.15


def batch_pick(photos, presets, margin: float = MARGIN, progress=None, cancel=None) -> dict:
    n = len(photos)
    if n == 0 or not presets:
        return {"set_look": None, "picks": [], "coherence": 0.0, "distinct_looks": 0}
    per = []                      # per photo: {preset index: candidate}
    for i, (key, img) in enumerate(photos):
        if cancel and cancel():
            break
        ranked = lookpick.pick_for_photo(img, presets, top=len(presets))
        per.append({c["index"]: c for c in ranked})
        if progress:
            progress(i + 1, n)
    totals = {}
    for d in per:
        for idx, c in d.items():
            totals[idx] = totals.get(idx, 0.0) + c["score"]
    if not totals:
        return {"set_look": None, "picks": [], "coherence": 0.0, "distinct_looks": 0}
    # The set look must be usable on (nearly) the whole set: a look the damage guard removed on some photos
    # is only considered if it survives on at least 80% of them. Ranked by mean score over the photos it survives on.
    cnt = {}
    for d in per:
        for idx in d:
            cnt[idx] = cnt.get(idx, 0) + 1
    need = max(1, int(0.8 * len(per) + 0.999))
    pool = [k for k in totals if cnt[k] >= need] or [k for k in totals if cnt[k] == max(cnt.values())]
    set_idx = max(pool, key=lambda k: (totals[k] / cnt[k], -k))
    picks = []
    for (key, _img), d in zip(photos, per):
        if not d:
            continue
        own = max(d.values(), key=lambda c: c["score"])
        sl = d.get(set_idx)
        keep = sl is not None and own["score"] - sl["score"] <= margin
        ch = sl if keep else own
        picks.append({"key": key, "name": ch["name"], "settings": ch["settings"], "score": ch["score"],
                      "index": ch["index"], "own_name": own["name"], "own_score": own["score"], "kept_set_look": keep})
    kept = sum(1 for p in picks if p["kept_set_look"])
    return {"set_look": presets[set_idx][0], "picks": picks,
            "coherence": round(kept / max(len(picks), 1), 3),
            "distinct_looks": len({p["name"] for p in picks})}
