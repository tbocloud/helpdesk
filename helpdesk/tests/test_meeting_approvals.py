"""Meeting types' approvers and branches, the time a meeting took, and every MOM in one
PDF (docs/meetings.md)."""

import json
from unittest.mock import patch
from urllib.parse import quote

import frappe
from frappe.utils import add_to_date, now_datetime

from helpdesk import teams_meetings
from helpdesk.api import meetings
from helpdesk.helpdesk.doctype.hd_meeting import hd_meeting
from helpdesk.helpdesk.doctype.hd_meeting.hd_meeting import timing
from helpdesk.test_utils import (
    get_reminder_messages,
    make_meeting_type,
    make_tasky_user,
)
from helpdesk.tests.test_meeting_board import BoardCase
from helpdesk.tests.test_team_meetings import COLLEAGUE, ORGANISER, OTHER

APPROVER = ("approver.team@team-meetings.example", "Deepa Nair")
# the Outlook calls themselves, before a test mocks them
REAL_CREATE = teams_meetings.create_approval_event
REAL_CANCEL = teams_meetings.cancel_approval_event
INTERNAL = "Internal meeting"


class ApprovalCase(BoardCase):
    def setUp(self):
        super().setUp()
        make_tasky_user(*APPROVER)
        frappe.db.set_value("HD Agent", APPROVER[0], "is_active", 1)

    def approval(self, name: str) -> str:
        return frappe.db.get_value("HD Meeting", name, "approval_status")

    def mails(self, subject_part: str) -> list[dict]:
        return [
            c.kwargs
            for c in self.sendmail.call_args_list
            if subject_part in c.kwargs.get("subject", "")
        ]


