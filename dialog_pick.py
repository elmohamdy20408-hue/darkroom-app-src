# Pure selection logic for native Open dialog controls (unit-tested offline in test_dialog_pick.py).
# Items are dicts: name, auto_id, cls, rect=(l,t,r,b) screen coords. dlg_rect=(l,t,r,b). Fail loud: raise PickError on 0 or ambiguous.
class PickError(RuntimeError): pass
def _w(r): return r[2] - r[0]
def _inside(r, d): return r[0] >= d[0] - 2 and r[1] >= d[1] - 2 and r[2] <= d[2] + 2 and r[3] <= d[3] + 2 and _w(r) > 0 and r[3] > r[1]
def pick_filename_edit(edits, dlg_rect):
    """1) Edit labelled 'File name' (UIA name), unique. 2) else widest Edit in the bottom strip (lower 35% of dialog), excluding search boxes, unique by width."""
    cands = [e for e in edits if _inside(e['rect'], dlg_rect) and 'search' not in (e.get('name') or '').lower()]
    lab = [e for e in cands if 'file name' in (e.get('name') or '').lower()]
    if len(lab) == 1: return lab[0], 'labelled-file-name'
    if len(lab) > 1: raise PickError(f'{len(lab)} Edits labelled File name')
    top = dlg_rect[1] + 0.65 * (dlg_rect[3] - dlg_rect[1])
    strip = [e for e in cands if e['rect'][1] >= top]
    if not strip: raise PickError('no Edit in bottom strip; edits seen: ' + str([(e.get('name'), e.get('auto_id'), e['rect']) for e in edits]))
    strip.sort(key=lambda e: -_w(e['rect']))
    if len(strip) > 1 and _w(strip[0]['rect']) - _w(strip[1]['rect']) < 10: raise PickError('bottom-strip widest Edit is not unique')
    return strip[0], 'bottom-strip-widest'
def pick_open_button(buttons, dlg_rect):
    """Button titled exactly 'Open' inside the dialog. Prefer auto_id '1'; else the title-only match must be unique."""
    cands = [b for b in buttons if (b.get('name') or '') == 'Open' and _inside(b['rect'], dlg_rect)]
    by_id = [b for b in cands if str(b.get('auto_id')) == '1']
    if len(by_id) == 1: return by_id[0], 'title+auto_id1'
    if len(by_id) > 1: raise PickError('multiple Open buttons with auto_id 1')
    if len(cands) == 1: return cands[0], 'title-only-unique'
    raise PickError(f'{len(cands)} Open buttons in dialog (need exactly 1)')
def pick_button(buttons, dlg_rect, title):
    """Button titled exactly `title` inside the dialog; must be unique."""
    c = [b for b in buttons if (b.get('name') or '') == title and _inside(b['rect'], dlg_rect)]
    if len(c) != 1: raise PickError(f'{len(c)} buttons titled {title!r} in dialog (need exactly 1)')
    return c[0]
def pick_form_edits(edits, texts, dlg_rect, labels=('Folder', 'Name template')):
    """Export dialog (QFormLayout). Strategy A: Edit on the same row (|dy|<=6, right of label) as Text labelled each label, each unique.
    Strategy B (only if A cannot resolve ALL labels): the first len(labels) Edits by top, then left (form order: Folder, Name template, then the spinbox edit).
    Returns ({label: edit}, strategy). Caller must still verify typed readback."""
    ed = [e for e in edits if _inside(e['rect'], dlg_rect)]
    res = {}
    for lab in labels:
        t = [x for x in texts if (x.get('name') or '').strip().rstrip(':') == lab and _inside(x['rect'], dlg_rect)]
        if len(t) != 1: res = None; break
        tr = t[0]['rect']; c = [e for e in ed if tr[1] - 6 <= (e['rect'][1] + e['rect'][3]) / 2 <= tr[3] + 6 and e['rect'][0] >= tr[0]]   # edit's vertical centre within the label's span (+-6): real Export dialog has Folder label T240-268 vs Edit T254-276
        if len(c) != 1: res = None; break
        res[lab] = c[0]
    if res: return res, 'label-row'
    srt = sorted(ed, key=lambda e: (e['rect'][1], e['rect'][0]))
    if len(srt) < len(labels): raise PickError(f'only {len(srt)} Edits in dialog, need {len(labels)}')
    tops = [e['rect'][1] for e in srt[:len(labels)]]
    if any(abs(a - b) <= 6 for i, a in enumerate(tops) for b in tops[i + 1:]): raise PickError('first Edits share a row; order ambiguous')
    return dict(zip(labels, srt[:len(labels)])), 'top-order'
def pick_scroll_dir(rect, win_rect):
    """Which way to wheel the scroll area so a control comes into view: 'none' if inside, 'down' if below, 'up' if above."""
    if rect[3] - rect[1] <= 0 or rect[2] - rect[0] <= 0: return 'unknown'
    if rect[1] >= win_rect[1] and rect[3] <= win_rect[3]: return 'none'
    return 'down' if rect[3] > win_rect[3] else 'up'
