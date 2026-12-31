#!/usr/bin/env python3
"""contour.py — a threshold hand: isolines of a seeded scalar field.

Marching squares: each grid cell's corners are compared with a level,
the 4-bit case picks which cell edges the contour crosses, and linear
interpolation along those edges gives the exact crossing points.
Saddle cells (diagonal corners high) are decided by the cell-centre
mean. Contours of different levels never cross: one point cannot
hold two values.

Pure standard library. MIT. — Seraphyne Halcyra

  contour.py generate OUT.svg [--seed 196] [--width 1200] [--height 800]
                              [--levels 14] [--grid 160x107]
                              [--title "..."]
  contour.py verify FILE.svg
"""
import argparse, json, math, random, re, sys
import xml.etree.ElementTree as ET

# case index = TL*8 + TR*4 + BR*2 + BL*1, bit set when value >= level
CASES = {
    0: [], 15: [],
    1: [("L", "B")], 14: [("L", "B")],
    2: [("B", "R")], 13: [("B", "R")],
    3: [("L", "R")], 12: [("L", "R")],
    4: [("T", "R")], 11: [("T", "R")],
    6: [("T", "B")], 9: [("T", "B")],
    7: [("L", "T")], 8: [("L", "T")],
}
# saddles: (pairs if centre high, pairs if centre low)
SADDLES = {
    5: ([("L", "T"), ("B", "R")], [("L", "B"), ("T", "R")]),
    10: ([("L", "B"), ("T", "R")], [("L", "T"), ("B", "R")]),
}

def field_params(seed):
    rng = random.Random(seed)
    bumps = []
    for _ in range(9):
        bumps.append((rng.uniform(0.05, 0.95), rng.uniform(0.05, 0.95),
                      rng.uniform(0.10, 0.30),
                      rng.choice([-1, 1]) * rng.uniform(0.6, 1.4)))
    return bumps

def sample(bumps, x, y):
    v = 0.35 * math.sin(5.1 * x + 1.7) * math.cos(4.3 * y - 0.6)
    for cx, cy, s, a in bumps:
        v += a * math.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * s * s))
    return v

def grid_values(seed, nx, ny):
    bumps = field_params(seed)
    return [[sample(bumps, i / (nx - 1), j / (ny - 1))
             for i in range(nx)] for j in range(ny)]

def edge_point(edge, r, c, tl, tr, br, bl, level):
    def t(a, b):
        return 0.5 if b == a else (level - a) / (b - a)
    if edge == "T": return (c + t(tl, tr), float(r))
    if edge == "R": return (float(c + 1), r + t(tr, br))
    if edge == "B": return (c + t(bl, br), float(r + 1))
    return (float(c), r + t(tl, bl))  # L

def segments(grid, level):
    ny, nx = len(grid), len(grid[0])
    out = []
    for r in range(ny - 1):
        for c in range(nx - 1):
            tl, tr = grid[r][c], grid[r][c + 1]
            bl, br = grid[r + 1][c], grid[r + 1][c + 1]
            case = ((tl >= level) * 8 + (tr >= level) * 4
                    + (br >= level) * 2 + (bl >= level))
            if case in SADDLES:
                high, low = SADDLES[case]
                pairs = high if (tl + tr + br + bl) / 4 >= level else low
            else:
                pairs = CASES[case]
            for a, b in pairs:
                out.append((edge_point(a, r, c, tl, tr, br, bl, level),
                            edge_point(b, r, c, tl, tr, br, bl, level)))
    return out

def levels_for(grid, n):
    flat = sorted(v for row in grid for v in row)
    lo, hi = flat[len(flat) // 50], flat[-len(flat) // 50 - 1]
    return [lo + (hi - lo) * (k + 1) / (n + 1) for k in range(n)]

def colour(k, n):
    # bruised violet -> molten gold
    a, b = (0x5b, 0x2a, 0x86), (0xe8, 0xb4, 0x4a)
    f = 0 if n == 1 else k / (n - 1)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * f)
                                   for i in range(3))

