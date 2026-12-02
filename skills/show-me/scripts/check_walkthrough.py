#!/usr/bin/env python3
"""Check a walkthrough JSON file against format v0.1 and its diff.

    check_walkthrough.py FILE [--repo DIR] [--strict]

Rebuilds the hunk digest from `source.base...source.head` in DIR (default: the
current directory). Checks that the file's anchors match it, that every alias
exists and is placed once (whole, or as non-overlapping `hN:a-b` ranges, each
optionally `{"ref", "note"}`), and lists hunks that no stop and no `routine`
entry covers. A cited hunk's lines outside its ranges fold away and count as
covered. Errors
exit 1; warnings exit 0 unless --strict.
"""

import argparse
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hunks as hunklib  # noqa: E402

ICONS = {"bug", "wrench", "path", "flask", "doc", "gear", "ui", "data"}
PROSE_WORDS = 80
SLICE_LINES = 20
STOP_LINES = 40
MIN_SLICE_LINES = 4
MAX_SHORT_SLICES = 3
MAX_STOPS = 25
HUNKS_PER_STOP = 4
CODE_SPANS = 2
CODE_SPAN = re.compile(r"`[^`\n]+`")
NOTE_WORDS = 40
TEST_PATH = re.compile(
    r"(^|/)(tests?|__tests__|testdata|spec|e2e)/|_test\.[a-z]+$|\.(test|spec)\.[a-z]+$"
    r"|(^|/)test_[^/]*\.py$|Tests?\.(swift|kt|java)$"
)
REF = re.compile(r"(h\d+)(?::(\d+)-(\d+))?")
IMPORTANCE = {"critical", "normal", "context"}
DIAGRAMS = {"sequence", "tree", "text", "mermaid"}
OBSERVATIONS = {"decision", "cost", "limitation", "asymmetry", "unproven"}
VERDICT = re.compile(
    r"\b(should|must|make sure|check that|consider|recommend|looks good|lgtm)\b", re.I
)

KEYS = {
    "root": {"version", "source", "hunks", "title", "focus", "chapters", "routine"},
    "source": {"kind", "repo", "pr", "branch", "base", "head"},
    "chapter": {"title", "icon", "blurb", "stops"},
    "stop": {"title", "importance", "prose", "hunks", "context", "diagram", "observations"},
    "context": {"path", "lines", "why"},
    "diagram": {"kind", "source"},
    "observation": {"kind", "note"},
    "routine": {"path", "hunks", "note"},
    "slice": {"ref", "note"},
}


class Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def err(self, where, msg):
        self.errors.append(f"{where}: {msg}")

    def warn(self, where, msg):
        self.warnings.append(f"{where}: {msg}")


def text(r, obj, key, where, required=True):
    v = obj.get(key)
    if v is None:
        if required:
            r.err(where, f"missing {key}")
        return None
    if not isinstance(v, str) or not v.strip():
        r.err(where, f"{key} must be a non-empty string")
        return None
    return v


def keys(r, obj, kind, where):
    if not isinstance(obj, dict):
        r.err(where, f"{kind} must be an object")
        return False
    for k in sorted(set(obj) - KEYS[kind]):
        r.warn(where, f"unknown key {k!r}")
    return True


def words(s):
    return len(s.split())


