"""Following up on what you sent about a job, and the day's to-do list. Nothing here sends anything."""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import escape
from importlib import resources
from pathlib import Path
from string import Template

from .config import Config
from .errors import HirejutsuError
from .models import Job, Match
from .outreach import EMAILED, MOVED_ON, and_list, can_contact, mailto, role
from .referrals import ASKED, Network, Referrer, asked
from .report import web_link
from .store import FollowupEvent, Store, current_attempt

FOLLOWUPS_DEFAULTS = {"after_days": 6, "no_reply_days": 21}
FOLLOWED_UP = "Followed up"
NO_REPLY = re.compile(r"No reply after \d+ days")
# The id line of a job on a saved outreach page and its surest contact, as outreach.markdown writes them.
# Guessed addresses can bounce, so only those from the job post or the company's site count.
SAVED_CONTACT = re.compile(r"\| id (\d+)\n\nWho to write to:\n- ([^\s,]+)[^\n]* \((?:stated|site)\):")
# How many things of each part of the to-do list the daily report names.
SHOWN = 3


class StaleFollowup(HirejutsuError):
    """A recipient or its application has changed."""


@dataclass
class Followup:
    """Something you did about a job that is worth one follow-up: applying, an email or a referral ask."""

    # applied, emailed or asked
    kind: str
    at: datetime
    # One emailed address or the person you asked.
    who: str = ""
    done: datetime | None = None
    replied: datetime | None = None
    until: date | None = None
    quiet: datetime | None = None
    origin_id: int = field(default=0, compare=False)
    recipient: int = field(default=0, compare=False)
    revision: int = field(default=0, compare=False)

    @property
    def key(self) -> str:
        """A recipient on a saved event, at its current revision."""
        return f"{self.origin_id}.{self.recipient}.{self.revision}" if self.origin_id else ""

    @property
    def waiting(self) -> bool:
        return not self.done and not self.replied and not self.quiet


@dataclass
class Step:
    """What to do for one follow-up, and the message to send for it, if any."""

    note: str
    to: str = ""
    subject: str = ""
    text: str = ""


@dataclass
class Due:
    """A job with follow-ups due, and the steps for them once they are drafted."""

    job: Job
    followups: list[Followup]
    # True when you applied and neither emailed nor asked anyone about the job.
    plain: bool
    steps: list[Step] = field(default_factory=list)


@dataclass
class Todo:
    """The day's to-do list, in the order to work through it."""

    # Today's picks you have not marked yet, with their pick numbers.
    picks: list[tuple[int, Match]]
    # People you know at today's picks that you have not asked to refer you yet.
    asks: list[tuple[Match, Referrer]]
    due: list[Due]
    # Applications that went to no reply today.
    quiet: list[Job]

    def __bool__(self) -> bool:
        return bool(self.picks or self.asks or self.due or self.quiet)

    @property
    def count(self) -> int:
        return len(self.picks) + len(self.asks) + sum(len(item.followups) for item in self.due)


def working_days_after(day: date, count: int) -> date:
    """The date count working days after day. Saturday and Sunday do not count."""
    while count > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            count -= 1
    return day


def due_date(followup: Followup, after_days: int) -> date:
    """The day a follow-up is due: after_days working days after the day you did it, in your time zone."""
    return followup.until or working_days_after(followup.at.astimezone().date(), after_days)


def open_followups(history: list, after_days: int, *, include_quiet: bool = False) -> list[Followup]:
    """Replay contact events and older, job-wide notes in entry order."""
    found = []
    if history and not isinstance(history[0], FollowupEvent):
        history = [FollowupEvent(*entry, 0) for entry in history]
    if next((event.status for event in reversed(history) if event.status), None) == "applied":
        history = current_attempt(history)
    for event in history:
        status, at, note = event[:3]
        ask = ASKED.fullmatch(note)
        if event.action:
            for item in found:
                if (item.origin_id, item.recipient) == (event.origin_id, event.recipient):
                    item.revision = event.id
                    item.until = event.until
                    if event.action == "done":
                        item.done = at
                    elif event.action == "reply":
                        item.replied = at
                    break
        elif not status and include_quiet and NO_REPLY.fullmatch(note):
            for item in found:
                item.quiet = at
                item.revision = event.id
        elif status in MOVED_ON or NO_REPLY.fullmatch(note):
            found = []
        elif status:
            # Applying again starts the wait over, and taking a job back to new or saved drops the application.
            found = [item for item in found if item.kind != "applied"]
            if status == "applied":
                found.append(Followup("applied", at, origin_id=event.id))
            for item in found:
                item.revision = event.id
        elif note.startswith(EMAILED):
            seen = set()
            for index, address in enumerate(note[len(EMAILED):].split(",")):
                who = address.strip()
                if who and who.casefold() not in seen:
                    seen.add(who.casefold())
                    found.append(Followup("emailed", at, who, origin_id=event.id, recipient=index))
        elif ask:
            found.append(Followup("asked", at, ask.group(1), origin_id=event.id))
        elif note == FOLLOWED_UP:
            follow_up(found, at, after_days, event.id)
    return found


