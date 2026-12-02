---
name: show-me
description: "Show how a PR, branch, diff or proposal works before anyone reads its code. Covers the problem, the idea, the before and after, the flow it changes and the decisions worth feedback, drawn as terminal visuals, as an Archify HTML page, or as a walkthrough JSON file of ordered stops over the diff's hunks. Use when asked to \"show me PR 123\", \"walk me through this PR / branch / plan\", \"what does this change do\", \"explain this proposal before I review\", or /show-me. Not a code review: it does not hunt bugs or nits."
argument-hint: "[PR number|PR URL|branch|file|topic] [screen|html|walkthrough]"
---

# Show me

Goal: the reader understands the idea of a change in about two minutes and can give design feedback before reading any code. A picture replaces each paragraph it can. This is not a code review: report no line-level findings or style nits. A likely bug becomes a question under feedback.

Visual vocabulary adapted from humanlayer's `show-me` skill (MIT). HTML pages render through the [archify](https://github.com/tt-a1i/archify) skill.

`ARCHIFY` below means the archify skill folder. Find it once per run with `ls -d ~/.claude/skills/archify ~/.agents/skills/archify 2>/dev/null | head -1`, falling back to `find ~/.claude ~/.agents -path '*archify/bin/archify.mjs' 2>/dev/null | head -1`. When archify is missing, use screen mode and tell the user that `npx skills add tt-a1i/archify` enables the HTML page.

## 1. Resolve the subject

| Argument | Gather |
|---|---|
| PR number or URL | `gh pr view <n> --repo <owner/repo> --json number,title,body,author,url,baseRefName,headRefName,headRefOid,files,additions,deletions,commits` and `gh pr diff <n> --repo <owner/repo>`. A bare number means the current repo. |
| Branch, or no argument with local commits | `git diff $(git merge-base origin/main HEAD)...HEAD`, `git log --oneline origin/main..HEAD`, plus uncommitted changes. |
| Plan, spec, ticket, doc or file | Read it. Then read the code it would change, so the "before" is real and not guessed. |
| Nothing at all | The current topic of conversation. |

