"""The Meetings page: assign or request, follow-ups, start and stop, minutes, the
organizer's reminders and the board's cards and filters (docs/meetings.md)."""

import json
from unittest.mock import patch

import frappe
from frappe.utils import add_to_date, now_datetime, nowdate

from helpdesk.api import meetings
from helpdesk.helpdesk.doctype.hd_meeting.hd_meeting import send_reminders
from helpdesk.test_utils import (
    create_customer,
    get_reminder_messages,
    make_lead_copy,
    make_project,
)
from helpdesk.tests.test_team_meetings import (
    COLLEAGUE,
    MEETING_TYPE,
    ORGANISER,
    OTHER,
    TeamMeetingCase,
)

ACTIONS = [
    {
        "action": "Share the operations flow chart",
        "responsible": "Arun, Strategic Manager",
        "deadline": "2026-12-01",
    },
    {
        "action": "Share the earlier emails",
        "responsible": "Arun, Strategic Manager",
        "deadline": "2026-12-01",
    },
    {
        "action": "Review the proposal",
        "responsible": "Client",
        "deadline": "2026-12-04",
    },
]


class BoardCase(TeamMeetingCase):
    def setUp(self):
        super().setUp()
        # every action item is in a project (meeting_tasks)
        self.project = make_project(
            "Meeting actions",
            members=[(p[0], "Developer") for p in (ORGANISER, COLLEAGUE, OTHER)],
        ).name

    def actions(self, rows=ACTIONS) -> list[dict]:
        """`rows` as the minutes form sends them, each in the test project."""
        return [{**row, "project": self.project} for row in rows]

    def as_user(self, user: str, fn, *args, **kwargs):
        frappe.set_user(user)
        try:
            return fn(*args, **kwargs)
        finally:
            frappe.set_user("Administrator")

    def move(self, name: str, starts_on, ends_on):
        frappe.db.set_value(
            "HD Meeting", name, {"starts_on": starts_on, "ends_on": ends_on}
        )

    def started(self, **values) -> str:
        """A meeting under way now, started by the organiser."""
        name = self.schedule(**values)["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.as_user(ORGANISER[0], meetings.start_meeting, name)
        return name

    def busy_now(self, user: str) -> bool:
        now = now_datetime()
        people = self.as_user(
            ORGANISER[0],
            meetings.get_meeting_people,
            str(add_to_date(now, minutes=1)),
            str(add_to_date(now, minutes=30)),
        )
        return bool(next(p for p in people if p["user"] == user)["busy"])

    def board(self, user=ORGANISER[0], **params) -> dict:
        return self.as_user(user, meetings.get_meeting_board, **params)


class TestAssignOrRequest(BoardCase):
    def test_each_person_is_told_whether_they_are_assigned_or_requested(self):
        name = self.schedule(requested=json.dumps([OTHER[0]]))["name"]

        meeting = frappe.get_doc("HD Meeting", name)
        roles = {a.email: (a.role, a.response) for a in meeting.attendees}
        self.assertEqual(roles[COLLEAGUE[0]], ("Assigned", ""))
        self.assertEqual(roles[OTHER[0]], ("Requested", "No reply"))
        self.assertIn("assigned you", get_reminder_messages(COLLEAGUE[0], name)[0])
        self.assertIn("requested you", get_reminder_messages(OTHER[0], name)[0])
        mails = {
            tuple(c.kwargs["recipients"]): c.kwargs["subject"]
            for c in self.sendmail.call_args_list
        }
        self.assertTrue(mails[(COLLEAGUE[0],)].startswith("Meeting assigned"))
        self.assertTrue(mails[(OTHER[0],)].startswith("Meeting request"))

    def test_outlook_saying_no_reply_keeps_an_answer_given_here(self):
        name = self.schedule(requested=json.dumps([OTHER[0]]))["name"]
        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Accepted")

        def outlook(other: str) -> list[dict]:
            return [
                {
                    "emailAddress": {"address": email},
                    "status": {"response": response},
                }
                for email, response in ((COLLEAGUE[0], "none"), (OTHER[0], other))
            ]

        meeting = frappe.get_doc("HD Meeting", name)
        self.assertFalse(meeting.take_replies(outlook("none")))
        self.assertFalse(meeting.take_replies(outlook("notResponded")))
        responses = {a.email: a.response for a in meeting.attendees}
        self.assertEqual(responses[OTHER[0]], "Accepted")
        # a real answer in Outlook still counts
        self.assertTrue(meeting.take_replies(outlook("declined")))
        responses = {a.email: a.response for a in meeting.attendees}
        self.assertEqual(responses[OTHER[0]], "Declined")

    def test_someone_both_assigned_and_requested_is_assigned(self):
        name = self.schedule(requested=json.dumps([COLLEAGUE[0]]))["name"]

        [row] = frappe.get_doc("HD Meeting", name).attendees
        self.assertEqual(row.role, "Assigned")

    def test_a_requested_person_is_busy_only_once_they_accept(self):
        name = self.schedule(people=(), requested=json.dumps([OTHER[0]]))["name"]
        self.assertIsNone(self.people()[OTHER[0]]["busy"])

        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Accepted")
        self.assertTrue(self.people()[OTHER[0]]["busy"])
        self.assertTrue(
            any("approved" in m for m in get_reminder_messages(ORGANISER[0], name))
        )

        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Declined")
        self.assertIsNone(self.people()[OTHER[0]]["busy"])

    def test_accepting_a_clashing_meeting_is_refused(self):
        name = self.schedule(people=(), requested=json.dumps([OTHER[0]]))["name"]
        self.schedule(start="10:15", end="10:45", people=(OTHER,))

        with self.assertRaises(frappe.ValidationError):
            self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Accepted")

    def test_only_the_requested_can_answer(self):
        name = self.schedule()["name"]

        with self.assertRaises(frappe.ValidationError):
            self.as_user(COLLEAGUE[0], meetings.respond_to_meeting, name, "Declined")


class TestRequests(BoardCase):
    def now_with_request(self) -> str:
        """A meeting under way now's time, with OTHER requested and not answering."""
        name = self.schedule(requested=json.dumps([OTHER[0]]))["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        return name

    def person(self, detail: dict, email: str) -> tuple:
        row = next(p for p in detail["attendees"] if p["email"] == email)
        return row["response"], row["answered_by_admin"]

    def test_a_meeting_waits_for_every_request_before_it_starts(self):
        name = self.now_with_request()

        detail = self.as_user(ORGANISER[0], meetings.get_meeting, name)
        self.assertFalse(detail["can_start"])
        self.assertEqual(detail["waiting_for"], [OTHER[1]])
        self.assertFalse(detail["can_answer_for_others"])
        [row] = self.board(view="all")["meetings"]
        self.assertFalse(row["can_start"])
        self.assertEqual(row["waiting_for"], [OTHER[1]])
        with self.assertRaises(frappe.ValidationError):
            self.as_user(ORGANISER[0], meetings.start_meeting, name)

        # rejecting is an answer too
        detail = self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Declined")
        self.assertEqual(self.person(detail, OTHER[0]), ("Declined", False))
        self.assertTrue(
            any("rejected" in m for m in get_reminder_messages(ORGANISER[0], name))
        )
        detail = self.as_user(ORGANISER[0], meetings.get_meeting, name)
        self.assertTrue(detail["can_start"])
        self.assertEqual(detail["waiting_for"], [])
        self.as_user(ORGANISER[0], meetings.start_meeting, name)

    def test_a_meetings_admin_answers_for_someone_who_hasnt(self):
        meetings.ensure_role()
        name = self.now_with_request()
        frappe.get_doc("User", COLLEAGUE[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)

        # only a Meetings Admin
        with self.assertRaises(frappe.PermissionError):
            self.as_user(
                ORGANISER[0], meetings.respond_as_admin, name, OTHER[0], "Accepted"
            )
        self.assertTrue(
            self.as_user(COLLEAGUE[0], meetings.get_meeting, name)[
                "can_answer_for_others"
            ]
        )
        detail = self.as_user(
            COLLEAGUE[0], meetings.respond_as_admin, name, OTHER[0], "Accepted"
        )
        self.assertEqual(self.person(detail, OTHER[0]), ("Accepted", True))
        self.assertEqual(detail["waiting_for"], [])
        self.assertTrue(
            any(
                "for you as Meetings Admin" in m
                for m in get_reminder_messages(OTHER[0], name)
            )
        )
        self.assertTrue(
            any(
                "as Meetings Admin" in m
                for m in get_reminder_messages(ORGANISER[0], name)
            )
        )
        # approved by the admin, they are in it: busy then
        self.assertTrue(self.busy_now(OTHER[0]))
        # once answered, not again; and only for someone requested
        with self.assertRaises(frappe.ValidationError):
            self.as_user(
                COLLEAGUE[0], meetings.respond_as_admin, name, OTHER[0], "Declined"
            )
        with self.assertRaises(frappe.ValidationError):
            self.as_user(
                COLLEAGUE[0], meetings.respond_as_admin, name, COLLEAGUE[0], "Accepted"
            )
        # their own answer replaces it, and is no longer the admin's
        detail = self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Declined")
        self.assertEqual(self.person(detail, OTHER[0]), ("Declined", False))
        self.assertTrue(
            self.as_user(ORGANISER[0], meetings.start_meeting, name)["started_at"]
        )


class TestClientAndAgenda(BoardCase):
    def test_the_client_is_a_customer_a_lead_or_a_name(self):
        create_customer("Board Customer Ltd")
        make_lead_copy("CRM-LEAD-BOARD-1", "Green Bio Products", "Sajith Nair")

        by_customer = self.schedule(customer="Board Customer Ltd")["name"]
        typed = self.schedule(start="12:00", end="12:30", client="  Walk-in Traders ")[
            "name"
        ]
        with (
            patch("helpdesk.lead_mirror_read.ready", return_value=True),
            patch("helpdesk.lead_mirror_read.scope_of", return_value={"all": True}),
        ):
            by_lead = self.schedule(
                start="14:00", end="14:30", lead="CRM-LEAD-BOARD-1"
            )["name"]
            found = self.as_user(ORGANISER[0], meetings.search_clients, "green")

        self.assertEqual(
            [
                frappe.db.get_value("HD Meeting", name, "client")
                for name in (by_customer, typed, by_lead)
            ],
            ["Board Customer Ltd", "Walk-in Traders", "Green Bio Products"],
        )
        self.assertEqual(
            found["leads"],
            [
                {
                    "name": "CRM-LEAD-BOARD-1",
                    "label": "Green Bio Products",
                    "contact": "Sajith Nair",
                }
            ],
        )

    def test_a_client_added_by_name_is_offered_again(self):
        create_customer("Board Customer Ltd")
        self.schedule(client="Walk-in Traders")
        self.schedule(start="12:00", end="12:30", client="walk-in traders")
        # a typed name a customer has is the customer's
        self.schedule(start="14:00", end="14:30", client="Board Customer Ltd")

        # anyone scheduling sees it, not only who added it
        found = self.as_user(OTHER[0], meetings.search_clients, "")
        self.assertEqual(found["others"], ["Walk-in Traders"])
        self.assertEqual(
            self.as_user(OTHER[0], meetings.search_clients, "walk")["others"],
            ["Walk-in Traders"],
        )
        self.assertEqual(
            self.as_user(OTHER[0], meetings.search_clients, "zeta")["others"], []
        )

    def test_a_lead_outside_my_copy_is_refused(self):
        make_lead_copy("CRM-LEAD-BOARD-2", "Hidden Traders")

        with self.assertRaises(frappe.ValidationError):
            self.schedule(lead="CRM-LEAD-BOARD-2")

    def test_leads_come_from_the_copy_even_when_it_no_longer_syncs(self):
        make_lead_copy("CRM-LEAD-BOARD-3", "Mine Traders", lead_owner=ORGANISER[0])
        make_lead_copy("CRM-LEAD-BOARD-4", "Others Traders", lead_owner=COLLEAGUE[0])

        mine = self.as_user(ORGANISER[0], meetings.search_clients, "traders")
        every = self.as_user("Administrator", meetings.search_clients, "traders")

        # without a scope from a sync: the leads I own (or am assigned to)
        self.assertEqual([lead["label"] for lead in mine["leads"]], ["Mine Traders"])
        # a manager sees every lead
        self.assertEqual(
            [lead["label"] for lead in every["leads"]],
            ["Mine Traders", "Others Traders"],
        )

    def test_a_meeting_needs_an_agenda(self):
        for agenda in ("", "   "):
            with self.assertRaises(frappe.ValidationError):
                self.schedule(agenda=agenda)

    def test_a_follow_up_takes_the_earlier_action_items_as_its_agenda(self):
        first = self.started()
        self.as_user(
            ORGANISER[0],
            meetings.save_minutes,
            first,
            json.dumps(
                {
                    "agenda": "Proposal",
                    "attendees": [{"full_name": "Anu Joseph"}],
                    "action_items": self.actions(),
                }
            ),
        )

        follow_up = self.schedule(
            start="15:00", end="15:30", agenda="", parent_meeting=first
        )["name"]

        meeting = frappe.get_doc("HD Meeting", follow_up)
        self.assertEqual(meeting.parent_meeting, first)
        self.assertEqual(
            meeting.agenda.splitlines(),
            [
                "• Share the operations flow chart (Arun, Strategic Manager, by 1 Dec 2026)",
                "• Share the earlier emails (Arun, Strategic Manager, by 1 Dec 2026)",
                "• Review the proposal (Client, by 4 Dec 2026)",
            ],
        )
        # a written agenda is kept as it is
        written = self.schedule(
            start="16:00", end="16:30", agenda="Only pricing", parent_meeting=first
        )["name"]
        self.assertEqual(
            frappe.db.get_value("HD Meeting", written, "agenda"), "Only pricing"
        )

    def test_a_follow_up_of_a_meeting_without_minutes_needs_an_agenda(self):
        first = self.schedule()["name"]

        with self.assertRaises(frappe.ValidationError):
            self.schedule(start="15:00", end="15:30", agenda="", parent_meeting=first)

    def test_only_those_who_see_the_minutes_get_the_earlier_action_items(self):
        # OTHER was asked and rejected: invited, but not in the meeting
        first = self.schedule(requested=json.dumps([OTHER[0]]))["name"]
        self.as_user(OTHER[0], meetings.respond_to_meeting, first, "Declined")
        now = now_datetime()
        self.move(first, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.as_user(ORGANISER[0], meetings.start_meeting, first)
        self.as_user(
            ORGANISER[0],
            meetings.save_minutes,
            first,
            json.dumps(
                {
                    "agenda": "Proposal",
                    "attendees": [{"full_name": "Anu Joseph"}],
                    "action_items": self.actions(),
                }
            ),
        )

        self.assertTrue(self.as_user(ORGANISER[0], meetings.get_parent_agenda, first))
        # the colleague in the meeting sees its minutes, so its action items too
        self.assertTrue(self.as_user(COLLEAGUE[0], meetings.get_parent_agenda, first))
        # someone who may open it but not its minutes doesn't
        self.assertEqual(self.as_user(OTHER[0], meetings.get_parent_agenda, first), "")
        with self.assertRaises(frappe.ValidationError):
            self.as_user(
                OTHER[0],
                meetings.schedule_team_meeting,
                subject="Follow-up",
                starts_on=self.at("15:00"),
                ends_on=self.at("15:30"),
                attendees=json.dumps([COLLEAGUE[0]]),
                meeting_type=MEETING_TYPE,
                agenda="",
                parent_meeting=first,
            )


class TestStartAndStop(BoardCase):
    def test_only_the_organiser_starts_and_stops(self):
        name = self.schedule()["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=10), add_to_date(now, minutes=40))

        with self.assertRaises(frappe.PermissionError):
            self.as_user(COLLEAGUE[0], meetings.start_meeting, name)
        detail = self.as_user(ORGANISER[0], meetings.start_meeting, name)
        self.assertEqual(detail["status"], "In Progress")
        self.assertTrue(detail["started_at"])

        with self.assertRaises(frappe.PermissionError):
            self.as_user(COLLEAGUE[0], meetings.stop_meeting, name)
        detail = self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        self.assertEqual(detail["status"], "Completed")
        self.assertTrue(detail["completed_at"])

    def test_a_meeting_cannot_start_long_before_its_time(self):
        name = self.schedule()["name"]

        with self.assertRaises(frappe.ValidationError):
            self.as_user(ORGANISER[0], meetings.start_meeting, name)
        self.assertFalse(
            self.as_user(ORGANISER[0], meetings.get_meeting, name)["can_start"]
        )

    def test_a_meeting_running_over_keeps_its_people_until_it_is_stopped(self):
        name = self.started()
        now = now_datetime()
        self.move(name, add_to_date(now, hours=-2), add_to_date(now, hours=-1))

        self.assertTrue(self.busy_now(COLLEAGUE[0]))
        # but not for a meeting later on: it will have stopped by then
        self.assertIsNone(self.people()[COLLEAGUE[0]]["busy"])

        self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        self.assertFalse(self.busy_now(COLLEAGUE[0]))

    def test_a_started_meeting_is_cancelled_not_deleted(self):
        name = self.started()
        detail = self.as_user(ORGANISER[0], meetings.get_meeting, name)
        self.assertEqual((detail["can_cancel"], detail["can_delete"]), (True, False))

        with self.assertRaises(frappe.ValidationError):
            self.as_user(ORGANISER[0], meetings.delete_meeting, name)
        self.as_user(ORGANISER[0], meetings.cancel_meeting, name, "Client left early")

        self.assertEqual(frappe.db.get_value("HD Meeting", name, "status"), "Cancelled")
        # everyone in it is free again
        self.assertFalse(self.busy_now(COLLEAGUE[0]))

    def test_a_completed_meeting_is_neither_cancelled_nor_deleted(self):
        name = self.started()
        self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        detail = self.as_user(ORGANISER[0], meetings.get_meeting, name)
        self.assertEqual((detail["can_cancel"], detail["can_delete"]), (False, False))

        with self.assertRaises(frappe.ValidationError):
            self.as_user(ORGANISER[0], meetings.cancel_meeting, name, "Too late")
        with self.assertRaises(frappe.ValidationError):
            self.as_user(ORGANISER[0], meetings.delete_meeting, name)
        self.assertEqual(frappe.db.get_value("HD Meeting", name, "status"), "Completed")


class TestDeleteMeeting(BoardCase):
    def test_the_organiser_deletes_a_meeting_not_yet_started(self):
        name = self.schedule()["name"]
        follow_up = self.schedule(
            start="15:00", end="15:30", parent_meeting=name, agenda="More"
        )["name"]
        self.assertTrue(get_reminder_messages(COLLEAGUE[0], name))
        detail = self.as_user(ORGANISER[0], meetings.get_meeting, name)
        self.assertEqual((detail["can_cancel"], detail["can_delete"]), (True, True))
        self.sendmail.reset_mock()

        self.as_user(ORGANISER[0], meetings.delete_meeting, name)

        self.assertFalse(frappe.db.exists("HD Meeting", name))
        # the follow-up stays, following nothing; no note opens the deleted meeting
        self.assertIsNone(
            frappe.db.get_value("HD Meeting", follow_up, "parent_meeting")
        )
        self.assertEqual(get_reminder_messages(COLLEAGUE[0], name), [])
        # the people in it are emailed
        mail = self.sendmail.call_args.kwargs
        self.assertIn("Meeting deleted", mail["subject"])
        self.assertIn(COLLEAGUE[0], mail["recipients"])
        # and are free then again
        self.assertNotIn(
            COLLEAGUE[0], [u for u, p in self.people().items() if p["busy"]]
        )

    def test_only_the_organiser_or_a_meetings_admin_deletes(self):
        name = self.schedule()["name"]
        frappe.get_doc("User", OTHER[0]).add_roles("Agent Manager")

        # the people in it, and managers, may not
        for user in (COLLEAGUE[0], OTHER[0]):
            with self.assertRaises(frappe.PermissionError):
                self.as_user(user, meetings.delete_meeting, name)
        self.assertFalse(
            self.as_user(OTHER[0], meetings.get_meeting, name)["can_delete"]
        )

        meetings.ensure_role()
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)
        self.assertTrue(
            self.as_user(OTHER[0], meetings.get_meeting, name)["can_delete"]
        )
        self.as_user(OTHER[0], meetings.delete_meeting, name)
        self.assertFalse(frappe.db.exists("HD Meeting", name))


class TestMinutes(BoardCase):
    def minutes(self, **values) -> dict:
        return {
            "agenda": "To discuss the proposed ERP",
            "next_meeting": "",
            "attendees": [
                {
                    "full_name": "Anu Joseph",
                    "designation": "Strategic Manager",
                    "organisation": "TBO",
                },
                {
                    "full_name": "Sajith Nair",
                    "designation": "General Manager",
                    "organisation": "Green Bio Products",
                },
                {"full_name": "   "},
            ],
            "discussion_points": [
                {"discussion": "The proposed ERP", "outcome": "Client to review"},
                {"discussion": ""},
            ],
            "action_items": self.actions(),
            **values,
        }

    def test_the_draft_lists_the_organiser_and_the_people_in_the_meeting(self):
        name = self.schedule(requested=json.dumps([OTHER[0]]))["name"]
        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Declined")
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.as_user(ORGANISER[0], meetings.start_meeting, name)

        draft = self.as_user(ORGANISER[0], meetings.get_minutes, name)

        self.assertFalse(draft["exists"])
        self.assertEqual(draft["minutes"]["agenda"], "Go through the numbers")
        # the requested person who rejected it is not listed
        self.assertEqual(
            [a["full_name"] for a in draft["minutes"]["attendees"]],
            [ORGANISER[1], COLLEAGUE[1]],
        )

    def test_minutes_are_written_once_the_meeting_has_started(self):
        name = self.schedule()["name"]

        with self.assertRaises(frappe.ValidationError):
            self.as_user(
                ORGANISER[0], meetings.save_minutes, name, json.dumps(self.minutes())
            )

    def test_only_the_organiser_writes_them_and_the_people_in_it_read_them(self):
        name = self.started()

        with self.assertRaises(frappe.PermissionError):
            self.as_user(
                COLLEAGUE[0], meetings.save_minutes, name, json.dumps(self.minutes())
            )
        self.as_user(
            ORGANISER[0], meetings.save_minutes, name, json.dumps(self.minutes())
        )

        read = self.as_user(ORGANISER[0], meetings.get_minutes, name)
        self.assertTrue(read["exists"])
        self.assertTrue(read["can_edit"])
        self.assertEqual(len(read["minutes"]["attendees"]), 2)
        self.assertEqual(len(read["minutes"]["discussion_points"]), 1)
        self.assertEqual(read["minutes"]["action_items"][2]["deadline"], "2026-12-04")
        # everyone assigned to it reads them, without being let in, and doesn't edit
        read = self.as_user(COLLEAGUE[0], meetings.get_minutes, name)
        self.assertTrue(read["exists"])
        self.assertFalse(read["can_edit"])
        self.assertTrue(
            self.as_user(COLLEAGUE[0], meetings.get_meeting, name)["can_see_minutes"]
        )
        # anyone else doesn't
        with self.assertRaises(frappe.PermissionError):
            self.as_user(OTHER[0], meetings.get_minutes, name)

    def test_a_manager_cannot_read_or_download_them_either(self):
        name = self.started()
        self.as_user(
            ORGANISER[0], meetings.save_minutes, name, json.dumps(self.minutes())
        )
        frappe.get_doc("User", OTHER[0]).add_roles("Agent Manager")

        # a manager still opens the meeting, without its minutes
        detail = self.as_user(OTHER[0], meetings.get_meeting, name)
        self.assertTrue(detail["has_minutes"])
        self.assertFalse(detail["can_see_minutes"])
        self.assertTrue(
            self.as_user(ORGANISER[0], meetings.get_meeting, name)["can_see_minutes"]
        )
        for fn in (meetings.get_minutes, meetings.download_minutes):
            with self.assertRaises(frappe.PermissionError):
                self.as_user(OTHER[0], fn, name)
        with self.assertRaises(frappe.PermissionError):
            self.as_user(
                OTHER[0], meetings.save_minutes, name, json.dumps(self.minutes())
            )

    def test_a_requested_person_who_approves_reads_them(self):
        name = self.schedule(requested=json.dumps([OTHER[0]]))["name"]
        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Accepted")
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.as_user(ORGANISER[0], meetings.start_meeting, name)
        self.as_user(
            ORGANISER[0], meetings.save_minutes, name, json.dumps(self.minutes())
        )

        self.assertTrue(self.as_user(OTHER[0], meetings.get_minutes, name)["exists"])

    def test_the_organiser_lets_someone_not_in_it_view_them_before_and_after(self):
        # requested, and rejected: invited, but not in the meeting
        name = self.schedule(requested=json.dumps([OTHER[0]]))["name"]
        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Declined")
        # before the meeting
        detail = self.as_user(
            ORGANISER[0], meetings.set_minutes_access, name, json.dumps([OTHER[0]])
        )
        self.assertEqual(
            {p["email"]: p["can_view_minutes"] for p in detail["attendees"]},
            {COLLEAGUE[0]: False, OTHER[0]: True},
        )
        self.assertTrue(
            any(
                "let you view the minutes" in m
                for m in get_reminder_messages(OTHER[0], name)
            )
        )
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.as_user(ORGANISER[0], meetings.start_meeting, name)
        self.as_user(
            ORGANISER[0], meetings.save_minutes, name, json.dumps(self.minutes())
        )

        # they view and download them, and don't write them
        read = self.as_user(OTHER[0], meetings.get_minutes, name)
        self.assertTrue(read["exists"])
        self.assertFalse(read["can_edit"])
        with patch("shutil.which", return_value=None):
            self.as_user(OTHER[0], meetings.download_minutes, name)
        with self.assertRaises(frappe.PermissionError):
            self.as_user(
                OTHER[0], meetings.save_minutes, name, json.dumps(self.minutes())
            )
        detail = self.as_user(OTHER[0], meetings.get_meeting, name)
        self.assertTrue(detail["can_see_minutes"])
        self.assertFalse(detail["can_write_minutes"])
        [row] = self.board(OTHER[0], view="all")["meetings"]
        self.assertTrue(row["can_see_minutes"])
        self.assertFalse(row["can_write_minutes"])

        # after the meeting: out again; the people in it still read them
        self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        self.as_user(ORGANISER[0], meetings.set_minutes_access, name, json.dumps([]))
        with self.assertRaises(frappe.PermissionError):
            self.as_user(OTHER[0], meetings.get_minutes, name)
        self.assertTrue(
            self.as_user(COLLEAGUE[0], meetings.get_minutes, name)["exists"]
        )

    def test_only_whoever_writes_them_says_who_views_them(self):
        name = self.schedule()["name"]

        with self.assertRaises(frappe.PermissionError):
            self.as_user(
                COLLEAGUE[0],
                meetings.set_minutes_access,
                name,
                json.dumps([COLLEAGUE[0]]),
            )
        frappe.get_doc("User", OTHER[0]).add_roles("Agent Manager")
        with self.assertRaises(frappe.PermissionError):
            self.as_user(
                OTHER[0], meetings.set_minutes_access, name, json.dumps([COLLEAGUE[0]])
            )
        # only the people in it
        with self.assertRaises(frappe.ValidationError):
            self.as_user(
                ORGANISER[0], meetings.set_minutes_access, name, json.dumps([OTHER[0]])
            )

    def test_changing_the_meeting_keeps_who_views_them(self):
        name = self.schedule()["name"]
        self.as_user(
            ORGANISER[0], meetings.set_minutes_access, name, json.dumps([COLLEAGUE[0]])
        )

        self.as_user(
            ORGANISER[0],
            meetings.update_team_meeting,
            meeting=name,
            subject="Sales review",
            starts_on=self.at("11:00"),
            ends_on=self.at("11:30"),
            attendees=json.dumps([COLLEAGUE[0], OTHER[0]]),
            meeting_type=MEETING_TYPE,
            agenda="Go through the numbers",
        )

        rows = frappe.get_doc("HD Meeting", name).attendees
        self.assertEqual(
            {r.email: r.can_view_minutes for r in rows},
            {COLLEAGUE[0]: 1, OTHER[0]: 0},
        )

    def test_a_meetings_admin_sees_every_meeting_on_the_calendar(self):
        from helpdesk.api import auth, calendar

        meetings.ensure_role()
        name = self.schedule()["name"]
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)

        self.assertTrue(self.as_user(OTHER[0], auth.get_user)["is_meetings_admin"])
        self.assertFalse(self.as_user(COLLEAGUE[0], auth.get_user)["is_meetings_admin"])
        cal = self.as_user(OTHER[0], calendar.get_calendar, self.day, self.day, team=1)
        self.assertTrue(cal["can_see_team"])
        self.assertIn(name, [m["name"] for m in cal["meetings"]])
        # not someone else's in their own view
        own = self.as_user(OTHER[0], calendar.get_calendar, self.day, self.day)
        self.assertNotIn(name, [m["name"] for m in own["meetings"]])

    def test_a_meetings_admin_does_all_the_organiser_does(self):
        meetings.ensure_role()
        name = self.schedule()["name"]
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)

        # every meeting, theirs or not
        self.assertTrue(
            frappe.has_permission("HD Meeting", "read", doc=name, user=OTHER[0])
        )
        team = self.board(OTHER[0], view="all", team=1)
        self.assertTrue(team["can_see_team"])
        self.assertIn(name, [m["name"] for m in team["meetings"]])
        detail = self.as_user(OTHER[0], meetings.get_meeting, name)
        self.assertTrue(detail["can_manage"])
        self.assertTrue(detail["can_write_minutes"])

        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.as_user(OTHER[0], meetings.start_meeting, name)
        self.as_user(OTHER[0], meetings.save_minutes, name, json.dumps(self.minutes()))
        self.assertTrue(self.as_user(OTHER[0], meetings.get_minutes, name)["can_edit"])
        self.as_user(
            OTHER[0], meetings.set_minutes_access, name, json.dumps([COLLEAGUE[0]])
        )
        self.assertTrue(
            self.as_user(COLLEAGUE[0], meetings.get_minutes, name)["exists"]
        )
        self.as_user(OTHER[0], meetings.stop_meeting, name)
        # and the organiser keeps all of it
        self.assertTrue(
            self.as_user(ORGANISER[0], meetings.get_minutes, name)["can_edit"]
        )

    def test_a_meetings_admin_deletes_a_completed_meeting_with_its_minutes(self):
        meetings.ensure_role()
        name = self.started()
        action = {
            "action": "Send the revised quote",
            "responsible": f"{COLLEAGUE[1]}, Developer",
            "deadline": "2026-12-01",
        }
        saved = self.as_user(
            ORGANISER[0],
            meetings.save_minutes,
            name,
            json.dumps(self.minutes(action_items=self.actions([action]))),
        )
        task = saved["tasks"][0]["task"]
        self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)

        # the organiser can't delete it once held; a Meetings Admin can
        self.assertFalse(
            self.as_user(ORGANISER[0], meetings.get_meeting, name)["can_delete"]
        )
        with self.assertRaises(frappe.ValidationError):
            self.as_user(ORGANISER[0], meetings.delete_meeting, name)
        self.assertTrue(
            self.as_user(OTHER[0], meetings.get_meeting, name)["can_delete"]
        )
        self.sendmail.reset_mock()

        result = self.as_user(OTHER[0], meetings.delete_meeting, name)

        self.assertFalse(result["told"])
        self.assertFalse(frappe.db.exists("HD Meeting", name))
        self.assertFalse(frappe.db.exists(meetings.MINUTES, {"meeting": name}))
        # the task given from its action item stays
        self.assertTrue(frappe.db.exists("Task", task))
        # a meeting already held goes quietly
        self.assertNotIn(
            "Meeting deleted",
            " ".join(c.kwargs.get("subject", "") for c in self.sendmail.call_args_list),
        )

    def test_a_meetings_admin_deletes_a_meeting_under_way_and_its_people_are_told(
        self,
    ):
        meetings.ensure_role()
        name = self.started()
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)
        self.sendmail.reset_mock()

        self.assertTrue(self.as_user(OTHER[0], meetings.delete_meeting, name)["told"])

        self.assertFalse(frappe.db.exists("HD Meeting", name))
        mail = self.sendmail.call_args.kwargs
        self.assertIn("Meeting deleted", mail["subject"])
        self.assertIn(COLLEAGUE[0], mail["recipients"])

    def test_a_meetings_admin_deletes_a_cancelled_meeting(self):
        meetings.ensure_role()
        name = self.schedule()["name"]
        self.as_user(ORGANISER[0], meetings.cancel_meeting, name, "Client away")
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)

        with self.assertRaises(frappe.ValidationError):
            self.as_user(ORGANISER[0], meetings.delete_meeting, name)
        self.as_user(OTHER[0], meetings.delete_meeting, name)
        self.assertFalse(frappe.db.exists("HD Meeting", name))

    def test_the_minutes_print_on_the_letterhead(self):
        name = self.started(client="Green Bio Products")
        self.as_user(
            ORGANISER[0], meetings.save_minutes, name, json.dumps(self.minutes())
        )

        # not in the meeting: no minutes
        with self.assertRaises(frappe.PermissionError):
            self.as_user(OTHER[0], meetings.download_minutes, name)
        with patch("shutil.which", return_value=None):
            self.as_user(ORGANISER[0], meetings.download_minutes, name)

        html = frappe.response.filecontent
        self.assertTrue(frappe.response.filename.startswith("MOM_Green_Bio_Products_"))
        for text in (
            "Green Bio Products",
            "Sales review",
            "Strategic Manager, TBO",
            "Client to review",
            "Date and time to be confirmed",
        ):
            self.assertIn(text, html)
        # the two actions for the same person and deadline share a row
        self.assertEqual(html.count("Arun, Strategic Manager"), 1)

    def test_action_items_with_the_same_person_and_deadline_group(self):
        rows = [
            frappe._dict(a, deadline=frappe.utils.getdate(a["deadline"]))
            for a in ACTIONS
        ]

        groups = meetings.action_groups(rows)

        self.assertEqual(
            [(len(g["actions"]), g["responsible"], g["deadline"]) for g in groups],
            [(2, "Arun, Strategic Manager", "1 Dec 2026"), (1, "Client", "4 Dec 2026")],
        )


