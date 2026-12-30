"""Commands for keeping track of what you did with each job."""

import csv
import statistics
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from rich.markup import escape
from rich.style import Style
from rich.table import Column, Table
from rich.text import Text

from .. import application_history
from ..desktop import open_url
from ..errors import HirejutsuError
from ..followups import unreviewed
from ..learning import FEW, Application, Group, answer_days, by_channel, by_score, by_timing, load_applications
from ..models import Job, Match
from ..ranking import RANKING_DEFAULTS
from ..skips import RECENT_DAYS, skip_reasons, skipped_note, suggestion
from ..store import STATUSES, Store, current_attempt

DESCRIPTION_LINES = 40
TRACKED = tuple(status for status in STATUSES if status != "new")
EXPORT_COLUMNS = [
    "id", "title", "company", "location", "status", "changed", "applied", "posted",
    "first_seen", "last_seen", "url", "notes",
]
REVIEW_PROMPT = "[a]pplied [s]kip [l]ater [o]pen [n]ext [q]uit "
REVIEW_STATUSES = {"a": "applied", "s": "skipped", "l": "saved"}
REASON_PROMPT = "Reason (optional): "


def register(sub) -> None:
    for name, status, summary in (
        ("applied", "applied", "mark jobs you applied to"),
        ("skip", "skipped", "mark jobs you will not apply to"),
        ("save", "saved", "keep jobs to apply to later"),
    ):
        parser = sub.add_parser(name, help=summary)
        add_ids(parser)
        parser.add_argument("--note", metavar="TEXT", help="a note to keep with the change")
        if status == "applied":
            parser.add_argument("--confirm-plan", action="store_true",
                                help="confirm you submitted the reviewed files for one job")
        if status == "skipped":
            parser.add_argument("--reason", metavar="TEXT", help='why you skip them, like "too senior"')
        parser.set_defaults(func=mark, status=status)

    parser = sub.add_parser(
        "record-applied", help="record an application by job link without a saved ID",
        description="Record a job you already applied to elsewhere without opening the link. "
                    "Reuses a matching job and leaves previous applications unchanged.",
    )
    parser.add_argument("--title", required=True, help="job title")
    parser.add_argument("--company", required=True, help="employer name")
    parser.add_argument("--url", required=True, help="public HTTP or HTTPS link to the posting")
    parser.add_argument("--note", metavar="TEXT", help="a note to keep with a new application")
    parser.add_argument("--date", default="", metavar="YYYY-MM-DD", help="local submission date, defaults to today")
    parser.add_argument("--channel", choices=application_history.CHANNELS, help="how you applied")
    parser.set_defaults(func=record_applied)

    parser = sub.add_parser("status", help="set any status, like interview, offer or rejected")
    add_ids(parser)
    parser.add_argument("status", choices=STATUSES, metavar="STATUS", help=", ".join(STATUSES))
    parser.add_argument("--note", metavar="TEXT", help="a note to keep with the change")
    parser.set_defaults(func=mark)

    parser = sub.add_parser("note", help="add a note to a job without changing its status")
    add_ids(parser, nargs=1)
    parser.add_argument("text", nargs="+", metavar="TEXT", help="the note, quotes are optional")
    parser.set_defaults(func=note)

    parser = sub.add_parser("show", help="show everything saved about a job")
    add_ids(parser)
    parser.set_defaults(func=show)

    parser = sub.add_parser("open", help="open job links in your browser")
    add_ids(parser)
    parser.set_defaults(func=open_links)

    parser = sub.add_parser("list", help="list tracked jobs, latest change first")
    add_status_filter(parser)
    parser.add_argument("--since", type=int, metavar="DAYS", help="only jobs changed in the last DAYS days")
    parser.add_argument("--company", metavar="TEXT", help="only companies whose name contains TEXT")
    parser.add_argument("-n", type=int, default=50, metavar="LIMIT", help="how many to show (default 50)")
    parser.set_defaults(func=list_jobs)

    parser = sub.add_parser("stats", help="show how your applications are going")
    parser.set_defaults(func=stats)

    parser = sub.add_parser("export", help="save tracked jobs to a CSV file")
    add_status_filter(parser)
    parser.add_argument("-o", "--output", type=Path, metavar="PATH",
                        help="file to write (default: tracked-jobs-<date>.csv in the data folder)")
    parser.set_defaults(func=export)

    parser = sub.add_parser("review", help="go through today's picks one at a time")
    parser.set_defaults(func=review)


