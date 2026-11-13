"""What the Companies screen gets: the career pages hirejutsu reads, and adding, checking and starring them."""

import pytest

from hirejutsu.companies import read_starred
from uiclient import AppClient


@pytest.fixture
def client(tmp_path):
    with AppClient(tmp_path) as client:
        yield client


def own_companies_only(home, text):
    (home / "config.yaml").write_text("companies:\n  builtin: false\n", encoding="utf-8")
    (home / "companies.yaml").write_text(text, encoding="utf-8")


def test_companies_lists_the_built_in_ones_by_name(client):
    data = client.get("/api/companies")
    names = [company["name"] for company in data["companies"]]
    assert len(names) == 629 and names == sorted(names, key=str.lower)
    assert next(company for company in data["companies"] if company["name"] == "Stripe") == {
        "key": "greenhouse:stripe", "name": "Stripe", "ats": "greenhouse", "board": "stripe",
        "page": "https://job-boards.greenhouse.io/stripe", "own": False, "starred": False,
    }
    assert data["atses"][:3] == [["greenhouse", "Greenhouse"], ["lever", "Lever"], ["ashby", "Ashby"]]
    assert ["zohorecruit", "Zoho Recruit"] in data["atses"] and ["breezy", "Breezy HR"] in data["atses"]
    assert data["starred"] == []


def test_your_own_companies_are_marked_as_yours(client, tmp_path):
    (tmp_path / "companies.yaml").write_text("lever:\n  zoox: Zoox\n", encoding="utf-8")
    rows = {company["key"]: company for company in client.get("/api/companies")["companies"]}
    assert len(rows) == 630
    assert rows["lever:zoox"] == {"key": "lever:zoox", "name": "Zoox", "ats": "lever", "board": "zoox",
                                  "page": "https://jobs.lever.co/zoox", "own": True, "starred": False}
    assert rows["greenhouse:stripe"]["own"] is False


def test_only_your_own_companies_when_the_built_in_ones_are_off(client, tmp_path):
    own_companies_only(tmp_path, "workday:\n  - name: Acme\n    url: https://acme.wd3.myworkdayjobs.com/External\n")
    assert client.get("/api/companies")["companies"] == [{
        "key": "workday:acme.wd3/external", "name": "Acme", "ats": "workday", "board": "acme.wd3/External",
        "page": "https://acme.wd3.myworkdayjobs.com/External", "own": True, "starred": False,
    }]


def test_a_removed_company_is_not_listed(client, tmp_path):
    (tmp_path / "companies.yaml").write_text("removed:\n  - greenhouse:stripe\n", encoding="utf-8")
    keys = [company["key"] for company in client.get("/api/companies")["companies"]]
    assert len(keys) == 628 and "greenhouse:stripe" not in keys


def test_starred_companies_are_marked_whatever_their_spelling(client, tmp_path):
    (tmp_path / "companies.yaml").write_text("starred:\n  - Stripe, Inc.\n  - Goldman Sachs\n", encoding="utf-8")
    data = client.get("/api/companies")
    assert data["starred"] == ["Stripe, Inc.", "Goldman Sachs"]
    assert [company["key"] for company in data["companies"] if company["starred"]] == ["greenhouse:stripe"]


def test_a_companies_file_that_cannot_be_read_says_why(client, tmp_path):
    (tmp_path / "companies.yaml").write_text("- not a mapping\n", encoding="utf-8")
    response = client.send("GET", "/api/companies")
    assert response.status == 400
    assert response.json["error"].endswith("companies.yaml must contain a mapping at the top level")


def test_star_a_company_by_its_name(client, tmp_path):
    data = client.post("/api/companies/star", {"name": "Stripe, Inc."})
    assert data == {"message": "Stripe, Inc. is starred.", "starred": ["Stripe, Inc."], "keys": ["greenhouse:stripe"]}
    assert read_starred(tmp_path) == ["Stripe, Inc."]
    assert client.post("/api/companies/star", {"name": " stripe "})["message"] == "stripe is starred already."
    assert client.get("/api/companies")["starred"] == ["Stripe, Inc."]


def test_any_company_name_can_be_starred(client):
    data = client.post("/api/companies/star", {"name": "Goldman Sachs"})
    assert (data["starred"], data["keys"]) == (["Goldman Sachs"], [])


def test_unstar_a_company_by_another_spelling(client, tmp_path):
    client.post("/api/companies/star", {"name": "Stripe"})
    client.post("/api/companies/star", {"name": "Acme Inc"})
    data = client.post("/api/companies/unstar", {"name": "acme"})
    assert data == {"message": "acme is no longer starred.", "starred": ["Stripe"], "keys": ["greenhouse:stripe"]}
    assert read_starred(tmp_path) == ["Stripe"]


def test_a_star_needs_a_company_name(client):
    for path in ("/api/companies/star", "/api/companies/unstar"):
        response = client.send("POST", path, {"name": " "})
        assert (response.status, response.json) == (400, {"error": "Name the company"})
    response = client.send("POST", "/api/companies/star", {"name": "Inc."})
    assert (response.status, response.json) == (400, {"error": "'Inc.' is not a company name"})


def test_a_company_that_is_not_starred_cannot_be_unstarred(client, tmp_path):
    response = client.send("POST", "/api/companies/unstar", {"name": "Acme"})
    assert (response.status, response.json) == (400, {"error": "Acme is not starred"})
    assert not (tmp_path / "companies.yaml").exists()
