"""Changing a YAML file a line at a time, so its comments, its order and the settings not changed stay as they are."""

import json

import yaml


def inline(value, flow: bool = False) -> str:
    """A value as YAML on one line: a list as [a, b], text as it is when it reads back the same, else in quotes.

    flow is for a value inside a list, where commas and brackets mean more.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(inline(item, flow=True) for item in value) + "]"
    text = str(value)
    if text and text.isprintable() and reads_back(text, flow):
        return text
    return quoted(text)


def reads_back(text: str, flow: bool) -> bool:
    """True when text written without quotes is read as the same text, not as a number, a list or a comment."""
    sample = f"[{text}]" if flow else text
    try:
        return yaml.safe_load(f"key: {sample}") == {"key": [text] if flow else text}
    except yaml.YAMLError:
        return False


def quoted(text: str) -> str:
    """Text in double quotes. What can't be printed is escaped too, as YAML reads some of it as a line break."""
    return "".join(char if char.isprintable() else escape(char) for char in json.dumps(text, ensure_ascii=False))


def escape(char: str) -> str:
    code = ord(char)
    return f"\\u{code:04x}" if code <= 0xFFFF else f"\\U{code:08x}"