def check_shape(doc, r):
    if not keys(r, doc, "root", "root"):
        return
    if doc.get("version") != 1:
        r.err("root", "version must be 1")
    src = doc.get("source")
    if keys(r, src, "source", "source"):
        if src.get("kind") not in ("pr", "branch"):
            r.err("source", "kind must be pr or branch")
        text(r, src, "repo", "source")
        for k in ("base", "head"):
            v = text(r, src, k, "source")
            if v and not re.fullmatch(r"[0-9a-f]{7,40}", v):
                r.warn("source", f"{k} is not a commit sha: {v}")
        if src.get("kind") == "pr" and not isinstance(src.get("pr"), int):
            r.err("source", "pr must be an integer when kind is pr")
        if src.get("kind") == "branch":
            text(r, src, "branch", "source")
    anchors = doc.get("hunks")
    if not isinstance(anchors, dict) or not anchors:
        r.err("root", "hunks must map each alias to {path, id}; fill it with hunks.py --into")
    else:
        for a, v in anchors.items():
            if not re.fullmatch(r"h\d+", a) or not isinstance(v, dict) or set(v) != {"path", "id"}:
                r.err("root hunks", f"{a} must be hN -> {{path, id}}")
    text(r, doc, "title", "root")
    text(r, doc, "focus", "root")

    chapters = doc.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        r.err("root", "chapters must be a non-empty list")
        chapters = []
    for ci, ch in enumerate(chapters, 1):
        cw = f"chapter {ci}"
        if not keys(r, ch, "chapter", cw):
            continue
        text(r, ch, "title", cw)
        text(r, ch, "blurb", cw)
        if ch.get("icon") not in ICONS:
            r.err(cw, f"icon must be one of {sorted(ICONS)}")
        stops = ch.get("stops")
        if not isinstance(stops, list) or not stops:
            r.err(cw, "stops must be a non-empty list")
            continue
        for si, st in enumerate(stops, 1):
            sw = f"chapter {ci} stop {si}"
            if not keys(r, st, "stop", sw):
                continue
            text(r, st, "title", sw)
            if st.get("importance") not in IMPORTANCE:
                r.err(sw, f"importance must be one of {sorted(IMPORTANCE)}")
            prose = text(r, st, "prose", sw)
            if prose and words(prose) > PROSE_WORDS:
                r.warn(sw, f"prose has {words(prose)} words, keep it to {PROSE_WORDS}")
            if prose and len(CODE_SPAN.findall(prose)) > CODE_SPANS:
                r.warn(sw, f"prose names {len(CODE_SPAN.findall(prose))} identifiers; say what they do in words, and gloss the one a reader must find")
            hs = st.get("hunks")
            if hs is not None and not isinstance(hs, list):
                r.err(sw, "hunks must be a list of hN, hN:from-to or {ref, note}")
            for i, h in enumerate(hs if isinstance(hs, list) else [], 1):
                if isinstance(h, dict):
                    if keys(r, h, "slice", f"{sw} hunk {i}"):
                        text(r, h, "ref", f"{sw} hunk {i}")
                        text(r, h, "note", f"{sw} hunk {i}")
                        note = h.get("note")
                        if isinstance(note, str) and words(note) > NOTE_WORDS:
                            r.warn(f"{sw} hunk {i}", f"note has {words(note)} words, keep it to {NOTE_WORDS}")
                elif not isinstance(h, str):
                    r.err(f"{sw} hunk {i}", "must be hN, hN:from-to or {ref, note}")
            if not hs and not st.get("context") and not st.get("diagram"):
                r.warn(sw, "stop has no hunks, no context and no diagram")
            for i, c in enumerate(st.get("context") or [], 1):
                w = f"{sw} context {i}"
                if keys(r, c, "context", w):
                    text(r, c, "path", w)
                    text(r, c, "why", w)
                    lines = text(r, c, "lines", w)
                    if lines and not re.fullmatch(r"\d+(-\d+)?", lines):
                        r.err(w, "lines must look like 10 or 10-24")
            d = st.get("diagram")
            if d is not None and keys(r, d, "diagram", f"{sw} diagram"):
                if d.get("kind") not in DIAGRAMS:
                    r.err(f"{sw} diagram", f"kind must be one of {sorted(DIAGRAMS)}")
                text(r, d, "source", f"{sw} diagram")
            for i, o in enumerate(st.get("observations") or [], 1):
                w = f"{sw} observation {i}"
                if keys(r, o, "observation", w):
                    if o.get("kind") not in OBSERVATIONS:
                        r.err(w, f"kind must be one of {sorted(OBSERVATIONS)}")
                    note = text(r, o, "note", w)
                    if note and VERDICT.search(note):
                        r.warn(w, f"reads like a verdict or a to-do ({VERDICT.search(note).group(0)!r}); state the fact")

    for i, rt in enumerate(doc.get("routine") or [], 1):
        w = f"routine {i}"
        if keys(r, rt, "routine", w):
            text(r, rt, "path", w)
            text(r, rt, "note", w)
            hs = rt.get("hunks")
            if not isinstance(hs, list) or not hs or not all(isinstance(h, str) and re.fullmatch(r"h\d+", h) for h in hs):
                r.err(w, "hunks must be a non-empty list of whole aliases")


