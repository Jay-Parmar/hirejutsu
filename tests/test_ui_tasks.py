"""The app's background tasks: work that takes longer than a request, one task at a time."""

import re
import threading
import time

from hirejutsu.store import Store
from hirejutsu.ui.tasks import Tasks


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


def test_a_task_has_an_app_of_its_own_whose_store_is_closed_after(tmp_path, monkeypatch):
    closed, apps = [], []
    close = Store.close
    monkeypatch.setattr(Store, "close", lambda store: (closed.append(store), close(store)))

    def work(app, task):
        apps.append(app)
        return {"jobs": len(app.store.find_jobs())}

    assert finished(Tasks(tmp_path).start("Run now", work)).result == {"jobs": 0}
    assert apps[0].home == tmp_path and closed == [apps[0].store]