class TestTypeApprover(ApprovalCase):
    def setUp(self):
        super().setUp()
        make_meeting_type(INTERNAL, approver=APPROVER[0])

    def test_the_approver_is_asked_with_the_date_and_time(self):
        name = self.schedule(meeting_type=INTERNAL)["name"]
        meeting = frappe.get_doc("HD Meeting", name)

        self.assertEqual(self.approval(name), "Pending")
        self.assertEqual(meeting.approver, APPROVER[0])
        # a note in TBO Support and an email, both saying when it is
        note = get_reminder_messages(APPROVER[0], name)[0]
        self.assertIn("asks you to approve", note)
        self.assertIn(meeting.when_label(), note)
        self.assertRegex(meeting.when_label(), r"\d{4}, \d{1,2}:\d{2} [AP]M – ")
        mail = self.mails("Approval needed")[0]
        self.assertEqual(mail["recipients"], [APPROVER[0]])
        self.assertIn(meeting.when_label(), mail["subject"])

    def test_it_waits_for_the_approval_before_it_starts(self):
        name = self.schedule(meeting_type=INTERNAL)["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))

        self.assertFalse(
            self.as_user(ORGANISER[0], meetings.get_meeting, name)["can_start"]
        )
        with self.assertRaisesRegex(frappe.ValidationError, "approve"):
            self.as_user(ORGANISER[0], meetings.start_meeting, name)

        # the approver finds it among their meetings, waiting for them
        row = next(
            m
            for m in self.board(APPROVER[0], view="all")["meetings"]
            if m["name"] == name
        )
        self.assertTrue(row["needs_my_approval"])
        self.sendmail.reset_mock()
        self.as_user(APPROVER[0], meetings.answer_approval, name, "Approved")

        self.assertEqual(self.approval(name), "Approved")
        self.assertTrue(self.mails("Meeting approved"))
        self.assertTrue(
            self.as_user(ORGANISER[0], meetings.get_meeting, name)["can_start"]
        )
        self.as_user(ORGANISER[0], meetings.start_meeting, name)

    def test_not_even_a_meetings_admin_starts_it_before_the_approval(self):
        meetings.ensure_role()
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)
        name = self.schedule(meeting_type=INTERNAL)["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))

        for user in (ORGANISER[0], OTHER[0]):
            self.assertFalse(
                self.as_user(user, meetings.get_meeting, name)["can_start"]
            )
            with self.assertRaisesRegex(frappe.ValidationError, "approve"):
                self.as_user(user, meetings.start_meeting, name)
        self.assertEqual(frappe.db.get_value("HD Meeting", name, "status"), "Scheduled")

    def test_the_sidebar_and_the_approvals_card_list_what_waits_for_me(self):
        from helpdesk.api import sidebar

        first = self.schedule(meeting_type=INTERNAL)["name"]
        self.day = frappe.utils.add_days(self.day, 1)
        second = self.schedule(meeting_type=INTERNAL)["name"]
        self.day = frappe.utils.add_days(self.day, 1)
        self.schedule()  # no approver

        counts = self.as_user(APPROVER[0], sidebar.get_nav_counts)
        self.assertEqual(counts["meeting_approvals"], 2)
        board = self.board(APPROVER[0], view="approvals", sort="date_desc")
        self.assertEqual(board["counts"]["approvals"], 2)
        # the latest first, as the page asks on every card
        self.assertEqual([m["name"] for m in board["meetings"]], [second, first])
        self.assertTrue(all(m["needs_my_approval"] for m in board["meetings"]))
        # nothing waits for the organiser
        self.assertEqual(
            self.board(ORGANISER[0], view="approvals")["counts"]["approvals"], 0
        )

        self.as_user(APPROVER[0], meetings.answer_approval, first, "Approved")
        counts = self.as_user(APPROVER[0], sidebar.get_nav_counts)
        self.assertEqual(counts["meeting_approvals"], 1)
        self.assertEqual(
            [m["name"] for m in self.board(APPROVER[0], view="approvals")["meetings"]],
            [second],
        )

    def test_an_approver_keeps_approvals_in_the_sidebar_with_nothing_waiting(self):
        from helpdesk.api import sidebar

        counts = self.as_user(APPROVER[0], sidebar.get_nav_counts)
        self.assertEqual(counts["meeting_approvals"], 0)
        self.assertTrue(counts["meeting_approver"])
        self.assertFalse(
            self.as_user(COLLEAGUE[0], sidebar.get_nav_counts)["meeting_approver"]
        )

        # a turned-off type's approver no longer approves, but for what still waits
        name = self.schedule(meeting_type=INTERNAL)["name"]
        frappe.db.set_value("HD Meeting Type", INTERNAL, "disabled", 1)
        self.assertTrue(meetings.is_meeting_approver(APPROVER[0]))
        self.as_user(APPROVER[0], meetings.answer_approval, name, "Approved")
        self.assertFalse(meetings.is_meeting_approver(APPROVER[0]))

    def test_a_rejection_needs_a_reason_and_cancels_the_meeting(self):
        name = self.schedule(meeting_type=INTERNAL)["name"]

        with self.assertRaises(frappe.ValidationError):
            self.as_user(APPROVER[0], meetings.answer_approval, name, "Rejected")
        self.sendmail.reset_mock()
        self.as_user(
            APPROVER[0],
            meetings.answer_approval,
            name,
            "Rejected",
            "Clashes with audit",
        )

        meeting = frappe.get_doc("HD Meeting", name)
        self.assertEqual(
            (meeting.status, meeting.approval_status), ("Cancelled", "Rejected")
        )
        self.assertIn("Clashes with audit", meeting.cancel_reason)
        # the organizer and the people in it hear why
        self.assertTrue(self.mails("Meeting rejected"))
        self.assertIn(
            COLLEAGUE[0],
            [r for m in self.mails("Meeting rejected") for r in m["recipients"]],
        )
        with self.assertRaises(frappe.ValidationError):
            self.as_user(APPROVER[0], meetings.answer_approval, name, "Approved")

    def test_only_the_approver_or_a_meetings_admin_answers(self):
        name = self.schedule(meeting_type=INTERNAL)["name"]

        for user in (ORGANISER[0], COLLEAGUE[0]):
            with self.assertRaises(frappe.PermissionError):
                self.as_user(user, meetings.answer_approval, name, "Approved")

        meetings.ensure_role()
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)
        detail = self.as_user(OTHER[0], meetings.get_meeting, name)
        self.assertTrue(detail["can_approve"])
        self.assertFalse(detail["needs_my_approval"])
        self.as_user(OTHER[0], meetings.answer_approval, name, "Approved")
        self.assertEqual(self.approval(name), "Approved")
        # the approver hears it was answered for them
        self.assertTrue(
            any(
                "for you as Meetings Admin" in m
                for m in get_reminder_messages(APPROVER[0], name)
            )
        )

    def test_the_approver_scheduling_it_approves_it_at_once(self):
        make_meeting_type(INTERNAL, approver=ORGANISER[0])
        name = self.schedule(meeting_type=INTERNAL)["name"]
        self.assertEqual(self.approval(name), "Approved")
        self.assertFalse(self.mails("Approval needed"))

    def test_a_new_time_asks_again_and_other_changes_keep_the_approval(self):
        name = self.schedule(meeting_type=INTERNAL)["name"]
        self.as_user(APPROVER[0], meetings.answer_approval, name, "Approved")
        values = {
            "meeting": name,
            "subject": "Sales review",
            "starts_on": self.at("10:00"),
            "ends_on": self.at("10:30"),
            "attendees": json.dumps([COLLEAGUE[0]]),
            "meeting_type": INTERNAL,
        }

        self.as_user(
            ORGANISER[0], meetings.update_team_meeting, agenda="New agenda", **values
        )
        self.assertEqual(self.approval(name), "Approved")

        self.sendmail.reset_mock()
        values["starts_on"], values["ends_on"] = self.at("11:00"), self.at("11:30")
        self.as_user(
            ORGANISER[0], meetings.update_team_meeting, agenda="New agenda", **values
        )
        self.assertEqual(self.approval(name), "Pending")
        self.assertTrue(self.mails("Approval needed"))


