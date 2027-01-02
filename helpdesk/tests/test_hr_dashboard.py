import base64
import io
from datetime import date
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import (
    add_days,
    add_years,
    get_datetime,
    get_first_day,
    getdate,
    today,
)

from helpdesk import recruitment_emails
from helpdesk.api import (
    hr_actions,
    hr_appointment,
    hr_dashboard,
    hr_experience,
    hr_hiring,
    hr_leave,
    hr_leave_balance,
    hr_letter_settings,
    hr_offer_email,
    hr_offer_letters,
)
from helpdesk.helpdesk.doctype.hd_letter_number.hd_letter_number import (
    APPOINTMENT,
    EXPERIENCE,
    issue_number,
    number_of,
)
from helpdesk.integrations.crm.client import CRMError, CRMPermissionError
from helpdesk.integrations.crm.leads import LeadsError, LeadsNotDeployedError
from helpdesk.offer_letter_text import (
    APPOINTMENT_ROLES,
    DUTIES,
    appointment_role,
    appointment_sections,
    default_sections,
)
from helpdesk.team_dashboard import clear_cache
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    fake_erp_offer,
    hold_commits,
    make_email_account,
    make_hd_leave,
    make_hr_data,
    make_hrms_journey_rows,
    make_hrms_rows,
    make_image_bytes,
    make_project,
    make_timesheet,
    render_deck,
    run_as_user,
)
from helpdesk.work_hours import is_working_day, max_hours

HR = "hr-dash-hr@example.com"
WORKER = "hr-dash-worker@example.com"
OTHER = "hr-dash-other@example.com"
OUTSIDER = "hr-dash-outsider@example.com"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"


