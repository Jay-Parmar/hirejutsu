# Hirejutsu merge requests

[Open the ordered checklist](PR_CHECKLIST.md) | [Open requests against main](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20is%3Aopen%20base%3Amain)

Use the links in order. Each step includes the work above it. Select **Create a merge commit** after review and passing checks. Each diff starts at the preceding step's commit. The review comments are suggestions you can edit before posting.

## Local verification

**All 3,823 current test IDs passed across Windows runs with Python 3.13.3.** The full run at `32adb02` passed 3,802 checks. Six Settings tests still expected the old section list or matched two buttons. A follow-up run passed 420 integration checks, including the new regressions. After the selectors and section list were updated, all 25 Settings and writing browser checks passed. Matching the logs against the final collection found no missing test IDs. The focused runs overlap.

On an isolated 100-job queue, all 100 drafts stayed unapproved. The next writing scan used one SQL read, one resume-bank read and zero example rebuilds. Idle worker, writing and dispatch checks printed zero bytes. The unchanged inbox printed `{}`. These measurements exclude external model tokens.

The Windows tests use local profiles and synthetic employer forms in Edge. Live portal compatibility, external writers, message delivery and hosted CI require separate verification. The Windows writer uses a private job object. The POSIX process-group path was not exercised here.

With the development and browser dependencies installed, run the suite from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short
```

## Before using the changes

- A source refresh can correct older pay and publication data. Local searches keep their existing values until then.
- Existing plans start tracking document metadata the next time they are prepared. A file timestamp change can trigger a recheck. Fill still verifies file contents.
- Check the visible Workday account before filling. Reconfirm answers saved with only a hostname for the intended career site.
- Review the latest registered LinkedIn exports in **People**. Earlier unindexed reports stay on disk. Regenerate unsent drafts from exports that predate the posting checks. Mark a message sent only after sending it yourself.
- [Optional playbooks](docs/portal-playbooks.md) require explicit employer boards and verified controls. SmartRecruiters, Recruitee and Workable stay manual by default. Filling can share personal details and files. The applicant reviews and submits.
- [Local writing](docs/writing.md) uses a trusted command only when invoked. Reuse is opt-in. Every suggestion needs approval in a live form.
- [Search alerts](docs/saved-searches.md) and [worker changes](docs/agent-worker.md) stay on this PC. No worker, model or schedule is enabled by merging these branches.
- Check [individual follow-ups](docs/follow-up-actions.md) and [interview rounds](docs/pipeline.md) before recording actions. The app does not contact anyone when a card moves.
- Daily targets start at zero. Insights uses the configured response window, 30 days by default. Check mature sample sizes when comparing channels and resumes.

## 01. Report blocked searches and preserve LinkedIn details

`fix/agent-source-results` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Fagent-source-results%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/db2cc760802e42d2ff1658a01659f048ecf500f2...fix/agent-source-results) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/agent-source-results?expand=1&title=Report%20blocked%20searches%20and%20preserve%20LinkedIn%20details&body=Keep%20board%20diagnostics%20active%20during%20quiet%20runs.%20Reuse%20descriptions%20for%2024%20hours%20only%20when%20the%20posting%20still%20matches.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_agent.py%20tests%2Ftest_jobspy_health.py%20tests%2Ftest_linkedin_details.py%0A%60%60%60)

Keep board diagnostics active during quiet runs. Reuse descriptions for 24 hours only when the posting still matches.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_agent.py tests/test_jobspy_health.py tests/test_linkedin_details.py
```

**Suggested review comment**

> Check that a logged rate limit stops the next search, stays eligible for retry and prints no private error text.

## 02. Track when and how an application was submitted

`feature/submission-dates` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fsubmission-dates%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/e8f51521b1629a1c70af73d126c2e0e3e720359a...feature/submission-dates) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/submission-dates?expand=1&title=Track%20when%20and%20how%20an%20application%20was%20submitted&body=Record%20a%20local%20submission%20date%20and%20channel%20in%20the%20CLI%20and%20desktop.%20Separate%20missing%20dates%20and%20channels%20in%20Insights%20and%20group%20confirmed%20resume%20versions%20by%20file%20content.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_record_applied.py%20tests%2Ftest_followups.py%20tests%2Ftest_learning.py%20tests%2Ftest_ui_stats.py%20tests%2Ftest_ui_applications_browser.py%0A%60%60%60)

