from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_months, getdate, nowdate

from helpdesk import divisions
from helpdesk.api import sales_targets as api
from helpdesk.integrations.crm.leads import LeadsUnavailableError
from helpdesk.patches.v16_0_3 import won_value_targets_count_invoiced
from helpdesk.sales_targets import can_assign_targets, has_own_targets, measured
from helpdesk.test_utils import (
    FakeCRM,
    disable_leads,
    enable_leads,
    give_company_role,
    hold_commits,
    make_division,
    make_presales_executive,
    make_sales_head,
    make_sales_target,
    make_tasky_user,
)

HEAD = "head@targets.example"
PERSON = "presales@targets.example"
OTHER = "other.presales@targets.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
THIS_MONTH = getdate(nowdate()).strftime("%Y-%m")
NEXT_MONTH = add_months(getdate(nowdate()), 1).strftime("%Y-%m")

CRITERIA = [
    {
        "criterion": "Target Amount",
        "value_type": "Amount",
        "target": 500000,
        "measure": "invoiced",
    },
    {
        "criterion": "Quality Target",
        "value_type": "Percent",
        "target": 20,
        "measure": "meeting_rate",
    },
    {
        "criterion": "Client Meeting",
        "value_type": "Number",
        "target": 10,
        "measure": "meetings",
    },
    {
        "criterion": "Sales KPI",
        "value_type": "Text",
        "target": "3 case studies published",
    },
]
TOTALS = {
    "won_value": 120000,
    "meetings": 7,
    "contacted": 40,
    "quotations_sent": 3,
    "won": 2,
    "lost": 2,
    "new": 15,
    "positive": 4,
    "follow_up_required": 9,
}


