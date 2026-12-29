# Hirejutsu merge requests

[Open the 25-step PR checklist](PR_CHECKLIST.md) for the merge order and creation links in one table.

GitHub calls these pull requests. Each branch includes the earlier changes. Choose **one** route to avoid duplicate reviews.

- **One combined PR** is the quickest route if the earlier branches are still open. [Review the full diff](https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/review-workflow) or [create the combined PR][create-all]. Start with the combined Windows checks and use the sections below for focused review.
- **Separate PRs** let you review smaller changes. Start at the first unmerged section. [Steps 14 through 25](#14-protect-scoring-explanations-and-measure-model-usage) cover the latest work. Some earlier branches rely on test updates later in the series. Run the full suite on the final branch.

The comments below are drafts for you to edit and post.

1. Use **Find PR** to check for an existing request. **Review changes** isolates that step against the previous branch tip.
2. Once the previous step is merged, select **Create PR**. Check the base is `main` and the head matches the listed branch. The link fills in the title, summary and test command.
3. Post the suggested comment in **Conversation** or attach a specific question to a line in **Files changed**.
4. After review and checks, choose **Create a merge commit**. This keeps the shared commits in the history. If a step is squashed or rebased, check the next diff for repeated commits before continuing.

The series starts at [`76b365b`](https://github.com/Jay-Parmar/hirejutsu/commit/76b365bc94810858e56fd76c3604e697a5e0d0cc). The browser tests use local fixtures with Playwright and Edge. Run the listed checks from the matching branch with the project environment active. Leave submission to the applicant.

## 01. Prepare and fill Lever applications for review

`feature/lever-applications`  |  [Create PR][create-01]  |  [Review changes][diff-01]  |  [Find PR][find-01]

Bind documents to the saved job, store the application plan and fill the verified Lever form. The applicant reviews and submits it in the browser.

```powershell
python -m pytest -q tests/test_application_store.py tests/test_applications_command.py tests/test_lever_application.py tests/test_fill_files.py
```

**Suggested comment**

> Could you check that two roles at one company get separate attachments and that a redirect to another posting stops the fill?

## 02. Add a desktop application inbox

`feature/application-inbox`  |  [Create PR][create-02]  |  [Review changes][diff-02]  |  [Find PR][find-02]

Show open picks and prepared jobs in Applications. Let the applicant check attachments, prepare a job and follow the browser session.

```powershell
python -m pytest -q tests/test_ui_applications.py tests/test_ui_applications_browser.py
```

**Suggested comment**

> Please check that closing the form leaves the job unmarked until the applicant confirms they submitted it.

## 03. Support hosted Greenhouse applications

`feature/greenhouse-applications`  |  [Create PR][create-03]  |  [Review changes][diff-03]  |  [Find PR][find-03]

Use the same review flow on hosted Greenhouse boards. Check the company, job ID and destination before writing fields.

```powershell
python -m pytest -q tests/test_greenhouse_application.py tests/test_lever_application.py
```

**Suggested comment**

> Please check a hosted board, an embedded form and a redirect to another job. Only the matching hosted form should be filled.

## 04. Show daily progress and group desktop navigation

`feature/desktop-dashboard`  |  [Create PR][create-04]  |  [Review changes][diff-04]  |  [Find PR][find-04]

Group the sidebar by task, make quick search clickable and show the picks still awaiting review.

```powershell
python -m pytest -q tests/test_ui_browser.py tests/test_ui_today.py
```

**Suggested comment**

> Could you try New only, mark a pick and undo it? The counts, selection and original pick number should agree.

## 05. Filter applications and copy open questions

`feature/inbox-filters`  |  [Create PR][create-05]  |  [Review changes][diff-05]  |  [Find PR][find-05]

Filter the inbox by stage and search term. Copy a compact set of unanswered fields for a single application.

```powershell
python -m pytest -q tests/test_ui_applications_browser.py
```

**Suggested comment**

> Please check that Back restores the filters and that copied questions contain field labels and IDs without applicant answers.

## 06. Support hosted Ashby applications

`feature/ashby-applications`  |  [Create PR][create-06]  |  [Review changes][diff-06]  |  [Find PR][find-06]

Recognize Ashby application links, check the posting and fill supported fields. Leave incomplete questions for review.

```powershell
python -m pytest -q tests/test_ashby_application.py tests/test_applications_command.py
```

**Suggested comment**

> Please check that the runner stays inside the selected application, leaves survey choices alone and stops if the posting changes.

## 07. Accept dropped resumes during setup

`feature/resume-setup`  |  [Create PR][create-07]  |  [Review changes][diff-07]  |  [Find PR][find-07]

Support drag and drop alongside the file picker and keep setup progress readable in narrow windows.

```powershell
python -m pytest -q tests/test_ui_setup_screen.py tests/test_ui_setup.py
```

**Suggested comment**

> Could you try an oversized file and an unsupported file, then pick a valid resume? Setup should recover without losing the current step.

## 08. List unanswered application questions as JSON

`feature/application-questions`  |  [Create PR][create-08]  |  [Review changes][diff-08]  |  [Find PR][find-08]

Collect pending fields for open applications in pages of ten with the job ID, title, company and field labels.

```powershell
python -m pytest -q tests/test_applications_command.py tests/test_application_store.py
```

**Suggested comment**

> Please check that the second page starts after the last returned job ID and that closed jobs and saved answers stay out of the output.

## 09. Verify applicant details and attachments before review

`feature/application-safety`  |  [Create PR][create-09]  |  [Review changes][diff-09]  |  [Find PR][find-09]

Check the applicant before uploading, verify document contents and recheck the filled form. Keep published results after a restart and page through queue stages.

```powershell
python -m pytest -q tests/test_fill_files.py tests/test_applications_command.py tests/test_application_store.py tests/test_lever_application.py tests/test_greenhouse_application.py tests/test_ashby_application.py
```

**Suggested comment**

> Please try a different prefilled email and a replaced resume with the same filename. Neither should reach ready for review. Also check that saved questions survive an interruption.

## 10. Speed up ranking and skip closed jobs in daily tasks

`feature/daily-workflow`  |  [Create PR][create-10]  |  [Review changes][diff-10]  |  [Find PR][find-10]

Skip unnecessary skill searches, refresh cached scores when inputs change and exclude closed postings from review and outreach. Keep prior contacts and pick numbers.

```powershell
python -m pytest -q tests/test_ranking.py tests/test_ai.py tests/test_track.py tests/test_ui_today.py tests/test_ui_outreach.py tests/test_ui_referrals.py
```

**Suggested comment**

> Could you close the middle pick and verify that the next pick keeps its number across Today, referrals and recruiter drafts? Please also compare the ranking order on unchanged inputs.

## 11. Search all jobs and prepare applications from job details

`feature/desktop-workflow`  |  [Create PR][create-11]  |  [Review changes][diff-11]  |  [Find PR][find-11]

Add paged search for every posting, open the selected application by ID and protect unsaved edits in Settings and Your details. Include the merge guide.

```powershell
python -m pytest -q tests/test_ui_job_search_browser.py tests/test_ui_applications_browser.py tests/test_ui_settings_screen.py tests/test_ui_details_screen.py
```

**Suggested comment**

> Please search for a new job outside today's picks and prepare it. Check that the inbox shows only that ID. Then cancel a navigation away from an edited profile and check the draft.

## 12. Run the daily workflow with compact agent commands

`feature/agent-workflow`  |  [Create PR][create-12]  |  [Review changes][diff-12]  |  [Find PR][find-12]

Rank and prepare jobs locally in one call, check for changes and request details only when needed. Keep form submission with the applicant.

```powershell
python -m pytest -q tests/test_agent.py tests/test_agent_run.py tests/test_agent_jobs.py tests/test_agent_tasks.py tests/test_cli.py
```

**Suggested comment**

> Please try a ten-job local run with AI enabled, then repeat it with the inbox revision. Check that the second response is empty, no model was called and partial failures still appear.

## 13. Reuse model replies and limit the context for custom answers

`feature/model-reuse`  |  [Create PR][create-13]  |  [Review changes][diff-13]  |  [Find PR][find-13]

Reuse matching AI replies locally for seven days, trim extra prompt spacing and allow a refresh or opt-out. Let an agent request up to three relevant work examples for one open application.

```powershell
python -m pytest -q tests/test_agent.py tests/test_ai.py tests/test_ai_command.py tests/test_store.py tests/test_outreach_command.py tests/test_ui_outreach.py
```

**Suggested comment**

> Please check that repeated prompts skip the provider and changed inputs request a fresh reply. For a custom question, verify that examples appear only when requested for one job.

## 14. Protect scoring explanations and measure model usage

`feature/model-privacy`  |  [Create PR][create-14]  |  [Review changes][diff-14]  |  [Find PR][find-14]

Remove provider response bodies from errors and reject explanations that echo private inputs. Count calls, reused results and reported tokens locally. Show portal handoffs in Insights.

```powershell
python -m pytest -q tests/test_ai.py tests/test_ai_command.py tests/test_ui_stats.py
```

**Suggested comment**

> Please check the logs and exports with a fake provider that echoes the resume. Verify the usage summary distinguishes reported tokens from unmetered requests.

## 15. Preview local backups, restores and cleanup

`feature/local-recovery`  |  [Create PR][create-15]  |  [Review changes][diff-15]  |  [Find PR][find-15]

Replace YAML files atomically. Preview backups, verify a local snapshot before restoring to a new profile and preview removal of old untracked data.

```powershell
python -m pytest -q tests/test_backup.py tests/test_yamlfile.py tests/test_store.py
```

**Suggested comment**

> Please interrupt a settings write and restore a synthetic profile. Confirm history survives while browser sessions and cached model replies stay out.

## 16. Keep each vacancy tied to its original destination

`feature/posting-identity`  |  [Create PR][create-16]  |  [Review changes][diff-16]  |  [Find PR][find-16]

Distinguish hosted posting IDs, locations and technical titles. Prevent duplicate picks and plans across sources. Preserve work requirements when a nearby clause says sponsorship is unavailable.

```powershell
python -m pytest -q tests/test_posting_identity.py tests/test_eligibility.py tests/test_direct.py tests/test_ranking.py
```

**Suggested comment**

> Please try a repeated posting through a second source and two roles at different locations. Only the repeated posting should be suppressed.

## 17. Keep refreshes in order and surface source failures

`feature/source-health`  |  [Create PR][create-17]  |  [Review changes][diff-17]  |  [Find PR][find-17]

Refresh changed or expired details. Save each source atomically, skip stale runs and recheck concurrent picks. Show source health and let users retry failed sources without sending a report.

```powershell
python -m pytest -q tests/test_pipeline.py tests/test_ats.py tests/test_ui_health.py tests/test_store.py tests/test_daily_command.py
```

**Suggested comment**

> Please finish two refreshes in reverse order and check the latest listing wins. Confirm a failed refresh and a successful empty board look different.

## 18. Track submissions and follow-ups by attempt

`feature/application-receipts`  |  [Create PR][create-18]  |  [Review changes][diff-18]  |  [Find PR][find-18]

Save a receipt for each application, distinguish confirmed files from estimates and use that history for interview preparation. Align follow-ups and eligibility for new outreach.

```powershell
python -m pytest -q tests/test_application_receipts.py tests/test_learning.py tests/test_prep.py tests/test_ui_followups.py tests/test_outreach.py tests/test_referrals.py
```

**Suggested comment**

> Please reset a synthetic application after an interview and apply again. Check the old interview stays in history and the new attempt has its own follow-up date.

## 19. Run a quiet local worker and read only changed jobs

`feature/agent-worker`  |  [Create PR][create-19]  |  [Review changes][diff-19]  |  [Find PR][find-19]

Add stable cursors, interrupted session detection and a local event log. Rank and prepare jobs without calling a model. Provide an optional schedule and a coverage summary.

```powershell
python -m pytest -q tests/test_agent.py tests/test_agent_worker.py tests/test_agent_schedule.py tests/test_agent_coverage.py
```

**Suggested comment**

> Please drain a changing queue and rerun the worker with no changes. Confirm no model, browser, notification or installation runs during a routine pass.

## 20. Verify applicants and match sensitive answers to exact questions

`feature/verified-answers`  |  [Create PR][create-20]  |  [Review changes][diff-20]  |  [Find PR][find-20]

Use the same guarded hosted form flow for saved jobs and pasted links. Check identity after uploads, require scoped answers for sensitive facts and leave unsupported decisions to the applicant.

```powershell
python -m pytest -q tests/test_confirmed_answers.py tests/test_workday_forms.py tests/test_fill_command.py tests/test_lever_application.py
```

**Suggested comment**

> Please check the seven sensitive questions in the local Lever fixture. Confirm a mismatched account stops further writes and missing facts stay blank.

## 21. Make the desktop application queue faster to review

`feature/review-queue`  |  [Create PR][create-21]  |  [Review changes][diff-21]  |  [Find PR][find-21]

Page and search the queue. Show destination, changed plan details and attachment confirmations. Preserve setup edits, fix keyboard selection and preview search rules before saving.

```powershell
python -m pytest -q tests/test_ui_applications.py tests/test_ui_applications_browser.py tests/test_ui_settings_screen.py tests/test_ui_setup_screen.py tests/test_ui_insights_screen.py
```

**Suggested comment**

> Please change a prepared job, filter a large queue and submit a synthetic outcome manually. Check focus and file confirmation remain tied to the selected job.

## 22. Review a proposed answer before using it once

`feature/writing-review`  |  [Create PR][create-22]  |  [Review changes][diff-22]  |  [Find PR][find-22]

Collect only unanswered writing prompts, accept draft batches with supporting evidence and let the applicant edit and approve one field in the open browser.

```powershell
python -m pytest -q tests/test_writing.py tests/test_writing_browser.py tests/test_ui_writing_browser.py tests/test_applications_command.py
```

**Suggested comment**

> Please change the field or profile after drafting and confirm the draft cannot write to the changed form. A valid approval should fill one field without submitting.

## 23. Tighten recovery and verify application links before writing

`feature/recovery-checks`  |  [Create PR][create-23]  |  [Review changes][diff-23]  |  [Find PR][find-23]

Check snapshot contents and report cleanup, protect conflicting provider IDs, match pasted links against earlier applications and keep approved answers locked during browser updates. Add a Windows test workflow.

```powershell
python -m pytest -q tests/test_backup.py tests/test_report.py tests/test_pipeline.py tests/test_posting_identity.py tests/test_fill_command.py tests/test_writing_browser.py tests/test_ui_applications.py
```

**Suggested comment**

> Please check a pasted tracking URL against an earlier receipt and confirm a changed field stays empty. Check the Windows workflow uses isolated test data.

## 24. Limit optional model scoring to close decisions

`feature/score-window`  |  [Create PR][create-24]  |  [Review changes][diff-24]  |  [Find PR][find-24]

Allow an optional score margin around the last local pick. Skip uncontested lists, reuse matching scores and report how many picks changed. Leave agent ranking local.

```powershell
python -m pytest -q tests/test_ai.py tests/test_daily.py tests/test_agent_run.py tests/test_ai_command.py tests/test_daily_command.py
```

**Suggested comment**

> Please compare exact ties with a clear winner. Verify a clear winner makes no model request with the margin set and the default scoring path is unchanged.

## 25. Show changed requirements and send only unfinished writing to an agent

`feature/review-workflow`  |  [Create PR][create-25]  |  [Review changes][diff-25]  |  [Find PR][find-25]

Compare prepared posting excerpts, show answer sources and label the next action for unanswered fields. Suppress empty writing batches and protect saved links and local pick history during backup.

```powershell
python -m pytest -q tests/test_writing_gate.py tests/test_writing.py tests/test_writing_browser.py tests/test_confirmed_answers.py tests/test_ui_applications.py tests/test_ui_applications_browser.py tests/test_backup.py
```

**Suggested comment**

> Please compare an edited posting, run the quiet writing check before and after saving a draft, then verify a restored profile keeps receipts and clears approvals.

[create-01]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/lever-applications?expand=1&title=Prepare%20and%20fill%20Lever%20applications%20for%20review&body=Bind%20documents%20to%20the%20saved%20job%2C%20store%20the%20application%20plan%20and%20fill%20the%20verified%20Lever%20form.%20The%20applicant%20reviews%20and%20submits%20it%20in%20the%20browser.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_application_store.py%20tests%2Ftest_applications_command.py%20tests%2Ftest_lever_application.py%20tests%2Ftest_fill_files.py%0A%60%60%60
[diff-01]: https://github.com/Jay-Parmar/hirejutsu/compare/76b365bc94810858e56fd76c3604e697a5e0d0cc...feature/lever-applications
[find-01]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Flever-applications
[create-02]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/application-inbox?expand=1&title=Add%20a%20desktop%20application%20inbox&body=Show%20open%20picks%20and%20prepared%20jobs%20in%20Applications.%20Let%20the%20applicant%20check%20attachments%2C%20prepare%20a%20job%20and%20follow%20the%20browser%20session.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ui_applications.py%20tests%2Ftest_ui_applications_browser.py%0A%60%60%60
[diff-02]: https://github.com/Jay-Parmar/hirejutsu/compare/0060b510a2259ea823a522ee52d503b08099de6d...feature/application-inbox
[find-02]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fapplication-inbox
[create-03]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/greenhouse-applications?expand=1&title=Support%20hosted%20Greenhouse%20applications&body=Use%20the%20same%20review%20flow%20on%20hosted%20Greenhouse%20boards.%20Check%20the%20company%2C%20job%20ID%20and%20destination%20before%20writing%20fields.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_greenhouse_application.py%20tests%2Ftest_lever_application.py%0A%60%60%60
[diff-03]: https://github.com/Jay-Parmar/hirejutsu/compare/9c4c48d47179530d0f2e2a5f07d2845cb2e6d809...feature/greenhouse-applications
[find-03]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fgreenhouse-applications
[create-04]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/desktop-dashboard?expand=1&title=Show%20daily%20progress%20and%20group%20desktop%20navigation&body=Group%20the%20sidebar%20by%20task%2C%20make%20quick%20search%20clickable%20and%20show%20the%20picks%20still%20awaiting%20review.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ui_browser.py%20tests%2Ftest_ui_today.py%0A%60%60%60
[diff-04]: https://github.com/Jay-Parmar/hirejutsu/compare/587a3aab4218f8fb791c348ff933c23d88279763...feature/desktop-dashboard
[find-04]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fdesktop-dashboard
[create-05]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/inbox-filters?expand=1&title=Filter%20applications%20and%20copy%20open%20questions&body=Filter%20the%20inbox%20by%20stage%20and%20search%20term.%20Copy%20a%20compact%20set%20of%20unanswered%20fields%20for%20a%20single%20application.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ui_applications_browser.py%0A%60%60%60
[diff-05]: https://github.com/Jay-Parmar/hirejutsu/compare/78d9b7beea995aa5a30a9c969258d90f9ed47c70...feature/inbox-filters
[find-05]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Finbox-filters
[create-06]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/ashby-applications?expand=1&title=Support%20hosted%20Ashby%20applications&body=Recognize%20Ashby%20application%20links%2C%20check%20the%20posting%20and%20fill%20supported%20fields.%20Leave%20incomplete%20questions%20for%20review.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ashby_application.py%20tests%2Ftest_applications_command.py%0A%60%60%60
[diff-06]: https://github.com/Jay-Parmar/hirejutsu/compare/10c29ef3d750c0357a4c788f89062d5984c05cf5...feature/ashby-applications
[find-06]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fashby-applications
[create-07]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/resume-setup?expand=1&title=Accept%20dropped%20resumes%20during%20setup&body=Support%20drag%20and%20drop%20alongside%20the%20file%20picker%20and%20keep%20setup%20progress%20readable%20in%20narrow%20windows.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ui_setup_screen.py%20tests%2Ftest_ui_setup.py%0A%60%60%60
[diff-07]: https://github.com/Jay-Parmar/hirejutsu/compare/fd1ec58c5733f5c615d7974f9ca1921612ff5574...feature/resume-setup
[find-07]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fresume-setup
[create-08]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/application-questions?expand=1&title=List%20unanswered%20application%20questions%20as%20JSON&body=Collect%20pending%20fields%20for%20open%20applications%20in%20pages%20of%20ten%20with%20the%20job%20ID%2C%20title%2C%20company%20and%20field%20labels.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_applications_command.py%20tests%2Ftest_application_store.py%0A%60%60%60
[diff-08]: https://github.com/Jay-Parmar/hirejutsu/compare/d131f993b793f12a71d8e939b58265e2559909cd...feature/application-questions
[find-08]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fapplication-questions
[create-09]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/application-safety?expand=1&title=Verify%20applicant%20details%20and%20attachments%20before%20review&body=Check%20the%20applicant%20before%20uploading%2C%20verify%20document%20contents%20and%20recheck%20the%20filled%20form.%20Keep%20published%20results%20after%20a%20restart%20and%20page%20through%20queue%20stages.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_fill_files.py%20tests%2Ftest_applications_command.py%20tests%2Ftest_application_store.py%20tests%2Ftest_lever_application.py%20tests%2Ftest_greenhouse_application.py%20tests%2Ftest_ashby_application.py%0A%60%60%60
[diff-09]: https://github.com/Jay-Parmar/hirejutsu/compare/37b46a9b6054f191a85a36ddbcb7055189d6ce53...feature/application-safety
[find-09]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fapplication-safety
[create-10]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/daily-workflow?expand=1&title=Speed%20up%20ranking%20and%20skip%20closed%20jobs%20in%20daily%20tasks&body=Skip%20unnecessary%20skill%20searches%2C%20refresh%20cached%20scores%20when%20inputs%20change%20and%20exclude%20closed%20postings%20from%20review%20and%20outreach.%20Keep%20prior%20contacts%20and%20pick%20numbers.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ranking.py%20tests%2Ftest_ai.py%20tests%2Ftest_track.py%20tests%2Ftest_ui_today.py%20tests%2Ftest_ui_outreach.py%20tests%2Ftest_ui_referrals.py%0A%60%60%60
[diff-10]: https://github.com/Jay-Parmar/hirejutsu/compare/96669f04c0920fd8b31ce076f41cee0425422bc8...feature/daily-workflow
[find-10]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fdaily-workflow
[create-11]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/desktop-workflow?expand=1&title=Search%20all%20jobs%20and%20prepare%20applications%20from%20job%20details&body=Add%20paged%20search%20for%20every%20posting%2C%20open%20the%20selected%20application%20by%20ID%20and%20protect%20unsaved%20edits%20in%20Settings%20and%20Your%20details.%20Include%20the%20merge%20guide.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ui_job_search_browser.py%20tests%2Ftest_ui_applications_browser.py%20tests%2Ftest_ui_settings_screen.py%20tests%2Ftest_ui_details_screen.py%0A%60%60%60
[diff-11]: https://github.com/Jay-Parmar/hirejutsu/compare/646e7ba7fc9f90683c822cd3daeb43a1fb3d20e2...feature/desktop-workflow
[find-11]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fdesktop-workflow
[create-12]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/agent-workflow?expand=1&title=Run%20the%20daily%20workflow%20with%20compact%20agent%20commands&body=Rank%20and%20prepare%20jobs%20locally%20in%20one%20call%2C%20check%20for%20changes%20and%20request%20details%20only%20when%20needed.%20Keep%20form%20submission%20with%20the%20applicant.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_agent.py%20tests%2Ftest_agent_run.py%20tests%2Ftest_agent_jobs.py%20tests%2Ftest_agent_tasks.py%20tests%2Ftest_cli.py%0A%60%60%60
[diff-12]: https://github.com/Jay-Parmar/hirejutsu/compare/440ab0d373fc966d255f9eb5b17c7b172b9c20dc...feature/agent-workflow
[find-12]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fagent-workflow
[create-13]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/model-reuse?expand=1&title=Reuse%20model%20replies%20and%20limit%20the%20context%20for%20custom%20answers&body=Reuse%20matching%20AI%20replies%20locally%20for%20seven%20days%2C%20trim%20extra%20prompt%20spacing%20and%20allow%20a%20refresh%20or%20opt-out.%20Let%20an%20agent%20request%20up%20to%20three%20relevant%20work%20examples%20for%20one%20open%20application.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_agent.py%20tests%2Ftest_ai.py%20tests%2Ftest_ai_command.py%20tests%2Ftest_store.py%20tests%2Ftest_outreach_command.py%20tests%2Ftest_ui_outreach.py%0A%60%60%60
[diff-13]: https://github.com/Jay-Parmar/hirejutsu/compare/33c53b27bc98a72429de2d8f65b672b657ec2cbe...feature/model-reuse
[find-13]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fmodel-reuse
[create-14]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/model-privacy?expand=1&title=Protect%20scoring%20explanations%20and%20measure%20model%20usage&body=Remove%20provider%20response%20bodies%20from%20errors%20and%20reject%20explanations%20that%20echo%20private%20inputs.%20Count%20calls%2C%20reused%20results%20and%20reported%20tokens%20locally.%20Show%20portal%20handoffs%20in%20Insights.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ai.py%20tests%2Ftest_ai_command.py%20tests%2Ftest_ui_stats.py%0A%60%60%60
[diff-14]: https://github.com/Jay-Parmar/hirejutsu/compare/f0dd6a5eed276fec0445d7e802c80190945b185b...feature/model-privacy
[find-14]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fmodel-privacy
[create-15]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/local-recovery?expand=1&title=Preview%20local%20backups%2C%20restores%20and%20cleanup&body=Replace%20YAML%20files%20atomically.%20Preview%20backups%2C%20verify%20a%20local%20snapshot%20before%20restoring%20to%20a%20new%20profile%20and%20preview%20removal%20of%20old%20untracked%20data.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_backup.py%20tests%2Ftest_yamlfile.py%20tests%2Ftest_store.py%0A%60%60%60
[diff-15]: https://github.com/Jay-Parmar/hirejutsu/compare/fbc73c78541f2c0294d9a5d30b11490e9d18e88b...feature/local-recovery
[find-15]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Flocal-recovery
[create-16]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/posting-identity?expand=1&title=Keep%20each%20vacancy%20tied%20to%20its%20original%20destination&body=Distinguish%20hosted%20posting%20IDs%2C%20locations%20and%20technical%20titles.%20Prevent%20duplicate%20picks%20and%20plans%20across%20sources.%20Preserve%20work%20requirements%20when%20a%20nearby%20clause%20says%20sponsorship%20is%20unavailable.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_posting_identity.py%20tests%2Ftest_eligibility.py%20tests%2Ftest_direct.py%20tests%2Ftest_ranking.py%0A%60%60%60
[diff-16]: https://github.com/Jay-Parmar/hirejutsu/compare/a3060c497471bdfa240764bd94ad03f665886bcb...feature/posting-identity
[find-16]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fposting-identity
[create-17]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/source-health?expand=1&title=Keep%20refreshes%20in%20order%20and%20surface%20source%20failures&body=Refresh%20changed%20or%20expired%20details.%20Save%20each%20source%20atomically%2C%20skip%20stale%20runs%20and%20recheck%20concurrent%20picks.%20Show%20source%20health%20and%20let%20users%20retry%20failed%20sources%20without%20sending%20a%20report.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_pipeline.py%20tests%2Ftest_ats.py%20tests%2Ftest_ui_health.py%20tests%2Ftest_store.py%20tests%2Ftest_daily_command.py%0A%60%60%60
[diff-17]: https://github.com/Jay-Parmar/hirejutsu/compare/c5a2055fd2d76044b2f1d5216e1cd96131222d33...feature/source-health
[find-17]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fsource-health
[create-18]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/application-receipts?expand=1&title=Track%20submissions%20and%20follow-ups%20by%20attempt&body=Save%20a%20receipt%20for%20each%20application%2C%20distinguish%20confirmed%20files%20from%20estimates%20and%20use%20that%20history%20for%20interview%20preparation.%20Align%20follow-ups%20and%20eligibility%20for%20new%20outreach.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_application_receipts.py%20tests%2Ftest_learning.py%20tests%2Ftest_prep.py%20tests%2Ftest_ui_followups.py%20tests%2Ftest_outreach.py%20tests%2Ftest_referrals.py%0A%60%60%60
[diff-18]: https://github.com/Jay-Parmar/hirejutsu/compare/8389beb93bb7b1d99a18b00f55b431ca71ea3e43...feature/application-receipts
[find-18]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fapplication-receipts
[create-19]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/agent-worker?expand=1&title=Run%20a%20quiet%20local%20worker%20and%20read%20only%20changed%20jobs&body=Add%20stable%20cursors%2C%20interrupted%20session%20detection%20and%20a%20local%20event%20log.%20Rank%20and%20prepare%20jobs%20without%20calling%20a%20model.%20Provide%20an%20optional%20schedule%20and%20a%20coverage%20summary.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_agent.py%20tests%2Ftest_agent_worker.py%20tests%2Ftest_agent_schedule.py%20tests%2Ftest_agent_coverage.py%0A%60%60%60
[diff-19]: https://github.com/Jay-Parmar/hirejutsu/compare/92569e22ad356894b16d8658ed5cc43988c26aaa...feature/agent-worker
[find-19]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fagent-worker
[create-20]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/verified-answers?expand=1&title=Verify%20applicants%20and%20match%20sensitive%20answers%20to%20exact%20questions&body=Use%20the%20same%20guarded%20hosted%20form%20flow%20for%20saved%20jobs%20and%20pasted%20links.%20Check%20identity%20after%20uploads%2C%20require%20scoped%20answers%20for%20sensitive%20facts%20and%20leave%20unsupported%20decisions%20to%20the%20applicant.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_confirmed_answers.py%20tests%2Ftest_workday_forms.py%20tests%2Ftest_fill_command.py%20tests%2Ftest_lever_application.py%0A%60%60%60
[diff-20]: https://github.com/Jay-Parmar/hirejutsu/compare/639c37ff098699017d05b86fd274fa4c60753f35...feature/verified-answers
[find-20]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fverified-answers
[create-21]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/review-queue?expand=1&title=Make%20the%20desktop%20application%20queue%20faster%20to%20review&body=Page%20and%20search%20the%20queue.%20Show%20destination%2C%20changed%20plan%20details%20and%20attachment%20confirmations.%20Preserve%20setup%20edits%2C%20fix%20keyboard%20selection%20and%20preview%20search%20rules%20before%20saving.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ui_applications.py%20tests%2Ftest_ui_applications_browser.py%20tests%2Ftest_ui_settings_screen.py%20tests%2Ftest_ui_setup_screen.py%20tests%2Ftest_ui_insights_screen.py%0A%60%60%60
[diff-21]: https://github.com/Jay-Parmar/hirejutsu/compare/461cc7a4e9deca94e5a0a48539bf51b56a98b037...feature/review-queue
[find-21]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Freview-queue
[create-22]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/writing-review?expand=1&title=Review%20a%20proposed%20answer%20before%20using%20it%20once&body=Collect%20only%20unanswered%20writing%20prompts%2C%20accept%20draft%20batches%20with%20supporting%20evidence%20and%20let%20the%20applicant%20edit%20and%20approve%20one%20field%20in%20the%20open%20browser.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_writing.py%20tests%2Ftest_writing_browser.py%20tests%2Ftest_ui_writing_browser.py%20tests%2Ftest_applications_command.py%0A%60%60%60
[diff-22]: https://github.com/Jay-Parmar/hirejutsu/compare/5b37a3def3954ba26e8e76985ed3560fb68652f0...feature/writing-review
[find-22]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fwriting-review
[create-23]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/recovery-checks?expand=1&title=Tighten%20recovery%20and%20verify%20application%20links%20before%20writing&body=Check%20snapshot%20contents%20and%20report%20cleanup%2C%20protect%20conflicting%20provider%20IDs%2C%20match%20pasted%20links%20against%20earlier%20applications%20and%20keep%20approved%20answers%20locked%20during%20browser%20updates.%20Add%20a%20Windows%20test%20workflow.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_backup.py%20tests%2Ftest_report.py%20tests%2Ftest_pipeline.py%20tests%2Ftest_posting_identity.py%20tests%2Ftest_fill_command.py%20tests%2Ftest_writing_browser.py%20tests%2Ftest_ui_applications.py%0A%60%60%60
[diff-23]: https://github.com/Jay-Parmar/hirejutsu/compare/18de5a29ac2409019bfae1a6c0975a791e1a3255...feature/recovery-checks
[find-23]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Frecovery-checks
[create-24]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/score-window?expand=1&title=Limit%20optional%20model%20scoring%20to%20close%20decisions&body=Allow%20an%20optional%20score%20margin%20around%20the%20last%20local%20pick.%20Skip%20uncontested%20lists%2C%20reuse%20matching%20scores%20and%20report%20how%20many%20picks%20changed.%20Leave%20agent%20ranking%20local.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_ai.py%20tests%2Ftest_daily.py%20tests%2Ftest_agent_run.py%20tests%2Ftest_ai_command.py%20tests%2Ftest_daily_command.py%0A%60%60%60
[diff-24]: https://github.com/Jay-Parmar/hirejutsu/compare/268aaed15d666ffc9842c38b048f802edf93812a...feature/score-window
[find-24]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Fscore-window
[create-25]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/review-workflow?expand=1&title=Show%20changed%20requirements%20and%20send%20only%20unfinished%20writing%20to%20an%20agent&body=Compare%20prepared%20posting%20excerpts%2C%20show%20answer%20sources%20and%20label%20the%20next%20action%20for%20unanswered%20fields.%20Suppress%20empty%20writing%20batches%20and%20protect%20saved%20links%20and%20local%20pick%20history%20during%20backup.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20tests%2Ftest_writing_gate.py%20tests%2Ftest_writing.py%20tests%2Ftest_writing_browser.py%20tests%2Ftest_confirmed_answers.py%20tests%2Ftest_ui_applications.py%20tests%2Ftest_ui_applications_browser.py%20tests%2Ftest_backup.py%0A%60%60%60
[diff-25]: https://github.com/Jay-Parmar/hirejutsu/compare/bbe5d9abd5b8c993d9942f00194263b4e4c86bd6...feature/review-workflow
[find-25]: https://github.com/Jay-Parmar/hirejutsu/pulls?q=is%3Apr%20head%3Afeature%2Freview-workflow
[create-all]: https://github.com/Jay-Parmar/hirejutsu/compare/main...feature/review-workflow?expand=1&title=Prepare%20and%20review%20applications%20with%20a%20local%20worker&body=Bring%20the%20complete%20Hirejutsu%20update%20into%20main.%20Includes%20local%20discovery%20and%20ranking%2C%20verified%20hosted%20forms%2C%20a%20desktop%20review%20queue%2C%20optional%20writing%20assistance%2C%20attempt%20history%20and%20profile%20recovery.%20Submission%20stays%20with%20the%20applicant.%0A%0A%23%23%20How%20to%20check%0A%0A%60%60%60powershell%0Apython%20-m%20pytest%20-q%20-rs%20--tb%3Dshort%0A%60%60%60