Record a local submission date and channel in the CLI and desktop. Separate missing dates and channels in Insights and group confirmed resume versions by file content.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_record_applied.py tests/test_followups.py tests/test_learning.py tests/test_ui_stats.py tests/test_ui_applications_browser.py
```

**Suggested review comment**

> Try logging a submission from last week against a job saved today. Check its follow-up date and repeat the entry to verify the first receipt stays intact.

## 03. Align search filters and preserve open salary ranges

`fix/search-and-pay` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Fsearch-and-pay%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/a4fb03ca77cb1762cc20f271bdd2e3a0db234d8e...fix/search-and-pay) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/search-and-pay?expand=1&title=Align%20search%20filters%20and%20preserve%20open%20salary%20ranges&body=Add%20cursor%20searches%20and%20shared%20age%2C%20remote%20and%20open%20filters.%20Read%20pay%20units%20near%20each%20amount%20and%20distinguish%20publication%20dates%20from%20later%20edits.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_agent_jobs.py%20tests%2Ftest_job_filters.py%20tests%2Ftest_salary.py%20tests%2Ftest_greenhouse.py%20tests%2Ftest_report.py%0A%60%60%60)

Add cursor searches and shared age, remote and open filters. Read pay units near each amount and distinguish publication dates from later edits.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_agent_jobs.py tests/test_job_filters.py tests/test_salary.py tests/test_greenhouse.py tests/test_report.py
```

**Suggested review comment**

> Check that saving the first five of seven results leaves the last two accessible by cursor. A starting salary should leave the upper end open.

## 04. Check Workday account and role details before filling

`fix/workday-review` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Fworkday-review%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/718f79bbd1a8a7e8658b14957d5aa9903ca55acf...fix/workday-review) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/workday-review?expand=1&title=Check%20Workday%20account%20and%20role%20details%20before%20filling&body=Check%20visible%20account%20details%20before%20editing%20controls%20and%20uploading%20files.%20Scope%20saved%20answers%20to%20one%20career%20site%20and%20match%20employment%20rows%20by%20role%20and%20dates.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_workday_forms.py%20tests%2Ftest_workday_browser.py%20tests%2Ftest_confirmed_answers.py%20tests%2Ftest_ui_workday.py%20tests%2Ftest_ui_fill.py%0A%60%60%60)

Check visible account details before editing controls and uploading files. Scope saved answers to one career site and match employment rows by role and dates.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_workday_forms.py tests/test_workday_browser.py tests/test_confirmed_answers.py tests/test_ui_workday.py tests/test_ui_fill.py
```

**Suggested review comment**

> Verify that a conflicting email leaves an empty form untouched and that positions at the same employer remain separate.

## 05. Keep one posting history and undo the latest decision

`fix/application-history` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Fapplication-history%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/9099c3b059121e5d46807e7947e123a66d710100...fix/application-history) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/application-history?expand=1&title=Keep%20one%20posting%20history%20and%20undo%20the%20latest%20decision&body=Share%20posting%20identity%20across%20saved%20links%2C%20picks%2C%20receipts%20and%20outreach.%20Guard%20Undo%20by%20event%20ID%20and%20require%20a%20fresh%20form%20review%20for%20a%20new%20attempt.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_posting_identity.py%20tests%2Ftest_record_applied.py%20tests%2Ftest_application_receipts.py%20tests%2Ftest_ui_job.py%20tests%2Ftest_agent_coverage.py%0A%60%60%60)

Share posting identity across saved links, picks, receipts and outreach. Guard Undo by event ID and require a fresh form review for a new attempt.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_posting_identity.py tests/test_record_applied.py tests/test_application_receipts.py tests/test_ui_job.py tests/test_agent_coverage.py
```

**Suggested review comment**

> Check a Workday link in two languages and two LinkedIn links for the same role. Undo should remove only the latest accidental receipt.

## 06. Share changed-plan detection and batch writing checks

`feature/agent-review` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fagent-review%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/f7fd341b5cdc725c1deb0d98196ebb7ba1732a76...feature/agent-review) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/agent-review?expand=1&title=Share%20changed-plan%20detection%20and%20batch%20writing%20checks&body=Keep%20changed%20plans%20out%20of%20review%20and%20writing%2C%20emit%20one%20worker%20event%20per%20change%2C%20and%20track%20assisted%20jobs%20separately.%20Batch%20pending%20and%20draft%20checks%20using%20one%20local%20example%20bank.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_plan_changes.py%20tests%2Ftest_writing_gate.py%20tests%2Ftest_writing.py%20tests%2Ftest_agent_worker.py%20tests%2Ftest_agent_coverage.py%0A%60%60%60)

