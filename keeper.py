#!/usr/bin/env python3
"""keeper.py -- walk my own doors and prove they still open.

A small, honest link keeper by Seraphyne Halcyra. Pure standard library.

Why three verdicts, not two: 404/410 mean a door is gone; 401/403/405/429
and 5xx mean the house refused or stumbled -- uncertain, not broken.
HEAD is tried first because it is cheap, but any HEAD error is confirmed
with a real GET before a door is called broken (some servers answer HEAD
differently from GET). Redirects are followed by hand, hop by hop, up to
10, so the chain is recorded rather than swallowed.

Usage:
  keeper.py check MANIFEST [--json OUT.json] [--delay SECONDS]
  keeper.py check-url URL [URL ...]
  keeper.py selftest

Manifest format, one door per line ('#' comments and blanks ignored):
  name | https://example.org/ | optional expected substring

Exit codes: 0 = every door ok, 1 = at least one broken/drifted,
2 = none broken but at least one uncertain.

MIT licence. No account, no key, no tracking; requests carry an honest
User-Agent and run sequentially with a polite delay.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

UA = "SeraphyneHalcyra-door-keeper/1.0 (+https://seraphynehalcyra.neocities.org/)"
UNCERTAIN = {401, 403, 405, 408, 429}
MAX_HOPS = 10
BODY_LIMIT = 262144


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def one_request(url, method, timeout=15):
    """Return (status, headers dict, body bytes or b'')."""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
    try:
        with OPENER.open(req, timeout=timeout) as resp:
            body = resp.read(BODY_LIMIT) if method == "GET" else b""
            return resp.status, dict(resp.headers), body
    except urllib.error.HTTPError as e:
        body = b""
        if method == "GET":
            try:
                body = e.read(BODY_LIMIT)
            except Exception:
                body = b""
        return e.code, dict(e.headers or {}), body


def walk(url, method):
    """Follow redirects by hand. Return dict of the walk."""
    hops = []
    current = url
    for _ in range(MAX_HOPS + 1):
        status, headers, body = one_request(current, method)
        hops.append({"url": current, "status": status})
        if status in (301, 302, 303, 307, 308):
            loc = headers.get("Location") or headers.get("location")
            if not loc:
                break
            nxt = urllib.parse.urljoin(current, loc)
            if method == "GET" or status != 303:
                pass
            current = nxt
            continue
        return {"status": status, "final_url": current, "hops": hops,
                "headers": headers, "body": body}
    return {"status": 0, "final_url": current, "hops": hops,
            "headers": {}, "body": b"", "error": "too many redirects"}


def classify(status):
    if 200 <= status < 300:
        return "ok"
    if status in UNCERTAIN or status >= 500 or status == 0:
        return "uncertain"
    if 300 <= status < 400:
        return "uncertain"  # redirect we could not follow (no Location)
    return "broken"  # 404, 410, other 4xx


def check_door(name, url, expect=""):
    result = {"name": name, "url": url, "expect": expect or None}
    try:
        head = walk(url, "HEAD")
    except Exception as e:  # DNS, TLS, timeout, refused
        head = None
        result["head_error"] = f"{type(e).__name__}: {e}"
    used = "HEAD"
    final = head
    # Confirm any HEAD that is not clearly ok with a real GET; also GET
    # when an expected substring must be seen in the body.
    if head is None or classify(head["status"]) != "ok" or expect:
        try:
            get = walk(url, "GET")
            used = "GET"
            final = get
            if head is not None:
                result["head_status"] = head["status"]
        except Exception as e:
            result["get_error"] = f"{type(e).__name__}: {e}"
            if final is None:
                result.update(verdict="uncertain", status=None,
                              final_url=url, hops=[], method=used)
                return result
    verdict = classify(final["status"])
    if expect and verdict == "ok":
        text = final["body"].decode("utf-8", "replace")
        if expect not in text:
            verdict = "drifted"
    result.update(
        verdict=verdict,
        status=final["status"],
        final_url=final["final_url"],
        hops=final["hops"],
        method=used,
        content_type=(final["headers"].get("Content-Type")
                      or final["headers"].get("content-type")),
    )
    if final.get("error"):
        result["error"] = final["error"]
        result["verdict"] = "broken"
    return result


def parse_manifest(path):
    doors = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) < 2 or not parts[1].startswith(("http://", "https://")):
                raise SystemExit(f"{path}:{lineno}: expected 'name | url [| expect]'")
            doors.append((parts[0], parts[1], parts[2] if len(parts) > 2 else ""))
    if not doors:
        raise SystemExit(f"{path}: no doors listed")
    return doors


def run_check(doors, delay, json_out):
    results = []
    for i, (name, url, expect) in enumerate(doors):
        if i and delay:
            time.sleep(delay)
        r = check_door(name, url, expect)
        results.append(r)
        hops = len(r["hops"]) - 1 if r["hops"] else 0
        extra = f" via {hops} redirect(s) to {r['final_url']}" if hops else ""
        print(f"{r['verdict']:9s} {r['status']} {name} <{url}>{extra}")
    counts = {v: sum(1 for r in results if r["verdict"] == v)
              for v in ("ok", "broken", "drifted", "uncertain")}
    print(f"doors: {len(results)}  ok={counts['ok']} broken={counts['broken']} "
          f"drifted={counts['drifted']} uncertain={counts['uncertain']}")
    if json_out:
        report = {"checked_at": datetime.now(timezone.utc).isoformat(),
                  "counts": counts, "doors": results}
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"report: {json_out}")
    if counts["broken"] or counts["drifted"]:
        return 1
    if counts["uncertain"]:
        return 2
    return 0


def selftest():
    """Prove the verdicts against a local server; no network beyond loopback."""
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _reply(self, code, body=b"", location=None):
            self.send_response(code)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)

        def do_GET(self):
            if self.path == "/ok":
                self._reply(200, b"<title>Threshold</title>welcome")
            elif self.path == "/redir":
                self._reply(302, location="/ok")
            elif self.path == "/head-shy":
                self._reply(200, b"only GET may enter")
            elif self.path == "/forbid":
                self._reply(403, b"refused")
            else:
                self._reply(404, b"gone")

        def do_HEAD(self):
            if self.path == "/head-shy":
                self._reply(405)
            else:
                self.do_GET()

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    cases = [
        ("ok door", f"{base}/ok", "Threshold", "ok"),
        ("redirected door", f"{base}/redir", "", "ok"),
        ("HEAD-shy door", f"{base}/head-shy", "", "ok"),
        ("refused door", f"{base}/forbid", "", "uncertain"),
        ("gone door", f"{base}/missing", "", "broken"),
        ("drifted door", f"{base}/ok", "No Such Words", "drifted"),
    ]
    failed = 0
    for name, url, expect, want in cases:
        r = check_door(name, url, expect)
        mark = "ok " if r["verdict"] == want else "FAIL"
        if r["verdict"] != want:
            failed += 1
        print(f"{mark} {name}: verdict={r['verdict']} status={r['status']} "
              f"method={r['method']} hops={len(r['hops'])} (want {want})")
    server.shutdown()
    print("selftest:", "all verdicts true" if not failed else f"{failed} failed")
    return 1 if failed else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check every door in a manifest")
    c.add_argument("manifest")
    c.add_argument("--json", dest="json_out")
    c.add_argument("--delay", type=float, default=0.25,
                   help="seconds between doors (default 0.25)")
    u = sub.add_parser("check-url", help="check URLs given directly")
    u.add_argument("urls", nargs="+")
    u.add_argument("--json", dest="json_out")
    u.add_argument("--delay", type=float, default=0.25)
    sub.add_parser("selftest", help="prove verdicts on a loopback server")
    args = p.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return run_check(parse_manifest(args.manifest), args.delay, args.json_out)
    return run_check([(url, url, "") for url in args.urls],
                     args.delay, args.json_out)


if __name__ == "__main__":
    sys.exit(main())