class TestApprovalInOutlook(ApprovalCase):
    """With Outlook connected, the branch's approver gets an Outlook meeting request
    for the meeting's time, beside the note in TBO Support, and it is withdrawn once
    it no longer stands."""

    def setUp(self):
        super().setUp()
        make_meeting_type(INTERNAL, branches=[("ERP team", APPROVER[0])])
        for name, value in (
            (
                "is_enabled",
                patch.object(teams_meetings, "is_enabled", return_value=True),
            ),
            (
                "create",
                patch.object(
                    teams_meetings, "create_approval_event", return_value="EVT-1"
                ),
            ),
            ("cancel", patch.object(teams_meetings, "cancel_approval_event")),
        ):
            setattr(self, name, value.start())
            self.addCleanup(value.stop)

    def schedule_erp(self) -> str:
        return self.schedule(meeting_type=INTERNAL, branch="ERP team")["name"]

    def event_id(self, name: str) -> str | None:
        return frappe.db.get_value("HD Meeting", name, "approval_event_id")

    def test_the_approver_gets_an_outlook_request_and_a_note(self):
        name = self.schedule_erp()
        meeting = frappe.get_doc("HD Meeting", name)

        self.create.assert_called_once()
        doc, email, full_name, body = self.create.call_args.args
        self.assertEqual((doc.name, email, full_name), (name, APPROVER[0], APPROVER[1]))
        self.assertIn(meeting.when_label(), body)
        self.assertIn("Open in TBO Support", body)
        self.assertEqual(self.event_id(name), "EVT-1")
        # the note in TBO Support, which opens the meeting to approve it
        self.assertIn(
            "asks you to approve", get_reminder_messages(APPROVER[0], name)[0]
        )
        # Outlook carries it: no second email
        self.assertFalse(self.mails("Approval needed"))

    def test_it_starts_only_once_the_approver_accepts_and_the_request_goes(self):
        name = self.schedule_erp()
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        with self.assertRaisesRegex(frappe.ValidationError, "approve"):
            self.as_user(ORGANISER[0], meetings.start_meeting, name)

        self.as_user(APPROVER[0], meetings.answer_approval, name, "Approved")

        self.cancel.assert_called_once()
        _doc, event_id, comment = self.cancel.call_args.args
        self.assertEqual(event_id, "EVT-1")
        self.assertIn("Approved by", comment)
        self.assertIsNone(self.event_id(name))
        self.as_user(ORGANISER[0], meetings.start_meeting, name)
        self.assertEqual(
            frappe.db.get_value("HD Meeting", name, "status"), "In Progress"
        )

    def test_a_rejection_withdraws_the_request(self):
        name = self.schedule_erp()
        self.as_user(
            APPROVER[0],
            meetings.answer_approval,
            name,
            "Rejected",
            "Clashes with audit",
        )
        self.cancel.assert_called_once()
        self.assertIn("Clashes with audit", self.cancel.call_args.args[2])
        self.assertIsNone(self.event_id(name))

    def test_a_move_replaces_the_request_and_a_delete_withdraws_it(self):
        name = self.schedule_erp()
        self.create.return_value = "EVT-2"
        meeting = frappe.get_doc("HD Meeting", name)
        self.as_user(
            ORGANISER[0],
            meetings.update_team_meeting,
            meeting=name,
            subject=meeting.subject,
            starts_on=self.at("11:00"),
            ends_on=self.at("11:30"),
            attendees=json.dumps([COLLEAGUE[0]]),
            meeting_type=INTERNAL,
            agenda=meeting.agenda,
            branch="ERP team",
        )
        self.assertEqual(self.cancel.call_args.args[1], "EVT-1")
        self.assertEqual(self.create.call_count, 2)
        self.assertEqual(self.event_id(name), "EVT-2")

        self.as_user(ORGANISER[0], meetings.delete_meeting, name)
        self.assertEqual(self.cancel.call_args.args[1], "EVT-2")

    def test_the_outlook_request_is_for_the_meetings_time_from_the_organizer(self):
        name = self.schedule(meeting_type=INTERNAL, branch="ERP team")["name"]
        meeting = frappe.get_doc("HD Meeting", name)
        with patch.object(
            teams_meetings, "graph", return_value={"id": "EVT-9"}
        ) as graph:
            event_id = REAL_CREATE(meeting, APPROVER[0], APPROVER[1], "<p>body</p>")
            REAL_CANCEL(meeting, event_id, "Approved")

        (method, path, payload), (c_method, c_path, c_payload) = (
            c.args for c in graph.call_args_list
        )
        mailbox = quote(teams_meetings.organizer_mailbox(ORGANISER[0]))
        self.assertEqual((method, path), ("POST", f"/users/{mailbox}/events"))
        self.assertEqual(payload["subject"], f"Approval needed: {meeting.subject}")
        self.assertEqual(
            payload["attendees"][0]["emailAddress"],
            {"address": APPROVER[0], "name": APPROVER[1]},
        )
        self.assertEqual(payload["start"], teams_meetings.graph_time(meeting.starts_on))
        self.assertEqual(payload["end"], teams_meetings.graph_time(meeting.ends_on))
        self.assertEqual(
            (payload["showAs"], payload["responseRequested"]), ("free", False)
        )
        self.assertEqual(event_id, "EVT-9")
        self.assertEqual(
            (c_method, c_path, c_payload),
            ("POST", f"/users/{mailbox}/events/EVT-9/cancel", {"comment": "Approved"}),
        )

    def test_outlook_refusing_falls_back_to_the_email(self):
        self.create.side_effect = teams_meetings.GraphError("Access denied", 403)
        name = self.schedule_erp()

        self.assertIsNone(self.event_id(name))
        mail = self.mails("Approval needed")[0]
        self.assertEqual(mail["recipients"], [APPROVER[0]])
        self.assertTrue(get_reminder_messages(APPROVER[0], name))


