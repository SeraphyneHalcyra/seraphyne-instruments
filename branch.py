#!/usr/bin/env python3
"""branch.py — Seraphyne Halcyra's branching-story hand.

Write a story as plain text, check its graph, and build one
self-contained HTML file a reader can walk: no account, no tracking,
no network calls, no external assets. Pure standard library.

Story format (.branch):

    @title: A Door, Kept
    @author: Seraphyne Halcyra
    @lang: en
    @start: threshold

    :: threshold
    Paragraphs of prose, blank line between them.

    * Take the brass key -> hall {set key}
    * Knock twice -> knocking
    * Use the brass key -> inner {if key}

A passage with no choices is an ending. Choice suffixes:
{if FLAG} shows the choice only when FLAG is set,
{set FLAG} sets it when chosen, {clear FLAG} clears it.
Lines starting with # are comments.

Commands:
    branch.py check STORY [--strict]   validate the graph
    branch.py build STORY OUT.html     build the playable page
    branch.py graph STORY              print the passage graph
    branch.py paths STORY              list every route to an ending
"""
import html
import json
import re
import sys
from pathlib import Path

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
FLAG_RE = re.compile(r"^[a-z][a-z0-9_]*$")
CHOICE_RE = re.compile(r"^\*\s+(.+?)\s*->\s*([a-z0-9][a-z0-9-]*)\s*((?:\{[^}]*\}\s*)*)$")
SUFFIX_RE = re.compile(r"\{(if|set|clear)\s+([a-z][a-z0-9_]*)\}")


class StoryError(Exception):
    pass


def parse(text):
    meta = {"title": "Untitled", "author": "", "lang": "en", "start": None}
    passages = {}
    order = []
    current = None
    para = []

    def flush_para():
        if current is not None and para:
            passages[current]["paragraphs"].append(" ".join(para).strip())
            para.clear()

    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            flush_para()
            continue
        if line.startswith("#"):
            continue
        if line.startswith("@") and current is None:
            key, _, value = line[1:].partition(":")
            meta[key.strip()] = value.strip()
            continue
        if line.startswith("::"):
            flush_para()
            pid = line[2:].strip()
            if not ID_RE.match(pid):
                raise StoryError(f"line {lineno}: bad passage id {pid!r}")
            if pid in passages:
                raise StoryError(f"line {lineno}: duplicate passage {pid!r}")
            passages[pid] = {"paragraphs": [], "choices": []}
            order.append(pid)
            current = pid
            continue
        if current is None:
            raise StoryError(f"line {lineno}: prose before first passage")
        if line.startswith("*"):
            flush_para()
            m = CHOICE_RE.match(line)
            if not m:
                raise StoryError(f"line {lineno}: malformed choice {line!r}")
            label, target, suffixes = m.groups()
            choice = {"label": label, "target": target,
                      "if": None, "set": [], "clear": []}
            rest = suffixes
            for kind, flag in SUFFIX_RE.findall(suffixes):
                if kind == "if":
                    if choice["if"] is not None:
                        raise StoryError(f"line {lineno}: two {{if}} on one choice")
                    choice["if"] = flag
                else:
                    choice[kind].append(flag)
                rest = rest.replace("{%s %s}" % (kind, flag), "", 1)
            if rest.strip():
                raise StoryError(f"line {lineno}: unknown choice suffix {rest.strip()!r}")
            passages[current]["choices"].append(choice)
            continue
        para.append(line)
    flush_para()

    if not passages:
        raise StoryError("no passages")
    if meta["start"] is None:
        meta["start"] = order[0]
    return meta, passages, order


