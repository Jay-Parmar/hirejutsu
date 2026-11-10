import pytest

from hirejutsu.referrals import same_company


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