class TestSalesTargetProgress(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        make_sales_head(HEAD, "Hana Head")
        make_presales_executive(PERSON, "Priya Presales")
        make_presales_executive(OTHER, "Omar Presales")
        enable_leads()
        self.crm = FakeCRM()
        self.crm.lead_answers["get_overview"] = {"totals": TOTALS}
        self.crm.lead_answers["get_proposal_money"] = {"totals": {"advances": 50000}}
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        frappe.set_user(HEAD)
        make_sales_target(PERSON, THIS_MONTH, CRITERIA)

    def test_each_measure_reads_its_figure_and_rates_carry_what_they_divide(self):
        money = {"advances": 50000}
        self.assertEqual(measured("collected", TOTALS, money)["achieved"], 50000)
        self.assertEqual(
            measured("invoiced", TOTALS, {**money, "invoiced": 80000})["achieved"],
            80000,
        )
        # an ERP site older than the figure: nothing counted, not 0
        self.assertIsNone(measured("invoiced", TOTALS, money)["achieved"])
        self.assertEqual(measured("proposals", TOTALS, money)["achieved"], 3)
        self.assertEqual(measured("new_leads", TOTALS, money)["achieved"], 15)
        self.assertEqual(measured("positive", TOTALS, money)["achieved"], 4)
        self.assertEqual(measured("follow_up_required", TOTALS, money)["achieved"], 9)
        # an ERP site older than the figure: nothing counted, not 0
        self.assertIsNone(measured("positive", {"new": 15}, money)["achieved"])
        self.assertEqual(
            measured("meeting_rate", TOTALS, money),
            {"achieved": 17.5, "parts": {"meetings": 7, "contacted": 40}},
        )
        self.assertEqual(measured("win_rate", TOTALS, money)["achieved"], 50.0)
        # nothing to divide by: no rate rather than 0%
        self.assertIsNone(measured("meeting_rate", {}, money)["achieved"])

    def test_the_person_reads_their_month_counted_from_their_own_leads(self):
        frappe.set_user(PERSON)
        progress = api.get_progress(THIS_MONTH, fresh=1)
        self.assertEqual(progress["state"], "counted")
        self.assertEqual(progress["criteria"]["Client Meeting"]["achieved"], 7)
        self.assertEqual(progress["criteria"]["Quality Target"]["achieved"], 17.5)
        self.assertNotIn("Sales KPI", progress["criteria"])
        (method, _post, params), (money_method, _p, _a) = self.crm.lead_calls
        self.assertEqual((method, money_method), ("get_overview", "get_proposal_money"))
        self.assertEqual(
            (params["acting_user"], params["owner"], params["period"]),
            (PERSON, PERSON, "custom"),
        )
        self.assertEqual(params["from_date"], f"{THIS_MONTH}-01")
        self.assertEqual(params["to_date"], nowdate())

    def test_money_collected_is_read_only_when_a_target_counts_it(self):
        criteria = [{**CRITERIA[0], "measure": "collected"}]
        make_sales_target(PERSON, THIS_MONTH, criteria)
        progress = api.get_progress(THIS_MONTH, employee=PERSON, fresh=1)
        self.assertEqual(progress["criteria"]["Target Amount"]["achieved"], 50000)
        self.assertIn("get_proposal_money", [m for m, _p, _a in self.crm.lead_calls])

    def test_invoiced_value_is_read_from_the_proposal_money(self):
        self.crm.lead_answers["get_proposal_money"] = {
            "totals": {"advances": 50000, "invoiced": 90000}
        }
        criteria = [{**CRITERIA[0], "measure": "invoiced"}]
        make_sales_target(PERSON, THIS_MONTH, criteria)
        progress = api.get_progress(THIS_MONTH, employee=PERSON, fresh=1)
        self.assertEqual(progress["criteria"]["Target Amount"]["achieved"], 90000)
        self.assertIn("get_proposal_money", [m for m, _p, _a in self.crm.lead_calls])

    def test_older_won_value_targets_move_to_invoiced(self):
        make_sales_target(
            OTHER,
            THIS_MONTH,
            [CRITERIA[0], {**CRITERIA[0], "criterion": "Won amount"}],
        )

        def measures(user):
            rows = frappe.get_all(
                "HD Sales Target Criterion",
                {"parent": f"{user}::{THIS_MONTH}", "value_type": "Amount"},
                ["criterion", "measure"],
            )
            return {r.criterion: r.measure or "" for r in rows}

        for user, criterion in ((PERSON, "Target Amount"), (OTHER, "Won amount")):
            frappe.db.set_value(
                "HD Sales Target Criterion",
                {"parent": f"{user}::{THIS_MONTH}", "criterion": criterion},
                "measure",
                "won_value",
            )
        won_value_targets_count_invoiced.execute()
        self.assertEqual(measures(PERSON), {"Target Amount": "invoiced"})
        # one invoiced target already: the other isn't counted, or they would add up
        self.assertEqual(
            measures(OTHER), {"Target Amount": "invoiced", "Won amount": ""}
        )

    def test_a_month_not_begun_counts_nothing(self):
        make_sales_target(PERSON, NEXT_MONTH, CRITERIA)
        progress = api.get_progress(NEXT_MONTH, employee=PERSON)
        self.assertEqual(progress, {"state": "not_started"})
        self.assertEqual(self.crm.lead_calls, [])

    def test_an_erp_refusal_is_said_on_the_page_not_raised(self):
        self.crm.lead_answers["get_overview"] = LeadsUnavailableError("no sales role")
        progress = api.get_progress(THIS_MONTH, employee=PERSON, fresh=1)
        self.assertEqual(progress["state"], "unavailable")
        self.assertTrue(progress["reason"])

    def test_leads_turned_off_say_so_without_asking_the_erp_site(self):
        disable_leads()
        progress = api.get_progress(THIS_MONTH, employee=PERSON, fresh=1)
        self.assertEqual(progress["state"], "unavailable")
        self.assertIn("Settings", progress["reason"])
        self.assertEqual(self.crm.lead_calls, [])

    def test_a_failed_read_leaves_no_toast_behind(self):
        def refuse(*args, **kwargs):
            # the connection queues its own message (a key that won't decrypt) first
            frappe.msgprint("Failed to decrypt key HD CRM Settings.api_secret")
            raise LeadsUnavailableError("Leads aren't connected yet.")

        frappe.local.message_log = []
        with patch.object(api, "call", side_effect=refuse):
            progress = api.get_progress(THIS_MONTH, employee=PERSON, fresh=1)
        self.assertEqual(progress["state"], "unavailable")
        self.assertEqual(frappe.local.message_log, [])

    def test_only_a_head_reads_someone_elses_progress(self):
        frappe.set_user(OTHER)
        with self.assertRaises(frappe.PermissionError):
            api.get_progress(THIS_MONTH, employee=PERSON)
        frappe.set_user(HEAD)
        team = api.get_team_progress(THIS_MONTH, fresh=1)
        self.assertEqual(list(team), [PERSON])

    def test_a_measure_must_fit_the_value_type(self):
        wrong = [{**CRITERIA[2], "measure": "invoiced"}]
        with self.assertRaises(frappe.ValidationError):
            make_sales_target(PERSON, THIS_MONTH, wrong)


class TestSalesKPI(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        make_sales_head(HEAD, "Hana Head")
        make_presales_executive(PERSON, "Priya Presales")
        frappe.set_user(HEAD)
        make_sales_target(PERSON, THIS_MONTH, CRITERIA)

    def kpi(self, target):
        return next(c for c in target["criteria"] if c["criterion"] == "Sales KPI")

    def test_the_person_marks_it_done_and_the_head_confirms(self):
        frappe.set_user(PERSON)
        kpi = self.kpi(
            api.mark_kpi_done(THIS_MONTH, "Sales KPI", 1, "Published three on the blog")
        )
        self.assertEqual(
            (kpi["kpi_status"], kpi["kpi_note"]),
            ("Done", "Published three on the blog"),
        )
        frappe.set_user(HEAD)
        target = api.confirm_kpi(THIS_MONTH, PERSON, "Sales KPI", 1)
        self.assertEqual(self.kpi(target)["kpi_confirmed_by"], HEAD)
        # ticking off and confirming leave the assigner as it was
        self.assertEqual(target["assigned_by"], HEAD)
        frappe.set_user(PERSON)
        with self.assertRaises(frappe.ValidationError):
            api.mark_kpi_done(THIS_MONTH, "Sales KPI", 0)

    def test_only_a_kpi_marked_done_can_be_confirmed(self):
        with self.assertRaises(frappe.ValidationError):
            api.confirm_kpi(THIS_MONTH, PERSON, "Sales KPI", 1)
        with self.assertRaises(frappe.ValidationError):
            api.confirm_kpi(THIS_MONTH, PERSON, "Client Meeting", 1)

    def test_the_head_removes_a_persons_targets_for_the_month(self):
        result = api.remove_targets(THIS_MONTH, PERSON)
        self.assertEqual(result, {"month": THIS_MONTH, "removed": PERSON})
        self.assertFalse(frappe.db.exists("HD Sales Target", f"{PERSON}::{THIS_MONTH}"))
        # nothing left to remove
        with self.assertRaises(frappe.DoesNotExistError):
            api.remove_targets(THIS_MONTH, PERSON)

    def test_only_a_head_removes_targets(self):
        frappe.set_user(PERSON)
        with self.assertRaises(frappe.PermissionError):
            api.remove_targets(THIS_MONTH, PERSON)
        self.assertTrue(frappe.db.exists("HD Sales Target", f"{PERSON}::{THIS_MONTH}"))

    def test_reassigning_keeps_a_kpi_done_unless_it_was_reworded(self):
        frappe.set_user(PERSON)
        api.mark_kpi_done(THIS_MONTH, "Sales KPI", 1)
        frappe.set_user(HEAD)
        make_sales_target(PERSON, THIS_MONTH, CRITERIA)
        mine = api.targets_for(getdate(f"{THIS_MONTH}-01"), [PERSON])[PERSON]
        self.assertEqual(self.kpi(mine)["kpi_status"], "Done")
        reworded = [*CRITERIA[:3], {**CRITERIA[3], "target": "5 case studies"}]
        make_sales_target(PERSON, THIS_MONTH, reworded)
        mine = api.targets_for(getdate(f"{THIS_MONTH}-01"), [PERSON])[PERSON]
        self.assertEqual(self.kpi(mine)["kpi_status"], "")


INFO = [
    {
        "criterion": "Industry",
        "value_type": "Text",
        "target": "Solar, Hospitality",
        "info_only": 1,
    },
    {
        "criterion": "Location",
        "value_type": "Text",
        "target": "Ernakulam",
        "info_only": 1,
    },
]


class TestInformationOnlyTargets(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        make_sales_head(HEAD, "Hana Head")
        make_presales_executive(PERSON, "Priya Presales")
        frappe.set_user(HEAD)

    def saved(self):
        target = api.targets_for(getdate(f"{THIS_MONTH}-01"), [PERSON])[PERSON]
        return {c["criterion"]: c for c in target["criteria"]}

    def test_new_targets_start_with_industry_and_location_as_information(self):
        defaults = {d["criterion"]: d for d in api.get_team(THIS_MONTH)["defaults"]}
        self.assertEqual(
            list(defaults),
            [
                "Target Amount",
                "Quality Target",
                "Client Meeting",
                "Sales KPI",
                "Proposal Count",
                "Industry",
                "Location",
            ],
        )
        for name in ("Industry", "Location"):
            self.assertEqual(
                (defaults[name]["value_type"], defaults[name]["info_only"]),
                ("Text", 1),
            )
        self.assertEqual(defaults["Sales KPI"]["info_only"], 0)

    def test_information_is_kept_and_is_nothing_to_tick_off(self):
        make_sales_target(PERSON, THIS_MONTH, [*CRITERIA, *INFO])
        saved = self.saved()
        self.assertEqual(saved["Industry"]["target"], "Solar, Hospitality")
        self.assertEqual(saved["Industry"]["info_only"], 1)
        self.assertEqual(saved["Sales KPI"]["info_only"], 0)
        frappe.set_user(PERSON)
        with self.assertRaises(frappe.ValidationError):
            api.mark_kpi_done(THIS_MONTH, "Industry", 1)
        # the KPI beside it is still ticked off as before
        api.mark_kpi_done(THIS_MONTH, "Sales KPI", 1)
        frappe.set_user(HEAD)
        self.assertEqual(self.saved()["Industry"]["kpi_status"], "")

    def test_a_figure_is_never_information_only(self):
        make_sales_target(PERSON, THIS_MONTH, [{**CRITERIA[2], "info_only": 1}])
        self.assertEqual(self.saved()["Client Meeting"]["info_only"], 0)


class TestAskForTargets(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        make_sales_head(HEAD, "Hana Head")
        make_presales_executive(PERSON, "Priya Presales")

    def asks(self, head=HEAD):
        return frappe.qb.get_query(
            "HD Notification",
            fields=["message", "link", "user_from"],
            filters={
                "user_to": head,
                "dedupe_key": f"sales-targets-ask:{PERSON}:{THIS_MONTH}",
            },
        ).run(as_dict=True)

    def test_a_person_without_targets_tells_each_sales_head_once(self):
        frappe.set_user(PERSON)
        self.assertFalse(api.get_my_targets(THIS_MONTH)["asked"])
        api.ask_for_targets(THIS_MONTH)
        api.ask_for_targets(THIS_MONTH)
        frappe.set_user("Administrator")
        asks = self.asks()
        self.assertEqual(len(asks), 1)
        self.assertIn("Priya Presales", asks[0].message)
        self.assertEqual(asks[0].user_from, PERSON)
        self.assertIn("/helpdesk/sales-targets?month=", asks[0].link)
        frappe.set_user(PERSON)
        self.assertTrue(api.get_my_targets(THIS_MONTH)["asked"])

    def test_no_ask_with_targets_already_set(self):
        make_sales_target(PERSON, THIS_MONTH, CRITERIA)
        frappe.set_user(PERSON)
        self.assertFalse(api.get_my_targets(THIS_MONTH)["asked"])
        with self.assertRaises(frappe.ValidationError):
            api.ask_for_targets(THIS_MONTH)

    def test_only_people_given_targets_may_ask(self):
        frappe.set_user(HEAD)
        with self.assertRaises(frappe.PermissionError):
            api.ask_for_targets(THIS_MONTH)


class TestDivisionAdminTargets(FrappeTestCase):
    """A Division Admin sets targets for their division's people only (owner, 2026-11-26)."""

    ADMIN = "admin@ksa-targets.example"
    SELLER = "seller@ksa-targets.example"

    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        enqueue = patch.object(frappe, "enqueue")
        enqueue.start()
        self.addCleanup(enqueue.stop)
        make_sales_head(HEAD, "Hana Head")
        make_presales_executive(PERSON, "Priya Presales")
        make_presales_executive(OTHER, "Omar Presales")
        make_tasky_user(self.ADMIN, "Kamal Admin")
        # a Division Sales User holds no target role on the hub
        make_tasky_user(self.SELLER, "Sara Seller")
        make_division(
            "KSAT",
            "KSA Targets",
            members=[
                (self.ADMIN, divisions.DIVISION_ADMIN),
                (PERSON, divisions.EMPLOYEE),
                (self.SELLER, divisions.DIVISION_SALES_USER),
            ],
            country="Saudi Arabia",
            currency="SAR",
        )
        # in a company, Presales Executive comes from the company role
        give_company_role("KSAT", PERSON, "Presales Executive")

    def test_the_admin_sees_only_their_divisions_people_in_its_currency(self):
        frappe.set_user(self.ADMIN)
        team = api.get_team(THIS_MONTH)
        people = {p["user"]: p["roles"] for p in team["people"]}
        self.assertEqual(
            people,
            {PERSON: ["Presales Executive"], self.SELLER: ["Sales User"]},
        )
        self.assertEqual(team["currency"], "SAR")
        frappe.set_user(HEAD)
        everyone = {p["user"] for p in api.get_team(THIS_MONTH)["people"]}
        self.assertTrue({PERSON, OTHER} <= everyone)
        self.assertNotIn(self.SELLER, everyone, "a Sales Head keeps the hub's people")

    def test_the_admin_sets_their_peoples_targets_and_no_one_elses(self):
        frappe.set_user(self.ADMIN)
        make_sales_target(self.SELLER, THIS_MONTH, CRITERIA)
        self.assertEqual(
            frappe.db.get_value(
                "HD Sales Target", f"{self.SELLER}::{THIS_MONTH}", "assigned_by"
            ),
            self.ADMIN,
        )
        with self.assertRaises(frappe.ValidationError):
            make_sales_target(OTHER, THIS_MONTH, CRITERIA)
        self.assertFalse(frappe.db.exists("HD Sales Target", f"{OTHER}::{THIS_MONTH}"))
        with self.assertRaises(frappe.PermissionError):
            api.get_progress(THIS_MONTH, OTHER)
        # the Sales team changes hub roles: still the Sales Heads' alone
        self.assertFalse(can_assign_targets(self.ADMIN))

    def test_a_division_sales_user_asks_their_division_admin(self):
        self.assertTrue(has_own_targets(self.SELLER))
        frappe.set_user(self.SELLER)
        self.assertEqual(api.ask_for_targets(THIS_MONTH), {"told": 1})
        frappe.set_user("Administrator")
        told = frappe.get_all(
            "HD Notification",
            filters={"dedupe_key": f"sales-targets-ask:{self.SELLER}:{THIS_MONTH}"},
            pluck="user_to",
        )
        self.assertEqual(told, [self.ADMIN])
