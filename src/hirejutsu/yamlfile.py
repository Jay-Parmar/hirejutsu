"""Changing a YAML file a line at a time, so its comments, its order and the settings not changed stay as they are."""

import json
import os
import re
import tempfile
import threading
from pathlib import Path

import yaml

from .errors import ConfigError, HirejutsuError

# A key at the start of a line, after its indentation: a plain name, or any name in quotes.
KEY = re.compile(r"""( *)(?:([A-Za-z_][\w-]*)|"([^"\\]*)"|'([^']*)') *:(?=\s|$)""")
# What value_at gives for a key path that leads nowhere.
MISSING = object()
# One change to a file at a time, as each request to the app runs in a thread of its own.
LOCK = threading.Lock()


def comments(text: str) -> dict[str, str]:
    """The comment just above each key, by the key's path with dots, like {"ranking.top": "How many jobs to pick
    each day."}. A comment over several lines is joined into one text."""
    found, path, above = {}, [], []
    for line in text.split("\n"):
        if line.strip().startswith("#"):
            above.append(line.strip().lstrip("#").strip())
            continue
        key = KEY.match(line)
        if key:
            indent = len(key.group(1))
            path = [(spaces, part) for spaces, part in path if spaces < indent] + [(indent, key_name(key))]
            if above:
                found[".".join(part for _, part in path)] = " ".join(above)
        above = []
    return found


def update_file(path: Path, changes: dict) -> bool:
    """Make the changes to a YAML file, keeping its comments, its order and its line endings.

    Gives False when there was nothing to change, and the file is then not written.
    """
    with LOCK:
        text = path.read_bytes().decode("utf-8")
        mark = "\N{BYTE ORDER MARK}" if text.startswith("\N{BYTE ORDER MARK}") else ""
        newline = "\r\n" if "\r\n" in text else "\n"
        old = text[len(mark):].replace("\r\n", "\n")
        new = update(old, changes, path.name)
        if new == old:
            return False
        replace_file(path, (mark + new.replace("\n", newline)).encode("utf-8"))
        return True


def replace_file(path: Path, contents: bytes) -> None:
    """Publish a complete file in one rename."""
    target = path.resolve()
    pending = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    temporary = Path(pending.name)
    try:
        with pending:
            pending.write(contents)
            pending.flush()
            os.fsync(pending.fileno())
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def update(text: str, changes: dict, name: str = "the file") -> str:
    """The text with the value at each key path in changes, like ("ranking", "top"), changed on its own lines.

    A key that is missing is added at the end of its section, and a missing section at the end of the text. The
    new text has to read as the old one with the changes made, or nothing changes. name is the file, for errors.
    """
    data = load(text, name)
    lines = text.split("\n")
    # A text that ends with a line break keeps ending with one when a key is added at the end.
    ended = lines[-1] == ""
    if ended:
        lines.pop()
    for path, value in changes.items():
        set_value(data, path, value, name)
        lines = put(lines, path, value, data)
    new = "\n".join(lines) + ("\n" if ended else "")
    check(new, data, changes, name)
    return new