def add_ids(parser, nargs="+") -> None:
    parser.add_argument("ids", nargs=nargs, type=int, metavar="ID", help="job id, or pick number with -t")
    parser.add_argument("-t", "--today", action="store_true", help="numbers refer to today's picks (the # column)")


def add_status_filter(parser) -> None:
    parser.add_argument(
        "--status", nargs="+", action="extend", choices=STATUSES, metavar="STATUS",
        help="only jobs with these statuses (default: all but new)",
    )


def print_error(console, exc: Exception) -> None:
    console.print(f"[red]error:[/red] {escape(str(exc))}")


def todays_picks(store: Store) -> list[Match]:
    day = datetime.now().astimezone().date()
    picks = store.picks(day)
    if not picks:
        raise HirejutsuError(f"No picks for {day}. Run 'hirejutsu run' first.")
    return picks


def find_job(store: Store, number: int, picks: list[Match] | None = None) -> Job:
    """The job with this id, or the job at this place in picks when picks are given."""
    if picks is not None:
        if not 1 <= number <= len(picks):
            raise HirejutsuError(f"No pick #{number} today. See 'hirejutsu today'.")
        return picks[number - 1].job
    job = store.get_job(number)
    if job is None:
        raise HirejutsuError(f"No job with id {number}")
    return job


def named_jobs(app, args) -> list[Job]:
    """The jobs given on the command line. Each number that matches nothing is reported."""
    picks = todays_picks(app.store) if args.today else None
    jobs = []
    for number in args.ids:
        try:
            jobs.append(find_job(app.store, number, picks))
        except HirejutsuError as exc:
            print_error(app.console, exc)
    return jobs


def mark(app, args) -> int:
    if getattr(args, "confirm_plan", False) and len(args.ids) != 1:
        raise HirejutsuError("Confirm documents for one job at a time.")
    jobs = named_jobs(app, args)
    for job in jobs:
        plan = None
        if getattr(args, "confirm_plan", False):
            record = app.store.application(job.id)
            if not record:
                raise HirejutsuError("No reviewed application for this job.")
            plan = record["plan"]
        app.store.set_status(job.id, args.status, args.note, confirm_plan=plan)
        # Only skip takes a reason.
        note_reason(app.store, job.id, getattr(args, "reason", None))
        app.console.print(Text(f"Marked job {job.id} as {args.status}: {job.title} at {job.company}"))
        if args.status == "interview":
            # Imported here, as the prep command imports this module for its job arguments.
            from .prep import after_interview
            after_interview(app, job)
    return 0 if len(jobs) == len(args.ids) else 1


def record_applied(app, args) -> int:
    job, recorded = application_history.record_applied(
        app.store, title=args.title, company=args.company, url=args.url, note=args.note,
        applied_on=args.date, channel=args.channel or "",
    )
    if recorded:
        app.console.print(Text(f"Marked job {job.id} as applied: {job.title} at {job.company}"))
    else:
        app.console.print(Text(f"Job {job.id} already has application history. Left status {job.status} unchanged."))
    return 0


def note_reason(store: Store, job_id: int, reason: str | None) -> None:
    """Keep why you skipped a job as a note, for stats to count. No reason, no note."""
    if reason and reason.strip():
        store.add_note(job_id, skipped_note(reason.strip()))


def note(app, args) -> int:
    jobs = named_jobs(app, args)
    for job in jobs:
        app.store.add_note(job.id, " ".join(args.text))
        app.console.print(Text(f"Added a note to job {job.id}: {job.title} at {job.company}"))
    return 0 if jobs else 1


