from pathlib import Path

import pytest
import yaml

from hirejutsu.config import template
from hirejutsu.errors import ConfigError, HirejutsuError
from hirejutsu.yamlfile import comments, inline, update, update_file

CONFIG = """\
# hirejutsu config

# Your resume.
resume: resume.pdf

profile:
  # Roles you want.
  titles: []
  years:
  locations:
    - remote
    - Pune

search:
  max_age_days: 14

ranking:
  top: 10  # picks a day
  max_age_days:
  sources: [greenhouse, lever,
            ashby]
  "quoted key": x
learning:
  enabled: true
"""


def test_interrupted_write_preserves_original(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_bytes(CONFIG.encode())

    def interrupted(self, target):
        assert target == path
        assert yaml.safe_load(self.read_bytes())["ranking"]["top"] == 2
        raise OSError("interrupted")

    monkeypatch.setattr(Path, "replace", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        update_file(path, {("ranking", "top"): 2})
    assert path.read_bytes() == CONFIG.encode()
    assert list(tmp_path.iterdir()) == [path]


def read(text: str):
    return yaml.safe_load(f"key: {text}")["key"]


def test_plain_values_are_written_as_they_are():
    assert inline(None) == ""
    assert (inline(True), inline(False)) == ("true", "false")
    assert (inline(10), inline(0.35)) == ("10", "0.35")
    assert inline("Backend Engineer") == "Backend Engineer"
    assert inline("https://github.com/asha") == "https://github.com/asha"
    assert inline("I'm a backend engineer") == "I'm a backend engineer"
    assert inline("Zurich, Z\u00fcrich") == "Zurich, Z\u00fcrich"


def test_text_that_would_read_as_something_else_is_quoted():
    for text in ("", "yes", "No", "123", "0123", "+91", "2021", "true", "null", "~", "a: b", "x # y", "#x", " x",
                 "x ", "[x]", "{x}", "- x", "@x", "%x", "*x", "&x", "!x", "'x'", '"x"', "a\tb", "line\nbreak"):
        written = inline(text)
        assert written.startswith('"'), text
        assert read(written) == text


def test_characters_yaml_reads_as_line_breaks_are_escaped():
    for text in ("a\N{LINE SEPARATOR}b", "a\x85b", "a\x7fb", "\N{ZERO WIDTH NO-BREAK SPACE}a", "a\N{NO-BREAK SPACE}b"):
        written = inline(text)
        assert written.isascii() and read(written) == text


def test_lists_are_written_on_one_line():
    assert inline(["remote", "Pune"]) == "[remote, Pune]"
    assert inline([]) == "[]"
    assert inline(["Bengaluru, India", "[x]", "yes", "C#"]) == '["Bengaluru, India", "[x]", "yes", C#]'
    assert read(inline(["a, b", "{c}", "d]", "e"])) == ["a, b", "{c}", "d]", "e"]


def test_a_value_changes_on_its_own_line_and_nothing_else_does():
    assert update(CONFIG, {("resume",): "cv.docx"}) == CONFIG.replace("resume: resume.pdf", "resume: cv.docx")
    assert update(CONFIG, {("profile", "years"): 5}) == CONFIG.replace("  years:\n", "  years: 5\n")


def test_a_key_changes_in_its_own_section_only():
    changed = update(CONFIG, {("ranking", "max_age_days"): 30})
    assert changed == CONFIG.replace("  max_age_days:\n", "  max_age_days: 30\n")
    assert "  max_age_days: 14\n" in changed


def test_the_comment_at_the_end_of_the_line_stays():
    assert "  top: 12  # picks a day\n" in update(CONFIG, {("ranking", "top"): 12})
    assert "  top:  # picks a day\n" in update(CONFIG, {("ranking", "top"): None})


def test_a_value_over_several_lines_is_written_on_one():
    changed = update(CONFIG, {("profile", "locations"): ["remote", "Mumbai"], ("ranking", "sources"): ["lever"]})
    expected = CONFIG.replace("  locations:\n    - remote\n    - Pune\n", "  locations: [remote, Mumbai]\n")
    assert changed == expected.replace("  sources: [greenhouse, lever,\n            ashby]\n", "  sources: [lever]\n")


def test_a_list_at_the_indentation_of_its_key_is_replaced_whole():
    text = "locations:\n- remote\n- Pune\nyears: 5\n"
    assert update(text, {("locations",): ["Bengaluru"]}) == "locations: [Bengaluru]\nyears: 5\n"


def test_keys_in_quotes_are_found():
    assert update(CONFIG, {("ranking", "quoted key"): "y"}) == CONFIG.replace('"quoted key": x', '"quoted key": y')


def test_a_hash_in_quotes_is_part_of_the_value():
    text = "pitch: \"We are #1\"  # mine\nname: 'it''s # here' # c\nnote: I'm #1\n"
    changed = update(text, {("pitch",): "Fast", ("name",): "Asha", ("note",): "Hi"})
    assert changed == "pitch: Fast  # mine\nname: Asha # c\nnote: Hi #1\n"


def test_a_missing_key_is_added_at_the_end_of_its_section():
    changed = update(CONFIG, {("ranking", "min_score"): 0.5})
    assert changed == CONFIG.replace('  "quoted key": x\n', '  "quoted key": x\n  min_score: 0.5\n')


def test_an_added_key_lines_up_with_the_others_above_the_comments_of_what_follows():
    text = "ranking:\n    top: 10\n    # min_score: 0.4\n\n# What answers teach\nlearning:\n    enabled: true\n"
    assert update(text, {("ranking", "min_score"): 0.5}) == (
        "ranking:\n    top: 10\n    min_score: 0.5\n    # min_score: 0.4\n\n# What answers teach\nlearning:\n"
        "    enabled: true\n"
    )


def test_a_key_is_added_to_an_empty_section():
    text = "address:\nlinks:\n  github:\n"
    assert update(text, {("address", "city"): "Pune"}) == "address:\n  city: Pune\nlinks:\n  github:\n"


def test_missing_sections_are_added_with_the_key():
    assert update("resume: cv.pdf\n", {("notify", "email", "enabled"): True}) == (
        "resume: cv.pdf\n\nnotify:\n  email:\n    enabled: true\n"
    )
    text = "notify:\n  slack:\n    enabled: false\n"
    assert update(text, {("notify", "email", "to"): ["me@example.com"]}) == (
        "notify:\n  slack:\n    enabled: false\n  email:\n    to: [me@example.com]\n"
    )


def test_a_missing_key_at_the_top_goes_at_the_end_after_a_blank_line():
    assert update(CONFIG, {("resumes",): ["a.pdf"]}) == CONFIG + "\nresumes: [a.pdf]\n"
    assert update("# Nothing yet\n", {("resume",): "cv.pdf"}) == "# Nothing yet\n\nresume: cv.pdf\n"
    assert update("", {("resume",): "cv.pdf"}) == "resume: cv.pdf\n"


def test_nothing_changes_without_changes():
    assert update(CONFIG, {}) == CONFIG


def test_a_change_that_would_not_read_back_as_meant_is_refused():
    with pytest.raises(HirejutsuError, match=r"^Can't change top in config.yaml here. Open config.yaml to change it.$"):
        update("top: 1\ntop: 2\n", {("top",): 3}, "config.yaml")


def test_a_setting_under_a_value_is_refused():
    with pytest.raises(HirejutsuError, match=r"^Can't change notify.email.enabled in config.yaml: notify.email holds "
                                             r"a value, not settings$"):
        update("notify:\n  email: true\n", {("notify", "email", "enabled"): True}, "config.yaml")


def test_a_text_that_does_not_read_as_settings_is_refused():
    with pytest.raises(ConfigError, match="^Cannot read config.yaml: "):
        update("ranking: [top\n", {("ranking", "top"): 3}, "config.yaml")
    with pytest.raises(ConfigError, match="^config.yaml must contain a mapping at the top level$"):
        update("- top\n", {("top",): 3}, "config.yaml")


def test_a_mapping_on_one_line_is_written_again_with_the_change():
    text = "links: {github: https://github.com/asha}  # mine\nanswers: {}\n"
    changes = {("links", "linkedin"): "https://www.linkedin.com/in/asha", ("answers", "notice_period"): "30 days"}
    assert update(text, changes) == (
        "links: {github: https://github.com/asha, linkedin: https://www.linkedin.com/in/asha}  # mine\n"
        "answers: {notice_period: 30 days}\n"
    )


def test_a_mapping_on_one_line_keeps_every_change():
    changes = {("links", "github"): None, ("links", "portfolio"): "https://asha.dev"}
    assert update("links: {github: x}\n", changes) == "links: {github:, portfolio: https://asha.dev}\n"
    changes = {("notify", "email", "enabled"): True}
    assert update("notify: {email: {enabled: false}}\n", changes) == "notify: {email: {enabled: true}}\n"


def test_a_list_of_mappings_is_written_under_its_key():
    text = "work:  # newest first\n  - {title: Developer, company: Globex}\neducation: []\n"
    jobs = [{"title": "Backend Engineer", "company": "Acme", "end": None}, {"title": "Developer", "company": "Globex"}]
    assert update(text, {("work",): jobs}) == (
        "work:  # newest first\n  - title: Backend Engineer\n    company: Acme\n    end:\n  - title: Developer\n"
        "    company: Globex\neducation: []\n"
    )
    assert update(text, {("work",): []}) == "work: []  # newest first\neducation: []\n"


def test_a_missing_list_of_mappings_is_added_under_its_key():
    changed = update("first_name: Asha\n", {("education",): [{"school": "Pune University", "end": 2018}]})
    assert changed == "first_name: Asha\n\neducation:\n  - school: Pune University\n    end: 2018\n"


def test_a_file_keeps_its_line_endings_and_byte_order_mark(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_bytes(b"\xef\xbb\xbf# config\r\nranking:\r\n  top: 10\r\n")
    assert update_file(path, {("ranking", "top"): 12, ("ranking", "per_company"): 3})
    assert path.read_bytes() == b"\xef\xbb\xbf# config\r\nranking:\r\n  top: 12\r\n  per_company: 3\r\n"
    path.write_bytes(b"ranking:\n  top: 10\n")
    assert update_file(path, {("ranking", "top"): 12})
    assert path.read_bytes() == b"ranking:\n  top: 12\n"


def test_a_file_with_nothing_to_change_is_left_alone(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_bytes(b"ranking:\n  top: 10\n")
    path.chmod(0o444)
    try:
        assert not update_file(path, {("ranking", "top"): 10})
    finally:
        path.chmod(0o644)
    assert path.read_bytes() == b"ranking:\n  top: 10\n"


def test_a_file_that_can_not_be_changed_is_left_alone(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_bytes(b"top: 1\ntop: 2\n")
    with pytest.raises(HirejutsuError, match="Can't change top in config.yaml here"):
        update_file(path, {("top",): 3})
    assert path.read_bytes() == b"top: 1\ntop: 2\n"


def test_the_comment_above_a_key_is_found_by_its_path():
    found = comments(CONFIG)
    assert found["resume"] == "Your resume."
    assert found["profile.titles"] == "Roles you want."
    # A comment after a blank line, or at the end of the line, is not about the key.
    assert "profile" not in found and "ranking.top" not in found


def test_a_comment_over_several_lines_is_one_text():
    text = "ranking:\n  # Skip jobs older than this,\n  # counting from the post date.\n  max_age_days:\n  top: 10\n"
    assert comments(text) == {"ranking.max_age_days": "Skip jobs older than this, counting from the post date."}


def test_the_starter_config_says_what_its_settings_do():
    found = comments(template())
    assert found["ranking.top"] == "How many jobs to pick each day."
    assert found["notify.email.security"] == "starttls with port 587, ssl with port 465, or none."
    assert found["alerts.max_per_run"] == "Most alerts from one watch, best first."