Read in this order: the description and any linked ticket (the author's intent frames everything), then the diff, then the surrounding code at the head commit only where the diff hides the shape: callers, the function a hunk sits in, the type a field joins. In a local clone of the PR's repo, `git fetch origin <headRefOid>` once, then use `git show "${sha}:path"` and `git grep -n <pattern> "${sha}" -- <paths>`. Brace the variable: in zsh, `$sha:u…` reads as a modifier and silently breaks the path.

When the description already lists open questions or a deploy plan, use them: credit them to the author and add only what they miss. Skip generated output (`*.gen.*`, `*.pb.go`, mocks, lockfiles, snapshots, vendored code) except to note that it changed.

## 2. Build the model before drawing

Answer these in your own notes. Skip any that do not apply; never pad.

1. **Problem.** What was wrong or missing, in one sentence.
2. **Idea.** The approach, in one sentence.
3. **Before and after.** Which flow, structure or state changes, and the smallest picture that shows the difference.
4. **Entry point.** Where the new behaviour starts: a route, job, handler, queue consumer, UI action or CLI command.
5. **Data and state.** New tables, columns, flags, config, stored shapes, migrations or backfills.
6. **Reach.** Other callers of the changed code, deploy order, flag gating, backwards compatibility.
7. **Decisions.** Choices where a reasonable reviewer might pick differently, and the alternative.
8. **Open questions.** What the change does not say: an unhandled case, a missing test, a rollout gap.

Every claim comes from the diff, the description or code you read; cite `path:line`. Label an inference as one.

## 3. Pick the output

- An explicit `screen`, `html` or `walkthrough` argument wins. Only an explicit argument picks `walkthrough`; it follows its own steps in section 4c.
- Otherwise choose `screen` when the change is one idea that fits on one screen (roughly five meaningful files or fewer), and `html` when it has several flows, a data model, a rollout order, or more files than that.
- State the mode chosen in one line and that the other is available.

## 4a. Screen

Lead with the result. Keep every text line short; place each visual right after the one or two lines it supports.

```text
**<title>**: <the idea in one line>
Why: <the problem in one line>

<2–4 visuals>

Worth your feedback
- <decision or question> (path:line)

Not shown: <tests, generated files, areas skipped>
```

Pick the smallest view that makes each point. Prefer a `diff` shape when the point is what changes and the surrounding shape already exists; show the whole block when most of it is new or omitted context would hide order or ownership.

Logic as pseudocode:

```text
on(save)
  if content is unchanged
    return cached result
  write new content
```

Runtime control flow as a call-tree diff:

```diff
 submitForm
   createSession
     persistPrompt
+    expandSkillMention
     launchAgent
```

File responsibility as a shallow file-tree diff, one comment per line:

```diff
 src/
 ├── commands/
+│   └── show-me.ts       # expands the slash command
-└── transport.ts
+└── transport/
+    ├── client.ts
+    └── stream.ts
```

UI structure as a component tree with the state and module boundaries that matter:

```diff
 <SessionPage> (apps/web/src/routes/session.tsx)
   useSessionEvents()
   <SessionToolbar>
+    <RunSkillButton />
```

State or control flow as a diff:

```diff
 on(save)
-  write content
+  if content is unchanged
+    return cached result
+  write new content
+  invalidate cache
```

Interaction between parts, or a branching process, as Mermaid:

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant DB
    UI->>API: PUT /settings
    API->>DB: UPDATE ... WHERE running
    API-->>UI: 409 if locked
```

A data-shape change as a before/after table of fields, or a `diff` of the struct or schema.

Use one, several, rarely all. Keep only the calls, files, fields and states needed to understand the change.

## 4b. HTML page

The page is an Archify explainer: the conclusion first, then panels with native diagrams that the reader can explore.

1. Read `ARCHIFY/references/explainer-authoring.md` once. It is the complete draft language; follow its rules for IDs, pipe rows, backticks in prose and diagram limits (four native diagrams per page).
2. Make a folder `~/.show-me/<YYYYMMDD-HHMMSS>-<slug>/` (local time; slug from the PR number or topic, such as `services-35713`) and write `candidate.archify.md` there from [the page template](references/page-template.md).
3. Deliver:

   ```bash
   node ARCHIFY/bin/archify.mjs finalize explainer <folder>/candidate.archify.md <folder>/<slug>.html --json
   ```

   A non-zero exit is a failure. The message names the line, the component and a repair; fix the draft and rerun to the same output path. Fix writing warnings when the repair keeps the meaning.
4. Open it: `open <folder>/<slug>.html`.
5. Reply in two or three lines: the idea of the change, then a Markdown link to the page with a descriptive title and its absolute path. Add the archify update notice only when the receipt's `update.noticeRequired` is true. Skip archify's proactive-mode offer.

## 4c. Walkthrough JSON

A walkthrough is a guided tour of a PR or branch for a viewer app to render: chapters of stops, each stop a few sentences beside the real diff hunks it explains. It needs a commit range (a PR or branch), not a plan or topic. These steps replace section 2 and section 1's reading order; the file below is the whole output.

**With a walkthrough viewer.** If a walkthrough viewer CLI offering `walkthrough digest|check|put` is on PATH, use it; otherwise use the bundled scripts. The viewer names its command in `$WALKTHROUGH_CLI` (call it `$cli` below); use it only when `"$WALKTHROUGH_CLI" walkthrough digest --help` succeeds. It then owns the range, the aliases and the anchors; the rest of the steps stand as written. Steps 1 and 2: `$cli walkthrough digest <PR URL>`, or `$cli walkthrough digest --branch <name>` from the checkout (no argument: the checkout's branch), prints the pinned range and every hunk by alias; read the range for `source` from it. Step 9: `$cli walkthrough digest <same target> --into <file>` writes the root `hunks`, then `$cli walkthrough check <file>`, with the same rule for errors and warnings. Step 10: `$cli walkthrough put <file>` stores it and opens it in the viewer; reply with the focus sentence and say it is open there. When the prompt that asked for the walkthrough gives its own steps, follow those instead.

1. **Pin the range.** For a PR: `gh pr view <n> --repo <owner/repo> --json baseRefOid,headRefOid`, fetch both (`git fetch origin pull/<n>/head` when the head branch is gone), then `base=$(git merge-base <baseRefOid> <headRefOid>)`. For a branch: `base=$(git merge-base origin/main HEAD)`, `head=$(git rev-parse HEAD)`. Store these two shas in `source`; the hunk numbering depends on them.
2. **Build the digest.** `python3 SKILL_DIR/scripts/hunks.py --repo <clone> "$base" "$head" > ~/.show-me/walkthroughs/digests/<name>.txt`, where `<name>` is the output file's name from step 8 without `.json`; a shared path lets parallel runs overwrite each other's digest. It lists every hunk of `git diff base...head` as an alias `h1..hN` (file order, then hunk order) with its body (each line prefixed by its new-side line number), tags generated files, and prints an upper bound for the stop count. `SKILL_DIR` is this skill's folder. Hunk bodies stop at 80 lines (`--max-lines` raises it); read a cut hunk in full with `git diff "${base}...${head}" -- <path>`. Work from the aliases only: never invent one.
3. **Read for behaviour, not intent.** Ignore the PR description and title for what the change does: describe what the diff does, so a mismatch with the author's story stays visible. Explore the code at `head` (callers of changed functions, the type a field joins, the test that proves a path) and cite what helps the reader as stop `context`. Read with `git show "${head}:path"` and find line numbers with `git grep -n <symbol> "${head}" -- <path>`; brace the variable, since zsh reads `$head:p` as a modifier. Commit messages may confirm scope but, like the description, never stand in for reading the diff.
4. **Place every hunk once, showing only its key parts.** Each alias goes in one stop, whole (`"h7"`) or as new-side line ranges (`"h23:180-230"`, numbers from the digest). Show the parts of a hunk that carry the change, bit by bit, as slices of 10–20 lines, each with a note of one or two plain sentences (at most 40 words) on what that bit does (`{"ref": "h23:180-230", "note": "..."}`). Lines of a cited hunk outside its ranges fold away in the viewer and count as covered, so leave out the boilerplate rather than listing it. A slice of under about 4 lines, such as a call site, is not worth its own note: let it fold into its stop, or put its hunk in `routine`, unless it is the point of the stop. Ranges of one hunk may sit in different stops but must not overlap; one stop may hold several ranges of the same hunk. A new file's package and import lines go with its first range. A range counts new-side numbers, so it spans the context lines inside it and shows the removed lines that sit between them; cut at blank lines between functions. Hunks that need no explanation (renames, imports, generated output, mocks, lockfiles, formatting, version bumps, trivial wiring) go to `routine` instead, listed by alias under their path with a note saying why. A hunk in neither is reported as uncovered; leave one out only on purpose.
5. **Order to build up.** Start with the data shape or entry point a reader needs first, then the logic that uses it, then the edges. A stop that gives the overview, the problem or the idea may cite no hunks; give it a diagram or `context` instead. Tests are assurances, not the story: they go last, in one chapter "How it's proven" (icon `flask`), each stop naming the behaviour it proves. Docs never sit in the core stops: a docs change goes in `routine`, with a note naming the doc, or in one final "Docs" stop. Group stops into chapters by concern; a small change has one chapter. Chapter icons: `bug` a fix, `wrench` plumbing or refactor, `path` a flow or entry point, `flask` tests, `doc` docs, `gear` config or build, `ui` screens and widgets, `data` schema, storage or stored shapes.
6. **Size it.** About one stop per 4 hunks placed in stops, and at most 25 stops: merge small related changes into one stop. A stop holds hunks that make one point together, usually from one file or one call path.
7. **Write each stop** in plain sentences a colleague understands on first read: no telegraphic labels, and explain a term in plain words the first time the tour uses it ("an alias, the short name like h3 the digest gives each hunk"). Say what the change does and why; never restate the code. Keep it short. Say what a thing does in words, not by its identifier: name an identifier only when the reader must find it, in backticks, with a plain gloss ("`retryAll`, which resends every failed message").
   - `title`: the behaviour the stop shows ("Relink refuses a draft's link"), not the file it is in.
   - `prose`: at most 80 words (split on whitespace) of markdown on the behaviour change: what happens now that did not before, and why it matters. Do not restate the diff line by line; the hunks sit beside it.
   - `importance`: `critical` for the few stops a reviewer must read (usually one to three), `context` for supporting ones, `normal` otherwise.
   - `context`: code at `head` the reader needs beside the hunks, such as a caller, the type a hunk fills, or a changed part of another stop's hunk it builds on; `lines` is `10-24` in the head version of `path`.
   - `diagram`, only when a picture beats the prose: `sequence` (`A -> B: message` lines) for calls between parts, `tree` (an indented call tree or file tree) for structure, `text` for a small state or before/after sketch; both render monospace; when they contrast before and after, mark every line diff-style with a leading `+`, `-` or space, and leave a diagram of wholly new behaviour unmarked, `mermaid` only for a flow that branches. Same vocabulary as section 4a, one idea per diagram.
   - `observations`: facts a reviewer would want flagged, never verdicts or to-dos. `decision` (a choice with a plausible alternative), `cost` (work, latency or storage added), `limitation` (a case it does not handle), `asymmetry` (two paths that now behave differently), `unproven` (behaviour no test covers). Write "No test covers a closed channel", not "Check that closed channels work".
8. **Write the file**, without the root `hunks`, to `~/.show-me/walkthroughs/<repo>-<pr|branch>-<headsha12>.json`, where `<repo>` is the repository name without its owner, `<pr|branch>` is the PR number or the branch name with `/` replaced by `-`, and `<headsha12>` is the first 12 characters of `head`.
9. **Anchor and check it.** `python3 SKILL_DIR/scripts/hunks.py --repo <clone> "$base" "$head" --into <file>` writes the root `hunks` (each alias's path and content id, so a viewer can tell when the diff moved on); they depend only on the diff, so edits to stops need no rerun. Then `python3 SKILL_DIR/scripts/check_walkthrough.py <file> --repo <clone>`. Fix every error and rerun. Fix warnings unless leaving one is deliberate: an uncovered hunk you meant to skip, or a sizing warning on a change whose hunks really are that coupled.
10. **Reply** in two lines: the focus sentence, then the file path with the counts the checker printed.

Format v0.1:

```json
{
  "version": 1,
  "source": {"kind": "pr", "repo": "owner/name", "pr": 123, "base": "<merge-base sha>", "head": "<head sha>"},
  "hunks": {"h1": {"path": "pkg/x.go", "id": "pkg/x.go:1a2b3c4d"}},
  "title": "Short name of the change",
  "focus": "What changes for users, in one sentence.",
  "chapters": [{
    "title": "Chapter title", "icon": "bug|wrench|path|flask|doc|gear|ui|data", "blurb": "One sentence on this chapter.",
    "stops": [{
      "title": "Stop title", "importance": "critical|normal|context",
      "prose": "Up to 80 words of behaviour.",
      "hunks": ["h3", "h4", {"ref": "h23:180-230", "note": "One or two sentences on what this bit does."}],
      "context": [{"path": "pkg/caller.go", "lines": "10-24", "why": "the only caller of X"}],
      "diagram": {"kind": "sequence|tree|text|mermaid", "source": "..."},
      "observations": [{"kind": "decision|cost|limitation|asymmetry|unproven", "note": "A fact."}]
    }]
  }],
  "routine": [{"path": "go.sum", "hunks": ["h9"], "note": "dependency bump"}]
}
```

For a branch, `source` has `"kind": "branch"` and `"branch": "<name>"` instead of `pr`. `hunks`, `context`, `diagram` and `observations` are optional per stop.

## Guardrails

- Use the codebase's own names for things across text, diagram labels and tables.
- One idea per visual. A section with nothing to say is left out, not filled.
- When the subject is too large for one view (more than about four separate flows), show the main flow and list the others under "Not shown" or as a table of the remaining areas.
- Never post anything to the PR, ticket or doc. The output is for the reader only.
