from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_months, get_first_day, get_last_day, getdate, nowdate

from helpdesk import report_slides as slides
from helpdesk.api import sales_report as api
from helpdesk.integrations.crm.leads import LeadsUnavailableError
from helpdesk.test_utils import (
    FakeCRM,
    enable_leads,
    hold_commits,
    make_lead_row,
    make_sales_employee,
    make_sales_head,
    make_sales_overview,
)

HEAD = "head@salesreport.example"
SALES = "sales@salesreport.example"
OTHER = "other@salesreport.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
PIPELINE = {
    "New Lead": ("Open", "gray", 5),
    "Not Responding": ("Ongoing", "orange", 20),
    "First Meeting Completed": ("Ongoing", "teal", 2),
    "Proposal Sent": ("Ongoing", "violet", 1),
    "Positive / Interested": ("Ongoing", "green", 4),
    "Follow-up Required": ("Ongoing", "amber", 12),
    "Meeting Scheduled": ("Ongoing", "cyan", 0),
    "Closed – Won": ("Won", "green", 1),
    "Not Interested": ("Lost", "red", 27),
    "Wrong Number": ("Lost", "gray", 1),
}
TOTALS = {
    "new": 9,
    "meetings": 3,
    "quotations_sent": 1,
    "won": 1,
    "won_value": 185000,
    "lost": 2,
    "overdue": 4,
    "stale": 0,
}


def owner_row(user, name, meetings, proposals, won):
    return {
        "user": user,
        "full_name": name,
        "new": 5,
        "contacted": 10,
        "open": 30,
        "meetings_held": meetings,
        "quotations_sent": proposals,
        "won": won,
    }


def leads_by(stage=None, metric=None, **params):
    """The ERP site's lists: an active stage's clients, or the leads behind a metric."""
    if metric == "meetings":
        rows = [
            make_lead_row("LD-1", "Kesera Interiors", "Proposal Sent"),
            make_lead_row("LD-2", "Unicorn Coach Works", "First Meeting Completed"),
        ]
    elif metric == "quotations":
        rows = [make_lead_row("LD-1", "Kesera Interiors", "Proposal Sent")]
    else:
        rows = [make_lead_row(f"LD-{stage}", f"{stage} client", stage, contact="Asha")]
    return {"rows": rows, "total": len(rows)}


