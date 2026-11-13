import yaml

from hirejutsu.yamlfile import inline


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
