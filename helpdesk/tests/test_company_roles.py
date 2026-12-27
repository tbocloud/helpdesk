import inspect
from unittest.mock import patch

import frappe

from helpdesk import company_roles, content_team, divisions, sales_team
from helpdesk.api import auth
from helpdesk.api import company_knowledge as knowledge_api
from helpdesk.api import company_roles as roles_api
from helpdesk.api import customer_chats, departments
from helpdesk.api import divisions as divisions_api
from helpdesk.api import employee_onboarding, expenses
from helpdesk.company_role_limits import SALES_FEATURES
from helpdesk.integrations.crm import leads
from helpdesk.integrations.crm.client import CRMClient
from helpdesk.patches.v16_0_3 import company_job_roles as job_roles_patch
from helpdesk.patches.v16_0_3 import company_role_actions_everywhere as actions_patch
from helpdesk.patches.v16_0_3 import (
    company_role_names_match_job_roles as role_names_patch,
)
from helpdesk.tasky import permissions
from helpdesk.test_utils import FakeCRM
from helpdesk.test_utils import company_member as member
from helpdesk.test_utils import company_role_named as role_named
from helpdesk.test_utils import (
    enable_leads,
    frappe_16_controller_check,
    make_assigned_task,
    make_assignment,
    make_project,
    make_task,
    make_ticket,
)
from helpdesk.tests.test_divisions import ANN, BOB, CARA, DivisionCase
from helpdesk.ticket_assignment import working_today
from helpdesk.work_reminders import notify_users


class CompanyRolesCase(DivisionCase):
    """India: Ann an Employee, Cara its Company Admin; KSA: Bob a Sales Executive."""

    def setUp(self):
        super().setUp()
        self.make_india_and_ksa()
        self.erp = FakeCRM(
            users=[
                {"name": ANN, "roles": []},
                {"name": CARA, "roles": []},
            ]
        )
        client = patch.object(CRMClient, "from_settings", lambda *a, **k: self.erp)
        client.start()
        self.addCleanup(client.stop)

    def limit_ann(self, permissions: dict):
        employee = role_named("IND", "Employee")
        roles_api.save_role("IND", "Employee", permissions, name=employee)

    def erp_roles(self, user):
        return {r["role"] for r in self.erp.users[user]["roles"]}


class TestReadyMadeRoles(CompanyRolesCase):
    def test_a_new_company_gets_the_ready_made_roles_and_its_people_theirs(self):
        names = set(
            frappe.get_all(company_roles.ROLE, {"division": "IND"}, pluck="role_name")
        )
        self.assertEqual(names, {name for _p, name, _d in company_roles.PRESETS})
        self.assertEqual(
            member("IND", CARA).company_role, role_named("IND", "Company Admin")
        )
        self.assertEqual(member("IND", ANN).company_role, role_named("IND", "Employee"))

    def test_every_ready_made_role_works_as_the_rule_it_was_made_from(self):
        for preset in company_roles.RULE_PRESETS:
            permissions = company_roles.clean(company_roles.preset_permissions(preset))
            self.assertEqual(
                company_roles.derived_role(
                    permissions, preset == divisions.GROUP_ADMIN, preset
                ),
                preset,
            )

    def test_the_company_super_admin_role_is_locked(self):
        super_admin = role_named("IND", company_roles.SUPER_ADMIN_NAME)
        with self.assertRaises(frappe.ValidationError):
            roles_api.save_role("IND", "Renamed", {}, name=super_admin)
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc(company_roles.ROLE, super_admin)
        self.assertEqual(
            len(company_roles.role_permissions(super_admin)),
            len(company_roles.FEATURES),
        )


