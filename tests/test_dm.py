from jeeves.dm import render_dm
from tests.factories import TODAY, make_task


def test_dm_mentions_focus_time_first_must_do_and_queue():
    text = render_dm(TODAY, 150, make_task(title="Write quarterly report"), 2, 0)
    assert "2h30" in text
    assert "Write quarterly report" in text
    assert "2 decisions waiting" in text
    assert "Run /start-day" in text


def test_dm_flags_over_capacity_and_handles_empty_plan():
    text = render_dm(TODAY, 60, None, 1, 45)
    assert "Over capacity by 45 min" in text
    assert "1 decision waiting" in text


def test_dm_hides_confidential_title():
    text = render_dm(TODAY, 60, make_task(title="Hire CRO", confidential=True), 0, 0)
    assert "Hire CRO" not in text
    assert "(confidential)" in text


def test_dm_counts_birthday_tasks():
    assert "🎂 2 birthday tasks due or late." in render_dm(TODAY, 60, None, 0, 0, 2)
    assert "birthday" not in render_dm(TODAY, 60, None, 0, 0)


def test_dm_says_when_there_is_no_focus_time():
    text = render_dm(TODAY, 0, None, 0, 0, no_focus=True)
    assert "No focus time today." in text


def test_dm_counts_birthday_messages_separately():
    text = render_dm(TODAY, 60, None, 0, 0, birthday_messages=2)
    assert "🎂 2 birthday messages to send." in text
    assert "birthday task" not in text
    assert "1 birthday message to send." in render_dm(
        TODAY, 60, None, 0, 0, birthday_messages=1
    )


def test_dm_names_the_big_and_hides_a_confidential_title():
    text = render_dm(
        TODAY,
        150,
        make_task(title="Write plan"),
        0,
        0,
        big=make_task(title="Write plan"),
    )
    assert "Big today: Write plan" in text
    assert "First must-do" not in text
    secret = make_task(title="Secret task", confidential=True)
    hidden = render_dm(TODAY, 150, secret, 0, 0, big=secret)
    assert "Secret task" not in hidden
    assert "Big today: (confidential)" in hidden
