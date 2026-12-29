from datetime import date

from jeeves.model import SELECTABLE_STATUSES, BigPick, Preferences, Task
from jeeves.selection import PRIORITY_RANK

SIZE_RANK = {"L": 0, "M": 1, "S": 2}
MAX_ALTERNATIVES = 2


def _is_candidate(task: Task, horizon_end: date, declined: set[str]) -> bool:
    return (
        task.status in SELECTABLE_STATUSES
        and task.rock_linked
        and not task.is_birthday
        and task.id not in declined
        and task.due is not None
        and task.due <= horizon_end
    )


def _rank_key(task: Task, today: date) -> tuple:
    return (
        0 if task.due <= today else 1,
        PRIORITY_RANK.get(task.priority, 5),
        SIZE_RANK[task.size or "M"],
        task.due,
        task.created,
        task.id,
    )


def _why(task: Task, today: date) -> str:
    if task.due < today:
        due = "overdue"
    elif task.due == today:
        due = "due today"
    else:
        due = f"due {task.due:%a %d %b}"
    return ", ".join(part for part in ("Rock task", due, task.priority) if part)


def _minutes(task: Task, focus: int, longest_gap: int, prefs: Preferences) -> int:
    return min(
        prefs.big_minutes[task.size or "M"],
        int(prefs.big_max_share * focus),
        longest_gap,
    )


def _best_hard(
    tasks: list[Task], today: date, declined: set[str], skip: set[str]
) -> Task | None:
    hard = [
        task
        for task in tasks
        if task.status in SELECTABLE_STATUSES
        and task.effective_deadline_type == "Hard"
        and task.due is not None
        and task.due <= today
        and not task.is_birthday
        and task.id not in declined | skip
    ]
    hard.sort(key=lambda t: (t.due, PRIORITY_RANK.get(t.priority, 5), t.created, t.id))
    return hard[0] if hard else None


def _alternatives(
    tasks: list[Task],
    ranked: list[Task],
    today: date,
    declined: set[str],
) -> list[str]:
    picked = [ranked[1].id] if len(ranked) > 1 else []
    hard = _best_hard(tasks, today, declined, {ranked[0].id, *picked})
    if hard is not None:
        picked.append(hard.id)
    return picked[:MAX_ALTERNATIVES]


def pick_big(
    tasks: list[Task],
    today: date,
    horizon_end: date,
    focus: int,
    longest_gap: int,
    prefs: Preferences,
    declined: set[str],
) -> tuple[BigPick | None, list[str]]:
    ranked = sorted(
        (t for t in tasks if _is_candidate(t, horizon_end, declined)),
        key=lambda task: _rank_key(task, today),
    )
    if not ranked:
        return None, []
    top = ranked[0]
    minutes = _minutes(top, focus, longest_gap, prefs)
    if minutes < prefs.min_block_minutes:
        return None, [top.id]
    return (
        BigPick(
            task_id=top.id,
            minutes=minutes,
            why=_why(top, today),
            alternative_ids=_alternatives(tasks, ranked, today, declined),
        ),
        [],
    )
