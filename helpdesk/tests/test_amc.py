from unittest.mock import patch

import frappe
from bs4 import BeautifulSoup
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, nowdate

from helpdesk.amc import (
    AGREEMENT_TEMPLATE,
    AMC_EXPIRED,
    DEFAULT_SUBJECT,
    STANDARD_AGREEMENT,
    UNDER_AMC,
    agreement_text,
    ensure_amc_defaults,
    fill_placeholders,
    reminder_days,
    reminder_values,
    send_amc_expiry_reminders,
)
from helpdesk.api import support_contracts as api
from helpdesk.support_contracts import send_support_hours_alerts
from helpdesk.test_utils import (
    create_customer,
    get_reminder_messages,
    hold_commits,
    make_amc_agreement_template,
    make_customer_project,
    make_support_contract,
    make_tasky_user,
    put_project_in_company,
    run_as_user,
)
from helpdesk.utils import brand_name

MANAGER = ("manager@amc.example", "Meera Nair")
HEAD = ("head@amc.example", "Rahul Das")
ACCOUNT_MANAGER = ("accounts@amc.example", "Joseph Mathew")
AGENT = ("agent@amc.example", "Anil Kumar")
CUSTOMER = "Hobe Packs Test"
OTHER_CUSTOMER = "Other Packs Test"
SETTINGS = "HD Work Settings"


class AmcTestCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        frappe.set_user("Administrator")
        self.today = getdate(nowdate())
        make_tasky_user(*MANAGER, roles=("Agent Manager",))
        make_tasky_user(*HEAD)
        make_tasky_user(*ACCOUNT_MANAGER)
        make_tasky_user(*AGENT)
        create_customer(CUSTOMER)
        create_customer(OTHER_CUSTOMER)
        self.project = make_customer_project(
            CUSTOMER, f"{CUSTOMER} ERPNext", members=[(HEAD[0], "Developer")]
        )
        frappe.db.set_value("Project", self.project, "project_lead", HEAD[0])
        # the standard text, as after a migrate
        ensure_amc_defaults()
        for field, value in {
            "amc_expiry_reminders": 1,
            "amc_reminder_days": "7, 1",
            "amc_reminder_account_manager": 1,
            "amc_reminder_cc": "",
            "amc_reminder_subject": DEFAULT_SUBJECT,
            "amc_reminder_body": "<p>{{ contract_name }} ends {{ end_date }}.</p>",
        }.items():
            frappe.db.set_single_value(SETTINGS, field, value)

    def amc(self, start, end, **kwargs):
        return make_support_contract(
            CUSTOMER, start, end, project=self.project, **kwargs
        )

    def amc_status(self) -> str | None:
        return frappe.db.get_value("Project", self.project, "amc_status")