class TestHrDashboard(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        clear_cache()
        self.addCleanup(clear_cache)
        create_agent(HR, "Hira", "HR")
        frappe.get_doc("User", HR).add_roles("Agent Manager")
        create_agent(WORKER, "Wafa", "Worker")
        create_agent(OTHER, "Omid", "Other")
        create_agent(OUTSIDER, "Omar", "Outsider")
        enable_leads()
        self.crm = FakeCRM()
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        for part in hr_dashboard.PARTS:
            frappe.cache.delete_value(hr_dashboard.cache_key(part, HR))
        frappe.cache.delete_value(hr_dashboard.salary_key_of(HR))
        self.today = getdate(today())
        # a test site can hold a set-up user with every role: only this test's people are HR
        frappe.db.delete(
            "Has Role",
            {"parenttype": "User", "role": ("in", hr_dashboard.HR_ROLES)},
        )
        # Recruitment emails as a new site has them: HR Managers hear a week ahead
        frappe.db.delete("Singles", {"doctype": recruitment_emails.SETTINGS})
        frappe.clear_document_cache(
            recruitment_emails.SETTINGS, recruitment_emails.SETTINGS
        )

    def dashboard(self):
        return run_as_user(HR, hr_dashboard.get_dashboard)

    def part(self, name):
        return run_as_user(HR, lambda: hr_dashboard.get_part(name))

    def erp(self, salaries=True, joined=None):
        """get_hr_data with Wafa (Delivery) and Omid (Sales) as the ERP's employees."""
        data = make_hr_data(WORKER, "HR-DASH-PROJECT", 30000, 0)
        data["access"]["salaries"] = salaries
        data["employees"].append(
            {
                "user": OTHER,
                "employee": "HR-EMP-OTHER",
                "employee_name": "Omid Other",
                "department": "Sales",
                "designation": "Executive",
                "date_of_joining": str(joined or "2024-06-01"),
            }
        )
        data["leaves"] = []
        self.crm.lead_answers["get_hr_data"] = data
        return data

    # --- access -------------------------------------------------------------------

    def test_only_people_who_see_the_hr_report(self):
        for call in (
            hr_dashboard.get_dashboard,
            lambda: hr_dashboard.get_part("recruitment"),
            hr_dashboard.refresh,
            hr_leave.get_employee_leave,
            hr_leave.get_leave_report,
            hr_leave.get_leave_calendar,
            hr_leave.get_leave_balances,
        ):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(OUTSIDER, call)

    # --- today and leave ------------------------------------------------------------

    def test_today_leave_logged_time_and_upcoming_leave(self):
        self.erp()
        make_hd_leave(WORKER, self.today, self.today)
        later = add_days(self.today, 3)
        make_hd_leave(OTHER, later, later)
        project = make_project("HR Dash Project").name
        run_as_user(OTHER, lambda: make_timesheet(project, 2, f"{self.today} 00:05:00"))

        data = self.dashboard()
        status = data["today_status"]
        self.assertEqual(status["on_leave"], 1)
        away = status["people_on_leave"][0]
        self.assertEqual(away["user"], WORKER)
        self.assertEqual(away["department"], "Delivery")
        self.assertNotIn("reason", away)
        if max_hours(self.today):
            self.assertEqual(status["logged"], 1)
        upcoming = data["leave"]["upcoming"]
        self.assertEqual([r["user"] for r in upcoming], [OTHER])
        self.assertEqual(upcoming[0]["starts_in"], 3)
        self.assertEqual(data["headcount"], 2)

    def test_present_today_is_who_signed_in_to_the_hub(self):
        self.erp()
        make_hd_leave(WORKER, self.today, self.today)
        signed_in = {WORKER: f"{self.today} 09:00:00", OTHER: f"{self.today} 09:30:00"}
        for user, at in signed_in.items():
            frappe.db.set_value("User", user, "last_active", at, update_modified=False)
        # on leave all day, so not present even though signed in
        status = self.dashboard()["today_status"]
        self.assertEqual(status["present"], 1)
        # who is present and who isn't, by name; the one on leave is in neither
        self.assertEqual([p["user"] for p in status["present_people"]], [OTHER])
        self.assertNotIn(WORKER, [p["user"] for p in status["not_present_people"]])

        yesterday = f"{add_days(self.today, -1)} 18:00:00"
        frappe.db.set_value(
            "User", OTHER, "last_active", yesterday, update_modified=False
        )
        status = self.dashboard()["today_status"]
        self.assertEqual(status["present"], 0)
        self.assertEqual(status["present_people"], [])
        self.assertIn(OTHER, [p["user"] for p in status["not_present_people"]])

    def test_balances_list_people_without_leave_this_month(self):
        data = self.erp()
        data["attendance"] = {}
        data["leave_balances"]["HR-EMP-OTHER"] = {"Sick Leave": 4}
        people = {p["user"]: p for p in self.dashboard()["leave"]["per_person"]}
        self.assertEqual(people[WORKER]["balance"], {"Casual Leave": 7})
        self.assertEqual(people[OTHER]["balance"], {"Sick Leave": 4})
        self.assertEqual(people[OTHER]["days"], 0)

    def test_an_employee_without_a_hub_account_is_not_present(self):
        data = self.erp_with_no_account()
        data["leaves"] = []
        status = self.dashboard()["today_status"]
        nora = next(
            p for p in status["not_present_people"] if p["name"] == "Nora Noaccount"
        )
        self.assertFalse(nora["has_account"])
        self.assertNotIn(
            "Nora Noaccount", [p["name"] for p in status["present_people"]]
        )

    def test_an_employee_without_a_hub_account_is_on_leave_too(self):
        self.erp_with_no_account()
        away = self.dashboard()["today_status"]["people_on_leave"]
        self.assertEqual([p["name"] for p in away], ["Nora Noaccount"])
        self.assertNotIn("reason", away[0])

    # --- employee leave -------------------------------------------------------------

    def erp_with_no_account(self):
        """The ERP's employees and Nora, who has no hub user and is on leave today."""
        data = self.erp()
        data["employees"].append(
            {
                "user": None,
                "employee": "HR-EMP-NORA",
                "employee_name": "Nora Noaccount",
                "department": "Sales",
            }
        )
        data["leaves"] = [
            {
                "user": None,
                "employee": "HR-EMP-NORA",
                "leave_type": "Sick Leave",
                "from_date": str(self.today),
                "to_date": str(self.today),
                "days": 1,
                "half_day": False,
                "reason": "Fever",
            }
        ]
        data["leave_balances"]["HR-EMP-NORA"] = {"Casual Leave": 5, "Sick Leave": 2}
        return data

    def employee_leave(self):
        return run_as_user(HR, hr_leave.get_employee_leave)

    def test_employee_leave_lists_everyone_with_balances(self):
        self.erp_with_no_account()
        make_hd_leave(OTHER, add_days(self.today, 3), add_days(self.today, 3))
        data = self.employee_leave()
        self.assertEqual(data["leave_types"], ["Casual Leave", "Sick Leave"])
        self.assertEqual(len(data["people"]), 3)
        # away today comes first
        nora = data["people"][0]
        self.assertEqual(nora["name"], "Nora Noaccount")
        self.assertEqual(nora["away"]["leave_type"], "Sick Leave")
        self.assertEqual(nora["balance"], {"Casual Leave": 5, "Sick Leave": 2})
        self.assertEqual((nora["taken"], len(nora["leaves"])), (1, 1))
        people = {p["user"]: p for p in data["people"]}
        self.assertEqual(people[WORKER]["balance"], {"Casual Leave": 7})
        self.assertEqual(people[WORKER]["taken"], 0)
        self.assertIsNone(people[WORKER]["away"])
        self.assertEqual(people[OTHER]["upcoming"][0]["starts_in"], 3)
        # reasons and salaries stay on the ERP site
        self.assertNotIn("Fever", frappe.as_json(data))
        self.assertNotIn("salary", frappe.as_json(data))

    def test_employee_leave_without_the_erp(self):
        self.crm.lead_answers["get_hr_data"] = CRMPermissionError("refused", 403)
        make_hd_leave(WORKER, self.today, self.today)
        data = self.employee_leave()
        self.assertFalse(data["erp"]["available"])
        worker = next(p for p in data["people"] if p["user"] == WORKER)
        self.assertTrue(worker["away"])
        # unknown, never 0
        self.assertIsNone(worker["taken"])
        self.assertEqual(worker["balance"], {})

    # --- the monthly leave report (helpdesk.api.hr_leave.get_leave_report) ----------

    def leave_report_erp(self):
        """June 2025's get_hr_data, and 1 January's to 30 June's with Wafa's leave in
        March as well; each answer told apart by the period it is asked for."""
        month = self.erp()
        month["leaves"] = [
            {
                "employee": "HR-EMP-TEST",
                "leave_type": "Casual Leave",
                "from_date": "2025-06-30",
                "to_date": "2025-07-01",
                "days": 1,
            }
        ]
        month["leave_balances"] = {
            "HR-EMP-TEST": {"Casual Leave": 4, "Sick Leave": 1.5},
            "HR-EMP-OTHER": {"Casual Leave": 6},
        }
        march = {
            **month["leaves"][0],
            "from_date": "2025-03-03",
            "to_date": "2025-03-04",
        }
        year = {**month, "leaves": [march, {**month["leaves"][0]}]}
        year["leaves"][0]["days"] = 2
        asked = []

        def answer(first, last, projects):
            asked.append((str(first), str(last)))
            return month if first.month == 6 else year

        patcher = patch.object(hr_leave, "erp_data", side_effect=answer)
        patcher.start()
        self.addCleanup(patcher.stop)
        return asked

    def test_the_monthly_leave_report(self):
        asked = self.leave_report_erp()
        report = run_as_user(HR, lambda: hr_leave.get_leave_report("2025-06"))
        self.assertEqual(
            asked, [("2025-06-01", "2025-06-30"), ("2025-01-01", "2025-06-30")]
        )
        self.assertEqual((report["month"], report["as_of"]), ("2025-06", "2025-06-30"))
        self.assertEqual(report["leave_types"], ["Casual Leave", "Sick Leave"])
        people = {p["key"]: p for p in report["people"]}
        wafa, omid = people[WORKER], people[OTHER]
        # the Employee record its row opens
        self.assertEqual(wafa["employee"], "HR-EMP-TEST")
        self.assertEqual((wafa["taken"], wafa["taken_year"]), (1, 3))
        self.assertEqual(wafa["leaves"][0]["from_date"], "2025-06-30")
        self.assertEqual(wafa["total_left"], 5.5)
        # no leave is 0, and every employee is listed
        self.assertEqual(
            (omid["taken"], omid["taken_year"], omid["leaves"]), (0, 0, [])
        )
        self.assertEqual(omid["total_left"], 6)

    def test_the_monthly_leave_report_pdf_for_one_employee(self):
        self.leave_report_erp()
        with patch.object(hr_leave.slides, "send_deck") as send:
            run_as_user(
                HR, lambda: hr_leave.export_leave_report("2025-06", employee=WORKER)
            )
        deck, title, filename = send.call_args.args
        self.assertEqual(filename, f"leave-report-2025-06-{frappe.scrub(WORKER)}")
        html = render_deck(deck, title)
        self.assertIn(WORKER, html)
        self.assertNotIn("Omid Other", html)
        self.assertIn("30 Jun – 1 Jul · Casual Leave (1 day)", html)

    def test_the_monthly_leave_report_pdf_holds_only_the_picked_sections(self):
        self.leave_report_erp()

        def deck(sections):
            with patch.object(hr_leave.slides, "send_deck") as send:
                run_as_user(
                    HR,
                    lambda: hr_leave.export_leave_report("2025-06", sections=sections),
                )
            return send.call_args.args[0]

        balances = deck("balances").slides
        self.assertEqual(balances[0]["hero"], [])
        self.assertEqual(
            [c["key"] for c in balances[1]["columns"]],
            ["name", "left:Casual Leave", "left:Sick Leave", "total_left"],
        )
        # Omid has no sick leave allocation: a dash, not a missing value
        omid = next(r for r in balances[1]["rows"] if r["name"] == "Omid Other")
        self.assertIsNone(omid["left:Sick Leave"])
        taken = deck("summary,taken").slides
        self.assertEqual(len(taken[0]["hero"]), 3)
        self.assertEqual(
            [c["key"] for c in taken[1]["columns"]], ["name", "taken", "taken_year"]
        )
        # the figures are the cover's
        self.assertEqual(len(deck("summary").slides), 1)

    def test_the_monthly_leave_report_without_the_erp(self):
        self.crm.lead_answers["get_hr_data"] = CRMPermissionError("refused", 403)
        report = run_as_user(HR, lambda: hr_leave.get_leave_report("2025-06"))
        self.assertFalse(report["erp"]["available"])
        worker = next(p for p in report["people"] if p["key"] == WORKER)
        # unknown, never 0
        self.assertEqual((worker["taken"], worker["total_left"]), (None, None))

    # --- the employee leave balance report (helpdesk.api.hr_leave_balance) -----------

    def leave_balance_erp(self):
        """2025 on the ERP site: Wafa's casual leave is allocated from 1 January with 2
        days carried forward, Omid's from October 2024; Wafa also took unpaid leave."""
        year = self.erp()
        year["leaves"] = [
            {"employee": "HR-EMP-TEST", "leave_type": kind, "days": days}
            for kind, days in (("Casual Leave", 3), ("Leave Without Pay", 1))
        ]
        year["leave_balances"] = {
            "HR-EMP-TEST": {"Casual Leave": 11},
            "HR-EMP-OTHER": {"Casual Leave": 4},
        }
        eve = {**year, "leave_balances": {"HR-EMP-OTHER": {"Casual Leave": 4}}}
        self.crm.lead_answers["get_hr_data"] = lambda **asked: (
            eve if asked["to_date"] == "2024-12-31" else year
        )

        def allocation(employee, first, last, new, total, docstatus=1):
            return {
                "employee": employee,
                "leave_type": "Casual Leave",
                "from_date": first,
                "to_date": last,
                "new_leaves_allocated": new,
                "total_leaves_allocated": total,
                "docstatus": docstatus,
            }

        def application(employee, first, last, days, status, docstatus):
            return {
                "employee": employee,
                "leave_type": "Casual Leave",
                "from_date": first,
                "to_date": last,
                "total_leave_days": days,
                "status": status,
                "docstatus": docstatus,
                "description": "Fever",
            }

        self.crm.hr_rows.update(
            {
                "Employee": [
                    {"name": "HR-EMP-TEST", "branch": "Kochi"},
                    {"name": "HR-EMP-OTHER", "branch": "Calicut"},
                ],
                "Leave Allocation": [
                    allocation("HR-EMP-TEST", "2025-01-01", "2025-12-31", 12, 14),
                    allocation("HR-EMP-TEST", "2025-01-01", "2025-12-31", 9, 9, 2),
                    allocation("HR-EMP-TEST", "2024-01-01", "2024-12-31", 9, 9),
                    allocation("HR-EMP-OTHER", "2024-10-01", "2025-09-30", 10, 10),
                ],
                "Leave Application": [
                    # two of its four days are in 2025
                    application(
                        "HR-EMP-TEST", "2025-12-30", "2026-01-02", 4, "Open", 0
                    ),
                    application(
                        "HR-EMP-OTHER", "2025-03-03", "2025-03-03", 1, "Rejected", 1
                    ),
                    application(
                        "HR-EMP-OTHER", "2024-03-03", "2024-03-03", 1, "Approved", 1
                    ),
                ],
            }
        )

    def leave_balance_report(self, **filters):
        """The report's deck for 2025, or for the dates given."""
        asked = {"from_date": "2025-01-01", "to_date": "2025-12-31", **filters}
        with patch.object(hr_leave_balance.slides, "send_deck") as send:
            run_as_user(HR, lambda: hr_leave_balance.export_report(**asked))
        return send.call_args.args[0]

    def leave_balance_lines(self, **filters):
        figures = ("leave_type", "opening", "allocated", "taken", "pending", "balance")
        return {
            (row["employee"], row["leave_type"]): tuple(row[f] for f in figures[1:])
            for row in self.leave_balance_report(**filters).slides[1]["rows"]
        }

    def test_the_leave_balance_report(self):
        self.leave_balance_erp()
        self.assertEqual(
            self.leave_balance_lines(),
            {
                # the allocation already running opens with what was left the day before
                ("HR-EMP-OTHER", "Casual Leave"): (4, 0, 0, 0, 4),
                ("HR-EMP-TEST", "Casual Leave"): (2, 12, 3, 2, 11),
                ("HR-EMP-TEST", "Leave Without Pay"): (None, None, 1, 0, None),
            },
        )
        deck = self.leave_balance_report()
        row = deck.slides[1]["rows"][-1]
        self.assertEqual(
            [row[k] for k in ("number", "name", "department", "designation", "branch")],
            [3, "Omid Other", "Sales", "Executive", "Calicut"],
        )
        self.assertEqual(row["year"], "2025")
        self.assertEqual(len(deck.slides[1]["columns"]), 13)
        self.assertNotIn("Fever", render_deck(deck))

    def test_the_leave_balance_report_fits_its_slides(self):
        def row(number, title):
            return {
                "number": number,
                "employee": "HR-EMP-00001",
                "name": "Asha",
                "department": None,
                "designation": title,
                "branch": None,
                "leave_type": "Casual Leave",
            }

        long = "Senior Business Development Executive"
        rows = [row(i, long if i > 20 else "Analyst") for i in range(40)]
        pages = hr_leave_balance.slide_pages(rows)
        self.assertEqual([r for page in pages for r in page], rows)
        # the longer a slide's titles, the fewer rows it holds
        self.assertLess(len(pages[-2]), len(pages[0]))
        self.assertEqual(hr_leave_balance.slide_pages([]), [[]])

    def test_the_leave_balance_report_filters(self):
        self.leave_balance_erp()
        wafa = [("HR-EMP-TEST", "Casual Leave"), ("HR-EMP-TEST", "Leave Without Pay")]
        omid = [("HR-EMP-OTHER", "Casual Leave")]
        for filters, expected in (
            ({"employee": WORKER}, wafa),
            ({"department": "Sales"}, omid),
            ({"branch": "Kochi"}, wafa),
            ({"designation": "Executive"}, omid),
            ({"leave_type": "Leave Without Pay"}, wafa[1:]),
            ({"approval_status": "Open"}, wafa[:1]),
            ({"approval_status": "Rejected"}, omid),
            ({"approval_status": "Approved"}, []),
            # rejected leave was never taken
            ({"leave_status": "Completed", "employee": OTHER}, []),
        ):
            with self.subTest(filters):
                self.assertEqual(list(self.leave_balance_lines(**filters)), expected)
        for wrong in (
            {"from_date": "2025-12-31", "to_date": "2025-01-01"},
            {"from_date": "2023-01-01"},
            {"from_date": str(add_days(self.today, 1)), "to_date": "2099-01-01"},
            {"approval_status": "Maybe"},
            {"leave_status": "Maybe"},
        ):
            with self.subTest(wrong), self.assertRaises(frappe.ValidationError):
                self.leave_balance_report(**wrong)

    def test_the_leave_balance_report_tells_leave_ahead_from_leave_done(self):
        day = self.today
        for first, last, when in (
            (add_days(day, 1), add_days(day, 2), "Upcoming"),
            (add_days(day, -1), day, "On leave"),
            (add_days(day, -2), add_days(day, -1), "Completed"),
        ):
            leave = {"status": "Approved", "from_date": first, "to_date": last}
            self.assertEqual(
                [
                    s
                    for s in hr_leave_balance.LEAVE_STATUSES
                    if hr_leave_balance.application_matches(
                        leave, {"leave_status": s}, day
                    )
                ],
                [when],
            )

    def test_the_leave_balance_report_lists_someone_without_leave(self):
        self.leave_balance_erp()
        self.crm.hr_rows["Leave Allocation"] = []
        self.assertEqual(
            self.leave_balance_lines(employee=OTHER),
            {("HR-EMP-OTHER", None): (None, None, 0, 0, None)},
        )

    def test_the_leave_balance_report_choices(self):
        self.leave_balance_erp()
        for rows in ("Leave Allocation", "Leave Application"):
            for row in self.crm.hr_rows[rows]:
                row.update(from_date=str(self.today), to_date=str(self.today))
        choices = run_as_user(HR, hr_leave_balance.get_filters)
        self.assertEqual(choices["branch_options"], ["Calicut", "Kochi"])
        self.assertEqual(choices["department_options"], ["Delivery", "Sales"])
        self.assertEqual(choices["leave_types"], ["Casual Leave"])
        self.assertEqual({e["value"] for e in choices["employees"]}, {WORKER, OTHER})

    def test_no_leave_balance_report_without_the_erp(self):
        self.leave_balance_erp()
        self.crm.hr_error = CRMError("The ERP site is down")
        with self.assertRaises(frappe.ValidationError):
            self.leave_balance_report()
        self.assertFalse(
            run_as_user(HR, hr_leave_balance.get_filters)["erp"]["available"]
        )
        self.crm.lead_answers["get_hr_data"] = CRMPermissionError("refused", 403)
        with self.assertRaises(frappe.ValidationError):
            self.leave_balance_report()
        self.assertFalse(
            run_as_user(HR, hr_leave_balance.get_filters)["erp"]["available"]
        )

    def test_the_leave_balance_report_is_only_for_hr(self):
        for read in (
            hr_leave_balance.get_filters,
            lambda: hr_leave_balance.export_report("2025-01-01", "2025-12-31"),
        ):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(OUTSIDER, read)

    # --- the Leave dashboard (helpdesk.api.hr_leave.get_leave_dashboard) -------------

    def leave_board(self):
        data = self.erp()
        first = get_first_day(self.today)
        data["leaves"] = [
            {
                "user": WORKER,
                "employee": "HR-EMP-TEST",
                "leave_type": "Casual Leave",
                "from_date": str(first),
                "to_date": str(add_days(first, 1)),
                "days": 2,
                "half_day": False,
                "reason": "Fever",
            },
            {
                "user": OTHER,
                "employee": "HR-EMP-OTHER",
                "leave_type": "Sick Leave",
                "from_date": str(self.today),
                "to_date": str(self.today),
                "days": 1,
                "half_day": False,
                "reason": "Flu",
            },
        ]
        data["leave_balances"] = {
            "HR-EMP-TEST": {"Casual Leave": 7},
            "HR-EMP-OTHER": {"Casual Leave": 5, "Sick Leave": 3},
        }
        return run_as_user(HR, hr_leave.get_leave_dashboard)

    def test_the_leave_dashboard_from_the_erp(self):
        self.crm.hr_rows["Leave Allocation"] = [
            {
                "employee": "HR-EMP-TEST",
                "leave_type": "Casual Leave",
                "total_leaves_allocated": 12,
            },
            {
                "employee": "HR-EMP-OTHER",
                "leave_type": "Casual Leave",
                "total_leaves_allocated": 10,
            },
        ]
        board = self.leave_board()
        self.assertEqual(board["headcount"], 2)
        self.assertEqual(
            {r["label"]: r["days"] for r in board["by_type"]},
            {"Casual Leave": 2, "Sick Leave": 1},
        )
        self.assertEqual(board["by_month"][-1]["days"], 3)
        self.assertEqual(len(board["by_month"]), self.today.month)
        self.assertEqual((board["month"]["days"], board["month"]["people"]), (3, 2))
        self.assertEqual(
            {r["label"]: r["people"] for r in board["month"]["by_department"]},
            {"Delivery": 1, "Sales": 1},
        )
        worker, other = board["month"]["per_person"]
        self.assertEqual((worker["key"], worker["days"]), (WORKER, 2))
        self.assertEqual((other["key"], other["name"]), (OTHER, "Omid Other"))
        self.assertEqual(
            other["leaves"],
            [
                {
                    "leave_type": "Sick Leave",
                    "from_date": str(self.today),
                    "to_date": str(self.today),
                    "days": 1,
                }
            ],
        )
        # the worker's two days are the month's first two: then both are out today
        out = [OTHER]
        if self.today <= add_days(get_first_day(self.today), 1):
            out.append(WORKER)
        self.assertCountEqual([p["user"] for p in board["out_today"]], out)
        casual = next(
            t for t in board["balances"]["types"] if t["leave_type"] == "Casual Leave"
        )
        self.assertEqual((casual["left"], casual["allocated"]), (6, 11))
        self.assertEqual(board["balances"]["total"], 7.5)
        day = next(d for d in board["calendar"] if d["date"] == str(self.today))
        if is_working_day(self.today):
            self.assertEqual(day["people"], len(out))
        # reasons stay on the ERP site
        self.assertNotIn("Fever", frappe.as_json(board))
        self.assertNotIn("Flu", frappe.as_json(board))

    def test_the_leave_dashboard_without_allocations(self):
        board = self.leave_board()
        self.assertTrue(board["balances"]["types"])
        self.assertTrue(all(t["allocated"] is None for t in board["balances"]["types"]))

    # --- the Leave calendar (helpdesk.api.hr_leave.get_leave_calendar) --------------

    def leave_calendar(self, month=None):
        return run_as_user(HR, lambda: hr_leave.get_leave_calendar(month))

    def test_the_leave_calendar_has_approved_and_waiting_leave_of_the_month(self):
        def application(name, first, last, status="Approved", docstatus=1):
            return {
                "name": name,
                "employee": "HR-EMP-TEST",
                "employee_name": "Wafa Worker",
                "department": "Delivery",
                "leave_type": "Casual Leave",
                "from_date": first,
                "to_date": last,
                "total_leave_days": 2,
                "half_day": 0,
                "status": status,
                "docstatus": docstatus,
                "posting_date": "2027-01-05",
                "leave_approver": "boss@example.com",
                "description": "Fever",
            }

        self.crm.hr_rows["Leave Application"] = [
            application("ACROSS", "2027-01-29", "2027-02-02"),
            application("WAITING", "2027-02-10", "2027-02-11", "Open", 0),
            application("DRAFT", "2027-02-10", "2027-02-11", "Approved", 0),
            application("REJECTED", "2027-02-10", "2027-02-11", "Rejected", 1),
            application("CANCELLED", "2027-02-10", "2027-02-11", "Approved", 2),
            application("LATER", "2027-03-01", "2027-03-02"),
        ]
        board = self.leave_calendar("2027-02")
        self.assertEqual(
            [(r["name"], r["waiting"]) for r in board["leaves"]],
            [("ACROSS", False), ("WAITING", True)],
        )
        leave = board["leaves"][0]
        self.assertEqual((leave["days"], leave["applied_on"]), (2, "2027-01-05"))
        self.assertEqual(leave["approver"], "boss@example.com")
        self.assertTrue(is_working_day(leave["returns_on"]))
        self.assertTrue(board["erp"]["available"])
        self.assertEqual(len(board["days"]), 28)
        self.assertEqual(board["days"][6]["off"], "weekly")  # Sunday 7 February
        # reasons stay on the ERP site
        self.assertNotIn("Fever", frappe.as_json(board))

    def test_a_calendar_leave_says_when_they_return_and_who_else_is_on_leave(self):
        def leave(name, employee, first, last, waiting=False, half_day_on=None):
            return {
                "name": name,
                "employee": employee,
                "employee_name": employee,
                "department": "Sales",
                "from_date": getdate(first),
                "to_date": getdate(last),
                "waiting": waiting,
                "half_day_on": getdate(half_day_on) if half_day_on else None,
            }

        # Monday 1 to Friday 5 February 2027; Sunday 7 is off
        leaves = [
            leave("A1", "Asha", "2027-02-01", "2027-02-02"),
            leave("A2", "Asha", "2027-02-03", "2027-02-04"),
            leave("A3", "Asha", "2027-02-05", "2027-02-05", waiting=True),
            leave("B1", "Bilal", "2027-02-02", "2027-02-02", True),
            leave("B2", "Bilal", "2027-02-01", "2027-02-01"),
            leave("C1", "Chitra", "2027-02-02", "2027-02-02", False, "2027-02-02"),
            leave("D1", "Dev", "2027-02-07", "2027-02-07"),
        ]
        shown = {r["name"]: hr_leave.calendar_leave(r, leaves) for r in leaves}
        # straight into another approved leave; one only asked for doesn't count
        self.assertEqual(shown["A1"]["returns_on"], "2027-02-05")
        # a half day alone: they work the rest of it
        self.assertIsNone(shown["C1"]["returns_on"])
        self.assertEqual(
            shown["A1"]["others"],
            [
                {"name": "Bilal", "waiting": False},
                {"name": "Chitra", "waiting": False},
            ],
        )
        self.assertEqual(
            [name for name, r in shown.items() if r["on_days_off"]], ["D1"]
        )

    def test_the_leave_calendar_without_the_erp_shows_the_mirror(self):
        self.crm.hr_error = CRMError("The ERP site is down")
        make_hd_leave(WORKER, self.today, self.today)
        make_hd_leave("Guest", self.today, self.today)
        board = self.leave_calendar()
        self.assertEqual(board["month"], str(self.today)[:7])
        self.assertFalse(board["erp"]["available"])
        self.assertTrue(board["erp"]["reason"])
        names = [r["employee_name"] for r in board["leaves"]]
        self.assertIn("Wafa Worker", names)
        self.assertNotIn("Guest", names)

    def test_the_leave_calendar_refuses_a_month_that_is_not_one(self):
        for month in ("2027-13", "soon"):
            with self.assertRaises(frappe.ValidationError):
                self.leave_calendar(month)

    def test_leave_balances_for_the_calendar(self):
        data = self.erp()
        data["leave_balances"] = {"HR-EMP-TEST": {"Casual Leave": 7}}
        read = lambda: run_as_user(HR, hr_leave.get_leave_balances)  # noqa: E731
        self.assertEqual(
            read(),
            {"HR-EMP-TEST": {"Casual Leave": {"left": 7, "allocated": None}}},
        )
        self.crm.hr_rows["Leave Allocation"] = [
            {
                "employee": "HR-EMP-TEST",
                "leave_type": "Casual Leave",
                "total_leaves_allocated": 12,
            }
        ]
        self.assertEqual(read()["HR-EMP-TEST"]["Casual Leave"]["allocated"], 12)

    def test_a_month_names_who_took_leave_with_only_its_own_days(self):
        def leave(key, first, last, days):
            return {
                "key": key,
                "leave_type": "Casual Leave",
                "from_date": date(2026, *first),
                "to_date": date(2026, *last),
                "days": days,
                "department": "Sales",
            }

        month = hr_leave.month_summary(
            [
                leave("a", (11, 30), (12, 1), 2),
                leave("a", (12, 10), (12, 10), 0.5),
                leave("employee:HR-EMP-9", (12, 3), (12, 4), 2),
                leave("b", (11, 2), (11, 2), 1),
            ],
            {"a": {"name": "Asha"}, "b": {"name": "Bilal"}},
            date(2026, 1, 1),
            date(2026, 12, 23),
        )
        self.assertEqual(
            [(p["name"], p["days"]) for p in month["per_person"]],
            [("HR-EMP-9", 2), ("Asha", 1.5)],
        )
        self.assertEqual(
            [lv["days"] for lv in month["per_person"][1]["leaves"]], [1, 0.5]
        )
        self.assertEqual(
            (month["days"], month["people"], month["last_month_days"]), (3.5, 2, 2)
        )

    def test_leave_shows_only_the_employees_the_erp_lists(self):
        self.erp()
        make_hd_leave(OUTSIDER, self.today, self.today)
        make_hd_leave(OUTSIDER, add_days(self.today, 2), add_days(self.today, 2))
        data = self.dashboard()
        away = [p["user"] for p in data["today_status"]["people_on_leave"]]
        self.assertNotIn(OUTSIDER, away)
        self.assertNotIn(OUTSIDER, [l["user"] for l in data["leave"]["upcoming"]])

    def test_departments_never_carry_salaries(self):
        self.erp()
        data = self.dashboard()
        names = {d["department"] for d in data["departments"]}
        self.assertTrue({"Delivery", "Sales"} <= names)
        for d in data["departments"]:
            for m in d["members"]:
                self.assertNotIn("salary", m)
                self.assertNotIn("hour_cost", m)

    # --- anniversaries --------------------------------------------------------------

    def test_anniversaries_from_the_joining_dates(self):
        self.erp(joined=add_years(self.today, -3))
        rows = self.dashboard()["anniversaries"]["rows"]
        omid = next(r for r in rows if r["user"] == OTHER)
        self.assertEqual((omid["years"], omid["in_days"]), (3, 0))

    def test_no_anniversary_before_a_full_year_and_leap_days(self):
        self.assertIsNone(hr_dashboard.anniversary_on("2026-03-01", "2026-02-01"))
        self.assertEqual(
            hr_dashboard.anniversary_on("2024-02-29", "2025-02-01"), date(2025, 2, 28)
        )
        self.assertEqual(
            hr_dashboard.anniversary_on("2024-02-29", "2028-02-01"), date(2028, 2, 29)
        )
        self.assertEqual(
            hr_dashboard.anniversary_on("2020-12-01", "2026-12-16"), date(2027, 12, 1)
        )

    def test_hr_people_get_one_notice_per_anniversary(self):
        hr_dashboard.ensure_roles()
        frappe.get_doc("User", HR).add_roles("HR Manager")
        self.crm.employee_rows = [
            {
                "name": "HR-EMP-OTHER",
                "employee_name": "Omid Other",
                "user_id": OTHER,
                "department": "Sales",
                "date_of_joining": add_years(self.today, -2),
                "status": "Active",
            },
            {
                "name": "HR-EMP-NEW",
                "employee_name": "New Joiner",
                "date_of_joining": add_days(self.today, -10),
                "status": "Active",
            },
        ]
        hr_dashboard.notify_work_anniversaries()
        hr_dashboard.notify_work_anniversaries()
        notices = frappe.get_all(
            "HD Notification",
            filters={"dedupe_key": ("like", "work-anniversary:%")},
            fields=["user_to", "message", "link", "notification_type"],
        )
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0].user_to, HR)
        self.assertIn("Omid Other (Sales) completes 2 years", notices[0].message)
        self.assertEqual(notices[0].link, "/reports/hr-dashboard")

    def test_hr_managers_hear_a_week_ahead(self):
        hr_dashboard.ensure_roles()
        frappe.get_doc("User", HR).add_roles("HR Manager")
        frappe.get_doc("User", WORKER).add_roles("HR User")
        soon = add_days(add_years(self.today, -3), 7)
        self.crm.employee_rows = [
            {
                "name": "HR-EMP-OTHER",
                "employee_name": "Omid Other",
                "department": "Sales",
                "date_of_joining": soon,
                "status": "Active",
            },
            {
                "name": "HR-EMP-LATER",
                "employee_name": "Later Joiner",
                "date_of_joining": add_days(add_years(self.today, -1), 8),
                "status": "Active",
            },
        ]
        hr_dashboard.notify_work_anniversaries()
        hr_dashboard.notify_work_anniversaries()
        notices = frappe.get_all(
            "HD Notification",
            filters={"dedupe_key": ("like", "work-anniversary-soon:%")},
            fields=["user_to", "message"],
        )
        # the HR Manager only, once, and not yet for an anniversary 8 days away
        self.assertEqual([n.user_to for n in notices], [HR])
        self.assertIn("Omid Other (Sales) completes 3 years", notices[0].message)
        self.assertIn("in 7 days", notices[0].message)

    def test_anniversary_notices_are_emailed_with_chat_on(self):
        hr_dashboard.ensure_roles()
        frappe.get_doc("User", HR).add_roles("HR Manager")
        self.crm.employee_rows = [
            {
                "name": "HR-EMP-OTHER",
                "employee_name": "Omid Other",
                "date_of_joining": add_days(add_years(self.today, -2), 7),
                "status": "Active",
            }
        ]
        # chat on: the notice goes to chat (left out here), and the email is the job's
        notice = "helpdesk.helpdesk.doctype.hd_notification.hd_notification"
        with patch.object(hr_dashboard, "chat_is_on", return_value=True), patch(
            "helpdesk.chat_notifications.is_enabled", return_value=True
        ), patch(f"{notice}.HDNotification.queue_chat"), patch(
            "frappe.sendmail"
        ) as sendmail:
            hr_dashboard.notify_work_anniversaries()
        mails = [c.kwargs for c in sendmail.call_args_list]
        self.assertEqual([m["recipients"] for m in mails], [[HR]])
        self.assertIn(
            "Omid Other completes 2 years at work in 7 days", mails[0]["subject"]
        )

    def anniversary_settings(self, **values):
        # written whole: a partly written Single reads its other values as off
        values = {"remind_hr_days": 7, "wish_employees": 0, **values}
        frappe.db.set_single_value(recruitment_emails.SETTINGS, values)
        frappe.clear_document_cache(
            recruitment_emails.SETTINGS, recruitment_emails.SETTINGS
        )

    def anniversary_emails(self) -> list[dict]:
        """What the anniversary job emails, run twice."""
        make_email_account("hr-dash@example.com", default_outgoing=1)
        with patch.object(hr_dashboard, "chat_is_on", return_value=False), patch(
            "frappe.sendmail"
        ) as sendmail:
            hr_dashboard.notify_work_anniversaries()
            hr_dashboard.notify_work_anniversaries()
        return [c.kwargs for c in sendmail.call_args_list]

    def omid(self, joined, **values):
        return {
            "name": "HR-EMP-OTHER",
            "employee_name": "Omid Other",
            "first_name": "Omid",
            "department": "Sales",
            "designation": "Sales Executive",
            "date_of_joining": joined,
            "status": "Active",
            **values,
        }

    def test_hr_managers_hear_as_many_days_ahead_as_set(self):
        hr_dashboard.ensure_roles()
        frappe.get_doc("User", HR).add_roles("HR Manager")
        self.crm.employee_rows = [self.omid(add_days(add_years(self.today, -2), 12))]
        self.anniversary_settings(remind_hr_days=14)
        mails = self.anniversary_emails()
        self.assertEqual([m["recipients"] for m in mails], [[HR]])
        self.assertEqual(
            mails[0]["subject"], "Omid Other completes 2 years at work in 12 days"
        )
        for text in ("Sales Executive", "Sales", "/helpdesk/reports/hr-dashboard"):
            self.assertIn(text, mails[0]["message"])
        # on the day only: nothing ahead
        frappe.db.delete(
            "HD Notification", {"dedupe_key": ("like", "work-anniversary%")}
        )
        self.anniversary_settings(remind_hr_days=0)
        self.assertEqual(self.anniversary_emails(), [])

    def test_the_anniversary_emails_follow_their_wording(self):
        hr_dashboard.ensure_roles()
        frappe.get_doc("User", HR).add_roles("HR Manager")
        self.crm.employee_rows = [self.omid(add_years(self.today, -3))]
        self.anniversary_settings(
            anniversary_today_subject="Cake for {{ first_name }}: {{ years }}!"
        )
        mails = self.anniversary_emails()
        self.assertEqual([m["subject"] for m in mails], ["Cake for Omid: 3 years!"])

    def test_the_employee_is_wished_on_the_day_when_switched_on(self):
        hr_dashboard.ensure_roles()
        frappe.get_doc("User", HR).add_roles("HR Manager")
        self.crm.employee_rows = [
            self.omid(
                add_years(self.today, -1),
                company="TBO India LLP",
                company_email="omid@company.example",
                prefered_email="omid.home@example.com",
            ),
            # a week away: wished on the day, not now
            {
                **self.omid(add_days(add_years(self.today, -2), 7)),
                "name": "HR-EMP-LATER",
                "company_email": "later@company.example",
            },
        ]
        for key in ("HR-EMP-OTHER", "HR-EMP-LATER"):
            for day in (self.today, add_days(self.today, 7)):
                frappe.cache.delete_value(f"{hr_dashboard.WISH_PREFIX}:{key}:{day}")
        self.assertNotIn(
            ["omid.home@example.com"],
            [m["recipients"] for m in self.anniversary_emails()],
        )
        frappe.db.delete(
            "HD Notification", {"dedupe_key": ("like", "work-anniversary%")}
        )
        self.anniversary_settings(wish_employees=1)
        wishes = [
            m
            for m in self.anniversary_emails()
            if m["recipients"] == ["omid.home@example.com"]
        ]
        # once, however often the job runs
        self.assertEqual(len(wishes), 1)
        self.assertEqual(wishes[0]["subject"], "🎉 Happy work anniversary, Omid!")
        self.assertIn("<strong>1 year</strong>", wishes[0]["message"])
        self.assertIn("TBO India LLP HR", wishes[0]["message"])

    def test_no_notice_without_hr_people(self):
        self.crm.employee_rows = [
            {
                "name": "HR-EMP-OTHER",
                "employee_name": "Omid Other",
                "date_of_joining": add_years(self.today, -2),
            }
        ]
        with patch.object(hr_dashboard, "hr_users", return_value=[]):
            hr_dashboard.notify_work_anniversaries()
        self.assertFalse(
            frappe.db.exists(
                "HD Notification", {"dedupe_key": ("like", "work-anniversary:%")}
            )
        )

    # --- the ERP parts --------------------------------------------------------------

    def test_recruitment(self):
        self.crm.hr_rows = make_hrms_rows(self.today)
        data = self.part("recruitment")
        self.assertEqual([o["name"] for o in data["openings"]], ["HR-OPN-DEV"])
        opening = data["openings"][0]
        self.assertEqual((opening["vacancies"], opening["applicants"]), (2, 2))
        self.assertEqual(data["pipeline"], {"Open": 1, "Accepted": 1})
        interview = data["upcoming_interviews"][0]
        self.assertEqual(
            (interview["applicant_name"], interview["from_time"]), ("Asha", "09:30")
        )
        self.assertEqual(data["totals"]["offers_waiting"], 1)
        self.assertEqual(data["totals"]["interviews_this_week"], 1)

    def test_payroll_needs_the_erp_to_allow_salaries(self):
        self.crm.hr_rows = make_hrms_rows(self.today)
        self.erp(salaries=False)
        self.assertTrue(self.part("payroll")["restricted"])
        self.assertNotIn("Salary Slip", self.crm.hr_reads)

        frappe.cache.delete_value(hr_dashboard.salary_key_of(HR))
        self.erp(salaries=True)
        data = self.part("payroll")
        period = data["period"]
        self.assertEqual((period["slips"], period["draft"]), (2, 1))
        self.assertEqual((period["gross"], period["net"]), (92000, 83000))
        self.assertEqual(data["previous"]["net"], 81000)
        self.assertEqual(data["by_department"][0]["department"], "Delivery")

    def test_appraisals_of_the_cycle_under_way(self):
        self.crm.hr_rows = make_hrms_rows(self.today)
        data = self.part("appraisals")
        self.assertEqual(data["cycle"]["name"], "CYCLE-NOW")
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["average"], 3.5)

    def test_leave_waiting_for_approval_without_reasons(self):
        self.crm.hr_rows = make_hrms_rows(self.today)
        rows = self.part("leave_requests")["rows"]
        self.assertEqual([r["name"] for r in rows], ["LA-WAITING"])
        self.assertNotIn("description", rows[0])

    def test_an_erp_that_failed_doesnt_hide_payroll(self):
        # the dashboard loads while the ERP site can't answer: nothing is remembered
        self.assertFalse(self.dashboard()["erp"]["available"])
        self.crm.hr_rows = make_hrms_rows(self.today)
        self.erp(salaries=True)
        self.assertNotIn("restricted", self.part("payroll"))

    def test_a_site_without_hrms_or_access_says_why(self):
        self.assertIn("HRMS", self.part("recruitment")["missing"])
        self.crm.hr_error = CRMPermissionError("refused", 403)
        self.assertIn("didn't allow", self.part("appraisals")["error"])

    def test_parts_are_read_as_the_person_through_tbo_smart(self):
        self.crm.hr_rows = make_hrms_rows(self.today)
        self.part("recruitment")
        self.assertIn("tbo_smart.api.hub_hr.get_hr_rows", self.crm.lead_paths)
        calls = [c for c in self.crm.lead_calls if c[0] == "get_hr_rows"]
        self.assertTrue(calls)
        self.assertTrue(all(c[2]["acting_user"] == HR for c in calls))

    def test_an_older_tbo_smart_says_it_needs_the_latest(self):
        self.crm.lead_answers["get_hr_rows"] = CRMError(
            "no", 417, "AttributeError: module has no attribute 'get_hr_rows'"
        )
        self.assertIn("latest TBO Smart", self.part("recruitment")["error"])

    def test_parts_are_kept_until_refresh(self):
        self.crm.hr_rows = make_hrms_rows(self.today)
        self.part("recruitment")
        reads = len(self.crm.hr_reads)
        self.part("recruitment")
        self.assertEqual(len(self.crm.hr_reads), reads)
        run_as_user(HR, hr_dashboard.refresh)
        self.part("recruitment")
        self.assertGreater(len(self.crm.hr_reads), reads)

    # --- doing HR's work from the hub (helpdesk.api.hr_actions) ----------------------

    def test_hr_work_goes_to_tbo_smart_as_the_person(self):
        self.crm.lead_answers["get_hr_doc"] = {"doctype": "Goal", "doc": {}}
        self.crm.lead_answers["save_hr_doc"] = {"doctype": "Goal", "doc": {}}
        page = run_as_user(HR, lambda: hr_actions.get_hr_doc("Goal"))
        self.assertEqual(page["erp_url"], self.crm.base)
        self.assertEqual(self.crm.lead_calls[-1][2]["name"], "")
        saved = run_as_user(
            HR,
            lambda: hr_actions.save_hr_doc(
                '{"doctype": "Goal", "goal_name": "Ship"}', action="Submit"
            ),
        )
        name, post, params = self.crm.lead_calls[-1]
        self.assertEqual(name, "save_hr_doc")
        self.assertTrue(post)
        self.assertEqual(params["doc"], {"doctype": "Goal", "goal_name": "Ship"})
        self.assertEqual(params["action"], "Submit")
        self.assertEqual(params["acting_user"], HR)
        self.assertEqual(saved["erp_url"], self.crm.base)
        self.assertIn("tbo_smart.api.hub_hr.get_hr_doc", self.crm.lead_paths)

    def test_setting_an_employee_to_left_removes_their_access_at_once(self):
        self.crm.lead_answers["save_hr_doc"] = {"doctype": "Employee", "doc": {}}
        for status, runs in (("Active", 0), ("Left", 1)):
            doc = {"doctype": "Employee", "name": "EMP-ANU", "status": status}
            with patch("helpdesk.integrations.crm.leavers.run_soon") as run_soon:
                run_as_user(HR, lambda doc=doc: hr_actions.save_hr_doc(doc))
            self.assertEqual(run_soon.call_count, runs, status)

    def test_an_applicants_interviews_and_open_offer(self):
        asha = {"job_applicant": "asha@example.com", "docstatus": 0}
        self.crm.hr_rows = {
            "Interview": [
                {
                    **asha,
                    "name": "INT-2",
                    "interview_type": "HR round",
                    "status": "Pending",
                    "scheduled_on": "2026-12-30",
                    "from_time": "9:30:00",
                },
                {
                    **asha,
                    "name": "INT-1",
                    "interview_type": "Technical",
                    "status": "Cleared",
                    "scheduled_on": "2026-12-28",
                    "from_time": "14:00:00",
                },
                {**asha, "name": "INT-OFF", "status": "Cancelled"},
                {**asha, "name": "INT-BEN", "job_applicant": "ben@example.com"},
            ],
            "Job Offer": [
                {**asha, "name": "OFF-NO", "status": "Rejected"},
                {**asha, "name": "OFF-1", "status": "Awaiting Response"},
            ],
        }
        answer = run_as_user(
            HR, lambda: hr_hiring.get_applicant_hiring("asha@example.com")
        )
        self.assertEqual(
            [(i["name"], i["round"], i["from_time"]) for i in answer["interviews"]],
            [("INT-1", "Technical", "14:00"), ("INT-2", "HR round", "09:30")],
        )
        self.assertEqual(answer["offer"], "OFF-1")

    def test_a_job_offer_is_filled_from_the_applicant_and_their_opening(self):
        docs = {
            # an older HRMS: its Job Offer has no department
            "Job Offer": {
                "doctype": "Job Offer",
                "__islocal": 1,
                "job_applicant": None,
                "applicant_name": None,
                "applicant_email": None,
                "designation": None,
                "company": "TBO KSA",
                "offer_date": None,
            },
            "Job Applicant": {
                "applicant_name": "Asha Rao",
                "email_id": "asha@example.com",
                "designation": "Web Designer",
                "job_title": "HR-OPN-1",
            },
            "Job Opening": {"company": "TBO India", "department": "Design"},
        }
        self.crm.lead_answers["get_hr_doc"] = lambda doctype, **_kwargs: {
            "doctype": doctype,
            "doc": dict(docs[doctype]),
        }
        page = run_as_user(
            HR,
            lambda: hr_actions.get_hr_doc(
                "Job Offer",
                from_doctype="Job Applicant",
                from_name="asha@example.com",
            ),
        )
        offer = page["doc"]
        self.assertEqual(offer["job_applicant"], "asha@example.com")
        self.assertEqual(offer["applicant_name"], "Asha Rao")
        self.assertEqual(offer["applicant_email"], "asha@example.com")
        self.assertEqual(offer["designation"], "Web Designer")
        self.assertEqual(offer["company"], "TBO India")
        self.assertEqual(offer["offer_date"], today())
        self.assertNotIn("department", offer)

        # an offer starts at its letter's notice period, not HRMS's
        docs["Job Offer"]["notice_number_of_days"] = 30
        page = run_as_user(HR, lambda: hr_actions.new_job_offer("asha@example.com"))
        self.assertEqual(page["doc"]["notice_number_of_days"], 90)

        # TBO Smart maps no Job Offer from an applicant, so saving doesn't ask it to
        self.crm.lead_answers["save_hr_doc"] = {"doctype": "Job Offer", "doc": {}}
        run_as_user(
            HR,
            lambda: hr_actions.save_hr_doc(
                offer, from_doctype="Job Applicant", from_name="asha@example.com"
            ),
        )
        self.assertIsNone(self.crm.lead_calls[-1][2]["from_doctype"])

    def test_the_offer_letter_shows_what_is_filled_and_runs_nothing(self):
        doc = {
            "name": "HR-OFF-1",
            "applicant_name": "Asha <b>Rao</b>",
            "designation": "Web Designer",
            "company": "TBO India",
            "offer_date": "2026-12-26",
            "date_of_joining": "2027-01-04",
            "notice_number_of_days": 60,
            "offer_terms": [{"offer_term": "Laptop", "value": "Provided"}],
            "terms": "<p>Keep it private.</p><script>alert(1)</script>",
        }
        answer = run_as_user(
            HR, lambda: hr_hiring.preview_job_offer(frappe.as_json(doc))
        )
        self.assertEqual(answer["letter"], "standard")
        html = answer["html"]
        for text in (
            "Web Designer",
            "4 January 2027",
            "60</span> working days",
            "Laptop",
            "5. Additional terms",
            "6. Acceptance",
            "use the link in our email",
        ):
            self.assertIn(text, html)
        self.assertIn("Keep it private.", html)
        self.assertIn("Asha &lt;b&gt;Rao", html)
        self.assertNotIn("<script", html)
        self.assertNotIn("valid till", html)
        # nothing of another job's duties: HR writes them
        self.assertNotIn("Role &amp; responsibilities", html)
        self.assertTrue(answer["needs_duties"])
        with self.assertRaises(frappe.PermissionError):
            run_as_user(OUTSIDER, lambda: hr_hiring.preview_job_offer(doc))

    def test_an_accounts_offer_has_an_accountants_duties(self):
        def preview(designation, department=None):
            doc = {"designation": designation, "department": department}
            return run_as_user(HR, lambda: hr_hiring.preview_job_offer(doc))

        for role in (("Accountant",), ("Executive", "Accounts - TBO")):
            answer = preview(*role)
            self.assertEqual(answer["letter"], "accounts")
            self.assertFalse(answer["needs_duties"])
            self.assertIn("4. Role &amp; responsibilities", answer["html"])
            self.assertIn("Receivables Calling &amp; Follow-Up:", answer["html"])
            self.assertIn("6. Acceptance", answer["html"])
        self.assertEqual(preview("Account Manager")["letter"], "standard")

    def test_an_offer_is_ready_only_once_its_duties_are_written(self):
        name = "HR-OFF-DUTIES"
        self.crm.lead_answers["get_hr_doc"] = lambda **_kwargs: {
            "doc": {"name": name, "docstatus": 0, "designation": "Web Designer"},
            "permissions": {"save": True},
        }

        def mark_ready():
            run_as_user(HR, lambda: hr_offer_email.set_offer_ready(name, True))

        self.assertRaises(frappe.ValidationError, mark_ready)
        sections = default_sections("standard")
        duties = next(s for s in sections if s["key"] == DUTIES)
        duties["body"] = "- Design web pages."
        run_as_user(
            HR,
            lambda: hr_offer_email.save_offer_text(
                name, "standard", {"standard": sections}
            ),
        )
        mark_ready()
        self.assertTrue(
            run_as_user(HR, lambda: hr_offer_email.get_offer_letter(name))["ready"]
        )

    def test_a_sales_offer_has_the_sales_letter(self):
        doc = {
            "applicant_name": "Asha <b>Rao</b>",
            "designation": "Business Development Executive",
            "company": "TBO India",
            "offer_date": "2026-12-18",
            "date_of_joining": "2026-12-21",
            "ctc": 180000,
            "probation_period_days": 90,
            "notice_number_of_days": 60,
            "terms": "<p>Travel is paid.</p><script>alert(1)</script>",
        }

        def preview(letter=None, **values):
            return run_as_user(
                HR, lambda: hr_hiring.preview_job_offer({**doc, **values}, letter)
            )

        answer = preview()
        self.assertEqual(answer["letter"], "sales")
        html = " ".join(answer["html"].split())
        for text in (
            "INR 15,000/- (Rupees Fifteen Thousand Only)",
            "3 months",
            "60</span> working days",
            "Monday to Saturday",
            "21 December 2026",
            "Asha &lt;b&gt;Rao",
            "Travel is paid.",
            "13. Acceptance",
            "use the link in our email",
        ):
            self.assertIn(text, html)
        self.assertNotIn("<script", html)
        self.assertNotIn("salary details are provided", html)
        # the page scrolls the letter to the part a field fills
        for field in ("applicant_name", "date_of_joining", "probation_period_days"):
            self.assertIn(f'data-field="{field}"', html)
        # HRMS's own monthly gross, over a twelfth of a CTC that has the employer's share
        self.assertIn(
            "INR 1,50,000/- (Rupees One Lakh Fifty Thousand Only)",
            preview(gross=150000)["html"],
        )
        self.assertIn(hr_hiring.BLANK, preview(ctc=0)["html"])
        # the one picked on the page wins over the role's
        self.assertNotIn("monthly collection", preview("standard")["html"])
        self.assertEqual(preview(designation="Web Designer")["letter"], "standard")
        self.assertEqual(
            preview(designation="Executive", department="Sales - TBO")["letter"],
            "sales",
        )

    def test_hr_edits_the_offer_letters_text_for_one_offer(self):
        doc = {
            "name": "HR-OFF-TEXT",
            "docstatus": 0,
            "applicant_name": "Asha Rao",
            "designation": "Sales Executive",
            "company": "TBO India",
            "probation_period_days": 90,
        }
        self.crm.lead_answers["get_hr_doc"] = lambda **_kwargs: {
            "doc": dict(doc),
            "permissions": {"save": True},
        }

        def as_hr(method, *args):
            return run_as_user(HR, lambda: method(*args))

        def kept_texts():
            return as_hr(hr_offer_email.get_offer_letter, doc["name"])["texts"]

        def save(sections):
            as_hr(
                hr_offer_email.save_offer_text,
                doc["name"],
                "sales",
                {"sales": sections},
            )

        first = as_hr(hr_hiring.preview_job_offer, doc)
        self.assertIn("probation period", first["placeholders"])
        sections = first["sections"]
        leave = next(s for s in sections if s["key"] == "leave")
        leave["enabled"] = 0
        probation = next(s for s in sections if s["key"] == "probation")
        probation["body"] = (
            "**Two** reviews <script>alert(1)</script> in {probation period}.\n"
            "- Valid till {valid till}\n- Kept"
        )
        # as the page sends them, with marks of its own
        probation["edited"] = 1
        save(sections)
        texts = kept_texts()
        self.assertNotIn("edited", texts["sales"][2])

        with patch(
            "helpdesk.api.hr_hiring.document_file",
            side_effect=lambda html, title: (title, html.encode()),
        ):
            as_hr(hr_hiring.job_offer_pdf, doc["name"], "sales")
        html = frappe.response.filecontent.decode()
        self.assertIn("<strong>Two</strong> reviews &lt;script&gt;", html)
        self.assertIn('data-field="probation_period_days">3 months</span>.', html)
        self.assertIn("<ul><li>Kept</li></ul>", html)
        self.assertNotIn("Casual Leave", html)
        # numbered without the one switched off
        self.assertIn("10. Notice period", html)
        # the other letter keeps the hub's text
        standard = as_hr(hr_hiring.preview_job_offer, doc, "standard", texts)
        self.assertNotIn("reviews", standard["html"])

        # ready, the text can't change either
        as_hr(hr_offer_email.set_offer_ready, doc["name"], True)
        with self.assertRaises(frappe.ValidationError):
            save(sections)
        as_hr(hr_offer_email.set_offer_ready, doc["name"], False)
        # put back as the hub has it, nothing is kept
        save(as_hr(hr_hiring.preview_job_offer, doc)["sections"])
        self.assertEqual(kept_texts(), {})
        with self.assertRaises(frappe.PermissionError):
            run_as_user(
                OUTSIDER,
                lambda: hr_offer_email.save_offer_text(doc["name"], "sales", {}),
            )

    def test_hr_adds_a_letter_of_their_own(self):
        def as_hr(method, *args):
            return run_as_user(HR, lambda: method(*args))

        def letter(body="Join as {position}.", **values):
            return {
                "letter_name": "Test developer",
                "used_for": "Test Dev,  test dev, Test Intern",
                "enabled": 1,
                "sections": [{"heading": "Work", "body": body}],
                **values,
            }

        for refused in (
            letter(body="Pay is {salry}."),
            letter(body="Join as {Position}."),
            letter(sections=[]),
            letter(letter_name="Sales"),
        ):
            with self.assertRaises(frappe.ValidationError):
                as_hr(hr_offer_letters.save_letter, refused)
        name = as_hr(hr_offer_letters.save_letter, letter())
        saved = as_hr(hr_offer_letters.get_letter, name)
        self.assertEqual(saved["used_for"], "Test Dev, Test Intern")
        self.assertTrue(saved["sections"][0]["key"])
        with self.assertRaises(frappe.ValidationError):
            as_hr(
                hr_offer_letters.save_letter,
                letter(letter_name="Another", used_for="test intern"),
            )
        listed = as_hr(hr_offer_letters.get_letters)
        self.assertEqual(
            [r["name"] for r in listed["letters"][:3]],
            ["standard", "accounts", "sales"],
        )
        self.assertIn(name, [r["name"] for r in listed["letters"]])

        # an offer for its role starts on it; only whole words count
        doc = {
            "name": "HR-OFF-OWN",
            "docstatus": 0,
            "applicant_name": "Asha Rao",
            "designation": "Senior Test Dev",
            "company": "TBO India",
        }
        first = as_hr(hr_hiring.preview_job_offer, doc)
        self.assertEqual(first["letter"], name)
        self.assertIn("Join as Senior Test Dev.", first["html"])
        self.assertNotIn("sales targets", first["html"])
        other = {**doc, "designation": "Test International"}
        self.assertEqual(
            as_hr(hr_hiring.preview_job_offer, other)["letter"], "standard"
        )

        # one that leaves the duties to each offer can't go without them
        self.assertFalse(first["needs_duties"])
        empty = {"key": "role_&_responsibilities", "heading": "Role", "body": ""}
        sections = [*saved["sections"], empty]
        self.assertTrue(
            as_hr(hr_hiring.preview_job_offer, doc, name, {name: sections})[
                "needs_duties"
            ]
        )

        # marked ready, the offer keeps its text when the letter changes
        self.crm.lead_answers["get_hr_doc"] = lambda **_kwargs: {
            "doc": dict(doc),
            "permissions": {"save": True},
        }

        def kept_texts():
            return as_hr(hr_offer_email.get_offer_letter, doc["name"])["texts"]

        as_hr(hr_offer_email.set_offer_ready, doc["name"], True, name)
        self.assertEqual(kept_texts()[name][0]["body"], "Join as {position}.")
        as_hr(hr_offer_email.set_offer_ready, doc["name"], False)
        self.assertEqual(kept_texts(), {})
        as_hr(hr_offer_email.set_offer_ready, doc["name"], True, name)
        as_hr(
            hr_offer_letters.save_letter,
            {**saved, "sections": [{"heading": "Work", "body": "New text"}]},
        )
        self.assertEqual(kept_texts()[name][0]["body"], "Join as {position}.")
        # the page someone else had open is out of date
        with self.assertRaises(frappe.TimestampMismatchError):
            as_hr(hr_offer_letters.save_letter, saved)
        with self.assertRaises(frappe.ValidationError):
            as_hr(hr_offer_letters.delete_letter, name)

        # off, no new offer starts on it
        now = as_hr(hr_offer_letters.get_letter, name)
        as_hr(hr_offer_letters.save_letter, {**now, "enabled": 0})
        self.assertEqual(as_hr(hr_hiring.preview_job_offer, doc)["letter"], "standard")
        unused = as_hr(
            hr_offer_letters.save_letter, letter(letter_name="Unused", used_for="")
        )
        as_hr(hr_offer_letters.delete_letter, unused)
        self.assertFalse(frappe.db.exists("HD Offer Letter Template", unused))
        for refused in (
            hr_offer_letters.get_letters,
            lambda: hr_offer_letters.save_letter(letter()),
            lambda: hr_offer_letters.delete_letter(name),
        ):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(OUTSIDER, refused)

    def test_a_new_interview_needs_an_interviewer(self):
        self.crm.lead_answers["save_hr_doc"] = {"doctype": "Interview", "doc": {}}

        def save(**values):
            doc = {"doctype": "Interview", **values}
            run_as_user(HR, lambda: hr_actions.save_hr_doc(doc))

        for rows in ([], [{"interviewer": None}]):
            with self.assertRaises(frappe.ValidationError):
                save(interview_details=rows)
        save(interview_details=[{"interviewer": HR}])
        # one made before this can still be changed
        save(name="INT-1")

    def test_the_offer_pdf_is_the_saved_offer(self):
        self.crm.lead_answers["get_hr_doc"] = {
            "doc": {"name": "HR-OFF-1", "applicant_name": "Asha Rao"}
        }
        with patch(
            "helpdesk.api.hr_hiring.document_file",
            side_effect=lambda html, title: (f"{title}.pdf", html.encode()),
        ):
            run_as_user(HR, lambda: hr_hiring.job_offer_pdf("HR-OFF-1"))
        self.assertEqual(frappe.response.filename, "Job offer Asha Rao HR-OFF-1.pdf")
        self.assertIn(b"Asha Rao", frappe.response.filecontent)

    def test_an_offer_is_marked_ready_sent_and_answered(self):
        name = "HR-OFF-SEND"
        offer = {
            "doctype": "Job Offer",
            "name": name,
            "docstatus": 0,
            "status": "Draft",
            "applicant_name": "Asha Rao",
            "applicant_email": "asha@example.com",
            "designation": "Sales Executive",
            "company": "TBO India",
        }

        def answer():
            return {"doc": dict(offer), "permissions": {"save": not offer["docstatus"]}}

        def save(doc, action, **_kwargs):
            offer.update(doc)
            if action == "Submit":
                offer.update(docstatus=1, status="Ready to Send")
            return answer()

        self.crm.lead_answers.update(
            get_hr_doc=lambda **_kwargs: answer(),
            save_hr_doc=save,
            attach_hr_file={"file_url": "/private/files/offer.pdf"},
            get_hr_rows={"rows": [{"name": "EMP-1", "job_offer": name}]},
        )

        def kept():
            return run_as_user(HR, lambda: hr_offer_email.get_offer_letter(name))

        def send(to="asha@example.com", subject="Job offer"):
            run_as_user(
                HR,
                lambda: hr_offer_email.send_offer(name, to, subject, "Dear <b>\nAsha"),
            )

        for patcher in (
            patch("helpdesk.api.hr_offer_email.check_can_send"),
            patch(
                "helpdesk.api.hr_hiring.document_file",
                side_effect=lambda html, title: (f"{title}.pdf", html.encode()),
            ),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        with patch("frappe.sendmail") as sendmail:
            # not before it is ready
            self.assertRaises(frappe.ValidationError, send)
            # with no letter picked none is kept, so the offer's role still decides it
            run_as_user(HR, lambda: hr_offer_email.set_offer_ready(name, True))
            self.assertIsNone(kept()["letter"])
            run_as_user(HR, lambda: hr_offer_email.set_offer_ready(name, True, "sales"))
            self.assertTrue(kept()["ready"])
            # ready, it can't be changed, until it is reopened
            with self.assertRaises(frappe.ValidationError):
                run_as_user(HR, lambda: hr_actions.save_hr_doc(dict(offer)))
            run_as_user(HR, lambda: hr_offer_email.set_offer_ready(name, False))
            run_as_user(HR, lambda: hr_actions.save_hr_doc(dict(offer)))
            run_as_user(HR, lambda: hr_offer_email.set_offer_ready(name, True))
            self.assertRaises(
                frappe.InvalidEmailAddressError, lambda: send(to="not an address")
            )
            sendmail.assert_not_called()
            self.assertEqual(offer["docstatus"], 0)

            send()
        mail = sendmail.call_args.kwargs
        self.assertEqual(mail["recipients"], ["asha@example.com"])
        self.assertIn("<p>Dear &lt;b&gt;<br>Asha</p>", mail["message"])
        self.assertIn(b"INCENTIVE", mail["attachments"][0]["fcontent"].upper())
        # submitted as it is sent, then awaiting the answer
        self.assertEqual(
            (offer["docstatus"], offer["status"]), (1, "Awaiting Response")
        )
        letter = kept()
        self.assertEqual(
            [(e["sent_to"], e["file_url"]) for e in letter["emails"]],
            [("asha@example.com", "/private/files/offer.pdf")],
        )
        self.assertIsNone(letter["employee"])
        # a sent offer can't be reopened
        with self.assertRaises(frappe.ValidationError):
            run_as_user(HR, lambda: hr_offer_email.set_offer_ready(name, False))

        offer["status"] = "Accepted"
        self.assertEqual(kept()["employee"], "EMP-1")
        # an older HRMS links the employee to the applicant only
        offer["job_applicant"] = "asha@example.com"
        self.crm.lead_answers["get_hr_rows"] = {
            "rows": [
                {"name": "EMP-0", "job_applicant": None},
                {"name": "EMP-2", "job_applicant": "asha@example.com"},
            ]
        }
        self.assertEqual(kept()["employee"], "EMP-2")
        self.assertRaises(frappe.ValidationError, send)
        with self.assertRaises(frappe.PermissionError):
            run_as_user(OUTSIDER, lambda: hr_offer_email.get_offer_letter(name))

        # HRMS gives a deleted offer's number to the next one, which starts afresh
        offer.update(docstatus=0, status="Draft", creation="2026-12-28 10:00:00")
        self.assertEqual(
            (kept()["ready"], kept()["letter"], kept()["emails"]), (False, None, [])
        )
        run_as_user(HR, lambda: hr_actions.save_hr_doc(dict(offer)))

    def test_the_appointment_letter_is_the_one_for_the_role(self):
        for designation, role in (
            ("Accountant", "accountant"),
            ("Content Writer", "content_writer"),
            ("Digital Marketing Executive", "digital_marketer"),
            ("ERP Consultant", "erp_consultant"),
            ("Frappe Developer", "frappe_developer"),
            ("Graphic Designer", "graphic_designer"),
            ("Project Coordinator", "project_coordinator"),
            ("Videographer & Editor", "videographer_editor"),
            ("Sales Executive", "standard"),
            ("Account Manager", "standard"),
        ):
            self.assertEqual(appointment_role({"designation": designation}), role)
        # as for the offer's own letter
        offer = {"designation": "Executive", "department": "Accounts - TBO"}
        self.assertEqual(appointment_role(offer), "accountant")
        for role in APPOINTMENT_ROLES:
            sections = appointment_sections(role)
            self.assertEqual(len(sections), 11)
            self.assertTrue(all(s["body"] for s in sections), role)

        offer = {
            "applicant_name": "Asha <b>Rao</b>",
            "designation": "Graphic Designer",
            "company": "TBO India",
            "date_of_joining": "2027-01-04",
            "ctc": 180000,
        }

        def preview(**values):
            return run_as_user(
                HR,
                lambda: hr_appointment.preview_appointment_letter({**offer, **values}),
            )

        answer = preview()
        self.assertEqual(answer["letter"], "graphic_designer")
        self.assertFalse(answer["needs_duties"])
        html = " ".join(answer["html"].split())
        for text in (
            "<h1>APPOINTMENT LETTER</h1>",
            "conditions of this Appointment Letter",
            "role expectations",
            "4 January 2027",
            "INR 15,000/- (Rupees Fifteen Thousand Only)",
            "4. Role &amp; responsibilities",
            "1. Creative Design &amp; Brand Communication",
            "5. Performance evaluation",
            "10. Acceptance",
            "Asha &lt;b&gt;Rao",
        ):
            self.assertIn(text, html)
        self.assertNotIn("Offer Letter", html)
        # a role without a letter of its own gets no other job's duties
        answer = preview(designation="Sales Executive")
        self.assertEqual(answer["letter"], "standard")
        self.assertTrue(answer["needs_duties"])
        self.assertNotIn("Performance evaluation", answer["html"])
        self.assertIn("8. Acceptance", answer["html"])
        with self.assertRaises(frappe.PermissionError):
            run_as_user(
                OUTSIDER, lambda: hr_appointment.preview_appointment_letter(offer)
            )

    def test_an_appointment_letter_is_edited_and_sent_once_the_offer_is_accepted(self):
        name = "HR-OFF-APPOINT"
        offer = fake_erp_offer(self.crm, name, designation="Sales Executive")
        can = {"save": False, "update": True}
        self.crm.lead_answers["get_hr_doc"] = lambda **_asked: {
            "doc": dict(offer),
            "permissions": can,
        }

        def as_hr(method, *args):
            return run_as_user(HR, lambda: method(*args))

        def kept():
            return as_hr(hr_appointment.get_appointment_letter, name)

        def save(sections, joining="2027-01-04"):
            texts = {"standard": sections}
            as_hr(
                hr_appointment.save_appointment_letter, name, "standard", texts, joining
            )

        def send():
            as_hr(
                hr_appointment.send_appointment_letter,
                name,
                "asha@example.com",
                "Appointment letter",
                "Dear Asha",
            )

        for patcher in (
            patch("helpdesk.api.hr_offer_email.check_can_send"),
            patch(
                "helpdesk.api.hr_appointment.document_file",
                side_effect=lambda html, title: (f"{title}.pdf", html.encode()),
            ),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        sections = appointment_sections("standard")
        with patch("frappe.sendmail") as sendmail:
            # not before the applicant accepted
            self.assertRaises(frappe.ValidationError, save, sections)
            offer["status"] = "Accepted"
            # nor without a date of joining, or the job's duties
            self.assertRaises(frappe.ValidationError, send)
            save(sections)
            self.assertEqual(kept()["texts"], {})
            self.assertRaises(frappe.ValidationError, send)
            duties = next(s for s in sections if s["key"] == DUTIES)
            duties["body"] = "- Meet customers. <script>alert(1)</script>"
            save(sections)
            sendmail.assert_not_called()
            self.assertIsNone(number_of(APPOINTMENT, offer))
            send()
        number = number_of(APPOINTMENT, offer)
        self.assertRegex(number, rf"^TBO/AL/{self.today:%y}/\d{{4}}$")
        mail = sendmail.call_args.kwargs
        self.assertEqual(mail["recipients"], ["asha@example.com"])
        # it is signed on paper: there is no link to answer at
        self.assertEqual(mail["message"], "<p>Dear Asha</p>")
        html = mail["attachments"][0]["fcontent"].decode()
        self.assertIn("Meet customers. &lt;script&gt;", html)
        self.assertIn("4 January 2027", html)
        self.assertIn(number, html)
        letter = kept()
        self.assertEqual(letter["letter"], "standard")
        self.assertEqual(letter["joining_date"], "2027-01-04")
        self.assertEqual(
            [(e["sent_to"], e["file_url"]) for e in letter["emails"]],
            [("asha@example.com", "/private/files/offer.pdf")],
        )
        # the offer's own letter and emails are apart from it
        own = as_hr(hr_offer_email.get_offer_letter, name)
        self.assertEqual((own["texts"], own["emails"]), ({}, []))

        as_hr(hr_appointment.appointment_letter_pdf, name)
        self.assertIn(b"Meet customers.", frappe.response.filecontent)
        self.assertIn(number.encode(), frappe.response.filecontent)

        can["update"] = False
        self.assertRaises(frappe.PermissionError, save, sections)
        for method in (
            lambda: hr_appointment.get_appointment_letter(name),
            lambda: hr_appointment.save_appointment_letter(name, "standard", {}),
        ):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(OUTSIDER, method)

    def test_an_experience_certificate_is_only_for_someone_who_left(self):
        name = "HR-EMP-LEFT"
        employee = {
            "name": name,
            "employee_name": "Asha <b>Rao</b>",
            "designation": "Accountant",
            "gender": "Female",
            "status": "Active",
            "date_of_joining": "2024-01-04",
            "relieving_date": "2026-12-24",
            "personal_email": "asha@example.com",
            "company_email": "asha@company.example",
        }
        self.crm.lead_answers["get_hr_doc"] = lambda **_asked: {
            "doc": dict(employee),
            "permissions": {"save": True},
        }
        self.crm.lead_answers["attach_hr_file"] = {"file_url": "/private/files/e.pdf"}
        when = {"name": name, "issued_on": "2026-12-29"}
        mail = {"to": "asha@example.com", "subject": "Certificate", "message": "Dear"}

        def as_hr(method, **values):
            return run_as_user(HR, lambda: method(**values))

        def attached():
            return [c[2] for c in self.crm.lead_calls if c[0] == "attach_hr_file"]

        for patcher in (
            patch("helpdesk.api.hr_offer_email.check_can_send"),
            patch(
                "helpdesk.api.hr_experience.document_file",
                side_effect=lambda html, title: (f"{title}.pdf", html.encode()),
            ),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        with patch("frappe.sendmail") as sendmail:
            # not while they work here, nor without their last day
            for values in ({"status": "Active"}, {"relieving_date": None}):
                was = dict(employee)
                employee.update({"status": "Left", **values})
                for method, args in (
                    (hr_experience.get_certificate, {"name": name}),
                    (hr_experience.save_certificate, when),
                    (hr_experience.send_certificate, {**when, **mail}),
                ):
                    with self.assertRaises(frappe.ValidationError):
                        as_hr(method, **args)
                employee.update(was)
            sendmail.assert_not_called()
            self.assertEqual(attached(), [])

            employee["status"] = "Left"
            start = as_hr(hr_experience.get_certificate, name=name)
            self.assertEqual(start["title"], "Ms.")
            self.assertEqual(start["draft"]["to"], "asha@example.com")
            html = as_hr(hr_experience.preview_certificate, **when, title="Ms.")
            text = " ".join(frappe.utils.strip_html(html).split())
            self.assertIn("Date: 29/12/2026", text)
            self.assertIn(
                "was employed with Team Back Office International as an Accountant"
                " from 04/01/2024 to 24/12/2026.",
                text,
            )
            self.assertIn("Ms. Asha &lt;b&gt;Rao", html)
            self.assertRaises(
                frappe.ValidationError,
                as_hr,
                hr_experience.preview_certificate,
                **when,
                title="<b>",
            )

            # looking gives no number
            self.assertIn(f"TBO/EL/{self.today:%y}/____", html)
            self.assertIsNone(number_of(EXPERIENCE, employee))
            as_hr(hr_experience.save_certificate, **when)
            number = number_of(EXPERIENCE, employee)
            self.assertRegex(number, rf"^TBO/EL/{self.today:%y}/\d{{4}}$")
            sendmail.assert_not_called()
            as_hr(hr_experience.send_certificate, **when, **mail)
        self.assertEqual(
            [(a["doctype"], a["name"]) for a in attached()], [("Employee", name)] * 2
        )
        sent = sendmail.call_args.kwargs
        self.assertEqual(sent["recipients"], ["asha@example.com"])
        self.assertIn(b"EXPERIENCE CERTIFICATE", sent["attachments"][0]["fcontent"])
        as_hr(hr_experience.certificate_pdf, **when)
        # the same one each time it is issued
        for content in (
            sent["attachments"][0]["fcontent"],
            frappe.response.filecontent,
        ):
            self.assertIn(number.encode(), content)

        for method, args in (
            (hr_experience.get_certificate, {"name": name}),
            (hr_experience.preview_certificate, when),
            (hr_experience.certificate_pdf, when),
            (hr_experience.save_certificate, when),
            (hr_experience.send_certificate, {**when, **mail}),
        ):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(OUTSIDER, lambda: method(**args))

    def test_the_certificate_carries_hrs_signature_and_seal(self):
        from PIL import Image

        def picture(data):
            return Image.open(io.BytesIO(base64.b64decode(data.split(",")[1])))

        def as_hr(method, *args, **values):
            return run_as_user(HR, lambda: method(*args, **values))

        save = hr_letter_settings.save_image
        png = base64.b64encode(make_image_bytes("PNG")).decode()
        jpg = base64.b64encode(make_image_bytes("JPEG", "red")).decode()
        gif = base64.b64encode(make_image_bytes("GIF")).decode()
        svg = base64.b64encode(b"<svg onload='alert(1)'/>").decode()
        for image, content in (
            ("signature", gif),
            ("signature", svg),
            ("signature", "not base64"),
            ("modified_by", png),
        ):
            with self.assertRaises(frappe.ValidationError):
                as_hr(save, image, content)
        large = io.BytesIO()
        Image.new("RGB", (3000, 1500)).save(large, format="PNG")
        saved = as_hr(save, "seal", base64.b64encode(large.getvalue()).decode())
        self.assertEqual(picture(saved["seal"]).size, (800, 400))
        self.assertEqual(saved["signature"], "")

        name = "HR-EMP-SIGNED"
        self.crm.lead_answers["get_hr_doc"] = lambda **_asked: {
            "doc": {
                "name": name,
                "employee_name": "Asha Rao",
                "designation": "Accountant",
                "status": "Left",
                "date_of_joining": "2024-01-04",
                "relieving_date": "2026-12-24",
            },
            "permissions": {"save": True},
        }
        when = {"name": name, "issued_on": "2026-12-29"}
        as_hr(save, "seal", "")
        self.assertFalse(as_hr(hr_experience.get_certificate, name)["can_sign"])
        as_hr(save, "signature", png)
        images = as_hr(save, "seal", jpg)
        self.assertEqual(picture(images["seal"]).format, "PNG")
        self.assertEqual(as_hr(hr_letter_settings.get_settings), images)
        self.assertTrue(as_hr(hr_experience.get_certificate, name)["can_sign"])

        # as the page's requests say it
        for signed, shown in (("1", True), ("0", False)):
            html = as_hr(hr_experience.preview_certificate, **when, signed=signed)
            for image in images.values():
                self.assertEqual(image in html, shown)
        with patch(
            "helpdesk.api.hr_experience.document_file",
            side_effect=lambda html, title: (f"{title}.pdf", html.encode()),
        ):
            as_hr(hr_experience.certificate_pdf, **when, signed="1")
        self.assertIn(images["signature"].encode(), frappe.response.filecontent)

        # someone who only looks gets it unsigned
        with patch("helpdesk.api.hr_experience.allows", return_value=False):
            html = as_hr(hr_experience.preview_certificate, **when, signed="1")
            self.assertNotIn(images["signature"], html)
            self.assertFalse(as_hr(hr_experience.get_certificate, name)["can_sign"])

        for method in (
            hr_letter_settings.get_settings,
            lambda: save("signature", png),
        ):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(WORKER, method)

    def test_letter_numbers_count_apart_and_again_each_year(self):
        def issue(letter, name, year, created="2026-01-01"):
            now = get_datetime(f"{year}-06-01 10:00:00")
            with patch("frappe.model.naming.now_datetime", return_value=now):
                return issue_number(letter, {"name": name, "creation": created}, "A")

        self.assertEqual(issue(EXPERIENCE, "E-1", 2091), "TBO/EL/91/0001")
        self.assertEqual(issue(EXPERIENCE, "E-2", 2091), "TBO/EL/91/0002")
        self.assertEqual(issue(APPOINTMENT, "E-1", 2091), "TBO/AL/91/0001")
        self.assertEqual(issue(EXPERIENCE, "E-3", 2092), "TBO/EL/92/0001")
        # kept in a later year, but not by a new record with a deleted one's ID
        self.assertEqual(issue(EXPERIENCE, "E-1", 2092), "TBO/EL/91/0001")
        self.assertEqual(
            issue(EXPERIENCE, "E-1", 2092, created="2092-01-01"), "TBO/EL/92/0002"
        )

    def test_a_record_page_acts_fetches_and_attaches_through_tbo_smart(self):
        self.crm.lead_answers["act_on_hr_doc"] = {"doctype": "Attendance", "doc": {}}
        run_as_user(
            HR,
            lambda: hr_actions.act_on_hr_doc(
                "Attendance", "ATT-1", "workflow", workflow_action="Approve"
            ),
        )
        name, post, params = self.crm.lead_calls[-1]
        self.assertEqual((name, post), ("act_on_hr_doc", True))
        self.assertEqual(
            (params["action"], params["workflow_action"]), ("workflow", "Approve")
        )
        self.crm.lead_answers["run_hr_doc_method"] = {"doc": {}, "message": "Done"}
        ran = run_as_user(
            HR,
            lambda: hr_actions.run_hr_doc_method(
                "Payroll Entry", "PE-1", "fill_employee_details"
            ),
        )
        name, post, params = self.crm.lead_calls[-1]
        self.assertEqual((name, post), ("run_hr_doc_method", True))
        self.assertEqual(params["doc_method"], "fill_employee_details")
        self.assertEqual(ran["erp_url"], self.crm.base)
        self.crm.lead_answers["get_hr_link_values"] = {"employee_name": "Wafa"}
        values = run_as_user(
            HR,
            lambda: hr_actions.get_hr_link_values(
                "Employee", "HR-EMP-1", ["employee_name"]
            ),
        )
        self.assertEqual(values, {"employee_name": "Wafa"})
        self.assertEqual(
            frappe.parse_json(self.crm.lead_calls[-1][2]["fields"]), ["employee_name"]
        )
        self.crm.lead_answers["attach_hr_file"] = {"file_url": "/private/files/cv.pdf"}
        run_as_user(
            HR,
            lambda: hr_actions.attach_hr_file(
                "Employee", "cv.pdf", "JVBERg==", "HR-EMP-1"
            ),
        )
        name, post, params = self.crm.lead_calls[-1]
        self.assertEqual((name, post), ("attach_hr_file", True))
        self.assertEqual((params["name"], params["filename"]), ("HR-EMP-1", "cv.pdf"))

    def test_deleting_an_applicant_deletes_its_plan_and_the_hubs_own_records(self):
        plan = {"title": "Asha", "groups": [], "blocked": None, "key": "k1"}
        self.crm.lead_answers["get_hr_delete_plan"] = plan

        def read():
            return hr_actions.get_hr_delete_plan("Job Applicant", "APP-1")

        self.assertEqual(run_as_user(HR, read), plan)
        with self.assertRaises(frappe.PermissionError):
            run_as_user(OUTSIDER, read)

        for doctype, field in (
            ("HD Job Offer Letter", "job_offer"),
            ("HD Interview Email", "interview"),
        ):
            for name in ("GONE-1", "KEPT-1"):
                frappe.get_doc({"doctype": doctype, field: name}).insert(
                    ignore_permissions=True
                )

        def left():
            return [
                frappe.db.exists(doctype, name)
                for doctype in ("HD Job Offer Letter", "HD Interview Email")
                for name in ("GONE-1", "KEPT-1")
            ]

        def delete():
            return hr_actions.act_on_hr_doc(
                "Job Applicant", "APP-1", "delete", plan_key="k1"
            )

        self.crm.lead_answers["act_on_hr_doc"] = CRMError("linked", 417, "linked")
        self.assertRaises(LeadsError, lambda: run_as_user(HR, delete))
        self.assertEqual(left(), ["GONE-1", "KEPT-1"] * 2)

        self.crm.lead_answers["act_on_hr_doc"] = {
            "deleted": True,
            "records": {"Job Offer": ["GONE-1"], "Interview": ["GONE-1"]},
        }
        self.assertTrue(run_as_user(HR, delete)["deleted"])
        self.assertEqual(self.crm.lead_calls[-1][2]["plan_key"], "k1")
        self.assertEqual(left(), [None, "KEPT-1"] * 2)

    def test_an_older_tbo_smart_has_no_delete_plan(self):
        self.crm.lead_answers["get_hr_delete_plan"] = CRMError(
            "no", 417, "AttributeError: module has no attribute 'get_hr_delete_plan'"
        )
        plan = run_as_user(
            HR, lambda: hr_actions.get_hr_delete_plan("Job Opening", "JOB-1")
        )
        self.assertIsNone(plan)

    def test_a_decision_forgets_the_parts_read(self):
        self.crm.hr_rows = make_hrms_rows(self.today)
        self.part("leave_requests")
        reads = len(self.crm.hr_reads)
        self.crm.lead_answers["act_on_hr_record"] = {"name": "LA-WAITING"}
        run_as_user(
            HR,
            lambda: hr_actions.act_on_hr_record(
                "Leave Application", "LA-WAITING", "reject", reason="Clash"
            ),
        )
        self.assertEqual(self.crm.lead_calls[-1][2]["reason"], "Clash")
        self.part("leave_requests")
        self.assertGreater(len(self.crm.hr_reads), reads)

    def test_a_stage_list_comes_from_tbo_smart_with_the_erp_address(self):
        self.crm.lead_answers["get_hr_list"] = {"doctype": "Job Opening", "rows": []}
        listed = run_as_user(HR, lambda: hr_actions.get_hr_list("Job Opening"))
        self.assertEqual(listed["erp_url"], self.crm.base)
        self.assertEqual(self.crm.lead_calls[-1][2]["doctype"], "Job Opening")
        self.assertIn("tbo_smart.api.hub_hr.get_hr_list", self.crm.lead_paths)

    def test_an_older_tbo_smart_says_so_for_hr_not_leads(self):
        self.crm.lead_answers["get_hr_list"] = CRMError(
            "no", 417, "AttributeError: module has no attribute 'get_hr_list'"
        )
        with self.assertRaises(LeadsNotDeployedError) as raised:
            run_as_user(HR, lambda: hr_actions.get_hr_list("Job Opening"))
        self.assertIn("for the HR pages", str(raised.exception))
        self.assertNotIn("Leads", str(raised.exception))

    def test_hr_without_an_erp_account_is_told_the_role_to_ask_for(self):
        def refused(**_kwargs):
            raise CRMPermissionError("no", 403, f"{HR} is not an enabled user here.")

        self.crm.lead_answers["get_hr_list"] = refused
        with self.assertRaisesRegex(LeadsError, "HR User role"):
            run_as_user(HR, lambda: hr_actions.get_hr_list("Job Opening"))

        # nor is a missing record a lead
        self.crm.lead_answers["get_hr_doc"] = CRMError("no", 404, "not found")
        with self.assertRaisesRegex(LeadsError, "That record"):
            run_as_user(HR, lambda: hr_actions.get_hr_doc("Job Offer", "HR-OFF-0"))

    def test_lists_filter_and_forms_map_through_tbo_smart(self):
        self.crm.lead_answers["get_hr_list"] = {"doctype": "Employee", "rows": []}
        run_as_user(
            HR,
            lambda: hr_actions.get_hr_list(
                "Employee", filters='{"status": "Active"}', search="Wafa"
            ),
        )
        params = self.crm.lead_calls[-1][2]
        self.assertEqual(frappe.parse_json(params["filters"]), {"status": "Active"})
        self.assertEqual(params["search"], "Wafa")
        self.crm.lead_answers["search_hr_link"] = []
        run_as_user(
            HR,
            lambda: hr_actions.search_hr_link(
                "Job Offer", "", filters={"job_applicant": "APP-1", "docstatus": 1}
            ),
        )
        self.assertEqual(
            frappe.parse_json(self.crm.lead_calls[-1][2]["filters"]),
            {"job_applicant": "APP-1", "docstatus": 1},
        )
        self.crm.lead_answers["get_hr_doc"] = {"doctype": "Employee", "doc": {}}
        run_as_user(
            HR,
            lambda: hr_actions.get_hr_doc(
                "Employee",
                from_doctype="Employee Onboarding",
                from_name="HR-EMP-ONB-1",
            ),
        )
        params = self.crm.lead_calls[-1][2]
        self.assertEqual(
            (params["from_doctype"], params["from_name"]),
            ("Employee Onboarding", "HR-EMP-ONB-1"),
        )

    def test_hr_work_is_only_for_hr(self):
        with self.assertRaises(frappe.PermissionError):
            run_as_user(OUTSIDER, lambda: hr_actions.get_hr_doc("Goal"))
        with self.assertRaises(frappe.PermissionError):
            run_as_user(OUTSIDER, lambda: hr_actions.get_m365_account("HR-EMP-1"))
        self.assertFalse(self.crm.lead_calls)

    # --- an employee's Microsoft 365 account (helpdesk.api.hr_actions) ----------------

    def test_a_microsoft_365_account_goes_to_tbo_smart_as_the_person(self):
        account = {"user_id": None, "suggestion": "wafa", "can_create": True}
        self.crm.lead_answers["get_m365_account"] = account
        self.assertEqual(
            run_as_user(HR, lambda: hr_actions.get_m365_account("HR-EMP-1")), account
        )
        self.assertEqual(
            self.crm.lead_paths[-1], "tbo_smart.api.microsoft365.get_m365_account"
        )
        made = {"upn": "wafa@teambackoffice.com", "temporary_password": "Pass-1"}
        self.crm.lead_answers["create_m365_account"] = made
        self.assertEqual(
            run_as_user(HR, lambda: hr_actions.create_m365_account("HR-EMP-1", "wafa")),
            made,
        )
        name, post, params = self.crm.lead_calls[-1]
        self.assertEqual((name, post), ("create_m365_account", True))
        self.assertEqual(
            (params["employee"], params["username"], params["acting_user"]),
            ("HR-EMP-1", "wafa", HR),
        )
        # the hub's own APIs carry the company; this one takes no such argument
        self.assertNotIn("erp_company", params)
        self.crm.lead_answers["refresh_m365_status"] = "Active"
        self.assertEqual(
            run_as_user(HR, lambda: hr_actions.refresh_m365_status("HR-EMP-1")),
            "Active",
        )
        self.assertEqual(self.crm.lead_calls[-1][:2], ("refresh_m365_status", True))

    def test_no_microsoft_365_card_without_the_feature_or_the_role(self):
        self.crm.lead_answers["get_m365_account"] = CRMError(
            "no", 417, "AttributeError: module has no attribute 'microsoft365'"
        )
        self.assertIsNone(
            run_as_user(HR, lambda: hr_actions.get_m365_account("HR-EMP-1"))
        )
        self.crm.lead_answers["get_m365_account"] = CRMPermissionError("refused", 403)
        self.assertIsNone(
            run_as_user(HR, lambda: hr_actions.get_m365_account("HR-EMP-1"))
        )

    def test_a_refused_microsoft_365_account_says_why(self):
        self.crm.lead_answers["create_m365_account"] = CRMPermissionError(
            "refused", 403
        )
        with self.assertRaises(frappe.ValidationError) as raised:
            run_as_user(HR, lambda: hr_actions.create_m365_account("HR-EMP-1", "wafa"))
        self.assertIn("need HR Manager", str(raised.exception))
        self.crm.lead_answers["create_m365_account"] = CRMError(
            "taken",
            417,
            "Microsoft365Error",
            user_message="wafa@teambackoffice.com is taken. Try wafa.o.",
        )
        with self.assertRaises(frappe.ValidationError) as raised:
            run_as_user(HR, lambda: hr_actions.create_m365_account("HR-EMP-1", "wafa"))
        self.assertIn("Try wafa.o", str(raised.exception))
        self.crm.lead_answers["create_m365_account"] = CRMError(
            "no", 417, "AttributeError: module has no attribute 'microsoft365'"
        )
        with self.assertRaises(LeadsNotDeployedError) as raised:
            run_as_user(HR, lambda: hr_actions.create_m365_account("HR-EMP-1", "wafa"))
        self.assertIn("for the HR pages", str(raised.exception))

    # --- the employee journey's steps (helpdesk.api.hr_steps) ------------------------

    def journey(self, name):
        self.crm.hr_rows = {
            **make_hrms_rows(self.today),
            **make_hrms_journey_rows(self.today),
        }
        return self.part(name)

    def test_onboarding(self):
        data = self.journey("onboarding")
        self.assertEqual(
            data["counts"],
            {"joining": 1, "in_progress": 1, "tasks_overdue": 1, "probation_ending": 1},
        )
        self.assertEqual(data["rows"]["onboarding"][0]["tasks_overdue"], 1)
        self.assertEqual(data["chart"][-1]["value"], 1)
        self.assertEqual(len(data["chart"]), 12)

    def test_employees_without_birth_dates(self):
        data = self.journey("employees")
        self.assertEqual(
            data["counts"],
            {"active": 2, "anniversaries": 1},
        )
        self.assertEqual(
            {r["label"]: r["value"] for r in data["chart"]}, {"Delivery": 1, "Sales": 1}
        )
        self.assertEqual(data["anniversaries"]["rows"][0]["years"], 3)
        for row in data["rows"]["employees"]:
            self.assertNotIn("date_of_birth", row)

    def test_attendance_today(self):
        counts = self.journey("attendance")["counts"]
        self.assertEqual(
            counts,
            {"present": 1, "absent": 1, "late": 1, "marked": 2, "shift_requests": 1},
        )

    def test_engagement_keeps_birth_years_and_grievance_subjects_back(self):
        data = self.journey("engagement")
        counts = data["counts"]
        self.assertEqual(
            (
                counts["birthdays"],
                counts["grievances_open"],
                counts["grievances_resolved"],
            ),
            (1, 1, 1),
        )
        birthday = data["rows"]["birthdays"][0]
        self.assertEqual(birthday["in_days"], 3)
        self.assertEqual(getdate(birthday["date"]).year, add_days(self.today, 3).year)
        grievance = data["rows"]["grievances"][0]
        self.assertNotIn("subject", grievance)
        self.assertNotIn("A private matter", frappe.as_json(data))

    def test_expenses_and_advances(self):
        data = self.journey("expenses")
        self.assertEqual(
            data["counts"],
            {
                "claims_pending": 1,
                "advances_outstanding": 1,
                "travel_pending": None,
                "loans": 1,
            },
        )
        self.assertEqual(
            {r["label"]: r["value"] for r in data["chart"]},
            {"Draft": 1, "Approved": 1, "Rejected": 1},
        )
        self.assertEqual([r["name"] for r in data["rows"]["loans"]], ["LOAN-1"])
        self.assertEqual(data["rows"]["travel"], [])

    def test_separation_and_attrition(self):
        data = self.journey("separation")
        # Anu and Cy were there a year ago, Anu and Bala are now: one leaver in two
        self.assertEqual(
            data["counts"],
            {
                "exits": 1,
                "in_progress": 1,
                "settlements_due": 1,
                "attrition_pct": 50.0,
            },
        )
        self.assertEqual(data["rows"]["exits"][0]["employee_name"], "Cy")
        self.assertEqual([r["name"] for r in data["rows"]["settlements"]], ["FNF-CY"])

    def test_goals_feedback_and_self_appraisals(self):
        rows = {**make_hrms_rows(self.today), **make_hrms_journey_rows(self.today)}
        rows["Appraisal"].append(
            {
                "name": "APR-DRAFT",
                "employee": "cy",
                "appraisal_cycle": "CYCLE-NOW",
                "status": "Draft",
                "docstatus": 0,
            }
        )
        self.crm.hr_rows = rows
        data = self.part("appraisals")
        self.assertEqual(
            (
                data["in_progress"],
                data["self_due"],
                data["goals_off_track"],
                data["feedback_open"],
            ),
            (1, 1, 1, 1),
        )

    def test_payroll_history_and_additional_salary(self):
        self.erp(salaries=True)
        data = self.journey("payroll")
        self.assertEqual([p["net"] for p in data["history"]], [81000, 83000])
        self.assertEqual(data["additional"], 1)

    def test_a_step_without_its_doctypes_reads_dashes(self):
        data = self.part("separation")
        self.assertEqual(set(data["counts"].values()), {None})
        self.assertEqual(data["erp_url"], self.crm.base)

    def test_roles_are_created(self):
        hr_dashboard.ensure_roles()
        for role in hr_dashboard.HR_ROLES:
            self.assertTrue(frappe.db.exists("Role", role))