def load(text: str, name: str) -> dict:
    """What a YAML text holds, which has to be a mapping."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"Cannot read {name}: {exc}") from exc
    if data is not None and not isinstance(data, dict):
        raise ConfigError(f"{name} must contain a mapping at the top level")
    return data or {}


def set_value(data: dict, path: tuple, value, name: str) -> None:
    """Set the value at a key path of what a YAML text holds, adding the mappings on the way that are missing."""
    for depth, key in enumerate(path[:-1]):
        if data.get(key) is None:
            data[key] = {}
        data = data[key]
        if not isinstance(data, dict):
            raise HirejutsuError(f"Can't change {'.'.join(path)} in {name}: {'.'.join(path[:depth + 1])} "
                                 "holds a value, not settings")
    data[path[-1]] = value


def value_at(data, path: tuple):
    """The value at a key path, or MISSING."""
    for key in path:
        if not isinstance(data, dict) or key not in data:
            return MISSING
        data = data[key]
    return data


def check(text: str, expected: dict, changes: dict, name: str) -> None:
    """Refuse a text that would not read as expected, which happens to a key this module can't find in a file
    written in some other way, like the same key twice."""
    try:
        found = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        found = None
    if found == expected:
        return
    wrong = next((path for path, value in changes.items() if value_at(found, path) != value), next(iter(changes)))
    raise HirejutsuError(f"Can't change {'.'.join(wrong)} in {name} here. Open {name} to change it.")


def put(lines: list[str], path: tuple, value, data: dict) -> list[str]:
    """The lines with the key at path set to value. data is what the lines will hold, with the change made."""
    start, end, indent = 0, len(lines), 0
    for depth, key in enumerate(path):
        number = find(lines, start, end, key)
        if number is None:
            found, at = keys_in(lines, start, end)
            return added(lines, at, indent if found is None else found, path[depth:], value, apart=depth == 0)
        if depth == len(path) - 1:
            return replaced(lines, number, value)
        if on_line(lines[number]):
            # A mapping written on one line, like links: {github: ...}, is written again with the change in it.
            return replaced(lines, number, value_at(data, path[:depth + 1]))
        start, end, indent = number + 1, value_end(lines, number), indentation(lines[number]) + 2


def find(lines: list[str], start: int, end: int, key: str) -> int | None:
    """The line of a key of the mapping in lines start to end. Its keys line up with the first one."""
    indent = None
    for number in range(start, end):
        if not content(lines[number]):
            continue
        spaces = indentation(lines[number])
        indent = spaces if indent is None else indent
        found = KEY.match(lines[number])
        if found and spaces == indent and key_name(found) == key:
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


def keys_in(lines: list[str], start: int, end: int) -> tuple[int | None, int]:
    """The indentation of the keys in lines start to end and the line after the last that is not blank or a
    comment. Without any, None and end."""
    numbers = [number for number in range(start, end) if content(lines[number])]
    if not numbers:
        return None, end
    return indentation(lines[numbers[0]]), numbers[-1] + 1


def added(lines: list[str], at: int, indent: int, keys: tuple, value, apart: bool) -> list[str]:
    """The lines with keys added at a line, each in the one before, and value under the last.

    apart puts a blank line before them, as between the sections of a config.
    """
    new = [" " * (indent + 2 * step) + f"{inline(key)}:" for step, key in enumerate(keys[:-1])]
    new += written(" " * (indent + 2 * (len(keys) - 1)) + f"{inline(keys[-1])}:", value)
    if apart and at and lines[at - 1].strip():
        new.insert(0, "")
    return [*lines[:at], *new, *lines[at:]]


def replaced(lines: list[str], number: int, value) -> list[str]:
    """The lines with value in place of the value of the key on a line. The key keeps its comment."""
    found = KEY.match(lines[number])
    new = written(lines[number][:found.end()], value, comment(lines[number][found.end():]))
    return [*lines[:number], *new, *lines[value_end(lines, number):]]


def written(head: str, value, note: str = "") -> list[str]:
    """The lines of a key with its value, head being the key with its indentation and colon, and note a comment.

    A list of mappings, like the jobs in applicant.yaml, goes under the key with each mapping over lines of its
    own. Anything else goes after the key.
    """
    if isinstance(value, list) and value and all(isinstance(entry, dict) for entry in value):
        indent = " " * (indentation(head) + 2)
        lines = [head + note]
        for entry in value:
            pairs = [f"{inline(key)}: {inline(part)}".rstrip() for key, part in entry.items()] or ["{}"]
            lines += [f"{indent}- {pairs[0]}", *(f"{indent}  {pair}" for pair in pairs[1:])]
        return lines
    text = inline(value)
    return [head + (f" {text}" if text else "") + note]


def on_line(line: str) -> bool:
    """True when the value of the key on a line is on that line too."""
    rest = line[KEY.match(line).end():]
    return bool(rest[:len(rest) - len(comment(rest))].strip())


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


def key_name(found: re.Match) -> str:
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
    """A value as YAML on one line: a list as [a, b], a mapping as {a: b}, text as it is when it reads back the
    same, else in quotes.

    flow is for a value inside a list or a mapping on one line, where commas and brackets mean more.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(inline(part, flow=True) for part in value) + "]"
    if isinstance(value, dict):
        pairs = (f"{inline(key, flow=True)}: {inline(part, flow=True)}".rstrip() for key, part in value.items())
        return "{" + ", ".join(pairs) + "}"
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
