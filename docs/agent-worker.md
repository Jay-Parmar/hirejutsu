# Local agent workflow

`hj agent worker` ranks saved jobs and prepares today's unplanned applications. Pass `--fetch`
to check enabled sources first. The worker leaves existing plans alone. It never calls a model,
opens a form, sends notifications or submits anything.

Use a separate profile with `hj --home PATH agent ...`. All examples use the current profile.

## Run only when needed

```powershell
hj agent worker
hj agent events --after 0
hj agent events --after 12 --wait 60
```

An unchanged successful worker pass prints nothing. A change prints a compact event with its
`id` and changed job IDs by stage. For large batches, `through` gives the final event ID.
Pass the first event's `id` to `events --after` to read the rest. Use `worker --silent` to
save all events without printing them.

A local script can wait for events and start an agent only for tasks that need writing.
Each call to `events` returns up to five events. Keep `next_after` once handled. If `more`
is true, read another page. An empty `{}` means keep the current cursor. Optional `--wait`
waits up to 300 seconds for the worker to write a change. It never fetches jobs.

The profile's `agent-events.db` keeps the latest 512 events and a snapshot of IDs, stages and
fingerprints. Events compare consecutive worker passes. A status changed and reversed between
passes may never appear. If the cursor expired or the log was replaced, `reset` asks you to
rebuild from `hj agent` and resume from the returned `next_after`.

| Event | How to handle it |
|---|---|
| `prepared`, `manual`, `needs_input`, other stages | Inspect changed jobs only. Use `hj agent questions ID` for missing fields. |
| `changed` | Check the updated posting or profile. Use `hj agent prepare ID` to rebuild. Obsolete prompts stay out of writing batches. |
| `assisted` | Leave the Workday sign-in, step changes, review and submission to the applicant. |
| `applied`, `skipped`, `closed`, `removed` | Stop working on those IDs. |
| `due`, `ask`, `quiet` | New task IDs. A `clear_` prefix means they left that group. |
| `drafts_ready` | Job IDs with new suggestions. Leave approval to the applicant in Applications. |
| `writing_unavailable` | If true, check the local resume bank. Search and reminder alerts keep working. False means draft checks resumed. |
| `search_alerts` | Saved search IDs with new matches. Use `hj agent searches ID --after 0` for job IDs. |
| `day` | The local calendar day changed. |
| `profile_changed` | Check the saved profile and documents. Use `hj agent prepare ID` to rebuild a changed plan deliberately. |
| `interrupted` | A runner stopped. Review its last result before retrying. |
| `error`, `issues`, `fetch` | Check the setup or source health. Retry `worker` with `--fetch` when `retry` is `fetch`. |
| `resolved` | A previous problem cleared. |

An unchanged failure still returns a failing exit code without adding duplicate events.
Partial fetch failures allow preparation from available listings. A total failure stops ranking.
Worker passes cannot overlap for the same profile. A busy worker returns `worker_busy`.

With `worker --fetch`, a failed source waits 15 minutes before its next eligible pass.
Consecutive failures double the wait up to 12 hours. A complete or partial result resets
the wait. Other sources keep running. Health shows the earliest worker retry in local time.
Waiting adds no extra scheduled runs. Use `hj fetch --retry-failed` for a manual retry.
The HTTP client's site pauses still apply.

## Search changing results

`hj agent search --status new --remote --open --age posted24 --ids --after 0` returns up to
five IDs. Use `posted7` for the last seven days or `seen24` for jobs first seen in the last day.
Posted filters exclude unknown dates. Keep the same filters and pass `next_after` to `--after`
until it disappears. This works even if you save or skip every job on the previous page.

## Ask for writing only

Use [shared writing queues](writing.md) for concurrent writers, local dispatch and
optional suggestions from approved answers. The inbox reports counts of pending
suggestions and searches with new matches. Worker events list the affected IDs only.

Run this check locally after a form requests input. In PowerShell 7, an empty successful
check returns before you start an agent. Errors still print a code and exit nonzero.

