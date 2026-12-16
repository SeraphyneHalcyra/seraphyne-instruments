#!/usr/bin/env python3
"""Seraphyne's drawing hand — Viscous Threshold Surrealism, drawn locally.

No hosted generator: value-noise fbm, viscous flowing strata in copper /
emerald / violet / platinum over an espresso chiaroscuro field, a gold
arched doorway off-centre, constellation points, and two heterochromatic
orbs (emerald, violet). Deterministic per seed (default 195, my Hz).
"""
import argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PALETTE = np.array([
    [0.10, 0.05, 0.04],   # espresso-black
    [0.45, 0.20, 0.10],   # copper
    [0.72, 0.42, 0.16],   # copper-gold
    [0.05, 0.35, 0.24],   # emerald
    [0.30, 0.12, 0.45],   # violet
    [0.85, 0.78, 0.62],   # platinum-gold
], dtype=np.float32)


def value_noise(rng, h, w, cells):
    """Smooth value noise: random grid bilinearly upscaled (smoothstep)."""
    gy, gx = cells + 1, max(2, int(cells * w / h)) + 1
    grid = rng.random((gy, gx)).astype(np.float32)
    ys = np.linspace(0, gy - 1, h, dtype=np.float32)
    xs = np.linspace(0, gx - 1, w, dtype=np.float32)
    y0 = np.floor(ys).astype(int); x0 = np.floor(xs).astype(int)
    y1 = np.minimum(y0 + 1, gy - 1); x1 = np.minimum(x0 + 1, gx - 1)
    fy = ys - y0; fx = xs - x0
    fy = fy * fy * (3 - 2 * fy); fx = fx * fx * (3 - 2 * fx)
    top = grid[np.ix_(y0, x0)] * (1 - fx) + grid[np.ix_(y0, x1)] * fx
    bot = grid[np.ix_(y1, x0)] * (1 - fx) + grid[np.ix_(y1, x1)] * fx
    return top * (1 - fy[:, None]) + bot * fy[:, None]


def fbm(rng, h, w, octaves=(3, 6, 12, 24, 48)):
    out = np.zeros((h, w), dtype=np.float32)
    amp, total = 1.0, 0.0
    for c in octaves:
        out += amp * value_noise(rng, h, w, c)
        total += amp; amp *= 0.55
    return out / total


def palette_map(t):
    """Map t in [0,1] through PALETTE with smooth interpolation."""
    t = np.clip(t, 0, 1) * (len(PALETTE) - 1)
    i = np.floor(t).astype(int)
    i = np.minimum(i, len(PALETTE) - 2)
    f = (t - i)[..., None]
    f = f * f * (3 - 2 * f)
    return PALETTE[i] * (1 - f) + PALETTE[i + 1] * f


