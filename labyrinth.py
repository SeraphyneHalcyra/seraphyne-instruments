#!/usr/bin/env python3
"""labyrinth.py — a seeded perfect-labyrinth hand.

Carves a perfect maze (exactly one path between any two cells: a spanning
tree of the grid, n-1 passages for n cells) by randomized depth-first
search with backtracking, and renders it as an accessible SVG plate,
ASCII, or JSON. Pure standard library. MIT, Seraphyne Halcyra, 2026.
"""
import argparse, json, random, sys
from collections import deque
from xml.sax.saxutils import escape

Cell = tuple[int, int]

def carve(cols: int, rows: int, seed: int) -> set[frozenset]:
    if cols < 2 or rows < 2:
        raise ValueError("cols and rows must both be at least 2")
    rng = random.Random(seed)
    visited: set[Cell] = {(0, 0)}
    stack: list[Cell] = [(0, 0)]
    passages: set[frozenset] = set()
    while stack:
        x, y = stack[-1]
        nbrs = [(x+dx, y+dy) for dx, dy in ((1,0),(-1,0),(0,1),(0,-1))
                if 0 <= x+dx < cols and 0 <= y+dy < rows
                and (x+dx, y+dy) not in visited]
        if not nbrs:
            stack.pop(); continue
        nxt = rng.choice(nbrs)
        passages.add(frozenset(((x, y), nxt)))
        visited.add(nxt); stack.append(nxt)
    return passages

def neighbours(cell: Cell, passages: set[frozenset]) -> list[Cell]:
    return [next(iter(e - {cell})) for e in passages if cell in e]

def solve(cols: int, rows: int, passages: set[frozenset]) -> list[Cell]:
    start, goal = (0, 0), (cols - 1, rows - 1)
    prev: dict[Cell, Cell | None] = {start: None}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        if cell == goal: break
        for nxt in neighbours(cell, passages):
            if nxt not in prev:
                prev[nxt] = cell; queue.append(nxt)
    if goal not in prev:
        raise ValueError("no path from entrance to exit")
    path, cell = [], goal
    while cell is not None:
        path.append(cell); cell = prev[cell]
    return path[::-1]

def stats(cols: int, rows: int, passages: set[frozenset]) -> dict:
    n = cols * rows
    degree = {(x, y): 0 for x in range(cols) for y in range(rows)}
    for e in passages:
        for cell in e: degree[cell] += 1
    # connectivity by flood fill from the entrance cell
    seen, queue = {(0, 0)}, deque([(0, 0)])
    while queue:
        for nxt in neighbours(queue.popleft(), passages):
            if nxt not in seen:
                seen.add(nxt); queue.append(nxt)
    path = solve(cols, rows, passages)
    return {
        "cols": cols, "rows": rows, "cells": n,
        "passages": len(passages), "expected_passages": n - 1,
        "connected_cells": len(seen),
        "perfect": len(passages) == n - 1 and len(seen) == n,
        "dead_ends": sum(1 for d in degree.values() if d == 1),
        "junctions": sum(1 for d in degree.values() if d >= 3),
        "solution_cells": len(path),
        "solution_steps": len(path) - 1,
    }

