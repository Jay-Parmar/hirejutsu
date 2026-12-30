# Saved job searches

Open **Jobs**, choose **All jobs** and set the text, status, listing date, remote and
availability filters. Choose **Save search** and give it a name. Each profile can hold
24 searches. Changing a filter starts a separate search and keeps the saved one intact.

## Review new matches

- The badge beside **Jobs** counts saved searches with new matches. **Tracked** shows a
  link for each one. You can also select a search in **All jobs** and choose **View new**.
- A new match is a job discovered after saving the search or marking its matches seen.
  The filters still apply. A rolling date window, a closed listing or a status change can
  remove a job from the count. Refreshing an existing posting doesn't count it twice.
- **Mark all seen** clears the current batch across all its pages. Jobs discovered while
  you review that batch stay unread. Opening a job or returning to the list has no effect
  on the count. **Remove search** deletes its filters and alerts. Neither action changes
  a job's status.

Alerts use the local database. Run a regular fetch or use a scheduled worker to discover
jobs. Saving a search doesn't start a fetch or send an external notification.

## Read just the changes

```console
hj agent searches
{"3":2}
hj agent searches 3 --after 0
{"ids":[92,84]}
```

The first command returns only searches with unread matches, keyed by search ID. Stop at
`{}`. One page holds up to 50 IDs. Pass `next_after` back to `--after` until it disappears. Look up
details only for relevant IDs with `hj agent job ID`. These commands keep the batch unread
until the applicant marks it seen.

## Paging

**Previous** and **Next** use the ordering date and job ID. When jobs leave a filtered
list, the next page still starts after the last row you saw. New jobs above that row
appear when you return to the start. Browser history keeps the cursor. Existing
`#/jobs?scope=all&page=2` links still open by page number.
