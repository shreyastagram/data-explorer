"""Numbers in written answers must come from the query results."""
from app.agent.grounding import result_numbers, unverified_numbers
from support.agent import sql_call

ROWS = [["2026-01-01", 113047, None], ["2026-01-02", 98604, -12.78], ["avg", 22.6612, 0.0412]]


def test_matching_numbers_pass_with_rounding_separators_currency_and_percent():
    nums = result_numbers(ROWS)
    text = "113,047 trips on Jan 1, then 98,604 (-12.78%, about 12.8%). Average fare $22.66; share 4.12%."
    assert unverified_numbers(text, nums) == []


def test_invented_or_computed_numbers_are_reported():
    nums = result_numbers(ROWS)
    assert unverified_numbers("A cumulative increase of 34.58% (14,443 trips).", nums) == ["34.58%", "14,443"]


def test_days_hours_small_counts_and_the_year_are_ignored():
    assert unverified_numbers("Top 10 zones on January 31, 2026 between 08:00 and 10:00.", []) == []


def test_answer_with_an_unbacked_number_emits_a_failed_check(agent):
    agent.script([sql_call()], summary="There were 42 trips, up 17.5% from the day before.")
    ev = agent.run("how many trips?")
    check = [d for e, d in ev if e == "activity" and d["id"] == "check"]
    assert check[-1]["state"] == "failed" and "17.5%" in check[-1]["detail"]


def test_grounded_answer_emits_a_passed_check(agent):
    agent.script([sql_call()], summary="There were 42 trips.")
    check = [d for e, d in agent.run("how many trips?") if e == "activity" and d["id"] == "check"]
    assert check[-1]["state"] == "done"
