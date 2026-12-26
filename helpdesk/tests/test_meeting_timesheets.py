"""A completed meeting's Timesheets: one for each person in it, from its start to its
stop, extra time included (docs/meetings.md)."""

import json

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from helpdesk.api import meetings
from helpdesk.test_utils import get_meeting_timesheets, make_employee, make_project
from helpdesk.tests.test_meeting_board import BoardCase
from helpdesk.tests.test_team_meetings import COLLEAGUE, ORGANISER, OTHER


class TestMeetingTimesheets(BoardCase):
    def held(self, ran: int, **values) -> str:
        """A meeting planned for 30 minutes that ran `ran` minutes, stopped now."""
        name = self.schedule(**values)["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.stop_after(name, ran)
        return name

    def stop_after(self, name: str, ran: int):
        """The organiser starts the meeting, which then runs `ran` minutes to now."""
        self.as_user(ORGANISER[0], meetings.start_meeting, name)
        frappe.db.set_value(
            "HD Meeting", name, "started_at", add_to_date(now_datetime(), minutes=-ran)
        )
        self.as_user(ORGANISER[0], meetings.stop_meeting, name)

    def test_everyone_in_it_gets_a_timesheet_from_its_start_to_its_stop(self):
        employee = make_employee(COLLEAGUE[0], COLLEAGUE[1]).name
        name = self.held(ran=45)
        meeting = frappe.get_doc("HD Meeting", name)

        sheets = {s.owner: s for s in get_meeting_timesheets(name)}
        # the person assigned and whoever scheduled it
        self.assertEqual(set(sheets), {ORGANISER[0], COLLEAGUE[0]})
        mine = sheets[COLLEAGUE[0]]
        self.assertEqual(mine.employee, employee)
        self.assertEqual(mine.docstatus, 1)
        # 45 minutes: the 30 planned and 15 extra
        self.assertEqual(mine.hours, 0.75)
        self.assertEqual(get_datetime(mine.from_time), get_datetime(meeting.started_at))
        self.assertIn("45 min (planned 30 min, 15 min extra)", mine.description)
        # a meeting doesn't use up a customer's support hours
        self.assertEqual(mine.custom_billable, 0)
        # no Employee record: still logged, as theirs
        self.assertIsNone(sheets[ORGANISER[0]].employee)

    def test_a_meeting_held_to_time_says_no_extra(self):
        name = self.held(ran=30)

        sheet = get_meeting_timesheets(name)[0]
        self.assertEqual(sheet.hours, 0.5)
        self.assertNotIn("extra", sheet.description)

    def test_only_the_requested_who_accepted_are_logged(self):
        name = self.schedule(requested=json.dumps([OTHER[0]]))["name"]
        self.as_user(OTHER[0], meetings.respond_to_meeting, name, "Accepted")
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.stop_after(name, 30)

        self.assertIn(OTHER[0], {s.owner for s in get_meeting_timesheets(name)})

        declined = self.schedule(
            start="15:00", end="15:30", requested=json.dumps([OTHER[0]])
        )["name"]
        self.as_user(OTHER[0], meetings.respond_to_meeting, declined, "Declined")
        self.move(declined, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.stop_after(declined, 30)

        self.assertNotIn(OTHER[0], {s.owner for s in get_meeting_timesheets(declined)})

    def test_each_person_is_logged_once(self):
        name = self.held(ran=40)

        frappe.get_doc("HD Meeting", name).log_timesheets()

        self.assertEqual(len(get_meeting_timesheets(name)), 2)

    def test_a_meeting_on_a_task_logs_on_the_task_and_its_project(self):
        task = frappe.get_doc(
            {"doctype": "Task", "subject": "Plan the launch", "project": self.project}
        ).insert(ignore_permissions=True)
        name = self.held(ran=30)
        frappe.db.set_value(
            "HD Meeting",
            name,
            # a task's meeting with no project of its own: the task's is used
            {"reference_doctype": "Task", "reference_name": task.name, "project": None},
        )
        for sheet in get_meeting_timesheets(name):
            frappe.get_doc("Timesheet", sheet.name).cancel()

        frappe.get_doc("HD Meeting", name).log_timesheets()

        live = [s for s in get_meeting_timesheets(name) if s.docstatus == 1]
        self.assertEqual(
            {(s.task, s.project) for s in live}, {(task.name, self.project)}
        )

    def test_deleting_the_meeting_cancels_its_timesheets(self):
        name = self.held(ran=30)
        sheets = [s.name for s in get_meeting_timesheets(name)]
        meetings.ensure_role()
        frappe.get_doc("User", OTHER[0]).add_roles(meetings.MEETINGS_ADMIN_ROLE)

        self.as_user(OTHER[0], meetings.delete_meeting, name)

        self.assertFalse(frappe.db.exists("HD Meeting", name))
        self.assertEqual(
            {frappe.db.get_value("Timesheet", s, "docstatus") for s in sheets}, {2}
        )
        self.assertEqual(get_meeting_timesheets(name), [])

    def test_a_meeting_stopped_at_once_logs_nothing(self):
        name = self.started()
        frappe.db.set_value("HD Meeting", name, "started_at", now_datetime())
        self.as_user(ORGANISER[0], meetings.stop_meeting, name)

        self.assertEqual(get_meeting_timesheets(name), [])


class TestMeetingProject(BoardCase):
    """Every team meeting is for a project: its timesheets and the tasks from its
    minutes go there, instead of reading as "No project"."""

    def test_a_meeting_needs_a_project(self):
        with self.assertRaisesRegex(frappe.ValidationError, "Pick the project"):
            self.schedule(project=None)

    def test_a_closed_project_is_refused(self):
        frappe.db.set_value("Project", self.meeting_project, "status", "Completed")

        with self.assertRaisesRegex(frappe.ValidationError, "open project"):
            self.schedule()

    def test_a_project_the_organiser_cant_see_is_refused(self):
        hidden = make_project("Someone else's project").name

        with self.assertRaisesRegex(frappe.ValidationError, "not found"):
            self.schedule(project=hidden)

        offered = {
            p.name for p in self.as_user(ORGANISER[0], meetings.get_meeting_projects)
        }
        self.assertIn(self.meeting_project, offered)
        self.assertNotIn(hidden, offered)

    def test_its_timesheets_and_minutes_take_the_project(self):
        name = self.schedule()["name"]
        now = now_datetime()
        self.move(name, add_to_date(now, minutes=-5), add_to_date(now, minutes=25))
        self.as_user(ORGANISER[0], meetings.start_meeting, name)

        minutes = self.as_user(ORGANISER[0], meetings.get_minutes, name)
        self.assertEqual(minutes["default_project"], self.meeting_project)
        detail = self.as_user(ORGANISER[0], meetings.get_meeting, name)
        self.assertEqual(detail["project_name"], "Team meetings")

        self.as_user(ORGANISER[0], meetings.stop_meeting, name)
        frappe.db.set_value(
            "HD Meeting", name, "started_at", add_to_date(now, minutes=-35)
        )
        for sheet in get_meeting_timesheets(name):
            frappe.get_doc("Timesheet", sheet.name).cancel()
        frappe.get_doc("HD Meeting", name).log_timesheets()

        live = [s for s in get_meeting_timesheets(name) if s.docstatus == 1]
        self.assertTrue(live)
        self.assertEqual({s.project for s in live}, {self.meeting_project})

    def test_editing_keeps_the_project_unless_another_is_picked(self):
        name = self.schedule()["name"]
        other = make_project(
            "Second project", members=[(ORGANISER[0], "Developer")]
        ).name
        values = {
            "meeting": name,
            "subject": "Sales review",
            "starts_on": self.at("10:00"),
            "ends_on": self.at("10:30"),
            "attendees": json.dumps([COLLEAGUE[0]]),
            "meeting_type": "Weekly review",
            "agenda": "Go through the numbers",
        }

        self.as_user(ORGANISER[0], meetings.update_team_meeting, **values)
        self.assertEqual(
            frappe.db.get_value("HD Meeting", name, "project"), self.meeting_project
        )
        self.as_user(
            ORGANISER[0], meetings.update_team_meeting, project=other, **values
        )
        self.assertEqual(frappe.db.get_value("HD Meeting", name, "project"), other)

        # scheduled before projects were asked for: an edit must pick one
        frappe.db.set_value("HD Meeting", name, "project", None)
        with self.assertRaisesRegex(frappe.ValidationError, "Pick the project"):
            self.as_user(ORGANISER[0], meetings.update_team_meeting, **values)
