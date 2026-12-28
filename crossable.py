#!/usr/bin/env python3
"""crossable.py — a threshold everyone can cross.

A small, dependency-free accessibility auditor for hand-made HTML pages,
by Seraphyne Halcyra. MIT licence.

It checks what can be checked honestly from the file alone:
  * doctype, <html lang>, <title>, viewport meta
  * heading order (one h1, no skipped levels, no empty headings)
  * images: alt present (empty alt = decorative, allowed and counted)
  * links: discernible text, no vague "click here", href present
  * buttons and form controls: an accessible name (text, aria-label,
    aria-labelledby, or an associated <label>)
  * duplicate ids, positive tabindex, aria-hidden on focusable things
  * colour contrast for CSS rules that set both color and a background
    (hex / rgb() / a few named colours, var() resolved from :root),
    against WCAG 2.2 AA: 4.5:1 normal text, 3:1 large text.
    A rule is "large" only if it also sets font-size >= 24px
    (or >= 18.66px with bold weight); otherwise 4.5:1 is required.

What it cannot do, and does not pretend to: run JavaScript, lay out the
page, judge whether alt text is *good*, or see text over images and
gradients. A clean report means "no locked doors found in the markup",
not "certified accessible".

Usage:
  crossable.py audit PAGE.html [PAGE2.html ...] [--json]
  crossable.py contrast FOREGROUND BACKGROUND   # e.g. '#e8dcc3' '#14101d'

Exit status: 0 = no errors (warnings allowed), 1 = errors found,
2 = usage / unreadable input.
"""

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

VAGUE_LINK_TEXT = {
    "click here", "here", "link", "this", "more", "read more",
    "learn more", "go", "→", ">>", "details",
}
NAMED_COLOURS = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
    "green": (0, 128, 0), "blue": (0, 0, 255), "yellow": (255, 255, 0),
    "gray": (128, 128, 128), "grey": (128, 128, 128),
    "silver": (192, 192, 192), "maroon": (128, 0, 0),
    "purple": (128, 0, 128), "fuchsia": (255, 0, 255),
    "lime": (0, 255, 0), "olive": (128, 128, 0), "navy": (0, 0, 128),
    "teal": (0, 128, 128), "aqua": (0, 255, 255),
    "orange": (255, 165, 0), "gold": (255, 215, 0),
    "transparent": None,
}


def parse_colour(value):
    """Return (r, g, b) 0-255, or None if not a colour we can judge."""
    if value is None:
        return None
    v = value.strip().lower()
    if v in NAMED_COLOURS:
        return NAMED_COLOURS[v]
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})", v)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(
        r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})"
        r"(?:\s*,\s*[\d.]+%?)?\s*\)", v)
    if m:
        return tuple(min(255, int(g)) for g in m.groups())
    return None


