"""Opening files with your own programs."""

from hirejutsu import desktop


def test_a_file_opens_in_the_program_windows_opens_its_kind_with(monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setattr(desktop.os, "startfile", opened.append, raising=False)
    desktop.open_file(tmp_path / "Resume.docx")
    assert opened == [tmp_path / "Resume.docx"]


def test_on_a_mac_or_linux_a_file_opens_with_open_or_xdg_open(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(desktop.subprocess, "Popen", calls.append)
    for platform in ("darwin", "linux"):
        monkeypatch.setattr(desktop.sys, "platform", platform)
        desktop.open_file(tmp_path)
    assert calls == [["open", str(tmp_path)], ["xdg-open", str(tmp_path)]]
