from pathlib import Path

from hirejutsu.config import Config
from hirejutsu.resume import resume_paths


def test_your_resume_comes_first_then_its_versions(tmp_path):
    config = Config({"resume": "cv.pdf", "resumes": ["backend.pdf", "~/data.docx"]}, tmp_path)
    assert resume_paths(config) == [tmp_path / "cv.pdf", tmp_path / "backend.pdf", Path("~/data.docx").expanduser()]


def test_without_versions_there_is_only_your_resume(tmp_path):
    assert resume_paths(Config({"resumes": None}, tmp_path)) == [tmp_path / "resume.pdf"]