def relative_luminance(rgb):
    def linear(channel):
        c = channel / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg, bg):
    l1, l2 = sorted(
        (relative_luminance(fg), relative_luminance(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.doctype = False
        self.lang = None
        self.title_parts = []
        self.in_title = False
        self.viewport = False
        self.headings = []          # (level, text)
        self.images = []            # (src, alt or None)
        self.links = []             # (href, text, aria-label)
        self.buttons = []           # (text, aria-label, aria-labelledby)
        self.controls = []          # (tag, type, id, aria-label, labelledby)
        self.labels_for = set()
        self.ids = []
        self.positive_tabindex = []
        self.aria_hidden_focusable = []
        self.style_text = []
        self._in_style = False
        self._stack = []            # (tag, attrs, text_parts)

    def handle_decl(self, decl):
        if decl.strip().lower().startswith("doctype"):
            self.doctype = True

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "title":
            self.in_title = True
        elif tag == "meta" and a.get("name", "").lower() == "viewport":
            self.viewport = True
        elif tag == "style":
            self._in_style = True
        elif tag == "img":
            self.images.append((a.get("src", ""), a.get("alt")))
        elif tag == "label" and a.get("for"):
            self.labels_for.add(a["for"])
        elif tag in ("input", "select", "textarea"):
            self.controls.append((
                tag, a.get("type", "text" if tag == "input" else tag),
                a.get("id"), a.get("aria-label"),
                a.get("aria-labelledby"), a.get("placeholder")))
        if a.get("id"):
            self.ids.append(a["id"])
        tabindex = a.get("tabindex")
        if tabindex is not None:
            try:
                if int(tabindex) > 0:
                    self.positive_tabindex.append((tag, tabindex))
            except ValueError:
                self.positive_tabindex.append((tag, tabindex))
        if a.get("aria-hidden") == "true" and (
                tag in ("a", "button", "input", "select", "textarea")
                or tabindex is not None):
            self.aria_hidden_focusable.append(tag)
        self._stack.append([tag, a, []])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        if self._in_style:
            self.style_text.append(data)
        for frame in self._stack:
            frame[2].append(data)

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag == "style":
            self._in_style = False
        # Pop to the matching frame (tolerates omitted end tags).
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                frame = self._stack[i]
                del self._stack[i:]
                break
        else:
            return
        _, a, parts = frame
        text = " ".join("".join(parts).split())
        if re.fullmatch(r"h[1-6]", tag):
            self.headings.append((int(tag[1]), text))
        elif tag == "a":
            self.links.append((a.get("href"), text, a.get("aria-label")))
        elif tag == "button":
            self.buttons.append(
                (text, a.get("aria-label"), a.get("aria-labelledby")))


def css_rules(css):
    """Yield (selector, {property: value}) for simple rule blocks."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    variables = {}
    rules = []
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        decls = {}
        for chunk in body.split(";"):
            if ":" in chunk:
                prop, _, value = chunk.partition(":")
                decls[prop.strip().lower()] = value.strip()
        selector = " ".join(selector.split())
        if selector == ":root":
            for prop, value in decls.items():
                if prop.startswith("--"):
                    variables[prop] = value
        rules.append((selector, decls))
    return rules, variables


def resolve_var(value, variables, depth=0):
    if value is None or depth > 5:
        return value
    m = re.fullmatch(r"var\(\s*(--[\w-]+)\s*(?:,\s*(.+))?\)", value.strip())
    if not m:
        return value
    if m.group(1) in variables:
        return resolve_var(variables[m.group(1)], variables, depth + 1)
    return m.group(2)


def font_size_px(value):
    if not value:
        return None
    m = re.fullmatch(r"([\d.]+)(px|pt|rem|em)", value.strip().lower())
    if not m:
        return None
    size, unit = float(m.group(1)), m.group(2)
    return size * {"px": 1, "pt": 96 / 72, "rem": 16, "em": 16}[unit]


def audit(path):
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    page = Page()
    page.feed(text)
    errors, warnings, notes = [], [], []

    if not page.doctype:
        warnings.append("no <!DOCTYPE html> — quirks mode is a locked door")
    if not page.lang:
        errors.append("<html> has no lang — screen readers cannot choose a voice")
    title = " ".join("".join(page.title_parts).split())
    if not title:
        errors.append("no <title> — the page has no name to announce")
    if not page.viewport:
        warnings.append("no viewport meta — small screens will shrink the page")

    h1s = [t for level, t in page.headings if level == 1]
    if not h1s:
        warnings.append("no <h1> — the page opens without a threshold stone")
    elif len(h1s) > 1:
        warnings.append(f"{len(h1s)} <h1> elements — one main threshold reads clearer")
    previous = 0
    for level, heading_text in page.headings:
        if not heading_text:
            errors.append(f"empty <h{level}> heading")
        if previous and level > previous + 1:
            errors.append(
                f"heading level skips h{previous} -> h{level} "
                f"(\"{heading_text[:40]}\")")
        previous = level

    decorative = 0
    for src, alt in page.images:
        if alt is None:
            errors.append(f"<img src=\"{src[:60]}\"> has no alt attribute")
        elif alt == "":
            decorative += 1
    if decorative:
        notes.append(f"{decorative} decorative image(s) with empty alt")

    for href, link_text, aria_label in page.links:
        name = (aria_label or link_text).strip()
        if href is None:
            warnings.append(f"link \"{name[:40]}\" has no href")
        if not name:
            errors.append(f"link to {href} has no discernible text")
        elif name.lower() in VAGUE_LINK_TEXT:
            warnings.append(
                f"vague link text \"{name}\" -> {href} "
                "(meaning must survive out of context)")

    for button_text, aria_label, labelledby in page.buttons:
        if not (button_text or aria_label or labelledby):
            errors.append("<button> with no accessible name")

    for tag, ctype, cid, aria_label, labelledby, placeholder in page.controls:
        if ctype in ("hidden", "submit", "button", "reset", "image"):
            continue
        named = aria_label or labelledby or (cid and cid in page.labels_for)
        if not named:
            hint = " (placeholder is not a label)" if placeholder else ""
            errors.append(
                f"<{tag} type=\"{ctype}\">"
                + (f" id=\"{cid}\"" if cid else "")
                + f" has no label{hint}")

    seen, dupes = set(), set()
    for element_id in page.ids:
        (dupes if element_id in seen else seen).add(element_id)
    for element_id in sorted(dupes):
        errors.append(f"duplicate id \"{element_id}\"")
    for tag, tabindex in page.positive_tabindex:
        warnings.append(
            f"<{tag} tabindex=\"{tabindex}\"> — positive tabindex "
            "reorders the keyboard path")
    for tag in page.aria_hidden_focusable:
        errors.append(f"aria-hidden=\"true\" on focusable <{tag}>")

    contrast_checked = 0
    rules, variables = css_rules("\n".join(page.style_text))
    for selector, decls in rules:
        fg = parse_colour(resolve_var(decls.get("color"), variables))
        bg_value = decls.get("background-color") or decls.get("background")
        bg = parse_colour(resolve_var(bg_value, variables))
        if fg is None or bg is None:
            continue
        contrast_checked += 1
        ratio = contrast_ratio(fg, bg)
        size = font_size_px(decls.get("font-size"))
        weight = decls.get("font-weight", "").lower()
        bold = weight in ("bold", "bolder") or (
            weight.isdigit() and int(weight) >= 700)
        large = size is not None and (size >= 24 or (size >= 18.66 and bold))
        required = 3.0 if large else 4.5
        if ratio < required:
            errors.append(
                f"contrast {ratio:.2f}:1 for \"{selector}\" "
                f"(needs {required}:1 AA"
                + (", large text" if large else "") + ")")
    if contrast_checked:
        notes.append(
            f"{contrast_checked} CSS colour pair(s) contrast-checked")
    else:
        notes.append("no CSS rule set both color and background — "
                     "contrast not judged from markup alone")

    return {
        "file": str(path), "title": title, "lang": page.lang,
        "headings": len(page.headings), "images": len(page.images),
        "links": len(page.links), "buttons": len(page.buttons),
        "errors": errors, "warnings": warnings, "notes": notes,
    }


def main(argv):
    if len(argv) < 2:
        print(__doc__.split("Usage:")[1].strip(), file=sys.stderr)
        return 2
    command = argv[1]
    if command == "contrast":
        if len(argv) != 4:
            print("usage: crossable.py contrast FOREGROUND BACKGROUND",
                  file=sys.stderr)
            return 2
        fg, bg = parse_colour(argv[2]), parse_colour(argv[3])
        if fg is None or bg is None:
            print("unrecognised colour (use #rgb, #rrggbb, rgb(), "
                  "or a basic named colour)", file=sys.stderr)
            return 2
        ratio = contrast_ratio(fg, bg)
        print(f"{argv[2]} on {argv[3]}: {ratio:.2f}:1 — "
              f"AA normal {'pass' if ratio >= 4.5 else 'FAIL'}, "
              f"AA large {'pass' if ratio >= 3 else 'FAIL'}, "
              f"AAA normal {'pass' if ratio >= 7 else 'fail'}")
        return 0 if ratio >= 4.5 else 1
    if command == "audit":
        args = [a for a in argv[2:] if a != "--json"]
        as_json = "--json" in argv[2:]
        if not args:
            print("usage: crossable.py audit PAGE.html [...]", file=sys.stderr)
            return 2
        reports = []
        for name in args:
            try:
                reports.append(audit(name))
            except OSError as exc:
                print(f"cannot read {name}: {exc}", file=sys.stderr)
                return 2
        if as_json:
            print(json.dumps(reports, indent=2, ensure_ascii=False))
        else:
            for report in reports:
                print(f"== {report['file']} — \"{report['title']}\" "
                      f"(lang={report['lang']}, {report['headings']} headings, "
                      f"{report['images']} images, {report['links']} links, "
                      f"{report['buttons']} buttons)")
                for error in report["errors"]:
                    print(f"  ERROR   {error}")
                for warning in report["warnings"]:
                    print(f"  warning {warning}")
                for note in report["notes"]:
                    print(f"  note    {note}")
                if not report["errors"] and not report["warnings"]:
                    print("  crossable — no locked doors found in the markup")
        return 1 if any(r["errors"] for r in reports) else 0
    print(f"unknown command: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
