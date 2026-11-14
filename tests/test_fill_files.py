from hirejutsu.applicant import Applicant
from hirejutsu.config import Config
from hirejutsu.fill import tailored

ASHA = Applicant(first_name="Asha", last_name="Rao")


def write(folder, *names):
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).write_text("x", encoding="utf-8")


def test_the_newest_resume_and_cover_note_for_the_company(tmp_path):
    write(
        tmp_path / "tailored",
        "Asha_Rao_Resume_Acme_2026-11-10.docx", "Asha_Rao_Cover_Note_Acme_2026-11-10.docx",
        "Asha_Rao_Resume_Acme_2026-11-12.docx", "Asha_Rao_Resume_Acme_2026-11-12.md",
        "Asha_Rao_Resume_Acme_2026-11-12_2.docx", "Asha_Rao_Cover_Note_Acme_2026-11-12_2.docx",
        "Asha_Rao_Resume_Globex_2026-11-13.docx",
    )
    resume, note = tailored(Config({}, tmp_path), ASHA, "Acme")
    assert resume.name == "Asha_Rao_Resume_Acme_2026-11-12_2.docx"
    assert note.name == "Asha_Rao_Cover_Note_Acme_2026-11-12_2.docx"


def test_a_company_name_is_written_as_tailor_writes_it(tmp_path):
    write(tmp_path / "tailored", "Asha_Rao_Resume_Acme_Payments_Inc_2026-11-12.docx")
    assert tailored(Config({}, tmp_path), ASHA, "Acme Payments, Inc.") == (
        tmp_path / "tailored" / "Asha_Rao_Resume_Acme_Payments_Inc_2026-11-12.docx", None,
    )


def test_a_tenth_run_on_a_day_is_newer_than_the_second(tmp_path):
    write(tmp_path / "tailored", "Asha_Rao_Resume_Acme_2026-11-12_2.docx", "Asha_Rao_Resume_Acme_2026-11-12_10.docx")
    assert tailored(Config({}, tmp_path), ASHA, "Acme")[0].name == "Asha_Rao_Resume_Acme_2026-11-12_10.docx"


def test_nothing_tailored_for_the_company(tmp_path):
    assert tailored(Config({}, tmp_path), ASHA, "Acme") == (None, None)
    write(tmp_path / "tailored", "Asha_Rao_Resume_Acme_Labs_2026-11-12.docx", "Ravi_Rao_Resume_Acme_2026-11-12.docx")
    assert tailored(Config({}, tmp_path), ASHA, "Acme") == (None, None)
