# Follow up with one person

In **Follow-ups**, each email address, referral request and application has its own reminder.
An email to two people produces two drafts. Review and send any message yourself.

| Action | Result |
| --- | --- |
| **Followed up** | Removes that reminder from today's list and waits for a reply. |
| **Reply received** | Records the response for that step. Other reminders stay open. |
| **Snooze** | Moves that reminder to a later local date, including weekends. |

Open **All reminders** for early replies, snoozes or replies after a no-reply note. Only a reply
can be recorded on a completed step. The job status stays unchanged. Use the job history for
earlier applications and manual notes.

## Terminal

Run `hj followups list 42` for the current step IDs. The following examples use different steps.
Replace the job, step and date with your own.

```sh
hj followups done 42 --step 15.0.0
hj followups reply 42 --step 15.1.0
hj followups snooze 42 --step 16.0.0 --until 2027-02-17
```

Each action checks the step against its saved history. If it changed, list the steps again.
Earlier reports with only a job ID cannot select between multiple recipients. Existing history
keeps its original meaning, including older job-wide follow-up notes.

## Agent preview

`hj agent tasks --after 0` returns job IDs. For a single job, use
`hj agent tasks --steps 42 --after 0`. Pass `next_after` back with the same options.
This read-only view contains step IDs, kinds and dates, without names, addresses, notes or
drafts. An unchanged inbox still returns `{}` on `hj agent --since REV`. A change to one due
step updates the revision even when another step keeps the same job due.
