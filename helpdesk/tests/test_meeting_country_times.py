"""Meetings in each person's own country's time (docs/meetings.md, "Country times")."""

import json

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from helpdesk import country_time
from helpdesk.api import meetings
from helpdesk.helpdesk.doctype.hd_meeting.hd_meeting import send_reminders
from helpdesk.test_utils import get_reminder_messages
from helpdesk.tests.test_team_meetings import (
    COLLEAGUE,
    ORGANISER,
    OTHER,
    TeamMeetingCase,
)

DUBAI = "Asia/Dubai"
UAE = "United Arab Emirates time"


class TestCountryTimes(TeamMeetingCase):
    def setUp(self):
        super().setUp()
        self.set_site_zone("Asia/Kolkata")
        for person in (ORGANISER, COLLEAGUE, OTHER):
            frappe.db.set_value("User", person[0], "time_zone", "Asia/Kolkata")

    def set_site_zone(self, zone):
        frappe.db.set_single_value("System Settings", "time_zone", zone)
        frappe.clear_document_cache("System Settings", "System Settings")
        frappe.local.system_settings = None
        self.addCleanup(setattr, frappe.local, "system_settings", None)
        self.assertEqual(frappe.utils.get_system_timezone(), zone)

    def mails(self) -> dict:
        return {
            email: call.kwargs
            for call in self.sendmail.call_args_list
            for email in call.kwargs["recipients"]
        }

    def notes(self, person, meeting) -> str:
        return " ".join(get_reminder_messages(person[0], meeting))

    def test_everyone_is_told_the_time_in_their_own_country(self):
        frappe.db.set_value("User", OTHER[0], "time_zone", DUBAI)
        name = self.schedule("15:00", "15:30", people=(COLLEAGUE, OTHER))["name"]

        mails = self.mails()
        self.assertIn("3:00 PM – 3:30 PM", mails[COLLEAGUE[0]]["subject"])
        self.assertNotIn("time)", mails[COLLEAGUE[0]]["subject"])
        for text in (
            mails[OTHER[0]]["subject"],
            mails[OTHER[0]]["message"],
            self.notes(OTHER, name),
        ):
            self.assertIn(f"1:30 PM – 2:00 PM ({UAE})", text)
            self.assertNotIn("3:00 PM", text)
        self.assertIn("3:00 PM – 3:30 PM", self.notes(COLLEAGUE, name))

    def test_a_country_picked_for_someone_goes_before_their_profile(self):
        name = self.schedule(
            "15:00", "15:30", attendee_time_zones=json.dumps({COLLEAGUE[0]: DUBAI})
        )["name"]
        self.assertIn(f"1:30 PM – 2:00 PM ({UAE})", self.notes(COLLEAGUE, name))
        [person] = meetings.get_meeting(name)["attendees"]
        self.assertEqual(
            (person["time_zone"], person["country"]), (DUBAI, "United Arab Emirates")
        )

    def test_a_meeting_picked_in_another_country_says_whose_time_it_is(self):
        name = self.schedule("15:00", "15:30", time_zone=DUBAI)["name"]
        self.assertIn("3:00 PM – 3:30 PM (India time)", self.notes(COLLEAGUE, name))
        detail = meetings.get_meeting(name)
        self.assertEqual(detail["country"], "United Arab Emirates")
        self.assertEqual(
            get_datetime(detail["starts_on"]), get_datetime(self.at("15:00"))
        )

    def test_the_date_is_the_persons_own_too(self):
        frappe.db.set_value("User", COLLEAGUE[0], "time_zone", "America/New_York")
        name = self.schedule("02:00", "02:30")["name"]
        the_day_before = get_datetime(
            self.at("02:00")
        ) - frappe.utils.datetime.timedelta(days=1)
        self.assertIn(the_day_before.strftime("%a %-d %b"), self.notes(COLLEAGUE, name))

    def test_the_reminder_comes_on_time_and_in_their_time(self):
        frappe.db.set_single_value("HD Meeting Settings", "reminder_minutes", 10)
        frappe.db.set_value("User", OTHER[0], "time_zone", DUBAI)
        name = self.schedule(people=(COLLEAGUE, OTHER))["name"]
        start = add_to_date(now_datetime(), minutes=5).replace(second=0, microsecond=0)
        frappe.db.set_value(
            "HD Meeting",
            name,
            {"starts_on": start, "ends_on": add_to_date(start, minutes=30)},
        )
        self.sendmail.reset_mock()

        send_reminders()
        send_reminders()

        for person, zone in ((COLLEAGUE, None), (OTHER, DUBAI), (ORGANISER, None)):
            at = frappe.utils.format_datetime(
                country_time.in_zone(start, zone), "h:mm a"
            )
            sent = [
                call.kwargs["subject"]
                for call in self.sendmail.call_args_list
                if person[0] in call.kwargs["recipients"]
            ]
            self.assertEqual(len(sent), 1, sent)
            self.assertIn(f"at {at}", sent[0])
            self.assertIn(f"at {at}", self.notes(person, name))

    def test_moving_and_cancelling_tell_each_their_time(self):
        frappe.db.set_value("User", OTHER[0], "time_zone", DUBAI)
        name = self.schedule(people=(COLLEAGUE, OTHER))["name"]
        self.sendmail.reset_mock()
        frappe.set_user(ORGANISER[0])
        meetings.update_team_meeting(
            meeting=name,
            subject="Sales review",
            starts_on=self.at("16:00"),
            ends_on=self.at("16:30"),
            attendees=json.dumps([COLLEAGUE[0], OTHER[0]]),
            meeting_type="Weekly review",
            agenda="Go through the numbers",
        )
        self.assertIn("2:30 PM – 3:00 PM", self.mails()[OTHER[0]]["subject"])
        self.assertIn("4:00 PM – 4:30 PM", self.mails()[COLLEAGUE[0]]["subject"])
        self.sendmail.reset_mock()
        meetings.cancel_meeting(name, "Client away")
        self.assertIn("2:30 PM – 3:00 PM", self.mails()[OTHER[0]]["subject"])
        self.assertIn("4:00 PM – 4:30 PM", self.mails()[COLLEAGUE[0]]["subject"])

    def test_an_edit_that_names_no_countries_keeps_them(self):
        name = self.schedule(
            time_zone=DUBAI, attendee_time_zones={COLLEAGUE[0]: DUBAI}
        )["name"]
        values = {
            "meeting": name,
            "subject": "Sales review",
            "starts_on": self.at("10:00"),
            "ends_on": self.at("10:30"),
            "attendees": json.dumps([COLLEAGUE[0]]),
            "meeting_type": "Weekly review",
            "agenda": "Go through the numbers",
        }
        frappe.set_user(ORGANISER[0])
        meetings.update_team_meeting(**values)
        doc = frappe.get_doc("HD Meeting", name)
        self.assertEqual((doc.time_zone, doc.attendees[0].time_zone), (DUBAI, DUBAI))
        meetings.update_team_meeting(**values, attendee_time_zones={})
        doc.reload()
        self.assertFalse(doc.attendees[0].time_zone)

    def test_an_unknown_time_zone_is_refused(self):
        for values in (
            {"time_zone": "Mars/Base"},
            {"attendee_time_zones": {COLLEAGUE[0]: "Mars/Base"}},
        ):
            with self.assertRaisesRegex(frappe.ValidationError, "Pick a country"):
                self.schedule(**values)

    def test_the_countries_offered(self):
        frappe.db.set_value("User", ORGANISER[0], "time_zone", "Asia/Calcutta")
        frappe.set_user(ORGANISER[0])
        answer = country_time.get_country_times()
        names = {o["value"]: o["label"] for o in answer["options"]}
        self.assertEqual(answer["mine"], "Asia/Kolkata")
        self.assertEqual(names["Asia/Kolkata"], "India")
        self.assertNotIn("Asia/Calcutta", names)
        self.assertEqual(names[DUBAI], "United Arab Emirates")
        self.assertEqual(names["America/New_York"], "United States (New York)")
        self.assertEqual(names["Europe/London"], "United Kingdom")
        row = next(
            p
            for p in meetings.get_meeting_people(self.at("10:00"), self.at("10:30"))
            if p["user"] == ORGANISER[0]
        )
        self.assertEqual(row["time_zone"], "Asia/Kolkata")
