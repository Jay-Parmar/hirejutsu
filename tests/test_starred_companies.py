import pytest
import yaml

from hirejutsu.cli import main
from hirejutsu.companies import (
    Company,
    drop_companies,
    load_companies,
    read_starred,
    read_user,
    same_company,
    save_companies,
    star_company,
    unstar_company,
)
from hirejutsu.config import Config
from hirejutsu.errors import HirejutsuError


def test_star_company_keeps_the_name_in_the_user_file(tmp_path):
    assert star_company(tmp_path, "Stripe") is True
    assert read_starred(tmp_path) == ["Stripe"]
    assert yaml.safe_load((tmp_path / "companies.yaml").read_text(encoding="utf-8")) == {"starred": ["Stripe"]}


def test_star_a_company_once_whatever_the_case_or_suffix(tmp_path):
    star_company(tmp_path, "Acme")
    assert star_company(tmp_path, "ACME Inc.") is False
    assert read_starred(tmp_path) == ["Acme"]


def test_unstar_a_company_by_another_spelling(tmp_path):
    star_company(tmp_path, "Stripe")
    star_company(tmp_path, "Acme Inc")
    assert read_starred(tmp_path) == ["Acme Inc", "Stripe"]
    assert unstar_company(tmp_path, "acme") is True
    assert read_starred(tmp_path) == ["Stripe"]


def test_unstar_a_company_that_is_not_starred(tmp_path):
    assert unstar_company(tmp_path, "Acme") is False


def test_star_needs_a_name_to_match(tmp_path):
    with pytest.raises(HirejutsuError):
        star_company(tmp_path, "Inc.")


def test_starred_companies_stay_when_boards_are_added_or_removed(tmp_path):
    star_company(tmp_path, "Stripe")
    save_companies(tmp_path, [Company("lever", "acme", "Acme")])
    drop_companies(tmp_path, [Company("greenhouse", "stripe", "Stripe")])
    assert read_starred(tmp_path) == ["Stripe"]
    assert read_user(tmp_path) == ([Company("lever", "acme", "Acme")], ["greenhouse:stripe"])


def test_the_starred_list_is_not_read_as_an_ats(tmp_path):
    star_company(tmp_path, "Stripe")
    assert len(load_companies(Config({}, tmp_path))) == 595


def test_same_company_ignores_case_punctuation_and_legal_suffixes():
    assert same_company("Stripe, Inc.", "stripe")
    assert same_company("Acme Pvt Ltd", "ACME")
    assert not same_company("Stripes", "Stripe")
    assert not same_company("Inc.", "LLC")


def companies(home, *args) -> int:
    return main(["--home", str(home), "companies", *args])


def test_star_command_takes_a_name_of_several_words(tmp_path, capsys):
    assert companies(tmp_path, "star", "Goldman", "Sachs") == 0
    assert "Goldman Sachs is starred." in capsys.readouterr().out
    assert read_starred(tmp_path) == ["Goldman Sachs"]


def test_star_messages_read_well_with_a_name_ending_in_a_dot(tmp_path, capsys):
    companies(tmp_path, "star", "Stripe, Inc.")
    companies(tmp_path, "unstar", "Stripe, Inc.")
    out = capsys.readouterr().out
    assert "Stripe, Inc. is starred." in out
    assert "Stripe, Inc. is no longer starred." in out
    assert ".." not in out


def test_star_command_for_a_starred_company(tmp_path, capsys):
    companies(tmp_path, "star", "Stripe")
    assert companies(tmp_path, "star", "stripe") == 0
    assert "stripe is starred already." in capsys.readouterr().out
    assert read_starred(tmp_path) == ["Stripe"]


def test_unstar_command(tmp_path, capsys):
    companies(tmp_path, "star", "Stripe")
    assert companies(tmp_path, "unstar", "Stripe") == 0
    assert "Stripe is no longer starred." in capsys.readouterr().out
    assert read_starred(tmp_path) == []


def test_unstar_command_for_a_company_that_is_not_starred(tmp_path, capsys):
    assert companies(tmp_path, "unstar", "Acme") == 2
    assert "Acme is not starred" in capsys.readouterr().out


def test_companies_lists_the_starred_ones(tmp_path, capsys):
    companies(tmp_path, "star", "Stripe, Inc.")
    companies(tmp_path, "star", "Goldman Sachs")
    capsys.readouterr()
    assert companies(tmp_path) == 0
    lines = capsys.readouterr().out.splitlines()
    starred = lines[next(number for number, line in enumerate(lines) if "Starred" in line):]
    assert any("Goldman Sachs" in line for line in starred)
    assert any("Stripe, Inc." in line and "Goldman" not in line for line in starred)


def test_companies_without_starred_ones(tmp_path, capsys):
    assert companies(tmp_path, "list") == 0
    assert "Starred" not in capsys.readouterr().out
