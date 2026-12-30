"""Showing and saving the daily picks."""

import csv
import io
import json
from datetime import date, timedelta
from html import escape
from importlib import resources
from pathlib import Path
from string import Template

from rich.style import Style
from rich.table import Table
from rich.text import Text

from .config import Config
from .direct import reason_html
from .errors import HirejutsuError
from .models import Job, Match
from .salary import salary_bounds
from .sources import available

REPORT_DEFAULTS = {"formats": ["md", "html"], "open": False, "keep_days": 60}
FORMATS = ("md", "html", "csv", "json")
EXPORT_FIELDS = [
    "rank", "id", "score", "title", "company", "location", "remote",
    "salary_min", "salary_max", "salary_currency", "salary_period", "posted_at", "url", "source", "reasons",
]


def report_settings(config: Config) -> dict:
    """The report section of the config over its defaults. Unknown formats are an error."""
    settings = config.section("report", REPORT_DEFAULTS)
    unknown = [name for name in settings["formats"] if name not in FORMATS]
    if unknown:
        raise HirejutsuError(f"Unknown report format: {', '.join(unknown)}. Use one of: {', '.join(FORMATS)}")
    return settings


def source_label(name: str) -> str:
    """The name of the site a job came from, as the site writes it."""
    cls = available().get(name)
    return cls.label if cls and cls.label else name


def where(match: Match) -> str:
    job = match.job
    if job.location:
        return job.location
    return "Remote" if job.remote else ""


def amount(value: float, currency: str) -> str:
    """Group digits the way people read them: 18,00,000 for INR, 1,800,000 for the rest."""
    if currency.upper() != "INR":
        return f"{value:,.2f}" if value % 1 else f"{value:,.0f}"
    digits = str(round(value))
    groups = [digits[-3:]]
    digits = digits[:-3]
    while digits:
        groups.insert(0, digits[-2:])
        digits = digits[:-2]
    return ",".join(groups)


def salary(job: Job) -> str:
    """Pay as text, like "INR 18,00,000 - 25,00,000 / year". Empty when unknown."""
    low, high = salary_bounds(job.salary_min, job.salary_max)
    values = sorted({value for value in (low, high) if value})
    if not values:
        return ""
    text = " - ".join(amount(value, job.salary_currency) for value in values)
    if job.salary_currency:
        text = f"{job.salary_currency} {text}"
    if job.salary_period:
        text = f"{text} / {job.salary_period}"
    if high is None:
        return f"From {text}"
    if low is None:
        return f"Up to {text}"
    return text


def age(job: Job, today: date) -> str:
    """How long ago the job was posted, like "2 days ago". Empty when unknown."""
    if job.posted_at is None:
        return ""
    days = (today - job.posted_at.astimezone().date()).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    return f"{days} days ago"


def print_picks(console, matches: list[Match], title: str | None = None) -> None:
    today = date.today()
    table = Table("#", "ID", "Score", "Job", "Company", "Location", "Salary", "Posted", title=title)
    for number, match in enumerate(matches, start=1):
        job = match.job
        table.add_row(
            str(number),
            str(job.id),
            f"{match.score:.2f}",
            Text(job.title, style=Style(link=job.url)),
            Text(job.company),
            Text(where(match)),
            Text(salary(job)),
            age(job, today),
        )
    console.print(table)
    for number, match in enumerate(matches, start=1):
        console.print(Text(f"{number}. {match.job.url} via {source_label(match.job.source)}"))


def markdown(matches: list[Match], day: date, todo: list[str] | None = None) -> str:
    lines = [f"# Job picks for {day.isoformat()}", ""]
    if todo:
        lines += ["## Today", "", *(f"- {line}" for line in todo), ""]
    for number, match in enumerate(matches, start=1):
        job = match.job
        since = age(job, day)
        facts = [where(match), salary(job), f"posted {since}" if since else "",
                 f"via {source_label(job.source)}", f"score {match.score:.2f}", f"id {job.id}"]
        lines.append(f"## {number}. {job.title} at {job.company}")
        lines.append(" | ".join(fact for fact in facts if fact))
        lines.append("")
        lines += [f"- {reason}" for reason in match.reasons]
        lines += [f"- Apply: {job.url}", ""]
    return "\n".join(lines)


def html_page(matches: list[Match], day: date, todo: list[str] | None = None) -> str:
    """The day's picks as one HTML file that loads nothing from the internet."""
    page = Template(resources.files("hirejutsu").joinpath("data", "report.html").read_text(encoding="utf-8"))
    count = len(matches)
    items = "".join(f"<li>{escape(line)}</li>" for line in todo or [])
    return page.substitute(
        title=f"Job picks for {day.isoformat()}",
        heading=f"Job picks for {day:%A}, {day.day} {day:%B %Y}",
        count=f"{count} job picked" if count == 1 else f"{count} jobs picked",
        todo=f'<section class="today"><h2>Today</h2><ul>{items}</ul></section>' if items else "",
        picks="\n".join(_pick_html(number, match, day) for number, match in enumerate(matches, start=1)),
    )


