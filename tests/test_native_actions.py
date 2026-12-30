"""Form submission overrides must stop verified fills before a write."""

import pytest

from hirejutsu import browser
from hirejutsu.greenhouse_application import GreenhousePage
from hirejutsu.lever_application import LeverPage
from hirejutsu.verified_application import Handoff
from test_ashby_application import edge


@pytest.mark.parametrize("page_type, url", [
    (GreenhousePage, "https://job-boards.greenhouse.io/acme/jobs/123"),
    (LeverPage, "https://jobs.lever.co/acme/123/apply"),
])
def test_submit_overrides_and_late_action_changes_are_blocked(edge, page_type, url):
    form = """<form id="application-form" method="post">
        <div class="application-question"><label for="email">Email</label>
        <input type="email" id="email"></div>
        <button type="submit">Apply</button>
    </form>"""
    with edge.new_context(service_workers="block") as context:
        context.set_offline(True)
        context.route("**/*", lambda route: route.fulfill(content_type="text/html", body=form))
        tab = context.new_page()
        page = page_type(browser.FormPage(context, browser.playwright().Error), url)
        page.goto(url)
        for mutation in (
            "button.setAttribute('formaction', 'https://example.org/other')",
            "button.setAttribute('formtarget', '_blank')",
            "button.setAttribute('formmethod', 'get')",
            "button.setAttribute('form', 'other')",
            "form.target = '_blank'",
            "form.action += '?job=456'",
            "form.method = 'get'",
            """form.insertAdjacentHTML('afterend', '<button form="application-form" formaction="/other">Go</button>')""",
        ):
            tab.set_content(form)
            field, = page.fields()
            page.pin_form()
            tab.evaluate("() => {const form = document.forms[0], button = form.querySelector('button');"
                         + mutation + "}")
            with pytest.raises(Handoff, match="unexpected_form_action"):
                page.control("control", field.ref)
            assert tab.locator("#email").input_value() == ""
