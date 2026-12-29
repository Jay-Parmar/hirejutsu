import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from threading import Barrier

import pytest

from hirejutsu import tailor
from hirejutsu.applicant import Applicant
from hirejutsu.bank import Bank
from hirejutsu.config import Config
from hirejutsu.fill import OutdatedDocuments, tailored_for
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
    assert tailored_for(config, BACKEND, ASHA) == latest
    assert tailored_for(config, PLATFORM, ASHA) == platform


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
    assert tailored_for(config, BACKEND, ASHA) == backend.result()
    assert tailored_for(config, PLATFORM, ASHA) == platform.result()
    assert "Backend Engineer role" in backend.result()[1].with_suffix(".txt").read_text(encoding="utf-8")
    assert "Platform Engineer role" in platform.result()[1].with_suffix(".txt").read_text(encoding="utf-8")


def test_a_legacy_unbound_resume_at_the_same_company_is_ignored(tmp_path):
    config = Config({}, tmp_path)
    save(config, replace(BACKEND, id=None))
    assert tailored_for(config, BACKEND, ASHA) == (None, None)


def test_documents_match_the_posting_and_printed_contact_details(tmp_path):
    config = Config({}, tmp_path)
    pair = save(config, BACKEND)
    for applicant in [replace(ASHA, first_name="Kim"), replace(ASHA, email="new@example.com"),
                      replace(ASHA, links={"github": "https://example.org"})]:
        with pytest.raises(OutdatedDocuments):
            tailored_for(config, BACKEND, applicant)
    with pytest.raises(OutdatedDocuments):
        tailored_for(config, replace(BACKEND, description="New requirements"), ASHA)
    assert tailored_for(config, BACKEND, replace(ASHA, answers={"notice_period": "2 weeks"})) == pair


def test_old_index_needs_fresh_documents(tmp_path):
    config = Config({}, tmp_path)
    save(config, BACKEND)
    path = tailor.binding_path(config, BACKEND.id)
    binding = json.loads(path.read_text(encoding="utf-8"))
    del binding["revision"]
    path.write_text(json.dumps(binding), encoding="utf-8")
    with pytest.raises(OutdatedDocuments):
        tailored_for(config, BACKEND, ASHA)


@pytest.mark.parametrize("index", [0, 1])
def test_replaced_upload_needs_fresh_documents(tmp_path, index):
    config = Config({}, tmp_path)
    pair = save(config, BACKEND)
    pair[index].write_bytes(b"Another application")
    with pytest.raises(OutdatedDocuments):
        tailored_for(config, BACKEND, ASHA)


def test_another_job_reusing_deleted_filenames_cannot_inherit_the_binding(tmp_path):
    config = Config({}, tmp_path)
    resume, note = save(config, BACKEND)
    for path in (resume, note, resume.with_suffix(".md"), note.with_suffix(".txt")):
        path.unlink()
    assert save(config, PLATFORM) == (resume, note)
    with pytest.raises(OutdatedDocuments):
        tailored_for(config, BACKEND, ASHA)
    assert tailored_for(config, PLATFORM, ASHA) == (resume, note)


def test_reused_job_id_or_changed_destination_does_not_inherit_a_pair(tmp_path):
    config = Config({}, tmp_path)
    save(config, BACKEND)
    assert tailored_for(config, replace(PLATFORM, id=BACKEND.id), ASHA) == (None, None)
    assert tailored_for(config, replace(BACKEND, url=PLATFORM.url), ASHA) == (None, None)


def test_a_missing_cover_note_leaves_the_bound_resume_and_a_missing_resume_leaves_neither(tmp_path):
    config = Config({}, tmp_path)
    resume, note = save(config, BACKEND)
    note.unlink()
    assert tailored_for(config, BACKEND, ASHA) == (resume, None)
    resume.unlink()
    assert tailored_for(config, BACKEND, ASHA) == (None, None)
