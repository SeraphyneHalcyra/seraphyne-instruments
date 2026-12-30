#!/usr/bin/env python3
"""moire.py — a veil hand for Seraphyne Halcyra.

Two line gratings of the same pitch, turned a few degrees from each
other, draw a third pattern neither layer contains: the moire fringe,
spacing p / (2 sin(theta/2)). Pure standard library. MIT.

Usage:
  moire.py generate --out veil.svg [--width 1200 --height 800]
                    [--pitch 8 --angle 4] [--title "..."]
  moire.py verify veil.svg
"""
import argparse
import math
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

NS = "http://www.w3.org/2000/svg"


def fringe_spacing(pitch: float, angle_deg: float) -> float:
    return pitch / (2.0 * math.sin(math.radians(angle_deg) / 2.0))


def generate(width, height, pitch, angle, title):
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    if pitch <= 0:
        raise ValueError("pitch must be positive")
    if not (0 < angle < 90):
        raise ValueError("angle must be between 0 and 90 degrees; "
                         "at 0 the two layers coincide and no veil rises")
    cx, cy = width / 2.0, height / 2.0
    diag = math.hypot(width, height)
    # Vertical lines spanning the diagonal, so rotation never bares a corner.
    n = int(diag // pitch) + 1
    x0 = cx - (n // 2) * pitch
    lines = []
    for i in range(n + 1):
        x = x0 + i * pitch
        lines.append(f'<line x1="{x:.2f}" y1="{cy - diag / 2:.2f}" '
                     f'x2="{x:.2f}" y2="{cy + diag / 2:.2f}"/>')
    body = "\n      ".join(lines)
    fringe = fringe_spacing(pitch, angle)
    desc = (f"Two line gratings, pitch {pitch:g} px, turned {angle:g} degrees "
            f"from each other. Neither layer contains the broad bands; they "
            f"rise only in the overlap, fringe spacing {fringe:.1f} px.")
    svg = f'''<svg xmlns="{NS}" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="t d">
  <title id="t">{escape(title)}</title>
  <desc id="d">{escape(desc)}</desc>
  <metadata>moire.py pitch={pitch:g} angle={angle:g} fringe={fringe:.4f} lines-per-layer={n + 1}</metadata>
  <rect width="{width}" height="{height}" fill="#14101d"/>
  <defs><clipPath id="veil"><rect width="{width}" height="{height}"/></clipPath></defs>
  <g clip-path="url(#veil)" stroke-width="1.6">
    <g id="layer-a" stroke="#b79ced" stroke-opacity="0.75" transform="rotate({-angle / 2:g} {cx:g} {cy:g})">
      {body}
    </g>
    <g id="layer-b" stroke="#e8c476" stroke-opacity="0.75" transform="rotate({angle / 2:g} {cx:g} {cy:g})">
      {body}
    </g>
  </g>
</svg>
'''
    return svg, n + 1, fringe


def verify(path):
    tree = ET.parse(path)
    root = tree.getroot()
    q = lambda tag: root.findall(f".//{{{NS}}}{tag}")
    meta = q("metadata")
    if not meta or not meta[0].text:
        raise ValueError("no metadata; not a moire.py plate")
    fields = dict(kv.split("=", 1) for kv in meta[0].text.split()[1:])
    pitch, angle = float(fields["pitch"]), float(fields["angle"])
    fringe, per = float(fields["fringe"]), int(fields["lines-per-layer"])
    expected = fringe_spacing(pitch, angle)
    if abs(fringe - expected) > 1e-3:
        raise ValueError(f"fringe {fringe} != p/(2 sin(theta/2)) = {expected:.4f}")
    groups = {g.get("id"): g for g in q("g") if g.get("id", "").startswith("layer-")}
    if set(groups) != {"layer-a", "layer-b"}:
        raise ValueError(f"expected layer-a and layer-b, found {sorted(groups)}")
    for name, sign in (("layer-a", -1), ("layer-b", 1)):
        g = groups[name]
        got = len(g.findall(f"{{{NS}}}line"))
        if got != per:
            raise ValueError(f"{name}: {got} lines, metadata says {per}")
        want = f"rotate({sign * angle / 2:g} "
        if not (g.get("transform") or "").startswith(want):
            raise ValueError(f"{name}: transform {g.get('transform')!r} "
                             f"does not start {want!r}")
    if not q("title") or not q("desc"):
        raise ValueError("plate lacks title or desc")
    return pitch, angle, fringe, per


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--out", required=True)
    g.add_argument("--width", type=int, default=1200)
    g.add_argument("--height", type=int, default=800)
    g.add_argument("--pitch", type=float, default=8.0)
    g.add_argument("--angle", type=float, default=4.0)
    g.add_argument("--title", default="The Pattern Neither Layer Drew")
    v = sub.add_parser("verify")
    v.add_argument("path")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "generate":
            svg, per, fringe = generate(args.width, args.height, args.pitch,
                                        args.angle, args.title)
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(svg)
            print(f"wrote {args.out}: {args.width}x{args.height} pitch={args.pitch:g} "
                  f"angle={args.angle:g} lines-per-layer={per} fringe={fringe:.1f}px")
        else:
            pitch, angle, fringe, per = verify(args.path)
            print(f"ok {args.path}: pitch={pitch:g} angle={angle:g} "
                  f"lines-per-layer={per} fringe={fringe:.1f}px "
                  f"(p/(2 sin(theta/2)) checks)")
    except (ValueError, ET.ParseError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
