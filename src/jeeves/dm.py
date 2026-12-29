from datetime import date

from jeeves.model import Task


def render_dm(
    day: date,
    focus: int,
    first: Task | None,
    queue_size: int,
    over_capacity: int,
    birthdays: int = 0,
    no_focus: bool = False,
    birthday_messages: int = 0,
    big: Task | None = None,
) -> str:
    lines = [
        f"☀️ Plan for {day:%a %d %b} is ready: {focus // 60}h{focus % 60:02d} focus time."
    ]
    if no_focus:
        lines.append("No focus time today.")
    lead, label = (big, "Big today") if big is not None else (first, "First must-do")
    if lead is not None:
        title = "(confidential)" if lead.confidential else lead.title
        lines.append(f"{label}: {title}")
    if queue_size:
        plural = "s" if queue_size != 1 else ""
        lines.append(f"{queue_size} decision{plural} waiting.")
    if birthday_messages:
        plural = "s" if birthday_messages != 1 else ""
        lines.append(f"🎂 {birthday_messages} birthday message{plural} to send.")
    if birthdays:
        plural = "s" if birthdays != 1 else ""
        lines.append(f"🎂 {birthdays} birthday task{plural} due or late.")
    if over_capacity:
        lines.append(f"⚠️ Over capacity by {over_capacity} min.")
    lines.append("Run /start-day when you're ready.")
    return "\n".join(lines)