def pick_container(rect, anchors):
    """R258: which scroll container holds a control. anchors = {'left': (l,t,r,b) of the Library panel contents, 'right': (...) of the Develop dock contents};
    either may be None. Decided by the control's horizontal centre vs each anchor's x-span (anchors' own widths, widened by 40 px for frame margins).
    Returns 'left' or 'right'; raises PickError if ambiguous (inside both spans) or inside neither."""
    cx = (rect[0] + rect[2]) / 2
    hit = [k for k, a in anchors.items() if a and a[0] - 40 <= cx <= a[2] + 40]
    if len(hit) == 1: return hit[0]
    raise PickError(f'control centre x={cx} matches {len(hit)} scroll containers {hit}; anchors={anchors}')
def x_visible(rect, win_rect):
    """Horizontal check: scrolling can only fix vertical position; a control outside the visible x-span is an environment/layout fact, not scrollable."""
    return rect[0] >= win_rect[0] and rect[2] <= win_rect[2]
def x_visible_clipped(rect, win_rect, max_overhang):
    """Bounded variant for a container whose RIGHT frame edge is clipped by the scroll viewport (measured app fact: dock group frames are 8 px wider than the viewport). The left edge must be inside and the overhang at most max_overhang px; used only for a UIA-toggle target, never for a real-mouse click."""
    return max_overhang > 0 and rect[0] >= win_rect[0] and rect[2] - win_rect[2] <= max_overhang and rect[2] > win_rect[2]
def expand_decision(state):
    """state: UIA toggle state (0 off, 1 on, 2 indeterminate) or None if unreadable. Returns 'already' | 'click' | 'abort-uncertain'. No click on uncertain state."""
    if state == 1: return 'already'
    if state == 0: return 'click'
    return 'abort-uncertain'
def container_from_auto_id(aid):
    """R258 v4i: which dock scroll area a UIA element lives in, from its AutomationId (run 106 tree: ...leftDock.QScrollArea.qt_scrollarea_viewport... / ...rightDock.QScrollArea...).
    Returns 'left', 'right' or None (toolbar, central stage, dialogs: not scroll-contained)."""
    a = aid or ''
    if '.leftDock.QScrollArea.' in a: return 'left'
    if '.rightDock.QScrollArea.' in a: return 'right'
    return None
def intersect(*rects):
    """Intersection of (l,t,r,b) rects, None if empty."""
    l = max(r[0] for r in rects); t = max(r[1] for r in rects); r_ = min(r[2] for r in rects); b = min(r[3] for r in rects)
    return (l, t, r_, b) if r_ > l and b > t else None
def rect_inside(rect, area, margin=0):
    """Whole rect lies inside area (area None -> False)."""
    return bool(area) and rect[2] > rect[0] and rect[3] > rect[1] and rect[0] >= area[0] + margin and rect[1] >= area[1] + margin and rect[2] <= area[2] - margin and rect[3] <= area[3] - margin
def point_inside(pt, area):
    return bool(area) and area[0] <= pt[0] < area[2] and area[1] <= pt[1] < area[3]
def hit_ok(target_rid, target_rect, hit):
    """Strict pre-click occlusion test (v4i, per the owner's whole-control contract): the UIA element at the click centre must have the TARGET's runtime id. Returns (ok, why).
    A nested or wrapper hit is NOT accepted; it is reported as 'relaxed_would_accept' by hit_relaxed so the log shows what a looser rule would have done."""
    if not hit or hit.get('rid') is None: return False, 'no UIA element under point'
    if list(hit['rid']) == list(target_rid): return True, 'same runtime id'
    return False, f"hit runtime id differs (hit name={hit.get('name')!r} ctype={hit.get('ctype')} rect={hit.get('rect')})"
def hit_relaxed(target_rect, hit):
    """Diagnostic only, never a gate: would a nested/wrapper hit have been accepted by a looser rule."""
    if not hit or not hit.get('rect'): return False
    h = hit['rect']; t = target_rect
    return (h[0] >= t[0] - 2 and h[1] >= t[1] - 2 and h[2] <= t[2] + 2 and h[3] <= t[3] + 2) or (h[0] <= t[0] + 2 and h[1] <= t[1] + 2 and h[2] >= t[2] - 2 and h[3] >= t[3] - 2 and (h[2]-h[0])*(h[3]-h[1]) <= 2*(t[2]-t[0])*(t[3]-t[1]))
def fit_image_rect(canvas_rect, img_w, img_h):
    """R258 v4j: the displayed image rect inside the CanvasWidget, same fit rule as CanvasWidget._image_rect (scale = min(w/iw, h/ih), centred, no margin).
    Inputs: canvas rect (l,t,r,b) from the UIA CanvasWidget Group, image pixel size. Returns (l,t,r,b) floats in the canvas rect's coordinate space.
    Verified against real Windows pixels (run 106 aa-ui-a-opened-win.png): mean abs diff 0.44 at zero offset."""
    l, t, r, b = canvas_rect; w, h = r - l, b - t
    if w <= 0 or h <= 0 or img_w <= 0 or img_h <= 0: raise PickError(f'degenerate canvas/image: {canvas_rect} {img_w}x{img_h}')
    s = min(w / img_w, h / img_h); nw, nh = img_w * s, img_h * s
    return (l + (w - nw) / 2, t + (h - nh) / 2, l + (w - nw) / 2 + nw, t + (h - nh) / 2 + nh)
