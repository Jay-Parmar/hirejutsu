"""Changing a YAML file a line at a time, so its comments, its order and the settings not changed stay as they are."""

import json
import re

import yaml

from .errors import HirejutsuError

# A key at the start of a line, after its indentation: a plain name, or any name in quotes.
KEY = re.compile(r"""( *)(?:([A-Za-z_][\w-]*)|"([^"\\]*)"|'([^']*)') *:(?=\s|$)""")


def update(text: str, changes: dict) -> str:
    """The text with the value at each key path in changes, like ("ranking", "top"), changed on its own lines."""
    lines = text.split("\n")
    for path, value in changes.items():
        lines = put(lines, path, value)
    return "\n".join(lines)


def put(lines: list[str], path: tuple, value) -> list[str]:
    """The lines with the key at path set to value."""
    start, end = 0, len(lines)
    for depth, key in enumerate(path):
        number = find(lines, start, end, key)
        if number is None:
            raise HirejutsuError(f"There is no {'.'.join(path)} to change")
        if depth == len(path) - 1:
            return replaced(lines, number, value)
        start, end = number + 1, value_end(lines, number)


def find(lines: list[str], start: int, end: int, key: str) -> int | None:
    """The line of a key of the mapping in lines start to end. Its keys line up with the first one."""
    indent = None
    for number in range(start, end):
        if not content(lines[number]):
            continue
        spaces = indentation(lines[number])
        indent = spaces if indent is None else indent
        found = KEY.match(lines[number])
        if found and spaces == indent and name(found) == key:
            return number
    return None


def value_end(lines: list[str], number: int) -> int:
    """The line after the value of the key on a line: the lines under it indented more, and the items of a list
    at the key's own indentation. Comments and blank lines after the value are left to what comes next."""
    indent = indentation(lines[number])
    end = number + 1
    for below in range(number + 1, len(lines)):
        if not content(lines[below]):
            continue
        spaces = indentation(lines[below])
        if spaces < indent or (spaces == indent and not item(lines[below])):
            break
        end = below + 1
    return end


def replaced(lines: list[str], number: int, value) -> list[str]:
    """The lines with value in place of the value of the key on a line. The key keeps its comment."""
    found = KEY.match(lines[number])
    written = inline(value)
    line = lines[number][:found.end()] + (f" {written}" if written else "") + comment(lines[number][found.end():])
    return [*lines[:number], line, *lines[value_end(lines, number):]]


def comment(rest: str) -> str:
    """The comment at the end of what follows a key on its line, with the spaces before it, or "" for none.

    A # after a space starts a comment, unless it is in quotes.
    """
    quote, before, index = "", ":", 0
    while index < len(rest):
        char = rest[index]
        if quote == '"' and char == "\\":
            index += 1
        elif quote and char == quote:
            # Two single quotes in single quotes are one quote.
            if quote == "'" and rest[index + 1:index + 2] == "'":
                index += 1
            else:
                quote = ""
        elif not quote and char in "\"'" and before in ":[{,":
            quote = char
        elif not quote and char == "#" and rest[index - 1] in " \t":
            return rest[len(rest[:index].rstrip()):]
        if char not in " \t":
            before = char
        index += 1
    return ""


def name(found: re.Match) -> str:
    """The key a KEY match found, without its quotes."""
    return next(part for part in found.groups()[1:] if part is not None)


def content(line: str) -> bool:
    """True for a line that is neither blank nor a comment."""
    return bool(line.strip()) and not line.lstrip().startswith("#")


def item(line: str) -> bool:
    """True for a line that is an item of a list."""
    stripped = line.strip()
    return stripped == "-" or stripped.startswith("- ")


def indentation(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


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