Keep changed plans out of review and writing, emit one worker event per change, and track assisted jobs separately. Batch pending and draft checks using one local example bank.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_plan_changes.py tests/test_writing_gate.py tests/test_writing.py tests/test_agent_worker.py tests/test_agent_coverage.py
```

**Suggested review comment**

> Change a posting after a draft is saved. Confirm the worker emits one change, old questions disappear and a quiet check stays empty.

## 07. Continue unfinished applications from Today

`feature/desktop-review` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fdesktop-review%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/74ea92fe841d52e3bbed0e5e7468a3a200e33692...feature/desktop-review) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/desktop-review?expand=1&title=Continue%20unfinished%20applications%20from%20Today&body=Show%20open%20stages%20and%20earlier%20work%20on%20Today.%20Offer%20a%20manual%20confirmation%20after%20Workday%20review%20and%20use%20the%20exact%20event%20for%20Undo.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_ui_today.py%20tests%2Ftest_ui_browser.py%20tests%2Ftest_ui_applications_browser.py%20tests%2Ftest_ui_writing_browser.py%20tests%2Ftest_ui_run.py%20tests%2Ftest_ui_watch.py%20tests%2Ftest_ui_run_browser.py%0A%60%60%60)

Show open stages and earlier work on Today. Offer a manual confirmation after Workday review and use the exact event for Undo.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_ui_today.py tests/test_ui_browser.py tests/test_ui_applications_browser.py tests/test_ui_writing_browser.py tests/test_ui_run.py tests/test_ui_watch.py tests/test_ui_run_browser.py
```

**Suggested review comment**

> Check Today with no new picks and with a narrow window. Continue later must leave a Workday application open.

## 08. Review LinkedIn drafts and confirm sent messages locally

`feature/outreach-review` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Foutreach-review%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/258401834fd9a74801e61495c6d25bedaba394e0...feature/outreach-review) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/outreach-review?expand=1&title=Review%20LinkedIn%20drafts%20and%20confirm%20sent%20messages%20locally&body=Repair%20LinkedIn%20rewrites%20and%20cache%20refreshes.%20Require%20destination%20evidence%20for%20attachments.%20Review%20registered%20exports%20by%20company%20in%20People%20and%20record%20only%20sends%20confirmed%20by%20the%20user.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_linkedin_outreach.py%20tests%2Ftest_contacts.py%20tests%2Ftest_outreach.py%20tests%2Ftest_ui_linkedin.py%20tests%2Ftest_ui_people_screen.py%0A%60%60%60)

Repair LinkedIn rewrites and cache refreshes. Require destination evidence for attachments. Review registered exports by company in People and record only sends confirmed by the user.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_linkedin_outreach.py tests/test_contacts.py tests/test_outreach.py tests/test_ui_linkedin.py tests/test_ui_people_screen.py
```

**Suggested review comment**

> Review the recruiter source and attachment for a draft. Confirm that recording a send twice creates only one local contact note.

## 09. Recognize three manual portals and prefill submission records

`feature/manual-portals` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fmanual-portals%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/4faf7ecfa74403a86c0243479609ec72264d7d16...feature/manual-portals) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/manual-portals?expand=1&title=Recognize%20three%20manual%20portals%20and%20prefill%20submission%20records&body=Recognize%20scoped%20posting%20aliases%20on%20SmartRecruiters%2C%20Workable%20and%20Recruitee.%20Keep%20the%20form%20manual%20and%20bind%20local%20logging%20to%20the%20selected%20job.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_manual_destinations.py%20tests%2Ftest_ui_jobs.py%20tests%2Ftest_ui_applications_browser.py%0A%60%60%60)

Recognize scoped posting aliases on SmartRecruiters, Workable and Recruitee. Keep the form manual and bind local logging to the selected job.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_manual_destinations.py tests/test_ui_jobs.py tests/test_ui_applications_browser.py
```

**Suggested review comment**

> Check that changing the board or an unknown query parameter keeps two jobs distinct. Only the applicant opens the portal and confirms the submission.

## 10. Keep application dates and writing tasks consistent across views

`fix/review-consistency` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Freview-consistency%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/8baf6affccb7db92e33e230695b722472f4a8eee...fix/review-consistency) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/review-consistency?expand=1&title=Keep%20application%20dates%20and%20writing%20tasks%20consistent%20across%20views&body=Keep%20unknown%20dates%20out%20of%20weekly%20totals%20and%20show%20prior%20submissions%20after%20a%20reset.%20Detect%20document%20changes%20on%20prepared%20plans.%20Classify%20questions%20using%20the%20full%20form%20and%20read%20only%20the%20requested%20job.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_agent.py%20tests%2Ftest_track.py%20tests%2Ftest_ui_stats.py%20tests%2Ftest_ui_job.py%20tests%2Ftest_writing_gate.py%20tests%2Ftest_plan_changes.py%20tests%2Ftest_plan_documents.py%0A%60%60%60)