class TestBranches(ApprovalCase):
    def setUp(self):
        super().setUp()
        make_meeting_type(
            INTERNAL,
            approver=OTHER[0],
            branches=[("DM department", APPROVER[0]), ("ERP department", OTHER[0])],
        )

    def test_a_branch_approver_keeps_approvals_in_the_sidebar(self):
        self.assertTrue(meetings.is_meeting_approver(APPROVER[0]))
        self.assertFalse(meetings.is_meeting_approver(COLLEAGUE[0]))

    def test_a_type_with_branches_needs_one_and_its_approver_approves(self):
        with self.assertRaisesRegex(frappe.ValidationError, "branch"):
            self.schedule(meeting_type=INTERNAL)
        with self.assertRaisesRegex(frappe.ValidationError, "not a branch"):
            self.schedule(meeting_type=INTERNAL, branch="Sales")

        name = self.schedule(meeting_type=INTERNAL, branch="dm department")["name"]

        meeting = frappe.get_doc("HD Meeting", name)
        self.assertEqual(
            (meeting.branch, meeting.approver), ("DM department", APPROVER[0])
        )
        self.assertTrue(get_reminder_messages(APPROVER[0], name))
        self.assertFalse(get_reminder_messages(OTHER[0], name))

    def test_the_branch_approver_is_emailed_first_and_again_when_it_moves(self):
        name = self.schedule(
            meeting_type=INTERNAL, branch="DM department", people=(COLLEAGUE, OTHER)
        )["name"]

        sent = [c.kwargs for c in self.sendmail.call_args_list]
        # the approval request is the first mail of the request, before the invitations
        self.assertEqual(sent[0]["recipients"], [APPROVER[0]])
        self.assertIn("Approval needed", sent[0]["subject"])
        self.assertEqual(sent[0]["send_priority"], hd_meeting.APPROVAL_MAIL_PRIORITY)
        self.assertGreater(len(sent), 1, "the people are invited too")
        self.assertTrue(all(m.get("send_priority", 1) == 1 for m in sent[1:]))
        # and the note in TBO Support
        self.assertTrue(get_reminder_messages(APPROVER[0], name))

        self.sendmail.reset_mock()
        meeting = frappe.get_doc("HD Meeting", name)
        self.as_user(
            ORGANISER[0],
            meetings.update_team_meeting,
            meeting=name,
            subject=meeting.subject,
            starts_on=self.at("11:00"),
            ends_on=self.at("11:30"),
            attendees=json.dumps([COLLEAGUE[0], OTHER[0]]),
            meeting_type=INTERNAL,
            agenda=meeting.agenda,
            branch="DM department",
        )
        sent = [c.kwargs for c in self.sendmail.call_args_list]
        self.assertEqual(sent[0]["recipients"], [APPROVER[0]])
        self.assertIn("Approval needed", sent[0]["subject"])
        self.assertTrue(any("Meeting changed" in m["subject"] for m in sent[1:]))

    def test_a_branch_is_named_once(self):
        with self.assertRaisesRegex(frappe.ValidationError, "twice"):
            make_meeting_type(
                "Doubled",
                branches=[("DM department", APPROVER[0]), ("dm department ", OTHER[0])],
            )

    def test_the_types_page_reads_and_saves_branches(self):
        frappe.get_doc("User", ORGANISER[0]).add_roles("Agent Manager")
        self.as_user(
            ORGANISER[0],
            meetings.save_meeting_type,
            json.dumps(
                {
                    "default_duration": 45,
                    "approver": OTHER[0],
                    "branches": [{"branch": "Support", "approver": APPROVER[0]}],
                }
            ),
            name=INTERNAL,
        )

        saved = next(
            t
            for t in self.as_user(ORGANISER[0], meetings.get_meeting_types)["types"]
            if t["name"] == INTERNAL
        )
        self.assertEqual(saved["default_duration"], 45)
        self.assertEqual(
            saved["branches"],
            [
                {
                    "branch": "Support",
                    "approver": APPROVER[0],
                    "approver_name": APPROVER[1],
                }
            ],
        )
        # agents read the types, but may not change them
        with self.assertRaises(frappe.PermissionError):
            self.as_user(
                COLLEAGUE[0],
                meetings.save_meeting_type,
                json.dumps({"default_duration": 30}),
                name=INTERNAL,
            )


