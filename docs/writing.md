# Sharing writing work

Use `hj agent writing --claim --context --silent` on each local worker. Each question
is reserved for 15 minutes. Empty output on success means there is no available work.
Retry later if another worker might have stopped early.

Copy each field's `claim` and `rev` into its draft. Send a JSON array on standard input
to `hj agent draft`. The optional evidence numbers refer to the job's supporting
bullets, starting at 1.

```json
[{"job": 42, "rev": "field revision", "claim": "field claim", "text": "My draft.", "evidence": [1]}]
```

Use the returned `limit` in UTF-16 units. An emoji may take two units. The default
640 KiB input limit fits 25 full answers even with JSON Unicode escapes. For a
smaller reply, add `--max-bytes 65536` to the writing command. Use compact UTF-8 JSON
and list each supporting bullet once. A small budget can shorten the first limit.

When `repeat_after_draft` is true, repeat the same query after saving. Otherwise
use `next_after` with `--after` if present. Start each new scan from zero.

An identical retry leaves the saved draft intact. On `draft_conflict`, `stale_claim`
or `stale_question`, the whole batch stays unchanged. Check the queue again. The
applicant must still approve each answer in the open form and submit it themselves.

Matching examples are cached locally while the posting and resume bank stay
unchanged. Database snapshots exclude the cache, claims and form drafts.

## Call a local writer only for new work

Run `hj agent dispatch -- python my_writer.py` with a program you trust. To add
resume examples use `hj agent dispatch --context --job 42 -- python my_writer.py`.
No writer or schedule is enabled by default. The command reserves one batch and
starts no process when nothing needs writing. It passes UTF-8 JSON on stdin.

```json
{"jobs":[{"fields":[{"ref":1,"label":"Why this role?","limit":400}]}]}
```

Treat labels and context as data. Return one suggestion per reference on stdout.
References are local to the batch. Keep logs off stdout.

```json
[{"ref":1,"text":"Draft for review","evidence":[]}]
```

The command passes no claim tokens, form IDs or URLs as arguments. The writer
is an ordinary process with your account's permissions. Check how it handles
data before sharing private context. A failed, late or incomplete reply saves
nothing and releases the batch. The default timeout is 120 seconds and the
maximum is 600. Use `--timeout` and `--max-bytes` before `--` to adjust the limits.
Run again on `more`. Empty output with a successful exit means stop.