class TestChangingRoles(CompanyRolesCase):
    def test_a_role_with_every_lead_makes_its_people_sales_managers_there(self):
        employee = role_named("IND", "Employee")
        permissions = company_roles.role_permissions(employee)
        permissions["leads"] = {"open": 1, "create": 1, "edit": 1, "scope": "company"}
        result = roles_api.save_role("IND", "Employee", permissions, name=employee)
        self.assertEqual(result["erp_problems"], [])
        self.assertIn("Sales Manager", self.erp_roles(ANN))
        # back to none: the role it gave goes, the company stays
        permissions.pop("leads")
        roles_api.save_role("IND", "Employee", permissions, name=employee)
        self.assertNotIn("Sales Manager", self.erp_roles(ANN))

    def test_a_new_role_is_given_from_the_people_list(self):
        made = roles_api.save_role(
            "IND",
            "Caller",
            {"leads": {"open": 1, "create": 1, "scope": "own"}, "home": {"open": 1}},
        )
        divisions_api.set_members(
            "IND",
            [
                {"user": ANN, "company_role": made["name"]},
                {"user": CARA, "company_role": role_named("IND", "Company Admin")},
            ],
        )
        self.assertEqual(member("IND", ANN).role, divisions.DIVISION_SALES_USER)
        self.assertIn("Sales User", self.erp_roles(ANN))

    def test_a_role_of_another_company_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            divisions_api.set_members(
                "IND", [{"user": ANN, "company_role": role_named("KSA", "Employee")}]
            )

    def test_a_role_with_people_isnt_deleted(self):
        with self.assertRaises(frappe.ValidationError):
            roles_api.delete_role(role_named("IND", "Employee"))
        roles_api.delete_role(role_named("IND", "Project Manager"))
        self.assertFalse(role_named("IND", "Project Manager"))

    def test_only_super_admins_and_company_super_admins_change_roles(self):
        frappe.set_user(CARA)
        with self.assertRaises(frappe.PermissionError):
            roles_api.get_roles("IND")
        frappe.set_user("Administrator")
        divisions_api.set_members(
            "IND",
            [
                {"user": ANN, "company_role": role_named("IND", "Employee")},
                {
                    "user": CARA,
                    "company_role": role_named("IND", company_roles.SUPER_ADMIN_NAME),
                },
            ],
        )
        frappe.set_user(CARA)
        answer = roles_api.get_roles()
        self.assertEqual([c["name"] for c in answer["companies"]], ["IND"])
        people = {r["role_name"]: r["people"] for r in answer["roles"]}
        self.assertEqual([p["user"] for p in people["Employee"]], [ANN])
        self.assertEqual(
            [p["user"] for p in people[company_roles.SUPER_ADMIN_NAME]], [CARA]
        )
        self.assertEqual(people["Project Manager"], [])
        with self.assertRaises(frappe.PermissionError):
            roles_api.save_role("KSA", "X", {})


class TestWhatARoleOpens(CompanyRolesCase):
    def test_the_app_gets_the_active_companys_permissions(self):
        self.assertIn("projects", company_roles.active_permissions(ANN))
        self.assertIsNone(company_roles.active_permissions("Administrator"))

    def test_projects_closed_hide_every_project_and_task(self):
        self.limit_ann({"home": {"open": 1}})
        self.assertEqual(permissions.project_query(ANN), "1 = 0")
        self.assertEqual(permissions.task_query(ANN), "1 = 0")
        self.assertFalse(permissions.company_allows_projects("read", ANN))

    def test_a_refused_task_says_which_box_is_missing(self):
        self.limit_ann({"projects": {"open": 1, "scope": "own"}})
        task = frappe.get_doc({"doctype": "Task", "project": "P", "owner": ANN})
        frappe.flags.has_permission_check_logs = []
        try:
            self.assertFalse(permissions.task_has_permission(task, "write", ANN))
            reason = frappe.flags.has_permission_check_logs[0]
        finally:
            frappe.flags.pop("has_permission_check_logs", None)
        self.assertIn("editing", reason)
        self.assertIn("Projects", reason)

    def test_no_objection_fits_this_frappes_rule(self):
        source = inspect.getsource(frappe.permissions.has_controller_permissions)
        every_hook_must_agree = "if not controller_permission" in source
        self.assertEqual(
            company_roles.NO_OBJECTION, True if every_hook_must_agree else None
        )

    def test_under_frappe_16_what_the_role_allows_stays_allowed(self):
        self.limit_ann({"projects": {"open": 1, "edit": 1, "scope": "own"}})
        project = make_project("Frappe 16 rule", members=[(ANN, "Developer")]).name
        task = frappe.get_doc("Task", make_assigned_task(project, "Moved", ANN, CARA))
        with patch.object(company_roles, "NO_OBJECTION", True), patch.object(
            frappe.permissions,
            "has_controller_permissions",
            frappe_16_controller_check,
        ):
            self.assertTrue(frappe.has_permission("Task", "write", task, user=ANN))
            todo = frappe.get_last_doc("ToDo", {"reference_name": task.name})
            self.assertTrue(frappe.has_permission("ToDo", "read", todo, user=ANN))

    def test_leads_follow_the_role_both_ways(self):
        enable_leads()
        self.assertFalse(leads.can_use_leads(ANN), "an Employee has no Leads")
        self.limit_ann({"leads": {"open": 1, "scope": "own"}})
        self.assertTrue(leads.can_use_leads(ANN))
        frappe.set_user(ANN)
        with self.assertRaises(frappe.PermissionError):
            company_roles.require("leads", "create")


