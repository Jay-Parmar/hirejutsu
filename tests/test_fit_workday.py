from hirejutsu.workday import job_page

SAVED = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Backend-Engineer_R1"


def test_a_job_page_is_the_same_whatever_the_language_query_or_apply_form():
    for link in (
        "acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/Backend-Engineer_R1",
        "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Backend-Engineer_R1/?source=LinkedIn",
        "https://ACME.wd5.myworkdayjobs.com/en-GB/External/job/Pune/Backend-Engineer_R1/apply/applyManually",
    ):
        assert job_page(link) == job_page(SAVED)
    assert job_page(SAVED.replace("R1", "R2")) != job_page(SAVED)
