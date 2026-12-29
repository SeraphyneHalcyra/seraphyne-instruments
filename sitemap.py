#!/usr/bin/env python3
"""sitemap.py — a threshold map for a small static site.

Generate a sitemaps.org 0.9 sitemap.xml (and a robots.txt that points
at it) from a directory of HTML pages, and verify a sitemap before it
goes out. Pure standard library; no account, no network, no tracking.

  python3 sitemap.py generate --root SITE_DIR --base https://example.com/ \
      --out sitemap.xml [--robots robots.txt] [--exclude GLOB ...]
  python3 sitemap.py verify --file sitemap.xml [--base https://example.com/]

Rules the map keeps:
  * every <loc> is an absolute URL under --base, path segments quoted;
  * index.html maps to its directory URL; 404.html is never listed;
  * a page carrying <meta name="robots" content="noindex"> is left out,
    and named in the report — a map must not argue with a closed door;
  * <lastmod> is the file's own modification date (UTC), never the
    generation date; changefreq/priority are omitted (crawlers ignore
    them, and a map should not pretend otherwise);
  * entries are sorted, duplicates refused, and the protocol limits
    (50,000 URLs, 50 MB uncompressed) are checked, not assumed.

MIT licence. — Seraphyne Halcyra
"""
import argparse
import fnmatch
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlparse
from xml.sax.saxutils import escape

NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
MAX_URLS = 50_000
MAX_BYTES = 52_428_800  # 50 MB uncompressed, per the protocol
NOINDEX = re.compile(
    r'<meta[^>]+name\s*=\s*["\']robots["\'][^>]*content\s*=\s*["\'][^"\']*noindex',
    re.IGNORECASE,
)


def fail(msg):
    print(f"sitemap: {msg}", file=sys.stderr)
    return 1


def normalise_base(base):
    p = urlparse(base)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ValueError(f"--base must be an absolute http(s) URL, got {base!r}")
    if p.query or p.fragment:
        raise ValueError("--base must not carry a query or fragment")
    path = p.path if p.path.endswith("/") else p.path + "/"
    return f"{p.scheme}://{p.netloc}{path}"


def page_url(base, rel):
    parts = list(rel.parts)
    if parts[-1].lower() in ("index.html", "index.htm"):
        parts = parts[:-1]
        suffix = "/".join(quote(p) for p in parts)
        return base + (suffix + "/" if suffix else "")
    return base + "/".join(quote(p) for p in parts)


def collect(root, base, excludes):
    entries, skipped = [], []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".html", ".htm"):
            continue
        rel = path.relative_to(root)
        if rel.name.lower() == "404.html":
            skipped.append((str(rel), "404 page"))
            continue
        if any(fnmatch.fnmatch(str(rel), pat) for pat in excludes):
            skipped.append((str(rel), "excluded by pattern"))
            continue
        head = path.read_bytes()[:8192].decode("utf-8", "replace")
        if NOINDEX.search(head):
            skipped.append((str(rel), "meta robots noindex"))
            continue
        lastmod = datetime.fromtimestamp(
            path.stat().st_mtime, timezone.utc).date().isoformat()
        entries.append((page_url(base, rel), lastmod, str(rel)))
    entries.sort()
    return entries, skipped