class TestProjectAmcStatus(AmcTestCase):
    def test_a_running_contract_puts_the_project_under_amc(self):
        self.amc(add_days(self.today, -30), add_days(self.today, 300))
        self.assertEqual(self.amc_status(), UNDER_AMC)

    def test_the_daily_job_marks_the_project_expired(self):
        contract = self.amc(add_days(self.today, -365), add_days(self.today, -1))
        frappe.db.set_value("Project", self.project, "amc_status", UNDER_AMC)

        send_support_hours_alerts()

        self.assertEqual(
            frappe.db.get_value("HD Support Contract", contract.name, "status"),
            "Expired",
        )
        self.assertEqual(self.amc_status(), AMC_EXPIRED)

    def test_a_running_renewal_keeps_the_project_under_amc(self):
        self.amc(add_days(self.today, -365), add_days(self.today, -1))
        self.amc(self.today, add_days(self.today, 364), contract_name="Renewal")

        send_support_hours_alerts()

        self.assertEqual(self.amc_status(), UNDER_AMC)

    def test_cancelled_contracts_leave_the_status_set_by_hand(self):
        frappe.db.set_value("Project", self.project, "amc_status", UNDER_AMC)
        self.amc(
            add_days(self.today, -365), add_days(self.today, -1), status="Cancelled"
        )
        self.assertEqual(self.amc_status(), UNDER_AMC)

    def test_support_blocks_do_not_change_the_amc_status(self):
        self.amc(
            add_days(self.today, -365),
            add_days(self.today, -1),
            contract_type="Support block",
        )
        self.assertFalse(self.amc_status())

    def test_moving_a_contract_updates_both_projects(self):
        contract = self.amc(add_days(self.today, -30), add_days(self.today, 300))
        other = make_customer_project(CUSTOMER, f"{CUSTOMER} Website")
        frappe.db.set_value("Project", self.project, "amc_status", None)
        self.amc(add_days(self.today, -400), add_days(self.today, -31))

        contract.reload()
        contract.project = other
        contract.save(ignore_permissions=True)

        self.assertEqual(frappe.db.get_value("Project", other, "amc_status"), UNDER_AMC)
        self.assertEqual(self.amc_status(), AMC_EXPIRED)

    def test_the_project_must_be_the_customers(self):
        other = make_customer_project(OTHER_CUSTOMER, f"{OTHER_CUSTOMER} Rollout")
        with self.assertRaises(frappe.ValidationError):
            make_support_contract(
                CUSTOMER, self.today, add_days(self.today, 30), project=other
            )

    def test_amc_status_is_edited_with_the_project(self):
        from helpdesk.tasky.api import update_project

        details = {"customer": CUSTOMER, "project_lead": HEAD[0]}
        update_project(
            self.project, f"{CUSTOMER} ERPNext", amc_status=UNDER_AMC, **details
        )
        self.assertEqual(self.amc_status(), UNDER_AMC)
        # left out: kept
        update_project(self.project, f"{CUSTOMER} ERPNext", **details)
        self.assertEqual(self.amc_status(), UNDER_AMC)


class TestAmcExpiryReminders(AmcTestCase):
    def remind(self) -> list[dict]:
        with patch("helpdesk.amc.frappe.sendmail") as sendmail:
            send_amc_expiry_reminders()
        return [call.kwargs for call in sendmail.call_args_list]

    def test_reminder_days(self):
        self.assertEqual(reminder_days("7, 1"), [7, 1])
        self.assertEqual(reminder_days("1 7;7"), [7, 1])
        self.assertEqual(reminder_days(""), [])
        with self.assertRaises(frappe.ValidationError):
            reminder_days("a week")

    def test_a_week_and_a_day_before_once_each(self):
        contract = self.amc(add_days(self.today, -358), add_days(self.today, 7))

        week = self.remind()
        self.assertEqual(len(week), 1)
        self.assertEqual(
            sorted(week[0]["recipients"]), sorted([HEAD[0]])
        )  # no account manager on the contract
        self.assertIn("in 7 days", week[0]["subject"])
        self.assertEqual(self.remind(), [])  # not again the same week

        frappe.db.set_value(
            "HD Support Contract", contract.name, "end_date", add_days(self.today, 1)
        )
        day = self.remind()
        self.assertEqual(len(day), 1)
        self.assertIn("tomorrow", day[0]["subject"])
        self.assertEqual(self.remind(), [])
        self.assertTrue(get_reminder_messages(HEAD[0], contract.name))

    def test_both_due_make_one_mail(self):
        contract = self.amc(add_days(self.today, -364), self.today)
        self.assertEqual(len(self.remind()), 1)
        self.assertEqual(
            frappe.db.get_value(
                "HD Support Contract", contract.name, "expiry_reminders_sent"
            ),
            "7,1",
        )

    def test_account_manager_and_copies(self):
        frappe.db.set_single_value(SETTINGS, "amc_reminder_cc", "renewals@amc.example")
        self.amc(
            add_days(self.today, -358),
            add_days(self.today, 7),
            account_manager=ACCOUNT_MANAGER[0],
        )
        [mail] = self.remind()
        self.assertEqual(
            sorted(mail["recipients"]), sorted([HEAD[0], ACCOUNT_MANAGER[0]])
        )
        self.assertEqual(mail["cc"], ["renewals@amc.example"])

    def test_a_new_end_date_is_reminded_again(self):
        contract = self.amc(add_days(self.today, -358), add_days(self.today, 7))
        self.remind()

        contract.reload()
        contract.end_date = add_days(self.today, 5)
        contract.save(ignore_permissions=True)

        self.assertEqual(len(self.remind()), 1)

    def test_switched_off(self):
        frappe.db.set_single_value(SETTINGS, "amc_expiry_reminders", 0)
        self.amc(add_days(self.today, -358), add_days(self.today, 7))
        self.assertEqual(self.remind(), [])

    def test_far_from_the_end_no_reminder(self):
        self.amc(add_days(self.today, -30), add_days(self.today, 30))
        self.assertEqual(self.remind(), [])

    def test_placeholders_are_filled_and_escaped(self):
        values = {"customer_name": "<b>Hobe</b>", "end_date": "31 Oct 2027"}
        self.assertEqual(
            fill_placeholders(
                "{{ customer_name }} ends {{end_date}} {{ unknown }}", values, html=True
            ),
            "&lt;b&gt;Hobe&lt;/b&gt; ends 31 Oct 2027 {{ unknown }}",
        )
        self.assertEqual(
            fill_placeholders("{{ customer_name }}", values, html=False), "<b>Hobe</b>"
        )


