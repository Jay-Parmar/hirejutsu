"""Answer review in the desktop app, without a live job board."""

import pytest

from test_ui_browser import browser, client, expect, home, page, problems


@pytest.fixture
def writing(page):
    payload = {
        "job": 1, "running": True,
        "context": {"company": "Acme", "title": "Backend Engineer", "skills": ["Python", "Django"],
                    "bullets": ["Built a search tool", "Maintained <b>Django</b> services"]},
        "fields": [{"id": "work", "label": "Describe your work", "rev": "field-v1", "limit": 30,
                    "text": "Built a search tool.", "evidence": [1]}],
    }
    item = {
        "id": 1, "company": "Acme", "title": "Backend Engineer", "status": "needs_input", "running": True,
        "question_types": ["writing"],
        "portal": "lever", "changed": [], "questions": [{"id": "work", "label": "Describe your work"}],
    }
    sent = []

    def writing_api(route):
        if route.request.method == "GET":
            route.fulfill(json=payload)
        else:
            sent.append(route.request.post_data_json)
            route.fulfill(json={"approved": True})

    page.route("**/api/applications", lambda route: route.fulfill(json={
        "items": [item], "counts": {"all": 1, "prepare": 0, "fill": 0, "attention": 1, "review": 0, "manual": 0},
        "page": 1, "pages": 1, "page_size": 20,
    }))
    page.route("**/api/applications/1/writing", writing_api)
    page.route("**/api/task", lambda route: route.fulfill(json={
        "task": {"id": 101, "job": 1, "running": True, "name": "Fill application", "lines": ["Waiting for review"]},
    }))
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.get_by_role("link", name="Applications", exact=True).click()
    expect(page.locator(".task.running")).to_be_visible()
    return payload, sent


def test_manual_questions_only_offer_copy(page):
    item = {
        "id": 1, "company": "Acme", "title": "Backend Engineer", "status": "needs_input", "running": False,
        "portal": "lever", "changed": [], "questions": [{"id": "terms", "label": "Accept the terms"}],
        "question_types": ["consent"],
    }
    page.route("**/api/applications", lambda route: route.fulfill(json={
        "items": [item], "counts": {"all": 1, "attention": 1}, "page": 1, "pages": 1, "page_size": 20,
    }))
    page.get_by_role("link", name="Applications", exact=True).click()
    expect(page.locator(".applications .questions li")).to_have_text("Consent · Accept the terms")
    expect(page.get_by_role("button", name="Copy questions")).to_be_enabled()
    expect(page.get_by_role("button", name="Review answers")).to_have_count(0)


def test_review_edits_and_approves_a_single_answer_during_fill(page, writing):
    payload, sent = writing
    payload["fields"].append({"id": "why", "label": "Why us?", "rev": "field-v2", "limit": 200})
    page.get_by_role("button", name="Review answers").click()
    dialog = page.get_by_role("dialog", name="Review answers")
    first, second = dialog.locator(".answer-field").first, dialog.locator(".answer-field").last
    expect(dialog).to_contain_text("Python, Django")
    answer = dialog.get_by_label("Describe your work")
    expect(answer).to_have_value("Built a search tool.")
    expect(first.locator("b")).to_have_count(0)
    evidence = first.get_by_role("checkbox")
    expect(evidence.first).to_be_checked()
    expect(evidence.last).not_to_be_checked()
    approve = first.get_by_role("button", name="Use once")
    answer.fill("   ")
    expect(approve).to_be_disabled()
    answer.fill("x" * 29 + "\U0001f680")
    expect(approve).to_be_disabled()
    expect(first).to_contain_text("31 / 30")
    answer.fill("Maintained Django services.")
    evidence.first.uncheck()
    evidence.last.check()
    second.get_by_role("button", name="Leave blank").click()
    expect(second.get_by_role("button", name="Use once")).to_have_count(0)
    assert not sent
    approve.click()
    expect(first).to_contain_text("Approved for this form")
    expect(approve).to_have_count(0)
    expect(answer).not_to_be_editable()
    expect(dialog).to_contain_text("submit it yourself")
    assert sent == [{"rev": "field-v1", "text": "Maintained Django services.", "evidence": [2]}]
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)


