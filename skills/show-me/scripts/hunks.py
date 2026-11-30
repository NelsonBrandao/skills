#!/usr/bin/env python3
"""Number the hunks of `git diff base...head` as h1..hN for a walkthrough.

    hunks.py [--repo DIR] BASE HEAD               digest for the model
    hunks.py [--repo DIR] BASE HEAD --json        every hunk's alias, path, header, id, lines
    hunks.py [--repo DIR] BASE HEAD --into FILE   write the anchors into FILE's root `hunks`

Digest body lines carry their new-side line number, the numbers a sub-hunk
reference such as `h23:180-230` uses.

Aliases follow file order, then hunk order. A file with no text hunk (binary,
pure rename, mode change) gets one pseudo-hunk so every changed file can be
covered. Ids are `path:sha1(header + body)[:8]`, so they survive rebases that
leave a hunk's text alone.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys

DIFF_ARGS = ["diff", "--no-color", "--no-ext-diff", "-M", "--unified=3"]

GENERATED = re.compile(
    r"(\.gen\.|\.pb\.go$|\.sql\.go$|_mock\.go$|(^|/)\w*mocks?/|\.snap$|/__snapshots__/|(^|/)vendor/|"
    r"(^|/)(go\.sum|package-lock\.json|pnpm-lock\.yaml|yarn\.lock|Cargo\.lock|poetry\.lock|uv\.lock)$)"
)


def git_diff(repo, base, head):
    out = subprocess.run(
        ["git", "-C", repo, *DIFF_ARGS, f"{base}...{head}"],
        check=True, capture_output=True, text=True, errors="replace",
    )
    return out.stdout


def _path(line, prefix):
    p = line[len(prefix):].rstrip("\n")
    if p.startswith('"') and p.endswith('"'):
        p = p[1:-1]
    return p[2:] if p[:2] in ("a/", "b/") else p


def new_side_lines(start, body, only=None):
    """New-side line number of each body line (None for removed lines)."""
    nums, n = [], start
    for b in body:
        if b.startswith("-") or b.startswith("\\"):
            nums.append(None)
        else:
            nums.append(n)
            n += 1
    if only:
        return [x for x, b in zip(nums, body) if b.startswith(only)]
    return nums


def parse(diff_text):
    """Return hunks as dicts: alias, path, old_path, header, body, added, removed, id, generated."""
    files = re.split(r"(?m)^(?=diff --git )", diff_text)
    hunks = []
    for chunk in files:
        if not chunk.startswith("diff --git "):
            continue
        lines = chunk.split("\n")
        old_path = new_path = None
        notes = []
        i = 1
        while i < len(lines) and not lines[i].startswith("@@"):
            ln = lines[i]
            if ln.startswith("--- "):
                old_path = None if ln == "--- /dev/null" else _path(ln, "--- ")
            elif ln.startswith("+++ "):
                new_path = None if ln == "+++ /dev/null" else _path(ln, "+++ ")
            elif ln.startswith("rename from "):
                old_path = ln[len("rename from "):]
            elif ln.startswith("rename to "):
                new_path = ln[len("rename to "):]
            elif ln.startswith(("new file mode", "deleted file mode", "old mode", "new mode",
                                "similarity index", "Binary files")):
                notes.append(ln)
            i += 1
        if old_path is None and new_path is None:
            m = re.match(r"diff --git a/(.*) b/(.*)$", lines[0])
            old_path = new_path = m.group(2) if m else lines[0]
        path = new_path or old_path

        file_hunks = []
        cur = None
        for ln in lines[i:]:
            if ln.startswith("@@"):
                m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", ln)
                start, count = (int(m.group(1)), int(m.group(2) or 1)) if m else (0, 0)
                cur = {"header": ln, "body": [], "new_start": start, "new_count": count}
                file_hunks.append(cur)
            elif cur is not None and ln[:1] in (" ", "+", "-", "\\"):
                cur["body"].append(ln)
        if not file_hunks:
            header = "(" + "; ".join(notes or ["no text change"]) + ")"
            if old_path and new_path and old_path != new_path:
                header = f"(rename {old_path} -> {new_path}) " + header
            file_hunks = [{"header": header, "body": [], "new_start": 0, "new_count": 0}]

        for h in file_hunks:
            body = "\n".join(h["body"])
            digest = hashlib.sha1((h["header"] + "\n" + body).encode()).hexdigest()[:8]
            hunks.append({
                "path": path,
                "old_path": old_path if old_path != path else None,
                "header": h["header"],
                "body": h["body"],
                "added": sum(1 for b in h["body"] if b.startswith("+")),
                "removed": sum(1 for b in h["body"] if b.startswith("-")),
                "id": f"{path}:{digest}",
                "generated": bool(GENERATED.search(path)),
                "new_start": h["new_start"],
                "new_end": h["new_start"] + h["new_count"] - 1 if h["new_count"] else None,
                "added_lines": [n for n, b in zip(new_side_lines(h["new_start"], h["body"]), h["body"])
                                if b.startswith("+") and b[1:].strip()],
            })
    for n, h in enumerate(hunks, 1):
        h["alias"] = f"h{n}"
    return hunks


GENERATED_HEADER = re.compile(r"^// Code generated .* DO NOT EDIT\.$", re.M)


def mark_generated(repo, head, hunks):
    """Also tag files whose head version carries Go's generated-code header."""
    seen = {}
    for h in hunks:
        if h["generated"]:
            continue
        if h["path"] not in seen:
            out = subprocess.run(["git", "-C", repo, "show", f"{head}:{h['path']}"],
                                 capture_output=True, text=True, errors="replace")
            seen[h["path"]] = not out.returncode and bool(GENERATED_HEADER.search(out.stdout[:2000]))
        h["generated"] = seen[h["path"]]


