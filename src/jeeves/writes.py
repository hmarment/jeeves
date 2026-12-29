from collections import Counter
from datetime import date
from typing import Any

from jeeves.model import FieldChange, PlanResult, Snapshot, Task, TriageItem
from jeeves.snapshot import unwrap_pages

NOTION_NAMES = {
    "status": "Status",
    "due": "Due",
    "original_due": "Original due",
    "priority": "Priority",
    "size": "Size",
    "deadline_type": "Deadline type",
    "area": "Area",
    "confidential": "Confidential",
    "deferrals": "Deferrals",
    "last_deferred": "Last deferred",
    "planned_by_pa": "Planned by PA",
    "last_reviewed": "Last reviewed",
}
PROPERTY_TYPES = {
    "Status": "status",
    "Due": "date",
    "Original due": "date",
    "Last deferred": "date",
    "Planned by PA": "date",
    "Last reviewed": "date",
    "Priority": "select",
    "Size": "select",
    "Deadline type": "select",
    "Area": "select",
    "Run status": "select",
    "Confidential": "checkbox",
    "Ritual done": "checkbox",
    "Shutdown done": "checkbox",
    "Deferrals": "number",
    "Focus minutes": "number",
    "Must-dos completed": "number",
    "Hard-overdue count": "number",
    "Deferral-limit count": "number",
    "Must-dos": "relation",
    "Quick wins": "relation",
    "Decision queue": "relation",
    "Backlog review": "relation",
    "Birthday messages": "relation",
    "Parent-task": "relation",
    "Date": "title",
    "Run note": "rich_text",
}
BATCH_SIZE = 10
TITLE_LIMIT = 50
FILL_ITEMISE_LIMIT = 20


