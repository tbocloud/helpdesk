import re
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
    pages_of,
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


def leads_by(metric=None, **params):
    """The ERP site's lists: the leads behind a metric."""
    if metric == "meetings":
        rows = [
            make_lead_row("LD-1", "Kesera Interiors", "Proposal Sent"),
            make_lead_row(
                "LD-2",
                "Unicorn Coach Works",
                "First Meeting Completed",
                owner=SALES,
                owner_name="Sia Sales",
            ),
        ]
    else:
        rows = [make_lead_row("LD-1", "Kesera Interiors", "Proposal Sent")]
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
                    "totals": {
                        "proposals_value": 640000,
                        "advances": 150000,
                        "invoiced": 147000,
                    },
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
            if name in ("list_leads", "get_proposal_money"):
                self.assertTrue(params.get("owner") == SALES or params.get("mine"))
        # a won deal is worth what was invoiced (147000) and paid (150000), never the won
        # value typed (185000)
        self.assertEqual(report["money"]["advances"], 150000)
        won = report["observations"][0]["text"]
        self.assertIn("147,000", won)
        self.assertIn("paid", won)
        self.assertIn("150,000", won)
        self.assertNotIn("185,000", won)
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
        # this month's stages are today's: nothing to ask
        self.assertIsNone(api.get_employee_report(fresh=1)["stages_asked"])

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

    def test_a_head_reads_everyones_month_in_one_report(self):
        frappe.set_user(HEAD)
        with patch.object(api, "team_targets", return_value=[]) as team_targets:
            report = api.get_employee_report(employee=api.EVERYONE, fresh=1)
        self.assertEqual((report["employee"], report["errors"]), (None, {}))
        self.assertEqual({p["user"] for p in report["people"]}, {SALES, OTHER})
        team_targets.assert_called_once()
        for name in ("get_overview", "list_leads", "get_proposal_money"):
            self.assertEqual({p.get("owner") for p in self.calls_of(name)}, {None})
        # the slides say whose each lead is
        (page,) = api.deck(report, "Sales report")["board"]["pages"]
        self.assertEqual([card["owner"] for card in page["met"]], ["Sia Sales"])

    def test_a_salesperson_cannot_read_everyones_month(self):
        frappe.set_user(SALES)
        with self.assertRaises(frappe.PermissionError):
            api.get_employee_report(employee=api.EVERYONE)

    def test_a_refused_part_leaves_the_rest(self):
        self.crm.lead_answers["list_leads"] = LeadsUnavailableError(
            "The ERP site is being updated."
        )
        frappe.set_user(SALES)
        report = api.get_employee_report(fresh=1)
        self.assertIsNone(report["tracker"])
        self.assertIn("tracker", report["errors"])
        self.assertEqual(report["summary"]["total"], 73)

    def test_the_head_report_ranks_the_team_with_targets_and_sales(self):
        # the revenue is what was invoiced on each person's leads, not the won value
        invoiced = {SALES: 147000, None: 147000}
        self.crm.lead_answers["get_proposal_money"] = lambda **p: {
            "currency": "INR",
            "totals": {
                "proposals_value": 640000,
                "advances": 150000,
                "invoiced": invoiced.get(p.get("owner"), 0),
            },
        }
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
        # only the sales team, most invoiced first
        self.assertEqual([r["user"] for r in report["team"]], [SALES, OTHER])
        self.assertEqual([r["invoiced"] for r in report["team"]], [147000, 0.0])
        self.assertEqual(report["money"]["invoiced"], 147000)
        self.assertEqual(
            report["revenue"],
            [{"user": SALES, "full_name": "Sia Sales", "won": 1, "invoiced": 147000}],
        )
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

    def test_the_head_report_narrows_to_a_picked_salesperson(self):
        frappe.set_user(HEAD)
        with patch.object(api, "targets_for", return_value={}) as targets_for:
            report = api.get_head_report(employee=SALES, fresh=1)
            self.assertEqual(
                (report["employee"], report["employee_name"], report["errors"]),
                (SALES, "Sia Sales", {}),
            )
            self.assertEqual({p["user"] for p in report["people"]}, {SALES, OTHER})
            for name in ("get_overview", "list_leads"):
                self.assertEqual({p.get("owner") for p in self.calls_of(name)}, {SALES})
            self.assertIn(
                SALES, {p.get("owner") for p in self.calls_of("get_proposal_money")}
            )
            self.assertEqual(targets_for.call_args.args[1], [SALES])
            self.assertEqual([r["user"] for r in report["team"]], [SALES])
            self.assertIsNone(report["overdue_owners"])
            # nobody to rank one person against
            texts = " ".join(n["text"] for n in report["observations"])
            self.assertNotIn("Top seller", texts)
            deck = api.deck(report, "Sales Head report")
            self.assertEqual(deck["who"], "Sia Sales")
            self.assertNotIn("Top seller", frappe.as_json(deck))
            # the team's report is kept apart from theirs
            with patch.object(api, "team_targets", return_value=[]):
                whole = api.get_head_report()
        self.assertIsNone(whole["employee"])
        self.assertEqual([r["user"] for r in whole["team"]], [SALES, OTHER])

    def test_the_money_cards_carry_the_rows_behind_them(self):
        frappe.set_user(HEAD)
        with patch.object(api, "team_targets", return_value=[]):
            # an older TBO Smart lists no invoices or receipts
            cash = api.get_head_report(fresh=1)["money"]
            self.assertEqual(cash["splits"], [])
            self.assertEqual((cash["invoices"], cash["receipts"]), (None, None))
            invoice = {"invoice": "SINV-1", "lead": "LD-1", "amount": 147000}
            due = {"lead": "LD-1", "outstanding": 5000, "status": "Overdue"}
            self.crm.lead_answers["get_proposal_money"] = {
                "currency": "INR",
                "totals": {"invoiced": 147000, "to_collect": 5000, "overdue": 5000},
                "splits": [{**due, "outstanding": 0, "status": "Received"}, due],
                "invoices": [invoice],
                "receipts": [],
            }
            cash = api.get_head_report(fresh=1)["money"]
        # a split already paid isn't still to collect
        self.assertEqual(cash["splits"], [due])
        self.assertEqual((cash["invoices"], cash["receipts"]), ([invoice], []))

    def calls_of(self, name):
        return [p for n, _p, p in self.crm.lead_calls if n == name]

    def test_a_brief_report_reads_the_cards_only_and_a_whole_one_is_kept(self):
        frappe.set_user(HEAD)
        with patch.object(api, "team_targets", return_value=[]):
            brief = api.get_head_report(fresh=1, brief=1)
            self.assertTrue(brief["brief"])
            self.assertEqual(brief["summary"]["total"], 73)
            self.assertEqual(brief["money"]["invoiced"], 147000)
            self.assertEqual((brief["tracker"], brief["observations"]), (None, []))
            # the month, the one before and the money: no list, lead or person
            self.assertEqual(len(self.crm.lead_calls), 3)
            whole = api.get_head_report(fresh=1)
            self.assertFalse(whole["brief"])
            # opened again, first step or whole: nothing is read
            self.crm.lead_calls.clear()
            self.assertEqual(api.get_head_report(brief=1), whole)
            self.assertEqual(api.get_head_report(), whole)
            self.assertEqual(self.crm.lead_calls, [])

    def test_a_report_with_a_refused_part_is_not_kept(self):
        frappe.set_user(HEAD)
        works = self.crm.lead_answers["list_leads"]
        self.crm.lead_answers["list_leads"] = LeadsUnavailableError("Updating.")
        with patch.object(api, "team_targets", return_value=[]):
            self.assertIn("tracker", api.get_head_report(fresh=1)["errors"])
            self.crm.lead_answers["list_leads"] = works
            self.assertEqual(api.get_head_report()["errors"], {})

    def test_the_erp_sites_own_counts_save_a_read_per_person(self):
        overview = self.crm.lead_answers["get_overview"]
        owners = [
            {**row, "overdue": count}
            for row, count in zip(overview["by_owner"], (3, 0, 7))
        ]
        self.crm.lead_answers["get_overview"] = {
            **overview,
            "totals": {**overview["totals"], "overdue_leads": 12},
            "by_owner": owners,
        }
        self.crm.lead_answers["get_proposal_money"] = {
            "currency": "INR",
            "totals": {"invoiced": 150000},
            "invoices": [
                {"invoice": "A", "lead": "LD-1", "lead_owner": SALES, "amount": 100000},
                {"invoice": "B", "lead": "LD-2", "lead_owner": SALES, "amount": 47000},
                {"invoice": "C", "lead": "LD-3", "lead_owner": HEAD, "amount": 3000},
            ],
            "invoices_total": 3,
        }
        frappe.set_user(HEAD)
        with patch.object(api, "team_targets", return_value=[]):
            report = api.get_head_report(fresh=1)
        self.assertEqual(
            [(r["user"], r["overdue"]) for r in report["overdue_owners"]],
            [(HEAD, 7), (SALES, 3), (None, 2)],
        )
        self.assertEqual(
            [(r["user"], r["invoiced"]) for r in report["revenue"]], [(SALES, 147000)]
        )
        # for everyone only (twice: a fresh report skips the cache), never per person
        self.assertEqual(
            [p["owner"] for p in self.calls_of("get_proposal_money")], [None, None]
        )
        self.assertNotIn("overdue", [p["metric"] for p in self.calls_of("list_leads")])

    def test_the_head_report_says_who_has_the_overdue_follow_ups(self):
        # the head isn't on the sales team but owns leads; two leads have no owner
        overdue = {None: 12, SALES: 3, OTHER: 0, HEAD: 7}

        def lists(metric=None, owner=None, **params):
            if metric == "overdue":
                return {"rows": [], "total": overdue[owner]}
            return leads_by(metric)

        self.crm.lead_answers["list_leads"] = lists
        frappe.set_user(HEAD)
        with patch.object(api, "team_targets", return_value=[]):
            report = api.get_head_report(fresh=1)
            self.assertEqual(report["errors"], {})
            self.assertEqual(
                [
                    (r["user"], r["overdue"], r["open"])
                    for r in report["overdue_owners"]
                ],
                [(HEAD, 7, 30), (SALES, 3, 30), (None, 2, None)],
            )
            overdue.update(dict.fromkeys(overdue, 0))
            self.assertEqual(api.get_head_report(fresh=1)["overdue_owners"], [])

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
        (page,) = deck["targets"]["pages"]
        (person,) = page["people"]
        self.assertEqual(page["assigned"], "Set by Hana Head")
        self.assertEqual(person["cells"]["Client Meeting"]["text"], "3 / 15")
        self.assertIn("No targets were set", deck["targets"]["empty"])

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
                api.build_employee(first, None, 1),
                api.build_head(first, None, 1),
                api.build_head(first, SALES, 1),
            ):
                deck = api.deck(report, "Sales report")
                # a stage's bar is coloured by what it says about the lead, not by the
                # ERP site: fresh, moving towards a deal or stuck; lost stages apart
                stages = deck["stages"]
                tones = {b["label"]: b["tone"] for b in stages["working"]}
                self.assertEqual(tones["New Lead"], api.PLAIN)
                self.assertEqual(tones["Proposal Sent"], api.GOOD)
                self.assertEqual(tones["Not Responding"], api.WATCH)
                self.assertNotIn("Closed – Won", tones)
                self.assertEqual(
                    {b["label"]: b["tone"] for b in stages["lost"]},
                    {"Not Interested": api.BAD, "Wrong Number": api.BAD},
                )
                self.assertEqual(deck["glance"]["cards"][0]["value"], "73")
                self.assertEqual(deck["glance"]["overdue"]["value"], "4")
                self.assertEqual(deck["glance"]["overdue"]["tone"], api.BAD)
                # the tracker's leads by where they got to
                (page,) = deck["board"]["pages"]
                self.assertEqual(
                    [c["name"] for c in page["met"]], ["Unicorn Coach Works"]
                )
                self.assertEqual(
                    [c["name"] for c in page["sent"]], ["Kesera Interiors"]
                )
                html = frappe.render_template(
                    "helpdesk/templates/sales_report_pdf.html",
                    {
                        "title": "Sales report",
                        "deck": deck,
                        "brand": {"name": "TBO", "logo": None},
                        "generated_by": "Hana Head",
                        "generated_on": nowdate(),
                        "auto_print": False,
                    },
                )
                self.assertIn("Leads by stage", html)
                # on the cover and at a glance
                self.assertEqual(html.count("Follow-ups overdue"), 2)
                self.assertIn("Kesera Interiors", html)
                self.assertEqual("Team performance" in html, report["kind"] == "head")
                self.assertNotIn("Thank you", html)
                # the letterhead's header on the cover only, its footer on the last slide
                lettered = frappe.render_template(
                    "helpdesk/templates/sales_report_pdf.html",
                    {
                        "title": "Sales report",
                        "deck": deck,
                        "brand": {
                            "name": "TBO",
                            "logo": None,
                            "letter_head": "<p>LH-TOP</p>",
                            "letter_head_footer": "<p>LH-FOOT</p>",
                        },
                        "generated_by": "Hana Head",
                        "generated_on": nowdate(),
                        "auto_print": False,
                    },
                )
                self.assertEqual(lettered.count("LH-TOP"), 1)
                self.assertEqual(lettered.count("LH-FOOT"), 1)
                self.assertLess(lettered.index("LH-TOP"), lettered.index("at a glance"))
                self.assertGreater(
                    lettered.index("LH-FOOT"), lettered.index("Key observations")
                )

    def test_the_slides_hold_only_the_picked_sections(self):
        frappe.set_user(HEAD)
        month = nowdate()[:7]

        def slides_of(export, *sections, employee=None):
            def download(**options):
                return export(month, employee=employee, **options)

            with patch.object(api, "send_report_pdf") as send:
                pages = pages_of(download, "cover", *sections)
                download(pages=pages)
            template, context = send.call_args.args[:2]
            html = frappe.render_template(
                template,
                {
                    **context,
                    "brand": {"name": "TBO", "logo": None},
                    "generated_by": "Hana Head",
                    "generated_on": nowdate(),
                },
            )
            # the PDF has as many slides as were picked
            drawn = re.findall(r'<div class="sd(?: |")', html)
            self.assertEqual(len(drawn), len(pages.split(",")))
            return context["deck"], html

        with patch.object(api, "team_targets", return_value=[]):
            deck, html = slides_of(api.export_head_pdf, "team", "targets")
        # the cover's figures are the summary's, so they go with it
        self.assertEqual(deck["cover"]["tiles"], [])
        for heading in ("Team performance", "Sales targets"):
            self.assertIn(heading, html)
        for left_out in ("Leads by stage", "Sales value", "Deal board", "Follow-ups"):
            self.assertNotIn(left_out, html)
        # one salesperson's, and only the picked sections of it
        with patch.object(api, "targets_for", return_value={}):
            deck, html = slides_of(api.export_head_pdf, "team", employee=SALES)
        self.assertEqual(deck["who"], "Sia Sales")
        self.assertIn("Team performance", html)
        self.assertNotIn("Omar Other", html)
        self.assertNotIn("Sales targets", html)
        _deck, html = slides_of(api.export_employee_pdf, "pipeline")
        self.assertIn("Deal board", html)
        self.assertNotIn("Key observations", html)
        # the Sales report has no team section
        sections = {p["section"] for p in api.export_employee_pdf(month, outline=1)}
        self.assertNotIn("team", sections)

    def test_a_removed_page_leaves_the_others_as_they_were(self):
        made = {
            "cover": {"tiles": [1]},
            "glance": {"title": "At a glance"},
            "stages": {},
            "targets": {"pages": []},
            "board": {"pages": [{"first": True}, {"first": False}]},
            "notes": {"pages": [{"last": False}, {"last": True}]},
            "closing": True,
        }
        listed = api.deck_pages(made, closing=False)
        ids = slides.slide_ids(listed)
        gone = {("board", 0), ("notes", 1)}
        pages = [i for i, s in zip(ids, listed) if (s["key"], s["at"]) not in gone]
        kept = api.keep_pages(made, listed, ",".join(pages))
        self.assertEqual(kept["board"]["pages"], [{"first": False}])
        self.assertEqual(kept["notes"]["pages"], [{"last": False}])
        # a section with nothing to show is one slide, and can go too
        self.assertEqual(kept["targets"], made["targets"])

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
            deck = api.deck(api.build_head(get_first_day(nowdate()), None, 1), "Sales")
        first, rest = deck["targets"]["pages"]
        # more targets than fit one slide go on in a second, which says so
        self.assertEqual(len(first["rows"]), api.TARGET_ROWS)
        self.assertEqual((first["continued"], rest["continued"]), (False, True))
        self.assertEqual(
            [r["label"] for page in (first, rest) for r in page["rows"]],
            [f"Target {i}" for i in range(1, 13)],
        )
        self.assertEqual(first["people"][0]["reached"], "1 reached")
        self.assertEqual(rest["rows"][-1]["cells"][0]["tone"], api.GOOD)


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

    def test_big_amounts_are_shortened(self):
        self.assertEqual(slides.short_money(645000, "INR"), "₹6.45L")
        self.assertEqual(slides.short_money(400000, "INR"), "₹4L")
        self.assertEqual(slides.short_money(12500000, "INR"), "₹1.25Cr")
        self.assertEqual(slides.short_money(800, "INR"), slides.whole(800, "INR"))

    def test_rows_are_split_into_slides(self):
        self.assertEqual(slides.pages(list(range(5)), 2), [[0, 1], [2, 3], [4]])
        self.assertEqual(slides.pages([], 3), [[]])
        self.assertEqual(
            [b["width"] for b in slides.bars([{"value": 10}, {"value": 0}])],
            [100, 1],
        )