Keep unknown dates out of weekly totals and show prior submissions after a reset. Detect document changes on prepared plans. Classify questions using the full form and read only the requested job.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_agent.py tests/test_track.py tests/test_ui_stats.py tests/test_ui_job.py tests/test_writing_gate.py tests/test_plan_changes.py tests/test_plan_documents.py
```

**Suggested review comment**

> Check an interview with no submission date and a form with repeated field IDs. Neither should contribute misleading counts or prompts.

## 11. Recheck exported drafts before using a recruiter email

`fix/outreach-preflight` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Foutreach-preflight%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/e56428501f155ba919a0423ec278fb0df34f26fb...fix/outreach-preflight) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/outreach-preflight?expand=1&title=Recheck%20exported%20drafts%20before%20using%20a%20recruiter%20email&body=Withhold%20resumes%20on%20conflicting%20company%20evidence.%20Verify%20the%20posting%20and%20exported%20file%20before%20showing%20an%20unsent%20draft.%20Copy%20email%20text%20without%20claiming%20that%20a%20file%20is%20attached.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_contacts.py%20tests%2Ftest_outreach.py%20tests%2Ftest_linkedin_outreach.py%20tests%2Ftest_ui_linkedin.py%20tests%2Ftest_ui_people_screen.py%0A%60%60%60)

Withhold resumes on conflicting company evidence. Verify the posting and exported file before showing an unsent draft. Copy email text without claiming that a file is attached.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_contacts.py tests/test_outreach.py tests/test_linkedin_outreach.py tests/test_ui_linkedin.py tests/test_ui_people_screen.py
```

**Suggested review comment**

> Try an outdated export and a listing with conflicting company domains. Verify the draft cannot claim an unverified attachment.

## 12. Publish the ordered review checklist

`feature/review-handoff` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Freview-handoff%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/0b1589553a5ab6a7337722993593be11bac85419...feature/review-handoff) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/review-handoff?expand=1&title=Publish%20the%20ordered%20review%20checklist&body=Replace%20the%20completed%20checklist%20with%20the%20current%20branches%2C%20focused%20test%20commands%20and%20suggested%20review%20comments.%20Keep%20the%20previous%20guide%20available%20through%20its%20commit.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%0A%60%60%60)

Replace the completed checklist with the current branches, focused test commands and suggested review comments. Keep the previous guide available through its commit.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short
```

**Suggested review comment**

> Check that each creation link targets main and that the review links cover one step each.

## 13. Delay repeated source failures and show the next retry

`feature/source-recovery` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fsource-recovery%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/8280de71f5793535c63e04727a5e1dbb9ad97444...feature/source-recovery) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/source-recovery?expand=1&title=Delay%20repeated%20source%20failures%20and%20show%20the%20next%20retry&body=Back%20off%20failed%20sources%20in%20the%20scheduled%20worker%20and%20keep%20other%20sources%20active.%20Show%20the%20next%20eligible%20retry%20in%20Health.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_agent_worker.py%20tests%2Ftest_ui_health.py%0A%60%60%60)

Back off failed sources in the scheduled worker and keep other sources active. Show the next eligible retry in Health.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_agent_worker.py tests/test_ui_health.py
```

**Suggested review comment**

> Check an offline source next to a healthy one. Waiting should create no fetch rows, and the first usable result should reset the delay.

## 14. Show playbook coverage and where forms stop

`feature/automation-metrics` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fautomation-metrics%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/62e0e568aea761d744088526f2438929653931e9...feature/automation-metrics) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/automation-metrics?expand=1&title=Show%20playbook%20coverage%20and%20where%20forms%20stop&body=Compare%20handoffs%20over%20adjacent%20weeks.%20Break%20down%20interventions%20by%20portal%2C%20reason%20and%20next%20step%2C%20with%20links%20to%20open%20applications.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_ui_stats.py%20tests%2Ftest_ui_insights_screen.py%20tests%2Ftest_agent_coverage.py%0A%60%60%60)

Compare handoffs over adjacent weeks. Break down interventions by portal, reason and next step, with links to open applications.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_ui_stats.py tests/test_ui_insights_screen.py tests/test_agent_coverage.py
```

**Suggested review comment**

> Verify that the dashboard counts actual attempts separately from supported picks and shows no rate for an empty window.

## 15. Capture and pin a form structure without filling it

`feature/form-fixtures` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fform-fixtures%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/9a67c5701c2bbd3d928d713f1d92f745bb3ef2f0...feature/form-fixtures) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/form-fixtures?expand=1&title=Capture%20and%20pin%20a%20form%20structure%20without%20filling%20it&body=Add%20a%20local%20fixture%20recorder%20for%20supported%20job%20IDs.%20Keep%20free%20text%2C%20values%20and%20URLs%20out%20of%20samples.%20A%20changed%20pinned%20structure%20stops%20the%20fill.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_agent_fixture.py%20tests%2Ftest_applications_command.py%20tests%2Ftest_lever_application.py%0A%60%60%60)

Add a local fixture recorder for supported job IDs. Keep free text, values and URLs out of samples. A changed pinned structure stops the fill.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_agent_fixture.py tests/test_applications_command.py tests/test_lever_application.py
```

