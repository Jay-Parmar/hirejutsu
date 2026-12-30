"""Inspect a hosted job without filling any controls."""

from . import applications, board_application, browser, form_fixture
from .agent_common import AgentError, job_id
from .forms import WindowClosed, settle
from .verified_application import Handoff
from .yamlfile import replace_file

READERS = {
    "lever": applications.lever_application.LeverPage,
    "ashby": applications.ashby_application.AshbyPage,
    "greenhouse": applications.greenhouse_application.GreenhousePage,
    **dict.fromkeys(board_application.NAMES, board_application.BoardPage),
}


def register(sub) -> None:
    parser = sub.add_parser("fixture", help="record a hosted form's structure without filling it")
    parser.add_argument("id", type=job_id)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--pin", action="store_true", help="require this structure for future fills of this job")
    choice.add_argument("--unpin", action="store_true", help="remove the extra check without opening the form")
    parser.set_defaults(action=fixture)


def capture(app, number: int) -> dict:
    job = applications.eligible_job(app, number)
    target = applications.job_target(app, job)
    if not target or target[0] not in READERS:
        raise AgentError("unsupported_portal")
    portal, url = target
    with browser.open_window(applications.browser_settings(app), form=True) as window:
        page = READERS[portal](window, url)
        page.goto(url)
        if not page.until(page.fields, applications.PORTALS[portal].FORM_WAIT):
            raise AgentError("form_unavailable")
        settle(page)
        page.pin_form()
        first = page.fields()
        if not first or first != page.fields():
            raise AgentError("form_changed")
        page.verify_destination()
        return form_fixture.describe(portal, first)


def fixture(app, args) -> dict:
    baseline = form_fixture.baseline(app.home, args.id)
    try:
        with applications.runner_lock(app.home):
            # Capture holds the same lock as a fill. Retire abandoned approvals first.
            app.store.recover_applications()
            if args.unpin:
                baseline.unlink(missing_ok=True)
                return {"pinned": False}
            sample = capture(app, args.id)
            data = form_fixture.encode(sample)
            name = f"{sample['portal']}-{applications.revision(sample)[:16]}.json"
            baseline.parent.mkdir(parents=True, exist_ok=True)
            path = baseline.with_name(name)
            if not path.exists():
                with path.open("xb") as out:
                    out.write(data)
            elif path.read_bytes() != data:
                raise AgentError("fixture_conflict")
            result = {"fixture": f"fixtures/{name}", "fields": len(sample["fields"])}
            if args.pin:
                if baseline.is_symlink():
                    raise AgentError("fixture_conflict")
                replace_file(baseline, data)
                result["pinned"] = True
            elif baseline.exists():
                result["changed"] = baseline.read_bytes() != data
            return result
    except applications.ApplicationBlocked as exc:
        raise AgentError(exc.reason) from exc
    except Handoff as exc:
        raise AgentError(str(exc)) from exc
    except WindowClosed as exc:
        raise AgentError("window_closed") from exc