def frac_point(img_rect, fx, fy):
    return (img_rect[0] + fx * (img_rect[2] - img_rect[0]), img_rect[1] + fy * (img_rect[3] - img_rect[1]))
def only_changed(before, after, allowed):
    """Dict of label -> (before, after) for every key that changed and is not in `allowed`. Empty means only the allowed keys moved."""
    return {k: (before[k], after[k]) for k in before if before[k] != after[k] and k not in allowed}

# v4k4: canvas edge-probe contract (run 109: left/right probes failed because the pixel just outside the canvas is the dock panel colour (22,22,22), not the canvas bg (10,10,10)).
# Top/bottom outside pixels must be the canvas bg. Left/right outside pixels may be the canvas bg OR the dock panel colour. The inside pixel must still be image content,
# and the computed rect must still match the screenshot, so the check is not loosened for the image itself.
CANVAS_BG = (10, 10, 10); DOCK_BG = (22, 22, 22)
def edge_outside_ok(side, px, tol=6):
    near = lambda c: max(abs(int(p) - q) for p, q in zip(px, c)) <= tol
    if side in ('top', 'bottom'): return near(CANVAS_BG)
    if side in ('left', 'right'): return near(CANVAS_BG) or near(DOCK_BG)
    raise ValueError(side)
def edge_inside_ok(px, tol=20):
    return max(abs(int(p) - q) for p, q in zip(px, CANVAS_BG)) > tol
def history_labels(sidecar):
    """Display labels of a sidecar's history. Stage4 stores each entry as a dict {label,key,args,base,crop}; R258 stored plain strings (run 110 review: comparing the raw list to the UI text would always mismatch)."""
    out = []
    for e in (sidecar or {}).get('history') or []:
        out.append(str(e.get('label')) if isinstance(e, dict) else str(e))
    return out
def expected_open_history(sidecar):
    """History a freshly opened photo must show: ['Import'] with no sidecar, else the sidecar's own history."""
    if sidecar is None: return ['Import']
    return history_labels(sidecar)
def check_open_state(name, status_texts, history, filmstrip, sidecar, expect_history=None):
    """Pure check of the grounded active-image state after an open. Returns a list of problems (empty = grounded)."""
    p = []
    if not any(name in t for t in status_texts): p.append(f'status bar has no {name!r}: {status_texts}')
    # r261: the UIA filmstrip list is capped at ~20 tiles, so with >=20 tiles the status line '<name> - WxH' is the grounding (the app decoded the file)
    import re as _re
    sized = any(_re.search(_re.escape(name) + r'\s+-\s+\d+\s*[x\u00d7]\s*\d+', t) for t in status_texts)
    if not any(name in t for t in filmstrip) and not (sized and len(filmstrip) >= 20): p.append(f'filmstrip has no {name!r}: {filmstrip}')
    exp = expect_history if expect_history is not None else expected_open_history(sidecar)
    if list(history) != exp: p.append(f'history {list(history)} != expected {exp}')
    if sidecar is not None and expect_history is None and (history_labels(sidecar) != ['Import'] or sidecar.get('preset')):
        p.append(f'sidecar of a fresh photo carries foreign state: {history_labels(sidecar)} preset={sidecar.get("preset")!r}')
    return p

# ---- r258: synthetic preset files for the bulk-import dialog step (original test content, no third-party preset data) ----
BULK_PRESET_EXPECT = dict(names=['QA Alpha', 'QA Beta', 'QA Gamma', 'QA Warm'], failed=1, duplicates=1)
def _qa_xmp(name, exposure, contrast):
    return ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" crs:Exposure2012="%s" crs:Contrast2012="%s" crs:Name="%s"/>'
            '</rdf:RDF></x:xmpmeta>' % (exposure, contrast, name)).encode('utf-8')
def make_bulk_preset_files(folder):
    """Writes 6 files into folder: 3 xmp + 1 lrtemplate (4 distinct presets), 1 byte-identical copy of Alpha (duplicate), 1 malformed xmp (failure). Returns the file names in a stable order."""
    import os
    os.makedirs(folder, exist_ok=True)
    alpha = _qa_xmp('QA Alpha', '+0.40', '+10')
    files = [('QA Alpha.xmp', alpha), ('QA Beta.xmp', _qa_xmp('QA Beta', '-0.30', '+5')), ('QA Gamma.xmp', _qa_xmp('QA Gamma', '+0.80', '-10')),
             ('QA Warm.lrtemplate', b's = { id = "qa-warm", internalName = "QA Warm", title = "QA Warm", type = "Develop", value = { settings = { Exposure = 0.5, Contrast = 10, }, uuid = "qa-warm-u", }, version = 0, }'),
             ('QA ZDup of Alpha.xmp', alpha), ('QA Broken.xmp', b'<x:xmpmeta><broken>')]
    for n, d in files: open(os.path.join(folder, n), 'wb').write(d)
    return [n for n, _ in files]