**Suggested review comment**

> Check that capturing a sample never uploads a file and that a changed baseline stops the first write.

## 16. Reserve questions and reuse unchanged writing context

`feature/shared-writing` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fshared-writing%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/10c400af5df2f10df65c72c974f48327548ad5ef...feature/shared-writing) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/shared-writing?expand=1&title=Reserve%20questions%20and%20reuse%20unchanged%20writing%20context&body=Reserve%20a%20batch%20for%2015%20minutes.%20Reject%20conflicting%20drafts%2C%20allow%20identical%20retries%20and%20size%20replies%20for%20Unicode.%20Reuse%20examples%20until%20the%20job%20or%20bank%20changes.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_writing.py%20tests%2Ftest_writing_gate.py%20tests%2Ftest_backup.py%0A%60%60%60)

Reserve a batch for 15 minutes. Reject conflicting drafts, allow identical retries and size replies for Unicode. Reuse examples until the job or bank changes.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_writing.py tests/test_writing_gate.py tests/test_backup.py
```

**Suggested review comment**

> Run two claimers together. Check disjoint work, expired leases, cache invalidation and a full batch of escaped answers.

## 17. Start a local writer only when a batch needs work

`feature/writer-dispatch` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fwriter-dispatch%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/ad33c0a87d72ae0ce599b5d3dffa9ca36f5379cb...feature/writer-dispatch) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/writer-dispatch?expand=1&title=Start%20a%20local%20writer%20only%20when%20a%20batch%20needs%20work&body=Send%20the%20selected%20batch%20to%20a%20trusted%20local%20command.%20Keep%20claim%20tokens%20local%2C%20validate%20one%20reply%20per%20field%20and%20save%20suggestions%20for%20review.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_agent_dispatch.py%20tests%2Ftest_writing_gate.py%0A%60%60%60)

Send the selected batch to a trusted local command. Keep claim tokens local, validate one reply per field and save suggestions for review.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_agent_dispatch.py tests/test_writing_gate.py
```

**Suggested review comment**

> Verify an empty queue starts no process and a partial or malformed reply leaves all claims available again.

## 18. Reuse experience answers with explicit permission

`feature/answer-memory` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fanswer-memory%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/5e61b1bb27c5db024d3b956ab1b33f4cdfcfe84b...feature/answer-memory) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/answer-memory?expand=1&title=Reuse%20experience%20answers%20with%20explicit%20permission&body=Let%20applicants%20remember%20eligible%20answers%20on%20this%20device.%20A%20matching%20question%20offers%20a%20suggestion%20that%20still%20requires%20a%20fresh%20approval.%20Support%20forgetting%20one%20or%20all.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_writing_memory.py%20tests%2Ftest_ui_writing_browser.py%20tests%2Ftest_writing_gate.py%0A%60%60%60)

Let applicants remember eligible answers on this device. A matching question offers a suggestion that still requires a fresh approval. Support forgetting one or all.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_writing_memory.py tests/test_ui_writing_browser.py tests/test_writing_gate.py
```

**Suggested review comment**

> Confirm saved answers stay tied to the same applicant and resume bank. Reuse must never authorize a fill.

## 19. Save job filters and review new matches

`feature/saved-searches` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fsaved-searches%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/bfbcb5678f963edd22a196e423bac099dfce0eed...feature/saved-searches) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/saved-searches?expand=1&title=Save%20job%20filters%20and%20review%20new%20matches&body=Use%20stable%20cursors%20in%20All%20jobs.%20Save%20searches%20locally%2C%20show%20unread%20matches%20and%20preserve%20arrivals%20during%20review.%20Add%20compact%20ID%20pages%20for%20agents.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_saved_searches.py%20tests%2Ftest_job_filters.py%20tests%2Ftest_ui_job_search_browser.py%0A%60%60%60)

Use stable cursors in All jobs. Save searches locally, show unread matches and preserve arrivals during review. Add compact ID pages for agents.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_saved_searches.py tests/test_job_filters.py tests/test_ui_job_search_browser.py
```

**Suggested review comment**

> Mark the visible batch seen while another job arrives. The new job should remain unread after paging back.

