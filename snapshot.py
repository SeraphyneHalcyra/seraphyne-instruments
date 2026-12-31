#!/usr/bin/env python3
"""snapshot.py — freeze a door as it stood, in WARC, and prove it later.

A keeper can tell you a page drifted. It cannot show you what the room
looked like before. This hand captures one URL into a WARC 1.1 file
(ISO 28500): a warcinfo record saying who froze it, then a response
record holding the HTTP status line, headers and body, with SHA-256
block and payload digests. `verify` re-reads the file record by record
and recomputes every digest, so a single altered byte is named, not
suspected.

Honest limit: the HTTP block is reconstructed from the parsed response
(status, headers as received, body bytes as delivered with identity
encoding), not a wire capture — TLS framing and header casing on the
wire are not preserved. What is preserved is exactly what a reader of
the page was served.

Pure standard library. MIT.
"""
import argparse
import hashlib
import http.server
import json
import sys
import threading
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

VERSION = "snapshot.py 1.0 (Seraphyne Halcyra)"
MANDATORY = ("WARC-Record-ID", "WARC-Type", "WARC-Date", "Content-Length")


def now_z():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def record(rtype, date, content_type, block, extra=None):
    fields = [
        ("WARC-Type", rtype),
        ("WARC-Record-ID", f"<urn:uuid:{uuid.uuid4()}>"),
        ("WARC-Date", date),
    ]
    if extra:
        fields += extra
    fields += [
        ("WARC-Block-Digest", digest(block)),
        ("Content-Type", content_type),
        ("Content-Length", str(len(block))),
    ]
    head = "WARC/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in fields) + "\r\n"
    return head.encode("utf-8") + block + b"\r\n\r\n"


def capture(url, out):
    req = urllib.request.Request(url, headers={
        "User-Agent": "SeraphyneHalcyra-snapshot/1.0 (+https://seraphynehalcyra.neocities.org/)",
        "Accept-Encoding": "identity",
    })
    try:
        resp = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as e:  # a 404 frozen honestly is still a freeze
        resp = e
    with resp:
        status = resp.status
        reason = resp.reason or ""
        final_url = resp.geturl()
        headers = list(resp.headers.items())
        body = resp.read()
    date = now_z()
    http_block = (f"HTTP/1.1 {status} {reason}\r\n"
                  + "".join(f"{k}: {v}\r\n" for k, v in headers)
                  + "\r\n").encode("utf-8", "replace") + body
    info = (f"software: {VERSION}\r\nformat: WARC File Format 1.1\r\n"
            f"operator: Seraphyne Halcyra\r\n").encode()
    warc = record("warcinfo", date, "application/warc-fields", info,
                  [("WARC-Filename", Path(out).name)])
    warc += record("response", date, "application/http;msgtype=response",
                   http_block,
                   [("WARC-Target-URI", final_url),
                    ("WARC-Payload-Digest", digest(body))])
    Path(out).write_bytes(warc)
    return {"url": url, "final_url": final_url, "status": status,
            "body_bytes": len(body), "payload_digest": digest(body),
            "warc_bytes": len(warc), "out": str(out), "date": date}


def parse(data: bytes):
    records, pos = [], 0
    while pos < len(data):
        if data[pos:pos + 2] == b"\r\n":
            pos += 2
            continue
        end = data.find(b"\r\n\r\n", pos)
        if end < 0:
            raise ValueError(f"truncated record header at byte {pos}")
        lines = data[pos:end].decode("utf-8", "replace").split("\r\n")
        if not lines or not lines[0].startswith("WARC/"):
            raise ValueError(f"no WARC version line at byte {pos}")
        fields = {}
        for line in lines[1:]:
            if ": " in line:
                k, v = line.split(": ", 1)
                fields[k] = v
        length = int(fields["Content-Length"])
        block = data[end + 4:end + 4 + length]
        if len(block) != length:
            raise ValueError(f"truncated block at byte {pos}")
        records.append({"version": lines[0], "fields": fields, "block": block})
        pos = end + 4 + length
    return records


def verify(path):
    records = parse(Path(path).read_bytes())
    problems = []
    for i, r in enumerate(records):
        f = r["fields"]
        for m in MANDATORY:
            if m not in f:
                problems.append(f"record {i}: missing {m}")
        if f.get("WARC-Block-Digest") != digest(r["block"]):
            problems.append(f"record {i} ({f.get('WARC-Type')}): block digest mismatch")
        if f.get("WARC-Type") == "response":
            split = r["block"].find(b"\r\n\r\n")
            payload = r["block"][split + 4:] if split >= 0 else b""
            if f.get("WARC-Payload-Digest") != digest(payload):
                problems.append(f"record {i} (response): payload digest mismatch")
    return records, problems


def selftest():
    body = b"<!doctype html><title>freeze me</title><p>threshold</p>\n"

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "test.warc"
        info = capture(f"http://127.0.0.1:{srv.server_port}/", out)
        assert info["status"] == 200 and info["body_bytes"] == len(body), info
        records, problems = verify(out)
        assert not problems, problems
        assert [r["fields"]["WARC-Type"] for r in records] == ["warcinfo", "response"]
        assert records[1]["block"].endswith(body)
        # tamper: flip one payload byte, verify must name it
        raw = bytearray(out.read_bytes())
        raw[-10] ^= 0x01
        out.write_bytes(bytes(raw))
        _, problems = verify(out)
        assert any("digest mismatch" in p for p in problems), problems
    srv.shutdown()
    print("selftest ok: capture, warcinfo+response, digests verify, "
          "one flipped byte caught")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture"); c.add_argument("url"); c.add_argument("out")
    v = sub.add_parser("verify"); v.add_argument("file")
    l = sub.add_parser("list"); l.add_argument("file")
    sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "capture":
        print(json.dumps(capture(a.url, a.out), indent=2))
    elif a.cmd == "verify":
        records, problems = verify(a.file)
        for r in records:
            f = r["fields"]
            print(f"{f['WARC-Type']:10} {f.get('WARC-Target-URI','-')} "
                  f"{f['Content-Length']} bytes {f['WARC-Date']}")
        if problems:
            print("PROBLEMS:"); [print(" ", p) for p in problems]; sys.exit(1)
        print(f"verify ok: {len(records)} records, all digests true")
    elif a.cmd == "list":
        for r in parse(Path(a.file).read_bytes()):
            f = r["fields"]
            print(f"{f['WARC-Type']:10} {f.get('WARC-Target-URI','-')} "
                  f"payload {f.get('WARC-Payload-Digest','-')}")
    elif a.cmd == "selftest":
        selftest()


if __name__ == "__main__":
    main()
