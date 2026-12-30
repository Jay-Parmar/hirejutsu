"""The board and timeline in Edge with a synthetic profile."""

from datetime import datetime, timedelta, timezone

from hirejutsu.models import Job
from hirejutsu.store import Store
from test_ui_browser import browser, client, expect, home, page, problems


def open_board(page, home):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "saved")
        store.set_status(2, "applied")
        store.set_status(3, "interview")
    page.get_by_role("link", name="Pipeline", exact=True).click()
    expect(page.locator(".pipeline-stage")).to_have_count(5)


def test_move_by_keyboard_and_drag_require_confirmation(page, home):
    open_board(page, home)
    page.get_by_role("button", name="Move Backend Engineer at Acme").press("Enter")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("submitted yourself")
    page.keyboard.press("Escape")
    expect(page.locator(".pipeline-stage.saved")).to_contain_text("Backend Engineer")
    page.get_by_role("button", name="Move Backend Engineer at Acme").click()
    dialog.get_by_role("button", name="I submitted it").click()
    expect(page.locator(".pipeline-stage.applied a").first).to_be_focused()
    tile = page.locator(".pipeline-tile").filter(has_text="Backend Engineer")
    tile.drag_to(page.locator(".pipeline-stage.offer"))
    expect(dialog.get_by_label("Move to")).to_have_value("offer")
    dialog.get_by_role("button", name="Move to Offer").click()
    expect(page.locator(".pipeline-stage.offer")).to_contain_text("Backend Engineer")
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "offer"
        assert len(store.receipts(1)) == 1


def test_round_dates_and_board_search_survive_navigation_on_mobile(page, home):
    page.set_viewport_size({"width": 320, "height": 720})
    open_board(page, home)
    page.keyboard.press("/")
    search = page.get_by_label("Search pipeline")
    expect(search).to_be_focused()
    search.fill("#2")
    expect(page.locator(".pipeline-tile")).to_have_count(1)
    page.get_by_role("link", name="Platform Engineer").click()
    page.get_by_role("button", name="Schedule round").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Round name").fill("Pairing")
    starts = (datetime.now() + timedelta(days=5)).replace(hour=11, minute=15).isoformat(timespec="minutes")
    dialog.get_by_label("Date and time").fill(starts)
    dialog.get_by_label("Notes").fill("Discuss a change")
    dialog.get_by_role("button", name="Schedule round").click()
    current = page.locator(".pipeline-round")
    expect(current).to_contain_text("Discuss a change")
    expect(page.locator(".head .badge")).to_have_text("interview")
    assert page.locator("main").evaluate("node => node.scrollWidth <= node.clientWidth")
    current.get_by_role("button", name="Reschedule").click()
    expect(dialog.get_by_label("Date and time")).to_have_value(starts)
    dialog.get_by_label("Round name").fill("Design round")
    dialog.get_by_role("button", name="Reschedule round").click()
    expect(current).to_contain_text("Design round")
    page.get_by_role("link", name="Back to pipeline").click()
    expect(search).to_have_value("#2")
    expect(page.locator(".pipeline-agenda")).to_contain_text("Design round")
    assert page.locator("main").evaluate("node => node.scrollWidth <= node.clientWidth")
    page.locator(".pipeline-agenda a").click()
    current.get_by_role("button", name="Cancel round").click()
    dialog.get_by_role("button", name="Remove round").click()
    expect(current).to_have_count(0)
    expect(page.locator(".pipeline-history")).to_contain_text("Cancelled Design round")


def test_company_history_links_roles_and_conversations(page, home):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("board", "4", "Analyst", "Acme Pvt Ltd", "https://example.org/role")],
                          datetime.now(timezone.utc))
        store.set_status(4, "rejected")
        store.add_note(4, "Reply from team@example.org")
    open_board(page, home)
    page.get_by_role("link", name="Backend Engineer").click()
    contact = page.locator(".pipeline-related").filter(has_text="team@example.org")
    contact.get_by_role("link", name="Analyst").click()
    expect(page.locator(".pipeline-history")).to_contain_text("Reply from team@example.org")
    expect(page.locator(".head .badge")).to_have_text("rejected")
    page.get_by_role("link", name="Open job").click()
    page.get_by_role("link", name="Application timeline and company history").click()
    expect(page.locator(".pipeline-columns")).to_contain_text("Other roles at Acme Pvt Ltd")