def test_reload_protects_edits_and_manual_fields_never_approve(page, writing):
    payload, sent = writing
    page.set_viewport_size({"width": 320, "height": 710})
    page.get_by_role("button", name="Review answers").click()
    dialog = page.get_by_role("dialog", name="Review answers")
    box = dialog.get_by_label("Describe your work")
    box.fill("My edit")
    assert dialog.evaluate("dialog => dialog.scrollWidth <= dialog.clientWidth")
    reload = dialog.get_by_role("button", name="Reload")
    reload.click()
    discard = page.get_by_role("dialog", name="Discard your edits?")
    discard.get_by_role("button", name="Cancel").click()
    expect(box).to_have_value("My edit")
    payload["fields"][0]["text"] = "Newest draft"
    payload["running"] = False
    reload.click()
    discard.get_by_role("button", name="Discard changes").click()
    expect(box).to_have_value("Newest draft")
    expect(dialog.get_by_role("button", name="Use once")).to_be_disabled()
    expect(dialog).to_contain_text("application is closed")
    payload.clear()
    reload.click()
    expect(dialog).to_contain_text("No writing questions")
    expect(box).to_have_count(0)
    dialog.get_by_role("button", name="Close").click()
    expect(dialog).to_have_count(0)
    assert not sent


def test_stale_answer_is_not_shown_as_approved(page, writing):
    payload, sent = writing
    payload["context"]["bullets"] = []
    payload["fields"][0].pop("evidence")
    page.get_by_role("button", name="Review answers").click()
    dialog = page.get_by_role("dialog", name="Review answers")
    answer = dialog.get_by_label("Describe your work")
    answer.fill("My revised answer.")
    expect(dialog.get_by_role("checkbox")).to_have_count(0)

    def expired(route):
        sent.append(route.request.post_data_json)
        route.fulfill(json={"approved": False})

    page.route("**/api/applications/1/writing", expired)
    dialog.get_by_role("button", name="Use once").click()
    expect(dialog).to_contain_text("Could not approve")
    expect(answer).to_have_value("My revised answer.")
    expect(answer).to_be_editable()
    assert sent == [{"rev": "field-v1", "text": "My revised answer.", "evidence": []}]
    page.keyboard.press("Escape")
    page.get_by_role("dialog", name="Discard your edits?").get_by_role("button", name="Discard changes").click()
    expect(dialog).to_have_count(0)


def test_save_for_reuse_is_opt_in_on_eligible_questions(page, writing):
    payload, sent = writing
    payload["fields"][0]["can_remember"] = True
    payload["fields"].append({"id": "why", "label": "Why us?", "rev": "field-v2", "limit": 200})
    page.get_by_role("button", name="Review answers").click()
    dialog = page.get_by_role("dialog", name="Review answers")
    remember = dialog.get_by_role("checkbox", name="Save this answer for matching questions on this device")
    expect(remember).not_to_be_checked()
    remember.check()
    dialog.get_by_label("Describe your work").fill("I built a tool.")
    assert not sent
    dialog.get_by_role("button", name="Use and save").click()
    expect(dialog).to_contain_text("saved for review on matching questions")
    assert sent == [{"rev": "field-v1", "text": "I built a tool.", "evidence": [1], "remember": True}]


def test_saved_suggestion_can_be_forgotten_without_approval(page, writing):
    payload, sent = writing
    payload["fields"][0].update(can_remember=True, remembered=True, approved=False, evidence=[])
    forgotten = []

    def remove(route):
        forgotten.append(route.request.post_data_json)
        payload["fields"][0].pop("remembered")
        payload["fields"][0].pop("text")
        payload["fields"][0]["rev"] = "field-v3"
        route.fulfill(json={"forgotten": 1})

    page.route("**/api/applications/1/writing/forget", remove)
    page.set_viewport_size({"width": 320, "height": 710})
    page.get_by_role("button", name="Review answers").click()
    dialog = page.get_by_role("dialog", name="Review answers")
    expect(dialog).to_contain_text("Saved suggestion")
    assert dialog.evaluate("dialog => dialog.scrollWidth <= dialog.clientWidth")
    expect(dialog.get_by_role("button", name="Use once")).to_be_enabled()
    dialog.get_by_role("button", name="Forget suggestion").click()
    confirm = page.get_by_role("dialog", name="Forget this suggestion?")
    confirm.get_by_role("button", name="Cancel").click()
    assert not forgotten
    dialog.get_by_role("button", name="Forget suggestion").click()
    confirm.get_by_role("button", name="Forget").click()
    expect(dialog.get_by_label("Describe your work")).to_have_value("")
    assert forgotten == [{"rev": "field-v1"}] and not sent


def test_settings_clear_saved_suggestions_requires_confirmation(page):
    requests = []

    def remove(route):
        requests.append(route.request.post_data_json)
        route.fulfill(json={"forgotten": 1})

    page.route("**/api/writing/forget", remove)
    page.get_by_role("link", name="Settings", exact=True).click()
    clear = page.get_by_role("button", name="Forget saved answers")
    clear.click()
    confirm = page.get_by_role("dialog", name="Forget all saved answers?")
    confirm.get_by_role("button", name="Cancel").click()
    assert not requests
    clear.click()
    confirm.get_by_role("button", name="Forget all").click()
    expect(page.get_by_text("Saved suggestions cleared.")).to_be_visible()
    assert requests == [{"all": True}]
