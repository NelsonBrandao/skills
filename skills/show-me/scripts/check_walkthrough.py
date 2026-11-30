#!/usr/bin/env python3
"""Check a walkthrough JSON file against format v0 and its diff.

    check_walkthrough.py FILE [--repo DIR] [--strict]

Rebuilds the hunk digest from `source.base...source.head` in DIR (default: the
current directory) and checks that every alias in a stop exists and appears in
one stop only. Lists hunks that no stop and no `routine` entry covers. Errors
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

ICONS = {"bug", "wrench", "path", "flask", "doc", "gear"}
IMPORTANCE = {"critical", "normal", "context"}
DIAGRAMS = {"sequence", "tree", "text", "mermaid"}
OBSERVATIONS = {"decision", "cost", "limitation", "asymmetry", "unproven"}
VERDICT = re.compile(
    r"\b(should|must|make sure|check that|consider|recommend|looks good|lgtm)\b", re.I
)

KEYS = {
    "root": {"version", "source", "title", "focus", "chapters", "routine"},
    "source": {"kind", "repo", "pr", "base", "head"},
    "chapter": {"title", "icon", "blurb", "stops"},
    "stop": {"title", "importance", "prose", "hunks", "context", "diagram", "observations"},
    "context": {"path", "lines", "why"},
    "diagram": {"kind", "source"},
    "observation": {"kind", "note"},
    "routine": {"path", "note"},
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


def sentences(s):
    s = re.sub(r"`[^`]*`", "x", s)
    return len([p for p in re.split(r"(?<=[.!?])\s+", s.strip()) if p])


def check_shape(doc, r):
    if not keys(r, doc, "root", "root"):
        return
    if doc.get("version") != 0:
        r.err("root", "version must be 0")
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
            if prose and not 2 <= sentences(prose) <= 4:
                r.warn(sw, f"prose has {sentences(prose)} sentences, aim for 2-4")
            hs = st.get("hunks")
            if not isinstance(hs, list) or not all(isinstance(h, str) for h in hs):
                r.err(sw, "hunks must be a list of aliases")
            elif not hs and not st.get("context"):
                r.warn(sw, "stop has no hunks and no context")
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


def check_hunks(doc, digest, r):
    by_alias = {h["alias"]: h for h in digest}
    used = {}
    stops = 0
    for ci, ch in enumerate(doc.get("chapters") or [], 1):
        for si, st in enumerate(ch.get("stops") or [], 1):
            stops += 1
            for a in st.get("hunks") or []:
                w = f"chapter {ci} stop {si}"
                if a not in by_alias:
                    r.err(w, f"unknown hunk {a}")
                elif a in used:
                    r.err(w, f"hunk {a} is already in {used[a]}")
                else:
                    used[a] = w

    diff_paths = {h["path"] for h in digest} | {h["old_path"] for h in digest if h["old_path"]}
    routine = set()
    for i, rt in enumerate(doc.get("routine") or [], 1):
        p = rt.get("path") if isinstance(rt, dict) else None
        if not isinstance(p, str):
            continue
        hit = {x for x in diff_paths if x == p or x.startswith(p.rstrip("/") + "/")}
        if not hit:
            r.err(f"routine {i}", f"{p} is not in the diff")
        routine |= hit

    uncovered = [h for h in digest if h["alias"] not in used and h["path"] not in routine]
    for h in uncovered:
        r.warn("coverage", f"{h['alias']} {h['path']} {h['header'][:60]} is in no stop and not routine")

    in_stops = len(used)
    target = in_stops / 2.5
    if in_stops and not (target / 2 <= stops <= target * 2 + 1):
        r.warn("sizing", f"{stops} stops for {in_stops} hunks in stops; aim for about {max(1, round(target))}")
    return len(digest), len(used), len(digest) - len(used) - len(uncovered), len(uncovered), stops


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
