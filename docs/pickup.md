# Picking up Hirejutsu

Start with the requested task and [AGENTS.md](../AGENTS.md). A private handoff, when provided
on this machine, starts in `.handoff/START_HERE.md`. A fresh clone will not include it.
Treat prior actions as history. Check current authorization before contacting anyone, sharing a
document, changing account details, submitting forms or using an external model.

## Inspect the checkout

```powershell
git status --short --branch
git diff --stat
git diff --cached --stat
git log -5 --oneline
git check-ignore -v -- .handoff/START_HERE.md HANDOFF.md
```

Preserve local edits. Check the untracked files as well as the diff. Stage named paths, inspect
the staged patch and verify the destination branch. Keep personal data, application records,
browser profiles, access links and credentials out of Git, issue descriptions and test fixtures.
Ignore rules do not protect files already tracked by Git.

## Run locally

Use Python 3.10 or later. On a new Windows checkout, follow [the setup instructions](../README.md)
or run `setup.bat`. Reuse an existing virtual environment. Run from the repository root.

```powershell
$hj = '.\.venv\Scripts\hj.exe'
& $hj --help
& $hj agent
& $hj agent doctor
& $hj today
& $hj ui --no-window
```

The last command prints a private loopback link. Open it locally and stop the server with
Ctrl+C. The Windows launcher `run-ui.bat` opens a dedicated browser profile. For installation
options and optional source and browser dependencies see [pyproject.toml](../pyproject.toml).

Find the active data directory before diagnosing missing jobs. An explicit global `--home`
overrides `HIREJUTSU_HOME`, which overrides the default `~/.hirejutsu`. A directory named
`.hirejutsu` in the checkout can hold a different set of reports. Keep settings, applicant
answers, the SQLite database, logs and reports private. Use an isolated home with synthetic
data when testing changes that write to disk.

## Follow a job through the app

For routine agent runs, keep the last `rev` or worker event ID. An unchanged
`hj agent --since REV` returns `{}`. A successful empty `hj agent writing --silent`
means stop. Use [writing reservations](writing.md) when more than one agent
shares the queue. [Saved searches](saved-searches.md) and [worker events](agent-worker.md)
return IDs for targeted lookups.

1. Start at `src/hirejutsu/cli.py` and the matching module under `commands/`. The app object
   in `app.py` provides configuration, HTTP and storage.
2. `sources/` supplies postings. `pipeline.py` coordinates fetching and records source failures.
   `store.py` persists jobs, events and application receipts. Inspect warnings before interpreting
   an empty result as an absence of jobs.
3. `daily.py` selects eligible candidates for ranking. Compare the posting date to the discovery
   date and distinguish a missing salary from an explicit ceiling. `hj agent run --prepare` writes
   picks and plans using local ranking. Add `--fetch` only when an online refresh is in scope.
4. For a form problem, trace the screen under `ui/static/screens/` to its handler in `ui/api/`.
   Use [the app guide](app.md) for routes and [the worker guide](agent-worker.md) for queue cursors.
5. Check posting identity, previous receipts and the chosen document before filling. A prepared
   form, an email draft, a sent message and a confirmed submission are separate outcomes.
   Reconcile ambiguous attempts with the employer before trying again.

## Validate and hand off

Run the focused tests for the changed modules, then the full suite when possible.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
git diff --check
git diff --cached --check
git diff --cached --name-only
```

Record the base commit, tested branch, results, outstanding risks and next action.
Keep private evidence in the local handoff. Limit public review notes to reproducible code
changes and test results using synthetic examples.