def _pick_html(number: int, match: Match, day: date) -> str:
    job = match.job
    link = escape(web_link(job.url))
    reasons = "".join(f"<li>{reason_html(reason)}</li>" for reason in match.reasons)
    command = f"hirejutsu applied {job.id}"
    return f"""<li class="pick">
<div class="rank">{number}</div>
<div>
<h2><a href="{link}" target="_blank" rel="noopener noreferrer">{escape(job.title)}</a></h2>
<p class="company">{escape(job.company)}</p>
<p class="facts">{_facts_html(job, day)}</p>
<p class="score"><span class="bar"><span style="width: {round(match.score * 100)}%"></span></span>Score {match.score:.2f}</p>
<ul class="reasons">{reasons}</ul>
<p class="actions"><a class="open" href="{link}" target="_blank" rel="noopener noreferrer">Open</a>
<span class="command"><code>{command}</code><button type="button" data-command="{command}">Copy</button></span></p>
</div>
</li>"""


def _facts_html(job: Job, day: date) -> str:
    facts = []
    if job.location:
        facts.append(f"<span>{escape(job.location)}</span>")
    if job.remote:
        facts.append('<span class="remote">Remote</span>')
    pay = salary(job)
    if pay:
        facts.append(f"<span>{escape(pay)}</span>")
    since = age(job, day)
    if since:
        facts.append(f"<span>posted {since}</span>")
    facts.append(f"<span>via {escape(source_label(job.source))}</span>")
    return "".join(facts)


def web_link(url: str) -> str:
    """The job link, or "#" for anything that is not http(s), like a javascript: link from a bad listing."""
    return url if url.lower().startswith(("http://", "https://")) else "#"


def export_row(rank: int, match: Match) -> dict:
    """One pick as plain values, for the CSV and JSON files."""
    job = match.job
    return {
        "rank": rank,
        "id": job.id,
        "score": match.score,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "remote": job.remote,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_currency": job.salary_currency,
        "salary_period": job.salary_period,
        "posted_at": job.posted_at.isoformat() if job.posted_at else None,
        "url": job.url,
        "source": source_label(job.source),
        "reasons": match.reasons,
    }


def csv_text(matches: list[Match]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=EXPORT_FIELDS, lineterminator="\n")
    writer.writeheader()
    for rank, match in enumerate(matches, start=1):
        row = export_row(rank, match)
        writer.writerow({**row, "reasons": "; ".join(row["reasons"])})
    return out.getvalue()


def json_text(matches: list[Match]) -> str:
    rows = [export_row(rank, match) for rank, match in enumerate(matches, start=1)]
    return json.dumps(rows, indent=2, ensure_ascii=False) + "\n"


def render(fmt: str, matches: list[Match], day: date, todo: list[str] | None = None) -> str:
    if fmt == "html":
        return html_page(matches, day, todo)
    if fmt == "csv":
        return csv_text(matches)
    if fmt == "json":
        return json_text(matches)
    return markdown(matches, day, todo)


def write_reports(matches: list[Match], config: Config, day: date, todo: list[str] | None = None) -> list[Path]:
    """Save the day's picks in each configured format. Returns the files written."""
    return save_reports(matches, config, day, report_settings(config)["formats"], todo)


def save_reports(matches: list[Match], config: Config, day: date, formats: list[str],
                 todo: list[str] | None = None) -> list[Path]:
    """Save the day's picks in the given formats and delete old reports. Returns the files written."""
    folder = config.reports_dir
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for fmt in formats:
        path = folder / f"{day.isoformat()}.{fmt}"
        # Excel only reads a CSV file as UTF-8 when it starts with a byte order mark.
        path.write_text(render(fmt, matches, day, todo), encoding="utf-8-sig" if fmt == "csv" else "utf-8")
        paths.append(path)
    prune_reports(folder, day, report_settings(config)["keep_days"])
    return paths


def prune_reports(folder: Path, day: date, keep_days: int) -> None:
    """Delete report files dated more than keep_days before day. 0 keeps everything."""
    if keep_days <= 0:
        return
    for path in old_reports(folder, day - timedelta(days=keep_days)):
        path.unlink(missing_ok=True)


def old_reports(folder: Path, cutoff: date) -> list[Path]:
    """A date in the filename alone does not identify a Hirejutsu report."""
    if folder.is_symlink() or folder.resolve() != folder.absolute():
        return []
    found = []
    for path in folder.glob("????-??-??.*"):
        if path.suffix[1:] not in FORMATS or path.is_symlink() or not path.is_file():
            continue
        try:
            dated = date.fromisoformat(path.stem)
            if dated < cutoff and path.stem == dated.isoformat() and daily_report(path):
                found.append(path)
        except (ValueError, OSError, RecursionError):
            continue
    return found


def daily_report(path: Path) -> bool:
    """Check the markers written by render before deleting old exports."""
    with path.open(encoding="utf-8-sig") as file:
        if path.suffix == ".csv":
            return file.readline(1024).rstrip() == ",".join(EXPORT_FIELDS)
        if path.suffix == ".json":
            if not file.read(64).startswith('[\n  {\n    "rank": 1,'):
                return False
            file.seek(0)
            rows = json.load(file)
            return isinstance(rows, list) and all(
                isinstance(row, dict) and list(row) == EXPORT_FIELDS and row["rank"] == index
                for index, row in enumerate(rows, start=1)
            )
        title = f"Job picks for {path.stem}"
        if path.suffix == ".md":
            return file.readline(128).rstrip() == f"# {title}"
        header = file.read(16384)
        return f"<title>{title}</title>" in header and "<code>hirejutsu applied &lt;id&gt;</code>" in header