def load(repo, base, head):
    hunks = parse(git_diff(repo, base, head))
    mark_generated(repo, head, hunks)
    return hunks


def render(hunks, max_lines):
    out = []
    files = {}
    for h in hunks:
        files.setdefault(h["path"], []).append(h)
    stoppable = sum(1 for h in hunks if not h["generated"])
    out.append(f"# {len(hunks)} hunks in {len(files)} files, {len(hunks) - stoppable} generated; "
               f"at most about {max(1, round(stoppable / 2.5))} stops, fewer once hunks go to routine "
               f"(one stop per 2.5 hunks that end up in stops)")
    for path, hs in files.items():
        tag = "  [generated]" if hs[0]["generated"] else ""
        moved = f"  (from {hs[0]['old_path']})" if hs[0]["old_path"] else ""
        out.append(f"\n## {path}{moved}{tag}  {hs[0]['alias']}..{hs[-1]['alias']}")
        for h in hs:
            out.append(f"{h['alias']}  {h['header']}  (+{h['added']} -{h['removed']})")
            if h["generated"]:
                continue
            body = h["body"]
            nums = new_side_lines(h["new_start"], body)
            shown = body if len(body) <= max_lines else body[:max_lines]
            out.extend(f"{'' if n is None else n:>5} {b}" for n, b in zip(nums, shown))
            if len(body) > len(shown):
                out.append(f"… {len(body) - len(shown)} more lines")
    return "\n".join(out) + "\n"


def anchors(hunks):
    return {h["alias"]: {"path": h["path"], "id": h["id"]} for h in hunks}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base")
    ap.add_argument("head")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true", help="alias map instead of the digest")
    ap.add_argument("--into", metavar="FILE", help="set FILE's root hunks to this diff's anchors")
    ap.add_argument("--max-lines", type=int, default=80, help="body lines shown per hunk")
    args = ap.parse_args()
    hunks = load(args.repo, args.base, args.head)
    if args.into:
        with open(args.into) as f:
            doc = json.load(f)
        doc["hunks"] = anchors(hunks)
        with open(args.into, "w") as f:
            json.dump(doc, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"wrote {len(hunks)} anchors into {args.into}")
    elif args.json:
        keys = ("alias", "path", "old_path", "header", "added", "removed", "id", "generated", "new_start", "new_end")
        json.dump([{k: h[k] for k in keys} for h in hunks], sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render(hunks, args.max_lines))


if __name__ == "__main__":
    main()