class TestTimeTaken(ApprovalCase):
    def held(self, planned: int, started_after: int, ran: int) -> frappe._dict:
        """A meeting planned for `planned` minutes, started `started_after` minutes past
        its start, that ran for `ran` minutes."""
        start = add_to_date(now_datetime(), hours=-5)
        name = self.schedule()["name"]
        frappe.db.set_value(
            "HD Meeting",
            name,
            {
                "starts_on": start,
                "ends_on": add_to_date(start, minutes=planned),
                "started_at": add_to_date(start, minutes=started_after),
                "completed_at": add_to_date(start, minutes=started_after + ran),
                "status": "Completed",
            },
        )
        return frappe.get_doc("HD Meeting", name)

    def test_the_extra_time_is_beyond_the_planned_length(self):
        self.assertEqual(
            timing(self.held(30, 0, 50)),
            {"planned_minutes": 30, "actual_minutes": 50, "extra_minutes": 20},
        )
        # started late but held for its length: no extra time
        self.assertEqual(timing(self.held(30, 15, 30))["extra_minutes"], 0)

    def test_a_running_meeting_counts_to_now(self):
        name = self.started()
        frappe.db.set_value(
            "HD Meeting", name, "started_at", add_to_date(now_datetime(), minutes=-40)
        )
        row = next(m for m in self.board(view="all")["meetings"] if m["name"] == name)
        self.assertEqual((row["planned_minutes"], row["extra_minutes"]), (30, 10))


