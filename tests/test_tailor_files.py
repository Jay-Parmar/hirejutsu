from docx import Document

from hirejutsu import tailor
from hirejutsu.applicant import Applicant, School
from hirejutsu.bank import Bank, Bullet, Project, Role
from hirejutsu.models import Job
from hirejutsu.resume import read_text

ASHA = Applicant(first_name="Asha", last_name="Rao", email="asha@example.com", address={"city": "Pune"})
BANK = Bank(
    summaries=["Backend engineer who builds payment APIs in Python."],
    skills={"Languages": ["Python", "Go"]},
    work=[Role("Senior Engineer", "Acme Payments", "Pune", "2021-04", "", [
        Bullet("Built payment APIs in Python."), Bullet("Moved reports to PostgreSQL."),
    ])],
    projects=[Project("Streamer", "https://github.com/asha/streamer", [Bullet("Streams events through Kafka.")])],
    education=[School("University of Mumbai", "B.E.")],
)
JOB = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1",
          description="Python, PostgreSQL and Kafka.", id=7)


def write_resume(tmp_path):
    path = tmp_path / "resume.docx"
    blocks = tailor.blocks(tailor.resume_for(JOB, BANK, ASHA, 100))
    tailor.write_docx(blocks, path)
    return path, blocks


def test_the_word_file_has_one_plain_column_with_standard_headings(tmp_path):
    path, _ = write_resume(tmp_path)
    document = Document(str(path))
    assert [(paragraph.style.name, paragraph.text) for paragraph in document.paragraphs] == [
        ("Normal", "Asha Rao"),
        ("Normal", "Pune | asha@example.com"),
        ("Heading 1", "Summary"),
        ("Normal", "Backend engineer who builds payment APIs in Python."),
        ("Heading 1", "Skills"),
        ("Normal", "Languages: Python, Go"),
        ("Heading 1", "Experience"),
        ("Normal", "Senior Engineer | Acme Payments | Pune | Apr 2021 - Present"),
        ("List Bullet", "Built payment APIs in Python."),
        ("List Bullet", "Moved reports to PostgreSQL."),
        ("Heading 1", "Projects"),
        ("Normal", "Streamer | https://github.com/asha/streamer"),
        ("List Bullet", "Streams events through Kafka."),
        ("Heading 1", "Education"),
        ("Normal", "B.E. | University of Mumbai"),
    ]
    assert document.tables == []
    assert len(document.inline_shapes) == 0
    assert "txbx" not in document.element.xml


def test_the_word_file_is_an_a4_page_that_reads_back_the_same(tmp_path):
    path, blocks = write_resume(tmp_path)
    document = Document(str(path))
    section = document.sections[0]
    assert (round(section.page_width.cm, 1), round(section.page_height.cm, 1)) == (21.0, 29.7)
    title = document.paragraphs[7].runs[0]
    assert (title.text, title.bold) == ("Senior Engineer", True)
    assert read_text(path).splitlines() == [block.text for block in blocks]


def test_the_cover_note_names_the_role_and_quotes_the_best_bullets():
    assert tailor.cover_note(tailor.resume_for(JOB, BANK, ASHA, 100), 6.5) == (
        "Dear Hiring Manager,\n"
        "\n"
        "I would like to apply for the Backend Engineer role at Acme. I have 6+ years of experience. "
        "Here is some of the work I have done:\n"
        "\n"
        "- Built payment APIs in Python.\n"
        "- Moved reports to PostgreSQL.\n"
        "- Streams events through Kafka.\n"
        "\n"
        "I would be glad to talk more about the role. Thank you for your time.\n"
        "\n"
        "Best regards,\n"
        "Asha Rao\n"
    )


def test_the_cover_note_quotes_the_bullets_that_fit_best_first():
    bank = Bank(work=[Role("Engineer", bullets=[Bullet("Ran the book club."), Bullet("Wrote Python and Kafka code."),
                                                Bullet("Tuned PostgreSQL."), Bullet("Hosted the hackathon.")])])
    note = tailor.cover_note(tailor.resume_for(JOB, bank, ASHA, 100), None)
    assert "years" not in note
    assert "\n- Wrote Python and Kafka code.\n- Tuned PostgreSQL.\n- Ran the book club.\n" in note


def test_the_cover_note_keeps_to_about_150_words():
    long = "and ran the services that took card payments for many shops " * 4
    bank = Bank(work=[Role("Engineer", bullets=[Bullet(f"Built Python service {n} {long}") for n in range(3)])])
    note = tailor.cover_note(tailor.resume_for(JOB, bank, ASHA, 100), 6)
    assert note.count("\n- ") == 2
    assert len(note.split()) <= 150
