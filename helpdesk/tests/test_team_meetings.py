"""Internal meetings scheduled from the Meetings calendar (no ticket or task)."""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_to_date, get_datetime, now_datetime, nowdate

from helpdesk.api import calendar, meetings
from helpdesk.test_utils import (
    get_reminder_messages,
    make_meeting,
    make_project,
    make_tasky_user,
    make_ticket,
)

ORGANISER = ("organiser.team@team-meetings.example", "Anu Joseph")
COLLEAGUE = ("colleague.team@team-meetings.example", "Biju Mathew")
OTHER = ("other.team@team-meetings.example", "Cini Varghese")
MEETING_TYPE = "Weekly review"


class TeamMeetingCase(FrappeTestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, "Administrator")
        commit = patch.object(frappe.db, "commit")
        commit.start()
        self.addCleanup(commit.stop)
        mail = patch("frappe.sendmail")
        self.sendmail = mail.start()
        self.addCleanup(mail.stop)
        for person in (ORGANISER, COLLEAGUE, OTHER):
            make_tasky_user(*person)
            frappe.db.set_value("HD Agent", person[0], "is_active", 1)
        if not frappe.db.exists("HD Meeting Type", MEETING_TYPE):
            frappe.get_doc(
                {
                    "doctype": "HD Meeting Type",
                    "meeting_type": MEETING_TYPE,
                    "default_duration": 45,
                }
            ).insert(ignore_permissions=True)
        self.day = add_days(nowdate(), 2)
        # every team meeting is for a project its people can see
        self.meeting_project = make_project(
            "Team meetings",
            members=[(p[0], "Developer") for p in (ORGANISER, COLLEAGUE, OTHER)],
        ).name

    def at(self, hhmm: str) -> str:
        return f"{self.day} {hhmm}:00"

    def schedule(self, start="10:00", end="10:30", people=(COLLEAGUE,), **values):
        frappe.set_user(ORGANISER[0])
        try:
            return meetings.schedule_team_meeting(
                **{
                    "subject": "Sales review",
                    "starts_on": self.at(start),
                    "ends_on": self.at(end),
                    "attendees": json.dumps([p[0] for p in people]),
                    "meeting_type": MEETING_TYPE,
                    "agenda": "Go through the numbers",
                    "project": self.meeting_project,
                    **values,
                }
            )
        finally:
            frappe.set_user("Administrator")

    def people(self, start="10:00", end="10:30") -> dict:
        frappe.set_user(ORGANISER[0])
        try:
            rows = meetings.get_meeting_people(self.at(start), self.at(end))
        finally:
            frappe.set_user("Administrator")
        return {row["user"]: row for row in rows}


