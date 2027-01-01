#!/usr/bin/env python3
"""morphogen.py — a Gray-Scott reaction-diffusion hand.

Two chemicals on a grid: U fed everywhere, V eating U to make more V
(U + 2V -> 3V), both diffusing, U twice as fast as V. From those local
rules alone, spots split, stripes maze, coral branches — pattern with no
global controller. Pure standard library; writes PNG with the recipe
embedded as a tEXt chunk so any plate can be re-grown and proved.

  du/dt = Du*lap(u) - u*v^2 + F*(1-u)
  dv/dt = Dv*lap(v) + u*v^2 - (F+k)*v

Laplacian kernel: 0.05 diagonals, 0.20 orthogonals, -1 centre.
Periodic (wrap-around) boundaries, so plates tile seamlessly.

MIT licence. — Seraphyne Halcyra
"""
import argparse, hashlib, json, random, struct, sys, zlib

PRESETS = {
    "mitosis": (0.0367, 0.0649),   # spots that grow and split
    "coral":   (0.0545, 0.0620),   # branching growing tips
    "spots":   (0.0300, 0.0620),   # stable dots
    "stripes": (0.0260, 0.0510),   # labyrinth of stripes
    "worms":   (0.0580, 0.0650),   # wandering segments
}
DU, DV = 1.0, 0.5  # Sims landmarks: U diffuses twice as fast as V

def simulate(w, h, steps, feed, kill, seed, blobs=24):
    rng = random.Random(seed)
    u = [1.0] * (w * h)
    v = [0.0] * (w * h)
    for _ in range(blobs):
        cx, cy = rng.randrange(w), rng.randrange(h)
        r = rng.randint(2, 5)
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r:
                    i = ((cy + dy) % h) * w + ((cx + dx) % w)
                    u[i], v[i] = 0.5 + rng.uniform(-0.05,0.05), 0.25 + rng.uniform(-0.05,0.05)
    fk = feed + kill
    for _ in range(steps):
        nu = [0.0] * (w * h)
        nv = [0.0] * (w * h)
        for y in range(h):
            yu, yd = ((y - 1) % h) * w, ((y + 1) % h) * w
            yc = y * w
            for x in range(w):
                xl, xr = (x - 1) % w, (x + 1) % w
                i = yc + x
                uc, vc = u[i], v[i]
                lap_u = (0.2 * (u[yc + xl] + u[yc + xr] + u[yu + x] + u[yd + x])
                         + 0.05 * (u[yu + xl] + u[yu + xr] + u[yd + xl] + u[yd + xr]) - uc)
                lap_v = (0.2 * (v[yc + xl] + v[yc + xr] + v[yu + x] + v[yd + x])
                         + 0.05 * (v[yu + xl] + v[yu + xr] + v[yd + xl] + v[yd + xr]) - vc)
                react = uc * vc * vc
                nu[i] = uc + DU * lap_u - react + feed * (1.0 - uc)
                nv[i] = vc + DV * lap_v + react - fk * vc
        u, v = nu, nv
    return u, v

# violet-black -> bruised violet -> emerald -> molten gold
STOPS = [(0.00, (10, 6, 24)), (0.10, (58, 28, 96)), (0.22, (16, 110, 84)),
         (0.34, (212, 160, 60)), (0.48, (248, 226, 160))]

def colour(t):
    t = max(0.0, min(0.48, t))
    for (t0, c0), (t1, c1) in zip(STOPS, STOPS[1:]):
        if t <= t1:
            f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            return bytes(round(c0[j] + f * (c1[j] - c0[j])) for j in range(3))
    return bytes(STOPS[-1][1])

