from datetime import timedelta

from jeeves.model import Inference
from jeeves.triage import new_task_triage
from tests.factories import TODAY, make_task


def fresh(task_id="n", days_old=1, **overrides):
    return make_task(
        task_id, created=TODAY - timedelta(days=days_old), size=None, **overrides
    )


def triage(tasks, inferences):
    return new_task_triage(tasks, inferences, TODAY)


def test_new_task_lists_only_the_fields_that_are_empty_and_inferred():
    items, more = triage([fresh()], {"n": Inference(size="S", area="Personal")})
    assert more == 0
    assert [(i.task_id, i.size, i.area, i.deadline_type) for i in items] == [
        ("n", "S", None, None)
    ]


def test_old_complete_or_uninferred_tasks_are_not_listed():
    tasks = [
        fresh("old", days_old=10),
        make_task("done-fields", created=TODAY),
        fresh("no-inference"),
    ]
    inferences = {"old": Inference(size="S"), "done-fields": Inference(size="S")}
    assert triage(tasks, inferences) == ([], 0)


def test_at_most_eight_are_listed_oldest_first_with_a_remainder_count():
    tasks = [fresh(f"n{i}", days_old=3 - i % 3) for i in range(10)]
    inferences = {t.id: Inference(size="S") for t in tasks}
    items, more = triage(tasks, inferences)
    assert len(items) == 8
    assert more == 2
    assert items[0].task_id in {"n0", "n3", "n6", "n9"}


def test_birthday_tasks_are_not_listed():
    task = fresh(title="Buy gift for Ann")
    assert triage([task], {"n": Inference(size="S")}) == ([], 0)


def test_protected_task_is_listed_with_its_inferred_deadline_type():
    task = make_task(
        "p",
        title="90 | Do the thing",
        created=TODAY,
        size=None,
        deadline_type=None,
    )
    items, _ = triage([task], {"p": Inference(size="M", deadline_type="Soft")})
    assert (items[0].size, items[0].deadline_type) == ("M", "Soft")


def test_likely_confidential_is_flagged_only_when_not_already_confidential():
    items, _ = triage([fresh()], {"n": Inference(size="S", confidential=True)})
    assert items[0].confidential is True
    sensitive = fresh(confidential=True)
    items, _ = triage([sensitive], {"n": Inference(size="S", confidential=True)})
    assert items[0].confidential is None


def test_part_of_is_proposed_only_for_bucket_parents():
    bucket = make_task("bucket", title="Tech sweep: MRs and maintenance")
    other = make_task("other", title="Quarterly plan")
    tasks = [
        bucket,
        other,
        fresh("a"),
        fresh("b"),
        fresh("c"),
        fresh("d", parent_id="bucket"),
    ]
    inferences = {
        "a": Inference(part_of="bucket"),
        "b": Inference(part_of="other"),
        "c": Inference(part_of="missing"),
        "d": Inference(part_of="bucket"),
    }
    items, _ = new_task_triage(tasks, inferences, TODAY, bucket_prefixes=["Tech sweep"])
    assert [(i.task_id, i.part_of) for i in items] == [("a", "bucket")]
