"""Zoho Recruit career pages, read from their RSS feed."""

import html
from xml.etree import ElementTree

from ..companies import Company
from ..models import Job
from ..text import clean, html_to_text, parse_date
from . import register
from .ats import AtsSource, remote_from

# The job text is wrapped in this span, after lines like "Location: Chennai Tamil Nadu India".
TEXT_START = '<span id="spandesc">'


@register
class ZohoRecruit(AtsSource):
    """The feed can leave out some of the jobs the careers page shows, so it is not complete."""

    name = "zohorecruit"
    label = "Zoho Recruit career pages"

    def board_jobs(self, board: Company) -> list[Job]:
        # Boards are named by their host, like acme.zohorecruit.in, as each region has its own.
        feed = ElementTree.fromstring(self.client.get_bytes(f"https://{board.slug}/jobs/Careers/rss"))
        channel = feed.find("channel")
        company = board.name or clean(channel.findtext("title")).removesuffix(" - Careers")
        return [self.to_job(company, item) for item in channel.iter("item")]

    def to_job(self, company: str, item: ElementTree.Element) -> Job:
        raw = item.findtext("description") or ""
        head, start, rest = raw.partition(TEXT_START)
        body = rest.rpartition("</span>")[0] if start else raw
        fields = dict(line.split(": ", 1) for line in html_to_text(head).splitlines() if ": " in line)
        location = clean(fields.get("Location"))
        return Job(
            source=self.name,
            external_id=clean(item.findtext("guid")),
            title=clean(html.unescape(item.findtext("title") or "")),
            company=company,
            url=clean(item.findtext("link")).partition("?")[0],
            location=location,
            remote=remote_from(location),
            description=html_to_text(body),
            # Indian accounts date their jobs in IST, which the date parser does not know.
            posted_at=parse_date(clean(item.findtext("pubDate")).replace(" IST", " +0530")),
            department=clean(fields.get("Category")),
        )
