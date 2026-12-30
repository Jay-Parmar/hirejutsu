"""Read a synthetic local form and stop before upload if its structure changes."""

import json

from hirejutsu import agent_fixture, applications, form_fixture
from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.forms import Field
from test_applications_command import home
from test_lever_application import FORM, window


def command(home, capsys, *args, code=0):
    assert main(["--home", str(home), "agent", "fixture", "1", *args]) == code
    out, err = capsys.readouterr()
    assert "private" not in out and not err
    return json.loads(out)


def test_fixture_drops_all_untrusted_strings_and_replays_empty_controls():
    field = Field(4, ("private",), "private", "private", "private", True, "private",
                  options=("private",), input_type="private")
    sample = form_fixture.describe("lever", [field])
    assert b"private" not in form_fixture.encode(sample)
    fields = form_fixture.replay(sample)
    assert fields[0].value == ""
    assert fields[0].required and fields[0].options == ("Option 1",)
    assert form_fixture.describe("lever", fields) == sample


def test_capture_pin_compare_and_unpin(home, capsys, window):
    form = FORM.replace("<button", """
        <div class="application-question"><label for="private">A private question</label>
        <input id="private" name="private" value="private" required></div>
        <button""")
    requests = []

    def local(route):
        requests.append(route.request.method)
        route.fulfill(content_type="text/html", body=form)

    window.context.route("**/*", local)
    report = command(home, capsys, "--pin")
    assert report["pinned"] and report["fields"] == 4
    raw = (home / report["fixture"]).read_bytes()
    for private in [b"private", b"acme", b"backend", b"https", b"@"]:
        assert private not in raw
    assert (home / "fixtures" / "job-1.json").read_bytes() == raw
    assert len(form_fixture.replay(json.loads(raw))) == 4
    assert window.tab.locator("#email").input_value() == ""
    assert command(home, capsys)["changed"] is False

    form = FORM
    assert command(home, capsys)["changed"] is True
    app = App(home)
    outcomes = []
    with app.store:
        assert not app.store.application(1)
        applications.prepare(app, 1)
        applications.execute(app, 1, outcomes.append)
        assert outcomes[0]["reason"] == "form_changed"
        assert window.tab.locator("#email").input_value() == ""
        assert window.tab.locator("#resume").input_value() == ""
    assert command(home, capsys, "--unpin") == {"pinned": False}
    assert not (home / "fixtures" / "job-1.json").exists()
    assert set(requests) == {"GET"}


def test_wrong_action_cannot_be_pinned(home, capsys, window):
    window.context.route("**/*", lambda route: route.fulfill(content_type="text/html", body=FORM.replace(
        "<form ", '<form action="https://private.example/" ')))
    assert command(home, capsys, "--pin", code=1) == {"error": "unexpected_form_action"}
    assert not (home / "fixtures").exists()


def test_capture_retires_an_interrupted_application_before_opening_a_browser(home, capsys, monkeypatch):
    app = App(home)
    with app.store:
        plan = applications.prepare(app, 1)["plan"]
        assert app.store.claim_application(1, plan)

    def capture(current, number):
        assert not current.store.application(number)["running"]
        return form_fixture.describe("lever", [])

    monkeypatch.setattr(agent_fixture, "capture", capture)
    assert command(home, capsys)["fields"] == 0
