import html
from datetime import date, datetime, timezone

import pytest
import yaml

from hirejutsu import outreach
from hirejutsu.applicant import Applicant
from hirejutsu.config import Config, template
from hirejutsu.contacts import Contact
from hirejutsu.followups import (
    FOLLOWUPS_DEFAULTS, Due, Followup, Step, Todo, draft, due_date, found_addresses, html_page, make_todo, markdown,
    message, open_followups, save_pages, today_lines, working_days_after,
)
from hirejutsu.models import Job, Match, Profile
from hirejutsu.outreach import mailto
from hirejutsu.referrals import Network, Referrer
from hirejutsu.store import Store

DAY = date(2026, 11, 12)
PRIYA = Referrer("Priya Sharma", "Razorpay", "SDE 2", "https://www.linkedin.com/in/priya")
RAHUL = Referrer("Rahul Verma", "Razorpay")
ACME = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1", id=12)
RAZORPAY = Job("greenhouse", "2", "Platform Engineer", "Razorpay", "https://razorpay.com/jobs/2", id=7)
GLOBEX = Job("lever", "3", "Data Engineer", "Globex", "https://jobs.lever.co/globex/3", id=9)


def at(day, hour=10):
    """A local time on a day of November 2026. The 2nd is a Monday."""
    return datetime(2026, 11, day, hour).astimezone()


def followups_in(*history):
    return open_followups(list(history), 6)


def job(external_id, company="Acme"):
    return Job("greenhouse", external_id, f"Engineer {external_id}", company, f"https://x/{external_id}")


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def todo(store, now, picks=(), network=None):
    return make_todo(store, list(picks), network or Network([]), FOLLOWUPS_DEFAULTS, now)


@pytest.mark.parametrize("day, count, expected", [
    (date(2026, 11, 2), 6, date(2026, 11, 10)),
    (date(2026, 11, 6), 1, date(2026, 11, 9)),
    (date(2026, 11, 7), 1, date(2026, 11, 9)),
    (date(2026, 11, 5), 0, date(2026, 11, 5)),
])
def test_saturday_and_sunday_are_not_working_days(day, count, expected):
    assert working_days_after(day, count) == expected


def test_a_follow_up_is_due_working_days_after_your_own_day():
    # The store keeps times in UTC, where 1 am on a Monday can still be Sunday.
    assert due_date(Followup("applied", at(9, 1).astimezone(timezone.utc)), 6) == date(2026, 11, 17)


def test_applying_emailing_and_asking_each_need_a_follow_up():
    assert followups_in(
        ("applied", at(2), ""),
        (None, at(3), "Emailed jane@acme.com, jobs@acme.com"),
        (None, at(4), "Asked Priya Sharma for a referral"),
        (None, at(5), "recruiter called back"),
    ) == [
        Followup("applied", at(2)),
        Followup("emailed", at(3), "jane@acme.com"),
        Followup("emailed", at(3), "jobs@acme.com"),
        Followup("asked", at(4), "Priya Sharma"),
    ]


def test_a_job_you_only_saved_needs_no_follow_up():
    assert followups_in(("saved", at(2), ""), (None, at(3), "Posting closed")) == []


@pytest.mark.parametrize("status", ["interview", "offer", "rejected", "skipped"])
def test_a_job_that_moved_on_needs_no_follow_up(status):
    assert followups_in(("applied", at(2), ""), (None, at(3), "Emailed jobs@acme.com"), (status, at(4), "")) == []


def test_applying_again_after_a_rejection_needs_a_follow_up():
    assert followups_in(("applied", at(2), ""), ("rejected", at(3), ""), ("applied", at(4), "")) == [
        Followup("applied", at(4)),
    ]


@pytest.mark.parametrize("status", ["new", "saved"])
def test_taking_a_job_back_drops_only_its_application(status):
    assert followups_in(
        ("applied", at(2), ""), (None, at(3), "Asked Priya Sharma for a referral"), (status, at(4), ""),
    ) == [Followup("asked", at(3), "Priya Sharma")]


def test_reapplying_after_a_reset_drops_contact_steps_from_the_previous_application():
    assert followups_in(
        ("applied", at(1), ""), (None, at(2), "Emailed hiring@acme.com"), ("new", at(3), ""),
        (None, at(4), "Asked Priya Sharma for a referral"), ("applied", at(5), ""),
    ) == [Followup("asked", at(4), "Priya Sharma"), Followup("applied", at(5))]


def test_applying_twice_waits_from_the_second_time():
    assert followups_in(("applied", at(2), ""), ("applied", at(5), "")) == [Followup("applied", at(5))]