class TestOrganiserReminders(BoardCase):
    def setUp(self):
        super().setUp()
        frappe.db.set_single_value("HD Meeting Settings", "reminder_minutes", 15)

    def mails_to(self, email: str) -> list[str]:
        return [
            c.kwargs["subject"]
            for c in self.sendmail.call_args_list
            if c.kwargs["recipients"] == [email]
        ]

    def test_before_at_the_start_and_when_it_is_not_stopped(self):
        name = self.schedule(requested=json.dumps([OTHER[0]]))["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=10), add_to_date(now, minutes=40))
        self.sendmail.reset_mock()

        send_reminders()
        send_reminders()
        self.assertEqual(len(self.mails_to(ORGANISER[0])), 1)
        self.assertTrue(self.mails_to(ORGANISER[0])[0].startswith("Reminder:"))
        self.assertEqual(len(get_reminder_messages(COLLEAGUE[0], name)), 2)
        # a request nobody answered gets no reminder
        self.assertEqual(len(get_reminder_messages(OTHER[0], name)), 1)

        self.move(name, add_to_date(now, minutes=-1), add_to_date(now, minutes=29))
        send_reminders()
        send_reminders()
        self.assertTrue(self.mails_to(ORGANISER[0])[-1].startswith("Starting now:"))

        # it starts once the request is answered
        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Declined")
        self.as_user(ORGANISER[0], meetings.start_meeting, name)
        self.move(name, add_to_date(now, minutes=-40), add_to_date(now, minutes=-2))
        send_reminders()
        send_reminders()
        subjects = self.mails_to(ORGANISER[0])
        self.assertEqual(len(subjects), 3)
        self.assertTrue(subjects[-1].startswith("Still running:"))

    def test_the_people_in_it_are_emailed_at_once_and_notified(self):
        name = self.schedule(requested=json.dumps([OTHER[0]]))["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=14), add_to_date(now, minutes=44))
        self.sendmail.reset_mock()

        send_reminders()

        reminders = [
            c.kwargs
            for c in self.sendmail.call_args_list
            if c.kwargs["recipients"] == [COLLEAGUE[0]]
        ]
        self.assertEqual(len(reminders), 1)
        self.assertTrue(reminders[0]["subject"].startswith("Reminder: Sales review"))
        # sent with the change, not when the email queue next runs
        self.assertTrue(reminders[0]["now"])
        self.assertTrue(all(c.kwargs.get("now") for c in self.sendmail.call_args_list))
        # the note in TBO Support (and on their phones) sends no second email
        self.assertFalse(
            [
                c
                for c in self.sendmail.call_args_list
                if c.kwargs["recipients"] == COLLEAGUE[0]
            ]
        )
        self.assertTrue(
            any(
                m.startswith("Meeting at")
                for m in get_reminder_messages(COLLEAGUE[0], name)
            )
        )
        # a request nobody answered gets no reminder
        self.assertEqual(self.mails_to(OTHER[0]), [])

    def test_reminded_on_the_last_run_before_the_reminder_time(self):
        name = self.schedule()["name"]
        now = now_datetime()
        self.sendmail.reset_mock()
        # Frappe Cloud runs the scheduler every 4 minutes
        with patch(
            "helpdesk.helpdesk.doctype.hd_meeting.hd_meeting.get_scheduler_tick",
            return_value=240,
        ):
            # 20 minutes away: the next run, 16 minutes before, is in time
            self.move(name, add_to_date(now, minutes=20), add_to_date(now, minutes=50))
            send_reminders()
            self.assertEqual(self.mails_to(COLLEAGUE[0]), [])
            # 18 minutes away: the next run would be 14 minutes before, too late
            self.move(name, add_to_date(now, minutes=18), add_to_date(now, minutes=48))
            send_reminders()
        self.assertEqual(len(self.mails_to(COLLEAGUE[0])), 1)

    def test_a_follow_up_of_a_cancelled_meeting_is_reminded_once(self):
        earlier = self.schedule()["name"]
        name = self.schedule(start="11:00", end="11:30", parent_meeting=earlier)["name"]
        self.as_user(ORGANISER[0], meetings.cancel_meeting, earlier, "Not needed")
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=10), add_to_date(now, minutes=40))
        self.sendmail.reset_mock()

        for _run in range(3):
            send_reminders()

        self.assertEqual(len(self.mails_to(ORGANISER[0])), 1)
        self.assertEqual(len(self.mails_to(COLLEAGUE[0])), 1)
        self.assertFalse(
            frappe.get_all(
                "Error Log",
                filters={"method": "Meeting reminder failed", "reference_name": name},
            )
        )
        # and it can still be run
        self.move(name, add_to_date(now, minutes=-1), add_to_date(now, minutes=29))
        self.as_user(ORGANISER[0], meetings.start_meeting, name)
        self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        self.assertEqual(frappe.db.get_value("HD Meeting", name, "status"), "Completed")

    def test_a_follow_up_still_cant_pick_a_cancelled_meeting(self):
        earlier = self.schedule()["name"]
        self.as_user(ORGANISER[0], meetings.cancel_meeting, earlier, "Not needed")

        with self.assertRaises(frappe.ValidationError):
            self.schedule(parent_meeting=earlier)

    def test_a_failed_reminder_is_logged_once_and_the_rest_go_out(self):
        broken = self.schedule()["name"]
        fine = self.schedule(start="11:00", end="11:30")["name"]
        now = now_datetime()
        self.move(broken, add_to_date(now, minutes=5), add_to_date(now, minutes=35))
        self.move(fine, add_to_date(now, minutes=10), add_to_date(now, minutes=40))
        self.sendmail.reset_mock()
        HDMeeting = frappe.get_doc("HD Meeting", fine).__class__
        send = HDMeeting.send_reminder
        tried = []

        def send_or_fail(meeting):
            tried.append(meeting.name)
            if meeting.name == broken:
                raise frappe.ValidationError("Something went wrong")
            send(meeting)

        with patch.object(HDMeeting, "send_reminder", send_or_fail):
            send_reminders()
            send_reminders()

        self.assertEqual(sorted(tried), sorted([broken, fine]))
        self.assertEqual(len(self.mails_to(COLLEAGUE[0])), 1)
        # the organizer of both still hears of both
        self.assertEqual(len(self.mails_to(ORGANISER[0])), 2)
        self.assertEqual(
            len(
                frappe.get_all(
                    "Error Log",
                    filters={
                        "method": "Meeting reminder failed",
                        "reference_name": broken,
                    },
                )
            ),
            1,
        )

    def test_a_failure_after_an_email_committed_still_lets_the_rest_go_out(self):
        broken = self.schedule()["name"]
        fine = self.schedule(start="11:00", end="11:30")["name"]
        now = now_datetime()
        self.move(broken, add_to_date(now, minutes=5), add_to_date(now, minutes=35))
        self.move(fine, add_to_date(now, minutes=10), add_to_date(now, minutes=40))
        self.sendmail.reset_mock()
        HDMeeting = frappe.get_doc("HD Meeting", fine).__class__
        send = HDMeeting.send_reminder
        rollback = frappe.db.rollback

        failed = []

        def send_or_fail(meeting):
            # whichever comes first fails, so the other must still go out
            if not failed:
                failed.append(meeting.name)
                raise frappe.ValidationError("Something went wrong")
            send(meeting)

        def savepoint_gone(*args, **kwargs):
            # what MariaDB says once sendmail(now=True) has committed
            if kwargs.get("save_point"):
                raise frappe.db.InternalError("SAVEPOINT does not exist")
            return rollback(*args, **kwargs)

        with patch.object(HDMeeting, "send_reminder", send_or_fail), patch.object(
            frappe.db, "rollback", side_effect=savepoint_gone
        ):
            send_reminders()

        self.assertIn(failed[0], (broken, fine))
        self.assertEqual(len(self.mails_to(COLLEAGUE[0])), 1)

    def test_a_stopped_meeting_is_not_chased(self):
        name = self.started()
        self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-40), add_to_date(now, minutes=-2))
        self.sendmail.reset_mock()

        send_reminders()

        self.assertEqual(self.mails_to(ORGANISER[0]), [])


