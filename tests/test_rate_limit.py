import json
import threading
from datetime import datetime, timedelta, timezone

import pytest
import requests
import yaml

from hirejutsu.app import App
from hirejutsu.config import template
from hirejutsu.errors import HirejutsuError
from hirejutsu.http import DEFAULTS, PAUSES_NAME, Client, Pauses, SitePaused, Throttle, asked_wait, site_of


class Clock:
    """A clock that only moves when something sleeps."""

    def __init__(self):
        self.now = 100.0
        self.slept = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(seconds, 3))
        self.now += seconds


class Site(requests.adapters.BaseAdapter):
    """A site that answers each request with the next of the given (status, headers) pairs, then with 200."""

    def __init__(self, *answers):
        super().__init__()
        self.answers = list(answers)
        self.sent = []

    def send(self, request, **kwargs):
        self.sent.append(request.url)
        status, headers = self.answers.pop(0) if self.answers else (200, {})
        response = requests.Response()
        response.status_code = status
        response.headers.update(headers)
        response._content = b"{}"
        response.url = request.url
        response.request = request
        return response

    def close(self):
        pass


def refused(wait=None):
    """A "too many requests" answer, with the wait the site asks for when it names one."""
    return 429, ({"Retry-After": str(wait)} if wait is not None else {})


def quiet_client(site, clock, **kwargs):
    """A client talking to the site, with no pace of its own and a clock that only counts its waits."""
    client = Client(per_second=0, **kwargs)
    client.sleep = clock.sleep
    client.session.mount("https://", site)
    return client


def test_the_first_request_to_a_site_goes_out_at_once():
    clock = Clock()
    Throttle(2, clock.time, clock.sleep).wait("example.com")
    assert clock.slept == []


def test_requests_to_one_site_are_spaced_out():
    clock = Clock()
    throttle = Throttle(2, clock.time, clock.sleep)
    for _ in range(3):
        throttle.wait("example.com")
    assert clock.slept == [0.5, 0.5]


def test_each_site_has_its_own_pace():
    clock = Clock()
    throttle = Throttle(2, clock.time, clock.sleep)
    throttle.wait("jobs.example")
    throttle.wait("boards.example")
    assert clock.slept == []


def test_a_site_left_alone_for_a_while_is_asked_at_once():
    clock = Clock()
    throttle = Throttle(2, clock.time, clock.sleep)
    throttle.wait("example.com")
    clock.now += 5
    throttle.wait("example.com")
    assert clock.slept == []


def test_no_limit_means_no_waiting():
    clock = Clock()
    throttle = Throttle(0, clock.time, clock.sleep)
    for _ in range(3):
        throttle.wait("example.com")
    assert clock.slept == []


def test_threads_asking_one_site_each_get_a_turn_of_their_own():
    waits = []
    throttle = Throttle(2, lambda: 100.0, waits.append)
    threads = [threading.Thread(target=throttle.wait, args=("example.com",)) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(waits) == [0.5, 1.0, 1.5]


def test_a_client_asks_one_site_at_most_twice_a_second():
    assert Client().throttle.gap == 0.5


def test_per_second_in_the_settings_sets_the_pace():
    assert Client.from_settings({**DEFAULTS, "per_second": 4}).throttle.gap == 0.25
    assert Client.from_settings({**DEFAULTS, "per_second": 0}).throttle.gap == 0


def test_the_starter_config_shows_the_pace():
    assert yaml.safe_load(template())["http"] == {"per_second": DEFAULTS["per_second"]}


@pytest.mark.parametrize("url, site", [
    ("https://boards-api.greenhouse.io/v1/boards/acme/jobs", "greenhouse.io"),
    ("https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/jobs", "myworkdayjobs.com"),
    ("https://careers.acme.co.uk/jobs", "acme.co.uk"),
    ("http://127.0.0.1:8765/api", "127.0.0.1"),
    ("http://localhost:11434/v1", "localhost"),
])
def test_a_site_goes_by_the_name_it_is_registered_under(url, site):
    assert site_of(url) == site


def test_the_boards_on_one_service_share_its_pace():
    clock = Clock()
    client = Client()
    client.throttle = Throttle(2, clock.time, clock.sleep)
    client.session.mount("https://", Site())
    client.get_json("https://acme.wd5.myworkdayjobs.com/jobs")
    client.get_json("https://globex.wd1.myworkdayjobs.com/jobs")
    assert clock.slept == [0.5]


def test_an_empty_per_second_means_no_limit():
    assert Client.from_settings({**DEFAULTS, "per_second": None}).throttle.gap == 0


def test_a_per_second_that_is_not_a_number_is_refused():
    with pytest.raises(HirejutsuError, match="http.per_second must be a number like 2, not 'fast'"):
        Client.from_settings({**DEFAULTS, "per_second": "fast"})


def test_each_request_waits_its_turn_for_its_site():
    clock = Clock()
    client = Client()
    client.throttle = Throttle(2, clock.time, clock.sleep)
    client.session.mount("https://", Site())
    client.get_json("https://Example.com/jobs")
    client.get_json("https://example.com/jobs?page=2")
    client.get_json("https://other.example/jobs")
    assert clock.slept == [0.5]


def test_a_refused_request_is_tried_again_after_the_wait_the_site_asks():
    clock, site = Clock(), Site(refused(3))
    assert quiet_client(site, clock).get_json("https://example.com/jobs") == {}
    assert clock.slept == [3]
    assert len(site.sent) == 2


def test_a_refused_request_waits_two_seconds_when_the_site_names_no_wait():
    clock, site = Clock(), Site(refused())
    quiet_client(site, clock).get_json("https://example.com/jobs")
    assert clock.slept == [2]


def test_a_site_that_keeps_refusing_is_left_alone():
    clock, site = Clock(), Site(refused(1), refused(1), refused(1))
    client = quiet_client(site, clock)
    with pytest.raises(SitePaused, match="example.com asked hirejutsu to slow down"):
        client.get_json("https://example.com/jobs")
    assert clock.slept == [1, 1]
    with pytest.raises(SitePaused):
        client.get_json("https://example.com/other")
    assert len(site.sent) == 3


def test_a_site_asking_for_a_wait_of_hours_is_left_alone_at_once():
    clock, site = Clock(), Site(refused(82600))
    client = quiet_client(site, clock)
    with pytest.raises(SitePaused):
        client.get_json("https://example.com/jobs")
    with pytest.raises(SitePaused):
        client.get_json("https://example.com/jobs")
    assert clock.slept == []
    assert len(site.sent) == 1


def test_only_the_board_that_refused_is_left_alone():
    clock, site = Clock(), Site(refused(82600))
    client = quiet_client(site, clock)
    with pytest.raises(SitePaused, match="acme.wd5.myworkdayjobs.com asked hirejutsu to slow down"):
        client.get_json("https://acme.wd5.myworkdayjobs.com/jobs")
    assert client.get_json("https://globex.wd1.myworkdayjobs.com/jobs") == {}


def test_other_sites_are_still_asked_while_one_is_left_alone():
    clock, site = Clock(), Site(refused(82600))
    client = quiet_client(site, clock)
    with pytest.raises(SitePaused):
        client.get_json("https://example.com/jobs")
    assert client.get_json("https://other.example/jobs") == {}


def test_each_new_try_waits_its_turn_too():
    clock, site = Clock(), Site(refused(0))
    client = quiet_client(site, clock)
    client.throttle = Throttle(2, clock.time, clock.sleep)
    client.get_json("https://example.com/jobs")
    assert clock.slept == [0, 0.5]


def answer(**headers):
    response = requests.Response()
    response.headers.update(headers)
    return response


def test_the_wait_a_site_asks_for_is_read_in_seconds_or_as_a_date():
    now = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)
    assert asked_wait(answer(**{"Retry-After": "120"}), now) == 120
    assert asked_wait(answer(**{"Retry-After": "Fri, 13 Nov 2026 12:00:30 GMT"}), now) == 30
    assert asked_wait(answer(**{"Retry-After": "Fri, 13 Nov 2026 11:00:00 GMT"}), now) == 0


