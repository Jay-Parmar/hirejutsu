"""The files the app wrote, which are the only files it opens, each by a number and never by a path."""

import pytest

from hirejutsu.ui.files import Files
from hirejutsu.ui.routes import NotFound


def test_each_file_the_app_wrote_gets_a_number(tmp_path):
    files = Files()
    for name in ("resume.docx", "note.txt"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert files.add(tmp_path / "resume.docx") == 1
    assert files.add(tmp_path / "note.txt") == 2
    assert files.get(1) == tmp_path / "resume.docx"
    assert files.get(2) == tmp_path / "note.txt"


def test_a_file_written_again_keeps_its_number(tmp_path):
    files = Files()
    (tmp_path / "prep.html").write_text("x", encoding="utf-8")
    assert files.add(tmp_path / "prep.html") == files.add(tmp_path / "prep.html") == 1


def test_a_number_the_app_never_gave_is_no_file(tmp_path):
    files = Files()
    (tmp_path / "resume.docx").write_text("x", encoding="utf-8")
    files.add(tmp_path / "resume.docx")
    for number in (0, 2, -1):
        with pytest.raises(NotFound, match=f"^No file {number}$"):
            files.get(number)


def test_a_file_that_is_gone_says_so(tmp_path):
    files = Files()
    files.add(tmp_path / "resume.docx")
    with pytest.raises(NotFound, match="^resume.docx is not there any more$"):
        files.get(1)
