"""Practice a saved round without opening an external report."""

from datetime import datetime, timedelta, timezone

from hirejutsu.interviews import schedule
from hirejutsu.store import Store
from test_ui_browser import browser, card, client, expect, page, problems, show_job
from test_ui_prep import home, opened


def test_timeline_opens_local_practice_and_preserves_checks_across_rounds(page, home, opened):
    start = datetime.now(timezone.utc) + timedelta(days=1)
    with Store(home / "hirejutsu.db") as store:
        schedule(store, 1, "Coding", start)
        schedule(store, 1, "Hiring manager", start + timedelta(hours=1))
    page.get_by_role("link", name="Pipeline", exact=True).click()
    page.locator(".pipeline-tile").get_by_role("link", name="Backend Engineer").click()
    page.get_by_role("link", name="Interview prep").click()
    panel = page.locator(".practice-layout")
    expect(panel).to_contain_text("without charging twice")
    assert page.url.endswith("#/jobs/1?prep=1")
    expect(panel).to_contain_text("Built payment APIs in Python on AWS")
    expect(panel).to_contain_text("Kubernetes")
    panel.get_by_role("checkbox").first.check()
    expect(panel.get_by_role("status")).to_contain_text("1 of")
    selector = panel.get_by_label("Practice round")
    selector.select_option("1")
    expect(panel).to_contain_text("disagreement")
    expect(panel.get_by_role("status")).to_contain_text("0 of")
    selector.select_option("0")
    expect(panel.get_by_role("checkbox").first).to_be_checked()
    page.set_viewport_size({"width": 340, "height": 700})
    assert panel.evaluate("node => node.scrollWidth <= node.clientWidth")
    panel.get_by_role("link", name="Manage interview rounds").click()
    expect(page.locator(".pipeline-round")).to_have_count(2)
    assert not opened and not (home / "reports").exists()


def test_job_opens_role_practice_without_a_resume_or_round_on_mobile(page, home, opened, problems):
    page.set_viewport_size({"width": 340, "height": 700})
    show_job(page, 1)
    expect(card(page, "Fit")).to_contain_text("Python")
    link = page.get_by_role("link", name="Interview practice")
    expect(link).to_have_attribute("href", "#/jobs/1?prep=1")
    expect(page.locator(".practice-layout")).to_have_count(0)
    (home / "resume.txt").unlink()
    with page.expect_response("**/api/jobs/1/match") as match:
        link.click()
    # The separate score request needs a resume even when practice can continue.
    assert match.value.status == 400
    expect(card(page, "Fit")).to_contain_text("Resume not found")
    assert all("400" in error for error in problems)
    problems.clear()
    panel = page.locator(".practice-layout")
    expect(panel).to_contain_text("Resume unavailable")
    expect(panel.get_by_label("Practice round")).to_contain_text("Role practice")
    expect(panel).to_contain_text("Backend Engineer")
    expect(panel.get_by_role("checkbox")).to_have_count(2)
    panel.get_by_role("checkbox").first.press("Space")
    expect(panel.get_by_role("status")).to_have_text("1 of 2 rehearsed this visit")
    assert panel.evaluate("node => node.getBoundingClientRect().right <= innerWidth")
    assert not opened and not (home / "reports").exists()