def test_following_up_marks_what_was_due_as_done():
    assert followups_in(
        ("applied", at(2), ""), (None, at(5), "Asked Priya Sharma for a referral"), (None, at(10), "Followed up"),
    ) == [Followup("applied", at(2), done=at(10)), Followup("asked", at(5), "Priya Sharma")]


def test_following_up_early_counts_for_everything_waiting():
    found = followups_in(("applied", at(2), ""), (None, at(3), "Emailed jobs@acme.com"), (None, at(4), "Followed up"))
    assert [item.done for item in found] == [at(4), at(4)]


def test_a_follow_up_counts_only_for_what_came_before_it():
    found = followups_in(("applied", at(2), ""), (None, at(4), "Followed up"), (None, at(5), "Emailed jobs@acme.com"))
    assert [item.done for item in found] == [at(4), None]


def test_the_store_gives_the_history_of_every_job_that_has_one(store):
    store.upsert_jobs([job("1"), job("2"), job("3")], at(1))
    store.set_status(1, "applied", at=at(2))
    store.add_note(3, "Emailed jobs@acme.com", at=at(3))
    store.add_note(1, "Followed up", at=at(10))
    assert store.histories() == {1: store.history(1), 3: store.history(3)}


def test_the_to_do_list_has_the_follow_ups_due(store):
    store.upsert_jobs([job("1"), job("2"), job("3")], at(1))
    store.set_status(1, "applied", at=at(2))
    store.add_note(2, "Emailed jobs@acme.com", at=at(5))
    store.set_status(3, "applied", at=at(3))
    store.add_note(3, "Followed up", at=at(11))
    [due] = todo(store, at(12)).due
    assert due.job.id == 1
    assert due.followups == [Followup("applied", at(2))]


def test_the_follow_up_waiting_longest_comes_first(store):
    store.upsert_jobs([job("1"), job("2")], at(1))
    store.set_status(1, "saved", at=at(2))
    store.add_note(1, "Emailed jobs@acme.com", at=at(5))
    store.set_status(2, "applied", at=at(3))
    assert [due.job.id for due in todo(store, at(16)).due] == [2, 1]


def test_the_to_do_list_starts_with_todays_picks_not_marked_yet(store):
    store.upsert_jobs([job("1"), job("2"), job("3")], at(1))
    store.set_status(1, "applied", at=at(12, 9))
    store.set_status(3, "saved", at=at(12, 9))
    picks = [Match(stored, 0.5) for stored in store.find_jobs()]
    assert [(number, match.job.id) for number, match in todo(store, at(12), picks).picks] == [(2, 2)]


def test_the_to_do_list_has_referral_asks_to_send_for_todays_picks(store):
    store.upsert_jobs([job("1", "Razorpay Software Private Limited"), job("2", "Globex"), job("3", "Razorpay")], at(1))
    store.add_note(1, "Asked Priya Sharma for a referral", at=at(12, 9))
    store.set_status(3, "skipped", at=at(12, 9))
    picks = [Match(stored, 0.5) for stored in store.find_jobs()]
    asks = todo(store, at(12), picks, Network([PRIYA, RAHUL])).asks
    assert [(match.job.id, person.name) for match, person in asks] == [(1, "Rahul Verma")]


def notes(store, job_id):
    return [note for _, _, note in store.history(job_id)]


def test_an_application_without_an_answer_for_21_days_is_noted_as_no_reply(store):
    store.upsert_jobs([job("1"), job("2")], at(1))
    store.set_status(1, "applied", at=at(2))
    store.set_status(2, "applied", at=at(3))
    todo(store, at(23))
    assert notes(store, 1) == ["", "No reply after 21 days"]
    assert notes(store, 2) == [""]
    assert store.get_job(1).status == "applied"


def test_no_reply_is_noted_once_and_ends_the_follow_ups(store):
    store.upsert_jobs([job("1")], at(1))
    store.set_status(1, "applied", at=at(2))
    store.add_note(1, "Emailed jobs@acme.com", at=at(16))
    todo(store, at(23))
    assert todo(store, at(30)).due == []
    assert notes(store, 1).count("No reply after 21 days") == 1


def test_a_late_follow_up_gets_time_for_an_answer(store):
    store.upsert_jobs([job("1")], at(1))
    store.set_status(1, "applied", at=at(2))
    store.add_note(1, "Followed up", at=at(20))
    todo(store, at(27))
    assert notes(store, 1) == ["", "Followed up"]
    todo(store, at(30))
    assert notes(store, 1)[-1] == "No reply after 21 days"


