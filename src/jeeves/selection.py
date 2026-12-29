from dataclasses import dataclass, field
from datetime import date

from jeeves.model import PARKED_STATUS, SELECTABLE_STATUSES, BigPick, Preferences, Task

PRIORITY_RANK = {"Very High": 0, "High": 1, "Medium": 2, "Low": 3, "Very Low": 4}


@dataclass(frozen=True)
class Selection:
    must_do_ids: list[str]
    quick_win_ids: list[str]
    over_capacity_minutes: int
    no_focus_due_today_ids: list[str] = field(default_factory=list)
    capacity_skipped_ids: list[str] = field(default_factory=list)


def minutes_for(task: Task, prefs: Preferences) -> int:
    return prefs.size_minutes.get(task.size or "M", prefs.size_minutes["M"])


def _is_hard(task: Task) -> bool:
    return task.effective_deadline_type == "Hard" and task.due is not None


def _tier(task: Task, today: date, horizon_end: date) -> int:
    if _is_hard(task) and task.due <= today:
        return 0
    if _is_hard(task) and task.due <= horizon_end and task.size == "M":
        return 1
    if task.rock_linked or task.priority in ("High", "Very High"):
        return 2
    return 3


def _precedence(task: Task, today: date, kept: set[str]) -> int:
    if _is_hard(task) and task.due == today:
        return 0
    if _is_hard(task) and task.due < today:
        return 1
    if task.is_manual_today or task.id in kept:
        return 2
    return 3


def _rank_key(task: Task, today: date, horizon_end: date) -> tuple:
    return (
        _tier(task, today, horizon_end),
        task.due or date.max,
        PRIORITY_RANK.get(task.priority, 5),
        task.created,
        task.id,
    )


def _is_candidate(
    task: Task, excluded: set[str], today: date, horizon_end: date
) -> bool:
    if task.id in excluded or task.size == "L" or task.is_birthday:
        return False
    if task.status in SELECTABLE_STATUSES:
        return True
    return (
        task.status == PARKED_STATUS
        and _is_hard(task)
        and today <= task.due <= horizon_end
    )


def select(
    tasks: list[Task],
    today: date,
    horizon_end: date,
    focus: int,
    prefs: Preferences,
    excluded: set[str],
    kept: set[str] = frozenset(),
    big: BigPick | None = None,
) -> Selection:
    big_ids = {big.task_id} if big else set()
    candidates = sorted(
        (
            task
            for task in tasks
            if _is_candidate(task, excluded | big_ids, today, horizon_end)
        ),
        key=lambda task: _rank_key(task, today, horizon_end),
    )
    ordered = sorted(candidates, key=lambda task: _precedence(task, today, kept))
    budget = max(focus - prefs.quick_wins_minutes, 0)
    below_minimum = focus < prefs.min_block_minutes
    slots = {"Work": prefs.work_must_dos, "Personal": prefs.personal_must_dos}
    must_dos = [task for task in tasks if task.id in big_ids]
    used = big.minutes if big else 0
    no_focus_due_today, capacity_skipped = [], []
    for task in ordered:
        area = task.area or "Work"
        forced = _precedence(task, today, kept) == 0
        if slots[area] == 0 or (task.size == "S" and not forced):
            continue
        cost = 0
        if area == "Work":
            cost = minutes_for(task, prefs)
            if below_minimum:
                (no_focus_due_today if forced else capacity_skipped).append(task.id)
                continue
            if not forced and used + cost > budget:
                capacity_skipped.append(task.id)
                continue
        must_dos.append(task)
        used += cost
        slots[area] -= 1

    chosen = {task.id for task in must_dos}
    quick_pool = sorted(
        (
            t
            for t in candidates
            if t.id not in chosen
            and t.size == "S"
            and not t.is_errand
            and not below_minimum
        ),
        key=lambda task: (task.due or date.max, task.created, task.id),
    )
    quick_wins, quick_used = [], 0
    for task in quick_pool:
        cost = minutes_for(task, prefs)
        if quick_used + cost <= prefs.quick_wins_minutes:
            quick_wins.append(task.id)
            quick_used += cost
    return Selection(
        must_do_ids=[task.id for task in must_dos],
        quick_win_ids=quick_wins,
        over_capacity_minutes=max(used - budget, 0),
        no_focus_due_today_ids=no_focus_due_today,
        capacity_skipped_ids=capacity_skipped,
    )
