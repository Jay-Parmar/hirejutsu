from hirejutsu.salary import parse_salary, salary_period


def salary(low, high, currency, period):
    return {"salary_min": low, "salary_max": high, "salary_currency": currency, "salary_period": period}


def test_range_in_thousands():
    assert parse_salary("$170k - $200k") == salary(170000, 200000, "USD", "year")
    assert parse_salary("OTE $25k - $35k") == salary(25000, 35000, "USD", "year")
    assert parse_salary("$170k to $230k Base + Equity") == salary(170000, 230000, "USD", "year")


def test_hourly_range():
    assert parse_salary("$50-$75 /hour") == salary(50, 75, "USD", "hour")
    assert parse_salary("$7.25\N{EN DASH}$10/hr") == salary(7.25, 10, "USD", "hour")


def test_k_on_the_upper_bound_counts_for_both():
    assert parse_salary("$130-240K (depending on role/level) + equity") == salary(130000, 240000, "USD", "year")
    assert parse_salary("\N{EURO SIGN}35-45k/year") == salary(35000, 45000, "EUR", "year")


def test_currency_symbols_and_codes():
    assert parse_salary("\N{EURO SIGN}75k\N{EN DASH}80k") == salary(75000, 80000, "EUR", "year")
    assert parse_salary("100\N{EN DASH}140k\N{EURO SIGN}") == salary(100000, 140000, "EUR", "year")
    assert parse_salary("100k-160k GBP + 0.25-0.75% Equity") == salary(100000, 160000, "GBP", "year")
    assert parse_salary("$120k-$150k CAD")["salary_currency"] == "CAD"
    assert parse_salary("$185K-$220K USD / $155K-$185K CAD")["salary_currency"] == "USD"


def test_thousands_and_decimal_separators():
    assert parse_salary("\N{POUND SIGN}80,000-150,000") == salary(80000, 150000, "GBP", "year")
    assert parse_salary("$35,3k- $52k") == salary(35300, 52000, "USD", "year")
    assert parse_salary("$3,500-$5,000 USD/month") == salary(3500, 5000, "USD", "month")


def test_single_amount():
    assert parse_salary("\N{POUND SIGN}120k") == salary(120000, 120000, "GBP", "year")
    assert parse_salary("$181K base + 15% bonus") == salary(181000, 181000, "USD", "year")


def test_annual_lakh_salaries():
    assert parse_salary("₹12–22 LPA") == salary(1_200_000, 2_200_000, "INR", "year")
    assert parse_salary("18 LPA") == salary(1_800_000, 1_800_000, "INR", "year")
    assert parse_salary("INR 20 to 25 lakhs per annum") == salary(2_000_000, 2_500_000, "INR", "year")
    assert parse_salary("12.5 lpa - ₹18.75 LPA") == salary(1_250_000, 1_875_000, "INR", "year")
    assert parse_salary("USD 18 LPA") == {}
    assert parse_salary("₹1.5 lakhs per month") == {}


def test_starting_pay_in_lakhs_does_not_set_a_maximum():
    for text in ("from ₹18 LPA", "18+ LPA", "18 LPA+"):
        assert parse_salary(text) == salary(1_800_000, None, "INR", "year")
    assert parse_salary("18 LPA + equity") == salary(1_800_000, 1_800_000, "INR", "year")


def test_salary_uses_pay_units_instead_of_experience_numbers():
    text = "3–5 years of experience, 5 days per week. CTC ₹12.5–₹18LPA plus benefits"
    assert parse_salary(text) == salary(1_250_000, 1_800_000, "INR", "year")
    assert parse_salary("3-5 years of experience, salary negotiable") == {}
    assert parse_salary("Minimum 2+ yrs, CTC in INR") == {}


def test_full_rupee_amounts_are_already_in_rupees():
    assert parse_salary("₹12,00,000–₹22,00,000 per annum") == salary(1_200_000, 2_200_000, "INR", "year")
    assert parse_salary("INR 1800000 per annum") == salary(1_800_000, 1_800_000, "INR", "year")
    assert parse_salary("₹18,00,000 (18 LPA)") == salary(1_800_000, 1_800_000, "INR", "year")
    assert parse_salary("INR 1800000 LPA") == salary(1_800_000, 1_800_000, "INR", "year")


def test_numbers_inside_words_are_ignored():
    assert parse_salary("B2B from 200 PLN/h+") == salary(200, None, "PLN", "hour")


def test_pay_does_not_inherit_schedule_or_bonus_units():
    assert parse_salary("5 days per week. Pay $130,000 per year") == salary(130000, 130000, "USD", "year")
    assert parse_salary("40 hours per week, monthly base pay: $10,000") == salary(10000, 10000, "USD", "month")
    assert parse_salary("10% bonus, €500/day or $12,000 CAD per month") == salary(500, 500, "EUR", "day")
    assert parse_salary("$10k bonus, $130k base") == salary(130000, 130000, "USD", "year")
    assert parse_salary("25% bonus, salary 120,000") == salary(120000, 120000, "", "year")
    assert parse_salary("USD 100,000 to CAD 150,000") == {}
    assert parse_salary("$90,000 - £110,000 per year") == {}
    assert parse_salary("$10,000 (per month)") == salary(10000, 10000, "USD", "month")
    assert parse_salary("5 days a week. Salary negotiable") == {}
    assert parse_salary("$7,000 per project") == salary(7000, 7000, "USD", "")
    assert parse_salary("2 weeks PTO, $95k base, monthly bonus") == salary(95000, 95000, "USD", "year")


def test_one_sided_offers_are_not_fixed_salaries():
    for text in ("From $95,000 per year", "Starting at USD 95k", "At least $95k", "$95,000+ per year", "$95k+"):
        assert parse_salary(text) == salary(95000, None, "USD", "year")
    assert parse_salary("$130-240K+ (depending on role/level) + equity") == salary(130000, None, "USD", "year")
    assert parse_salary("From USD 95k to USD 130k") == salary(95000, 130000, "USD", "year")
    assert parse_salary("Up to £60k") == salary(None, 60000, "GBP", "year")
    assert parse_salary("Up to 25 LPA") == salary(None, 2_500_000, "INR", "year")
    assert parse_salary("$8,000/month+") == salary(8000, None, "USD", "month")
    assert parse_salary("Starting salary: $95k") == salary(95000, None, "USD", "year")


def test_small_amounts_without_a_period_are_hourly():
    assert parse_salary("$45")["salary_period"] == "hour"


def test_text_without_an_amount():
    assert parse_salary("Competitive salary") == {}
    assert parse_salary("") == {}


def test_salary_period_normalises_words():
    assert salary_period("annual") == "year"
    assert salary_period("yearly") == "year"
    assert salary_period("monthly") == "month"
    assert salary_period("weekly") == "week"
    assert salary_period("hourly") == "hour"
    assert salary_period("per day") == "day"
    assert salary_period("") == ""