def follow_up(found: list[Followup], at: datetime, after_days: int, revision: int) -> None:
    """Replay a legacy 'Followed up' note using its original meaning."""
    waiting = [item for item in found if item.waiting]
    due = [item for item in waiting if due_date(item, after_days) <= at.astimezone().date()]
    for item in due or waiting:
        item.done = at
        item.revision = revision


def job_steps(store: Store, job_id: int, settings: dict) -> tuple[list[Followup], bool]:
    """Include contacts that can still reply after a reminder left today's list."""
    history = store.followup_events(job_id).get(job_id, [])
    found = open_followups(history, settings["after_days"], include_quiet=True)
    plain = all(item.kind == "applied" for item in found)
    return [item for item in found if not item.replied], plain


def for_job(store: Store, job_id: int, settings: dict) -> list[Followup]:
    return job_steps(store, job_id, settings)[0]


def record_action(store: Store, job_id: int, settings: dict, action: str, key: str | None,
                  now: datetime, until: str = "") -> str:
    """Record one manual action against the latest view of a recipient."""
    with store._write():
        history = store.followup_events(job_id).get(job_id, [])
        items = open_followups(history, settings["after_days"], include_quiet=True)
        if key is None and action == "done":
            # An old report can still point at this job after a reply or reapplication.
            origins = [event for event in history if event.status == "applied" or
                       event.note.startswith(EMAILED) or ASKED.fullmatch(event.note)]
            if len(items) > 1 or len(origins) > 1 or any(event.action for event in history):
                raise HirejutsuError(f"Choose one --step from hj followups list {job_id}.")
            if not history:
                store.add_note(job_id, FOLLOWED_UP, now)
                return FOLLOWED_UP
            key = items[0].key if items else None
        item = next((item for item in items if item.key == key), None)
        if not item or item.replied or (not item.waiting and action != "reply"):
            raise StaleFollowup(f"Follow-up changed. Refresh with hj followups list {job_id}.")
        target = item.who or "the hiring team"
        resume = None
        if action == "snooze":
            try:
                resume = date.fromisoformat(until)
            except ValueError:
                raise HirejutsuError("Choose a date in YYYY-MM-DD format.") from None
            current = max(now.astimezone().date(), due_date(item, settings["after_days"]))
            if resume.isoformat() != until or resume <= current:
                raise HirejutsuError("Choose a date after today and the current due date.")
            note = f"Snoozed {target} until {until}"
        elif action == "reply":
            note = f"Reply from {target}"
        elif action == "done":
            note = f"Followed up with {item.who}" if item.who else FOLLOWED_UP
        else:
            raise HirejutsuError("Unknown follow-up action.")
        store.add_followup_note(job_id, note, now, item.origin_id, item.recipient, action, resume)
        return note


def unreviewed(picks: list[Match]) -> list[tuple[int, Match]]:
    """Open picks still awaiting a decision, with their original numbers."""
    return [(number, match) for number, match in enumerate(picks, start=1)
            if match.job.status == "new" and match.job.closed_at is None]