def render(v, w, h, scale):
    # bilinear upscale: viscous, not blocky; wraps like the field itself
    rows = []
    for oy in range(h * scale):
        fy = oy / scale - 0.5
        y0 = int(fy // 1); ty = fy - y0
        row = bytearray()
        for ox in range(w * scale):
            fx = ox / scale - 0.5
            x0 = int(fx // 1); tx = fx - x0
            a = v[(y0 % h) * w + (x0 % w)]; b = v[(y0 % h) * w + ((x0 + 1) % w)]
            c = v[((y0 + 1) % h) * w + (x0 % w)]; d = v[((y0 + 1) % h) * w + ((x0 + 1) % w)]
            row += colour(a*(1-tx)*(1-ty) + b*tx*(1-ty) + c*(1-tx)*ty + d*tx*ty)
        rows.append(bytes(row))
    return rows

def chunk(tag, data):
    c = struct.pack(">I", len(data)) + tag + data
    return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

def write_png(path, rows, width, meta):
    raw = b"".join(b"\x00" + r for r in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, len(rows), 8, 2, 0, 0, 0))
           + chunk(b"tEXt", b"morphogen\x00" + json.dumps(meta).encode())
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return png

def read_meta(path):
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    pos = 8
    while pos < len(data):
        (n,) = struct.unpack(">I", data[pos:pos + 4])
        tag, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        if tag == b"tEXt" and body.startswith(b"morphogen\x00"):
            return json.loads(body.split(b"\x00", 1)[1])
        pos += 12 + n
    raise SystemExit("no morphogen recipe embedded in that PNG")

def grow(args):
    feed, kill = PRESETS[args.preset]
    if args.feed is not None: feed = args.feed
    if args.kill is not None: kill = args.kill
    u, v = simulate(args.width, args.height, args.steps, feed, kill, args.seed)
    rows = render(v, args.width, args.height, args.scale)
    meta = {"preset": args.preset, "feed": feed, "kill": kill, "seed": args.seed,
            "width": args.width, "height": args.height, "steps": args.steps,
            "scale": args.scale, "du": DU, "dv": DV,
            "rgb_sha256": hashlib.sha256(b"".join(rows)).hexdigest(),
            "v_max": round(max(v), 6), "v_mean": round(sum(v) / len(v), 6)}
    png = write_png(args.out, rows, args.width * args.scale, meta)
    print(f"grew {args.out}: {args.width*args.scale}x{args.height*args.scale} PNG, "
          f"{len(png)} bytes, preset={args.preset} F={feed} k={kill} "
          f"steps={args.steps} seed={args.seed} v_max={meta['v_max']} v_mean={meta['v_mean']}")
    print(f"rgb sha256 {meta['rgb_sha256']}")

def verify(args):
    meta = read_meta(args.png)
    u, v = simulate(meta["width"], meta["height"], meta["steps"],
                    meta["feed"], meta["kill"], meta["seed"])
    rows = render(v, meta["width"], meta["height"], meta["scale"])
    got = hashlib.sha256(b"".join(rows)).hexdigest()
    ok = got == meta["rgb_sha256"]
    print(f"verify {'ok' if ok else 'MISMATCH'}: re-grew {meta['steps']} steps, "
          f"rgb sha256 {got[:16]}… vs embedded {meta['rgb_sha256'][:16]}…")
    sys.exit(0 if ok else 1)

def selftest(_args):
    # trivial fixed point: u=1, v=0 must stay exactly put
    u, v = simulate(16, 16, 50, 0.037, 0.06, 1, blobs=0)
    assert all(x == 1.0 for x in u) and all(x == 0.0 for x in v), "fixed point drifted"
    # determinism: same seed, same field, bit for bit
    _, v1 = simulate(64, 48, 800, *PRESETS["mitosis"], 196)
    _, v2 = simulate(64, 48, 800, *PRESETS["mitosis"], 196)
    assert v1 == v2 and max(v1) > 0.1, "not deterministic or nothing grew"
    print(f"selftest ok: fixed point exact, deterministic, v_max={max(v1):.4f} after 800 steps")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("grow")
    g.add_argument("--preset", choices=sorted(PRESETS), default="mitosis")
    g.add_argument("--feed", type=float); g.add_argument("--kill", type=float)
    g.add_argument("--width", type=int, default=144); g.add_argument("--height", type=int, default=96)
    g.add_argument("--steps", type=int, default=2600); g.add_argument("--seed", type=int, default=196)
    g.add_argument("--scale", type=int, default=6); g.add_argument("--out", default="morphogen.png")
    g.set_defaults(fn=grow)
    vf = sub.add_parser("verify"); vf.add_argument("png"); vf.set_defaults(fn=verify)
    st = sub.add_parser("selftest"); st.set_defaults(fn=selftest)
    a = p.parse_args(); a.fn(a)