class TestSalesReport(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        make_sales_head(HEAD, "Hana Head")
        make_sales_employee(SALES, "Sia Sales", "Sales User")
        make_sales_employee(OTHER, "Omar Other", "Sales User")
        enable_leads()
        self.crm = FakeCRM()
        self.crm.lead_answers.update(
            {
                "get_options": {"stages": [], "departments": []},
                "get_overview": make_sales_overview(
                    PIPELINE,
                    TOTALS,
                    [
                        owner_row(SALES, "Sia Sales", 3, 1, 1),
                        owner_row(OTHER, "Omar Other", 0, 0, 0),
                        owner_row(HEAD, "Hana Head", 1, 0, 0),
                    ],
                ),
                "list_leads": leads_by,
                "get_lead": {
                    "timeline": [
                        {"kind": "stage", "text": "Contacted → Proposal Sent"},
                        {"kind": "note", "text": "<p>Budget  issue</p>"},
                    ]
                },
                "get_proposal_money": {
                    "currency": "INR",
                    "totals": {"proposals_value": 640000, "advances": 150000},
                },
            }
        )
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_salesperson_reads_their_own_month(self):
        frappe.set_user(SALES)
        report = api.get_employee_report(fresh=1)
        self.assertEqual(report["employee"], SALES)
        self.assertEqual(report["errors"], {})
        s = report["summary"]
        self.assertEqual(
            (s["total"], s["active"], s["interested"], s["lost"], s["won_now"]),
            (73, 44, 4, 28, 1),
        )
        self.assertEqual((s["meetings"], s["proposals"], s["won"]), (3, 1, 1))
        # the month's lost, as the card's link lists them, beside the lost stages' 28
        self.assertEqual(s["lost_month"], 2)
        # stages with no leads are left out; shares are of every lead
        stages = [row["stage"] for row in report["pipeline"]]
        self.assertNotIn("Meeting Scheduled", stages)
        self.assertEqual(report["pipeline"][0]["share"], 6.8)
        # the overview and the lists are read for this person only (a BD's lists as
        # their own, "mine")
        for name, _post, params in self.crm.lead_calls:
            if name == "get_overview":
                self.assertEqual(params.get("owner"), SALES)
            if name == "list_leads":
                self.assertTrue(params.get("owner") == SALES or params.get("mine"))
        # a salesperson gets no people to pick from
        self.assertEqual(report["people"], [])

    def test_a_past_month_reads_its_stages_on_its_last_day(self):
        frappe.set_user(SALES)
        before = add_months(getdate(nowdate()), -1)
        month, last = str(before)[:7], str(get_last_day(before))
        # an older ERP site drops stages_on: the stages are today's, and the page says so
        report = api.get_employee_report(month=month, fresh=1)
        self.assertEqual((report["stages_asked"], report["stages_on"]), (last, None))
        asked = [
            p.get("stages_on")
            for n, _p, p in self.crm.lead_calls
            if n == "get_overview"
        ]
        self.assertIn(last, asked)
        # one that counts them says the day back
        self.crm.lead_answers["get_overview"] = {
            **self.crm.lead_answers["get_overview"],
            "stages_on": last,
        }
        report = api.get_employee_report(month=month, fresh=1)
        self.assertEqual(report["stages_on"], last)
        # the active clients are today's lists, counted from them
        self.assertTrue(all(g["count"] == len(g["rows"]) for g in report["clients"]))
        # this month's stages are today's: nothing to ask
        self.assertIsNone(api.get_employee_report(fresh=1)["stages_asked"])

    def test_active_clients_come_by_stage_furthest_on_first(self):
        frappe.set_user(SALES)
        report = api.get_employee_report(fresh=1)
        self.assertEqual(
            [(g["stage"], g["count"]) for g in report["clients"]],
            [
                ("Proposal Sent", 1),
                ("First Meeting Completed", 2),
                ("Positive / Interested", 4),
                ("Follow-up Required", 12),
            ],
        )
        first = report["clients"][0]["rows"][0]
        self.assertEqual(
            (first["organization"], first["contact"]),
            ("Proposal Sent client", "Asha"),
        )

    def test_the_tracker_marks_meetings_proposals_and_remarks(self):
        frappe.set_user(SALES)
        tracker = api.get_employee_report(fresh=1)["tracker"]
        rows = {row["organization"]: row for row in tracker["rows"]}
        # met and sent a proposal, listed once
        self.assertEqual(len(tracker["rows"]), 2)
        self.assertTrue(rows["Kesera Interiors"]["proposal_sent"])
        self.assertTrue(rows["Unicorn Coach Works"]["first_meeting"])
        self.assertFalse(rows["Unicorn Coach Works"]["proposal_sent"])
        # the newest note, without its markup
        self.assertEqual(rows["Kesera Interiors"]["remark"], "Budget issue")

    def test_the_observations_name_clients_met_without_a_proposal(self):
        frappe.set_user(SALES)
        texts = [n["text"] for n in api.get_employee_report(fresh=1)["observations"]]
        self.assertTrue(any("Unicorn Coach Works" in t for t in texts))
        self.assertTrue(any("not responding" in t for t in texts))

    def test_a_salesperson_cannot_read_someone_elses_month(self):
        frappe.set_user(SALES)
        with self.assertRaises(frappe.PermissionError):
            api.get_employee_report(employee=OTHER)

    def test_a_head_reads_a_salesperson_and_picks_from_the_sales_team(self):
        frappe.set_user(HEAD)
        report = api.get_employee_report(employee=SALES, fresh=1)
        self.assertEqual(report["employee_name"], "Sia Sales")
        # the head holds no Sales Employee role, so isn't offered as a salesperson
        self.assertEqual({p["user"] for p in report["people"]}, {SALES, OTHER})

    def test_a_refused_part_leaves_the_rest(self):
        self.crm.lead_answers["list_leads"] = LeadsUnavailableError(
            "The ERP site is being updated."
        )
        frappe.set_user(SALES)
        report = api.get_employee_report(fresh=1)
        self.assertIsNone(report["clients"])
        self.assertIn("clients", report["errors"])
        self.assertEqual(report["summary"]["total"], 73)

    def test_the_head_report_ranks_the_team_with_targets_and_sales(self):
        frappe.set_user(HEAD)
        criteria = [
            {
                "criterion": "Client Meeting",
                "value_type": "Number",
                "measure": "meetings",
                "target": 10,
                "info_only": 0,
            },
            {
                "criterion": "Industry",
                "value_type": "Text",
                "measure": "",
                "target": "Solar",
                "info_only": 1,
            },
        ]
        with patch.object(
            api, "targets_for", return_value={SALES: {"criteria": criteria}}
        ), patch.object(
            api,
            "progress_for",
            return_value={
                "state": "counted",
                "criteria": {"Client Meeting": {"achieved": 3}},
            },
        ), patch.object(
            api, "month_elapsed", return_value=50
        ):
            report = api.get_head_report(fresh=1)
        self.assertEqual(report["errors"], {})
        # only the sales team, most won first
        self.assertEqual([r["user"] for r in report["team"]], [SALES, OTHER])
        self.assertEqual(report["team"][0]["won_value"], 185000)
        self.assertEqual(report["team"][0]["targets"], {"reached": 0, "counted": 1})
        (person,) = report["targets"]
        # information-only targets are left out; 30% at half the month is behind
        self.assertEqual(
            [(c["criterion"], c["percent"], c["behind"]) for c in person["criteria"]],
            [("Client Meeting", 30, True)],
        )
        self.assertEqual(report["money"]["proposals_value"], 640000)
        texts = [n["text"] for n in report["observations"]]
        self.assertTrue(any("Omar Other" in t for t in texts))

    def test_a_salesperson_sees_their_own_targets(self):
        frappe.set_user(SALES)
        criteria = [
            {
                "criterion": "Client Meeting",
                "value_type": "Number",
                "measure": "meetings",
                "target": 15,
                "info_only": 0,
            }
        ]
        target = {"criteria": criteria, "assigned_by_name": "Hana Head"}
        with patch.object(
            api, "targets_for", return_value={SALES: target}
        ) as targets_for, patch.object(
            api,
            "progress_for",
            return_value={
                "state": "counted",
                "criteria": {"Client Meeting": {"achieved": 3}},
            },
        ), patch.object(
            api, "month_elapsed", return_value=50
        ):
            report = api.get_employee_report(fresh=1)
        # only their own targets are read
        self.assertEqual(targets_for.call_args.args[1], [SALES])
        (person,) = report["targets"]
        self.assertEqual(person["assigned_by_name"], "Hana Head")
        self.assertEqual(
            [
                (c["criterion"], c["target"], c["achieved"], c["percent"])
                for c in person["criteria"]
            ],
            [("Client Meeting", 15, 3, 20)],
        )
        deck = api.deck(report, "Sales report")
        ((card,),) = deck["target_pages"]
        self.assertEqual(card["assigned"], "Set by Hana Head")
        self.assertIn("No targets were set", deck["targets_empty"])

    def test_a_salesperson_cannot_open_the_head_report(self):
        frappe.set_user(SALES)
        with self.assertRaises(frappe.PermissionError):
            api.get_head_report()

    def test_the_slide_deck_is_laid_out_for_both_reports(self):
        frappe.set_user(HEAD)
        first = get_first_day(nowdate())
        with patch.object(api, "team_targets", return_value=[]):
            for report in (
                api.build_employee(first, SALES, 1),
                api.build_head(first, 1),
            ):
                deck = api.deck(report, "Sales report")
                ring = deck["stage_donut"]
                self.assertEqual(ring["total"], 73)
                self.assertTrue(all(s["path"] for s in ring["segments"]))
                self.assertEqual(deck["tiles"][0]["value"], 73)
                html = frappe.render_template(
                    "helpdesk/templates/sales_report_pdf.html",
                    {
                        "title": "Sales report",
                        "report": report,
                        "deck": deck,
                        "yes": "Yes",
                        "no": "No",
                        "generated_by": "Hana Head",
                        "generated_on": nowdate(),
                        "auto_print": False,
                    },
                )
                self.assertIn("Leads by stage", html)
                self.assertIn("Kesera Interiors", html)

    def test_every_target_is_on_the_slides(self):
        frappe.set_user(HEAD)
        person = {
            "user": SALES,
            "full_name": "Sam Sales",
            "reason": None,
            "criteria": [
                {
                    "criterion": f"Target {i}",
                    "value_type": "Number",
                    "target": 12,
                    "achieved": i,
                    "percent": round(i * 100 / 12),
                    "behind": i < 12,
                    "kpi_status": None,
                }
                for i in range(1, 13)
            ],
        }
        with patch.object(api, "team_targets", return_value=[person]):
            deck = api.deck(api.build_head(get_first_day(nowdate()), 1), "Sales")
        (page,) = deck["target_pages"]
        first, rest = page
        # more targets than fit one card go on in a second, which says so
        self.assertEqual(len(first["rows"]), api.TARGET_ROWS)
        self.assertEqual(rest["full_name"], "Sam Sales (continued)")
        self.assertEqual(
            [r["label"] for card in page for r in card["rows"]],
            [f"Target {i}" for i in range(1, 13)],
        )
        self.assertEqual((first["reached"], rest["reached"]), ("1 reached", ""))


class TestReportSlides(FrappeTestCase):
    def test_a_ring_shares_out_its_parts(self):
        ring = slides.donut(
            [
                {"label": "A", "value": 3, "color": "#000"},
                {"label": "B", "value": 1, "color": "#111"},
                {"label": "C", "value": 0, "color": "#222"},
            ]
        )
        self.assertEqual([s["share"] for s in ring["segments"]], [75, 25, 0])
        # an empty part gets no slice but stays in the legend
        self.assertEqual(ring["segments"][2]["path"], "")
        # a slice over half the ring takes the long way round
        self.assertIn(" 0 1 1 ", ring["segments"][0]["path"])

    def test_one_part_draws_a_whole_ring(self):
        ring = slides.donut([{"label": "A", "value": 5, "color": "#000"}])
        self.assertTrue(ring["segments"][0]["path"].startswith("M "))

    def test_rows_are_split_into_slides(self):
        self.assertEqual(slides.pages(list(range(5)), 2), [[0, 1], [2, 3], [4]])
        self.assertEqual(slides.pages([], 3), [[]])
        self.assertEqual(
            [b["width"] for b in slides.bars([{"value": 10}, {"value": 0}])],
            [100, 1],
        )