def pending_followups(store: Store, settings: dict, today: date) -> tuple[list, dict[int, bool]]:
    """Due steps and quiet jobs, with a flag for each missing no-reply note."""
    after = settings["after_days"]
    due, quiet = [], {}
    for job_id, history in store.followup_events().items():
        found = open_followups(history, after)
        if no_reply(found, settings, today):
            quiet[job_id] = True
            continue
        for event in reversed(history):
            if event.status or event.action == "reply" or event.at.astimezone().date() != today:
                break
            if NO_REPLY.fullmatch(event.note):
                quiet[job_id] = False
                break
        waiting = [item for item in found if item.waiting and due_date(item, after) <= today]
        if waiting:
            due.append((job_id, waiting, all(item.kind == "applied" for item in found)))
    due.sort(key=lambda row: (min(due_date(item, after) for item in row[1]), row[1][0].at, row[0]))
    return due, quiet


def make_todo(store: Store, picks: list[Match], network: Network, settings: dict, now: datetime,
              *, preview: bool = False) -> Todo:
    """Build the day's list. Previews leave no-reply notes to the daily run."""
    due, quiet = pending_followups(store, settings, now.astimezone().date())
    if not preview:
        for job_id, needs_note in quiet.items():
            if needs_note:
                with store._write():
                    history = store.followup_events(job_id).get(job_id, [])
                    if no_reply(open_followups(history, settings["after_days"]), settings, now.astimezone().date()):
                        store.add_note(job_id, f"No reply after {settings['no_reply_days']} days", now)
    return Todo(
        unreviewed(picks), referral_asks(store, picks, network),
        [Due(store.get_job(job_id), waiting, plain) for job_id, waiting, plain in due],
        [store.get_job(job_id) for job_id in quiet],
    )


def referral_asks(store: Store, picks: list[Match], network: Network) -> list[tuple[Match, Referrer]]:
    """Everyone you know at the picks that you have not asked about them, leaving out jobs that moved on."""
    asks = []
    for match in picks:
        if can_contact(match.job):
            done = asked(store, match.job.id)
            asks += [(match, person) for person in network.at(match.job.company) if person.name.lower() not in done]
    return asks


def no_reply(found: list[Followup], settings: dict, today: date) -> bool:
    """True once you applied no_reply_days ago, and its follow-up was done or due after_days working days ago."""
    application = next((item for item in found if item.kind == "applied"), None)
    if application is None or any(item.replied or (item.waiting and item.until) for item in found):
        return False
    after_days = settings["after_days"]
    nudged = max((item.done.astimezone().date() for item in found if item.done), default=application.at.date())
    if not application.done:
        nudged = max(nudged, due_date(application, after_days))
    return (today >= application.at.astimezone().date() + timedelta(days=settings["no_reply_days"])
            and all(not item.waiting or due_date(item, after_days) < today for item in found)
            and today >= working_days_after(nudged, after_days))


def day_text(at: datetime) -> str:
    """The day in your time zone, like "3 November"."""
    day = at.astimezone()
    return f"{day.day} {day:%B}"


def what_you_did(followup: Followup) -> str:
    """Like "Emailed jobs@acme.com on 3 November"."""
    if followup.kind == "emailed":
        return f"Emailed {followup.who} on {day_text(followup.at)}"
    if followup.kind == "asked":
        return f"Asked {followup.who} for a referral on {day_text(followup.at)}"
    return f"Applied on {day_text(followup.at)}"


def message(job: Job, followup: Followup, name: str) -> str:
    """A short, friendly nudge about what you sent, signed with your name."""
    day = day_text(followup.at)
    if followup.kind == "asked":
        greeting = f"Hi {followup.who.split()[0]},"
        lines = [
            f"I am following up on my message of {day} about the {role(job)} at {job.company} ({job.url}).",
            "Would you be open to referring me? I would be happy to send you my resume.",
            "No worries at all if now is not a good time.",
        ]
    else:
        greeting = f"Hi {job.company} team,"
        if followup.kind == "emailed":
            first = f"I wrote to you on {day} about the {role(job)} at {job.company} ({job.url})."
        else:
            first = f"I applied for the {role(job)} at {job.company} on {day} ({job.url})."
        lines = [
            first,
            "I am still very interested and would be glad to tell you more about my experience.",
            "Could you let me know where things stand?",
        ]
    sign_off = f"Thanks,\n{name}" if name else "Thanks,"
    return f"{greeting}\n\n" + "\n".join(lines) + f"\n\n{sign_off}"