## 20. Track reminders, replies and snoozes per recipient

`feature/contact-followups` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fcontact-followups%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/bd4b8df38e796819248f07419478c61469e3699b...feature/contact-followups) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/contact-followups?expand=1&title=Track%20reminders%2C%20replies%20and%20snoozes%20per%20recipient&body=Link%20each%20follow-up%20to%20one%20recipient%20and%20one%20application%20attempt.%20Preserve%20earlier%20contact%20history%20and%20reject%20outdated%20actions%20from%20the%20desktop%2C%20CLI%20and%20reports.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_followup_actions.py%20tests%2Ftest_followups_command.py%20tests%2Ftest_ui_followups_screen.py%20tests%2Ftest_agent_tasks.py%0A%60%60%60)

Link each follow-up to one recipient and one application attempt. Preserve earlier contact history and reject outdated actions from the desktop, CLI and reports.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_followup_actions.py tests/test_followups_command.py tests/test_ui_followups_screen.py tests/test_agent_tasks.py
```

**Suggested review comment**

> Reply to one recipient from an older multi-contact record. Other reminders should stay due and no message should be sent.

## 21. Add the application board and employer timeline

`feature/application-pipeline` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fapplication-pipeline%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/9005555339fd96716dafcbc42c76483aa5e2d6db...feature/application-pipeline) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/application-pipeline?expand=1&title=Add%20the%20application%20board%20and%20employer%20timeline&body=Move%20jobs%20between%20stages%20after%20confirmation%2C%20schedule%20interview%20rounds%20and%20inspect%20related%20employer%20history.%20Include%20keyboard%20and%20touch%20controls.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_interviews.py%20tests%2Ftest_ui_pipeline.py%20tests%2Ftest_ui_pipeline_browser.py%0A%60%60%60)

Move jobs between stages after confirmation, schedule interview rounds and inspect related employer history. Include keyboard and touch controls.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_interviews.py tests/test_ui_pipeline.py tests/test_ui_pipeline_browser.py
```

**Suggested review comment**

> Check a reschedule and a new application attempt. Earlier rounds should remain in history without reappearing on the active schedule.

## 22. Compare interview outcomes over equal response windows

`feature/outcome-insights` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Foutcome-insights%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/7feeaf5102871a392acc3ff451a799197d593f8c...feature/outcome-insights) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/outcome-insights?expand=1&title=Compare%20interview%20outcomes%20over%20equal%20response%20windows&body=Use%20mature%20applications%20to%20compare%20channels%20and%20confirmed%20resumes.%20Add%20daily%20goals%2C%20weekly%20performance%20and%20skill%20gaps%20across%20active%20picks%20and%20saved%20jobs.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_learning.py%20tests%2Ftest_learning_daily.py%20tests%2Ftest_ui_goals.py%20tests%2Ftest_ui_skill_gaps.py%20tests%2Ftest_ui_insights_screen.py%0A%60%60%60)

Use mature applications to compare channels and confirmed resumes. Add daily goals, weekly performance and skill gaps across active picks and saved jobs.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_learning.py tests/test_learning_daily.py tests/test_ui_goals.py tests/test_ui_skill_gaps.py tests/test_ui_insights_screen.py
```

**Suggested review comment**

> Check the response window boundary and sample sizes. Rejections should not increase a channel's interview rate.

## 23. Enable selected Workable, SmartRecruiters and Recruitee boards

`feature/board-playbooks` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fboard-playbooks%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/83926090ed84b7338cfe4f9e95b564ae637de096...feature/board-playbooks) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/board-playbooks?expand=1&title=Enable%20selected%20Workable%2C%20SmartRecruiters%20and%20Recruitee%20boards&body=Keep%20new%20boards%20manual%20by%20default.%20Require%20a%20configured%20board%20and%20a%20recognized%20hosted%20form.%20Verify%20identity%2C%20posting%2C%20action%20and%20controls%20before%20writing.%20Include%20offline%20fixtures.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_board_targets.py%20tests%2Ftest_board_application.py%20tests%2Ftest_board_workflow.py%20tests%2Ftest_native_actions.py%20tests%2Ftest_agent_fixture.py%0A%60%60%60)

Keep new boards manual by default. Require a configured board and a recognized hosted form. Verify identity, posting, action and controls before writing. Include offline fixtures.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_board_targets.py tests/test_board_application.py tests/test_board_workflow.py tests/test_native_actions.py tests/test_agent_fixture.py
```

**Suggested review comment**

> Try an unlisted board and a form with a different submit action. Both must stop before any upload. Live compatibility is unverified.

## 24. Bound writer replies and clear stale examples

