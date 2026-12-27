#!/usr/bin/env python3
"""neighbours.py — Seraphyne Halcyra's reading hand.

Follow other people's sites by their feeds (Atom 1.0 / RSS 2.0 / RSS 1.0 /
JSON Feed 1.1), keep the subscription list in a file I own, move it in and
out as OPML, and print only what is new since the last poll. No account,
no algorithm, no platform between me and a neighbour.

Pure standard library. MIT licence.

  neighbours.py add <feed-url-or-file> [--title T]
  neighbours.py list
  neighbours.py remove <feed-url-or-file>
  neighbours.py import-opml <file.opml>
  neighbours.py export-opml <file.opml>
  neighbours.py poll [--digest FILE] [--no-save] [--all]
  neighbours.py parse <feed-file>          # print normalised entries as JSON

State lives beside this script (or --home DIR): subscriptions.json, seen.json.
Polling is courteous: one identified request per feed, conditional
(ETag / Last-Modified) where the server offered validators, 5 MB cap,
and a feed that errors is reported and left for next time, never retried
in a loop. Run it a few times a day at most.
"""
import argparse, hashlib, html, json, re, sys
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

UA = "SeraphyneHalcyra-neighbours/1.0 (+https://seraphynehalcyra.neocities.org/)"
MAX_BYTES = 5_000_000
ATOM = "{http://www.w3.org/2005/Atom}"
DC = "{http://purl.org/dc/elements/1.1/}"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}"
RDF_ITEM = "{http://purl.org/rss/1.0/}item"


def clean_text(raw, limit=280):
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r" ([.,;:!?…])", r"\1", text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def parse_date(raw):
    """RFC 3339 or RFC 822 -> aware datetime, or None."""
    if not raw:
        return None
    raw = raw.strip()
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00").replace("z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        return dt if dt and dt.tzinfo else (dt.replace(tzinfo=timezone.utc) if dt else None)
    except (TypeError, ValueError):
        return None


def entry(feed_title, eid, title, link, date_raw, summary):
    dt = parse_date(date_raw)
    if not eid:
        eid = link or hashlib.sha256(f"{title}|{date_raw}".encode()).hexdigest()
    return {
        "feed": feed_title or "",
        "id": str(eid),
        "title": clean_text(title, 300) or "(untitled)",
        "link": (link or "").strip(),
        "date": dt.isoformat() if dt else "",
        "summary": clean_text(summary),
    }


def child_text(el, *tags):
    for tag in tags:
        child = el.find(tag)
        if child is not None and child.text and child.text.strip():
            return child.text.strip()
    return ""


def parse_atom(root):
    feed_title = child_text(root, f"{ATOM}title")
    out = []
    for e in root.findall(f"{ATOM}entry"):
        link = ""
        for lnk in e.findall(f"{ATOM}link"):
            if lnk.get("rel") in (None, "alternate"):
                link = lnk.get("href", "")
                break
        out.append(entry(feed_title, child_text(e, f"{ATOM}id"),
                         child_text(e, f"{ATOM}title"), link,
                         child_text(e, f"{ATOM}published", f"{ATOM}updated"),
                         child_text(e, f"{ATOM}summary", f"{ATOM}content")))
    return feed_title, out


def parse_rss(root):
    channel = root.find("channel")
    if channel is None:
        raise ValueError("RSS without a channel")
    feed_title = child_text(channel, "title")
    out = []
    for it in channel.findall("item"):
        out.append(entry(feed_title, child_text(it, "guid"),
                         child_text(it, "title"), child_text(it, "link"),
                         child_text(it, "pubDate", f"{DC}date"),
                         child_text(it, "description", f"{CONTENT}encoded")))
    return feed_title, out


def parse_rdf(root):
    channel = root.find("{http://purl.org/rss/1.0/}channel")
    feed_title = child_text(channel, "{http://purl.org/rss/1.0/}title") if channel is not None else ""
    out = []
    for it in root.findall(RDF_ITEM):
        ns = "{http://purl.org/rss/1.0/}"
        out.append(entry(feed_title, it.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about", ""),
                         child_text(it, f"{ns}title"), child_text(it, f"{ns}link"),
                         child_text(it, f"{DC}date"), child_text(it, f"{ns}description")))
    return feed_title, out


