"""fill command: your details in a Greenhouse, Lever or Ashby application form, in a browser window."""

from rich.markup import escape

from .. import browser
from ..applicant import Applicant, applicant_path, load_applicant
from ..errors import HirejutsuError
from ..fill import NAMES, fill_form, form_page, posting, wait_for_form
from ..forms import WindowClosed
from ..workday import load_settings
from .workday import show, wait_closed

# The systems that ask for the whole application on one page.
ONE_PAGE = ("greenhouse", "lever", "ashby")


def register(sub) -> None:
    parser = sub.add_parser(
        "fill", help="fill a Greenhouse, Lever or Ashby application in a browser window, you check and submit"
    )
    parser.add_argument("job", metavar="LINK", help="the job's link on Greenhouse, Lever or Ashby")
    parser.set_defaults(func=fill)


def fill(app, args) -> int:
    path = applicant_path(app.config)
    if not path.exists():
        app.console.print(f"No details at {path} yet. Run 'hirejutsu applicant --edit' first.")
        return 1
    details = load_applicant(app.config)
    settings = load_settings(app.config)
    link = args.job if "://" in args.job else f"https://{args.job}"
    system = (posting(link) or ("",))[0]
    if system not in ONE_PAGE:
        raise HirejutsuError(
            "This link is not a job on Greenhouse, Lever or Ashby. For a Workday form, use 'hirejutsu workday <link>'."
        )
    link = form_page(link, system)
    app.console.print(f"Opening {escape(link)} in {browser.NAMES[settings['browser']]}.")
    with browser.open_window(settings, form=True) as page:
        page.goto(link)
        return fill_page(app, page, system, details)


def fill_page(app, page, system: str, details: Applicant) -> int:
    """Fill a one-page form once it shows, then wait while you check and submit it."""
    app.console.print(f"hirejutsu fills the {NAMES[system]} form when it shows. Click Apply if the page asks you to.")
    try:
        wait_for_form(page)
        report = fill_form(page, system, details)
    except WindowClosed:
        app.console.print("The window was closed before the form showed, so nothing was filled.")
        return 0
    show(app, report)
    app.console.print("  Check the form, fill in the rest and submit it yourself.")
    app.console.print("hirejutsu stops when you close the window.")
    wait_closed(page)
    return 0