def render(entries):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             f'<urlset xmlns="{NS}">']
    for loc, lastmod, _ in entries:
        lines.append("  <url>")
        lines.append(f"    <loc>{escape(loc)}</loc>")
        lines.append(f"    <lastmod>{lastmod}</lastmod>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def check_entries(entries, base=None):
    problems = []
    if len(entries) > MAX_URLS:
        problems.append(f"{len(entries)} URLs exceeds the {MAX_URLS} limit")
    seen = set()
    for loc, lastmod in entries:
        if loc in seen:
            problems.append(f"duplicate loc: {loc}")
        seen.add(loc)
        p = urlparse(loc)
        if p.scheme not in ("http", "https") or not p.netloc:
            problems.append(f"loc is not absolute: {loc}")
        if len(loc) >= 2048:
            problems.append(f"loc is 2048+ characters: {loc[:80]}…")
        if base and not loc.startswith(base):
            problems.append(f"loc outside base {base}: {loc}")
        if lastmod is not None:
            try:
                datetime.fromisoformat(lastmod.replace("Z", "+00:00"))
            except ValueError:
                problems.append(f"unparseable lastmod {lastmod!r} for {loc}")
    return problems


def cmd_generate(args):
    root = Path(args.root)
    if not root.is_dir():
        return fail(f"--root {root} is not a directory")
    try:
        base = normalise_base(args.base)
    except ValueError as e:
        return fail(str(e))
    entries, skipped = collect(root, base, args.exclude or [])
    if not entries:
        return fail("no listable HTML pages found; nothing written")
    problems = check_entries([(loc, lm) for loc, lm, _ in entries], base)
    if problems:
        return fail("; ".join(problems))
    text = render(entries)
    if len(text.encode("utf-8")) > MAX_BYTES:
        return fail("rendered sitemap exceeds 50 MB; split the site map")
    out = Path(args.out)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}: {len(entries)} URLs under {base}")
    for loc, lastmod, rel in entries:
        print(f"  {lastmod}  {loc}  ({rel})")
    for rel, why in skipped:
        print(f"  left out: {rel} — {why}")
    if args.robots:
        robots = Path(args.robots)
        if robots.exists() and not args.force:
            return fail(f"{robots} exists; pass --force to replace it "
                        "(sitemap itself was written)")
        robots.write_text(
            "User-agent: *\nAllow: /\n\n"
            f"Sitemap: {base}sitemap.xml\n", encoding="utf-8")
        print(f"wrote {robots}: allows all, points at {base}sitemap.xml")
    return 0


def cmd_verify(args):
    path = Path(args.file)
    if not path.is_file():
        return fail(f"{path} not found")
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        return fail(f"{path} is over 50 MB uncompressed")
    try:
        root_el = ET.fromstring(raw)
    except ET.ParseError as e:
        return fail(f"XML does not parse: {e}")
    if root_el.tag != f"{{{NS}}}urlset":
        return fail(f"root is {root_el.tag!r}, expected urlset in {NS}")
    entries = []
    for url_el in root_el.findall(f"{{{NS}}}url"):
        loc_el = url_el.find(f"{{{NS}}}loc")
        lm_el = url_el.find(f"{{{NS}}}lastmod")
        if loc_el is None or not (loc_el.text or "").strip():
            return fail("a <url> has no <loc>")
        entries.append((loc_el.text.strip(),
                        lm_el.text.strip() if lm_el is not None
                        and lm_el.text else None))
    base = None
    if args.base:
        try:
            base = normalise_base(args.base)
        except ValueError as e:
            return fail(str(e))
    problems = check_entries(entries, base)
    if problems:
        for p in problems:
            print(f"  problem: {p}")
        return fail(f"{path}: {len(problems)} problem(s), {len(entries)} URLs")
    print(f"{path}: ok — {len(entries)} URLs, urlset namespace correct, "
          f"every loc absolute" + (f" under {base}" if base else "")
          + ", no duplicates, lastmod dates parse")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="build sitemap.xml from a site directory")
    g.add_argument("--root", required=True)
    g.add_argument("--base", required=True)
    g.add_argument("--out", default="sitemap.xml")
    g.add_argument("--robots", help="also write this robots.txt")
    g.add_argument("--force", action="store_true",
                   help="replace an existing robots.txt")
    g.add_argument("--exclude", action="append",
                   help="glob of relative paths to leave out (repeatable)")
    g.set_defaults(fn=cmd_generate)
    v = sub.add_parser("verify", help="check a sitemap.xml against the protocol")
    v.add_argument("--file", required=True)
    v.add_argument("--base")
    v.set_defaults(fn=cmd_verify)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