class TestScheduling(TeamMeetingCase):
    def test_an_internal_meeting_needs_no_ticket_and_no_teams(self):
        name = self.schedule()["name"]

        meeting = frappe.get_doc("HD Meeting", name)
        self.assertFalse(meeting.reference_doctype)
        self.assertFalse(meeting.reference_name)
        self.assertFalse(meeting.join_url)
        self.assertFalse(meeting.provider)
        self.assertEqual(meeting.meeting_type, MEETING_TYPE)
        self.assertEqual(meeting.scheduled_by, ORGANISER[0])
        self.assertEqual(meeting.organizer, ORGANISER[0])
        self.assertEqual([a.email for a in meeting.attendees], [COLLEAGUE[0]])

    def test_a_meeting_can_be_on_any_later_day(self):
        for day, start, end in (
            (add_days(nowdate(), 1), "00:00", "00:30"),
            (add_days(nowdate(), 1), "22:30", "23:30"),
            (add_days(nowdate(), 30), "09:00", "09:30"),
        ):
            self.day = day
            name = self.schedule(start=start, end=end)["name"]
            self.assertEqual(
                str(frappe.db.get_value("HD Meeting", name, "starts_on")),
                f"{day} {start}:00",
            )

    def test_a_past_date_or_an_hour_already_gone_is_refused(self):
        an_hour_ago = add_to_date(now_datetime(), hours=-1)
        for start in (
            f"{add_days(nowdate(), -3)} 09:00:00",
            f"{add_days(nowdate(), -1)} 23:30:00",
            str(an_hour_ago),
        ):
            with self.assertRaisesRegex(frappe.ValidationError, "in the past"):
                self.schedule(
                    starts_on=start,
                    ends_on=str(add_to_date(get_datetime(start), minutes=30)),
                )
        self.assertFalse(frappe.db.exists("HD Meeting", {"scheduled_by": ORGANISER[0]}))

    def test_a_start_a_few_minutes_back_is_let_through(self):
        # the form opens on the current minute and takes a moment to fill in
        start = add_to_date(now_datetime(), minutes=-(meetings.PAST_GRACE - 5))
        name = self.schedule(
            starts_on=str(start), ends_on=str(add_to_date(start, minutes=30))
        )["name"]
        self.assertTrue(frappe.db.exists("HD Meeting", name))

    def test_a_meeting_late_to_start_can_change_its_details_but_not_move_back(self):
        name = self.schedule()["name"]
        late = add_to_date(now_datetime(), hours=-1).replace(second=0, microsecond=0)
        frappe.db.set_value(
            "HD Meeting",
            name,
            {"starts_on": late, "ends_on": add_to_date(late, minutes=90)},
        )

        def edit(starts_on, ends_on, subject="Sales review"):
            frappe.set_user(ORGANISER[0])
            try:
                return meetings.update_team_meeting(
                    meeting=name,
                    subject=subject,
                    starts_on=str(starts_on),
                    ends_on=str(ends_on),
                    attendees=json.dumps([COLLEAGUE[0]]),
                    meeting_type=MEETING_TYPE,
                    agenda="Go through the numbers",
                )
            finally:
                frappe.set_user("Administrator")

        # same start: a new subject and a later end are fine
        edit(late, add_to_date(late, hours=2), subject="Sales review, part 2")
        self.assertEqual(
            frappe.db.get_value("HD Meeting", name, "subject"), "Sales review, part 2"
        )
        # moved to another time already gone: refused
        earlier = add_to_date(late, minutes=-30)
        with self.assertRaisesRegex(frappe.ValidationError, "in the past"):
            edit(earlier, add_to_date(earlier, minutes=30))
        # moved to later today or on: fine
        later = add_to_date(now_datetime(), hours=2).replace(second=0, microsecond=0)
        edit(later, add_to_date(later, minutes=30))
        self.assertEqual(frappe.db.get_value("HD Meeting", name, "starts_on"), later)

    def test_the_people_invited_are_notified_but_not_the_organiser(self):
        name = self.schedule()["name"]

        self.assertEqual(len(get_reminder_messages(COLLEAGUE[0], name)), 1)
        self.assertIn("Sales review", get_reminder_messages(COLLEAGUE[0], name)[0])
        self.assertEqual(get_reminder_messages(ORGANISER[0], name), [])

    def test_only_active_employees_can_be_invited(self):
        frappe.db.set_value("HD Agent", OTHER[0], "is_active", 0)

        self.assertNotIn(OTHER[0], self.people())
        with self.assertRaises(frappe.ValidationError):
            self.schedule(people=(OTHER,))

    def test_someone_already_in_a_meeting_cannot_be_added(self):
        self.schedule(start="10:00", end="11:00", people=(COLLEAGUE,))

        busy = self.people(start="10:30", end="11:30")[COLLEAGUE[0]]["busy"]
        self.assertEqual(busy["subject"], "Sales review")
        self.assertIsNone(self.people(start="10:30", end="11:30")[OTHER[0]]["busy"])
        with self.assertRaises(frappe.ValidationError):
            self.schedule(start="10:30", end="11:30", people=(OTHER, COLLEAGUE))

    def test_people_need_ten_minutes_after_a_meeting(self):
        self.schedule(start="10:00", end="11:00", people=(COLLEAGUE,))

        for start, end in (("11:00", "11:30"), ("11:09", "11:30")):
            self.assertTrue(self.people(start=start, end=end)[COLLEAGUE[0]]["busy"])
            with self.assertRaises(frappe.ValidationError):
                self.schedule(start=start, end=end, people=(COLLEAGUE,))

        self.assertIsNone(self.people(start="11:10", end="11:30")[COLLEAGUE[0]]["busy"])
        self.schedule(start="11:10", end="11:30", people=(COLLEAGUE,))

    def test_people_need_ten_minutes_before_a_meeting(self):
        self.schedule(start="10:00", end="11:00", people=(COLLEAGUE,))

        self.assertTrue(self.people(start="09:30", end="09:55")[COLLEAGUE[0]]["busy"])
        self.assertIsNone(self.people(start="09:20", end="09:50")[COLLEAGUE[0]]["busy"])
        self.schedule(start="09:20", end="09:50", people=(COLLEAGUE,))

    def test_a_meeting_from_a_ticket_also_makes_people_busy(self):
        ticket = make_ticket(subject="Report totals", raised_by=COLLEAGUE[0])
        make_meeting("HD Ticket", ticket.name, self.at("15:00"), [OTHER[0]])

        self.assertTrue(self.people(start="15:00", end="15:30")[OTHER[0]]["busy"])

    def test_a_cancelled_meeting_frees_its_people(self):
        name = self.schedule(start="10:00", end="11:00")["name"]
        frappe.set_user(ORGANISER[0])
        meetings.cancel_meeting(name, "Moved to Friday")
        frappe.set_user("Administrator")

        self.assertEqual(frappe.db.get_value("HD Meeting", name, "status"), "Cancelled")
        self.assertIsNone(self.people()[COLLEAGUE[0]]["busy"])
        cancelled = [
            m for m in get_reminder_messages(COLLEAGUE[0], name) if "cancelled" in m
        ]
        self.assertEqual(len(cancelled), 1)
        self.assertIn("Moved to Friday", cancelled[0])

    def test_bad_times_and_types_are_rejected(self):
        for start, end in (("11:00", "10:00"), ("10:00", "10:02")):
            with self.assertRaises(frappe.ValidationError):
                self.schedule(start=start, end=end)
        frappe.db.set_value("HD Meeting Type", MEETING_TYPE, "disabled", 1)
        with self.assertRaises(frappe.ValidationError):
            self.schedule()
        with self.assertRaises(frappe.ValidationError):
            self.schedule(meeting_type="No such type")
        for missing in (None, ""):
            with self.assertRaises(frappe.ValidationError):
                self.schedule(meeting_type=missing)