def test_the_days_before_no_reply_come_from_the_settings(store):
    store.upsert_jobs([job("1")], at(1))
    store.set_status(1, "applied", at=at(2))
    make_todo(store, [], Network([]), {**FOLLOWUPS_DEFAULTS, "no_reply_days": 10}, at(18))
    assert notes(store, 1)[-1] == "No reply after 10 days"


def test_preview_uses_configured_cutoff_without_writing_and_reapplying_clears_quiet(store):
    store.upsert_jobs([job("a")], at(1))
    store.set_status(1, "applied", at=at(2))
    settings = {**FOLLOWUPS_DEFAULTS, "no_reply_days": 10}
    before = store.histories()
    preview = make_todo(store, [], Network([]), settings, at(18), preview=True)
    assert [job.id for job in preview.quiet] == [1]
    assert preview.due == []
    assert store.histories() == before
    assert make_todo(store, [], Network([]), settings, at(18)).quiet[0].id == 1
    store.set_status(1, "applied", at=at(18, 16))
    assert not make_todo(store, [], Network([]), settings, at(18, 17)).quiet


def test_only_applications_go_to_no_reply(store):
    store.upsert_jobs([job("1")], at(1))
    store.add_note(1, "Emailed jobs@acme.com", at=at(2))
    todo(store, at(30))
    assert notes(store, 1) == ["Emailed jobs@acme.com"]


def test_the_to_do_list_ends_with_applications_that_went_to_no_reply_today(store):
    store.upsert_jobs([job("1"), job("2")], at(1))
    store.set_status(1, "applied", at=at(2))
    assert [stored.id for stored in todo(store, at(23)).quiet] == [1]
    assert [stored.id for stored in todo(store, at(23, 18)).quiet] == [1]
    assert todo(store, at(24)).quiet == []


def test_the_follow_up_to_an_email_says_when_you_wrote():
    assert message(ACME, Followup("emailed", at(3), "jobs@acme.com"), "Asha Rao") == (
        "Hi Acme team,\n"
        "\n"
        "I wrote to you on 3 November about the Backend Engineer role at Acme (https://acme.com/jobs/1).\n"
        "I am still very interested and would be glad to tell you more about my experience.\n"
        "Could you let me know where things stand?\n"
        "\n"
        "Thanks,\n"
        "Asha Rao"
    )


def test_the_follow_up_to_a_referral_ask_greets_the_person_you_asked():
    assert message(ACME, Followup("asked", at(3), "Priya Sharma"), "Asha Rao") == (
        "Hi Priya,\n"
        "\n"
        "I am following up on my message of 3 November about the Backend Engineer role at Acme "
        "(https://acme.com/jobs/1).\n"
        "Would you be open to referring me? I would be happy to send you my resume.\n"
        "No worries at all if now is not a good time.\n"
        "\n"
        "Thanks,\n"
        "Asha Rao"
    )


def test_the_follow_up_to_an_application_says_when_you_applied():
    text = message(ACME, Followup("applied", at(3)), "")
    assert text.startswith("Hi Acme team,\n\nI applied for the Backend Engineer role at Acme on 3 November "
                           "(https://acme.com/jobs/1).\n")
    assert text.endswith("Could you let me know where things stand?\n\nThanks,")


@pytest.mark.parametrize("kind, who", [("applied", ""), ("emailed", "jobs@acme.com"), ("asked", "Priya Sharma")])
def test_follow_ups_are_three_short_lines_without_dashes(kind, who):
    text = message(ACME, Followup(kind, at(3), who), "Asha Rao")
    assert len(text.split("\n\n")[1].splitlines()) == 3
    assert "-" not in text
    assert text.isascii()


def test_the_hiring_address_outreach_found_is_read_from_its_saved_page(tmp_path):
    config = Config({}, tmp_path)

    def outreach_draft(job_id, *contacts):
        match = Match(Job("greenhouse", str(job_id), "Engineer", "Acme", "https://acme.com/jobs/1", id=job_id), 0.5)
        return outreach.draft(match, list(contacts), [], Profile(), Applicant(), outreach.load_settings(config))

    outreach.save_drafts([
        outreach_draft(12, Contact("jobs@acme.com", "job post", "stated"), Contact("hr@acme.com", "job post", "stated")),
        outreach_draft(13, Contact("careers@acme.com", "https://acme.com/careers", "site")),
        outreach_draft(14, Contact("jane.doe@acme.com", "Jane Doe, Recruiter", "guess")),
        outreach_draft(15),
    ], config, date(2026, 11, 3))
    assert found_addresses(config.reports_dir) == {12: "jobs@acme.com", 13: "careers@acme.com"}
    assert found_addresses(tmp_path / "elsewhere") == {}


