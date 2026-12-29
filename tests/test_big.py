from datetime import timedelta

from jeeves.big import pick_big
from jeeves.model import Preferences
from tests.factories import TODAY, make_task

HORIZON = TODAY + timedelta(days=2)


def pick(tasks, focus=480, gap=240, declined=()):
    return pick_big(tasks, TODAY, HORIZON, focus, gap, Preferences(), set(declined))


def rock(task_id="r", **overrides):
    return make_task(task_id, **{"rock_linked": True, "due": TODAY, **overrides})


def test_rock_task_due_today_beats_hard_non_rock():
    hard = make_task("hard", due=TODAY, deadline_type="Hard", size="S")
    big, skipped = pick([hard, rock(priority="High")])
    assert big.task_id == "r"
    assert big.alternative_ids == ["hard"]
    assert skipped == []


def test_due_bucket_beats_priority_then_priority_then_size():
    later = rock("later", priority="Very High", due=TODAY + timedelta(days=2))
    assert pick([later, rock("today", priority="Medium")])[0].task_id == "today"
    high = rock("high", priority="High", size="S")
    medium = rock("medium", priority="Medium", size="L")
    assert pick([medium, high])[0].task_id == "high"
    same = [rock(f"s-{s}", size=s) for s in "SML"]
    assert pick(same)[0].task_id == "s-L"
    assert pick(same[:2])[0].task_id == "s-M"


def test_non_candidates_give_no_big():
    cases = [
        make_task("undated", rock_linked=True),
        make_task("plain", due=TODAY),
        rock("far", due=TODAY + timedelta(days=9)),
        rock("birthday", title="Message happy birthday"),
        rock("declined"),
    ]
    assert pick(cases, declined={"declined"}) == (None, [])


def test_minutes_follow_size_and_caps():
    task = rock()
    assert pick([task])[0].minutes == 120
    assert pick([task], focus=100)[0].minutes == 60
    assert pick([task], gap=45)[0].minutes == 45


def test_below_min_block_gives_no_big_and_reports_the_task():
    assert pick([rock()], focus=40) == (None, ["r"])
    assert pick([rock()], gap=20) == (None, ["r"])


def test_l_task_is_eligible():
    big, _ = pick([rock(size="L")], gap=300)
    assert (big.task_id, big.minutes) == ("r", 180)


def test_alternatives_are_next_rock_then_best_hard_max_two_deduped():
    second = rock("second", priority="Low")
    hard_a = make_task("hard-a", due=TODAY, deadline_type="Hard", priority="High")
    hard_b = make_task("hard-b", due=TODAY, deadline_type="Hard", priority="Low")
    big, _ = pick([rock(priority="High"), second, hard_b, hard_a])
    assert big.alternative_ids == ["second", "hard-a"]
    hard_rock = rock("hr", priority="Low", deadline_type="Hard")
    big, _ = pick([rock(priority="High"), hard_rock])
    assert big.alternative_ids == ["hr"]


def test_why_names_the_due_bucket_and_priority():
    big, _ = pick([rock(priority="High")])
    assert "today" in big.why and "High" in big.why
