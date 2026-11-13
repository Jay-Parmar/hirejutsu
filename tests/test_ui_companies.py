"""What the Companies screen gets: the career pages hirejutsu reads, and adding, checking and starring them."""

import pytest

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