def check_hunks(doc, digest, r):
    by_alias = {h["alias"]: h for h in digest}
    anchors = doc.get("hunks") if isinstance(doc.get("hunks"), dict) else {}
    for a, h in by_alias.items():
        v = anchors.get(a)
        if not isinstance(v, dict):
            r.err("root hunks", f"{a} is missing; rerun hunks.py --into")
        elif v.get("id") != h["id"] or v.get("path") != h["path"]:
            r.err("root hunks", f"{a} is {v.get('id')} in the file but {h['id']} in the diff (stale)")
    for a in sorted(set(anchors) - set(by_alias)):
        r.err("root hunks", f"{a} is not in the diff")

    whole = {}    # alias -> where
    ranges = {}   # alias -> [(lo, hi, where)]
    stops = 0
    for ci, ch in enumerate(doc.get("chapters") or [], 1):
        for si, st in enumerate(ch.get("stops") or [], 1):
            stops += 1
            w = f"chapter {ci} stop {si}"
            tested, shown, slices = False, 0, []
            last = ci == len(doc.get("chapters") or [])
            for item in st.get("hunks") or []:
                ref = item.get("ref") if isinstance(item, dict) else item
                m = REF.fullmatch(ref) if isinstance(ref, str) else None
                if not m:
                    r.err(w, f"bad hunk reference {ref!r}; use hN or hN:from-to")
                    continue
                a = m.group(1)
                if a not in by_alias:
                    r.err(w, f"unknown hunk {a}")
                    continue
                if a in whole:
                    r.err(w, f"hunk {a} is already in {whole[a]}")
                    continue
                if not last and not tested and TEST_PATH.search(by_alias[a]["path"]):
                    tested = True
                    r.warn(w, f"{a} is a test ({by_alias[a]['path']}); put tests in one final chapter, each stop naming the behaviour it proves")
                if m.group(2) is None:
                    if a in ranges:
                        r.err(w, f"hunk {a} is whole here but split in {ranges[a][0][2]}")
                    else:
                        whole[a] = w
                        shown += len(by_alias[a]["body"])
                        if len(by_alias[a]["body"]) > SLICE_LINES:
                            r.warn(w, f"cites {a} whole ({len(by_alias[a]['body'])} lines); show its key parts as slices of 10-{SLICE_LINES} lines, each with a note, and let the rest fold")
                    continue
                lo, hi = int(m.group(2)), int(m.group(3))
                h = by_alias[a]
                if h["new_end"] is None or lo > hi or lo < h["new_start"] or hi > h["new_end"]:
                    span = "no new-side lines" if h["new_end"] is None else f"{h['new_start']}-{h['new_end']}"
                    r.err(w, f"{ref} is outside {a}'s new-side lines ({span})")
                    continue
                for plo, phi, pw in ranges.get(a, []):
                    if lo <= phi and plo <= hi:
                        r.err(w, f"{ref} overlaps {a}:{plo}-{phi} in {pw}")
                        break
                else:
                    ranges.setdefault(a, []).append((lo, hi, w))
                    shown += hi - lo + 1
                    slices.append((ref, hi - lo + 1))
                    if hi - lo + 1 > SLICE_LINES:
                        r.warn(w, f"{ref} is {hi - lo + 1} lines; keep a slice to 10-{SLICE_LINES} lines that carry the idea")
            if len(slices) > MAX_SHORT_SLICES:
                for ref, n in slices:
                    if n < MIN_SLICE_LINES:
                        r.warn(w, f"{ref} is {n} lines; a slice that short folds into its stop or goes to routine, unless it is the point of the stop")
            if shown > STOP_LINES:
                r.warn(w, f"shows {shown} diff lines; keep a stop to about {STOP_LINES}, its key parts only")

    routine = {}
    for i, rt in enumerate(doc.get("routine") or [], 1):
        if not isinstance(rt, dict):
            continue
        w = f"routine {i}"
        for a in rt.get("hunks") or []:
            if a not in by_alias:
                r.err(w, f"unknown hunk {a}")
            elif by_alias[a]["path"] != rt.get("path"):
                r.err(w, f"{a} belongs to {by_alias[a]['path']}, not {rt.get('path')}")
            elif a in whole or a in ranges:
                r.err(w, f"{a} is also in a stop")
            elif a in routine:
                r.err(w, f"{a} is already in {routine[a]}")
            else:
                routine[a] = w

    placed = set(whole) | set(ranges)
    uncovered = [h for h in digest if h["alias"] not in placed and h["alias"] not in routine]
    for h in uncovered:
        r.warn("coverage", f"{h['alias']} {h['path']} {h['header'][:60]} is in no stop and not routine")

    target = len(placed) / HUNKS_PER_STOP
    if stops > MAX_STOPS:
        r.warn("sizing", f"{stops} stops; keep it to {MAX_STOPS} by merging small related changes")
    elif placed and not (target / 2 <= stops <= target * 2 + 1):
        r.warn("sizing", f"{stops} stops for {len(placed)} hunks in stops; aim for about {max(1, round(target))}")
    return len(digest), len(placed), len(routine), len(uncovered), stops