class TestMeetingEmails(TeamMeetingCase):
    def test_the_people_invited_get_an_invitation_email(self):
        name = self.schedule(people=(COLLEAGUE, OTHER), agenda="Q3 numbers")["name"]

        self.sendmail.assert_called_once()
        mail = self.sendmail.call_args.kwargs
        self.assertEqual(mail["recipients"], [COLLEAGUE[0], OTHER[0]])
        self.assertIn("Sales review", mail["subject"])
        self.assertIn("Q3 numbers", mail["message"])
        self.assertIn(COLLEAGUE[1], mail["message"])
        self.assertEqual(mail["reference_name"], name)
        # sent as the meeting is saved, not when the email queue next runs
        self.assertTrue(mail["now"])

    def test_a_meeting_link_typed_in_is_sent_in_the_invitation(self):
        link = "https://meet.google.com/abc-defg-hij"
        name = self.schedule(meeting_link=f"  {link} ")["name"]

        meeting = frappe.get_doc("HD Meeting", name)
        self.assertEqual(meeting.join_url, link)
        self.assertFalse(meeting.provider)
        self.assertIn(f'href="{link}"', self.sendmail.call_args.kwargs["message"])

    def test_a_meeting_link_must_be_a_web_address(self):
        for bad in ("meet.google.com/abc", "javascript:alert(1)", "ftp://x.example"):
            with self.assertRaises(frappe.ValidationError):
                self.schedule(meeting_link=bad)

    def test_the_reminder_gives_the_meeting_link(self):
        link = "https://zoom.us/j/123456789"
        name = self.schedule(meeting_link=link)["name"]
        self.sendmail.reset_mock()

        frappe.get_doc("HD Meeting", name).send_reminder()

        self.assertIn(link, self.sendmail.call_args.kwargs["message"])
        self.assertTrue(
            any(link in m for m in get_reminder_messages(COLLEAGUE[0], name))
        )

    def test_the_organiser_alone_gets_no_email(self):
        self.schedule(people=(ORGANISER,))

        self.sendmail.assert_not_called()

    def test_cancelling_emails_the_people_invited_with_the_reason(self):
        name = self.schedule()["name"]
        self.sendmail.reset_mock()
        frappe.set_user(ORGANISER[0])
        meetings.cancel_meeting(name, "Moved to Friday")
        frappe.set_user("Administrator")

        self.sendmail.assert_called_once()
        mail = self.sendmail.call_args.kwargs
        self.assertEqual(mail["recipients"], [COLLEAGUE[0]])
        self.assertIn("cancelled", mail["subject"])
        self.assertIn("Moved to Friday", mail["message"])

    def test_a_meeting_cannot_be_cancelled_without_a_reason(self):
        name = self.schedule()["name"]
        frappe.set_user(ORGANISER[0])
        try:
            for reason in (None, "   "):
                with self.assertRaises(frappe.ValidationError):
                    meetings.cancel_meeting(name, reason)
        finally:
            frappe.set_user("Administrator")

        self.assertEqual(frappe.db.get_value("HD Meeting", name, "status"), "Scheduled")

    def test_the_notification_does_not_send_a_second_email(self):
        name = self.schedule()["name"]

        self.assertEqual(len(get_reminder_messages(COLLEAGUE[0], name)), 1)
        self.sendmail.assert_called_once()

    def test_a_teams_meeting_is_left_to_outlook(self):
        ticket = make_ticket(subject="Report totals", raised_by=COLLEAGUE[0])
        meeting = make_meeting("HD Ticket", ticket.name, self.at("15:00"), [OTHER[0]])

        meeting.email_attendees("Invitation", "Hello")

        self.sendmail.assert_not_called()


