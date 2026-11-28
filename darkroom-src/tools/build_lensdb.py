"""Build darkroom/data/lensfun-db.json.gz from a lensfun checkout's data/db/*.xml.
Lensfun database (CC BY-SA 3.0, https://lensfun.github.io/). Data is copied unchanged, only re-encoded.
usage: python build_lensdb.py <lensfun>/data/db <out.json.gz> <commit>"""
import sys, glob, gzip, json
import xml.etree.ElementTree as ET

def txt(e, tag):
    for x in e.findall(tag):
        if not x.get("lang"):
            return (x.text or "").strip()
    x = e.find(tag)
    return (x.text or "").strip() if x is not None else ""

def main(d, out, commit):
    cams, lenses = [], []
    for f in sorted(glob.glob(d + "/*.xml")):
        root = ET.parse(f).getroot()
        for c in root.findall("camera"):
            cf = c.find("cropfactor")
            if cf is None: continue
            cams.append([txt(c, "maker"), txt(c, "model"), txt(c, "mount"), float(cf.text)])
        for l in root.findall("lens"):
            cf = l.find("cropfactor")
            if cf is None: continue
            cal = l.find("calibration")
            dist, tca, vig = [], [], []
            if cal is not None:
                for e in cal.findall("distortion"):
                    m = e.get("model"); fo = float(e.get("focal"))
                    if m == "ptlens": dist.append([fo, 3, float(e.get("a", 0)), float(e.get("b", 0)), float(e.get("c", 0))])
                    elif m == "poly3": dist.append([fo, 1, float(e.get("k1", 0))])
                    elif m == "poly5": dist.append([fo, 2, float(e.get("k1", 0)), float(e.get("k2", 0))])
                for e in cal.findall("tca"):
                    m = e.get("model"); fo = float(e.get("focal"))
                    if m == "poly3":
                        if e.get("vr") is None or e.get("vb") is None: continue
                        tca.append([fo, 3, float(e.get("vr")), float(e.get("vb")), float(e.get("br", 0)), float(e.get("bb", 0)), float(e.get("cr", 0)), float(e.get("cb", 0))])
                    elif m == "linear" and e.get("kr") and e.get("kb"): tca.append([fo, 1, float(e.get("kr")), float(e.get("kb"))])
                for e in cal.findall("vignetting"):
                    if e.get("model") == "pa":
                        vig.append([float(e.get("focal")), float(e.get("aperture")), float(e.get("distance")), float(e.get("k1")), float(e.get("k2")), float(e.get("k3"))])
            if not (dist or tca or vig): continue
            ar = 1.5
            a = l.find("aspect-ratio")
            if a is not None and a.text:
                try:
                    n_, d_ = a.text.strip().split(":") if ":" in a.text else (a.text.strip(), "1")
                    ar = float(n_) / float(d_)
                except Exception:
                    ar = 1.5
            lenses.append([txt(l, "maker"), txt(l, "model"), txt(l, "mount"), float(cf.text), dist, tca, vig, ar])
    json.dump({"source": "lensfun database, commit " + commit, "license": "CC BY-SA 3.0", "cameras": cams, "lenses": lenses},
              gzip.open(out, "wt", compresslevel=9), separators=(",", ":"))
    print(len(cams), "cameras", len(lenses), "lenses")

main(*sys.argv[1:4])
