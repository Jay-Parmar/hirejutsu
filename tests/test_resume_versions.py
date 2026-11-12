from pathlib import Path

import pytest
import yaml

from hirejutsu.config import Config, template
from hirejutsu.errors import HirejutsuError
from hirejutsu.resume import read_version, resume_paths


def test_your_resume_comes_first_then_its_versions(tmp_path):
    config = Config({"resume": "cv.pdf", "resumes": ["backend.pdf", "~/data.docx"]}, tmp_path)
    assert resume_paths(config) == [tmp_path / "cv.pdf", tmp_path / "backend.pdf", Path("~/data.docx").expanduser()]


def test_without_versions_there_is_only_your_resume(tmp_path):
    assert resume_paths(Config({"resumes": None}, tmp_path)) == [tmp_path / "resume.pdf"]


def test_versions_are_a_list(tmp_path):
    with pytest.raises(HirejutsuError, match=r"must be a list of files, like \[backend.pdf, data.pdf\]"):
        resume_paths(Config({"resumes": "backend.pdf"}, tmp_path))


def test_the_starter_config_lists_no_versions(tmp_path):
    assert yaml.safe_load(template())["resumes"] == []
    assert resume_paths(Config(yaml.safe_load(template()), tmp_path)) == [tmp_path / "resume.pdf"]


def test_a_version_is_read_like_the_resume(tmp_path):
    (tmp_path / "backend.md").write_text("# Backend\nGo and Kubernetes", encoding="utf-8")
    assert read_version(tmp_path / "backend.md") == "# Backend\nGo and Kubernetes"


def test_a_missing_version_points_to_the_setting(tmp_path):
    with pytest.raises(HirejutsuError, match="Resume version not found at .*data.pdf. Fix 'resumes' in the config."):
        read_version(tmp_path / "data.pdf")
