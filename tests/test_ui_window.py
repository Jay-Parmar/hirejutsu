"""Finding a browser for the app window and opening it."""

import pytest

from hirejutsu.ui import window

EDGE = "Microsoft/Edge/Application/msedge.exe"
CHROME = "Google/Chrome/Application/chrome.exe"


@pytest.fixture
def windows(tmp_path, monkeypatch):
    """A Windows PC with nothing installed. Returns the folders programs are installed in, by variable."""
    monkeypatch.setattr(window, "PLATFORM", "win32")
    folders = {name: tmp_path / name for name in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")}
    for name, folder in folders.items():
        monkeypatch.setenv(name, str(folder))
    return folders


def install(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def test_edge_is_found_where_windows_installs_it(windows):
    edge = install(windows["PROGRAMFILES(X86)"] / EDGE)
    assert window.find_browser() == edge


def test_edge_comes_before_chrome(windows):
    install(windows["PROGRAMFILES(X86)"] / CHROME)
    edge = install(windows["PROGRAMFILES"] / EDGE)
    assert window.find_browser() == edge


def test_chrome_is_found_without_edge(windows):
    chrome = install(windows["LOCALAPPDATA"] / CHROME)
    assert window.find_browser() == chrome


def test_no_browser_is_found_when_neither_is_installed(windows, monkeypatch):
    monkeypatch.delenv("PROGRAMFILES(X86)")
    assert window.find_browser() is None


URL = "http://127.0.0.1:8765/?token=abc"


@pytest.fixture
def started(monkeypatch):
    """The browsers started, as the arguments of each."""
    found = []
    monkeypatch.setattr(window.subprocess, "Popen", lambda args, **options: found.append(args) or "the browser")
    return found


@pytest.fixture
def opened(monkeypatch):
    """The links opened in the default browser."""
    found = []
    monkeypatch.setattr(window.webbrowser, "open", found.append)
    return found


def test_the_app_opens_in_a_window_of_its_own_with_a_profile_of_its_own(windows, tmp_path, started, opened):
    edge = install(windows["PROGRAMFILES"] / EDGE)
    profile = tmp_path / "home" / "app-browser"
    assert window.open_window(URL, profile) == "the browser"
    assert started == [[str(edge), f"--app={URL}", f"--user-data-dir={profile}", "--no-first-run",
                        "--no-default-browser-check"]]
    assert opened == []


def test_without_edge_or_chrome_the_app_opens_in_the_default_browser(windows, tmp_path, started, opened):
    assert window.open_window(URL, tmp_path / "app-browser") is None
    assert (started, opened) == ([], [URL])


def test_a_browser_that_does_not_start_leaves_it_to_the_default_browser(windows, tmp_path, monkeypatch, opened):
    def broken(args, **options):
        raise OSError("not a program")

    install(windows["PROGRAMFILES"] / EDGE)
    monkeypatch.setattr(window.subprocess, "Popen", broken)
    assert window.open_window(URL, tmp_path / "app-browser") is None
    assert opened == [URL]


def test_a_browser_is_found_on_a_mac(tmp_path, monkeypatch):
    chrome = install(tmp_path / "Google Chrome")
    monkeypatch.setattr(window, "PLATFORM", "darwin")
    monkeypatch.setattr(window, "MAC", (str(tmp_path / "Microsoft Edge"), str(chrome)))
    assert window.find_browser() == chrome


def test_a_browser_is_found_by_its_command_on_linux(tmp_path, monkeypatch):
    chromium = install(tmp_path / "chromium")
    monkeypatch.setattr(window, "PLATFORM", "linux")
    monkeypatch.setattr(window.shutil, "which", lambda name: str(chromium) if name == "chromium" else None)
    assert window.find_browser() == chromium
