import threading

import requests

from hirejutsu.http import DEFAULTS, Client, Throttle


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


def test_each_request_waits_its_turn_for_its_site():
    clock = Clock()
    client = Client()
    client.throttle = Throttle(2, clock.time, clock.sleep)
    client.session.mount("https://", Site())
    client.get_json("https://Example.com/jobs")
    client.get_json("https://example.com/jobs?page=2")
    client.get_json("https://other.example/jobs")
    assert clock.slept == [0.5]
