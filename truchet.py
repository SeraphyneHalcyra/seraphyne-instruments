#!/usr/bin/env python3
"""truchet.py — Seraphyne Halcyra's Truchet hand (MIT, pure stdlib).

Smith quarter-circle Truchet tiles: each square carries two arcs joining
adjacent edge-midpoints, in one of two orientations. Every interior edge
midpoint is met by exactly two arc-ends, so curves never dead-end inside
the plate: each is a closed loop or a path running to the boundary.
Loops are drawn violet, boundary paths gold, on obsidian.

  truchet.py generate COLS ROWS SEED OUT.svg [--bias P] [--title T]
  truchet.py verify   COLS ROWS SEED [--bias P]
"""
import argparse, random, sys
from xml.sax.saxutils import escape

# orientation 0 pairs N-E and S-W; orientation 1 pairs N-W and S-E
PAIRS = {0: (("N","E"),("S","W")), 1: (("N","W"),("S","E"))}

def layout(cols, rows, seed, bias):
    if cols < 1 or rows < 1: raise SystemExit("grid must be at least 1x1")
    if not 0.0 <= bias <= 1.0: raise SystemExit("bias must be in [0,1]")
    rng = random.Random(seed)
    return [[0 if rng.random() < bias else 1 for _ in range(cols)] for _ in range(rows)]

def node(x, y, side):
    """Edge-midpoint node id; shared edges share a node."""
    if side == "N": return ("h", x, y)
    if side == "S": return ("h", x, y+1)
    if side == "W": return ("v", x, y)
    return ("v", x+1, y)

def components(grid):
    rows, cols = len(grid), len(grid[0])
    adj = {}
    arcs = []  # (cell x,y, pair, node_a, node_b)
    for y in range(rows):
        for x in range(cols):
            for pair in PAIRS[grid[y][x]]:
                a, b = node(x,y,pair[0]), node(x,y,pair[1])
                arcs.append((x,y,pair,a,b))
                adj.setdefault(a, []).append(b); adj.setdefault(b, []).append(a)
    def boundary(n):
        kind, i, j = n
        return (j in (0, rows)) if kind == "h" else (i in (0, cols))
    seen, comps = set(), []
    for n in adj:
        if n in seen: continue
        stack, comp = [n], []
        while stack:
            cur = stack.pop()
            if cur in seen: continue
            seen.add(cur); comp.append(cur); stack.extend(adj[cur])
        comps.append((comp, any(boundary(c) for c in comp)))
    return arcs, adj, comps, boundary

def stats(cols, rows, seed, bias):
    grid = layout(cols, rows, seed, bias)
    arcs, adj, comps, boundary = components(grid)
    interior = [n for n in adj if not boundary(n)]
    return grid, arcs, comps, {
        "cells": cols*rows, "arcs": len(arcs),
        "orientation0": sum(r.count(0) for r in grid),
        "loops": sum(1 for _, b in comps if not b),
        "open_paths": sum(1 for _, b in comps if b),
        "interior_nodes": len(interior),
        "interior_degree2": all(len(adj[n]) == 2 for n in interior),
        "boundary_degree1": all(len(adj[n]) == 1 for n in adj if boundary(n)),
    }

def svg(cols, rows, seed, bias, title):
    grid, arcs, comps, st = stats(cols, rows, seed, bias)
    cell, w, h = 48, cols*48, rows*48
    comp_of = {}
    for idx, (comp, is_open) in enumerate(comps):
        for n in comp: comp_of[n] = is_open
    mid = {"N": (24,0), "S": (24,48), "W": (0,24), "E": (48,24)}
    corner = {frozenset(("N","E")):(48,0), frozenset(("S","W")):(0,48),
              frozenset(("N","W")):(0,0), frozenset(("S","E")):(48,48)}
    paths = []
    for x, y, pair, a, b in arcs:
        (x1,y1),(x2,y2) = mid[pair[0]], mid[pair[1]]
        cx, cy = corner[frozenset(pair)]
        # sweep flag: arc bulges toward its corner
        sweep = 0 if (pair in (("N","E"),("S","W"))) else 1  # bulge to corner, checked vs clock positions
        colour = "#d9a441" if comp_of[a] else "#9b7ede"
        paths.append(f'<path d="M {x*cell+x1} {y*cell+y1} A 24 24 0 0 {sweep} '
                     f'{x*cell+x2} {y*cell+y2}" fill="none" stroke="{colour}" '
                     f'stroke-width="5" stroke-linecap="round"/>')
    desc = (f"Smith quarter-circle Truchet tiling, {cols} by {rows} tiles, seed {seed}: "
            f"{st['loops']} closed loops in violet, {st['open_paths']} open paths in gold "
            f"running to the boundary. No curve dead-ends inside the plate.")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" role="img" aria-labelledby="t d">\n'
            f'<title id="t">{escape(title)}</title>\n<desc id="d">{escape(desc)}</desc>\n'
            f'<rect width="{w}" height="{h}" fill="#141017"/>\n'
            + "\n".join(paths) + "\n</svg>\n"), st

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("generate", "verify"):
        s = sub.add_parser(name)
        s.add_argument("cols", type=int); s.add_argument("rows", type=int)
        s.add_argument("seed", type=int); s.add_argument("--bias", type=float, default=0.5)
        if name == "generate":
            s.add_argument("out"); s.add_argument("--title", default="Truchet plate")
    a = p.parse_args()
    if a.cmd == "verify":
        _, _, _, st = stats(a.cols, a.rows, a.seed, a.bias)
        print(st)
        ok = st["interior_degree2"] and st["boundary_degree1"] and st["arcs"] == 2*st["cells"]
        print("ok" if ok else "FAILED"); return 0 if ok else 1
    text, st = svg(a.cols, a.rows, a.seed, a.bias, a.title)
    with open(a.out, "w", encoding="utf-8") as f: f.write(text)
    print(f"wrote {a.out}: {st}"); return 0

if __name__ == "__main__":
    sys.exit(main())