class TestMeetingCalendar(TeamMeetingCase):
    def test_the_calendar_shows_meetings_with_their_people(self):
        name = self.schedule()["name"]
        frappe.set_user(COLLEAGUE[0])
        data = calendar.get_calendar(self.day, self.day)
        frappe.set_user("Administrator")

        [meeting] = [m for m in data["meetings"] if m["name"] == name]
        self.assertEqual(meeting["meeting_type"], MEETING_TYPE)
        self.assertEqual(meeting["attendees"], [COLLEAGUE[1]])
        # only the organiser (or a manager) can cancel it
        self.assertFalse(meeting["can_cancel"])


class TestMeetingType(FrappeTestCase):
    def test_length_must_be_a_real_meeting_length(self):
        doc = frappe.get_doc(
            {
                "doctype": "HD Meeting Type",
                "meeting_type": "Too long",
                "default_duration": 9 * 60,
            }
        )
        with self.assertRaises(frappe.ValidationError):
            doc.insert(ignore_permissions=True)


class TestDeletingMeetingType(TeamMeetingCase):
    def make_type(self, name: str):
        return frappe.get_doc(
            {"doctype": "HD Meeting Type", "meeting_type": name, "default_duration": 30}
        ).insert(ignore_permissions=True)

    def test_a_type_no_meeting_uses_can_be_deleted(self):
        self.make_type("Unused type")

        frappe.delete_doc("HD Meeting Type", "Unused type")

        self.assertFalse(frappe.db.exists("HD Meeting Type", "Unused type"))

    def test_a_type_in_use_is_kept_and_says_turn_it_off(self):
        self.schedule()

        with self.assertRaises(frappe.LinkExistsError) as raised:
            frappe.delete_doc("HD Meeting Type", MEETING_TYPE)

        self.assertIn("Turn it off", str(raised.exception))
        self.assertTrue(frappe.db.exists("HD Meeting Type", MEETING_TYPE))

    def test_an_agent_cannot_delete_a_type(self):
        self.make_type("Agents keep out")
        frappe.set_user(COLLEAGUE[0])
        try:
            with self.assertRaises(frappe.PermissionError):
                frappe.delete_doc("HD Meeting Type", "Agents keep out")
        finally:
            frappe.set_user("Administrator")
