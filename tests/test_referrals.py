import pytest
from fakes import FIXTURES

from hirejutsu.errors import ConfigError
from hirejutsu.referrals import Referrer, read_connections, read_people, same_company

PRIYA = Referrer("Priya Sharma", "Razorpay", "SDE 2", "https://www.linkedin.com/in/priya-sharma-1a2b3c",
                 how="LinkedIn connection")
PEOPLE = """\
- name: Rahul Verma
  company: Razorpay
  position: Engineering Manager
  link: https://www.linkedin.com/in/rahulverma
  email: rahul@example.com
  how: worked together at Josh Technology Group
- {name: Anita Rao, company: Globex}
"""


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("job, contact", [
    ("Razorpay Software Private Limited", "Razorpay"),
    ("Microsoft India (R&D) Pvt. Ltd.", "Microsoft"),
    ("ACME, Inc.", "acme"),
    ("Cisco Systems", "Cisco"),
    ("PhonePe", "Phone Pe"),
    ("Société Générale", "Societe Generale"),
])
def test_company_names_match_without_legal_and_filler_words(job, contact):
    assert same_company(job, contact)


@pytest.mark.parametrize("job, contact", [
    ("Meta", "Metamorphic"),
    ("Acme Robotics", "Acme"),
    ("Josh Technology Group", "Josh Software"),
    ("Pvt. Ltd.", "Private Limited"),
    ("", ""),
])
def test_other_companies_and_empty_names_do_not_match(job, contact):
    assert not same_company(job, contact)


def test_connections_are_read_from_the_linkedin_export():
    assert read_connections(FIXTURES / "linkedin_connections.csv") == [
        PRIYA,
        Referrer("Rahul Verma", "Microsoft India (R&D) Pvt. Ltd.", "Software Engineer, Azure",
                 "https://www.linkedin.com/in/rahulverma", "rahul.verma@example.com", "LinkedIn connection"),
        Referrer("José Martínez", "Globex", "Data Engineer", "https://www.linkedin.com/in/josemartinez",
                 how="LinkedIn connection"),
    ]


def test_no_connections_file_means_no_connections(tmp_path):
    assert read_connections(tmp_path / "Connections.csv") == []


def test_an_export_without_the_notes_is_read_too(tmp_path):
    path = tmp_path / "Connections.csv"
    path.write_text("﻿First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
                    "Priya,Sharma,https://www.linkedin.com/in/priya-sharma-1a2b3c,,Razorpay,SDE 2,12 Mar 2024\n",
                    encoding="utf-8")
    assert read_connections(path) == [PRIYA]


def test_people_who_are_not_connections_are_read_from_people_yaml(tmp_path):
    assert read_people(write(tmp_path / "people.yaml", PEOPLE)) == [
        Referrer("Rahul Verma", "Razorpay", "Engineering Manager", "https://www.linkedin.com/in/rahulverma",
                 "rahul@example.com", "worked together at Josh Technology Group"),
        Referrer("Anita Rao", "Globex"),
    ]


def test_no_people_file_means_nobody(tmp_path):
    assert read_people(tmp_path / "people.yaml") == []
    assert read_people(write(tmp_path / "people.yaml", "# Nobody yet\n")) == []


@pytest.mark.parametrize("text, error", [
    ("name: Rahul Verma\ncompany: Razorpay\n", "must be a list of people"),
    ("- Rahul Verma\n", "Each person in .* needs a name and company"),
    ("- {name: Rahul Verma}\n", "Each person in .* needs a name and company"),
    ("- {name: Rahul Verma, company: Razorpay, title: SDE}\n", "Unknown setting 'title'"),
    ("- {name: [Rahul\n", "Cannot read"),
])
def test_mistakes_in_people_yaml_are_explained(tmp_path, text, error):
    with pytest.raises(ConfigError, match=error):
        read_people(write(tmp_path / "people.yaml", text))