def test_an_application_is_plain_when_you_neither_emailed_nor_asked_anyone(store):
    store.upsert_jobs([job("1"), job("2")], at(1))
    store.set_status(1, "applied", at=at(2))
    store.set_status(2, "applied", at=at(2))
    store.add_note(2, "Asked Priya Sharma for a referral", at=at(9))
    assert [due.plain for due in todo(store, at(12)).due] == [True, False]


def drafted(*followups, plain=False, found=None):
    due = Due(ACME, list(followups), plain)
    draft(Todo([], [], [due], []), "Asha Rao", found or {})
    return due.steps


def test_each_follow_up_gets_a_note_and_a_message():
    emailed, asked = Followup("emailed", at(3), "jobs@acme.com"), Followup("asked", at(4), "Priya Sharma")
    assert drafted(Followup("applied", at(2)), emailed, asked, found={12: "jobs@acme.com"}) == [
        Step("Applied on 2 November. Check the status on the site where you applied."),
        Step("Emailed jobs@acme.com on 3 November.", "jobs@acme.com", "Re: Backend Engineer role at Acme",
             message(ACME, emailed, "Asha Rao")),
        Step("Asked Priya Sharma for a referral on 4 November.", text=message(ACME, asked, "Asha Rao")),
    ]


def test_a_plain_application_gets_an_email_to_the_address_outreach_found():
    applied = Followup("applied", at(2))
    assert drafted(applied, plain=True, found={12: "jobs@acme.com"}) == [
        Step("Applied on 2 November. Check the status on the site where you applied, or write to jobs@acme.com.",
             "jobs@acme.com", "My application for the Backend Engineer role at Acme",
             message(ACME, applied, "Asha Rao")),
    ]


def test_a_follow_up_goes_to_every_address_you_emailed():
    [step] = drafted(Followup("emailed", at(3), "jane@acme.com, jobs@acme.com"))
    assert step.to == "jane@acme.com,jobs@acme.com"


def full_todo():
    """A to-do list with something in every part."""
    pick = Match(RAZORPAY, 0.5)
    due = Due(ACME, [Followup("applied", at(3), origin_id=1),
                     Followup("emailed", at(3), "jobs@acme.com", origin_id=2)], False)
    todo = Todo([(2, pick)], [(pick, PRIYA)], [due], [GLOBEX])
    draft(todo, "Asha Rao", {})
    return todo


def test_markdown_lists_each_part_of_the_to_do_list_in_order():
    text = markdown(full_todo(), DAY)
    assert text.startswith("# To do for 2026-11-12\n\n## Apply\n\n"
                           "- #2 [Platform Engineer at Razorpay](https://razorpay.com/jobs/2) | id 7\n")
    assert ("## Ask for a referral\n\n- Priya Sharma for [Platform Engineer at Razorpay](https://razorpay.com/jobs/2)"
            " | id 7\n\nRun `hirejutsu referrals` for the messages.\n") in text
    assert "## No reply\n\n- [Data Engineer at Globex](https://jobs.lever.co/globex/3) | id 9\n" in text
    assert text.index("## Ask for a referral") < text.index("## Follow up") < text.index("## No reply")


def test_markdown_shows_each_follow_up_with_its_message():
    todo = full_todo()
    text = markdown(todo, DAY)
    assert ("## Follow up\n\n### Backend Engineer at Acme\nhttps://acme.com/jobs/1 | id 12\n\n"
            "Applied on 3 November. Check the status on the site where you applied.\n\n"
            "After following up: `hirejutsu followups done 12 --step 1.0.0`\n\n"
            "Emailed jobs@acme.com on 3 November.\n\n"
            "```\nSubject: Re: Backend Engineer role at Acme\n\nHi Acme team,\n\nI wrote to you on 3 November") in text
    emailed = todo.due[0].steps[1]
    assert f"[Write email]({mailto('jobs@acme.com', emailed.subject, emailed.text)})" in text
    assert "After following up: `hirejutsu followups done 12 --step 2.0.0`" in text


def test_markdown_says_when_there_is_nothing_to_do():
    assert markdown(Todo([], [], [], []), DAY) == "# To do for 2026-11-12\n\nNothing to do today.\n"


