from hirejutsu.daily import pick_more
from hirejutsu.models import Job, Match


def entry(number, company="", title="", score=0.5):
    """A match for job number, at its own company unless one is given."""
    job = Job("demo", str(number), title or f"Engineer {number}", company or f"Company {number}",
              f"https://x/{number}", id=number)
    return Match(job, score)


def test_pick_more_never_picks_a_job_twice_in_a_day():
    repost = Match(Job("other", "9", "Engineer 2", "Company 2", "https://y/9", id=9), 0.9)
    assert pick_more([repost, entry(1), entry(3)], [entry(1), entry(2)], 10, 2) == [entry(3)]


def test_pick_more_counts_the_earlier_picks_per_company():
    matches = [entry(2, company="acme "), entry(3, company="Acme"), entry(4)]
    assert pick_more(matches, [entry(1, company="Acme")], 10, 2) == [entry(2, company="acme "), entry(4)]


def test_pick_more_takes_up_to_top_after_the_earlier_picks():
    assert pick_more([entry(number) for number in range(2, 6)], [entry(1)], 2, 2) == [entry(2), entry(3)]
