from jeeves.model import SELECTABLE_STATUSES, Task


def children_of_planned(
    tasks: list[Task], planned_ids: set[str]
) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for task in tasks:
        if (
            task.parent_id in planned_ids
            and task.status in SELECTABLE_STATUSES
            and not task.is_manual_today
        ):
            found.setdefault(task.parent_id, []).append(task.id)
    return found