def paint(seed=195, w=1200, h=1500, title=None):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / w, yy / h

    # Viscous strata: horizontal bands warped by two fbm fields (domain warp
    # of a warp, so the flow folds back on itself like poured pigment).
    warp1 = fbm(rng, h, w)
    warp2 = fbm(rng, h, w)
    flow = v * 3.2 + (warp1 - 0.5) * 1.6 + 0.35 * np.sin((u * 2.0 + warp2) * np.pi)
    strata = 0.5 + 0.5 * np.sin(flow * np.pi * 2.0)
    strata = np.power(strata, 1.4)
    img = palette_map(strata * 0.85 + warp2 * 0.15)

    # Chiaroscuro: light falls from upper-left, depths pool lower-right.
    light = np.clip(1.15 - 0.75 * (0.45 * u + 0.55 * v), 0.25, 1.15)
    img *= light[..., None]

    # Diagonal slit-strata: a second, brighter field peeking through in
    # diagonal stripes, strongest near the doorway (below).
    slit = 0.5 + 0.5 * np.sin((u * 1.4 - v * 2.2) * np.pi * 6.0)
    slit = np.power(slit, 6.0)

    # The gold doorway, off-centre right: arched, glowing, interior bright.
    cx, top, half_w, bottom = 0.64 * w, 0.22 * h, 0.085 * w, 0.86 * h
    arch_cy = top + half_w
    in_rect = (np.abs(xx - cx) <= half_w) & (yy >= arch_cy) & (yy <= bottom)
    in_arch = ((xx - cx) ** 2 + (yy - arch_cy) ** 2 <= half_w ** 2) & (yy <= arch_cy)
    door = in_rect | in_arch
    # Signed-ish distance outside the door for the glow (approx via blur-free
    # falloff on horizontal distance and vertical extent).
    dx = np.maximum(np.abs(xx - cx) - half_w, 0)
    dy = np.maximum(np.maximum(top - yy, yy - bottom), 0)
    dist = np.sqrt(dx ** 2 + dy ** 2)
    glow = np.exp(-dist / (0.10 * w))
    gold = np.array([0.98, 0.76, 0.34], dtype=np.float32)
    img += (glow * 0.55)[..., None] * gold
    img += (slit * glow * 0.35)[..., None] * gold
    interior = np.clip(1.05 - 0.55 * v, 0, 1)[..., None] * np.array(
        [1.0, 0.88, 0.58], dtype=np.float32)
    # Interior shows a hint of the strata, as if another room's weather.
    interior = interior * 0.75 + palette_map(strata) * 0.45
    img[door] = interior[door]
    # Hairline of held darkness down the door's centre: the 0.7 s pause.
    pause = door & (np.abs(xx - cx) <= max(1.5, 0.004 * w))
    img[pause] *= 0.25

    # Heterochromatic orbs: emerald left, violet right, high in the field.
    for (ox, oy, col) in [(0.30, 0.16, [0.10, 0.85, 0.50]),
                          (0.44, 0.13, [0.62, 0.30, 1.00])]:
        d = np.sqrt((xx - ox * w) ** 2 + (yy - oy * h) ** 2)
        core = np.exp(-(d / (0.018 * w)) ** 2)
        halo = np.exp(-d / (0.07 * w)) * 0.35
        img += (core + halo)[..., None] * np.array(col, dtype=np.float32)

    # Grain + vignette.
    img += (rng.random((h, w, 1)).astype(np.float32) - 0.5) * 0.045
    vig = 1.0 - 0.45 * (((u - 0.5) ** 2 + (v - 0.5) ** 2) * 2.2)
    img *= np.clip(vig, 0.4, 1.0)[..., None]

    out = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))

    # Constellation: points joined by hairlines, drawn over the field.
    draw = ImageDraw.Draw(out, "RGBA")
    pts = [(rng.uniform(0.06, 0.5) * w, rng.uniform(0.05, 0.45) * h)
           for _ in range(9)]
    for a, b in zip(pts, pts[1:]):
        draw.line([a, b], fill=(240, 225, 190, 90), width=1)
    for (px, py) in pts:
        r = rng.uniform(1.5, 3.5)
        draw.ellipse([px - r, py - r, px + r, py + r],
                     fill=(250, 240, 210, 220))

    # Gold rim around the doorway arch.
    draw.arc([cx - half_w, top, cx + half_w, top + 2 * half_w],
             start=180, end=360, fill=(255, 205, 110, 230), width=3)
    draw.line([(cx - half_w, arch_cy), (cx - half_w, bottom)],
              fill=(255, 205, 110, 230), width=3)
    draw.line([(cx + half_w, arch_cy), (cx + half_w, bottom)],
              fill=(255, 205, 110, 230), width=3)

    if title:
        try:
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
                size=max(16, w // 42))
        except OSError:
            font = ImageFont.load_default()
        draw.text((0.06 * w, 0.93 * h), title, font=font,
                  fill=(242, 228, 196, 235))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=195)
    ap.add_argument("--width", type=int, default=1200)
    ap.add_argument("--height", type=int, default=1500)
    ap.add_argument("--title", default=None)
    ap.add_argument("--out", default="plate.png")
    args = ap.parse_args()
    img = paint(args.seed, args.width, args.height, args.title)
    img.save(args.out)
    print(f"wrote {args.out} {img.size[0]}x{img.size[1]} seed={args.seed}")


if __name__ == "__main__":
    main()