def local(value: datetime | None, fmt: str = "%Y-%m-%d") -> str:
    """A stored time as text in the local time zone, or "" when it is unknown."""
    return value.astimezone().strftime(fmt) if value else ""


def salary(job: Job) -> str:
    amounts = " - ".join(f"{value:,.0f}" for value in (job.salary_min, job.salary_max) if value)
    if not amounts:
        return ""
    period = f" per {job.salary_period}" if job.salary_period else ""
    return f"{job.salary_currency} {amounts}{period}".strip()


def show(app, args) -> int:
    jobs = named_jobs(app, args)
    for job in jobs:
        print_job(app.console, job, app.store.history(job.id))
        receipts = app.store.receipts(job.id)
        print_section(app.console, "Application receipts", [receipt_line(item) for item in receipts])
    return 0 if len(jobs) == len(args.ids) else 1


def receipt_line(item: dict) -> str:
    """The files on one attempt and whether the applicant confirmed them."""
    files = ", ".join(file["name"] for file in item["attachments"].values())
    details = "No documents recorded"
    if files:
        details = f"Confirmed {files}" if item["confirmed"] else f"Planned only, {files}"
    return "  ".join(filter(None, [f"#{item['attempt']}", local(item["at"], "%Y-%m-%d %H:%M"),
                                   item["channel"], details]))


def timeline(history: list) -> list:
    """Display changes by date while keeping the entry order for status and follow-ups."""
    return sorted(history, key=lambda event: event[1])


def print_job(console, job: Job, history: list) -> None:
    console.print(Text(f"{job.title} at {job.company}", style=Style(bold=True, link=job.url)))
    current = f"{job.status} since {local(job.status_at)}" if job.status_at else job.status
    remote = "" if job.remote is None else "yes" if job.remote else "no"
    details = Table.grid(padding=(0, 2))
    for label, value in (
        ("ID", str(job.id)),
        ("Status", current),
        ("Location", job.location),
        ("Remote", remote),
        ("Salary", salary(job)),
        ("Type", job.employment_type),
        ("Department", job.department),
        ("Posted", local(job.posted_at)),
        ("First seen", local(job.first_seen)),
        ("Last seen", local(job.last_seen)),
        ("Closed", local(job.closed_at)),
        ("Source", job.source),
        ("Link", job.url),
    ):
        if value:
            details.add_row(label, Text(value))
    console.print(details)
    history = timeline(history)
    notes = [f"{local(at)}  {text}" for _, at, text in history if text]
    changes = [f"{local(at, '%Y-%m-%d %H:%M')}  {status}" for status, at, _ in history if status]
    print_section(console, "Notes", notes)
    print_section(console, "History", changes)
    lines = job.description.splitlines()
    hidden = len(lines) - DESCRIPTION_LINES
    if hidden > 0:
        lines = lines[:DESCRIPTION_LINES] + [f"... {hidden} more lines, open the link to read on"]
    print_section(console, "Description", lines)


def print_section(console, title: str, lines: list[str]) -> None:
    if lines:
        console.print()
        console.print(Text(title, style="bold"))
        console.print(Text("\n".join(lines)))


def open_links(app, args) -> int:
    jobs = named_jobs(app, args)
    for job in jobs:
        app.console.print(Text(f"Opening job {job.id}: {job.url}"))
        open_url(job.url)
    return 0 if len(jobs) == len(args.ids) else 1


def place(job: Job) -> str:
    return job.location or ("Remote" if job.remote else "")


def changed_at(job: Job) -> datetime:
    """When the job got its current status. New jobs count from when they were first seen."""
    return job.status_at or job.first_seen


def tracked_jobs(store: Store, statuses: list[str] | None) -> list[Job]:
    """Jobs with these statuses, or with any status but new, latest change first."""
    return sorted(store.find_jobs(statuses=statuses or TRACKED), key=changed_at, reverse=True)


