from jeeves.model import SELECTABLE_STATUSES, Task


def _planned_ancestor(
    task: Task, by_id: dict[str, Task], planned_ids: set[str]
) -> str | None:
    seen = {task.id}
    parent_id = task.parent_id
    while parent_id is not None and parent_id not in seen:
        if parent_id in planned_ids:
            return parent_id
        seen.add(parent_id)
        parent = by_id.get(parent_id)
        parent_id = parent.parent_id if parent else None
    return None


def children_of_planned(
    tasks: list[Task], planned_ids: set[str]
) -> dict[str, list[str]]:
    by_id = {task.id: task for task in tasks}
    found: dict[str, list[str]] = {}
    for task in tasks:
        if task.status not in SELECTABLE_STATUSES or task.is_manual_today:
            continue
        ancestor = _planned_ancestor(task, by_id, planned_ids)
        if ancestor is not None:
            found.setdefault(ancestor, []).append(task.id)
    return found
