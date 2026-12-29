from datetime import timedelta

from jeeves.coverage import covered_by_events
from tests.factories import TODAY, at, make_event, make_task

NOW = at(7, 30)
HORIZON = TODAY + timedelta(days=5)
TOMORROW = TODAY + timedelta(days=1)


def covered(tasks, events, big_id=None):
    return [
        c.task_id for c in covered_by_events(tasks, events, NOW, TODAY, HORIZON, big_id)
    ]


def event_today(title, hour=15, **overrides):
    return make_event(title=title, start=at(hour), end=at(hour + 1), **overrides)


def test_title_contained_in_event_title_matches_after_prefix_strip():
    tasks = [
        make_task("a", title="Quarterly review", due=TODAY),
        make_task("b", title="Slack | Budget sync", due=TODAY),
        make_task("c", title="90 | Roadmap talk"),
    ]
    events = [
        event_today("Quarterly review prep", 15),
        event_today("Budget sync", 16),
        event_today("Roadmap talk", 17),
    ]
    assert covered(tasks, events) == ["a", "b", "c"]


def test_two_shared_significant_words_match_one_does_not():
    task = make_task("a", title="Catch up with Dana", due=TODAY)
    assert covered([task], [event_today("Dana catch up")]) == ["a"]
    other = make_task("b", title="Reply to Dana", due=TODAY)
    assert covered([other], [event_today("Dana sync")]) == []


def test_big_and_hard_due_today_are_never_covered():
    tasks = [
        make_task("big", title="Catch up with Dana", due=TODAY),
        make_task("hard", title="Catch up with Dana", due=TODAY, deadline_type="Hard"),
    ]
    assert covered(tasks, [event_today("Dana catch up")], big_id="big") == []


def test_due_today_task_needs_a_later_event_today():
    task = make_task("a", title="Catch up with Dana", due=TODAY)
    early = make_event(title="Dana catch up", start=at(6), end=at(7))
    next_day = make_event(
        title="Dana catch up", start=at(10, day=TOMORROW), end=at(11, day=TOMORROW)
    )
    assert covered([task], [early, next_day]) == []
    assert covered([task], [event_today("Dana catch up")]) == ["a"]


def test_task_due_later_is_covered_by_an_event_in_the_horizon():
    task = make_task("a", title="Catch up with Dana", due=TODAY + timedelta(days=3))
    event = make_event(
        title="Dana catch up", start=at(10, day=TOMORROW), end=at(11, day=TOMORROW)
    )
    assert covered([task], [event]) == ["a"]
    far = make_event(
        title="Dana catch up",
        start=at(10, day=TODAY + timedelta(days=9)),
        end=at(11, day=TODAY + timedelta(days=9)),
    )
    assert covered([task], [far]) == []


def test_own_focus_blocks_and_non_meetings_never_cover():
    task = make_task("a", title="Catch up with Dana", due=TODAY)
    events = [
        event_today("Dana catch up", focus_time=True),
        event_today("Dana catch up", pa_created=True),
        make_event(title="Dana catch up", start=at(0), end=at(23), all_day=True),
        event_today("🎯 Focus: Catch up with Dana"),
    ]
    assert covered([task], events) == []


def test_birthday_and_unselectable_tasks_are_not_covered():
    tasks = [
        make_task("b", title="Message Dana happy birthday", due=TODAY),
        make_task("d", title="Catch up with Dana", status="Done"),
    ]
    assert covered(tasks, [event_today("Dana catch up")]) == []


def test_result_carries_the_event():
    task = make_task("a", title="Catch up with Dana", due=TODAY)
    (item,) = covered_by_events(
        [task], [event_today("Dana catch up")], NOW, TODAY, HORIZON, None
    )
    assert (item.event_title, item.start, item.end) == (
        "Dana catch up",
        at(15),
        at(16),
    )


def test_hard_tasks_are_never_covered_even_when_due_later():
    task = make_task(
        "a", title="Catch up with Dana", due=TOMORROW, deadline_type="Hard"
    )
    event = make_event(
        title="Dana catch up", start=at(10, day=TOMORROW), end=at(11, day=TOMORROW)
    )
    assert covered([task], [event]) == []


def test_events_after_the_due_date_do_not_cover_a_soft_task():
    task = make_task("a", title="Catch up with Dana", due=TOMORROW)
    late = TODAY + timedelta(days=4)
    event = make_event(
        title="Dana catch up", start=at(10, day=late), end=at(11, day=late)
    )
    assert covered([task], [event]) == []


def test_matching_is_by_whole_word_and_preparation_is_not_attendance():
    assert (
        covered(
            [make_task("a", title="HR", due=TODAY)], [event_today("Chris three hrs")]
        )
        == []
    )
    assert (
        covered([make_task("b", title="Plan", due=TODAY)], [event_today("Planning")])
        == []
    )
    prep = make_task("c", title="Prepare board meeting deck", due=TODAY)
    assert covered([prep], [event_today("Board meeting")]) == []