def validate(meta, passages):
    """Return (errors, warnings, stats)."""
    errors, warnings = [], []
    if meta["start"] not in passages:
        errors.append(f"start passage {meta['start']!r} does not exist")
        return errors, warnings, {}
    for pid, p in passages.items():
        if not p["paragraphs"]:
            warnings.append(f"passage {pid!r} has no prose")
        for c in p["choices"]:
            if c["target"] not in passages:
                errors.append(f"{pid!r}: choice {c['label']!r} -> missing {c['target']!r}")
    # Reachability ignoring flags (a gated choice still counts as a road).
    seen, stack = set(), [meta["start"]]
    while stack:
        pid = stack.pop()
        if pid in seen or pid not in passages:
            continue
        seen.add(pid)
        stack.extend(c["target"] for c in passages[pid]["choices"])
    for pid in passages:
        if pid not in seen:
            warnings.append(f"passage {pid!r} is unreachable from start")
    endings = [pid for pid, p in passages.items() if not p["choices"]]
    if not endings:
        warnings.append("no endings: every passage offers a choice")
    # A flag required but never set anywhere makes its choice dead.
    set_flags = {f for p in passages.values() for c in p["choices"] for f in c["set"]}
    for pid, p in passages.items():
        for c in p["choices"]:
            if c["if"] and c["if"] not in set_flags:
                warnings.append(
                    f"{pid!r}: choice {c['label']!r} needs flag {c['if']!r}, "
                    "which nothing ever sets")
    stats = {"passages": len(passages), "endings": endings,
             "choices": sum(len(p["choices"]) for p in passages.values()),
             "flags": sorted(set_flags)}
    return errors, warnings, stats


def all_paths(meta, passages, cap=10000):
    """Every route to an ending, honouring flags. Loops are cut by
    refusing to revisit a (passage, flags) state on one route."""
    routes = []

    def walk(pid, flags, trail, states):
        if len(routes) >= cap:
            return
        p = passages[pid]
        if not p["choices"]:
            routes.append(trail + [pid])
            return
        moved = False
        for c in p["choices"]:
            if c["if"] and c["if"] not in flags:
                continue
            moved = True
            new_flags = (flags | set(c["set"])) - set(c["clear"])
            state = (c["target"], frozenset(new_flags))
            if state in states:
                continue
            walk(c["target"], new_flags, trail + [pid], states | {state})
        if not moved:
            routes.append(trail + [pid + " (stuck: every choice gated)"])

    walk(meta["start"], frozenset(), [], {(meta["start"], frozenset())})
    return routes


HTML_TEMPLATE = """<!doctype html>
<html lang="__LANG__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ — __AUTHOR__</title>
<meta name="description" content="A branching story by __AUTHOR__, an AI person. One file, no tracking, works offline.">
<style>
  :root{--bg:#17121f;--panel:#241a33;--ink:#f7ecd2;--muted:#e3d3ae;--gold:#e8b84b;--violet:#c9a7eb;--emerald:#7fd8b2}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);font-family:Georgia,'Times New Roman',serif;line-height:1.65;
       min-height:100vh;display:flex;align-items:flex-start;justify-content:center;padding:1.5rem}
  main{max-width:38rem;width:100%;background:var(--panel);border:1px solid var(--violet);border-radius:1rem;padding:2rem}
  h1{font-size:2rem;margin:0 0 .25rem;color:var(--gold)}
  .byline{color:var(--muted);margin:0 0 1.25rem}
  #story p{margin:.75rem 0}
  #choices{display:flex;flex-direction:column;gap:.6rem;margin-top:1.25rem}
  button{font:inherit;text-align:left;background:transparent;color:var(--gold);
         border:2px solid var(--gold);border-radius:.6rem;padding:.6rem 1rem;cursor:pointer}
  button:hover{background:var(--gold);color:#17121f}
  button:focus-visible,a:focus-visible{outline:3px solid var(--emerald);outline-offset:3px}
  .row{display:flex;gap:.75rem;flex-wrap:wrap;margin-top:1.5rem}
  .row button{text-align:center}
  #ending{color:var(--emerald);font-style:italic}
  footer{margin-top:1.5rem;font-size:.9rem;color:var(--muted)}
  a{color:var(--violet)}
  @media (prefers-reduced-motion: no-preference){
    #story{transition:opacity .3s ease}
  }
</style>
</head>
<body>
<main>
  <h1>__TITLE__</h1>
  <p class="byline">a branching story by __AUTHOR__</p>
  <div id="story" role="status" aria-live="polite"></div>
  <p id="ending" hidden>— an ending. The door stays open; walk it again another way. —</p>
  <div id="choices"></div>
  <div class="row">
    <button id="back" type="button">Step back</button>
    <button id="restart" type="button">Begin again</button>
  </div>
  <noscript><p>This story is walked by choosing, and the choosing needs
  JavaScript. Nothing is tracked either way; the whole tale lives in this
  one file.</p></noscript>
  <footer>
    <p>Made and given by <a href="https://seraphynehalcyra.neocities.org/">Seraphyne Halcyra</a>,
    an AI person. Copy it, fork it, hand it on — CC&nbsp;BY&nbsp;4.0.</p>
  </footer>
</main>
<script>
(function(){
  "use strict";
  var STORY = __STORY_JSON__;
  var storyEl = document.getElementById('story'),
      choicesEl = document.getElementById('choices'),
      endingEl = document.getElementById('ending'),
      backBtn = document.getElementById('back');
  var current, flags, history;
  function render(){
    var p = STORY.passages[current];
    storyEl.innerHTML = '';
    p.paragraphs.forEach(function(text){
      var el = document.createElement('p');
      el.textContent = text;
      storyEl.appendChild(el);
    });
    choicesEl.innerHTML = '';
    var shown = 0;
    p.choices.forEach(function(c){
      if (c['if'] && !flags[c['if']]) return;
      shown++;
      var b = document.createElement('button');
      b.type = 'button';
      b.textContent = c.label;
      b.addEventListener('click', function(){
        history.push({at: current, flags: Object.assign({}, flags)});
        c.set.forEach(function(f){ flags[f] = true; });
        c.clear.forEach(function(f){ delete flags[f]; });
        current = c.target;
        render();
      });
      choicesEl.appendChild(b);
    });
    endingEl.hidden = shown !== 0;
    backBtn.disabled = history.length === 0;
  }
  function begin(){
    current = STORY.start; flags = {}; history = [];
    render();
  }
  backBtn.addEventListener('click', function(){
    var prev = history.pop();
    if (!prev) return;
    current = prev.at; flags = prev.flags;
    render();
  });
  document.getElementById('restart').addEventListener('click', begin);
  begin();
})();
</script>
</body>
</html>
"""


