# Working on ResearchTex

Standing rules for any session in this repository, kept to what the code
does not say. `docs/architecture.md` says how it works, `docs/testing.md`
how it is tested, `docs/bug-reports.md` how a report becomes a fix. None of
this reaches ResearchTex's own writing agent, which reads the writer's project.

## Start

In a cloud workspace with no `.venv`, run `sh scripts/cloud-setup.sh`; it
takes about half a minute. On somebody's own computer, read
`CLAUDE.local.md` if there is one: facts about a machine go there.

Write a plan first only when the work is large or could be read two ways.
Keep a list of what was asked, add to it whatever is asked while you work,
and check every item against the diff before calling the work done.

## One change, one pull request

- Branch from `master`, keep the pull request to one change, and open it
  ready to merge. Never push to `master`.
- `python`, `interface checks` and `browser` must be green. A red check is
  yours to fix, whether or not you caused it. Never skip or loosen a test
  to pass; a flaky one is a bug with a cause.
- Before a change that is more than a few lines goes in, have it reviewed
  by an agent that did not write it (`/code-review`), and fix what it finds
  about correctness.
- Once reviewed, turn on auto-merge by rebase, so that GitHub merges it when
  the checks pass: `gh pr merge N --auto --rebase`, or in a project thread
  `gh api -X PUT repos/ManeeshPyla97/ResearchTex/pulls/N/ccr/auto_merge -f
  merge_method=rebase`. A conflict with `master` is yours to resolve. Wait
  for the owner only when they asked to see it first.
- Fix what you notice in a file you are in, as its own commit. What you
  leave goes in a GitHub issue labelled `backlog`, with the reason.

## Commits and versions

The subject is a full sentence in the present tense saying what is now
true, with no prefix and no full stop: these are the release notes. The body
says what was observed, the cause, the change, and the test that shows it. A
fix for an issue ends with `Fixes #N`.

Nobody edits `nexttex/version.py` or makes a tag; GitHub numbers what is
merged. A change to the program is a fix unless a commit's trailer says
more:

- `Release: feature` when a writer can newly see or do something.
- `Release: breaking` when the installer must be run again, an older ResearchTex
  cannot read what this one writes, a feature goes, or the Python or Node
  floor rises.
- `Release: none` when the program did not really change.

## Checks

`scripts/check.sh --quick` while working: types, unit tests, and the browser
specs the change reaches. GitHub runs everything, so `--all` is for when you
need to see it here. A new source file goes into an area of `e2e/areas.json`.

- Start a fix with a test that fails for the right reason.
- Every route that takes a path has a path-escape test in `tests/api/`.
- Nothing newer than Python 3.10.
- A spec that changes install-wide state or counts the projects screen's
  rows sets `test.use({ ownServer: true })`.
- Never undo what keeps tests off a real account: the
  `NEXTTEX_CLAUDE_BINARY` line in `tests/conftest.py`, and `NEXTTEX_LIVE`,
  `e2e/review/` and `e2e/shots/`, which no check runs.

## Writing

- **Never use an em dash**, or a spaced en dash in its place: not in code,
  commits, documents, issues or what you say to the user.
- A change corrects the documents it made wrong, in the same commit:
  `docs/architecture.md`, `docs/design.md`, `README.md`. Search
  `docs/design.md` rather than reading it; it is very long.
- This repository's markdown is wrapped at about eighty columns. Prose
  written into a writer's project is one paragraph per line.

## Interface

Before changing anything a writer sees, read the `interface-work` skill.
