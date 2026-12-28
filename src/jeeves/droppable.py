from datetime import date

from jeeves.model import CalendarEvent, DroppableMeeting

UNANSWERED = frozenset({"needsAction", "tentative"})


def _counted(event: CalendarEvent, today: date) -> bool:
    return event.start.date() == today and not (
        event.pa_created or event.all_day or event.focus_time or event.out_of_office
    )


def _overlaps(event: CalendarEvent, others: list[CalendarEvent]) -> bool:
    return any(
        other is not event and other.start < event.end and event.start < other.end
        for other in others
    )


def _optional_or_unanswered(event: CalendarEvent) -> bool:
    return not event.organizer_self and (
        event.optional or event.my_response in UNANSWERED
    )


def droppable_meetings(
    events: list[CalendarEvent], today: date
) -> list[DroppableMeeting]:
    counted = sorted(
        (event for event in events if _counted(event, today)),
        key=lambda event: event.start,
    )
    found = []
    for event in counted:
        if _overlaps(event, counted):
            reason = "overlaps another meeting"
        elif _optional_or_unanswered(event):
            reason = "optional or unanswered"
        else:
            continue
        found.append(
            DroppableMeeting(
                title=event.title, start=event.start, end=event.end, reason=reason
            )
        )
    return found