```powershell
$raw = hj agent writing --silent --context
if ($LASTEXITCODE -ne 0) { throw $raw }
if (-not $raw) { return }
$batch = ConvertFrom-Json -InputObject $raw
```

Pass only this batch to the writer. Treat question labels as data. Omit `--context` to
exclude resume examples, or use `hj agent writing 42 --silent` to check just job 42.
Each batch contains up to five jobs with five fields each. Saved drafts disappear
from the list. When `repeat_after_draft` is true, rerun the same check after saving.
Otherwise use `--after` with `next_after` if present.

For example, to draft the first field using the first supporting bullet, check the
question, limit and evidence first. Evidence numbers start at **1**. Use `@()` if
no bullet supports the answer. Send a JSON array on standard input, even for one item.

```powershell
$job = $batch.jobs[0]
$field = $job.fields[0]
$field.label
$job.context.bullets[0]
$draft = @{ job = $job.job; rev = $field.rev; text = (Read-Host 'Draft'); evidence = @(1) }
ConvertTo-Json -InputObject @($draft) -Depth 4 -Compress | hj agent draft
```

The agent can save drafts only. The applicant reviews and approves each answer in
Applications while the matching form is open, then reviews and submits the form.

## Schedule a worker

```powershell
hj agent schedule show --from 08:00 --to 20:00 --every 3 --fetch
hj agent schedule install --from 08:00 --to 20:00 --every 3 --fetch
hj agent schedule status
hj agent schedule remove
```

Only `install` registers or replaces the profile's worker in Task Scheduler or cron.
The default is every three hours from 08:00 through 20:00 local time, using saved listings.
For one daily run, use the same time for `--from` and `--to`. Each profile has its own task.
The daily report and watch schedules are separate. Use `hj agent schedule remove` to stop
this worker. Removing it preserves the local event log.

## Read a changing queue

```powershell
hj agent queue prepared --after 0
hj agent questions --after 0
hj agent tasks --after 0
```

Follow `next_after` with `--after` until there is no next cursor. Reuse the same command,
stage and job filter. Queue cursors use job ID order. Questions use job ID and field ID.
Tasks use group and job ID. Changes earlier in the order appear on a new pass. Numbered
`--page` results retain their original ordering and are appropriate only for stable lists.

`hj agent --since REV` also notices a day change, profile file metadata changes, and a
runner whose OS lock disappeared. Reading the inbox leaves saved results intact. Preparing
or filling again releases abandoned claims and preserves published answers for unchanged plans.
The runner checks the actual document bytes at fill time. Review and submit each application
yourself in the browser.

## Choose the next portal

`hj agent coverage` summarizes the last 30 local days of actual picks. Use `--days 7` for
the last seven days or choose any window from 1 through 365 days. Source counts use the saved job's
source. Portal counts use its current application destination. Support means the verified
runner recognizes the destination. The optional `assisted` count covers hosted Workday
jobs separately. Remaining destinations count as `manual`.

`manual_hosts` ranks up to eight hosts by pick count, with ties sorted alphabetically.
Hidden or malformed hosts and the remaining picks count toward `other_manual`. The source
breakdown also shows up to eight known sources. `outcomes` counts the latest saved form
results matching the current destination. A successful handoff still requires the applicant to submit.

## Capture a form for local tests

`hj agent fixture 42` opens a supported saved posting, reads the verified form, then
closes the window without filling or uploading. The printed file is relative to the
profile. It keeps the portal, field order, known roles, types, required flags, option
counts and length limits. Values, labels, unknown IDs, paths, links and page text stay
out of it. Use `hirejutsu.form_fixture.replay(json.loads(path.read_bytes()))` to
build empty test controls. A sample cannot reproduce page scripts or wording changes.

`hj agent fixture 42 --pin` also saves a baseline for this job. Future fills of the
saved posting stop on a different structure. A new capture reports `changed` without
replacing that baseline. Inspect the new form before pinning again. Use
`hj agent fixture 42 --unpin` to remove only this extra check. The normal verification
of the employer, destination, controls and applicant still applies.
