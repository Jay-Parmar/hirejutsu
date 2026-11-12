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
