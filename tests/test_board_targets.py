"""Optional playbooks use the same posting keys as the manual workflow."""

import pytest

from hirejutsu.destinations import board_target, posting_for
from hirejutsu.fill import assisted, posting

BOARDS = {"smartrecruiters": ["Acme"], "workable": ["acme"], "recruitee": ["acme"]}
POSTINGS = {
    "smartrecruiters": "https://jobs.smartrecruiters.com/Acme/234",
    "workable": "https://apply.workable.com/acme/j/AbC/",
    "recruitee": "https://acme.recruitee.com/o/engineer",
}
PAGES = {
    "smartrecruiters": POSTINGS["smartrecruiters"] + "?oga=true",
    "workable": POSTINGS["workable"] + "apply/",
    "recruitee": POSTINGS["recruitee"] + "/c/new",
}


@pytest.mark.parametrize("portal", POSTINGS)
def test_only_configured_boards_can_be_filled(portal):
    link = POSTINGS[portal]
    board, = BOARDS[portal]
    for config in (None, True, {}, [board], {portal: board}, {portal: True}, {portal: ["*"]},
                   {portal: [board.swapcase()]}, {"other": [board]}):
        assert board_target(link, config) is None
    assert board_target(link.replace(board, "other"), BOARDS) is None
    assert board_target(link + "?job=other", BOARDS) is None
    assert board_target(link + "#123", BOARDS) is None
    assert board_target(link.replace("://", "://user@"), BOARDS) is None
    assert board_target(link + "?utm_source=feed", BOARDS) == (portal, PAGES[portal])
    assert board_target(PAGES[portal], BOARDS) == (portal, PAGES[portal])
    assert posting_for(PAGES[portal]) == posting_for(link)


def test_numeric_posting_with_title_keeps_the_same_smartrecruiters_target():
    link = POSTINGS["smartrecruiters"] + "-software-engineer?oga=true"
    assert board_target(link, BOARDS) == ("smartrecruiters", PAGES["smartrecruiters"])


@pytest.mark.parametrize("url", POSTINGS.values())
def test_board_links_cannot_request_assisted_greenhouse_fill(url):
    link = url + "?gh_jid=123"
    assert board_target(link, BOARDS) is None
    assert posting(link) is None
    assert not assisted(link, ("greenhouse", "123"))