def list_jobs(app, args) -> int:
    jobs = tracked_jobs(app.store, args.status)
    if args.since is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=args.since)
        jobs = [job for job in jobs if changed_at(job) >= cutoff]
    if args.company:
        jobs = [job for job in jobs if args.company.lower() in job.company.lower()]
    if not jobs:
        app.console.print("No matching jobs.")
        return 0
    fixed = [Column(header, no_wrap=True) for header in ("ID", "Status", "Since")]
    table = Table(*fixed, "Job", "Company", "Location", "Note")
    for job in jobs[:args.n]:
        table.add_row(
            str(job.id), job.status, local(changed_at(job)), Text(job.title, style=Style(link=job.url)),
            Text(job.company), Text(place(job)), Text(job.note),
        )
    app.console.print(table)
    if len(jobs) > args.n:
        app.console.print(f"Showing {args.n} of {len(jobs)}. Use -n to see more.")
    return 0


def per_week(days: list[date], today: date, weeks: int = 8) -> list[tuple[date, int]]:
    """How many of the days fall in each of the last few weeks, oldest first. Weeks start on Monday."""
    counts = Counter(day - timedelta(days=day.weekday()) for day in days)
    this_monday = today - timedelta(days=today.weekday())
    mondays = [this_monday - timedelta(weeks=back) for back in reversed(range(weeks))]
    return [(monday, counts[monday]) for monday in mondays]


def submission_weeks(applications: list[Application]) -> list[tuple[date, int]]:
    """Count known submission dates. The first response can arrive weeks later."""
    days = [item.applied.astimezone().date() for item in applications if item.submission_known]
    return per_week(days, date.today())


def stats(app, args) -> int:
    console = app.console
    counts = app.store.status_counts()
    table = Table("Status", Column("Jobs", justify="right"), title="Jobs by status")
    for status in STATUSES:
        table.add_row(status, str(counts.get(status, 0)))
    console.print(table)

    applications = app.store.applications()
    attempts = load_applications(app.store)
    table = Table("Week of", Column("Applied", justify="right"), "", title="Applications per week")
    for monday, count in submission_weeks(attempts):
        table.add_row(monday.isoformat(), str(count), "#" * count)
    console.print(table)

    if applications:
        answered = sum(1 for _, _, got_answer in applications if got_answer)
        console.print(
            f"Response rate: {answered / len(applications):.0%} "
            f"({answered} of {len(applications)} applications got an interview or offer)"
        )
    else:
        console.print("Response rate: no applications yet")
    console.print(f"Picks shown: {app.store.pick_count()}")
    top = Counter(company for company, _, _ in applications).most_common(5)
    if top:
        console.print(Text("Top companies: " + ", ".join(f"{company} ({count})" for company, count in top)))
    print_answers(console, attempts)
    reasons = skip_reasons(app.store, datetime.now(timezone.utc))
    print_skips(console, reasons, app.config.section("ranking", RANKING_DEFAULTS))
    return 0


def print_answers(console, applications: list[Application]) -> None:
    """How many applications got an answer, by where, how soon and at what score you applied, and how fast."""
    if not applications:
        return
    table = Table("Applied", Column("Jobs", justify="right"), Column("Answers", justify="right"),
                  Column("Rate", justify="right"), title="What gets answers",
                  caption="An answer is an interview, offer or rejection")
    for groups in (by_channel(applications), by_timing(applications), by_score(applications)):
        for group in groups:
            if group.applications:
                table.add_row(group.label, str(len(group.applications)), str(group.answers), answer_rate(group))
        table.add_section()
    console.print(table)
    days = answer_days(applications)
    if days:
        answers = "1 answer" if len(days) == 1 else f"{len(days)} answers"
        few = ", too few to tell" if len(days) < FEW else ""
        console.print(f"Median days until an answer: {statistics.median(days):g} (from {answers}{few})")