def test_no_wait_is_read_from_a_missing_or_broken_header():
    assert asked_wait(answer()) is None
    assert asked_wait(answer(**{"Retry-After": "soon"})) is None


NOON = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)


def test_a_pause_lasts_as_long_as_the_site_asks_and_a_quarter_of_an_hour_at_least():
    pauses = Pauses(now=lambda: NOON)
    assert pauses.add("a.example", None) == NOON + timedelta(minutes=15)
    assert pauses.add("b.example", 5) == NOON + timedelta(minutes=15)
    assert pauses.add("c.example", 82600) == NOON + timedelta(seconds=82600)


def test_no_pause_lasts_longer_than_two_days():
    assert Pauses(now=lambda: NOON).add("example.com", 10 ** 9) == NOON + timedelta(days=2)


def test_a_site_is_asked_again_once_its_pause_is_over():
    moment = [NOON]
    pauses = Pauses(now=lambda: moment[0])
    pauses.add("example.com", None)
    with pytest.raises(SitePaused):
        pauses.check("example.com")
    moment[0] += timedelta(minutes=16)
    pauses.check("example.com")


def saved(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_pause_is_remembered_by_the_next_run(tmp_path):
    path = tmp_path / PAUSES_NAME
    Pauses(path, now=lambda: NOON).add("example.com", 82600)
    later = Pauses(path, now=lambda: NOON + timedelta(hours=3))
    with pytest.raises(SitePaused):
        later.check("example.com")
    assert later.current() == {"example.com": NOON + timedelta(seconds=82600)}


def test_a_pause_that_is_over_is_dropped_from_the_file(tmp_path):
    path = tmp_path / PAUSES_NAME
    Pauses(path, now=lambda: NOON).add("example.com", None)
    later = Pauses(path, now=lambda: NOON + timedelta(hours=1))
    later.check("example.com")
    later.add("other.example", None)
    assert list(saved(path)) == ["other.example"]


def test_pauses_saved_by_another_run_are_kept(tmp_path):
    path = tmp_path / PAUSES_NAME
    one, other = Pauses(path, now=lambda: NOON), Pauses(path, now=lambda: NOON)
    one.add("jobs.example", None)
    other.add("boards.example", None)
    assert sorted(saved(path)) == ["boards.example", "jobs.example"]


def test_a_broken_pauses_file_is_read_as_empty(tmp_path):
    path = tmp_path / PAUSES_NAME
    path.write_text("{not json", encoding="utf-8")
    pauses = Pauses(path, now=lambda: NOON)
    pauses.check("example.com")
    assert pauses.current() == {}


def test_a_client_without_a_data_folder_keeps_its_pauses_to_itself():
    assert Client().pauses.path is None


def test_the_app_keeps_its_pauses_in_the_data_folder(tmp_path):
    assert Client.from_settings(DEFAULTS, tmp_path).pauses.path == tmp_path / PAUSES_NAME
    assert App(tmp_path).client.pauses.path == tmp_path / PAUSES_NAME