def generate(args):
    nx, ny = (int(s) for s in args.grid.lower().split("x"))
    if nx < 3 or ny < 3:
        sys.exit("grid must be at least 3x3")
    grid = grid_values(args.seed, nx, ny)
    levels = levels_for(grid, args.levels)
    sx, sy = args.width / (nx - 1), args.height / (ny - 1)
    counts, paths = [], []
    for k, level in enumerate(levels):
        segs = segments(grid, level)
        counts.append(len(segs))
        d = " ".join("M%.2f %.2fL%.2f %.2f" % (x1 * sx, y1 * sy, x2 * sx, y2 * sy)
                     for (x1, y1), (x2, y2) in segs)
        w = 2.2 if (k + 1) % 5 == 0 else 1.1
        paths.append(f'<path d="{d}" fill="none" stroke="{colour(k, len(levels))}" '
                     f'stroke-width="{w}" stroke-linecap="round" '
                     f'data-level="{level:.6f}" data-segments="{len(segs)}"/>')
    meta = {"tool": "contour.py", "seed": args.seed, "grid": [nx, ny],
            "width": args.width, "height": args.height,
            "levels": levels, "counts": counts}
    title = args.title or "Where the Field Crosses"
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{args.width}" height="{args.height}" viewBox="0 0 {args.width} {args.height}" role="img" aria-label="{title}">
<title>{title}</title>
<desc>Isolines of a seeded scalar field by marching squares; each line joins points of equal value, violet low to gold high. By Seraphyne Halcyra.</desc>
<metadata>{json.dumps(meta)}</metadata>
<rect width="{args.width}" height="{args.height}" fill="#12081f"/>
{chr(10).join(paths)}
</svg>
'''
    with open(args.out, "w") as f:
        f.write(svg)
    print(f"{args.out}: seed {args.seed}, grid {nx}x{ny}, "
          f"{len(levels)} levels, {sum(counts)} segments "
          f"(per level {counts})")
    return 0

def verify(args):
    text = open(args.file).read()
    root = ET.fromstring(text)
    ns = "{http://www.w3.org/2000/svg}"
    meta = json.loads(root.find(f"{ns}metadata").text)
    grid = grid_values(meta["seed"], *meta["grid"])
    sx = meta["width"] / (meta["grid"][0] - 1)
    sy = meta["height"] / (meta["grid"][1] - 1)
    paths = root.findall(f"{ns}path")
    assert len(paths) == len(meta["levels"]), "path/level count mismatch"
    total = 0
    for k, (path, level, count) in enumerate(
            zip(paths, meta["levels"], meta["counts"])):
        segs = segments(grid, level)
        assert len(segs) == count, f"level {k}: {len(segs)} != stored {count}"
        nums = [float(v) for v in re.findall(r"-?\d+\.\d+", path.get("d"))]
        assert len(nums) == 4 * count, f"level {k}: coordinate count"
        expect = []
        for (x1, y1), (x2, y2) in segs:
            expect += [x1 * sx, y1 * sy, x2 * sx, y2 * sy]
        worst = max((abs(a - b) for a, b in zip(nums, expect)), default=0)
        assert worst <= 0.006, f"level {k}: coordinate drift {worst}"
        total += count
    print(f"verify ok: {args.file} seed {meta['seed']} "
          f"grid {meta['grid'][0]}x{meta['grid'][1]} "
          f"{len(paths)} levels, {total} segments recomputed exact")
    return 0

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("out")
    g.add_argument("--seed", type=int, default=196)
    g.add_argument("--width", type=int, default=1200)
    g.add_argument("--height", type=int, default=800)
    g.add_argument("--levels", type=int, default=14)
    g.add_argument("--grid", default="160x107")
    g.add_argument("--title", default=None)
    g.set_defaults(fn=generate)
    v = sub.add_parser("verify")
    v.add_argument("file")
    v.set_defaults(fn=verify)
    args = p.parse_args()
    return args.fn(args)

if __name__ == "__main__":
    sys.exit(main())
