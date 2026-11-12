import pytest

from hirejutsu.companies import ATSES, Company, detect
from hirejutsu.direct import CAREERS_PAGES, careers_page


@pytest.mark.parametrize("board, page", [
    (Company("greenhouse", "stripe"), "https://job-boards.greenhouse.io/stripe"),
    (Company("lever", "palantir"), "https://jobs.lever.co/palantir"),
    (Company("ashby", "hippocratic ai"), "https://jobs.ashbyhq.com/hippocratic%20ai"),
    (Company("smartrecruiters", "ServiceNow"), "https://jobs.smartrecruiters.com/ServiceNow"),
    (Company("recruitee", "channable"), "https://channable.recruitee.com"),
    (Company("workable", "huggingface"), "https://apply.workable.com/huggingface"),
    (Company("workday", "nvidia.wd5/NVIDIAExternalCareerSite"), "https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite"),
    (Company("personio", "tado"), "https://tado.jobs.personio.de"),
    (Company("breezy", "breezy"), "https://breezy.breezy.hr"),
    (Company("bamboohr", "nomadic"), "https://nomadic.bamboohr.com/careers"),
    (Company("teamtailor", "quinyx"), "https://quinyx.teamtailor.com/jobs"),
])
def test_careers_page_of_a_board(board, page):
    assert careers_page(board) == page
    assert detect(page) == (board.ats, board.slug)


def test_every_ats_has_a_careers_page():
    assert {*CAREERS_PAGES, "workday"} == set(ATSES)
