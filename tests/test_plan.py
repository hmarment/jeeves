from datetime import date, time, timedelta

from jeeves.model import DailyPlanState, IncludedTasks, Inference, Preferences
from jeeves.plan import decide
from tests.factories import TODAY, YESTERDAY, at, make_event, make_snapshot, make_task


def test_weekend_is_skipped():
    result = decide(make_snapshot([make_task()], now=at(7, 30, day=date(2026, 10, 10))))
    assert result.status == "skipped"
    assert result.changes == []
    assert result.dm_text == ""


def test_locked_plan_changes_nothing():
    snapshot = make_snapshot(
        [make_task(due=YESTERDAY)],
        [make_event("old", start=at(9), end=at(10), pa_created=True)],
        today_plan=DailyPlanState(day=TODAY, ritual_done=True),
    )
    result = decide(snapshot)
    assert result.status == "locked"
    assert result.changes == []
    assert result.blocks_create == []
    assert result.blocks_delete == []


def test_full_run_plans_books_and_replaces_old_pa_blocks():
    old_block = make_event("old", start=at(9), end=at(10), pa_created=True)
    tasks = [make_task("a", due=TODAY, deadline_type="Hard"), make_task("s", size="S")]
    result = decide(make_snapshot(tasks, [old_block]))
    assert result.status == "planned"
    assert result.must_do_ids == ["a"]
    assert result.quick_win_ids == ["s"]
    assert [d.event_id for d in result.blocks_delete] == ["old"]
    assert {b.task_id for b in result.blocks_create} == {"a", None}
    assert "Run /start-day" in result.dm_text


def test_inference_runs_before_rolling():
    task = make_task(due=YESTERDAY, deadline_type=None)
    result = decide(
        make_snapshot([task], inferences={"t1": Inference(deadline_type="Hard")})
    )
    assert ("t1", "due") not in {(c.task_id, c.field) for c in result.changes}


def test_yesterday_close_out_and_completion_are_reported():
    plan = DailyPlanState(day=YESTERDAY, must_do_ids=["done", "open"])
    tasks = [make_task("done", status="Done"), make_task("open")]
    result = decide(make_snapshot(tasks, yesterday_plan=plan))
    assert result.yesterday_completed == 1
    assert ("open", "deferrals") in {(c.task_id, c.field) for c in result.changes}


def test_metrics_and_queue():
    tasks = [
        make_task("h", due=YESTERDAY, deadline_type="Hard"),
        make_task("d", deferrals=3),
    ]
    result = decide(make_snapshot(tasks))
    assert result.hard_overdue_count == 1
    assert result.deferral_limit_count == 1
    assert result.queue_ids == ["d"]
    assert "d" not in result.must_do_ids


def test_late_run_keeps_past_pa_blocks():
    past = make_event("past", start=at(9), end=at(10), pa_created=True)
    future = make_event("future", start=at(16), end=at(17), pa_created=True)
    result = decide(make_snapshot([make_task()], [past, future], now=at(15)))
    assert [d.event_id for d in result.blocks_delete] == ["future"]
    assert all(b.start >= at(15) for b in result.blocks_create)


def test_queue_overflow_is_not_selected_or_rolled():
    tasks = [
        make_task(f"q{i}", deferrals=3, created=date(2026, 9, i + 1)) for i in range(6)
    ]
    tasks.append(make_task("dup", due=YESTERDAY))
    snapshot = make_snapshot(
        [*tasks, make_task("orig")], inferences={"dup": Inference(duplicate_of="orig")}
    )
    result = decide(snapshot)
    assert "q5" not in result.must_do_ids
    assert ("dup", "due") not in {(c.task_id, c.field) for c in result.changes}
    assert "dup" not in result.must_do_ids


def test_stale_pa_stamp_is_cleared_when_task_leaves_today():
    task = make_task(status="Pending", planned_by_pa=date(2026, 9, 30))
    result = decide(make_snapshot([task]))
    assert ("t1", "planned_by_pa") in {(c.task_id, c.field) for c in result.changes}