class TestWhatARoleDoes(CompanyRolesCase):
    """Create, edit, delete and whose records, on every page."""

    def test_a_missing_tick_refuses_that_action(self):
        self.limit_ann({"meeting-types": {"open": 1, "create": 1, "scope": "company"}})
        doc = frappe.get_doc({"doctype": "HD Meeting Type", "owner": ANN})
        self.assertFalse(company_roles.record_problem(doc, "create", ANN))
        self.assertTrue(company_roles.record_problem(doc, "edit", ANN))
        self.assertTrue(company_roles.record_problem(doc, "delete", ANN))

    def test_anyone_schedules_a_meeting_whatever_the_create_box(self):
        self.limit_ann({"all-meetings": {"open": 1, "scope": "own"}})
        meeting = frappe.get_doc({"doctype": "HD Meeting", "owner": ANN})
        self.assertFalse(company_roles.record_problem(meeting, "create", ANN))
        frappe.set_user(ANN)
        try:
            company_roles.require_record("HD Meeting", "create")
        finally:
            frappe.set_user("Administrator")
        # changing one still follows the role
        self.assertTrue(company_roles.record_problem(meeting, "edit", ANN))
        self.assertTrue(company_roles.record_problem(meeting, "delete", ANN))

    def test_scheduling_from_the_meetings_page_needs_no_create_box(self):
        from helpdesk.api import meetings
        from helpdesk.test_utils import make_meeting_type, make_tasky_user

        self.limit_ann({"all-meetings": {"open": 1, "scope": "own"}})
        make_tasky_user("guest.meeting@company-roles.example", "Gita Rao")
        frappe.db.set_value(
            "HD Agent", "guest.meeting@company-roles.example", "is_active", 1
        )
        make_meeting_type("Roles check")
        # a meeting is for a project its organiser is in
        project = make_project("Roles check project", members=[(ANN, "Developer")]).name
        day = frappe.utils.add_days(frappe.utils.nowdate(), 2)
        frappe.set_user(ANN)
        try:
            name = meetings.schedule_team_meeting(
                subject="Christmas celebration",
                starts_on=f"{day} 16:00:00",
                ends_on=f"{day} 16:30:00",
                attendees='["guest.meeting@company-roles.example"]',
                meeting_type="Roles check",
                agenda="Christmas celebration",
                project=project,
            )["name"]
        finally:
            frappe.set_user("Administrator")
        self.assertEqual(frappe.db.get_value("HD Meeting", name, "scheduled_by"), ANN)

    def test_their_own_records_only(self):
        self.limit_ann({"meeting-types": {"open": 1, "edit": 1, "scope": "own"}})
        mine = frappe.get_doc({"doctype": "HD Meeting Type", "owner": ANN})
        bobs = frappe.get_doc({"doctype": "HD Meeting Type", "owner": BOB})
        self.assertFalse(company_roles.record_problem(mine, "edit", ANN))
        self.assertTrue(company_roles.record_problem(bobs, "edit", ANN))
        self.assertFalse(company_roles.record_has_permission(bobs, "read", ANN))
        self.assertIn(
            "`owner` =", company_roles.record_query(ANN, doctype="HD Meeting Type")
        )

    def test_a_page_the_role_doesnt_open_leaves_its_records_to_the_other_rules(self):
        self.limit_ann({"home": {"open": 1}})
        bobs = frappe.get_doc({"doctype": "HD Meeting Type", "owner": BOB})
        self.assertFalse(company_roles.record_problem(bobs, "delete", ANN))
        self.assertIsNone(company_roles.record_query(ANN, doctype="HD Meeting Type"))

    def test_a_pages_own_endpoint_checks_its_ticks(self):
        self.limit_ann({"company-knowledge": {"open": 1, "scope": "company"}})
        frappe.set_user(ANN)
        item = frappe.get_doc({"doctype": "HD Company Knowledge", "owner": BOB})
        with patch.object(
            knowledge_api.company_knowledge, "can_edit", return_value=True
        ):
            with patch.object(knowledge_api, "_item", return_value=item):
                with patch.object(frappe, "delete_doc") as deleted:
                    with self.assertRaises(frappe.PermissionError):
                        knowledge_api.delete_item("anything")
        deleted.assert_not_called()

    def test_a_record_another_page_saves_on_the_way_isnt_checked(self):
        self.limit_ann({"meeting-types": {"open": 1, "scope": "company"}})
        frappe.set_user(ANN)
        meeting_type = frappe.get_doc(
            {"doctype": "HD Meeting Type", "meeting_type": "Saved on the way"}
        )
        meeting_type.insert(ignore_permissions=True)
        self.assertTrue(frappe.db.exists("HD Meeting Type", meeting_type.name))

    def test_a_project_task_follows_the_projects_ticks_not_my_work(self):
        self.limit_ann({"my-work": {"open": 1, "scope": "company"}})
        in_project = frappe.get_doc({"doctype": "Task", "project": "P", "owner": BOB})
        loose = frappe.get_doc({"doctype": "Task", "owner": BOB})
        self.assertEqual(
            company_roles.record_has_permission(in_project, "write", ANN),
            company_roles.NO_OBJECTION,
        )
        self.assertFalse(company_roles.record_has_permission(loose, "write", ANN))
        company_roles.require_record(in_project, "edit", ANN)
        with self.assertRaises(frappe.PermissionError):
            company_roles.require_record(loose, "edit", ANN)

    def test_pages_on_the_erp_site_check_their_ticks(self):
        self.limit_ann({"expenses": {"open": 1, "scope": "own"}})
        frappe.set_user(ANN)
        with self.assertRaises(frappe.PermissionError):
            expenses.create_expense_claim("Travel", 10, "2026-12-01")

    def test_a_ready_made_role_limits_only_what_it_limited_before(self):
        perms = company_roles.preset_permissions(divisions.EMPLOYEE)
        self.assertEqual(
            perms["timesheets"],
            {"open": 1, "create": 1, "edit": 1, "delete": 1, "scope": "company"},
        )
        self.assertEqual(perms["projects"]["delete"], 0)
        self.assertEqual(perms["projects"]["scope"], "own")

    def test_the_patch_keeps_a_saved_role_working(self):
        employee = role_named("IND", "Employee")
        frappe.db.set_value(
            company_roles.PERMISSION,
            {"parent": employee, "feature": "timesheets"},
            {"can_create": 0, "can_edit": 0, "can_delete": 0, "scope": ""},
        )
        actions_patch.execute()
        self.assertEqual(
            company_roles.role_permissions(employee)["timesheets"],
            {"open": 1, "create": 1, "edit": 1, "delete": 1, "scope": "company"},
        )