class TestBoard(BoardCase):
    def setUp(self):
        super().setUp()
        create_customer("Board Customer Ltd")
        self.today = self.schedule(subject="Today's call", client="Zeta Foods")["name"]
        self.move(self.today, f"{nowdate()} 00:05:00", f"{nowdate()} 00:35:00")
        self.later = self.schedule(
            start="12:00", end="12:30", subject="Pricing", customer="Board Customer Ltd"
        )["name"]
        # one from before a type was required
        self.untyped = self.schedule(
            start="15:00", end="15:30", subject="Internal sync"
        )["name"]
        frappe.db.set_value("HD Meeting", self.untyped, "meeting_type", None)

    def names(self, **params) -> list[str]:
        return [m["name"] for m in self.board(**params)["meetings"]]

    def test_a_card_for_each_type_counts_the_meetings_shown(self):
        frappe.get_doc(
            {"doctype": "HD Meeting Type", "meeting_type": "Unused", "disabled": 0}
        ).insert(ignore_permissions=True)
        frappe.get_doc(
            {"doctype": "HD Meeting Type", "meeting_type": "Retired", "disabled": 1}
        ).insert(ignore_permissions=True)

        def counts(**params):
            return {
                row["type"]: row["count"] for row in self.board(**params)["type_counts"]
            }

        # upcoming: Pricing has the type, Internal sync has none; types without
        # meetings show 0, a turned-off one with none is left out
        upcoming = counts(view="upcoming")
        self.assertEqual(upcoming[MEETING_TYPE], 1)
        self.assertEqual(upcoming["Unused"], 0)
        self.assertNotIn("Retired", upcoming)
        self.assertEqual(counts(view="all")[MEETING_TYPE], 2)
        # picking a type doesn't hide the other cards' counts
        self.assertEqual(counts(view="all", meeting_type="Unused")[MEETING_TYPE], 2)
        # the other filters do count
        self.assertEqual(counts(view="all", client="Zeta Foods")[MEETING_TYPE], 1)

    def test_the_cards_count_today_upcoming_and_completed(self):
        # one from yesterday, never closed, is not today's
        yesterday = self.schedule(start="17:00", end="17:30", subject="Missed")["name"]
        self.move(
            yesterday,
            frappe.utils.add_days(f"{nowdate()} 10:00:00", -1),
            frappe.utils.add_days(f"{nowdate()} 10:30:00", -1),
        )
        board = self.board()

        self.assertEqual(
            {k: board["counts"][k] for k in ("today", "upcoming", "completed")},
            {"today": 1, "upcoming": 2, "completed": 0},
        )
        self.assertEqual(self.names(view="today"), [self.today])
        self.assertEqual(self.names(view="upcoming"), [self.later, self.untyped])
        self.assertEqual(board["clients"], ["Board Customer Ltd", "Zeta Foods"])
        [row] = board["meetings"]
        self.assertTrue(row["can_start"])
        self.assertEqual(row["attendees"][0]["role"], "Assigned")

    def test_previous_meetings_and_those_without_minutes(self):
        # one from yesterday, never started
        missed = self.schedule(start="17:00", end="17:30", subject="Missed")["name"]
        self.move(
            missed,
            frappe.utils.add_days(f"{nowdate()} 10:00:00", -1),
            frappe.utils.add_days(f"{nowdate()} 10:30:00", -1),
        )
        board = self.board(view="no_mom", sort="date_desc")

        # before today: yesterday's, not today's
        self.assertEqual(board["counts"]["previous"], 1)
        self.assertEqual(self.names(view="previous"), [missed])
        # no minutes: every meeting whose time has come, started or not
        self.assertEqual(board["counts"]["no_mom"], 2)
        self.assertEqual([m["name"] for m in board["meetings"]], [self.today, missed])
        self.assertTrue(all(m["needs_minutes"] for m in board["meetings"]))
        later = next(
            m for m in self.board(view="all")["meetings"] if m["name"] == self.later
        )
        self.assertFalse(later["needs_minutes"])

        # written: it leaves the card
        self.as_user(ORGANISER[0], meetings.start_meeting, self.today)
        self.as_user(
            ORGANISER[0],
            meetings.save_minutes,
            self.today,
            json.dumps({"agenda": "x", "attendees": [{"full_name": ORGANISER[1]}]}),
        )
        board = self.board(view="no_mom")
        self.assertEqual(board["counts"]["no_mom"], 1)
        self.assertEqual([m["name"] for m in board["meetings"]], [missed])
        self.assertFalse(
            self.as_user(ORGANISER[0], meetings.get_meeting, self.today)[
                "needs_minutes"
            ]
        )

    def test_filters_and_orders(self):
        self.assertEqual(self.names(view="all", client="Zeta Foods"), [self.today])
        self.assertEqual(
            self.names(view="all", meeting_type=MEETING_TYPE), [self.today, self.later]
        )
        self.assertEqual(self.names(view="all", search="pric"), [self.later])
        self.assertEqual(
            self.names(view="all", sort="date_desc"),
            [self.untyped, self.later, self.today],
        )
        # by client: the meeting without one goes last
        self.assertEqual(
            self.names(view="all", sort="client"),
            [self.later, self.today, self.untyped],
        )
        self.assertEqual(
            self.names(view="all", from_date=self.day), [self.later, self.untyped]
        )

    def test_each_person_sees_their_own_meetings(self):
        self.assertEqual(
            set(self.names(user=COLLEAGUE[0], view="all")),
            {self.today, self.later, self.untyped},
        )
        self.assertEqual(self.names(user=OTHER[0], view="all"), [])
        with self.assertRaises(frappe.PermissionError):
            self.board(user=OTHER[0], team=1)
        with self.assertRaises(frappe.PermissionError):
            self.as_user(OTHER[0], meetings.get_meeting, self.later)

    def test_a_completed_meeting_moves_to_its_card(self):
        self.as_user(ORGANISER[0], meetings.start_meeting, self.today)
        self.as_user(ORGANISER[0], meetings.stop_meeting, self.today)

        board = self.board(view="completed")
        # still today's meeting, now completed
        self.assertEqual(board["counts"]["today"], 1)
        self.assertEqual([m["name"] for m in board["meetings"]], [self.today])


