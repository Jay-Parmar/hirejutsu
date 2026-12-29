from hirejutsu.models import Job


def make_job(**kwargs):
    fields = {"source": "lever", "external_id": "abc", "title": "Backend Engineer", "company": "Acme", "url": "https://x"}
    fields.update(kwargs)
    return Job(**fields)


def test_key_combines_source_and_id():
    assert make_job().key == "lever:abc"


def test_fingerprint_ignores_case_and_punctuation():
    a = make_job(company="Acme, Inc.", title="Senior Backend Engineer (Python)")
    b = make_job(source="remoteok", company="acme inc", title="Senior Backend Engineer - Python")
    assert a.fingerprint == b.fingerprint


def test_fingerprint_differs_by_title():
    assert make_job(title="Backend Engineer").fingerprint != make_job(title="Frontend Engineer").fingerprint


def test_a_posting_key_matches_the_verified_application_url():
    posting = make_job(url="https://jobs.lever.co/acme/abc")
    copy = make_job(url="https://JOBS.LEVER.CO/acme/abc/apply?utm_source=jobboard", source="linkedin", external_id="1")
    assert posting.posting_key == copy.posting_key == "https://jobs.lever.co/acme/abc/apply"


def test_a_posting_key_preserves_board_region_and_id():
    links = [
        "https://jobs.lever.co/acme/1",
        "https://jobs.eu.lever.co/acme/1",
        "https://jobs.lever.co/other/1",
        "https://jobs.lever.co/acme/2",
        "https://job-boards.greenhouse.io/acme/jobs/1",
        "https://job-boards.eu.greenhouse.io/acme/jobs/1",
    ]
    assert len({make_job(url=link).posting_key for link in links}) == len(links)


def test_repost_fingerprints_preserve_programming_languages():
    assert make_job(title="C++ Developer").fingerprint != make_job(title="C# Developer").fingerprint
