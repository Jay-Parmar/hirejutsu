"""The files the app wrote, which are the only files it opens, each by a number and never by a path."""

import queue

import pytest

from hirejutsu.ui.api import files as api
from hirejutsu.ui.files import Files
from hirejutsu.ui.routes import NotFound
from uiclient import AppClient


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


@pytest.fixture
def opened(monkeypatch):
    """What the app opened and how, kept instead of opened. Your editor is opened on a thread of its own."""
    found = queue.Queue()
    monkeypatch.setattr(api, "open_file", lambda path: found.put(("file", path)))
    monkeypatch.setattr(api, "open_url", lambda url: found.put(("browser", url)))
    monkeypatch.setattr(api, "edit_file", lambda path: found.put(("editor", path)))
    return found


@pytest.fixture
def client(tmp_path):
    folder = tmp_path / "tailored"
    folder.mkdir()
    with AppClient(tmp_path) as client:
        for name in ("Resume.docx", "Resume.md", "Note.txt", "prep.html"):
            (folder / name).write_text("x", encoding="utf-8")
            client.server.files.add(folder / name)
        yield client


def test_a_file_the_app_wrote_opens_in_its_own_program(client, opened, tmp_path):
    assert client.post("/api/files/1/open") == {}
    assert opened.get(timeout=10) == ("file", tmp_path / "tailored" / "Resume.docx")


def test_text_the_app_wrote_opens_in_your_editor(client, opened, tmp_path):
    client.post("/api/files/2/open")
    assert opened.get(timeout=10) == ("editor", tmp_path / "tailored" / "Resume.md")
    client.post("/api/files/3/open")
    assert opened.get(timeout=10) == ("editor", tmp_path / "tailored" / "Note.txt")


def test_a_page_the_app_wrote_opens_in_your_browser(client, opened, tmp_path):
    client.post("/api/files/4/open")
    assert opened.get(timeout=10) == ("browser", (tmp_path / "tailored" / "prep.html").as_uri())


def test_the_folder_of_a_file_the_app_wrote_opens(client, opened, tmp_path):
    assert client.post("/api/files/3/folder") == {}
    assert opened.get(timeout=10) == ("file", tmp_path / "tailored")


def test_only_files_the_app_wrote_are_opened(client, opened):
    for number, action in ((5, "open"), (0, "folder")):
        response = client.send("POST", f"/api/files/{number}/{action}", {})
        assert (response.status, response.json) == (404, {"error": f"No file {number}"})
    for path in ("/api/files/..%2f..%2fconfig.yaml/open", "/api/files/-1/open", "/api/files/C:%5Cx.exe/open"):
        assert client.send("POST", path, {}).status == 404
    assert opened.empty()


def test_opening_a_file_is_a_change_from_the_app(client, opened):
    assert client.send("GET", "/api/files/1/open").status == 405
    assert client.send("POST", "/api/files/1/open", {}, X_Hirejutsu_Token=None).status == 403
    assert opened.empty()


def test_a_file_no_program_opens_says_so(client, monkeypatch):
    def fail(path):
        raise OSError("No application is associated with the specified file for this operation")

    monkeypatch.setattr(api, "open_file", fail)
    response = client.send("POST", "/api/files/1/open", {})
    assert (response.status, response.json) == (400, {"error": "Cannot open Resume.docx. Open its folder instead."})


def test_a_file_that_is_gone_is_not_opened(client, opened, tmp_path):
    (tmp_path / "tailored" / "Resume.docx").unlink()
    response = client.send("POST", "/api/files/1/open", {})
    assert (response.status, response.json) == (404, {"error": "Resume.docx is not there any more"})
    assert opened.empty()