class TestEditMeeting(BoardCase):
    def edit(self, name: str, user=ORGANISER[0], people=(COLLEAGUE,), **values):
        return self.as_user(
            user,
            meetings.update_team_meeting,
            **{
                "meeting": name,
                "subject": "Sales review",
                "starts_on": self.at("10:00"),
                "ends_on": self.at("10:30"),
                "attendees": json.dumps([p[0] for p in people]),
                "meeting_type": MEETING_TYPE,
                "agenda": "Go through the numbers",
                **values,
            },
        )

    def test_adding_a_meeting_link_emails_the_people_in_it(self):
        name = self.schedule()["name"]
        link = "https://meet.google.com/abc-defg-hij"

        detail = self.edit(name, meeting_link=link)

        self.assertEqual(detail["join_url"], link)
        self.assertFalse(detail["is_teams"])
        self.assertTrue(
            any(
                "changed the meeting" in m
                for m in get_reminder_messages(COLLEAGUE[0], name)
            )
        )
        mail = self.sendmail.call_args.kwargs
        self.assertIn("Meeting changed", mail["subject"])
        self.assertIn(f'href="{link}"', mail["message"])

        # cleared again
        self.assertFalse(self.edit(name, meeting_link="")["join_url"])

    def test_moving_it_tells_the_people_in_it_and_frees_its_old_time(self):
        name = self.schedule()["name"]

        # its own old time is no clash
        detail = self.edit(name, starts_on=self.at("10:15"), ends_on=self.at("10:45"))

        self.assertEqual(detail["starts_on"], self.at("10:15"))
        self.assertTrue(
            any(
                "moved the meeting" in m
                for m in get_reminder_messages(COLLEAGUE[0], name)
            )
        )
        self.assertIn(
            "Meeting changed",
            self.sendmail.call_args_list[-1].kwargs["subject"],
        )
        self.assertIsNone(self.people(start="09:30", end="09:50")[COLLEAGUE[0]]["busy"])

    def test_people_added_are_invited_and_people_removed_are_told(self):
        name = self.schedule()["name"]
        self.sendmail.reset_mock()

        self.edit(name, people=(), requested=json.dumps([OTHER[0]]), agenda="New")

        [row] = frappe.get_doc("HD Meeting", name).attendees
        self.assertEqual(
            (row.email, row.role, row.response), (OTHER[0], "Requested", "No reply")
        )
        self.assertTrue(
            any("requested you" in m for m in get_reminder_messages(OTHER[0], name))
        )
        self.assertTrue(
            any("removed you" in m for m in get_reminder_messages(COLLEAGUE[0], name))
        )
        mails = {
            tuple(c.kwargs["recipients"]): c.kwargs["subject"]
            for c in self.sendmail.call_args_list
        }
        self.assertTrue(mails[(OTHER[0],)].startswith("Meeting request"))
        self.assertTrue(mails[(COLLEAGUE[0],)].startswith("Removed from meeting"))

    def test_a_requested_person_keeps_their_answer(self):
        name = self.schedule(people=(), requested=json.dumps([OTHER[0]]))["name"]
        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Accepted")

        self.edit(name, people=(), requested=json.dumps([OTHER[0]]), agenda="New")

        [row] = frappe.get_doc("HD Meeting", name).attendees
        self.assertEqual(row.response, "Accepted")

    def test_only_the_organiser_changes_a_meeting_not_yet_started(self):
        name = self.schedule()["name"]
        with self.assertRaises(frappe.PermissionError):
            self.edit(name, user=COLLEAGUE[0])

        started = self.started(start="12:00", end="12:30")
        with self.assertRaises(frappe.ValidationError):
            self.edit(started, starts_on=self.at("13:00"), ends_on=self.at("13:30"))

    def test_someone_busy_elsewhere_still_cannot_be_added(self):
        name = self.schedule()["name"]
        self.schedule(start="10:00", end="10:30", people=(OTHER,), subject="Other")

        with self.assertRaises(frappe.ValidationError):
            self.edit(name, people=(COLLEAGUE, OTHER))

    def test_a_teams_meeting_changes_in_outlook(self):
        name = self.schedule()["name"]
        frappe.db.set_value("HD Meeting", name, "external_id", "AAMk-edit")

        with patch("helpdesk.teams_meetings.update_event") as update:
            self.edit(name, subject="Sales review (moved)")

        self.assertEqual(update.call_args.args[0].subject, "Sales review (moved)")


