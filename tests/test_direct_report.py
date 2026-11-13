from datetime import date

from hirejutsu.models import Job, Match
from hirejutsu.report import html_page

DAY = date(2026, 11, 12)
LINK = (
    '<a href="https://jobs.lever.co/acme" target="_blank" rel="noopener noreferrer" '
    'style="overflow-wrap: anywhere">https://jobs.lever.co/acme</a>'
)


def page(reason):
    job = Job("linkedin", "1", "Python Engineer", "Acme", "https://www.linkedin.com/jobs/view/1", id=1)
    return html_page([Match(job, 0.8, [reason])], DAY)


def test_a_link_in_a_reason_opens_from_the_html_report():
    html = page("Apply on Acme's careers page: https://jobs.lever.co/acme")
    assert f"<li>Apply on Acme&#x27;s careers page: {LINK}</li>" in html


def test_a_full_stop_after_a_link_is_left_out_of_it():
    assert f"<li>Apply at {LINK}.</li>" in page("Apply at https://jobs.lever.co/acme.")


def test_the_rest_of_the_reason_stays_escaped():
    html = page("<b>Fish & Chips</b> https://jobs.lever.co/acme <i>")
    assert f"<li>&lt;b&gt;Fish &amp; Chips&lt;/b&gt; {LINK} &lt;i&gt;</li>" in html


def test_only_web_addresses_become_links():
    html = page("Not javascript:alert(1) or ftp://acme.example/jobs")
    assert "<li>Not javascript:alert(1) or ftp://acme.example/jobs</li>" in html
