from datetime import datetime, timezone

from hirejutsu.http import SitePaused
from hirejutsu.notify import describe


def test_a_channel_that_is_being_left_alone_says_so():
    until = datetime(2026, 11, 13, 12, 15, tzinfo=timezone.utc)
    reason = describe(SitePaused("discord.com", until))
    assert reason.startswith("discord.com asked hirejutsu to slow down, so it is left alone until ")