class TestRoleLimits(CompanyRolesCase):
    """What Roles & permissions says the hub's own rules keep from a role."""

    # a feature: the `auth.get_user` answer that opens its page
    ANSWERS = {
        "tickets": "can_work_tickets",
        "customer-chats": "can_use_customer_chats",
        "overview": "can_see_team",
        "summaries": "can_see_overview",
        "performance": "in_content_team",
        "dm-report": "can_see_dm_report",
        "ceo-report": "can_see_ceo_report",
        "finance-report": "can_see_finance_report",
        "hr-report": "can_see_hr_report",
        "project-report": "can_see_project_report",
        "templates": "is_project_manager",
        "leads": "can_use_leads",
        "sales-head-report": "can_see_sales_head_report",
        "sales-targets": "can_assign_sales_targets",
        "sales-team": "can_manage_sales_team",
        "my-targets": "has_sales_targets",
    }

    def setUp(self):
        super().setUp()
        content_team.ensure_role()
        for target in (
            "helpdesk.company_role_limits.leads_on",
            "helpdesk.integrations.crm.leads.leads_on",
            "helpdesk.api.customer_chats.enabled",
        ):
            patcher = patch(target, return_value=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def limits_of(self, role_name: str) -> dict:
        role = role_named("IND", role_name)
        return next(r for r in roles_api.get_roles("IND")["roles"] if r["name"] == role)

    def told(self, publish) -> set:
        return {
            c.kwargs["user"]
            for c in publish.call_args_list
            if c.args[:1] == ("helpdesk:access-changed",)
        }

    def test_the_labels_match_what_the_rules_answer(self):
        for _preset, role_name, _for in company_roles.PRESETS:
            divisions_api.set_members(
                "IND",
                [
                    {"user": ANN, "company_role": role_named("IND", role_name)},
                    {"user": CARA, "company_role": role_named("IND", "Company Admin")},
                ],
            )
            role = self.limits_of(role_name)
            frappe.set_user(ANN)
            answers = auth.get_user()
            frappe.set_user("Administrator")
            for feature in role["permissions"]:
                if feature not in self.ANSWERS:
                    continue
                # a wall is told apart by route, in the page
                if "sales" in role["limits"]["walls"] and feature in (
                    "overview",
                    "summaries",
                ):
                    continue
                if "dm" in role["limits"]["walls"] and feature == "tickets":
                    continue
                limit = role["limits"]["features"].get(feature)
                # the menu's Sales area is only for people in sales
                opens = answers[self.ANSWERS[feature]] and (
                    feature not in SALES_FEATURES or answers["in_sales"]
                )
                self.assertEqual(
                    bool(opens),
                    limit is None,
                    f"{role_name}: {feature}: {limit}",
                )

    def test_a_tick_or_another_team_lifts_a_limit(self):
        ticks = {"tickets": {"open": 1}, "sales-dashboard": {"open": 1}}
        limits = roles_api.check_role("IND", ticks)["features"]
        self.assertEqual(limits["tickets"]["kind"], "blocked")
        self.assertIn("Tick Leads", limits["sales-dashboard"]["reason"])
        ticks["leads"] = {"open": 1}
        answer = roles_api.check_role("IND", ticks, team="Sales Employee")
        self.assertEqual(answer["walls"], ["sales"])
        self.assertNotIn("tickets", answer["features"])
        self.assertNotIn("sales-dashboard", answer["features"])

    def test_only_who_manages_the_roles_may_ask(self):
        frappe.set_user(ANN)
        with self.assertRaises(frappe.PermissionError):
            roles_api.check_role("IND", {})

    def test_a_role_lists_its_people(self):
        people = self.limits_of("Employee")["people"]
        self.assertEqual([p["user"] for p in people], [ANN])
        self.assertTrue(people[0]["full_name"])
        self.assertEqual(self.limits_of("Sales Head")["people"], [])

    def test_a_changed_role_reaches_its_peoples_open_tabs(self):
        with patch("frappe.publish_realtime") as publish:
            self.limit_ann({"home": {"open": 1}})
        self.assertEqual(self.told(publish), {ANN})
        with patch("frappe.publish_realtime") as publish:
            divisions_api.set_members(
                "IND",
                [
                    {"user": ANN, "company_role": role_named("IND", "Sales Head")},
                    {"user": CARA, "company_role": role_named("IND", "Company Admin")},
                ],
            )
        self.assertEqual(self.told(publish), {ANN})


class TestJobRoles(CompanyRolesCase):
    """The hub's job roles (DM Employee, Sales Head, ...) come from company roles."""

    def setUp(self):
        super().setUp()
        content_team.ensure_role()

    def put_ann_on(self, role_name: str):
        divisions_api.set_members(
            "IND",
            [
                {"user": ANN, "company_role": role_named("IND", role_name)},
                {"user": CARA, "company_role": role_named("IND", "Company Admin")},
            ],
        )

    def job_roles_of(self, user: str) -> set:
        return set(frappe.get_roles(user)) & set(company_roles.JOB_ROLES)

    def test_each_job_role_has_a_ready_made_role_giving_it_alone(self):
        for preset in set(company_roles.JOB_ROLES):
            permissions = company_roles.clean(company_roles.preset_permissions(preset))
            self.assertEqual(
                company_roles.job_roles(permissions, company_roles.preset_team(preset)),
                {preset},
                preset,
            )
            self.assertEqual(
                company_roles.derived_role(permissions, False, preset),
                divisions.EMPLOYEE,
                preset,
            )

    def test_a_ready_made_role_has_the_name_of_the_job_role_it_gives(self):
        names = {preset: name for preset, name, _description in company_roles.PRESETS}
        for job_role in company_roles.JOB_ROLES:
            self.assertEqual(names[job_role], job_role)

    def test_the_page_says_what_a_role_gives_on_both_sites(self):
        gives = {
            r["role_name"]: r["gives"] for r in roles_api.get_roles("IND")["roles"]
        }
        self.assertEqual(gives["DM Employee"], {"hub": ["DM Employee"], "erp": None})
        self.assertEqual(gives["Sales User"], {"hub": [], "erp": "Sales User"})
        self.assertEqual(gives["Company Admin"], {"hub": [], "erp": "Sales Manager"})
        # as it is edited, before it is saved
        ticks = {"leads": {"open": 1, "scope": "own"}, "sales-team": {"open": 1}}
        self.assertEqual(
            roles_api.check_role("IND", ticks)["gives"],
            {"hub": ["Sales Head"], "erp": "Sales User"},
        )

    def test_the_patch_renames_only_untouched_ready_made_roles(self):
        def rename(role, name):
            frappe.db.set_value(company_roles.ROLE, role, "role_name", name)

        def name_of(role):
            return frappe.db.get_value(company_roles.ROLE, role, "role_name")

        digital = role_named("IND", "DM Employee")
        writer = role_named("IND", "Content Team")
        erp = role_named("IND", "ERP Employee")
        erp_ksa = role_named("KSA", "ERP Employee")
        rename(digital, "Digital team")
        rename(writer, "Our writers")
        rename(erp, "ERP team")
        rename(erp_ksa, "ERP team")
        # India has another role with the new name
        rename(role_named("IND", "Sales Head"), "ERP Employee")
        role_names_patch.execute()
        self.assertEqual(name_of(digital), "DM Employee")
        self.assertEqual(name_of(writer), "Our writers")
        self.assertEqual(name_of(erp), "ERP team")
        self.assertEqual(name_of(erp_ksa), "ERP Employee")

    def test_the_ticks_and_team_decide_the_job_roles(self):
        job = company_roles.job_roles
        opened = {"open": 1}
        self.assertEqual(
            job({"content-calendar": {"open": 1, "edit": 1}}),
            {content_team.DM_COORDINATOR_ROLE},
        )
        self.assertEqual(
            job({"content-calendar": opened}), {content_team.CONTENT_TEAM_ROLE}
        )
        self.assertEqual(
            job({"content-calendar": opened}, content_team.DM_EMPLOYEE_ROLE),
            {content_team.DM_EMPLOYEE_ROLE},
        )
        self.assertEqual(
            job({"content-calendar": opened, "content-approval": opened}),
            {content_team.DM_HEAD_ROLE},
        )
        self.assertEqual(job({"sales-team": opened}), {content_team.SALES_HEAD_ROLE})
        self.assertEqual(
            job({"my-targets": opened}), {content_team.PRESALES_EXECUTIVE_ROLE}
        )
        self.assertEqual(job({"my-targets": opened, "todays-calls": opened}), set())
        self.assertEqual(job({"sales-team": opened}, is_super=True), set())

    def test_a_job_role_comes_and_goes_with_the_company_role(self):
        self.put_ann_on("DM Employee")
        self.assertEqual(self.job_roles_of(ANN), {content_team.DM_EMPLOYEE_ROLE})
        self.put_ann_on("Employee")
        self.assertEqual(self.job_roles_of(ANN), set())

    def test_changing_a_role_changes_its_peoples_job_roles(self):
        employee = role_named("IND", "Employee")
        permissions = company_roles.role_permissions(employee)
        permissions["content-calendar"] = {"open": 1, "create": 1, "edit": 1}
        roles_api.save_role("IND", "Employee", permissions, name=employee)
        self.assertEqual(self.job_roles_of(ANN), {content_team.DM_COORDINATOR_ROLE})
        roles_api.save_role(
            "IND", "Employee", permissions, name=employee, team="ERP Employee"
        )
        self.assertEqual(
            self.job_roles_of(ANN),
            {content_team.DM_COORDINATOR_ROLE, content_team.ERP_EMPLOYEE_ROLE},
        )

    def give_ann_sales_tickets(self, **ticks):
        self.put_ann_on("Sales Employee")
        role = role_named("IND", "Sales Employee")
        permissions = company_roles.role_permissions(role)
        permissions["tickets"] = {"open": 1, "scope": "own", **ticks}
        roles_api.save_role(
            "IND", "Sales Employee", permissions, name=role, team="Sales Employee"
        )

    def test_ticking_tickets_opens_them_to_the_sales_team(self):
        self.put_ann_on("Sales Employee")
        given = make_ticket(subject="Given to Ann")
        with self.assertRaisesRegex(frappe.ValidationError, "can't be given tickets"):
            make_assignment("HD Ticket", given.name, ANN)
        self.assertFalse(content_team.can_work_tickets(ANN))

        self.give_ann_sales_tickets(create=1, edit=1)
        self.assertTrue(content_team.is_sales_employee(ANN))
        self.assertTrue(content_team.can_work_tickets(ANN))
        make_assignment("HD Ticket", given.name, ANN)
        given.reload()
        raised = make_ticket(subject="Raised by Ann", raised_by=ANN)
        others = make_ticket(subject="Someone else's")
        frappe.set_user(ANN)
        listed = frappe.get_list(
            "HD Ticket",
            {"name": ("in", [given.name, raised.name, others.name])},
            pluck="name",
        )
        self.assertEqual(set(listed), {given.name, raised.name})
        self.assertTrue(frappe.has_permission("HD Ticket", "write", doc=given))
        self.assertFalse(frappe.has_permission("HD Ticket", "delete", doc=given))
        self.assertFalse(frappe.has_permission("HD Ticket", "read", doc=others))

    def test_the_tickets_tick_opens_nothing_else_to_the_sales_team(self):
        self.give_ann_sales_tickets()
        task = make_task(make_project("Not for sales").name, "Configure GST")
        with self.assertRaisesRegex(frappe.ValidationError, "can't be given tasks"):
            make_assignment("Task", task.name, ANN)
        self.assertEqual(working_today([ANN]), set())
        with patch.object(customer_chats, "enabled", return_value=True):
            self.assertFalse(customer_chats.can_use(ANN))
        notify_users([ANN], "Task", task.name, "Due tomorrow")
        ticket = make_ticket(subject="Told about it")
        notify_users([ANN], "HD Ticket", ticket.name, "New reply")
        told = frappe.get_all(
            "HD Notification",
            {"user_to": ANN, "message": ("in", ["Due tomorrow", "New reply"])},
            pluck="message",
        )
        self.assertEqual(told, ["New reply"])

    def test_leaving_every_company_takes_them_back(self):
        self.put_ann_on("Sales Head")
        self.assertEqual(self.job_roles_of(ANN), {content_team.SALES_HEAD_ROLE})
        divisions_api.set_members(
            "IND",
            [{"user": CARA, "company_role": role_named("IND", "Company Admin")}],
        )
        self.assertEqual(self.job_roles_of(ANN), set())

    def test_a_deleted_company_takes_them_back(self):
        self.put_ann_on("Presales Executive")
        divisions_api.delete_division("IND")
        self.assertEqual(self.job_roles_of(ANN), set())

    def test_a_team_that_hides_the_ticked_content_is_refused(self):
        content = {"content-calendar": {"open": 1}}
        with self.assertRaises(frappe.ValidationError):
            roles_api.save_role("IND", "Seller", content, team="Sales Employee")
        with self.assertRaises(frappe.ValidationError):
            roles_api.save_role("IND", "ERP writer", content, team="ERP Employee")

    def test_a_members_job_roles_arent_set_by_hand(self):
        with self.assertRaises(frappe.ValidationError):
            departments.set_department_wall(ANN, content_team.DM_EMPLOYEE_ROLE)
        with self.assertRaises(frappe.ValidationError):
            sales_team.set_team_roles(ANN, [content_team.PRESALES_EXECUTIVE_ROLE])
        # Sales User comes from the CRM too, so the Sales team still sets it
        sales_team.set_team_roles(ANN, ["Sales User"])
        self.assertIn("Sales User", frappe.get_roles(ANN))

    def test_an_invite_gives_a_company_role_never_its_super_admin(self):
        with self.assertRaises(frappe.ValidationError):
            employee_onboarding.check_invite_role(
                "IND", role_named("IND", company_roles.SUPER_ADMIN_NAME)
            )
        with self.assertRaises(frappe.ValidationError):
            employee_onboarding.check_invite_role("IND", role_named("KSA", "Employee"))
        india = frappe.get_doc(divisions.DIVISION, "IND")
        self.assertTrue(india.add_member(BOB, role_named("IND", "ERP Employee")))
        india.save()
        self.assertEqual(
            member("IND", BOB).company_role, role_named("IND", "ERP Employee")
        )
        self.assertEqual(self.job_roles_of(BOB), {content_team.ERP_EMPLOYEE_ROLE})


class TestBringingJobRolesIn(CompanyRolesCase):
    """The patch moves people onto roles that give the job roles they hold."""

    def setUp(self):
        super().setUp()
        content_team.ensure_role()

    def give(self, user: str, *roles: str):
        frappe.get_doc("User", user).add_roles(*roles)

    def test_someone_with_a_job_role_moves_to_its_ready_made_role(self):
        self.give(ANN, content_team.DM_EMPLOYEE_ROLE)
        job_roles_patch.move_member(ANN)
        self.assertEqual(
            member("IND", ANN).company_role, role_named("IND", "DM Employee")
        )

    def test_someone_with_several_gets_a_copy_of_their_role(self):
        self.give(CARA, content_team.SALES_HEAD_ROLE, content_team.DM_EMPLOYEE_ROLE)
        job_roles_patch.move_member(CARA)
        role = member("IND", CARA).company_role
        self.assertEqual(
            company_roles.role_job_roles(role),
            {content_team.SALES_HEAD_ROLE, content_team.DM_EMPLOYEE_ROLE},
        )
        self.assertEqual(member("IND", CARA).role, divisions.DIVISION_ADMIN)
        self.assertTrue(
            frappe.db.get_value(company_roles.ROLE, role, "role_name").startswith(
                "Company Admin + "
            )
        )

    def test_someone_no_role_can_fit_keeps_theirs(self):
        self.give(ANN, content_team.DM_EMPLOYEE_ROLE, content_team.ERP_EMPLOYEE_ROLE)
        job_roles_patch.move_member(ANN)
        self.assertEqual(member("IND", ANN).company_role, role_named("IND", "Employee"))