def found_addresses(folder: Path) -> dict[int, str]:
    """The hiring address each outreach page saved in folder found for a job, by job id."""
    found = {}
    for path in sorted(folder.glob("outreach-*.md")):
        for job_id, address in SAVED_CONTACT.findall(path.read_text(encoding="utf-8")):
            found[int(job_id)] = address
    return found


def draft(todo: Todo, name: str, found: dict[int, str]) -> None:
    """Write the steps for each job due, signed with name. found has the hiring addresses outreach found."""
    for due in todo.due:
        due.steps = [step(due, item, name, found.get(due.job.id, "")) for item in due.followups]


def step(due: Due, followup: Followup, name: str, address: str) -> Step:
    """The note and message for one follow-up. A plain application gets an email when there is an address."""
    job = due.job
    did = what_you_did(followup)
    if followup.kind == "emailed":
        return Step(f"{did}.", followup.who.replace(" ", ""), f"Re: {role(job)} at {job.company}",
                    message(job, followup, name))
    if followup.kind == "asked":
        return Step(f"{did}.", text=message(job, followup, name))
    if due.plain and address:
        return Step(f"{did}. Check the status on the site where you applied, or write to {address}.", address,
                    f"My application for the {role(job)} at {job.company}", message(job, followup, name))
    return Step(f"{did}. Check the status on the site where you applied.")


def markdown(todo: Todo, day: date) -> str:
    lines = [f"# To do for {day.isoformat()}", ""]
    if not todo:
        lines += ["Nothing to do today.", ""]
    if todo.picks:
        lines += ["## Apply", ""]
        lines += [f"- #{number} {job_line(match.job)}" for number, match in todo.picks]
        lines.append("")
    if todo.asks:
        lines += ["## Ask for a referral", ""]
        lines += [f"- {person.name} for {job_line(match.job)}" for match, person in todo.asks]
        lines += ["", "Run `hirejutsu referrals` for the messages.", ""]
    if todo.due:
        lines += ["## Follow up", ""]
        for due in todo.due:
            job = due.job
            lines += [f"### {job.title} at {job.company}", f"{job.url} | id {job.id}", ""]
            for item, step in zip(due.followups, due.steps):
                lines += step_lines(step)
                if item.key:
                    lines += [f"After following up: `{done_command(job, item)}`", ""]
    if todo.quiet:
        lines += ["## No reply", ""]
        lines += [f"- {job_line(job)}" for job in todo.quiet]
        lines.append("")
    return "\n".join(lines)


def job_line(job: Job) -> str:
    return f"[{job.title} at {job.company}]({job.url}) | id {job.id}"


def step_lines(item: Step) -> list[str]:
    """The note, then the message with its subject and a link that writes the email, when there is one."""
    lines = [item.note, ""]
    if item.text:
        subject = [f"Subject: {item.subject}", ""] if item.subject else []
        lines += ["```", *subject, item.text, "```", ""]
    if item.to:
        lines += [f"[Write email]({mailto(item.to, item.subject, item.text)})", ""]
    return lines


def save_pages(todo: Todo, config: Config, day: date) -> list[Path]:
    """Write the to-do list to todo-YYYY-MM-DD.md and .html in the reports folder. Returns the files."""
    folder = config.reports_dir
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for suffix, render in (("md", markdown), ("html", html_page)):
        path = folder / f"todo-{day.isoformat()}.{suffix}"
        path.write_text(render(todo, day), encoding="utf-8")
        paths.append(path)
    return paths


def html_page(todo: Todo, day: date) -> str:
    """The to-do list as one HTML file that loads nothing from the internet."""
    page = Template(resources.files("hirejutsu").joinpath("data", "todo.html").read_text(encoding="utf-8"))
    parts = [
        _part("Apply", [_pick_html(number, match) for number, match in todo.picks]),
        _part("Ask for a referral", [_ask_html(match, person) for match, person in todo.asks],
              "Run <code>hirejutsu referrals</code> for the messages."),
        _part("Follow up", [_due_html(due) for due in todo.due]),
        _part("No reply", [f"<li>{_job_html(job)}</li>" for job in todo.quiet]),
    ]
    return page.substitute(
        title=f"To do for {day.isoformat()}",
        heading=f"To do for {day:%A}, {day.day} {day:%B %Y}",
        count=things_to_do(todo.count),
        parts="\n".join(part for part in parts if part),
    )


