# Hirejutsu merge requests

[Open the ordered checklist](PR_CHECKLIST.md) | [Open requests against main](https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20is%3Aopen%20base%3Amain)

Use the links in order. Each step includes the work above it. Select **Create a merge commit** after review and passing checks. Each diff starts at the preceding step's commit. The review comments are suggestions you can edit before posting.

## Local verification

**3,578 tests passed across two runs on Windows with Python 3.13.3.** The combined run passed 3,575. Two launcher tests passed after clearing an inherited PYTHONPATH that hid their stand-in. A browser test passed after waiting for the consent question inside Applications. The rerun passed all three. The application source was identical in both runs.

Checking 100 saved drafts took one SQL query and one read of the resume examples. The starting commit needed 501 queries and 100 reads. An unchanged worker and an empty writing check each returned zero bytes. These counts measure local work and output. External token use was not metered.

The checks use synthetic profiles and local Edge fixtures. A simulated provider covers the optional rewrite path. Live employer pages, model usage, message delivery and hosted CI need separate verification.

With the development and browser dependencies installed, run the suite from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short
```

## Before using the changes

- A source refresh can correct older pay and publication data. Local searches keep their existing values until then.
- Existing plans start tracking document metadata the next time they are prepared. A file timestamp change can trigger a recheck. Fill still verifies file contents.
- Check the visible Workday account before filling. Reconfirm answers saved with only a hostname for the intended career site.
- Review the latest registered LinkedIn exports in **People**. Earlier unindexed reports stay on disk. Regenerate unsent drafts from exports that predate the posting checks. Mark a message sent only after sending it yourself.
- Keep the job form and final submission with the applicant on SmartRecruiters, Recruitee and Workable. Only the local tracking form is prefilled.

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

## One combined PR

If none of these branches has merged and you prefer one review, use [the full diff](https://github.com/Jay-Parmar/hirejutsu/compare/db2cc760802e42d2ff1658a01659f048ecf500f2...feature/review-handoff) and [create one combined PR](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/review-handoff?expand=1&title=Improve%20Hirejutsu%20application%20review%2C%20search%20and%20outreach&body=Keep%20local%20agent%20runs%20small%2C%20surface%20changed%20applications%20and%20source%20failures%2C%20protect%20Workday%20steps%20and%20record%20verified%20outcomes.%20Add%20a%20shared%20Today%20queue%2C%20manual%20portal%20handoffs%20and%20local%20review%20of%20unsent%20LinkedIn%20drafts.%20Submission%20and%20sending%20remain%20with%20the%20applicant.%0A%0A%23%23%20Verification%0A%0A%60%60%60powershell%0A.%5C.venv%5CScripts%5Cpython.exe%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%0A%60%60%60). This replaces all 12 steps above. Do not open both routes.
