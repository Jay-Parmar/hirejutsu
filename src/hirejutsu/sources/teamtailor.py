"""Teamtailor job boards, read from their RSS feed."""

from xml.etree import ElementTree

from ..companies import Company
from ..models import Job
from ..text import clean, html_to_text, parse_date
from . import register
from .ats import AtsSource, tags

NS = {"tt": "https://teamtailor.com/locations"}
# remoteStatus is fully for fully remote jobs. Others, like none or temporary, do not say.
REMOTE = {"fully": True, "hybrid": False, "onsite": False}
# The feed lists 100 jobs unless told otherwise, so bigger boards are read a page at a time.
PAGE = 100


@register
class Teamtailor(AtsSource):
    name = "teamtailor"
    label = "Teamtailor career pages"
    complete = True

    def board_jobs(self, board: Company) -> list[Job]:
        url = f"https://{board.slug}.teamtailor.com/jobs.rss"
        jobs, offset = {}, 0
        while True:
            feed = ElementTree.fromstring(self.client.get_bytes(url, params={"per_page": PAGE, "offset": offset}))
            channel = feed.find("channel")
            company = board.name or clean(channel.findtext("title"))
            page = [self.to_job(company, item) for item in channel.iter("item")]
            new = [job for job in page if job.external_id not in jobs]
            jobs.update((job.external_id, job) for job in new)
            offset += len(page)
            # A feed that ignores the offset sends the same jobs again.
            if len(page) < PAGE or not new:
                return list(jobs.values())

    def to_job(self, company: str, item: ElementTree.Element) -> Job:
        def text(path, within=item):
            return clean(within.findtext(path, namespaces=NS))

        places = []
        for place in item.iterfind("tt:locations/tt:location", NS):
            parts = [text("tt:city", place), text("tt:country", place)]
            places.append(", ".join(part for part in parts if part))
        return Job(
            source=self.name,
            external_id=text("guid"),
            title=text("title"),
            company=company,
            url=text("link"),
            location="; ".join(place for place in places if place),
            remote=REMOTE.get(text("remoteStatus").lower()),
            description=html_to_text(item.findtext("description")),
            posted_at=parse_date(text("pubDate")),
            department=text("tt:department"),
            tags=tags(text("tt:role")),
        )