def things_to_do(count: int) -> str:
    if not count:
        return "Nothing to do today"
    return "1 thing to do today" if count == 1 else f"{count} things to do today"


def _part(title: str, items: list[str], hint: str = "") -> str:
    """A heading and its list, or nothing when the list is empty."""
    if not items:
        return ""
    hint = f'\n<p class="hint">{hint}</p>' if hint else ""
    return f'<h2>{title}</h2>\n<ul class="items">\n' + "\n".join(items) + f"\n</ul>{hint}"


def _job_html(job: Job) -> str:
    """The job title linked to the job, then its company and id."""
    return (f'<a class="job" href="{escape(web_link(job.url))}" target="_blank" rel="noopener noreferrer">'
            f'{escape(job.title)}</a> at {escape(job.company)} <span class="facts">id {job.id}</span>')


def _command_html(command: str) -> str:
    """A command and a button that copies it."""
    command = escape(command)
    button = f'<button type="button" data-copy="{command}">Copy</button>'
    return f'<span class="command"><code>{command}</code>{button}</span>'


def _pick_html(number: int, match: Match) -> str:
    return (f'<li><span class="number">#{number}</span>{_job_html(match.job)}\n'
            f'<p class="actions">{_command_html(f"hirejutsu applied {match.job.id}")}</p></li>')


def _ask_html(match: Match, person: Referrer) -> str:
    name = escape(person.name)
    if person.link:
        name = (f'<a class="person" href="{escape(web_link(person.link))}" target="_blank" rel="noopener noreferrer">'
                f"{name}</a>")
    return f"<li>{name} for {_job_html(match.job)}</li>"


def done_command(job: Job, item: Followup) -> str:
    return f"hirejutsu followups done {job.id} --step {item.key}"


def _due_html(due: Due) -> str:
    parts = []
    for item, step in zip(due.followups, due.steps):
        parts.append(_step_html(step))
        if item.key:
            parts.append(f'<p class="actions">{_command_html(done_command(due.job, item))}</p>')
    steps = "\n".join(parts)
    return f"""<li>
<h3>{_job_html(due.job)}</h3>
{steps}
</li>"""


def _step_html(item: Step) -> str:
    """The note and, when there is one, the message with buttons to copy it or write the email."""
    if not item.text:
        return f'<div class="step"><p>{escape(item.note)}</p></div>'
    text = escape(item.text)
    email = ""
    if item.to:
        email = f'\n<a class="open" href="{escape(mailto(item.to, item.subject, item.text))}">Write email</a>'
    return f"""<div class="step">
<p>{escape(item.note)}</p>
<pre class="draft">{text}</pre>
<p class="actions"><button type="button" data-copy="{text}">Copy message</button>{email}</p>
</div>"""


def today_lines(todo: Todo, more: str = "Run hirejutsu followups for the full list.") -> list[str]:
    """Counts and the first few things in each part of the to-do list, for the daily report and message."""
    lines = []
    if todo.picks:
        numbers = [f"#{number}" for number, _ in todo.picks]
        lines.append(f"Apply to {count(len(numbers), 'pick')}: {first_few(numbers)}")
    if todo.asks:
        people = [f"{person.name} at {match.job.company}" for match, person in todo.asks]
        lines.append(f"Ask {count(len(people), 'person', 'people')} for a referral: {first_few(people)}")
    if todo.due:
        jobs = [f"{due.job.title} at {due.job.company}" for due in todo.due]
        lines.append(f"Follow up on {count(len(jobs), 'job')}: {first_few(jobs)}")
    if todo.quiet:
        jobs = [f"{job.title} at {job.company}" for job in todo.quiet]
        lines.append(f"No reply to {count(len(jobs), 'application')}: {first_few(jobs)}")
    # The last line says where the full list is.
    if lines and more:
        lines.append(more)
    return lines


def count(number: int, thing: str, things: str = "") -> str:
    """Like "1 pick" or "3 picks"."""
    return f"{number} {thing}" if number == 1 else f"{number} {things or thing + 's'}"


def first_few(items: list[str]) -> str:
    """Like "a, b and c", or "a, b, c and 2 more"."""
    if len(items) > SHOWN:
        return f"{', '.join(items[:SHOWN])} and {len(items) - SHOWN} more"
    return and_list(items)
