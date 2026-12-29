from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from threading import Barrier

from hirejutsu import tailor
from hirejutsu.applicant import Applicant
from hirejutsu.bank import Bank
from hirejutsu.config import Config
from hirejutsu.fill import tailored_for
from hirejutsu.models import Job

ASHA = Applicant(first_name="Asha", last_name="Rao")
DAY = date(2026, 11, 12)
BACKEND = Job("lever", "1", "Backend Engineer", "Acme", "https://jobs.lever.co/acme/1", id=1)
PLATFORM = Job("lever", "2", "Platform Engineer", "Acme", "https://jobs.lever.co/acme/2", id=2)


def save(config, job):
    resume = tailor.resume_for(job, Bank(), ASHA, 52)
    paths = tailor.save(resume, tailor.cover_note(resume, 5), config, DAY)
    return paths[0], paths[3]


def test_each_role_uses_its_own_latest_resume_and_cover_note(tmp_path):
    config = Config({}, tmp_path)
    first = save(config, BACKEND)
    platform = save(config, PLATFORM)
    latest = save(config, BACKEND)
    assert len(set([*first, *platform, *latest])) == 6
    assert tailored_for(config, BACKEND) == latest
    assert tailored_for(config, PLATFORM) == platform


def test_simultaneous_tailoring_keeps_the_files_bound_to_each_posting(tmp_path, monkeypatch):
    config = Config({}, tmp_path)
    original = tailor.write_docx
    selected = Barrier(2)

    def write_together(*args):
        selected.wait(timeout=5)
        return original(*args)

    monkeypatch.setattr(tailor, "write_docx", write_together)
    with ThreadPoolExecutor(max_workers=2) as writers:
        backend = writers.submit(save, config, BACKEND)
        platform = writers.submit(save, config, PLATFORM)
    assert backend.result() != platform.result()
    assert tailored_for(config, BACKEND) == backend.result()
    assert tailored_for(config, PLATFORM) == platform.result()
    assert "Backend Engineer role" in backend.result()[1].with_suffix(".txt").read_text(encoding="utf-8")
    assert "Platform Engineer role" in platform.result()[1].with_suffix(".txt").read_text(encoding="utf-8")


def test_a_legacy_unbound_resume_at_the_same_company_is_ignored(tmp_path):
    config = Config({}, tmp_path)
    save(config, replace(BACKEND, id=None))
    assert tailored_for(config, BACKEND) == (None, None)


def test_reused_job_id_or_changed_destination_does_not_inherit_a_pair(tmp_path):
    config = Config({}, tmp_path)
    save(config, BACKEND)
    assert tailored_for(config, replace(PLATFORM, id=BACKEND.id)) == (None, None)
    assert tailored_for(config, replace(BACKEND, url=PLATFORM.url)) == (None, None)


def test_a_missing_cover_note_leaves_the_bound_resume_and_a_missing_resume_leaves_neither(tmp_path):
    config = Config({}, tmp_path)
    resume, note = save(config, BACKEND)
    note.unlink()
    assert tailored_for(config, BACKEND) == (resume, None)
    resume.unlink()
    assert tailored_for(config, BACKEND) == (None, None)