`fix/writing-guards` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Fwriting-guards%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/4945c6a0d76627ee1e9e5aeedfeff817144838a6...fix/writing-guards) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/writing-guards?expand=1&title=Bound%20writer%20replies%20and%20clear%20stale%20examples&body=Limit%20writer%20output%20and%20elapsed%20time.%20Enforce%20shortened%20field%20limits%2C%20reject%20unsuitable%20reusable%20replies%20and%20prevent%20late%20readers%20restoring%20replaced%20resume%20examples.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_agent_dispatch.py%20tests%2Ftest_writing_gate.py%20tests%2Ftest_writing_memory.py%0A%60%60%60)

Limit writer output and elapsed time. Enforce shortened field limits, reject unsuitable reusable replies and prevent late readers restoring replaced resume examples.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_agent_dispatch.py tests/test_writing_gate.py tests/test_writing_memory.py
```

**Suggested review comment**

> Check a writer that never reads stdin and one that keeps producing output. Failed batches should leave no drafts or claims.

## 25. Notify agents about new suggestions and saved searches

`feature/review-alerts` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Freview-alerts%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/6d147755aa3b84dbf41457528d99fc55eedc0544...feature/review-alerts) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/review-alerts?expand=1&title=Notify%20agents%20about%20new%20suggestions%20and%20saved%20searches&body=Include%20counts%20in%20the%20inbox%20and%20changed%20IDs%20in%20the%20worker%20feed.%20Skip%20repeated%20drafts%20and%20keep%20private%20text%20out%20of%20checkpoints.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_review_alerts.py%20tests%2Ftest_agent_worker.py%20tests%2Ftest_agent.py%0A%60%60%60)

Include counts in the inbox and changed IDs in the worker feed. Skip repeated drafts and keep private text out of checkpoints.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_review_alerts.py tests/test_agent_worker.py tests/test_agent.py
```

**Suggested review comment**

> Confirm identical retries stay quiet, changed profiles invalidate suggestions and the worker returns IDs only.

## 26. Rehearse the next interview using local examples

`feature/interview-practice` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Finterview-practice%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/4c7545fdf2f0377338b6b90ff7e19a013998c39c...feature/interview-practice) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/interview-practice?expand=1&title=Rehearse%20the%20next%20interview%20using%20local%20examples&body=Link%20the%20timeline%20to%20a%20round-specific%20practice%20view%20and%20local%20prep%20pack.%20Add%20a%20compact%20agent%20preview%20with%20optional%20evidence%20and%20fix%20narrow-screen%20navigation.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_agent_prep.py%20tests%2Ftest_practice.py%20tests%2Ftest_ui_practice_browser.py%20tests%2Ftest_ui_browser.py%0A%60%60%60)

Link the timeline to a round-specific practice view and local prep pack. Add a compact agent preview with optional evidence and fix narrow-screen navigation.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_agent_prep.py tests/test_practice.py tests/test_ui_practice_browser.py tests/test_ui_browser.py
```

**Suggested review comment**

> Check a scheduled interview and a job with no resume evidence. No unsupported claims or private round notes should appear in the agent preview.

## 27. Keep alerts accurate when matches or resume examples change

`fix/agent-alerts` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Fagent-alerts%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/32adb02bdae36f51acb1bca539bceb29165b4d1f...fix/agent-alerts) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/agent-alerts?expand=1&title=Keep%20alerts%20accurate%20when%20matches%20or%20resume%20examples%20change&body=Check%20membership%20changes%20even%20if%20the%20count%20and%20newest%20ID%20stay%20unchanged.%20Keep%20jobs%2C%20reminders%20and%20search%20alerts%20available%20when%20resume%20examples%20cannot%20load.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_review_alerts.py%20tests%2Ftest_saved_searches.py%20tests%2Ftest_agent_worker.py%0A%60%60%60)

Check membership changes even if the count and newest ID stay unchanged. Keep jobs, reminders and search alerts available when resume examples cannot load.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_review_alerts.py tests/test_saved_searches.py tests/test_agent_worker.py
```

**Suggested review comment**

> Swap two unread matches without changing the count. Confirm one alert and no duplicate when the resume bank is repaired.

## 28. Keep goals and confirmed resume matches after restore

`fix/profile-history` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Fprofile-history%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/d4c70a362afd32166ea52a81cb0b2d2954e8c84e...fix/profile-history) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/profile-history?expand=1&title=Keep%20goals%20and%20confirmed%20resume%20matches%20after%20restore&body=Restore%20daily%20targets%20and%20match%20renamed%20configured%20resumes%20by%20content.%20Keep%20interview%20packs%20usable%20when%20an%20alternate%20is%20missing.%20Count%20direct%20hiring-team%20replies%20when%20checking%20for%20silence.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_backup.py%20tests%2Ftest_prep_command.py%20tests%2Ftest_learning_daily.py%0A%60%60%60)

