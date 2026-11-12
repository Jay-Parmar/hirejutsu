from datetime import date

from hirejutsu.config import Config
from hirejutsu.models import Job, Match
from hirejutsu.notify import picks_message
from hirejutsu.report import html_page, markdown, write_reports

DAY = date(2026, 11, 12)
PICK = Match(Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1", id=12), 0.5)
TODO = [
    "Apply to 1 pick: #1", "Follow up on 1 job: Data Engineer at Globex", "Run hirejutsu followups for the full list.",
]


def test_the_report_starts_with_the_today_part():
    assert markdown([PICK], DAY, TODO).startswith(
        "# Job picks for 2026-11-12\n\n"
        "## Today\n\n"
        "- Apply to 1 pick: #1\n"
        "- Follow up on 1 job: Data Engineer at Globex\n"
        "- Run hirejutsu followups for the full list.\n\n"
        "## 1. Backend Engineer at Acme\n"
    )


def test_the_report_has_no_today_part_with_nothing_to_do():
    assert markdown([PICK], DAY, []) == markdown([PICK], DAY)
    assert "## Today" not in markdown([PICK], DAY)


def test_the_html_report_shows_the_today_part_above_the_picks():
    page = html_page([PICK], DAY, TODO)
    assert ('<section class="today"><h2>Today</h2><ul><li>Apply to 1 pick: #1</li>'
            "<li>Follow up on 1 job: Data Engineer at Globex</li>"
            "<li>Run hirejutsu followups for the full list.</li></ul></section>") in page
    assert page.index('<section class="today">') < page.index('<ol class="picks">')


def test_the_html_report_escapes_the_today_part():
    page = html_page([PICK], DAY, ["Follow up on 1 job: <b>R&D</b> at Acme"])
    assert "Follow up on 1 job: &lt;b&gt;R&amp;D&lt;/b&gt; at Acme" in page


def test_the_html_report_has_no_today_part_with_nothing_to_do():
    assert html_page([PICK], DAY, []) == html_page([PICK], DAY)
    assert '<section class="today">' not in html_page([PICK], DAY)


def test_the_message_starts_with_the_today_part():
    message = picks_message([PICK], DAY, [], todo=TODO)
    assert message.text.startswith(
        "Today:\n"
        "Apply to 1 pick: #1\n"
        "Follow up on 1 job: Data Engineer at Globex\n"
        "Run hirejutsu followups for the full list.\n\n"
        "1. Backend Engineer at Acme\n"
    )
    assert ('<p style="font-weight:bold">Today</p><ul><li>Apply to 1 pick: #1</li>'
            "<li>Follow up on 1 job: Data Engineer at Globex</li>") in message.html
    assert message.html.index("Today") < message.html.index("Backend Engineer")


def test_the_message_escapes_the_today_part():
    message = picks_message([PICK], DAY, [], todo=["Follow up on 1 job: <b>R&D</b> at Acme"])
    assert "&lt;b&gt;R&amp;D&lt;/b&gt;" in message.html


def test_the_message_has_no_today_part_with_nothing_to_do():
    message = picks_message([PICK], DAY, [], todo=[])
    assert message.text.startswith("1. Backend Engineer at Acme")
    assert "Today" not in message.html


def test_the_saved_report_files_start_with_what_to_do_today(tmp_path):
    md, page = write_reports([PICK], Config({}, tmp_path), DAY, TODO)
    assert md.read_text(encoding="utf-8").startswith(
        "# Job picks for 2026-11-12\n\n## Today\n\n- Apply to 1 pick: #1\n")
    assert '<section class="today">' in page.read_text(encoding="utf-8")