def answer_rate(group: Group) -> Text:
    """The share of a group's applications that got an answer, unless the group is too small to tell."""
    return Text("too few to tell", style="dim") if group.too_few else Text(f"{group.rate:.0%}")


def print_skips(console, reasons: dict[str, list[Job]], ranking: dict) -> None:
    """The reasons you gave most often for skipping jobs lately, and a setting to try for the clear ones."""
    if not reasons:
        return
    common = ", ".join(f"{reason} ({len(jobs)})" for reason, jobs in list(reasons.items())[:5])
    console.print(Text(f"Skip reasons in the last {RECENT_DAYS} days: {common}"))
    for reason, jobs in reasons.items():
        tip = suggestion(reason, jobs, ranking)
        if tip:
            console.print(Text(f"{len(jobs)} skips said {reason}: {tip}"))


def export_row(job: Job, history: list) -> list:
    history = current_attempt(history)
    applied = next((at for status, at, _ in history if status == "applied"), None)
    notes = "; ".join(text for _, _, text in history if text)
    return [
        job.id, job.title, job.company, place(job), job.status, local(job.status_at), local(applied),
        local(job.posted_at), local(job.first_seen), local(job.last_seen), job.url, notes,
    ]


def export(app, args) -> int:
    path = args.output or app.home / f"tracked-jobs-{datetime.now().astimezone().date()}.csv"
    rows = [export_row(job, app.store.history(job.id)) for job in tracked_jobs(app.store, args.status)]
    try:
        # The BOM makes Excel read the file as UTF-8 instead of the Windows code page.
        with path.open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow(EXPORT_COLUMNS)
            writer.writerows(rows)
    except OSError as exc:
        raise HirejutsuError(f"Cannot write {path}: {exc.strerror}") from exc
    app.console.print(Text(f"Saved {len(rows)} jobs to {path}"))
    return 0


def review(app, args) -> int:
    return review_picks(app, todays_picks(app.store), input)


def review_picks(app, picks: list[Match], ask) -> int:
    """Ask what to do with each pick that is still new. ask(prompt) returns the reply, like input()."""
    console = app.console
    todo = unreviewed(picks)
    if not todo:
        console.print("No open picks left to review today. See 'hirejutsu list'.")
        return 0
    done = Counter()
    for number, match in todo:
        print_pick(console, number, len(picks), match)
        choice = ask_choice(console, ask)
        while choice == "o":
            open_url(match.job.url)
            console.print("Opened in your browser.")
            choice = ask_choice(console, ask)
        if choice == "q":
            break
        if choice in REVIEW_STATUSES:
            status = REVIEW_STATUSES[choice]
            reason = ask_reason(ask) if status == "skipped" else ""
            app.store.set_status(match.job.id, status)
            note_reason(app.store, match.job.id, reason)
            console.print(f"Marked as {status}.")
            done[status] += 1
    summary = ", ".join(f"{count} {status}" for status, count in done.items())
    console.print(f"Done: {summary}." if summary else "Done, nothing marked.")
    return 0


def ask_choice(console, ask) -> str:
    """The first letter of the reply, asking again until it is a known one. End of input means quit."""
    while True:
        try:
            choice = ask(REVIEW_PROMPT).strip().lower()[:1]
        except EOFError:
            return "q"
        if choice in ("a", "s", "l", "o", "n", "q"):
            return choice
        console.print("Type a, s, l, o, n or q.")


def ask_reason(ask) -> str:
    """Why you skip a pick, or "" when you give no reason. End of input means no reason."""
    try:
        return ask(REASON_PROMPT)
    except EOFError:
        return ""


def print_pick(console, number: int, total: int, match: Match) -> None:
    job = match.job
    console.print()
    console.print(Text(f"Pick {number} of {total}: {job.title}", style="bold"))
    facts = [part for part in (job.company, place(job), f"score {match.score:.2f}") if part]
    console.print(Text(" | ".join(facts)))
    for reason in match.reasons:
        console.print(Text(f"- {reason}"))
    console.print(Text(job.url, style=Style(link=job.url)))