def test_hard_overdue_in_backlog_does_not_count():
    tasks = [
        make_task("parked", status="Backlog", due=YESTERDAY, deadline_type="Hard"),
        make_task("live", due=YESTERDAY, deadline_type="Hard"),
    ]
    assert decide(make_snapshot(tasks)).hard_overdue_count == 1


def test_stale_manual_today_does_not_take_a_slot():
    tasks = [
        make_task("stale", status="Today", last_edited=date(2026, 9, 20)),
        make_task("prio", priority="High"),
    ]
    result = decide(make_snapshot(tasks))
    assert "stale" not in result.must_do_ids
    assert "stale" in result.queue_ids


def test_stale_manual_today_beyond_the_queue_cap_keeps_its_forced_place():
    tasks = [
        make_task(f"q{i}", deferrals=3, created=date(2026, 8, i + 1)) for i in range(5)
    ]
    tasks.append(make_task("mine", status="Today", last_edited=date(2026, 9, 20)))
    result = decide(make_snapshot(tasks))
    assert "mine" not in result.queue_ids
    assert "mine" in result.must_do_ids


def test_queue_overflow_stays_plannable():
    tasks = [
        make_task(f"q{i}", deferrals=3, deadline_type="Hard", due=date(2026, 10, 8 + i))
        for i in range(5)
    ]
    tasks.append(
        make_task("late", deferrals=3, deadline_type="Hard", due=date(2026, 10, 20))
    )
    result = decide(make_snapshot(tasks))
    assert "late" not in result.queue_ids
    assert "late" in result.must_do_ids


def test_carry_over_kept_at_shutdown_stays_in_today():
    plan = DailyPlanState(day=YESTERDAY, must_do_ids=["k"], shutdown_done=True)
    tasks = [make_task(f"p{i}", priority="Very High") for i in range(3)] + [
        make_task("k", status="Today", planned_by_pa=YESTERDAY, last_deferred=YESTERDAY)
    ]
    result = decide(make_snapshot(tasks, yesterday_plan=plan))
    assert "k" in result.must_do_ids
    assert ("k", "status") not in {(c.task_id, c.field) for c in result.changes}


def test_task_declined_yesterday_is_not_reproposed():
    plan = DailyPlanState(day=YESTERDAY, shutdown_done=True)
    tasks = [
        make_task("gift", size="S", deferrals=1, last_deferred=YESTERDAY),
        make_task("w", deferrals=1, last_deferred=YESTERDAY),
    ]
    result = decide(make_snapshot(tasks, yesterday_plan=plan))
    assert result.must_do_ids == []
    assert result.quick_win_ids == []


def test_declined_task_with_hard_date_today_is_still_planned():
    plan = DailyPlanState(day=YESTERDAY)
    task = make_task(
        "h", due=TODAY, deadline_type="Hard", deferrals=1, last_deferred=YESTERDAY
    )
    result = decide(make_snapshot([task], yesterday_plan=plan))
    assert result.must_do_ids == ["h"]


def test_zero_focus_day_lists_due_today_tasks_and_droppable_meetings():
    events = [
        make_event("a", at(9), at(13), title="Morning block"),
        make_event("b", at(12), at(17, 30), title="Afternoon block"),
    ]
    tasks = [make_task("hard", due=TODAY, deadline_type="Hard"), make_task("plain")]
    result = decide(make_snapshot(tasks, events))
    assert result.status == "planned"
    assert result.no_focus is True
    assert result.must_do_ids == []
    assert result.no_focus_due_today_ids == ["hard"]
    assert [m.title for m in result.droppable_meetings] == [
        "Morning block",
        "Afternoon block",
    ]
    assert result.blocks_create == []
    assert "No focus time today." in result.dm_text


def test_normal_day_has_no_no_focus_output():
    result = decide(make_snapshot([make_task("w")]))
    assert result.no_focus is False
    assert result.droppable_meetings == []
    assert result.no_focus_due_today_ids == []