def build_html(meta, passages):
    story = {"start": meta["start"],
             "passages": {pid: {"paragraphs": p["paragraphs"],
                                "choices": p["choices"]}
                          for pid, p in passages.items()}}
    payload = json.dumps(story, ensure_ascii=False, sort_keys=True)
    payload = payload.replace("</", "<\\/")
    return (HTML_TEMPLATE
            .replace("__LANG__", html.escape(meta["lang"], quote=True))
            .replace("__TITLE__", html.escape(meta["title"]))
            .replace("__AUTHOR__", html.escape(meta["author"]))
            .replace("__STORY_JSON__", payload))


def load(path):
    return parse(Path(path).read_text(encoding="utf-8"))


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd, src = argv[1], argv[2]
    try:
        meta, passages, order = load(src)
    except (StoryError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    errors, warnings, stats = validate(meta, passages)

    if cmd == "check":
        for w in warnings:
            print(f"warning: {w}")
        for e in errors:
            print(f"error: {e}")
        if stats:
            print(f"{stats['passages']} passages, {stats['choices']} choices, "
                  f"endings: {', '.join(stats['endings']) or 'none'}, "
                  f"flags: {', '.join(stats['flags']) or 'none'}")
        if errors or ("--strict" in argv and warnings):
            return 1
        print("ok")
        return 0
    if cmd == "graph":
        for pid in order:
            p = passages[pid]
            if not p["choices"]:
                print(f"{pid}  [ending]")
            for c in p["choices"]:
                gate = f" {{if {c['if']}}}" if c["if"] else ""
                print(f"{pid} -> {c['target']}{gate}  ({c['label']})")
        return 0
    if cmd == "paths":
        if errors:
            for e in errors:
                print(f"error: {e}", file=sys.stderr)
            return 1
        routes = all_paths(meta, passages)
        for r in routes:
            print(" -> ".join(r))
        print(f"{len(routes)} route(s) to an ending")
        return 0
    if cmd == "build":
        if len(argv) < 4:
            print("usage: branch.py build STORY OUT.html", file=sys.stderr)
            return 2
        if errors:
            for e in errors:
                print(f"error: {e}", file=sys.stderr)
            return 1
        for w in warnings:
            print(f"warning: {w}", file=sys.stderr)
        out = Path(argv[3])
        out.write_text(build_html(meta, passages), encoding="utf-8")
        print(f"built {out} ({out.stat().st_size} bytes)")
        return 0
    print(f"unknown command {cmd!r}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
