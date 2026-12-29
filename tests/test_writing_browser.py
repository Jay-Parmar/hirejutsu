"""Writing approval against a real browser on an offline form."""

import pytest

from hirejutsu import applications, writing
from hirejutsu.app import App
from test_applications_command import home
from test_lever_application import FORM, window
from uiclient import AppClient


@pytest.mark.parametrize("change", ["", "field.name = 'other'", "field.type = 'password'"])
def test_approved_draft_is_bound_to_the_original_field(home, window, change):
    app = App(home)
    url = "https://jobs.lever.co/acme/backend/apply"
    form = FORM.replace("<button", """
        <div class="application-question"><label for="motivation">Why this role?</label>
        <input id="motivation" name="motivation" maxlength="120" required></div>
        <button""")
    requests = []

    def local(route):
        requests.append(route.request.method)
        if route.request.url == url:
            route.fulfill(body=form, content_type="text/html")
        else:
            route.abort()

    window.context.route("**/*", local)
    outcomes = []
    with app.store, AppClient(home) as client:
        applications.prepare(app, 1)

        def handoff(outcome):
            outcomes.append(outcome["status"])
            field = window.tab.locator("#motivation")
            if len(outcomes) == 1:
                assert outcome["reason"] == "required_fields"
                path = "/api/applications/1/writing"
                [item] = client.get(path)["fields"]
                writing.save(app, [{"job": 1, "rev": item["rev"], "text": "A first draft."}])
                assert field.input_value() == ""
                if change:
                    field.evaluate("field => { " + change + " }")
                client.post(path, {"rev": item["rev"], "text": "Reviewed by the applicant."})
            else:
                assert field.input_value() == ("" if change else "Reviewed by the applicant.")
                window.tab.close()

        applications.execute(app, 1, handoff)
        assert outcomes == ["needs_input", "needs_user" if change else "ready_for_review"]
        assert app.store.get_job(1).status == "new"
        assert app.store.application(1)["result"]["questions"] == []
        assert app.store.conn.execute("SELECT SUM(attempts) FROM form_usage").fetchone()[0] == 1
        assert all(method == "GET" for method in requests)
