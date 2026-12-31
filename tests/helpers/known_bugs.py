"""
Bugs the tests found, each with its issue.

A test marked with one of these is expected to fail. Once the bug is fixed the test passes, and pytest then
fails the run until the mark is removed.
"""
import pytest


def known_bug(issue: int, what: str) -> pytest.MarkDecorator:
    url = f"https://github.com/ProtocolPav/nexuscore/issues/{issue}"
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=f"{what}: {url}")


BAD_QUESTS = known_bug(214, "Quests that can't work are saved, or crash")
IMPOSSIBLE_PROGRESS = known_bug(215, "Impossible progress is saved, or crashes")
EDITS_MISS_PLAYERS = known_bug(216, "Editing a quest doesn't update the players who are on it")
DAILY_ACCEPTED_TWICE = known_bug(217, "Accepting a daily several times at once gives several copies")
DAILY_PLACEHOLDERS = known_bug(218, "A stray { in a template crashes the daily quests")
REPLACED_DAILY_IS_LISTED = known_bug(219, "A replaced daily for a coming day is still listed")
NOT_REACHED_COUNTS_AS_FAILED = known_bug(220, "Objectives a player never started are counted")
CANT_CLEAR_FIELDS = known_bug(221, "An edit can't empty a field")
WRONG_INPUT = known_bug(222, "A wrong value gives a 500")
FAR_AWAY_COORDINATES = known_bug(223, "Positions past 32,767 blocks give a 500")
SESSION_FILTERS = known_bug(225, "Session filters give the wrong sessions")
XP_MULTIPLIER = known_bug(226, "The XP multiplier loses its decimals")
STALE_UPDATED_AT = known_bug(227, "Editing a wiki page answers with the old edit time")
PLAYING_NOW = known_bug(235, "A player without a location crashes the online list")

# These had an issue already
EMPTY_TOTALS_ARE_404 = known_bug(137, "Totals of nothing give a 404")
OTHER_GUILDS_PROGRESS = known_bug(145, "Quest progress isn't limited to the token's guild")
OTHER_GUILDS_INTERACTIONS = known_bug(179, "Interactions of every guild are returned")
OTHER_GUILDS_USERS = known_bug(205, "Users of another guild are accepted")
UNKNOWN_IDS = known_bug(205, "An unknown user or guild gives a 500")

# Agreed on, but not built yet
CANT_REMOVE = known_bug(197, "Objectives and rewards can't be removed from a quest")