class TestAllMinutes(ApprovalCase):
    def minuted(self, subject: str, ran: int) -> str:
        name = self.started(subject=subject)
        self.as_user(
            ORGANISER[0],
            meetings.save_minutes,
            name,
            json.dumps(
                {
                    "agenda": "Go through the numbers",
                    "attendees": [{"full_name": ORGANISER[1], "organisation": "TBO"}],
                    "discussion_points": [{"discussion": "Numbers", "outcome": "Fine"}],
                    "action_items": [],
                }
            ),
        )
        self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        started = frappe.db.get_value("HD Meeting", name, "started_at")
        frappe.db.set_value(
            "HD Meeting", name, "completed_at", add_to_date(started, minutes=ran)
        )
        return name

    def test_a_meetings_admin_downloads_every_mom_on_the_board_in_one_file(self):
        self.minuted("First review", ran=30)
        self.minuted("Second review", ran=45)
        self.schedule(start="15:00", end="15:30", subject="No minutes yet")

        with self.assertRaises(frappe.PermissionError):
            self.as_user(ORGANISER[0], meetings.download_all_minutes, team=0)

        meetings.ensure_role()
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)
        with patch("shutil.which", return_value=None):
            self.as_user(
                OTHER[0],
                meetings.download_all_minutes,
                view="all",
                team=1,
                search="review",
            )

        html = frappe.response.filecontent
        self.assertIn("First review", html)
        self.assertIn("Second review", html)
        self.assertNotIn("No minutes yet", html)
        # each on pages of its own, the second with its extra time
        self.assertEqual(html.count('class="meeting new-page"'), 1)
        self.assertIn("15 min over the planned time", html)

    def test_nothing_to_download_says_so(self):
        meetings.ensure_role()
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)
        with self.assertRaisesRegex(frappe.ValidationError, "has minutes"):
            self.as_user(
                OTHER[0],
                meetings.download_all_minutes,
                team=1,
                search="nothing like it",
            )
