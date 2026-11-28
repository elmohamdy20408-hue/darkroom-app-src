"""mkdng.py - write a small synthetic Bayer (RGGB) DNG for the Windows GUI flow.

Original code (no third-party fixture, no copied sample). The scene is a
smooth colour gradient with a bright disc, so a decode is visibly non-flat.
Usage: python mkdng.py <out.dng> [width height]   (width/height must be even)
"""
import struct
import sys

import numpy as np


def build(w=640, h=480):
    assert w % 2 == 0 and h % 2 == 0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    fx, fy = xx / (w - 1), yy / (h - 1)
    # linear scene RGB in 0..1
    r = 0.15 + 0.7 * fx
    g = 0.15 + 0.7 * fy
    b = 0.85 - 0.6 * fx
    disc = ((xx - w * 0.5) ** 2 + (yy - h * 0.5) ** 2) < (min(w, h) * 0.18) ** 2
    r = np.where(disc, 0.95, r)
    g = np.where(disc, 0.9, g)
    b = np.where(disc, 0.6, b)
    mosaic = np.empty((h, w), np.float64)
    mosaic[0::2, 0::2] = r[0::2, 0::2]   # R G
    mosaic[0::2, 1::2] = g[0::2, 1::2]   # G B
    mosaic[1::2, 0::2] = g[1::2, 0::2]
    mosaic[1::2, 1::2] = b[1::2, 1::2]
    black, white = 64, 4095
    data = (black + mosaic * (white - black)).clip(0, white).astype("<u2")
    strip = data.tobytes()

    def rat(vals):
        return b"".join(struct.pack("<II", n, d) for n, d in vals)

    def srat(vals):
        return b"".join(struct.pack("<ii", n, d) for n, d in vals)

    model = b"Darkroom Synthetic\x00"
    # (tag, type, count, payload bytes); type 3 SHORT, 4 LONG, 1 BYTE, 2 ASCII, 5 RATIONAL, 10 SRATIONAL
    cm = srat([(1, 1), (0, 1), (0, 1), (0, 1), (1, 1), (0, 1), (0, 1), (0, 1), (1, 1)])
    neutral = rat([(1, 1), (1, 1), (1, 1)])
    entries = [
        (254, 4, 1, struct.pack("<I", 0)),
        (256, 4, 1, struct.pack("<I", w)),
        (257, 4, 1, struct.pack("<I", h)),
        (258, 3, 1, struct.pack("<H", 16)),
        (259, 3, 1, struct.pack("<H", 1)),
        (262, 3, 1, struct.pack("<H", 32803)),
        (273, 4, 1, None),                     # strip offset, patched below
        (277, 3, 1, struct.pack("<H", 1)),
        (278, 4, 1, struct.pack("<I", h)),
        (279, 4, 1, struct.pack("<I", len(strip))),
        (284, 3, 1, struct.pack("<H", 1)),
        (33421, 3, 2, struct.pack("<HH", 2, 2)),
        (33422, 1, 4, bytes([0, 1, 1, 2])),
        (50706, 1, 4, bytes([1, 4, 0, 0])),
        (50707, 1, 4, bytes([1, 1, 0, 0])),
        (50708, 2, len(model), model),
        (50714, 3, 1, struct.pack("<H", black)),
        (50717, 3, 1, struct.pack("<H", white)),
        (50721, 10, 9, cm),
        (50728, 5, 3, neutral),
        (50778, 3, 1, struct.pack("<H", 21)),
    ]
    n = len(entries)
    ifd_off = 8
    table_len = 2 + 12 * n + 4
    extra_off = ifd_off + table_len
    extras = b""
    rows = []
    placed = {}
    for tag, typ, cnt, payload in entries:
        if payload is None:
            rows.append([tag, typ, cnt, None])
            continue
        if len(payload) <= 4:
            rows.append([tag, typ, cnt, payload.ljust(4, b"\0")])
        else:
            off = extra_off + len(extras)
            extras += payload + (b"\0" if len(payload) % 2 else b"")
            rows.append([tag, typ, cnt, struct.pack("<I", off)])
    strip_off = extra_off + len(extras)
    for r in rows:
        if r[3] is None:
            r[3] = struct.pack("<I", strip_off)
    out = bytearray(b"II*\x00" + struct.pack("<I", ifd_off))
    out += struct.pack("<H", n)
    for tag, typ, cnt, val in sorted(rows):
        out += struct.pack("<HHI", tag, typ, cnt) + val
    out += struct.pack("<I", 0)
    out += extras + strip
    return bytes(out), (w, h)


if __name__ == "__main__":
    path = sys.argv[1]
    w, h = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (640, 480)
    blob, size = build(w, h)
    with open(path, "wb") as f:
        f.write(blob)
    print(path, len(blob), size)
