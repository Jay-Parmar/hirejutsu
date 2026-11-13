"""The app's background tasks: work that takes longer than a request, one task at a time."""

import re
import threading
import time

import pytest

from hirejutsu.errors import HirejutsuError
from hirejutsu.store import Store
from hirejutsu.ui.tasks import Busy, Tasks
from uiclient import AppClient


def finished(task):
    """The task, once it has finished."""
    deadline = time.monotonic() + 10
    while task.running:
        assert time.monotonic() < deadline, f"{task.name} did not finish"
        time.sleep(0.01)
    return task


def test_a_task_runs_in_the_background_and_keeps_its_lines_and_result(tmp_path):
    go = threading.Event()

    def work(app, task):
        task.say("Fetching")
        go.wait(10)
        task.say("Picking")
        return {"picks": 3}

    task = Tasks(tmp_path).start("Run now", work)
    view = task.view()
    assert (view["id"], view["name"], view["running"], view["result"], view["error"]) == (1, "Run now", True, None, "")
    go.set()
    view = finished(task).view()
    assert (view["running"], view["lines"], view["result"]) == (False, ["Fetching", "Picking"], {"picks": 3})
    assert re.fullmatch(r"\d\d:\d\d", view["started"]) and re.fullmatch(r"\d\d:\d\d", view["ended"])


def test_a_task_about_a_job_names_it(tmp_path):
    tasks = Tasks(tmp_path)
    assert finished(tasks.start("Run now", lambda app, task: {})).view()["job"] is None
    assert finished(tasks.start("Fill application", lambda app, task: {}, job=7)).view()["job"] == 7


def test_a_task_has_an_app_of_its_own_whose_store_is_closed_after(tmp_path, monkeypatch):
    closed, apps = [], []
    close = Store.close
    monkeypatch.setattr(Store, "close", lambda store: (closed.append(store), close(store)))

    def work(app, task):
        apps.append(app)
        return {"jobs": len(app.store.find_jobs())}

    assert finished(Tasks(tmp_path).start("Run now", work)).result == {"jobs": 0}
    assert apps[0].home == tmp_path and closed == [apps[0].store]


def test_only_one_task_runs_at_a_time(tmp_path):
    go = threading.Event()
    tasks = Tasks(tmp_path)
    first = tasks.start("Run now", lambda app, task: go.wait(10) and {})
    with pytest.raises(Busy) as error:
        tasks.start("Check for new jobs", lambda app, task: {})
    assert (str(error.value), error.value.status) == ("Run now is still running. Wait for it to finish.", 409)
    assert tasks.last is first
    go.set()
    finished(first)
    second = finished(tasks.start("Check for new jobs", lambda app, task: {}))
    assert (tasks.last, second.id, second.name) == (second, 2, "Check for new jobs")


def test_the_app_says_how_the_task_is_doing(tmp_path):
    said, go = threading.Event(), threading.Event()

    def work(app, task):
        task.say("Fetching")
        said.set()
        go.wait(10)
        return {"picks": 1}

    with AppClient(tmp_path) as client:
        assert client.get("/api/task") == {"task": None}
        task = client.server.tasks.start("Run now", work)
        said.wait(10)
        running = client.get("/api/task")["task"]
        assert (running["id"], running["name"], running["running"], running["lines"]) == (1, "Run now", True, ["Fetching"])
        go.set()
        finished(task)
        done = client.get("/api/task")["task"]
        assert (done["running"], done["result"], done["error"]) == (False, {"picks": 1}, "")


def test_a_task_that_fails_says_why(tmp_path):
    def work(app, task):
        task.say("Fetching")
        raise HirejutsuError("Resume not found at resume.txt")

    task = finished(Tasks(tmp_path).start("Run now", work))
    assert (task.lines, task.result, task.error) == (["Fetching"], None, "Resume not found at resume.txt")


def test_a_task_that_crashes_says_so_and_its_trace_goes_to_the_log(tmp_path, caplog):
    def work(app, task):
        raise RuntimeError("secret detail")

    task = finished(Tasks(tmp_path).start("Run now", work))
    assert task.error == "Something went wrong. See the console or log."
    assert "secret detail" in caplog.text
