"""HR Managers bring new employees in (docs/employee-onboarding.md)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk import company_roles, divisions
from helpdesk import recruitment_emails as emails
from helpdesk.api import company_roles as roles_api
from helpdesk.api import departments, employee_onboarding
from helpdesk.api.hr_dashboard import ensure_roles
from helpdesk.integrations.crm.client import CRMClient, CRMError
from helpdesk.tasky.permissions import is_tasky_admin
from helpdesk.test_utils import (
    FakeCRM,
    company_member,
    company_role_named,
    delete_companies,
    hold_commits,
    make_division,
    make_email_account,
    make_tasky_user,
    run_as_user,
)
from helpdesk.utils import brand_name

HR = "hr.onboarding@example.com"
HR_USER = "hr.user.onboarding@example.com"
BOSS = "boss.onboarding@example.com"
PM = "pm.onboarding@example.com"
ANN = "ann.onboarding@example.com"
NEW = "new.onboarding@example.com"
OUTSIDE = "out.onboarding@example.com"  # an agent in no company


class TestEmployeeOnboarding(FrappeTestCase):
    def setUp(self):
        # nothing a test makes may stay for the next one
        self.addCleanup(frappe.clear_cache)
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        enqueue = patch.object(frappe, "enqueue")
        enqueue.start()
        self.addCleanup(enqueue.stop)
        # the ERP site, where nobody new has a user yet, and the employee's User ID there
        self.erp = FakeCRM()
        self.erp_user_id = None
        self.employment = {}
        client = patch.object(CRMClient, "from_settings", lambda *a, **k: self.erp)
        client.start()
        self.addCleanup(client.stop)
        frappe.set_user("Administrator")
        ensure_roles()
        delete_companies()
        frappe.db.delete("User Invitation", {"email": NEW})
        # Recruitment emails as a new site has them: the welcome and the celebration on
        frappe.db.delete("Singles", {"doctype": emails.SETTINGS})
        frappe.clear_document_cache(emails.SETTINGS, emails.SETTINGS)
        make_email_account("hr@onboarding.example", default_outgoing=1)
        make_tasky_user(HR, "Hana Hr", ("HR Manager",))
        make_tasky_user(HR_USER, "Uma User", ("HR User",))
        make_tasky_user(BOSS, "Bea Boss", ("Agent Manager",))
        make_tasky_user(PM, "Pia Manager", ("Project Manager",))
        make_tasky_user(ANN, "Ann Agent")
        make_division("IND", "India", [(HR, divisions.EMPLOYEE)])
        make_division("KSA", "KSA", [(ANN, divisions.EMPLOYEE)])
        frappe.set_user(HR)

    def invitation(self):
        return frappe.get_doc("User Invitation", {"email": NEW})

    def roles(self, user):
        return set(
            frappe.get_all(
                "Has Role",
                filters={"parent": user, "parenttype": "User"},
                pluck="role",
            )
        )

    def test_a_new_employee_starts_with_the_company_role_picked(self):
        erp_team = company_role_named("IND", "ERP Employee")
        self.assertIn(
            erp_team,
            [r.name for r in employee_onboarding.get_onboarding()["roles"]["IND"]],
        )
        result = employee_onboarding.invite(NEW, division="IND", company_role=erp_team)
        self.assertEqual(result["invited"], [NEW])
        pending = employee_onboarding.get_onboarding()["invites"]
        self.assertIn(
            (NEW, erp_team, "IND"),
            [(i.email, i.division_role, i.division) for i in pending],
        )
        # as the invite link does, signed out
        frappe.set_user("Guest")
        self.invitation().accept(ignore_permissions=True)
        self.assertTrue(frappe.db.get_value("HD Agent", NEW, "is_active"))
        # the role's team is their wall
        self.assertEqual(self.roles(NEW), {"Agent", "ERP Employee"})
        self.assertEqual(divisions.memberships(NEW), {"IND": divisions.EMPLOYEE})

    def test_a_new_employee_in_no_company_starts_on_the_team_picked(self):
        employee_onboarding.invite(NEW, "ERP Employee")
        frappe.set_user("Guest")
        self.invitation().accept(ignore_permissions=True)
        self.assertEqual(self.roles(NEW), {"Agent", "ERP Employee"})
        self.assertEqual(divisions.memberships(NEW), {})

    def test_an_invite_without_a_team_or_division_makes_a_plain_agent(self):
        employee_onboarding.invite(NEW)
        frappe.set_user("Guest")
        self.invitation().accept(ignore_permissions=True)
        self.assertEqual(self.roles(NEW), {"Agent"})
        self.assertEqual(divisions.memberships(NEW), {})

    def test_hr_cannot_give_another_role(self):
        with self.assertRaises(frappe.ValidationError):
            employee_onboarding.invite(NEW, "System Manager")
        invitation = frappe.get_doc(
            doctype="User Invitation",
            email=NEW,
            roles=[{"role": "Agent"}, {"role": "Agent Manager"}],
            app_name="helpdesk",
            redirect_to_path="/helpdesk",
        )
        with self.assertRaisesRegex(frappe.ValidationError, "not an allowed role"):
            invitation.insert(ignore_permissions=True)
        invitation.flags.onboarding_invite = True
        with self.assertRaisesRegex(frappe.ValidationError, "an agent only"):
            invitation.insert(ignore_permissions=True)

    def test_hr_stays_inside_their_own_divisions(self):
        self.assertEqual(employee_onboarding.get_onboarding()["members"], {"IND": [HR]})
        with self.assertRaises(frappe.PermissionError):
            employee_onboarding.invite(NEW, division="KSA")
        with self.assertRaises(frappe.PermissionError):
            employee_onboarding.add_to_division(HR, "KSA")
        employee_onboarding.add_to_division(ANN, "IND")
        self.assertEqual(
            divisions.memberships(ANN),
            {"IND": divisions.EMPLOYEE, "KSA": divisions.EMPLOYEE},
        )

    def test_accounts_hr_cannot_invite_are_listed(self):
        employee_onboarding.invite(NEW)
        frappe.db.set_value("HD Agent", ANN, "is_active", 0)
        result = employee_onboarding.invite(f"{NEW}, {ANN}, {PM}")
        self.assertEqual(result["already_invited"], [NEW])
        self.assertEqual(result["needs_admin"], [ANN])
        self.assertEqual(result["already_agent"], [PM])
        self.assertEqual(result["invited"], [])

    def test_hr_cancels_agent_invites_only(self):
        employee_onboarding.invite(NEW)
        employee_onboarding.cancel_invite(self.invitation().name)
        self.assertEqual(self.invitation().status, "Cancelled")
        frappe.set_user("Administrator")
        frappe.db.delete("User Invitation", {"email": NEW})
        frappe.get_doc(
            doctype="User Invitation",
            email=NEW,
            roles=[{"role": "Agent"}, {"role": "Agent Manager"}],
            app_name="helpdesk",
            redirect_to_path="/helpdesk",
        ).insert()
        frappe.set_user(HR)
        with self.assertRaises(frappe.PermissionError):
            employee_onboarding.cancel_invite(self.invitation().name)

    def test_hr_sets_a_team_but_not_their_own_or_a_managers(self):
        frappe.set_user("Administrator")
        make_tasky_user(OUTSIDE, "Omar Outside")
        frappe.set_user(HR)
        self.assertEqual(
            departments.set_department_wall(OUTSIDE, "DM Employee"), ["DM Employee"]
        )
        self.assertEqual(
            departments.get_department_walls([OUTSIDE]), {OUTSIDE: ["DM Employee"]}
        )
        for user in (HR, BOSS, PM):
            with self.assertRaises(frappe.PermissionError):
                departments.set_department_wall(user, "DM Employee")
        # in a company, their company role's team is their wall
        with self.assertRaises(frappe.ValidationError):
            departments.set_department_wall(ANN, "DM Employee")

    def test_only_hr_managers_and_admins_and_no_wider_access(self):
        self.assertFalse(is_tasky_admin(HR))
        for user in (HR_USER, ANN, PM):
            frappe.set_user(user)
            with self.assertRaises(frappe.PermissionError):
                employee_onboarding.get_onboarding()
            with self.assertRaises(frappe.PermissionError):
                employee_onboarding.invite(NEW)
            with self.assertRaises(frappe.PermissionError):
                departments.set_department_wall(ANN, "DM Employee")
        frappe.set_user(BOSS)
        self.assertEqual(employee_onboarding.invite(NEW)["invited"], [NEW])

    # --- from an Employee's record -------------------------------------------------

    def microsoft(self, status="Active"):
        """The employee's Microsoft 365 account as the ERP site answers it (None: none)."""
        account = (
            {"user_id": "m365-id", "email": NEW.upper(), "status": status}
            if status
            else None
        )
        self.erp.lead_answers.setdefault("get_hr_doc", self.employee_answer)
        self.erp.lead_answers.setdefault("save_hr_doc", self.save_employee)
        if not hasattr(self, "m365"):
            patcher = patch.object(employee_onboarding, "get_m365_account")
            self.m365 = patcher.start()
            self.addCleanup(patcher.stop)
        self.m365.return_value = account

    def employee_answer(self, **params):
        return {
            "doc": {
                "doctype": "Employee",
                "user_id": self.erp_user_id,
                **self.employment,
            }
        }

    def save_employee(self, doc, acting_user, **params):
        self.assertEqual(acting_user, HR)
        # as ERPNext: the User ID must be a user there
        self.assertIn(doc["user_id"], self.erp.users)
        self.erp_user_id = doc["user_id"]
        return self.employee_answer()

    def test_the_hub_account_comes_with_its_erp_user(self):
        self.microsoft()
        frappe.db.set_value("HD Division", "IND", "erp_company", "TBO India")
        sales = company_role_named("IND", "Sales User")
        made = employee_onboarding.create_hub_account(
            "HR-EMP-1", "Nia", "Thomas", division="IND", company_role=sales
        )
        self.assertEqual(made["erp_problems"], [])
        self.assertEqual(self.erp.users[NEW]["full_name"], "Nia Thomas")
        self.assertEqual(self.erp_user_id, NEW)
        # there in time for what the company role gives
        self.assertIn((NEW, "Sales User"), self.erp.role_calls)
        self.assertIn((NEW, "TBO India"), self.erp.company_calls)

    def test_a_sales_employee_can_open_leads_on_the_erp_site(self):
        self.microsoft()
        made = employee_onboarding.create_hub_account(
            "HR-EMP-1",
            "Nia",
            division="IND",
            company_role=company_role_named("IND", "Sales Employee"),
        )
        self.assertEqual(made["erp_problems"], [])
        self.assertEqual(self.erp.role_calls, [(NEW, "Sales User")])

    def test_the_sales_team_without_a_company_gets_the_erp_role_too(self):
        self.microsoft()
        self.erp.failing.add(NEW)
        employee_onboarding.create_hub_account("HR-EMP-1", "Nia", wall="Sales Employee")
        self.assertEqual(self.erp.role_calls, [])
        # Create ERP user finishes it
        self.erp.failing.clear()
        employee_onboarding.create_erp_user("HR-EMP-1")
        self.assertEqual(self.erp.role_calls, [(NEW, "Sales User")])

    def test_a_company_not_linked_to_the_erp_site_is_told(self):
        self.microsoft()
        frappe.db.set_value("HD Division", "IND", "erp_company", None)
        made = employee_onboarding.create_hub_account(
            "HR-EMP-1",
            "Nia",
            division="IND",
            company_role=company_role_named("IND", "Sales Employee"),
        )
        self.assertIn("India isn't linked", made["erp_problems"][0])
        self.assertEqual(self.erp.role_calls, [])

    def test_an_erp_problem_never_stops_the_hub_account(self):
        self.microsoft()
        self.erp.failing.add(NEW)
        made = employee_onboarding.create_hub_account("HR-EMP-1", "Nia")
        self.assertEqual(made["erp_problems"], ["CRM said no"])
        self.assertTrue(frappe.db.get_value("HD Agent", NEW, "is_active"))
        self.assertIsNone(self.erp_user_id)
        # Create ERP user finishes it
        self.erp.failing.clear()
        self.assertEqual(
            employee_onboarding.create_erp_user("HR-EMP-1"),
            {"user": NEW, "erp_problems": []},
        )
        self.assertEqual(self.erp_user_id, NEW)

    def test_an_erp_user_already_there_is_linked_not_replaced(self):
        self.microsoft()
        self.erp.users[NEW] = {"name": NEW, "enabled": 1, "roles": [], "kept": True}
        employee_onboarding.create_hub_account("HR-EMP-1", "Nia")
        self.assertTrue(self.erp.users[NEW]["kept"])
        self.assertEqual(self.erp_user_id, NEW)

    def test_a_disabled_or_another_erp_user_is_left_alone(self):
        self.microsoft()
        self.erp.users[NEW] = {"name": NEW, "enabled": 0, "roles": []}
        made = employee_onboarding.create_hub_account("HR-EMP-1", "Nia")
        self.assertIn("disabled on the ERP site", made["erp_problems"][0])
        self.assertIsNone(self.erp_user_id)
        self.erp_user_id = ANN
        made = employee_onboarding.create_erp_user("HR-EMP-1")
        self.assertIn(ANN, made["erp_problems"][0])
        self.assertEqual(self.erp_user_id, ANN)

    def test_a_user_id_the_erp_site_didnt_keep_is_told(self):
        self.microsoft()
        self.erp.lead_answers["save_hr_doc"] = self.employee_answer
        made = employee_onboarding.create_hub_account("HR-EMP-1", "Nia")
        self.assertIn("can't change User ID", made["erp_problems"][0])

    def test_an_erp_user_needs_a_hub_account_and_hr(self):
        self.microsoft()
        with self.assertRaisesRegex(frappe.ValidationError, "hub account first"):
            employee_onboarding.create_erp_user("HR-EMP-1")
        frappe.set_user(HR_USER)
        with self.assertRaises(frappe.PermissionError):
            employee_onboarding.create_erp_user("HR-EMP-1")
        self.assertNotIn(NEW, self.erp.users)

    def test_hr_makes_the_hub_account_from_the_employee_record(self):
        self.microsoft()
        self.assertEqual(employee_onboarding.get_hub_account(NEW), {"state": "invited"})
        erp_team = company_role_named("IND", "ERP Employee")
        made = employee_onboarding.create_hub_account(
            "HR-EMP-1",
            " Nia ",
            "Thomas",
            "+91 98765 43210",
            division="IND",
            company_role=erp_team,
        )
        self.assertEqual(made, {"user": NEW, "erp_problems": []})
        # one step: the email to set a password goes out as the account is made
        self.assertTrue(
            frappe.db.exists("Email Queue Recipient", {"recipient": NEW}),
        )
        user = frappe.get_doc("User", NEW)
        self.assertEqual(
            (user.first_name, user.last_name, user.mobile_no),
            ("Nia", "Thomas", "+91 98765 43210"),
        )
        self.assertTrue(frappe.db.get_value("HD Agent", NEW, "is_active"))
        self.assertEqual(self.roles(NEW), {"Agent", "ERP Employee"})
        self.assertEqual(divisions.memberships(NEW), {"IND": divisions.EMPLOYEE})
        self.assertEqual(
            employee_onboarding.get_hub_account(NEW), {"state": "already_agent"}
        )
        with self.assertRaisesRegex(
            frappe.ValidationError, "already has a hub account"
        ):
            employee_onboarding.create_hub_account("HR-EMP-1", "Nia")

    def new_employee_emails(self, **create) -> list[dict]:
        """The emails creating NEW's hub account sends, in IND as an ERP Employee unless
        `create` says otherwise."""
        self.microsoft()
        create = {
            "division": "IND",
            "company_role": company_role_named("IND", "ERP Employee"),
            **create,
        }
        with patch("frappe.sendmail") as sendmail:
            employee_onboarding.create_hub_account("HR-EMP-1", "Nia", **create)
        return [c.kwargs for c in sendmail.call_args_list]

    def recruitment_settings(self, **values):
        # written whole: a partly written Single reads its other checks as off
        on = {"welcome_new_employees": 1, "celebrate_first_sign_in": 1}
        frappe.db.set_single_value(emails.SETTINGS, {**on, **values})
        frappe.clear_document_cache(emails.SETTINGS, emails.SETTINGS)

    def test_a_new_employee_gets_one_welcome_with_everything_to_sign_in(self):
        sent = self.new_employee_emails()
        # one email: the welcome carries the link to set a password, Frappe's doesn't go
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["recipients"], [NEW])
        brand = brand_name()
        self.assertEqual(sent[0]["subject"], f"🎉 Welcome to {brand}, Nia!")
        message = sent[0]["message"]
        for text in (
            "<strong>ERP Employee</strong>",
            frappe.utils.get_url("/helpdesk"),
            "/update-password?key=",
            f"<strong>{NEW}</strong>",
        ):
            self.assertIn(text, message)
        self.assertNotIn("{{", message)

    def test_the_welcome_names_their_company_and_designation(self):
        self.employment = {"company": "TBO India LLP", "designation": "ERP Consultant"}
        sent = self.new_employee_emails()
        self.assertEqual(sent[0]["subject"], "🎉 Welcome to TBO India LLP, Nia!")
        message = sent[0]["message"]
        self.assertIn("<strong>ERP Consultant</strong>", message)
        self.assertIn("TBO India LLP HR", message)
        self.assertNotIn("ERP Employee", message)
        # the first sign-in says the same
        welcome = run_as_user(NEW, employee_onboarding.get_welcome)
        self.assertEqual(
            (welcome["company"], welcome["job"]), ("TBO India LLP", "ERP Consultant")
        )

    def test_an_unreadable_record_still_gets_a_welcome(self):
        def refused(**params):
            raise CRMError("ERP is down")

        self.erp.lead_answers["get_hr_doc"] = refused
        sent = self.new_employee_emails()
        self.assertEqual(sent[0]["subject"], f"🎉 Welcome to {brand_name()}, Nia!")
        self.assertIn("<strong>ERP Employee</strong>", sent[0]["message"])

    def test_the_welcome_follows_its_settings(self):
        self.recruitment_settings(
            welcome_subject="Hello {{ first_name }}, you are {{ job }}{{ division }}",
            welcome_body="<p>{{ set_password_link }}</p>",
        )
        sent = self.new_employee_emails(
            division=None, company_role=None, wall="DM Employee"
        )
        self.assertEqual(sent[0]["subject"], "Hello Nia, you are Digital team")
        self.assertIn("/update-password?key=", sent[0]["message"])

    def test_without_the_welcome_frappes_own_email_goes(self):
        self.recruitment_settings(welcome_new_employees=0)
        sent = self.new_employee_emails()
        self.assertEqual(len(sent), 1)
        self.assertNotIn("🎉", sent[0]["subject"])
        self.assertIn("/update-password?key=", str(sent[0]))

    def test_the_first_sign_in_is_celebrated_once(self):
        self.new_employee_emails()
        self.assertEqual(
            run_as_user(NEW, employee_onboarding.get_welcome),
            {
                "first_name": "Nia",
                "job": "ERP Employee",
                "company": brand_name(),
                "division": "India",
            },
        )
        run_as_user(NEW, employee_onboarding.dismiss_welcome)
        self.assertIsNone(run_as_user(NEW, employee_onboarding.get_welcome))
        # nobody else sees it
        self.assertIsNone(run_as_user(ANN, employee_onboarding.get_welcome))

    def test_no_celebration_when_it_is_off(self):
        self.recruitment_settings(celebrate_first_sign_in=0)
        self.new_employee_emails()
        self.assertIsNone(run_as_user(NEW, employee_onboarding.get_welcome))

    def test_a_hub_account_in_no_company_starts_on_the_team_picked(self):
        self.microsoft()
        for n, wall in enumerate((None, *departments.WALL_ROLES)):
            email = f"wall{n}.onboarding@example.com"
            self.m365.return_value["email"] = email
            self.erp_user_id = None
            employee_onboarding.create_hub_account("HR-EMP-1", "Nia", wall=wall)
            self.assertEqual(self.roles(email), {"Agent", wall} - {None})
            self.assertEqual(divisions.memberships(email), {})
            self.assertEqual(
                [r for user, r in self.erp.role_calls if user == email],
                ["Sales User"] if wall == "Sales Employee" else [],
            )

    def test_every_role_of_every_company_gives_what_it_says(self):
        frappe.set_user("Administrator")
        ksa = frappe.get_doc("HD Division", "KSA")
        ksa.add_member(HR, divisions.EMPLOYEE)
        ksa.save(ignore_permissions=True)
        # a role a company made itself counts as much as the ready-made ones
        writer = roles_api.save_role(
            "KSA",
            "Social writer",
            {"content-calendar": company_roles.all_of("content-calendar", "own")},
            team="DM Employee",
        )["name"]
        frappe.set_user(HR)
        self.microsoft()
        offered = employee_onboarding.get_onboarding()["roles"]
        self.assertIn(writer, [r.name for r in offered["KSA"]])
        n, made_as = 0, {}
        checked = {
            ("IND", "Employee"),
            ("IND", "ERP Employee"),
            ("IND", "DM Coordinator"),
            ("IND", "Sales Head"),
            ("IND", "Accountant"),
            ("KSA", "Social writer"),
        }
        for division in ("IND", "KSA"):
            names = [r.role_name for r in offered[division]]
            self.assertNotIn(company_roles.SUPER_ADMIN_NAME, names)
            for role in offered[division]:
                n += 1
                email = f"role{n}.onboarding@example.com"
                self.m365.return_value["email"] = email
                self.erp_user_id = None
                made = employee_onboarding.create_hub_account(
                    "HR-EMP-1", "Nia", division=division, company_role=role.name
                )
                with self.subTest(division=division, role=role.role_name):
                    self.assertEqual(
                        self.roles(email),
                        {"Agent"} | company_roles.role_job_roles(role.name),
                    )
                    self.assertEqual(
                        company_member(division, email).company_role, role.name
                    )
                    self.assertTrue(frappe.db.get_value("HD Agent", email, "is_active"))
                    self.assertTrue(
                        frappe.db.exists("Email Queue Recipient", {"recipient": email})
                    )
                    # and their user on the ERP site has the role's sales role and
                    # the others it names there (the Accountant's accounting)
                    self.assertEqual(made["erp_problems"], [])
                    self.assertEqual(
                        sorted(r for user, r in self.erp.role_calls if user == email),
                        sorted(
                            role.erp_roles + ([role.erp_role] if role.erp_role else [])
                        ),
                    )
                if (division, role.role_name) in checked:
                    made_as[(division, role.role_name)] = email
        # what the ready-made roles and the company's own come to
        self.assertEqual(
            {name: self.roles(email) for name, email in made_as.items()},
            {
                ("IND", "Employee"): {"Agent"},
                ("IND", "ERP Employee"): {"Agent", "ERP Employee"},
                ("IND", "DM Coordinator"): {"Agent", "DM Coordinator"},
                ("IND", "Sales Head"): {"Agent", "Sales Head"},
                # the hub's Accounts roles aren't a company role's: the ERP site's are
                ("IND", "Accountant"): {"Agent"},
                ("KSA", "Social writer"): {"Agent", "DM Employee", "DM Coordinator"},
            },
        )
        self.assertEqual(
            company_member("IND", made_as[("IND", "Employee")]).role,
            divisions.EMPLOYEE,
        )

    def test_a_hub_account_needs_a_licensed_microsoft_account(self):
        self.microsoft(status=None)
        with self.assertRaisesRegex(
            frappe.ValidationError, "Microsoft 365 account first"
        ):
            employee_onboarding.create_hub_account("HR-EMP-1", "Nia")
        self.microsoft(status="License pending")
        with self.assertRaisesRegex(frappe.ValidationError, "license isn't assigned"):
            employee_onboarding.create_hub_account("HR-EMP-1", "Nia")
        self.assertFalse(frappe.db.exists("User", NEW))

    def test_a_hub_account_waits_for_an_invite_and_hr_rules(self):
        self.microsoft()
        employee_onboarding.invite(NEW)
        with self.assertRaisesRegex(frappe.ValidationError, "is waiting"):
            employee_onboarding.create_hub_account("HR-EMP-1", "Nia")
        with self.assertRaises(frappe.PermissionError):
            employee_onboarding.create_hub_account("HR-EMP-1", "Nia", division="KSA")
        frappe.set_user(HR_USER)
        self.assertIsNone(employee_onboarding.get_hub_account(NEW))
        with self.assertRaises(frappe.PermissionError):
            employee_onboarding.create_hub_account("HR-EMP-1", "Nia")
