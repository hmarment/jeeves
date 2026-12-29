from datetime import date

from jeeves.big import pick_big
from jeeves.booking import plan_blocks
from jeeves.coverage import covered_by_events
from jeeves.deferrals import (
    close_out_changes,
    declined_ids,
    kept_ids,
    planned_ids,
    yesterday_completed,
)
from jeeves.dm import render_dm
from jeeves.droppable import droppable_meetings
from jeeves.grouping import children_of_planned
from jeeves.hygiene import duplicate_changes, inference_changes, soft_roll_changes
from jeeves.model import (
    PARKED_STATUS,
    BlockDelete,
    FieldChange,
    IncludedTasks,
    PlanResult,
    Preferences,
    Snapshot,
    Task,
    apply_changes,
)
from jeeves.queue import (
    decision_queue,
    frozen_ids,
    queue_candidates,
    queued_for_other_reason,
)
from jeeves.relevant import (
    also_relevant,
    birthday_ids,
    birthday_message_ids,
    errand_ids,
)
from jeeves.review import backlog_review, is_first_planned_day_of_week
from jeeves.selection import Selection, select
from jeeves.today import today_changes
from jeeves.triage import new_task_triage
from jeeves.workday import (
    Interval,
    focus_minutes,
    free_intervals,
    is_working_day,
    working_days_ahead,
)


def longest_gap(intervals: list[Interval]) -> int:
    return max(
        (int((end - start).total_seconds() // 60) for start, end in intervals),
        default=0,
    )


def _metrics(tasks: list[Task], today: date, prefs: Preferences) -> dict[str, int]:
    return {
        "hard_overdue_count": sum(
            1
            for t in tasks
            if t.is_open
            and t.status != PARKED_STATUS
            and t.effective_deadline_type == "Hard"
            and t.due is not None
            and t.due < today
        ),
        "deferral_limit_count": sum(
            1 for t in tasks if t.is_open and t.deferrals >= prefs.deferral_limit
        ),
    }


MAX_GROUPING_PASSES = 5


def _planned(selection: Selection) -> set[str]:
    return set(selection.must_do_ids) | set(selection.quick_win_ids)


def _includes(found: dict[str, list[str]], selection: Selection) -> list[IncludedTasks]:
    planned = _planned(selection)
    includes = []
    for parent, children in found.items():
        shown = [child for child in children if child not in planned]
        if shown:
            includes.append(IncludedTasks(parent_id=parent, child_ids=shown))
    return includes


def decide(snapshot: Snapshot) -> PlanResult:
    today, prefs, events = snapshot.today, snapshot.prefs, snapshot.events
    if not is_working_day(today, events):
        return PlanResult(status="skipped", reason="not a working day")
    if snapshot.today_plan is not None and snapshot.today_plan.ritual_done:
        return PlanResult(
            status="locked",
            reason="ritual done",
            **_metrics(snapshot.tasks, today, prefs),
        )

    tasks = snapshot.tasks
    changes: list[FieldChange] = []
    kept = kept_ids(tasks, snapshot.yesterday_plan)
    declined = declined_ids(tasks, snapshot.yesterday_plan, today)

    def run(step: list[FieldChange]) -> None:
        nonlocal tasks
        changes.extend(step)
        tasks = apply_changes(tasks, step)

    new_tasks, new_tasks_more = new_task_triage(
        tasks, snapshot.inferences, today, bucket_prefixes=prefs.bucket_prefixes
    )
    run(inference_changes(tasks, snapshot.inferences))
    duplicates, uncertain = duplicate_changes(tasks, snapshot.inferences)
    run(duplicates)
    completed = yesterday_completed(tasks, snapshot.yesterday_plan)
    run(close_out_changes(tasks, snapshot.yesterday_plan, today, prefs.deferral_limit))
    frozen = frozen_ids(tasks, uncertain, prefs, today, events)
    skip = planned_ids(snapshot.yesterday_plan) | frozen
    run(soft_roll_changes(tasks, today, skip, prefs.deferral_limit))

    queue = decision_queue(tasks, uncertain, prefs, today, events)
    horizon_end = working_days_ahead(today, prefs.week_ahead_working_days, events)[-1]
    intervals = free_intervals(snapshot.now, events, prefs)
    focus = focus_minutes(intervals)
    no_focus = focus < prefs.min_block_minutes
    big, big_skipped = pick_big(
        tasks,
        today,
        working_days_ahead(today, 3, events)[-1],
        focus,
        longest_gap(intervals),
        prefs,
        declined | queued_for_other_reason(tasks, uncertain, prefs, today, events),
    )
    if big is not None:
        frozen = frozen - {big.task_id}
        queue = [
            task_id
            for task_id in queue_candidates(tasks, uncertain, prefs, today, events)
            if task_id != big.task_id
        ][: prefs.queue_cap]
    covered = covered_by_events(
        tasks, events, snapshot.now, today, horizon_end, big.task_id if big else None
    )
    covered_ids = {item.task_id for item in covered}
    base_excluded = frozen | declined | covered_ids
    hidden: set[str] = set()
    for _ in range(MAX_GROUPING_PASSES):
        selection = select(
            tasks, today, horizon_end, focus, prefs, base_excluded | hidden, kept, big
        )
        found = children_of_planned(tasks, set(selection.must_do_ids))
        fresh = {c for children in found.values() for c in children} - hidden
        if not fresh:
            break
        hidden |= fresh
    includes = _includes(found, selection)
    message_ids = birthday_message_ids(tasks, today)
    planned = selection.must_do_ids + selection.quick_win_ids + message_ids
    run(today_changes(tasks, planned, today))

    shown, more = also_relevant(
        tasks,
        _planned(selection) | covered_ids | {c for i in includes for c in i.child_ids},
        today,
        horizon_end,
        frozen,
        declined,
        set(selection.capacity_skipped_ids) | set(big_skipped),
    )
    by_id = {task.id: task for task in tasks}
    must_dos = [by_id[task_id] for task_id in selection.must_do_ids]
    return PlanResult(
        status="planned",
        focus_minutes=focus,
        must_do_ids=selection.must_do_ids,
        quick_win_ids=selection.quick_win_ids,
        queue_ids=queue,
        review_ids=(
            backlog_review(tasks, prefs)
            if is_first_planned_day_of_week(today, snapshot.yesterday_plan)
            else []
        ),
        birthday_ids=birthday_ids(tasks, today),
        birthday_message_ids=message_ids,
        errand_ids=errand_ids(tasks),
        new_tasks=new_tasks,
        new_tasks_more=new_tasks_more,
        no_focus=no_focus,
        no_focus_due_today_ids=selection.no_focus_due_today_ids,
        droppable_meetings=(droppable_meetings(events, today) if no_focus else []),
        also_relevant=shown,
        also_relevant_more=more,
        changes=changes,
        blocks_create=plan_blocks(
            must_dos,
            bool(selection.quick_win_ids),
            intervals,
            snapshot.now,
            prefs,
            big,
        ),
        blocks_delete=[
            BlockDelete(event_id=event.id, reason="replanned")
            for event in events
            if event.pa_created
            and event.start.date() == today
            and event.start >= snapshot.now
        ],
        over_capacity_minutes=selection.over_capacity_minutes,
        big=big,
        covered=covered,
        includes=includes,
        yesterday_completed=completed,
        dm_text=render_dm(
            today,
            focus,
            must_dos[0] if must_dos else None,
            len(queue),
            selection.over_capacity_minutes,
            len(birthday_ids(tasks, today)),
            no_focus,
            len(message_ids),
            by_id[big.task_id] if big else None,
        ),
        **_metrics(tasks, today, prefs),
    )
