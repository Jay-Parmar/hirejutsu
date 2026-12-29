# Hirejutsu merge requests

GitHub calls these pull requests. Start with **01** and work down the list. Each branch includes the work above it. The comments below are drafts for you to edit and post.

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