class TestActionItemTasks(BoardCase):
    """Action items naming TBO staff become their tasks (helpdesk/meeting_tasks.py)."""

    # the same minutes as TestMinutes, without running its tests again
    minutes = TestMinutes.minutes

    def save(self, name: str, *actions: tuple[str, str, str]) -> dict:
        return self.as_user(
            ORGANISER[0],
            meetings.save_minutes,
            name,
            json.dumps(
                self.minutes(
                    action_items=self.actions(
                        [
                            {"action": a, "responsible": r, "deadline": d}
                            for a, r, d in actions
                        ]
                    )
                )
            ),
        )

    def mails_to(self, email: str) -> list[dict]:
        return [
            c.kwargs
            for c in self.sendmail.call_args_list
            if c.kwargs["recipients"] == [email]
        ]

    def assignees(self, task: str) -> list[str]:
        return frappe.get_all(
            "ToDo",
            filters={
                "reference_type": "Task",
                "reference_name": task,
                "status": "Open",
            },
            pluck="allocated_to",
        )

    def test_an_action_for_someone_in_it_becomes_their_task(self):
        name = self.started()
        self.sendmail.reset_mock()

        saved = self.save(
            name,
            ("Send the price list", f"{COLLEAGUE[1]}, Sales Executive", "2026-12-10"),
            ("Review the proposal", "Client", "2026-12-12"),
        )

        self.assertEqual(len(saved["tasks"]), 1)
        task = frappe.get_doc("Task", saved["tasks"][0]["task"])
        self.assertEqual(task.subject, "Send the price list")
        self.assertEqual(str(task.exp_end_date), "2026-12-10")
        self.assertEqual(task.project, self.project)
        self.assertIn("Sales review", task.description)
        self.assertEqual(self.assignees(task.name), [COLLEAGUE[0]])
        # the item remembers who it named and the task it became
        item = frappe.get_doc("HD Meeting Minutes", name).action_items[0]
        self.assertEqual((item.responsible_user, item.task), (COLLEAGUE[0], task.name))
        # an email at once with their actions, and a note in TBO Support
        mails = self.mails_to(COLLEAGUE[0])
        self.assertEqual(len(mails), 1)
        self.assertTrue(mails[0]["subject"].startswith("Action items for you"))
        self.assertTrue(mails[0]["now"])
        self.assertIn("Send the price list", mails[0]["message"])
        self.assertNotIn("Review the proposal", mails[0]["message"])
        self.assertTrue(
            frappe.db.exists(
                "HD Notification",
                {
                    "user_to": COLLEAGUE[0],
                    "notification_type": "Assignment",
                    "reference_doctype": "Task",
                    "reference_name": task.name,
                },
            )
        )

    def test_saving_again_keeps_the_task_and_moves_its_deadline(self):
        name = self.started()
        action = ("Send the price list", COLLEAGUE[1], "2026-12-10")
        task = self.save(name, action)["tasks"][0]["task"]
        self.sendmail.reset_mock()

        again = self.save(name, (action[0], action[1], "2026-12-15"))

        self.assertEqual(again["tasks"], [])
        item = frappe.get_doc("HD Meeting Minutes", name).action_items[0]
        self.assertEqual(item.task, task)
        self.assertEqual(
            str(frappe.db.get_value("Task", task, "exp_end_date")), "2026-12-15"
        )
        self.assertEqual(self.assignees(task), [COLLEAGUE[0]])
        self.assertEqual(self.mails_to(COLLEAGUE[0]), [])

    def test_each_action_item_needs_a_project(self):
        name = self.started()
        row = {
            "action": "Send the price list",
            "responsible": COLLEAGUE[1],
            "deadline": "2026-12-10",
        }

        for project in (None, "No such project"):
            with self.assertRaises(frappe.ValidationError):
                self.as_user(
                    ORGANISER[0],
                    meetings.save_minutes,
                    name,
                    json.dumps(
                        self.minutes(action_items=[{**row, "project": project}])
                    ),
                )
        self.assertFalse(frappe.db.exists("HD Meeting Minutes", name))

    def test_the_task_takes_the_items_project_and_estimate(self):
        name = self.started()
        other = make_project(
            "Meeting actions, phase 2", members=[(ORGANISER[0], "Developer")]
        ).name
        row = {
            "action": "Send the price list",
            "responsible": COLLEAGUE[1],
            "deadline": "2026-12-10",
        }

        def save(project, hours):
            return self.as_user(
                ORGANISER[0],
                meetings.save_minutes,
                name,
                json.dumps(
                    self.minutes(
                        action_items=[
                            {**row, "project": project, "estimated_hours": hours}
                        ]
                    )
                ),
            )

        self.sendmail.reset_mock()
        task = save(self.project, 1.5)["tasks"][0]["task"]

        self.assertEqual(
            frappe.db.get_value(
                "Task", task, ["project", "custom_estimated_hours"], as_dict=True
            ),
            {"project": self.project, "custom_estimated_hours": 1.5},
        )
        [mail] = self.mails_to(COLLEAGUE[0])
        self.assertIn("Meeting actions", mail["message"])
        self.assertIn("about 1.5 h", mail["message"])
        [item] = self.as_user(ORGANISER[0], meetings.get_minutes, name)["minutes"][
            "action_items"
        ]
        self.assertEqual(
            (item["project"], item["project_name"], item["estimated_hours"]),
            (self.project, "Meeting actions", 1.5),
        )

        # saved again in another project with a new estimate: the same task moves
        self.assertEqual(save(other, 3)["tasks"], [])
        self.assertEqual(
            frappe.db.get_value(
                "Task", task, ["project", "custom_estimated_hours"], as_dict=True
            ),
            {"project": other, "custom_estimated_hours": 3},
        )
        # the estimate is optional
        self.assertEqual(save(other, None)["tasks"], [])
        self.assertEqual(frappe.db.get_value("Task", task, "custom_estimated_hours"), 0)

    def test_a_blank_row_keeps_each_deadline_on_its_action(self):
        name = self.started()

        # the form starts with a blank row
        self.save(
            name,
            ("", "", ""),
            ("Send the price list", f"{COLLEAGUE[1]}, Sales Executive", "2026-12-10"),
            ("Review the proposal", "Client", "2026-12-12"),
        )

        items = frappe.get_doc("HD Meeting Minutes", name).action_items
        self.assertEqual(
            [(i.action, str(i.deadline)) for i in items],
            [
                ("Send the price list", "2026-12-10"),
                ("Review the proposal", "2026-12-12"),
            ],
        )

    def test_a_task_erpnext_refuses_is_left_out_and_reported(self):
        name = self.started()
        late = "2027-03-31"
        self.sendmail.reset_mock()
        # ERPNext's Task, or this app's where ERPNext isn't installed
        Task = type(frappe.new_doc("Task"))
        validate = Task.validate

        def refuse_late(task):
            # what ERPNext does for a deadline after the project's end
            if str(task.exp_end_date) == late:
                frappe.throw("Refused: after the project's end", frappe.InvalidDates)
            validate(task)

        with patch.object(Task, "validate", refuse_late):
            saved = self.save(
                name,
                ("Send the price list", COLLEAGUE[1], "2026-12-10"),
                ("Plan the rollout", COLLEAGUE[1], late),
            )

        self.assertEqual([t["action"] for t in saved["tasks"]], ["Send the price list"])
        self.assertEqual(
            saved["not_given"],
            [
                {
                    "action": "Plan the rollout",
                    "responsible": COLLEAGUE[1],
                    "reason": "The deadline is outside the project's dates.",
                }
            ],
        )
        # both are in the minutes; the refused one has no task, and no error is shown
        items = frappe.get_doc("HD Meeting Minutes", name).action_items
        self.assertEqual([bool(i.task) for i in items], [True, False])
        self.assertFalse(
            any("Refused" in str(m) for m in frappe.local.message_log or [])
        )
        [mail] = self.mails_to(COLLEAGUE[0])
        self.assertNotIn("Plan the rollout", mail["message"])
        # a fixed deadline gives it on the next save
        again = self.save(
            name,
            ("Send the price list", COLLEAGUE[1], "2026-12-10"),
            ("Plan the rollout", COLLEAGUE[1], "2026-12-20"),
        )
        self.assertEqual([t["action"] for t in again["tasks"]], ["Plan the rollout"])
        self.assertEqual(again["not_given"], [])

    def test_a_name_that_matches_nobody_gets_no_task(self):
        name = self.started()

        saved = self.save(
            name, ("Call the bank", "Someone Else, Accounts", "2026-12-10")
        )

        self.assertEqual(saved["tasks"], [])
        self.assertFalse(
            frappe.get_doc("HD Meeting Minutes", name).action_items[0].task
        )

    def test_the_organiser_gets_their_own_task_without_an_email(self):
        name = self.started()
        self.sendmail.reset_mock()

        saved = self.save(name, ("Share the deck", ORGANISER[1], "2026-12-10"))

        self.assertEqual(self.assignees(saved["tasks"][0]["task"]), [ORGANISER[0]])
        self.assertEqual(self.mails_to(ORGANISER[0]), [])

    def test_a_sales_employee_is_emailed_but_given_no_task(self):
        from helpdesk.content_team import SALES_EMPLOYEE_ROLE

        # not in the meeting: any active employee can be named
        frappe.get_doc("User", OTHER[0]).add_roles(SALES_EMPLOYEE_ROLE)
        name = self.started()
        self.sendmail.reset_mock()

        saved = self.save(name, ("Send the quote", OTHER[1], "2026-12-10"))

        self.assertEqual(saved["tasks"], [])
        self.assertEqual(len(self.mails_to(OTHER[0])), 1)


