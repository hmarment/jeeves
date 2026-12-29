from datetime import date, timedelta

from jeeves.model import SELECTABLE_STATUSES, Inference, Task, TriageItem

WINDOW_DAYS = 3
LIMIT = 8


def _item(task: Task, inference: Inference, parents: set[str]) -> TriageItem:
    return TriageItem(
        task_id=task.id,
        area=inference.area if task.area is None else None,
        size=inference.size if task.size is None else None,
        deadline_type=(inference.deadline_type if task.deadline_type is None else None),
        confidential=(
            True if inference.confidential and not task.confidential else None
        ),
        part_of=(
            inference.part_of
            if task.parent_id is None and inference.part_of in parents
            else None
        ),
    )


def new_task_triage(
    tasks: list[Task],
    inferences: dict[str, Inference],
    today: date,
    window_days: int = WINDOW_DAYS,
    limit: int = LIMIT,
    bucket_prefixes: list[str] = (),
) -> tuple[list[TriageItem], int]:
    since = today - timedelta(days=window_days)
    parents = {
        task.id
        for task in tasks
        if task.is_open and task.title.startswith(tuple(bucket_prefixes))
    }
    found = []
    for task in sorted(tasks, key=lambda t: (t.created, t.id)):
        inference = inferences.get(task.id)
        if (
            inference is None
            or task.status not in SELECTABLE_STATUSES
            or task.created < since
            or task.is_birthday
            or not task.needs_inference
        ):
            continue
        item = _item(task, inference, parents)
        if item.model_dump(exclude={"task_id"}, exclude_none=True):
            found.append(item)
    return found[:limit], max(len(found) - limit, 0)