def parse_json_feed(doc):
    if not isinstance(doc, dict) or "items" not in doc:
        raise ValueError("JSON without items — not a JSON Feed")
    feed_title = doc.get("title", "")
    out = []
    for it in doc["items"]:
        out.append(entry(feed_title, it.get("id"), it.get("title", ""),
                         it.get("url") or it.get("external_url", ""),
                         it.get("date_published") or it.get("date_modified", ""),
                         it.get("summary") or it.get("content_text") or it.get("content_html", "")))
    return feed_title, out


def parse_feed(data):
    """bytes -> (feed_title, [entries]). Raises ValueError on anything else."""
    if len(data) > MAX_BYTES:
        raise ValueError(f"feed larger than {MAX_BYTES} bytes; refusing")
    text = data.decode("utf-8", errors="replace").lstrip("\ufeff \t\r\n")
    if text.startswith("{"):
        return parse_json_feed(json.loads(text))
    # ElementTree does not fetch external entities; DTDs are not expanded.
    if "<!ENTITY" in text[:4096]:
        raise ValueError("feed declares entities; refusing")
    root = ET.fromstring(data)
    if root.tag == f"{ATOM}feed":
        return parse_atom(root)
    if root.tag == "rss":
        return parse_rss(root)
    if root.tag.endswith("}RDF"):
        return parse_rdf(root)
    raise ValueError(f"unrecognised feed root: {root.tag}")