class TestNeedsAttention(BoardCase):
    """Meetings in the sidebar's "Needs your attention" card (meeting_attention)."""

    def attention(self, user: str) -> dict:
        from helpdesk.meeting_attention import meeting_attention

        return meeting_attention(user)

    def later_today(self, **values) -> str:
        name = self.schedule(**values)["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=30), add_to_date(now, minutes=60))
        return name

    def test_a_request_waits_for_an_answer(self):
        name = self.later_today(requested=json.dumps([OTHER[0]]))

        self.assertEqual(self.attention(OTHER[0])["requests"], 1)
        # not attending until they accept
        self.assertEqual(self.attention(OTHER[0])["today"], 0)
        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Accepted")
        after = self.attention(OTHER[0])
        self.assertEqual((after["requests"], after["today"]), (0, 1))

    def test_today_counts_the_meetings_still_to_come(self):
        self.later_today()
        done = self.schedule(start="16:00", end="16:30")["name"]
        now = now_datetime()
        self.move(done, add_to_date(now, minutes=-50), add_to_date(now, minutes=-20))
        self.as_user(ORGANISER[0], meetings.start_meeting, done)
        self.as_user(ORGANISER[0], meetings.stop_meeting, done)

        self.assertEqual(self.attention(COLLEAGUE[0])["today"], 1)
        self.assertEqual(self.attention(ORGANISER[0])["today"], 1)
        self.assertEqual(self.attention(OTHER[0])["total"], 0)

    def test_the_organiser_closes_a_meeting_and_writes_its_minutes(self):
        name = self.started()
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-40), add_to_date(now, minutes=-5))

        self.assertEqual(self.attention(ORGANISER[0])["to_close"], 1)
        # only the organiser closes it
        self.assertEqual(self.attention(COLLEAGUE[0])["to_close"], 0)

        self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        after = self.attention(ORGANISER[0])
        self.assertEqual((after["to_close"], after["minutes_due"]), (0, 1))

        self.as_user(
            ORGANISER[0],
            meetings.save_minutes,
            name,
            json.dumps(TestMinutes.minutes(self)),
        )
        self.assertEqual(self.attention(ORGANISER[0])["minutes_due"], 0)

    def test_the_sidebar_counts_meetings_next_to_follow_ups(self):
        from helpdesk.api.sidebar import get_nav_counts
        from helpdesk.content_team import SALES_EMPLOYEE_ROLE

        self.later_today()
        frappe.get_doc("User", COLLEAGUE[0]).add_roles(SALES_EMPLOYEE_ROLE)

        counts = self.as_user(COLLEAGUE[0], get_nav_counts)["follow_ups"]

        self.assertEqual(counts["meetings"]["today"], 1)
        # a Sales Employee's card holds only their meetings
        self.assertEqual(counts["total"], 0)