def test_birthday_messages_do_not_use_slots():
    tasks = [make_task(f"w{i}") for i in range(5)] + [
        make_task("m1", title="Message Ann — happy birthday", due=TODAY),
        make_task("m2", title="Message Di — happy birthday", due=date(2026, 9, 17)),
    ]
    result = decide(make_snapshot(tasks))
    assert result.must_do_ids == ["w0", "w1", "w2"]
    assert result.birthday_message_ids == ["m2", "m1"]
    planned = {
        c.task_id for c in result.changes if c.field == "status" and c.new == "Today"
    }
    assert {"m1", "m2"} <= planned
    assert "m1" not in result.must_do_ids + result.quick_win_ids
    assert "2 birthday messages to send." in result.dm_text


def test_unsent_message_planned_yesterday_is_replanned_without_a_deferral():
    message = make_task(
        "m",
        title="Message Ann — happy birthday",
        due=YESTERDAY,
        status="Today",
        planned_by_pa=YESTERDAY,
    )
    result = decide(make_snapshot([message]))
    assert result.birthday_message_ids == ["m"]
    assert not [c for c in result.changes if c.field == "deferrals"]
    assert any(c.field == "planned_by_pa" and c.new == TODAY for c in result.changes)


def test_new_tasks_are_listed_with_their_inferences_before_they_are_applied():
    task = make_task("n", created=YESTERDAY, size=None)
    snapshot = make_snapshot([task], inferences={"n": Inference(size="S")})
    result = decide(snapshot)
    assert [(i.task_id, i.size) for i in result.new_tasks] == [("n", "S")]
    assert result.new_tasks_more == 0


def test_manual_today_task_that_does_not_fit_is_shown_not_dropped():
    events = [make_event("a", at(9), at(16, 30), title="Workshop")]
    result = decide(
        make_snapshot([make_task("w", status="Today", last_edited=YESTERDAY)], events)
    )
    assert result.no_focus is False
    assert result.must_do_ids == []
    assert [(i.task_id, i.reason) for i in result.also_relevant] == [
        ("w", "no focus time")
    ]


def rock_task(task_id="r", **overrides):
    return make_task(task_id, **{"rock_linked": True, "due": TODAY, **overrides})


def hard_task(task_id, **overrides):
    return make_task(
        task_id, **{"due": TODAY, "deadline_type": "Hard", "size": "S", **overrides}
    )


def day(*tasks, work_end=time(13, 40), events=()):
    prefs = Preferences(work_end=work_end)
    return decide(make_snapshot(list(tasks), list(events), prefs=prefs))


def test_big_shape_of_a_day_with_rock_work_and_hard_items():
    result = day(
        rock_task("g3", priority="High"),
        rock_task("g4", priority="High", size="S", deadline_type=None),
        hard_task("h1"),
        hard_task("h2"),
        hard_task("h3", size="M"),
    )
    assert result.big.task_id == "g3"
    assert result.must_do_ids[0] == "g3"
    assert {"h1", "h2", "h3"} <= set(result.must_do_ids)
    assert result.blocks_create[0].title.startswith("🎯 Big:")


def test_no_rock_candidate_means_no_big():
    result = day(make_task("a", due=TODAY, deadline_type="Hard"))
    assert result.big is None
    assert result.must_do_ids == ["a"]


def test_rock_l_task_becomes_big_and_leaves_the_queue():
    result = day(rock_task("big", size="L", priority="High"))
    assert result.big.task_id == "big"
    assert "big" not in result.queue_ids
    assert "big" not in {item.task_id for item in result.also_relevant}
    assert result.must_do_ids == ["big"]


def test_fragmented_day_caps_the_big_to_the_largest_gap():
    meetings = [
        make_event("m1", start=at(9, 50), end=at(10)),
        make_event("m2", start=at(11), end=at(11, 10)),
    ]
    result = day(rock_task(), work_end=time(11, 30), events=meetings)
    assert result.focus_minutes == 80
    assert result.big.minutes == 40


