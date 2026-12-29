import re
from datetime import date, datetime

from jeeves.model import (
    PROTECTED_PREFIXES,
    SELECTABLE_STATUSES,
    CalendarEvent,
    CoveredTask,
    Task,
)

PREFIXES = (*PROTECTED_PREFIXES, "Slack |")
STOP_WORDS = frozenset(
    {
        "with",
        "this",
        "that",
        "from",
        "have",
        "about",
        "your",
        "into",
        "what",
        "when",
        "meeting",
        "weekly",
        "review",
        "sync",
        "call",
    }
)
ACTION_PREFIXES = ("prepare", "prep ", "draft", "write")
MIN_SHARED_WORDS = 2


def _normalise(title: str) -> str:
    for prefix in PREFIXES:
        title = title.removeprefix(prefix)
    return " ".join(title.lower().split())


def _words(text: str) -> set[str]:
    return {
        word for word in re.findall(r"[a-z0-9]{4,}", text) if word not in STOP_WORDS
    }


def _matches(task_title: str, event_title: str) -> bool:
    task_text, event_text = _normalise(task_title), _normalise(event_title)
    whole = re.search(rf"(?<![a-z0-9]){re.escape(task_text)}(?![a-z0-9])", event_text)
    if task_text and whole and _words(task_text):
        return True
    return len(_words(task_text) & _words(event_text)) >= MIN_SHARED_WORDS


def _usable(event: CalendarEvent) -> bool:
    return not (
        event.all_day
        or event.pa_created
        or event.focus_time
        or event.out_of_office
        or "🎯" in event.title
    )


def _in_window(
    task: Task, event: CalendarEvent, now: datetime, today: date, horizon_end: date
) -> bool:
    if task.due is not None and task.due <= today:
        return event.start >= now and event.start.date() == today
    last_day = horizon_end if task.due is None else min(horizon_end, task.due)
    return today <= event.start.date() <= last_day and event.end > now


def _never_covered(task: Task, today: date, big_id: str | None) -> bool:
    hard_dated = task.effective_deadline_type == "Hard" and task.due is not None
    return (
        task.id == big_id
        or hard_dated
        or _normalise(task.title).startswith(ACTION_PREFIXES)
    )


def covered_by_events(
    tasks: list[Task],
    events: list[CalendarEvent],
    now: datetime,
    today: date,
    horizon_end: date,
    big_id: str | None,
) -> list[CoveredTask]:
    meetings = sorted((e for e in events if _usable(e)), key=lambda e: e.start)
    found = []
    for task in tasks:
        if (
            task.status not in SELECTABLE_STATUSES
            or task.is_birthday
            or _never_covered(task, today, big_id)
        ):
            continue
        event = next(
            (
                e
                for e in meetings
                if _in_window(task, e, now, today, horizon_end)
                and _matches(task.title, e.title)
            ),
            None,
        )
        if event is not None:
            found.append(
                CoveredTask(
                    task_id=task.id,
                    event_title=event.title,
                    start=event.start,
                    end=event.end,
                )
            )
    return found
