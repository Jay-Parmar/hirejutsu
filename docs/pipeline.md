# Pipeline

Open **Pipeline** in the sidebar or press Ctrl+K and type Pipeline.
The board shows saved jobs, applications, interviews, offers and rejections.
Use **Applications** to review forms and **Jobs** to see new or skipped postings.

Press `/` to search by role, company, location or `#ID`. Open a role for its timeline.
**Back to pipeline** keeps the search. Each stage starts with its 12 most recent changes.

## Change stages

Drag a card onto a highlighted stage or choose **Move** with the keyboard or touch.
Both open the same confirmation. Escape cancels. A change writes to local history only.

| Current stage | Destinations |
| --- | --- |
| Saved | Applied after you submit |
| Applied | Interview, Offer, Rejected, Saved |
| Interview | Offer, Rejected, Saved |
| Offer or Rejected | Saved |

Use **I submitted it** only for a form you already sent. To confirm the exact files,
record the submission in **Applications**. Close a running form before moving a card.
For an earlier application or a closed posting, review the history in **Jobs** first.
Moving back to Saved starts a fresh review and keeps past receipts.

If Hirejutsu reports a change, close the dialog and refresh before trying again.

## Rounds and replies

On an applied or interviewing job, choose **Schedule round**. Enter a name such as
Phone screen, a future date and time in the displayed time zone and optional notes.
The first round moves an applied job to Interview. Add more rounds the same way.
Use **Reschedule** to edit a round or **Cancel round** to remove it from the schedule.

The board shows the next rounds in local time. Past, cancelled and earlier attempts'
rounds stay in the timeline. Offers, rejections and resets end the active schedule.
Scheduling an interview does not send a calendar invite or contact the employer.

Choose **Replies and follow-ups** to log a response. Company history links other
roles with activity and shows recorded emails, referrals, replies and reminders.
Names use the same matching rules as referrals, so check similar company names.
Private notes and meeting details belong in your local profile.

## Practice before a round

Choose **Interview prep** on the timeline or **Interview practice** on a job.
For example, `#/jobs/42?prep=1` opens practice for job 42. Select an upcoming
round and check each question as you rehearse. Checks last for this visit.
Without a scheduled date, the preview starts with role practice. The prompts
use the saved job and round name. Practice runs offline.

Check examples against the resume you sent. A matching confirmed file takes
priority over other versions. If that file changed or went missing, Hirejutsu
labels the fallback. Without a readable resume you can still rehearse the role
questions. **Write prep pack** needs a readable resume. It saves Markdown and
HTML reports with practice prompts for all upcoming rounds and opens the HTML
report in your browser.

For a local agent, `hj agent prep 42` reads only the next session for job 42.
It returns prompts, matched skills and gaps without the meeting notes or contact
history. Add `--context` only when up to three short resume excerpts are needed.
Neither command writes reports, contacts a model or opens a browser.
