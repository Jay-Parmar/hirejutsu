# Optional application playbooks

SmartRecruiters, Workable and Recruitee default to manual completion. These playbooks
have been tested with synthetic forms in offline Edge. A live board may use different
controls or redirect to another service. Complete those forms yourself.

## Enable one board

Add only the boards you trust to `config.yaml` in your data folder. For example,
to allow the Workable board at `https://apply.workable.com/acme/j/AbC/` use

```yaml
playbooks:
  workable: [acme]
```

| Key | Example posting | Board to list | Application page |
| --- | --- | --- | --- |
| `workable` | `apply.workable.com/acme/j/AbC/` | `acme` | `/acme/j/AbC/apply/` |
| `smartrecruiters` | `jobs.smartrecruiters.com/Acme/234-engineer` | `Acme` | `/Acme/234?oga=true` |
| `recruitee` | `acme.recruitee.com/o/engineer` | `acme` | `/o/engineer/c/new` |

Use the exact case for names in paths and lowercase for Recruitee subdomains.
Quote numeric board names. There are no wildcards. Remove a board to disable its
playbook for subsequent runs. Existing plans for that board will show a changed
destination.

## Prepare and review

1. Run `hj agent job ID`. An enabled posting shows `portal`. A recognized manual posting
   shows `manual`. Check the employer and link in Jobs before filling.
2. Run `hj agent prepare ID` or choose **Prepare application**. This chooses files
   locally. Review the plan in Applications.
3. Run `hj agent fill ID` or open that prepared form from Applications. This can share
   contact details and upload the selected resume to the employer. The site may save
   them immediately. Only start a fill when you intend to share those details.
4. Inspect the form and any remaining questions. Only the applicant can approve
   writing, submit the application and mark it applied.

`hj fill ID` and `hj fill LINK` use the same board settings. For agents,
`hj agent coverage` counts eligible destinations among recent picks. Its outcomes
show actual fill results. An eligible link alone cannot confirm the live form.

## When filling stops

The browser checks one visible top-level POST form and its action on the selected
application page. It checks native field names, English labels, types, form ownership
and the applicant's name and email. It fills only empty contact fields and a matching
cover letter text box. It checks identity again before uploading the resume.
Recognized custom text questions stay empty for review.

Sign-in pages, multi-step forms, unknown controls, existing resumes and conflicting
identities require your attention. If the posting, action, controls or labels change,
the runner stops. Earlier edits may still be present. Check the employer's page before
retrying. The runner never clicks a submit button.

## Check a change offline

Use the synthetic HTML under `tests/fixtures/forms/` and run
`python -m pytest -q tests/test_board_targets.py tests/test_board_application.py tests/test_board_workflow.py tests/test_native_actions.py`.
The browser checks require Playwright and Edge. Keep applicant data, saved pages and
login details out of fixtures.