Restore daily targets and match renamed configured resumes by content. Keep interview packs usable when an alternate is missing. Count direct hiring-team replies when checking for silence.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_backup.py tests/test_prep_command.py tests/test_learning_daily.py
```

**Suggested review comment**

> Verify the restored pack uses the submitted resume. Only a hiring-team reply on this attempt should lift the silence penalty independently of outcomes.

## 29. Require a live form session for approval and contain timed out writers

`fix/runner-ownership` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Frunner-ownership%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/367dbf8bca1fd2a712de8be3e65dea2a66c10789...fix/runner-ownership) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/runner-ownership?expand=1&title=Require%20a%20live%20form%20session%20for%20approval%20and%20contain%20timed%20out%20writers&body=Recheck%20the%20application%20runner%20before%20approving%20or%20saving%20an%20answer.%20Retire%20interrupted%20sessions%20before%20inspecting%20a%20form.%20Stop%20local%20writer%20subprocesses%20when%20a%20batch%20times%20out%20or%20exceeds%20its%20budget.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_agent_dispatch.py%20tests%2Ftest_agent_fixture.py%20tests%2Ftest_writing.py%20tests%2Ftest_writing_memory.py%20tests%2Ftest_writing_browser.py%0A%60%60%60)

Recheck the application runner before approving or saving an answer. Retire interrupted sessions before inspecting a form. Stop local writer subprocesses when a batch times out or exceeds its budget.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_agent_dispatch.py tests/test_agent_fixture.py tests/test_writing.py tests/test_writing_memory.py tests/test_writing_browser.py
```

**Suggested review comment**

> Simulate a browser crash. Approval and saving for reuse should both fail. Verify that a timed out wrapper cannot continue its batch in a child process.

## 30. Distinguish the Settings save action from saved answers

`fix/settings-review` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afix%2Fsettings-review%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/becaf062737c6dee661f3e9284aebad6c5e40bbd...fix/settings-review) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...fix/settings-review?expand=1&title=Distinguish%20the%20Settings%20save%20action%20from%20saved%20answers&body=Update%20the%20browser%20checks%20to%20cover%20the%20Saved%20answers%20section.%20Select%20the%20exact%20Save%20button%20so%20clearing%20suggestions%20remains%20a%20separate%20action.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%20tests%2Ftest_ui_settings_screen.py%20tests%2Ftest_ui_writing_browser.py%0A%60%60%60)

Update the browser checks to cover the Saved answers section. Select the exact Save button so clearing suggestions remains a separate action.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests/test_ui_settings_screen.py tests/test_ui_writing_browser.py
```

**Suggested review comment**

> Verify editing settings still saves only changed fields and removing saved answers always asks for confirmation.

## 31. Publish the automation guide and ordered merge links

`feature/automation-handoff` into `main` | [Find PR](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fautomation-handoff%20base%3Amain) | [Review changes](https://github.com/Jay-Parmar/hirejutsu/compare/72b61a2f7c0fdf535edc47f67fce6a48df136274...feature/automation-handoff) | [Create PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/automation-handoff?expand=1&title=Publish%20the%20automation%20guide%20and%20ordered%20merge%20links&body=Update%20the%20agent%20command%20reference%20and%20map%20every%20pending%20branch%20to%20its%20focused%20checks%2C%20proposed%20review%20comment%20and%20GitHub%20creation%20link.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%0A%60%60%60)

Update the agent command reference and map every pending branch to its focused checks, proposed review comment and GitHub creation link.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short
```

**Suggested review comment**

> Check the branch order against main, then confirm each comparison starts at the preceding tip and all creation links target main.

## One combined PR

If none of these branches has merged and you prefer one review, use [the full diff](https://github.com/Jay-Parmar/hirejutsu/compare/db2cc760802e42d2ff1658a01659f048ecf500f2...feature/automation-handoff) and [create one combined PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/automation-handoff?expand=1&title=Improve%20Hirejutsu%20automation%2C%20application%20review%20and%20interview%20tracking&body=Add%20local%20job%20search%20alerts%2C%20a%20shared%20writing%20queue%2C%20opt-in%20board%20playbooks%2C%20verified%20handoffs%2C%20individual%20follow-ups%2C%20an%20application%20board%2C%20interview%20practice%20and%20outcome%20reporting.%20Keep%20final%20approvals%2C%20messages%20and%20submissions%20with%20the%20applicant.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%0A%60%60%60). This replaces all 31 steps above. Do not open both routes.