def _value(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


def _text(value: Any) -> list[dict]:
    return [] if value is None else [{"text": {"content": str(value)}}]


def encode(name: str, value: Any) -> dict:
    kind = PROPERTY_TYPES[name]
    value = _value(value)
    if kind in ("select", "status"):
        return {kind: None if value is None else {"name": value}}
    if kind == "date":
        return {"date": None if value is None else {"start": value}}
    if kind == "relation":
        return {"relation": [{"id": item} for item in value]}
    if kind in ("title", "rich_text"):
        return {kind: _text(value)}
    return {kind: value}


def _encode_all(properties: dict[str, Any]) -> dict[str, dict]:
    return {name: encode(name, value) for name, value in properties.items()}


def task_writes(changes: list[FieldChange]) -> list[dict]:
    by_task: dict[str, dict] = {}
    for item in changes:
        properties = by_task.setdefault(item.task_id, {})
        properties[NOTION_NAMES[item.field]] = _value(item.new)
    return [
        {"op": "update", "page_id": task_id, "properties": _encode_all(properties)}
        for task_id, properties in by_task.items()
    ]


def _show(value: Any) -> str:
    return "–" if value is None else str(_value(value))


def _short(title: str) -> str:
    return title if len(title) <= TITLE_LIMIT else title[: TITLE_LIMIT - 1] + "…"


def _log_title(task: Task | None, task_id: str, items: list[FieldChange]) -> str:
    if task is None:
        return task_id
    becomes_confidential = any(
        i.field == "confidential" and i.new is True for i in items
    )
    return (
        "🔒 confidential task"
        if task.confidential or becomes_confidential
        else _short(task.title)
    )


def _log_change(item: FieldChange) -> str:
    name = NOTION_NAMES[item.field]
    if item.old is None:
        return f"{name} → {_show(item.new)}"
    return f"{name} {_show(item.old)} → {_show(item.new)}"


def _log_line(title: str, items: list[FieldChange]) -> str:
    fields = "; ".join(_log_change(i) for i in items)
    reasons = list(dict.fromkeys(i.reason for i in items))
    if reasons == ["inferred"]:
        return f"- {title}: {fields}"
    return f"- {title}: {fields} ({'; '.join(reasons)})"


def _is_pure_fill(items: list[FieldChange]) -> bool:
    return all(i.reason == "inferred" and i.old is None for i in items)


def _fill_summary(fills: list[list[FieldChange]]) -> str:
    counts = Counter(_log_change(i) for items in fills for i in items)
    parts = "; ".join(f"{label} ×{n}" for label, n in sorted(counts.items()))
    return f"- {len(fills)} tasks filled in (empty before, not itemised): {parts}"


def _when(due: date, today: date) -> str:
    days = (due - today).days
    if days == 0:
        return "due today"
    if days > 0:
        return f"due in {days} day{'s' if days != 1 else ''}"
    return f"{-days} day{'s' if days != -1 else ''} late (due {due:%d %b})"


def _dated_lines(
    heading: str, ids: list[str], snapshot: Snapshot, tasks: dict[str, Task]
) -> list[str]:
    if not ids:
        return []
    return [heading] + [
        f"- {_log_title(tasks[i], i, [])}: {_when(tasks[i].due, snapshot.today)}"
        for i in ids
    ]


def _no_focus_lines(
    snapshot: Snapshot, result: PlanResult, tasks: dict[str, Task]
) -> list[str]:
    lines = []
    if result.no_focus_due_today_ids:
        lines.append("## Due today, no focus time")
        lines += [
            f"- {_log_title(tasks[i], i, [])}" for i in result.no_focus_due_today_ids
        ]
    if result.no_focus:
        lines.append("## No focus time today")
        lines += [
            f"- {m.start:%H:%M}–{m.end:%H:%M} {m.title} ({m.reason})"
            for m in result.droppable_meetings
        ] or ["- No meetings to drop"]
    return lines


def _triage_text(item: TriageItem, parent_title: str | None = None) -> str:
    parts = [
        f"{label} {value}"
        for label, value in (
            ("Size", item.size),
            ("Area", item.area),
            ("Deadline", item.deadline_type),
        )
        if value is not None
    ]
    if item.part_of is not None:
        parts.append(f'part of "{parent_title}" [parent {item.part_of}]')
    if item.confidential:
        parts.append("Confidential yes")
    return "; ".join(parts)


def _confidential_flag(task_id: str) -> FieldChange:
    return FieldChange(
        task_id=task_id, field="confidential", old=False, new=True, reason="inferred"
    )


def _new_task_lines(result: PlanResult, tasks: dict[str, Task]) -> list[str]:
    if not result.new_tasks:
        return []
    lines = ["## New tasks"]
    for item in result.new_tasks:
        flagged = [_confidential_flag(item.task_id)] if item.confidential else []
        title = _log_title(tasks.get(item.task_id), item.task_id, flagged)
        parent = (
            _log_title(tasks.get(item.part_of), item.part_of, [])
            if item.part_of
            else None
        )
        lines.append(f"- {title}: {_triage_text(item, parent)} [{item.task_id}]")
    if result.new_tasks_more:
        lines.append(f"- … and {result.new_tasks_more} more")
    return lines


def _big_lines(result: PlanResult, tasks: dict[str, Task]) -> list[str]:
    big = result.big
    if big is None:
        return []

    def title(task_id: str) -> str:
        return _log_title(tasks.get(task_id), task_id, [])

    lines = [
        "## Big",
        f"- Big: {title(big.task_id)} ({big.why}, {big.minutes} min)",
    ]
    if big.alternative_ids:
        names = ", ".join(title(task_id) for task_id in big.alternative_ids)
        lines.append(f"- Alternatives: {names}")
    return lines


def _relevant_lines(result: PlanResult, tasks: dict[str, Task]) -> list[str]:
    if not result.also_relevant:
        return []
    lines = ["## Also relevant, not planned"] + [
        f"- {_log_title(tasks[item.task_id], item.task_id, [])}: {item.reason}"
        for item in result.also_relevant
    ]
    if result.also_relevant_more:
        lines.append(f"- … and {result.also_relevant_more} more")
    return lines


def _covered_lines(
    snapshot: Snapshot, result: PlanResult, tasks: dict[str, Task]
) -> list[str]:
    if not result.covered:
        return []
    lines = ["## Covered by calendar"]
    for item in result.covered:
        task = tasks.get(item.task_id)
        when = f"{item.start:%H:%M}–{item.end:%H:%M}"
        if item.start.date() != snapshot.today:
            when = f"{item.start:%a %d %b} {when}"
        event = "" if task is not None and task.confidential else f"{item.event_title} "
        lines.append(f"- {_log_title(task, item.task_id, [])}: {event}{when}")
    return lines


def _includes_lines(result: PlanResult, tasks: dict[str, Task]) -> list[str]:
    if not result.includes:
        return []

    def title(task_id: str) -> str:
        return _log_title(tasks.get(task_id), task_id, [])

    return ["## Includes"] + [
        f"- {title(item.parent_id)}: {', '.join(title(c) for c in item.child_ids)}"
        for item in result.includes
    ]


def _errand_lines(result: PlanResult, tasks: dict[str, Task]) -> list[str]:
    if not result.errand_ids:
        return []
    return ["## Lunch errands"] + [
        f"- {_log_title(tasks[i], i, [])}" for i in result.errand_ids
    ]


def _log_lines(snapshot: Snapshot, result: PlanResult, mode: str) -> list[str]:
    inferred_confidential = {
        i.task_id for i in result.changes if i.field == "confidential" and i.new is True
    }
    tasks = {
        task.id: task.model_copy(update={"confidential": True})
        if task.id in inferred_confidential
        else task
        for task in snapshot.tasks
    }
    heading = (
        "## Change log"
        if mode == "auto"
        else "## Would change (trial – nothing applied)"
    )
    lines = _big_lines(result, tasks) + [heading]
    grouped: dict[str, list[FieldChange]] = {}
    for item in result.changes:
        grouped.setdefault(item.task_id, []).append(item)
    fills = [items for items in grouped.values() if _is_pure_fill(items)]
    collapse = len(fills) > FILL_ITEMISE_LIMIT
    for task_id, items in grouped.items():
        if collapse and _is_pure_fill(items):
            continue
        lines.append(_log_line(_log_title(tasks.get(task_id), task_id, items), items))
    if collapse:
        lines.append(_fill_summary(fills))
    if not result.changes:
        lines.append("- No task changes")
    lines.extend(
        _dated_lines(
            "## Birthday messages", result.birthday_message_ids, snapshot, tasks
        )
    )
    lines.extend(_dated_lines("## Birthdays", result.birthday_ids, snapshot, tasks))
    lines.extend(_new_task_lines(result, tasks))
    lines.extend(_no_focus_lines(snapshot, result, tasks))
    lines.extend(_relevant_lines(result, tasks))
    lines.extend(_covered_lines(snapshot, result, tasks))
    lines.extend(_includes_lines(result, tasks))
    lines.extend(_errand_lines(result, tasks))
    lines.append("## Calendar")
    for block in result.blocks_create:
        lines.append(
            f"- Focus block {block.start:%H:%M}–{block.end:%H:%M}: {block.title}"
        )
    for block in result.blocks_delete:
        lines.append(f"- Remove block {block.event_id} ({block.reason})")
    return lines


def _rows_by_date(plan_payload: Any) -> dict[str, str]:
    return {
        page["properties"]["Date"]: page["id"] for page in unwrap_pages(plan_payload)
    }


def build_writes(
    snapshot: Snapshot,
    result: PlanResult,
    plan_payload: Any,
    database_id: str,
    mode: str,
) -> dict[str, list]:
    rows = _rows_by_date(plan_payload)
    today = snapshot.today.isoformat()
    if result.status == "skipped":
        return {"task_writes": [], "plan_writes": []}
    counts = {
        "Hard-overdue count": result.hard_overdue_count,
        "Deferral-limit count": result.deferral_limit_count,
    }
    if result.status == "locked":
        plan_writes = (
            [
                {
                    "op": "update",
                    "page_id": rows[today],
                    "properties": _encode_all(counts),
                }
            ]
            if today in rows
            else []
        )
        return {"task_writes": [], "plan_writes": plan_writes}

    updates = task_writes(result.changes) if mode == "auto" else []
    chunks = [updates[i : i + BATCH_SIZE] for i in range(0, len(updates), BATCH_SIZE)]
    properties = _encode_all(
        {
            "Date": today,
            "Focus minutes": result.focus_minutes,
            "Must-dos": result.must_do_ids,
            "Quick wins": result.quick_win_ids,
            "Decision queue": result.queue_ids,
            "Backlog review": result.review_ids,
            "Birthday messages": result.birthday_message_ids,
            **counts,
            "Run status": "OK" if mode == "auto" else "Proposed",
        }
    )
    body = _log_lines(snapshot, result, mode)
    if today in rows:
        plan_writes = [
            {"op": "update", "page_id": rows[today], "properties": properties},
            {"op": "replace_body", "page_id": rows[today], "body_lines": body},
        ]
    else:
        plan_writes = [
            {
                "op": "create",
                "database_id": database_id,
                "properties": properties,
                "body_lines": body,
            }
        ]
    yesterday = snapshot.yesterday_plan
    if (
        result.yesterday_completed is not None
        and yesterday is not None
        and yesterday.day.isoformat() in rows
    ):
        plan_writes.append(
            {
                "op": "update",
                "page_id": rows[yesterday.day.isoformat()],
                "properties": _encode_all(
                    {"Must-dos completed": result.yesterday_completed}
                ),
            }
        )
    return {"task_writes": chunks, "plan_writes": plan_writes}