class TestAmcAgreement(AmcTestCase):
    def test_agreement_values(self):
        contract = self.amc(
            "2026-11-01",
            "2027-10-31",
            contract_value=16500,
            tax_rate=18,
            currency="INR",
        )
        values = contract.agreement_values()
        self.assertEqual(values["months"], 12)
        self.assertEqual(values["customer_name"], CUSTOMER)
        self.assertEqual(values["project_name"], f"{CUSTOMER} ERPNext")
        self.assertEqual(values["tax_rate"], "18")
        self.assertIn("2,970", values["tax"])
        self.assertIn("19,470", values["total"])

        # the standard text, every placeholder filled
        html = contract.render_agreement(contract.agreement_context())
        self.assertIn("Annual Maintenance Contract", html)
        self.assertIn(CUSTOMER, html)
        self.assertIn("19,470", html)
        self.assertIn("12 months", html)
        self.assertNotIn("{{", html)

    def test_it_is_from_the_projects_company(self):
        contract = self.amc("2026-11-01", "2027-10-31")
        self.assertEqual(contract.agreement_values()["company_name"], brand_name())
        put_project_in_company(self.project, "TBO India LLP")
        context = contract.agreement_context()
        self.assertEqual(context["brand"]["name"], "TBO India LLP")
        self.assertIn("TBO India LLP", context["body"])
        values = reminder_values(contract, 7, None)
        self.assertEqual(values["company_name"], "TBO India LLP")

    def test_the_letter_heads_footer_is_on_every_page(self):
        contract = self.amc("2026-11-01", "2027-10-31")
        brand = {
            "name": "TBO",
            "logo": None,
            "letter_head": "<img src='head.png'>",
            "letter_head_footer": "<p>Calicut, Kerala</p>",
        }
        module = "helpdesk.helpdesk.doctype.hd_support_contract.hd_support_contract"
        with patch(f"{module}.report_brand", return_value=brand):
            html = contract.render_agreement(contract.agreement_context())
        # Frappe's get_pdf repeats #footer-html on every page
        footer = BeautifulSoup(html, "html.parser").find(id="footer-html")
        self.assertEqual(footer.get_text(strip=True), "Calicut, Kerala")

        with patch(
            f"{module}.report_brand", return_value={**brand, "letter_head_footer": None}
        ):
            html = contract.render_agreement(contract.agreement_context())
        self.assertNotIn("footer-html", html)

    def test_without_a_value_the_charges_are_the_quotations(self):
        values = self.amc("2026-11-01", "2027-10-31").agreement_values()
        self.assertEqual(values["contract_value"], "As per the agreed quotation")
        self.assertEqual(values["total"], "-")

    def test_contract_months(self):
        from helpdesk.helpdesk.doctype.hd_support_contract.hd_support_contract import (
            HDSupportContract,
        )

        months = HDSupportContract.contract_months
        self.assertEqual(months("2026-11-01", "2027-10-31"), 12)
        # a year that doesn't start on the 1st is still 12 months
        self.assertEqual(months("2025-12-28", "2026-12-27"), 12)
        self.assertEqual(months("2026-01-15", "2026-07-14"), 6)
        self.assertEqual(months("2026-01-01", "2026-01-20"), 1)

    def test_generated_agreement_is_on_the_project(self):
        contract = self.amc("2026-11-01", "2027-10-31")
        with patch("shutil.which", return_value=None):
            result = run_as_user(
                MANAGER[0], lambda: api.generate_amc_agreement(contract.name)
            )
        file = frappe.get_doc("File", {"file_url": result["file_url"]})
        self.assertEqual(
            (file.attached_to_doctype, file.attached_to_name),
            ("Project", self.project),
        )
        self.assertTrue(file.is_private)

    def test_only_managers_generate(self):
        contract = self.amc("2026-11-01", "2027-10-31")
        with self.assertRaises(frappe.PermissionError):
            run_as_user(AGENT[0], lambda: api.generate_amc_agreement(contract.name))

    def test_project_card(self):
        contract = self.amc(add_days(self.today, -30), add_days(self.today, 10))
        result = run_as_user(MANAGER[0], lambda: api.get_project_amc(self.project))
        self.assertEqual(result["amc_status"], UNDER_AMC)
        self.assertTrue(result["can_manage"])
        self.assertEqual(
            [(c["name"], c["days_left"]) for c in result["contracts"]],
            [(contract.name, 10)],
        )