class TestMeetingAccess(BoardCase):
    """HD Meeting itself (the REST API, reports, Link fields) follows the Meetings
    page: its organizer, the people in it, its ticket's or task's readers, managers."""

    def can_read(self, user: str, name: str) -> bool:
        return frappe.has_permission("HD Meeting", "read", doc=name, user=user)

    def listed(self, user: str) -> list[str]:
        return self.as_user(user, frappe.get_list, "HD Meeting", pluck="name")

    def test_only_the_people_in_it_read_a_meeting(self):
        name = self.schedule()["name"]

        self.assertTrue(self.can_read(ORGANISER[0], name))
        self.assertTrue(self.can_read(COLLEAGUE[0], name))
        self.assertFalse(self.can_read(OTHER[0], name))
        self.assertIn(name, self.listed(ORGANISER[0]))
        self.assertIn(name, self.listed(COLLEAGUE[0]))
        self.assertNotIn(name, self.listed(OTHER[0]))
        with self.assertRaises(frappe.PermissionError):
            self.as_user(OTHER[0], frappe.client.get, "HD Meeting", name)

    def test_a_requested_person_reads_it_too(self):
        name = self.schedule(people=(), requested=json.dumps([OTHER[0]]))["name"]

        self.assertTrue(self.can_read(OTHER[0], name))
        self.assertIn(name, self.listed(OTHER[0]))

    def test_a_manager_reads_every_meeting(self):
        name = self.schedule()["name"]
        frappe.get_doc("User", OTHER[0]).add_roles("Agent Manager")

        self.assertTrue(self.can_read(OTHER[0], name))
        self.assertIn(name, self.listed(OTHER[0]))