def test_no_focus_day_has_no_big_and_lists_the_task():
    result = day(rock_task("r"), work_end=time(9, 20))
    assert result.big is None
    reasons = {item.task_id: item.reason for item in result.also_relevant}
    assert "no focus time" in reasons["r"]


def test_confidential_big_title_is_not_in_the_dm():
    result = day(rock_task("r", title="Secret task plan", confidential=True))
    assert "Secret task" not in result.dm_text
    assert "Big today: (confidential)" in result.dm_text


def test_covered_task_is_not_planned_and_not_listed_as_relevant():
    task = make_task("c", title="Catch up with Dana", due=TODAY)
    meeting = make_event(title="Dana catch up", start=at(15), end=at(16))
    result = decide(make_snapshot([task], [meeting]))
    assert [c.task_id for c in result.covered] == ["c"]
    assert "c" not in result.must_do_ids + result.quick_win_ids
    assert "c" not in {item.task_id for item in result.also_relevant}


def test_child_of_a_planned_parent_is_shown_under_it():
    tasks = [
        hard_task("tech", size="M"),
        hard_task("child", parent_id="tech"),
        make_task("a"),
        make_task("b"),
        make_task("c"),
    ]
    result = decide(make_snapshot(tasks))
    assert result.must_do_ids == ["tech", "a", "b"]
    assert result.includes == [IncludedTasks(parent_id="tech", child_ids=["child"])]
    assert "child" not in {item.task_id for item in result.also_relevant}


def test_child_of_an_unplanned_parent_plans_normally():
    tasks = [make_task("p", status="Done"), hard_task("child", parent_id="p")]
    result = decide(make_snapshot(tasks))
    assert "child" in result.must_do_ids
    assert result.includes == []


def test_rock_task_at_the_deferral_limit_is_not_the_big_and_stays_queued():
    result = day(rock_task("r", deferrals=3))
    assert result.big is None
    assert "r" in result.queue_ids


def test_stale_manual_today_rock_task_is_not_the_big_and_stays_queued():
    stale = rock_task("r", status="Today", last_edited=TODAY - timedelta(days=20))
    result = day(stale)
    assert result.big is None
    assert "r" in result.queue_ids


def test_big_is_removed_from_the_queue_before_the_cap():
    deferred = [make_task(f"d{i}", deferrals=3) for i in range(5)]
    result = day(rock_task("big", size="L", priority="High"), *deferred)
    assert result.big.task_id == "big"
    assert sorted(result.queue_ids) == [f"d{i}" for i in range(5)]


def test_quick_win_parent_does_not_hide_a_hard_child():
    parent = make_task("p", size="S")
    child = hard_task("child", size="M", parent_id="p")
    result = decide(make_snapshot([parent, child]))
    assert "child" in result.must_do_ids
    assert result.includes == []


def test_nested_children_are_all_shown_under_the_planned_ancestor():
    tasks = [
        hard_task("a", size="M"),
        hard_task("b", parent_id="a"),
        hard_task("c", parent_id="b"),
    ]
    result = decide(make_snapshot(tasks))
    assert result.must_do_ids == ["a"]
    assert result.includes == [IncludedTasks(parent_id="a", child_ids=["b", "c"])]
    assert not {"b", "c"} & {item.task_id for item in result.also_relevant}


def test_a_parent_entering_after_a_child_is_removed_still_hides_its_own_child():
    tasks = [
        hard_task("x", size="M"),
        hard_task("xc", parent_id="x"),
        make_task("a"),
        make_task("y"),
        make_task("yc", size="S", parent_id="y"),
    ]
    result = decide(make_snapshot(tasks))
    assert "y" in result.must_do_ids
    assert "yc" not in result.must_do_ids + result.quick_win_ids
    assert {i.parent_id for i in result.includes} == {"x", "y"}