class TestAmcAgreementTexts(AmcTestCase):
    def test_the_standard_text_is_the_first_default(self):
        self.assertTrue(
            frappe.db.get_value(AGREEMENT_TEMPLATE, STANDARD_AGREEMENT, "is_default")
        )
        self.assertIn("Annual Maintenance Contract", agreement_text(None))

    def test_a_contract_uses_the_text_it_names(self):
        make_amc_agreement_template(
            "Website AMC",
            "<p>Website care for {{ customer_name }}: {{ contract_name }}</p>",
        )
        contract = self.amc(
            "2026-11-01",
            "2027-10-31",
            contract_name="Care <b>plan</b>",
            agreement_template="Website AMC",
        )
        html = contract.render_agreement(contract.agreement_context())
        self.assertIn(f"Website care for {CUSTOMER}", html)
        # a value never becomes markup
        self.assertIn("Care &lt;b&gt;plan&lt;/b&gt;", html)
        self.assertNotIn("Scope of services", html)

    def test_unknown_placeholders_are_refused(self):
        with self.assertRaises(frappe.ValidationError):
            make_amc_agreement_template("Typo AMC", "<p>Dear {{ custmer_name }}</p>")

    def test_scripts_are_removed_from_the_text(self):
        template = make_amc_agreement_template(
            "Scripted AMC", "<p>Terms</p><script>alert(1)</script>"
        )
        self.assertNotIn("<script", template.body)

    def test_one_default_at_a_time(self):
        make_amc_agreement_template("New default AMC", "<p>Terms</p>", is_default=1)
        self.assertEqual(
            frappe.get_all(AGREEMENT_TEMPLATE, {"is_default": 1}, pluck="name"),
            ["New default AMC"],
        )
        self.assertIn("<p>Terms</p>", agreement_text(None))

    def test_the_default_text_is_not_deleted(self):
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc(AGREEMENT_TEMPLATE, STANDARD_AGREEMENT)

    def test_deleting_a_text_moves_its_contracts_to_the_default(self):
        make_amc_agreement_template("Old AMC", "<p>Old terms</p>")
        contract = self.amc("2026-11-01", "2027-10-31", agreement_template="Old AMC")
        frappe.delete_doc(AGREEMENT_TEMPLATE, "Old AMC")
        contract.reload()
        self.assertFalse(contract.agreement_template)
        self.assertIn(
            "Annual Maintenance Contract",
            contract.render_agreement(contract.agreement_context()),
        )
