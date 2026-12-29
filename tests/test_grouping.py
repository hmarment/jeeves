from jeeves.grouping import children_of_planned
from tests.factories import make_task


def test_children_of_planned_parents_are_returned_by_parent():
    tasks = [
        make_task("p"),
        make_task("c1", parent_id="p"),
        make_task("done", parent_id="p", status="Done"),
        make_task("mine", parent_id="p", status="Today"),
        make_task("other", parent_id="q"),
        make_task("plain"),
    ]
    assert children_of_planned(tasks, {"p"}) == {"p": ["c1"]}


def test_planner_set_today_children_are_included_unlike_manual_ones():
    from datetime import date

    child = make_task(
        "c", parent_id="p", status="Today", planned_by_pa=date(2026, 10, 6)
    )
    assert children_of_planned([child], {"p"}) == {"p": ["c"]}


def test_descendants_attach_to_the_planned_ancestor_and_cycles_terminate():
    tasks = [
        make_task("a"),
        make_task("b", parent_id="a"),
        make_task("c", parent_id="b"),
        make_task("x", parent_id="y"),
        make_task("y", parent_id="x"),
    ]
    assert children_of_planned(tasks, {"a"}) == {"a": ["b", "c"]}
