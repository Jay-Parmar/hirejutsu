import pytest

from hirejutsu.ui.routes import NotAllowed, NotFound, Routes


def jobs(request):
    return "jobs"


def job(request):
    return "job"


@pytest.fixture
def routes():
    routes = Routes()
    routes.route("GET", "/api/jobs")(jobs)
    routes.route("GET", "/api/jobs/<int:id>")(job)
    routes.route("POST", "/api/jobs/<int:id>/notes")(job)
    routes.route("GET", "/api/companies/<key>")(job)
    return routes


def test_a_path_finds_its_handler(routes):
    assert routes.find("GET", "/api/jobs") == (jobs, {})


def test_values_in_a_path_reach_the_handler_with_numbers_as_ints(routes):
    assert routes.find("GET", "/api/jobs/42") == (job, {"id": 42})
    assert routes.find("POST", "/api/jobs/7/notes") == (job, {"id": 7})
    assert routes.find("GET", "/api/companies/lever:acme") == (job, {"key": "lever:acme"})


def test_a_number_is_only_digits_and_not_too_many(routes):
    for path in ("/api/jobs/abc", "/api/jobs/-1", "/api/jobs/4.2", "/api/jobs/\N{ARABIC-INDIC DIGIT THREE}",
                 "/api/jobs/" + "9" * 19):
        with pytest.raises(NotFound):
            routes.find("GET", path)


def test_a_value_is_one_part_of_the_path(routes):
    with pytest.raises(NotFound):
        routes.find("GET", "/api/companies/lever/acme")


def test_an_unknown_path_is_not_found(routes):
    with pytest.raises(NotFound) as error:
        routes.find("GET", "/api/nothing")
    assert error.value.status == 404


def test_a_known_path_with_another_method_is_not_allowed(routes):
    with pytest.raises(NotAllowed) as error:
        routes.find("POST", "/api/jobs/42")
    assert error.value.status == 405


def test_dots_in_a_path_are_plain_dots():
    routes = Routes()
    routes.route("GET", "/api/v1.0")(jobs)
    with pytest.raises(NotFound):
        routes.find("GET", "/api/v1x0")
