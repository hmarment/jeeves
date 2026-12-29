from datetime import date

from jeeves.model import BigPick, Preferences
from jeeves.selection import select
from tests.factories import TODAY, YESTERDAY, make_task

HORIZON = date(2026, 10, 13)


def pick(tasks, focus=480, prefs=None, excluded=()):
    return select(tasks, TODAY, HORIZON, focus, prefs or Preferences(), set(excluded))


def test_hard_due_today_beats_high_priority():
    tasks = [
        make_task("prio", priority="Very High"),
        make_task("hard", due=TODAY, deadline_type="Hard"),
    ]
    assert pick(tasks).must_do_ids[0] == "hard"


def test_big_hard_deadline_later_this_week_is_pulled_forward():
    tasks = [
        make_task("prio", priority="High"),
        make_task("later", due=date(2026, 10, 9), deadline_type="Hard"),
    ]
    assert pick(tasks).must_do_ids[:2] == ["later", "prio"]


def test_rolled_soft_date_does_not_jump_the_queue():
    tasks = [make_task("soft", due=TODAY), make_task("prio", priority="High")]
    assert pick(tasks).must_do_ids[:2] == ["prio", "soft"]


def test_three_work_plus_one_personal():
    tasks = [make_task(f"w{i}") for i in range(5)] + [
        make_task("p1", area="Personal"),
        make_task("p2", area="Personal"),
    ]
    assert pick(tasks).must_do_ids == ["p1", "w0", "w1", "w2"]


def test_capacity_caps_must_dos():
    tasks = [make_task(f"w{i}") for i in range(3)]
    assert pick(tasks, focus=200).must_do_ids == ["w0"]


def test_hard_due_today_is_kept_even_over_capacity():
    result = pick([make_task("hard", due=TODAY, deadline_type="Hard")], focus=60)
    assert result.must_do_ids == ["hard"]
    assert result.over_capacity_minutes == 60


def test_personal_must_do_does_not_consume_focus_time():
    assert pick([make_task("p", area="Personal")], focus=0).must_do_ids == ["p"]


def test_manual_today_tasks_are_ranked_first():
    tasks = [
        make_task("hard", due=TODAY, deadline_type="Hard"),
        make_task("mine", status="Today"),
    ]
    assert pick(tasks).must_do_ids[:2] == ["hard", "mine"]


def test_small_tasks_go_to_quick_wins_most_overdue_first():
    tasks = [
        make_task("s_new", size="S", due=TODAY),
        make_task("s_old", size="S", due=date(2026, 9, 1)),
        make_task("s3", size="S"),
    ]
    result = pick(tasks)
    assert result.must_do_ids == []
    assert result.quick_win_ids == ["s_old", "s_new"]


def test_l_queued_and_pending_tasks_are_not_selected():
    tasks = [
        make_task("big", size="L"),
        make_task("queued"),
        make_task("waiting", status="Pending"),
    ]
    assert pick(tasks, excluded={"queued"}).must_do_ids == []


def test_backlog_only_selected_for_near_hard_deadline():
    tasks = [
        make_task("b1", status="Backlog"),
        make_task("b2", status="Backlog", due=date(2026, 10, 9), deadline_type="Hard"),
    ]
    assert pick(tasks).must_do_ids == ["b2"]


def test_parked_task_with_overdue_hard_date_is_left_parked():
    tasks = [
        make_task(
            "stale", status="Backlog", due=date(2026, 5, 6), deadline_type="Hard"
        ),
        make_task(
            "soon", status="Backlog", due=date(2026, 10, 9), deadline_type="Hard"
        ),
    ]
    assert pick(tasks).must_do_ids == ["soon"]


def test_first_work_task_no_longer_bypasses_capacity():
    result = pick([make_task("big")], focus=40)
    assert result.must_do_ids == []
    assert result.capacity_skipped_ids == ["big"]


def test_kept_tasks_are_ranked_first_but_subject_to_capacity():
    tasks = [
        make_task("prio", priority="Very High"),
        make_task("k", status="Today", planned_by_pa=YESTERDAY),
    ]
    result = select(tasks, TODAY, HORIZON, 120, Preferences(), set(), kept={"k"})
    assert result.must_do_ids == ["k"]
    result = select(tasks, TODAY, HORIZON, 40, Preferences(), set(), kept={"k"})
    assert result.must_do_ids == []
    assert result.capacity_skipped_ids == ["k", "prio"]