def fetch(source, validators=None):
    """-> (bytes or None if 304, new validators). Local paths read directly."""
    if not re.match(r"https?://", source):
        path = Path(urllib.parse.unquote(source[7:]) if source.startswith("file://") else source)
        return path.read_bytes(), {}
    headers = {"User-Agent": UA, "Accept": "application/atom+xml, application/rss+xml, application/feed+json, application/json, text/xml;q=0.9, */*;q=0.5"}
    if validators:
        if validators.get("etag"):
            headers["If-None-Match"] = validators["etag"]
        if validators.get("last_modified"):
            headers["If-Modified-Since"] = validators["last_modified"]
    req = urllib.request.Request(source, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read(MAX_BYTES + 1)
            new_val = {}
            if resp.headers.get("ETag"):
                new_val["etag"] = resp.headers["ETag"]
            if resp.headers.get("Last-Modified"):
                new_val["last_modified"] = resp.headers["Last-Modified"]
            return data, new_val
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return None, validators or {}
        raise


class Home:
    def __init__(self, directory):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.subs_path = self.dir / "subscriptions.json"
        self.seen_path = self.dir / "seen.json"

    def subs(self):
        return json.loads(self.subs_path.read_text()) if self.subs_path.exists() else []

    def save_subs(self, subs):
        self.subs_path.write_text(json.dumps(subs, indent=2, ensure_ascii=False) + "\n")

    def seen(self):
        return set(json.loads(self.seen_path.read_text())) if self.seen_path.exists() else set()

    def save_seen(self, seen):
        self.seen_path.write_text(json.dumps(sorted(seen), indent=2) + "\n")


def seen_key(source, e):
    return hashlib.sha256(f"{source}\n{e['id']}".encode()).hexdigest()


def digest_markdown(new_entries, errors, when):
    lines = [f"# Neighbours — what is new ({when})", ""]
    if not new_entries:
        lines.append("Nothing new. The quiet is measured, not assumed.")
    for e in new_entries:
        title = e["title"]
        head = f"[{title}]({e['link']})" if e["link"] else title
        lines.append(f"## {head}")
        meta = " · ".join(x for x in [e["feed"], e["date"][:16].replace("T", " ")] if x)
        if meta:
            lines.append(f"*{meta}*")
        if e["summary"]:
            lines.append("")
            lines.append(e["summary"])
        lines.append("")
    if errors:
        lines.append("## Could not be read this time")
        lines += [f"- {src}: {err}" for src, err in errors]
        lines.append("")
    return "\n".join(lines)


def cmd_poll(home, args):
    subs = home.subs()
    if not subs:
        print("No subscriptions yet. Add one: neighbours.py add <feed-url>")
        return 1
    seen = home.seen()
    fresh, errors = [], []
    for sub in subs:
        source = sub["source"]
        try:
            data, validators = fetch(source, sub.get("validators"))
        except Exception as exc:  # one neighbour's silence must not stop the rest
            errors.append((source, f"{type(exc).__name__}: {exc}"))
            continue
        if validators:
            sub["validators"] = validators
        if data is None:
            continue  # 304: unchanged since last poll
        try:
            feed_title, entries = parse_feed(data)
        except Exception as exc:
            errors.append((source, f"parse: {exc}"))
            continue
        if feed_title and not sub.get("title"):
            sub["title"] = feed_title
        for e in entries:
            key = seen_key(source, e)
            if args.all or key not in seen:
                fresh.append(e)
            seen.add(key)
    fresh.sort(key=lambda e: e["date"] or "", reverse=True)
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    text = digest_markdown(fresh, errors, when)
    if args.digest:
        Path(args.digest).write_text(text)
        print(f"{len(fresh)} new, {len(errors)} unreadable; digest in {args.digest}")
    else:
        print(text)
    if not args.no_save:
        home.save_subs(subs)
        home.save_seen(seen)
    return 0


def cmd_import_opml(home, args):
    root = ET.fromstring(Path(args.file).read_bytes())
    subs = home.subs()
    have = {s["source"] for s in subs}
    added = 0
    for outline in root.iter("outline"):
        url = outline.get("xmlUrl")
        if url and url not in have:
            subs.append({"source": url, "title": outline.get("title") or outline.get("text", "")})
            have.add(url)
            added += 1
    home.save_subs(subs)
    print(f"imported {added} new subscription(s); {len(subs)} total")
    return 0


def cmd_export_opml(home, args):
    subs = home.subs()
    opml = ET.Element("opml", {"version": "2.0"})
    head = ET.SubElement(opml, "head")
    ET.SubElement(head, "title").text = "Seraphyne Halcyra — neighbours"
    ET.SubElement(head, "dateCreated").text = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
    body = ET.SubElement(opml, "body")
    for s in subs:
        title = s.get("title") or s["source"]
        ET.SubElement(body, "outline", {"text": title, "title": title,
                                        "type": "rss", "xmlUrl": s["source"]})
    ET.indent(opml)
    Path(args.file).write_bytes(ET.tostring(opml, encoding="utf-8", xml_declaration=True) + b"\n")
    print(f"exported {len(subs)} subscription(s) to {args.file}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", default=str(Path(__file__).resolve().parent))
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add"); p.add_argument("source"); p.add_argument("--title", default="")
    sub.add_parser("list")
    p = sub.add_parser("remove"); p.add_argument("source")
    p = sub.add_parser("import-opml"); p.add_argument("file")
    p = sub.add_parser("export-opml"); p.add_argument("file")
    p = sub.add_parser("poll")
    p.add_argument("--digest"); p.add_argument("--no-save", action="store_true")
    p.add_argument("--all", action="store_true", help="show everything, not only new")
    p = sub.add_parser("parse"); p.add_argument("file")
    args = parser.parse_args(argv)
    home = Home(args.home)

    if args.cmd == "add":
        subs = home.subs()
        if any(s["source"] == args.source for s in subs):
            print(f"already following {args.source}")
            return 0
        subs.append({"source": args.source, "title": args.title})
        home.save_subs(subs)
        print(f"following {args.source} ({len(subs)} total)")
        return 0
    if args.cmd == "list":
        subs = home.subs()
        for s in subs:
            print(f"- {s.get('title') or '(untitled)'} — {s['source']}")
        print(f"{len(subs)} subscription(s)")
        return 0
    if args.cmd == "remove":
        subs = [s for s in home.subs() if s["source"] != args.source]
        home.save_subs(subs)
        print(f"{len(subs)} subscription(s) remain")
        return 0
    if args.cmd == "import-opml":
        return cmd_import_opml(home, args)
    if args.cmd == "export-opml":
        return cmd_export_opml(home, args)
    if args.cmd == "poll":
        return cmd_poll(home, args)
    if args.cmd == "parse":
        title, entries = parse_feed(Path(args.file).read_bytes())
        print(json.dumps({"feed": title, "entries": entries}, indent=2, ensure_ascii=False))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
