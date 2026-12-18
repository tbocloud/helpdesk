"""The Digital Marketing Head follows the Digital team's tasks and gives them out.

See docs/workspace-pages.md "Who sees which tasks" and "What a Project Coordinator may do".
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.meetings import sees_every_meeting
from helpdesk.api.work import can_see_overview
from helpdesk.content_team import DM_COORDINATOR_ROLE, DM_EMPLOYEE_ROLE
from helpdesk.tasky.permissions import get_headed_projects, heads_project
from helpdesk.test_utils import (
    call_as_user,
    get_visible_tasks,
    hand_over_task_as,
    hold_commits,
    make_assigned_task,
    make_content_user,
    make_dm_head,
    make_project,
    make_tasky_user,
)

HEAD = ("head@dm-head-tasks.example", "Digital Head")
COORD = ("coord@dm-head-tasks.example", "Digital Coordinator")
DESIGNER = ("designer@dm-head-tasks.example", "Digital Designer")
# a DM Employee on no project
WRITER = ("writer@dm-head-tasks.example", "Digital Writer")
DEV = ("dev@dm-head-tasks.example", "Other Developer")
PM = ("pm@dm-head-tasks.example", "Project Manager")
ADMIN_HEAD = ("admin-head@dm-head-tasks.example", "Admin Digital Head")


class TestDmHeadTasks(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        make_dm_head(*HEAD)
        make_content_user(*COORD, DM_COORDINATOR_ROLE)
        for person in (DESIGNER, WRITER):
            make_content_user(*person, DM_EMPLOYEE_ROLE)
        make_tasky_user(*DEV)
        make_tasky_user(*PM, roles=("Project Manager",))
        # the head is on neither project's team
        self.digital = self.project("Head Test Campaign", "Digital")
        self.other = self.project("Head Test Website", "Web Development")
        self.task = self.give("Campaign poster", self.digital, DESIGNER)
        self.elsewhere = self.give("Website banner", self.other, DESIGNER)
        self.not_theirs = self.give("Website form", self.other, DEV)

    def project(self, name: str, department: str) -> str:
        members = [(DESIGNER[0], "Developer"), (DEV[0], "Developer")]
        project = make_project(name, members=members, owner=PM[0]).name
        frappe.db.set_value("Project", project, "custom_department", department)
        return project

    def give(self, subject: str, project: str, person: tuple) -> str:
        return make_assigned_task(project, subject, person[0], PM[0])

    def call(self, method: str, **kwargs):
        return call_as_user(HEAD[0], f"helpdesk.{method}", **kwargs)

    def test_sees_the_digital_projects_and_every_dm_employees_tasks(self):
        self.assertIn(self.task, get_visible_tasks(HEAD[0], self.digital))
        self.assertEqual(set(get_visible_tasks(HEAD[0], self.other)), {self.elsewhere})
        for task, readable in (
            (self.task, True),
            (self.elsewhere, True),
            (self.not_theirs, False),
        ):
            self.assertEqual(
                bool(frappe.has_permission("Task", "read", task, user=HEAD[0])),
                readable,
            )
        listed = {p["name"] for p in self.call("tasky.api.get_projects")}
        self.assertIn(self.digital, listed)
        self.assertNotIn(self.other, listed)

    def test_assigns_to_a_dm_employee_outside_the_team(self):
        detail = self.call("tasky.api.get_project_detail", project=self.digital)
        self.assertTrue(detail["can_add_tasks"] and detail["can_coordinate"])
        self.assertTrue(detail["can_bring_in_people"])
        self.assertFalse(detail["can_manage"])
        task = self.call(
            "tasky.api.add_task",
            project=self.digital,
            task_name="Festival captions",
            estimated_hours=1,
            assigned_to=WRITER[0],
        )
        self.assertEqual(frappe.get_doc("Task", task["name"]).assignees(), [WRITER[0]])

    def test_reassigns_and_hands_over_the_teams_tasks(self):
        self.call("tasky.api.update_task", task=self.task, assigned_to=WRITER[0])
        self.assertEqual(frappe.get_doc("Task", self.task).assignees(), [WRITER[0]])
        hand_over_task_as(HEAD[0], self.task, DESIGNER[0])
        self.assertEqual(frappe.get_doc("Task", self.task).assignees(), [DESIGNER[0]])

    def test_changes_nothing_in_other_departments(self):
        for method, kwargs in (
            (
                "add_task",
                {"project": self.other, "task_name": "X", "estimated_hours": 1},
            ),
            ("update_task", {"task": self.elsewhere, "assigned_to": DEV[0]}),
        ):
            with self.assertRaises(frappe.PermissionError, msg=method):
                self.call(f"tasky.api.{method}", **kwargs)
        self.assertFalse(
            frappe.has_permission("Task", "delete", self.task, user=HEAD[0])
        )

    def test_the_team_page_lists_the_dm_employees(self):
        team = self.call("api.work.get_team_workload")
        people = {row["user"]: row for row in team["people"]}
        self.assertLessEqual({DESIGNER[0], WRITER[0], COORD[0]}, set(people))
        # on the Digital project, but not in the DM team
        self.assertNotIn(DEV[0], people)
        self.assertEqual(people[DESIGNER[0]]["open"], 2)
        work = self.call("api.work.get_my_work", user=DESIGNER[0])
        self.assertLessEqual(
            {self.task, self.elsewhere}, {i["name"] for i in work["items"]}
        )
        self.call("api.work.get_project_portfolio")
        self.call("api.capacity.get_capacity")

    def test_the_team_page_keeps_to_the_dm_team_for_an_admin_head(self):
        # an Agent Manager sees every agent; as the head they see only their own people
        make_dm_head(*ADMIN_HEAD, "Agent Manager")
        frappe.db.set_value("Project", self.other, "project_lead", ADMIN_HEAD[0])
        for kwargs in ({}, {"project": self.other}):
            team = call_as_user(
                ADMIN_HEAD[0], "helpdesk.api.work.get_team_workload", **kwargs
            )
            people = {row["user"] for row in team["people"]}
            self.assertIn(DESIGNER[0], people)
            self.assertNotIn(DEV[0], people)
            self.assertNotIn(PM[0], people)

    def test_everyones_meetings_stay_closed(self):
        self.assertFalse(can_see_overview(HEAD[0]))
        self.assertFalse(sees_every_meeting(HEAD[0]))

    def test_a_coordinator_role_gives_no_assigning(self):
        self.assertFalse(heads_project(self.digital, COORD[0]))
        self.assertEqual(get_headed_projects(COORD[0]), [])
        with self.assertRaises(frappe.PermissionError):
            call_as_user(
                COORD[0],
                "helpdesk.tasky.api.add_task",
                project=self.digital,
                task_name="X",
                estimated_hours=1,
            )