def test_birthday_tasks_never_take_must_do_or_quick_win_slots():
    tasks = [
        make_task("b1", title="Message Ann — happy birthday", size="S"),
        make_task("b2", title="Buy gift for Bob", due=TODAY, deadline_type="Hard"),
        make_task("w"),
    ]
    result = pick(tasks)
    assert result.must_do_ids == ["w"]
    assert result.quick_win_ids == []


def test_errand_tagged_tasks_stay_out_of_the_desk_quick_wins():
    tasks = [
        make_task("walk", size="S", tags=["Errand"]),
        make_task("desk", size="S"),
    ]
    assert pick(tasks).quick_win_ids == ["desk"]


def test_hard_overdue_is_subject_to_capacity():
    old = make_task("old", due=date(2026, 10, 1), deadline_type="Hard")
    result = pick([old], focus=40)
    assert result.must_do_ids == []
    assert result.capacity_skipped_ids == ["old"]


def test_hard_due_today_still_forced_between_minimum_block_and_budget():
    result = pick([make_task("hard", due=TODAY, deadline_type="Hard")], focus=40)
    assert result.must_do_ids == ["hard"]
    assert result.over_capacity_minutes == 80


def test_below_minimum_block_plans_no_work_must_dos():
    tasks = [
        make_task("hard", due=TODAY, deadline_type="Hard"),
        make_task("plain"),
    ]
    result = pick(tasks, focus=20)
    assert result.must_do_ids == []
    assert result.no_focus_due_today_ids == ["hard"]
    assert result.capacity_skipped_ids == ["plain"]


def test_below_minimum_block_keeps_personal_must_do():
    result = pick([make_task("p", area="Personal")], focus=0)
    assert result.must_do_ids == ["p"]


def test_exactly_minimum_block_is_a_normal_day():
    plain = pick([make_task("w")], focus=30)
    assert plain.no_focus_due_today_ids == []
    assert plain.must_do_ids == []
    hard = pick([make_task("hard", due=TODAY, deadline_type="Hard")], focus=30)
    assert hard.must_do_ids == ["hard"]
    assert hard.no_focus_due_today_ids == []


def test_manual_today_is_subject_to_capacity():
    result = pick([make_task("mine", status="Today")], focus=40)
    assert result.must_do_ids == []
    assert result.capacity_skipped_ids == ["mine"]


def test_no_quick_wins_on_a_day_without_focus_time():
    tasks = [
        make_task("s", size="S"),
        make_task("hard_s", size="S", due=TODAY, deadline_type="Hard"),
    ]
    result = pick(tasks, focus=0)
    assert result.quick_win_ids == []
    assert result.no_focus_due_today_ids == ["hard_s"]


def big_pick(task_id="big", minutes=120):
    return BigPick(task_id=task_id, minutes=minutes, why="Rock task, due today")


def pick_with_big(tasks, focus=480, big=None):
    return select(
        tasks, TODAY, HORIZON, focus, Preferences(), set(), big=big or big_pick()
    )


def test_big_is_first_and_an_extra_slot():
    tasks = [make_task("big", rock_linked=True)] + [
        make_task(f"w{i}") for i in range(4)
    ]
    assert pick_with_big(tasks).must_do_ids == ["big", "w0", "w1", "w2"]


def test_big_minutes_are_charged_to_the_budget():
    tasks = [make_task("big", rock_linked=True)] + [
        make_task(f"w{i}") for i in range(3)
    ]
    result = pick_with_big(tasks, focus=300)
    assert result.must_do_ids == ["big", "w0"]
    assert result.capacity_skipped_ids == ["w1", "w2"]


def test_hard_due_today_still_plans_over_budget_with_a_big():
    tasks = [
        make_task("big", rock_linked=True),
        make_task("hard", due=TODAY, deadline_type="Hard"),
        make_task("w0"),
    ]
    result = pick_with_big(tasks, focus=200)
    assert result.must_do_ids == ["big", "hard"]
    assert result.over_capacity_minutes == 40