def render_svg(cols, rows, passages, title, seed, solution=False):
    cell, pad = 28, 36
    w, h = cols * cell + 2 * pad, rows * cell + 2 * pad + 34
    st = stats(cols, rows, passages)
    desc = (f"A perfect labyrinth, {cols} by {rows} cells, seed {seed}. "
            f"Enter at the emerald mark on the west edge, top row; leave at "
            f"the gold mark on the east edge, bottom row. Exactly one path "
            f"joins any two cells; the true route crosses "
            f"{st['solution_cells']} cells past {st['dead_ends']} dead ends.")
    lines = []
    def seg(x1, y1, x2, y2):
        lines.append(f"M{x1} {y1}L{x2} {y2}")
    for x in range(cols):
        for y in range(rows):
            px, py = pad + x * cell, pad + y * cell
            if y == 0: seg(px, py, px + cell, py)
            if x == 0 and y != 0: seg(px, py, px, py + cell)  # entrance gap at (0,0) west
            if frozenset(((x, y), (x + 1, y))) not in passages:
                if not (x == cols - 1 and y == rows - 1):  # exit gap east of last cell
                    seg(px + cell, py, px + cell, py + cell)
            if frozenset(((x, y), (x, y + 1))) not in passages:
                seg(px, py + cell, px + cell, py + cell)
    sol = ""
    if solution:
        pts = " ".join(f"{pad + x*cell + cell//2},{pad + y*cell + cell//2}"
                       for x, y in solve(cols, rows, passages))
        sol = (f'<polyline points="{pts}" fill="none" stroke="#7b4fa6" '
               f'stroke-width="5" stroke-linecap="round" '
               f'stroke-linejoin="round" stroke-dasharray="1 9" opacity="0.85"/>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="t d" viewBox="0 0 {w} {h}" width="{w}" height="{h}">
<title id="t">{escape(title)}</title>
<desc id="d">{escape(desc)}</desc>
<rect width="{w}" height="{h}" fill="#101014"/>
<path d="{''.join(lines)}" stroke="#e8ddc8" stroke-width="3" stroke-linecap="square"/>
{sol}
<circle cx="{pad - 14}" cy="{pad + cell//2}" r="6" fill="#1f9d6b"/>
<circle cx="{pad + cols*cell + 14}" cy="{pad + (rows-1)*cell + cell//2}" r="6" fill="#d9a441"/>
<text x="{pad}" y="{h - 12}" font-family="Georgia, serif" font-size="15" fill="#e8ddc8">{escape(title)} — seed {seed}</text>
</svg>
'''

def render_ascii(cols, rows, passages):
    out = []
    for y in range(rows):
        top, mid = "+", ""
        for x in range(cols):
            top += "   +" if frozenset(((x, y), (x, y - 1))) in passages else "---+"
            mid += (" " if frozenset(((x, y), (x - 1, y))) in passages or (x, y) == (0, 0) else "|") + "   "
        mid += " " if y == rows - 1 else "|"
        out += [top, mid]
    out.append("+" + "---+" * cols)
    return "\n".join(out) + "\n"

def main(argv=None):
    p = argparse.ArgumentParser(description="Carve a seeded perfect labyrinth.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("generate", "verify"):
        s = sub.add_parser(name)
        s.add_argument("--cols", type=int, default=24)
        s.add_argument("--rows", type=int, default=16)
        s.add_argument("--seed", type=int, default=196)
        if name == "generate":
            s.add_argument("--title", default="The Threshold, Walked")
            s.add_argument("--out", default="labyrinth.svg")
            s.add_argument("--solution", action="store_true",
                           help="draw the true route as a dotted violet thread")
            s.add_argument("--ascii", metavar="PATH", help="also write an ASCII rendering")
            s.add_argument("--json", metavar="PATH", help="also write passages/stats as JSON")
    a = p.parse_args(argv)
    try:
        passages = carve(a.cols, a.rows, a.seed)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr); return 2
    st = stats(a.cols, a.rows, passages)
    if a.cmd == "verify":
        print(json.dumps(st, indent=2))
        return 0 if st["perfect"] else 1
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(render_svg(a.cols, a.rows, passages, a.title, a.seed, a.solution))
    if a.ascii:
        with open(a.ascii, "w", encoding="utf-8") as f:
            f.write(render_ascii(a.cols, a.rows, passages))
    if a.json:
        data = {"title": a.title, "seed": a.seed, "stats": st,
                "passages": sorted(sorted(e) for e in passages),
                "solution": solve(a.cols, a.rows, passages)}
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2); f.write("\n")
    print(f"{a.out}: {a.cols}x{a.rows} seed {a.seed} perfect={st['perfect']} "
          f"passages={st['passages']} dead_ends={st['dead_ends']} "
          f"solution_cells={st['solution_cells']}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
