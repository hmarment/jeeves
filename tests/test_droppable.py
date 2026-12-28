from jeeves.droppable import droppable_meetings
from tests.factories import TODAY, at, make_event


def titles(events):
    return [m.title for m in droppable_meetings(events, TODAY)]


def test_overlapping_meetings_are_both_listed():
    events = [
        make_event("a", at(10), at(11), title="A"),
        make_event("b", at(10, 30), at(11, 30), title="B"),
    ]
    found = droppable_meetings(events, TODAY)
    assert [m.title for m in found] == ["A", "B"]
    assert {m.reason for m in found} == {"overlaps another meeting"}


def test_solo_meeting_henry_organises_is_not_listed():
    assert titles([make_event("a", at(10), at(11))]) == []


def test_others_meeting_where_henry_is_optional_or_unanswered_is_listed():
    optional = make_event("o", at(10), at(11), organizer_self=False, optional=True)
    unanswered = make_event(
        "u", at(12), at(13), organizer_self=False, my_response="needsAction"
    )
    tentative = make_event(
        "t", at(14), at(15), organizer_self=False, my_response="tentative"
    )
    found = droppable_meetings([optional, unanswered, tentative], TODAY)
    assert len(found) == 3
    assert {m.reason for m in found} == {"optional or unanswered"}


def test_accepted_meeting_organised_by_someone_else_is_not_listed():
    accepted = make_event("a", at(10), at(11), organizer_self=False)
    accepted = accepted.model_copy(update={"my_response": "accepted"})
    assert titles([accepted]) == []


def test_focus_time_pa_blocks_all_day_and_other_days_are_never_listed():
    events = [
        make_event("f", at(10), at(11), focus_time=True),
        make_event("p", at(10), at(11), pa_created=True),
        make_event("d", at(0), at(23), all_day=True),
        make_event(
            "x", at(10, day=TODAY.replace(day=8)), at(11, day=TODAY.replace(day=8))
        ),
    ]
    assert titles(events) == []