def check_context(doc, repo, head, r):
    for ci, ch in enumerate(doc.get("chapters") or [], 1):
        for si, st in enumerate(ch.get("stops") or [], 1):
            for i, c in enumerate(st.get("context") or [], 1):
                if not isinstance(c, dict) or not isinstance(c.get("path"), str):
                    continue
                w = f"chapter {ci} stop {si} context {i}"
                out = subprocess.run(["git", "-C", repo, "show", f"{head}:{c['path']}"],
                                     capture_output=True, text=True, errors="replace")
                if out.returncode:
                    r.err(w, f"{c['path']} does not exist at head")
                    continue
                m = re.fullmatch(r"(\d+)(?:-(\d+))?", str(c.get("lines", "")))
                if m:
                    lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
                    n = out.stdout.count("\n") + (0 if out.stdout.endswith("\n") else 1)
                    if lo < 1 or hi < lo or hi > n:
                        r.err(w, f"lines {c['lines']} are outside {c['path']} (1-{n})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    args = ap.parse_args()

    r = Report()
    try:
        with open(args.file) as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: {e}")
        return 1
    check_shape(doc, r)

    summary = None
    src = doc.get("source") if isinstance(doc, dict) else None
    if isinstance(src, dict) and src.get("base") and src.get("head"):
        try:
            digest = hunklib.load(args.repo, src["base"], src["head"])
        except subprocess.CalledProcessError as e:
            r.err("source", f"git diff failed in {args.repo}: {e.stderr.strip()}")
        else:
            summary = check_hunks(doc, digest, r)
            check_context(doc, args.repo, src["head"], r)

    for e in r.errors:
        print(f"error: {e}")
    for w in r.warnings:
        print(f"warning: {w}")
    if summary:
        total, stopped, routine, uncovered, stops = summary
        print(f"{total} hunks: {stopped} in {stops} stops, {routine} routine, {uncovered} uncovered")
    print("ok" if not r.errors else f"{len(r.errors)} errors", f"{len(r.warnings)} warnings")
    return 1 if r.errors or (args.strict and r.warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