def test_html_page_shows_each_part_in_order():
    page = html_page(full_todo(), DAY)
    assert "<title>To do for 2026-11-12</title>" in page
    assert "Thursday, 12 November 2026" in page
    assert "3 things to do today" in page
    parts = ["<h2>Apply</h2>", "<h2>Ask for a referral</h2>", "<h2>Follow up</h2>", "<h2>No reply</h2>"]
    assert [page.index(part) for part in parts] == sorted(page.index(part) for part in parts)
    assert ('<span class="number">#2</span><a class="job" href="https://razorpay.com/jobs/2" target="_blank" '
            'rel="noopener noreferrer">Platform Engineer</a> at Razorpay <span class="facts">id 7</span>') in page
    assert '<code>hirejutsu applied 7</code><button type="button" data-copy="hirejutsu applied 7">Copy</button>' in page
    assert ('<a class="person" href="https://www.linkedin.com/in/priya" target="_blank" rel="noopener noreferrer">'
            "Priya Sharma</a> for") in page
    assert '<p class="hint">Run <code>hirejutsu referrals</code> for the messages.</p>' in page
    assert '<a class="job" href="https://jobs.lever.co/globex/3"' in page


def test_html_page_gives_each_follow_up_a_message_to_copy():
    todo = full_todo()
    page = html_page(todo, DAY)
    applied, emailed = todo.due[0].steps
    assert f'<div class="step"><p>{applied.note}</p></div>' in page
    text = html.escape(emailed.text)
    assert f'<pre class="draft">{text}</pre>' in page
    assert f'<button type="button" data-copy="{text}">Copy message</button>' in page
    link = html.escape(mailto(emailed.to, emailed.subject, emailed.text))
    assert f'<a class="open" href="{link}">Write email</a>' in page
    for key in ("1.0.0", "2.0.0"):
        done = f"hirejutsu followups done 12 --step {key}"
        assert f'<code>{done}</code><button type="button" data-copy="{done}">Copy</button>' in page


def test_html_page_says_when_there_is_nothing_to_do():
    page = html_page(Todo([], [], [], []), DAY)
    assert "Nothing to do today" in page
    assert "<h2>" not in page


def test_html_page_escapes_what_it_shows():
    nasty = Job("lever", "5", '<script>alert("hi")</script>', "Fish & Chips", "javascript:alert(1)", id=5)
    eve = Referrer("<b>Eve</b>", "Fish & Chips", link="javascript:alert(2)")
    pick = Match(nasty, 0.5)
    todo = Todo([(1, pick)], [(pick, eve)], [Due(nasty, [Followup("asked", at(3), "<b>Eve</b>")], False)], [nasty])
    draft(todo, "<i>Asha</i>", {})
    page = html_page(todo, DAY)
    assert "<script>alert" not in page
    assert "<b>Eve" not in page
    assert "<i>Asha" not in page
    assert "Fish &amp; Chips" in page
    assert 'href="javascript:' not in page


def test_html_page_loads_nothing_from_the_internet():
    page = html_page(full_todo(), DAY)
    for loads in ("src=", "url(", "<link", "@import"):
        assert loads not in page


def test_the_pages_are_saved_next_to_the_daily_reports(tmp_path):
    paths = save_pages(full_todo(), Config({}, tmp_path), DAY)
    assert paths == [tmp_path / "reports" / "todo-2026-11-12.md", tmp_path / "reports" / "todo-2026-11-12.html"]
    assert paths[0].read_text(encoding="utf-8").startswith("# To do for 2026-11-12")
    assert paths[1].read_text(encoding="utf-8").startswith("<!doctype html>")


def test_the_today_part_counts_each_part_and_names_the_first_few():
    assert today_lines(full_todo()) == [
        "Apply to 1 pick: #2",
        "Ask 1 person for a referral: Priya Sharma at Razorpay",
        "Follow up on 1 job: Backend Engineer at Acme",
        "No reply to 1 application: Data Engineer at Globex",
        "Run hirejutsu followups for the full list.",
    ]


def test_the_today_part_names_at_most_three_of_each():
    picks = [(number, Match(RAZORPAY, 0.5)) for number in range(1, 6)]
    due = [Due(Job("lever", str(n), f"Engineer {n}", "Acme", f"https://x/{n}", id=n), [], True) for n in range(1, 5)]
    lines = today_lines(Todo(picks, [(Match(RAZORPAY, 0.5), PRIYA), (Match(RAZORPAY, 0.5), RAHUL)], due, []))
    assert lines[:3] == [
        "Apply to 5 picks: #1, #2, #3 and 2 more",
        "Ask 2 people for a referral: Priya Sharma at Razorpay and Rahul Verma at Razorpay",
        "Follow up on 4 jobs: Engineer 1 at Acme, Engineer 2 at Acme, Engineer 3 at Acme and 1 more",
    ]


def test_the_today_part_is_empty_with_nothing_to_do():
    assert today_lines(Todo([], [], [], [])) == []


def test_starter_config_has_the_followups_defaults():
    assert yaml.safe_load(template())["followups"] == FOLLOWUPS_DEFAULTS
