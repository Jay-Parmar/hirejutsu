from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.models import Job, Match
from hirejutsu.notify import ago, alert_message

NOW = datetime(2026, 10, 17, 12, 0, tzinfo=timezone.utc)
LINK = "https://boards.greenhouse.io/acme/jobs/1"


def match(title="Backend Engineer", company="Acme", posted=timedelta(hours=2), **kwargs):
    job = Job("greenhouse", "1", title, company, LINK, posted_at=NOW - posted if posted else None, **kwargs)
    return Match(job, 0.8)


def test_an_alert_is_one_short_line_and_the_link():
    message = alert_message([match(location="Bengaluru")], NOW)
    assert message.subject == "hirejutsu: new match"
    assert message.text == f"New match: Backend Engineer at Acme, Bengaluru, posted 2 hours ago\n{LINK}"
    assert message.link == LINK


def test_several_alerts_go_in_one_message():
    message = alert_message([match(remote=True), match("Data Engineer", "Beta", posted=None)], NOW)
    assert message.subject == "hirejutsu: 2 new matches"
    assert message.text.split("\n\n") == [
        f"New match: Backend Engineer at Acme, Remote, posted 2 hours ago\n{LINK}",
        f"New match: Data Engineer at Beta\n{LINK}",
    ]


def test_the_alert_html_is_escaped():
    message = alert_message([match("R&D <Lead>")], NOW)
    assert "New match: R&amp;D &lt;Lead&gt; at Acme" in message.html
    assert f'<a href="{LINK}"' in message.html


@pytest.mark.parametrize("before, text", [
    (timedelta(seconds=20), "just now"),
    (timedelta(hours=-1), "just now"),
    (timedelta(minutes=1), "1 minute ago"),
    (timedelta(minutes=40), "40 minutes ago"),
    (timedelta(minutes=61), "1 hour ago"),
    (timedelta(hours=23, minutes=59), "23 hours ago"),
    (timedelta(days=1, hours=3), "1 day ago"),
    (timedelta(days=3), "3 days ago"),
])
def test_ago(before, text):
    assert ago(NOW - before, NOW) == text
