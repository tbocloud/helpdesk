from html import unescape
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_months, get_first_day, get_last_day, nowdate

from helpdesk import ceo_report_deck
from helpdesk.api import ceo_report as api
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    hold_commits,
    make_finance_report,
    make_hr_data,
    make_project,
    make_sales_employee,
    make_sales_overview,
    make_team_champion,
    make_ticket,
    pages_of,
    render_ceo_deck,
)

BOSS = "ceo.boss@report.example"
AGENT = "ceo.agent@report.example"
SELLER = "ceo.seller@report.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
OLDER_ERP = CRMError(
    "x", 417, "Failed to get method for command tbo_smart.api.hub_reports.x"
)
PIPELINE = {
    "Contacted": ("Open", "blue", 6),
    "Positive / Interested": ("Ongoing", "green", 4),
}
TOTALS = {
    "new": 9,
    "meetings": 3,
    "quotations_sent": 2,
    "won": 1,
    "lost": 3,
    "overdue": 4,
}
SELLERS = [
    {"user": AGENT, "full_name": "Abe Agent", "new": 5, "won": 0},
    {"user": SELLER, "full_name": "Sia Seller", "new": 4, "won": 1},
]


class TestCeoReport(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        create_agent(BOSS, "Cara", "Chief")
        create_agent(AGENT, "Abe", "Agent")
        frappe.get_doc("User", BOSS).add_roles("Agent Manager", "System Manager")
        make_sales_employee(SELLER, "Sia Seller")
        enable_leads()
        self.crm = FakeCRM()
        self.crm.lead_answers.update(
            {
                "get_finance_report": make_finance_report(),
                "get_hr_data": make_hr_data(BOSS, "none", 1000, 1000),
                "get_project_finance": OLDER_ERP,
                "get_options": {"stages": [], "departments": []},
                "get_overview": {
                    **make_sales_overview(PIPELINE, TOTALS, SELLERS),
                    "lost_reasons": [{"reason": "Too expensive", "count": 2}],
                    "by_source": [
                        {"value": "Website", "new": 6, "open": 5, "won": 0},
                        {"value": None, "new": 3, "open": 1, "won": 1},
                    ],
                },
                "list_leads": {"rows": [], "total": 0},
                "get_proposal_money": {
                    "currency": "INR",
                    "totals": {"proposals_value": 640000},
                },
            }
        )
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        frappe.set_user(BOSS)

    def part(self, key, month=None):
        part = api.get_part(key, month)
        return part, {c["key"]: c for c in part["cards"]}

    def rows(self, part, key):
        found = next(c for c in part["charts"] if c["key"] == key)
        return {row["label"]: row["value"] for row in found["rows"]}

    def missing(self, part):
        return {m["label"]: m["reason"] for m in part["missing"]}

    def test_only_admins_and_managers_see_it(self):
        self.assertTrue(api.can_see_report(BOSS))
        self.assertFalse(api.can_see_report(AGENT))
        frappe.set_user(AGENT)
        for ask in (
            lambda: api.get_part("support"),
            api.get_scoreboard,
            api.export_pdf,
        ):
            with self.assertRaises(frappe.PermissionError):
                ask()

    def test_an_unknown_part_or_a_month_to_come_is_refused(self):
        for args in (("payroll", None), ("support", "2999-01")):
            with self.assertRaises(frappe.ValidationError):
                api.get_part(*args)

    def test_finance_adds_cash_cover_and_one_clients_share(self):
        part, cards = self.part("finance")
        self.assertTrue(part["available"])
        # 9,500 in the bank over last month's 5,000 payroll and 1,000 expenses
        self.assertIn("1.6", cards["cover"]["value"])
        self.assertEqual(cards["cover"]["tone"], api.WATCH)
        # 2,000 invoiced, two people on the payroll
        self.assertIn("1,000", cards["per_person"]["value"])
        self.assertIn("50%", cards["collected"]["sub"])
        self.assertEqual(cards["invoiced"]["delta"], 0)
        self.assertEqual(part["ring"]["percent"], 50)
        self.assertEqual(self.rows(part, "owed"), {"Not due": 600, "90+ days": 400})
        self.assertEqual(self.rows(part, "clients"), {"Acme": 2000})
        self.assertEqual(self.rows(part, "spent"), {"Payroll": 5000, "Travel": 1000})
        # 400 is 90+ days late, so the department needs acting on now
        self.assertEqual(part["status"], api.BAD)
        texts = " ".join(n["text"] for n in part["notes"])
        self.assertIn("Acme owes 100%", texts)

    def test_finance_without_costs_last_month_has_no_cover(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report(
            payroll=0, expenses=0
        )
        part, cards = self.part("finance")
        # a card with no figure isn't shown; the part says which, and why
        self.assertNotIn("cover", cards)
        self.assertIn("no costs last month", self.missing(part)["Cash cover"])

    def test_an_older_erp_site_says_why_instead_of_zero(self):
        self.crm.lead_answers["get_finance_report"] = OLDER_ERP
        part, cards = self.part("finance")
        self.assertFalse(part["available"])
        self.assertIn("TBO Smart", part["reason"])
        self.assertEqual((cards, part["status"]), ({}, None))

    def test_sales_matches_the_sales_head_report(self):
        part, cards = self.part("sales")
        self.assertTrue(part["available"], part["reason"])
        self.assertEqual(cards["new_leads"]["value"], "9")
        self.assertEqual(cards["pipeline"]["value"], "10")
        # one won of four decided
        self.assertIn("25%", cards["won"]["sub"])
        self.assertEqual(part["ring"]["percent"], 25)
        self.assertEqual(
            self.rows(part, "stages"), {"Contacted": 6, "Positive / Interested": 4}
        )
        self.assertEqual(self.rows(part, "lost"), {"Too expensive": 2})
        # only who won something is a top seller
        self.assertEqual([p["name"] for p in part["top"]["people"]], ["Sia Seller"])
        self.assertEqual(cards["follow_ups"]["value"], "4")
        self.assertEqual(part["status"], api.WATCH)

    def test_people_and_projects(self):
        make_project("CEO report project", members=[(AGENT, "Developer")])
        part, cards = self.part("people")
        self.assertTrue(part["available"], part["reason"])
        self.assertEqual(cards["people"]["value"], "1")
        self.assertEqual(self.rows(part, "leave_types"), {"Casual Leave": 1})
        # HRMS isn't on this ERP site: the part says so, and still shows the rest
        self.assertNotIn("hiring", [c["key"] for c in part["charts"]])
        self.assertIn("HRMS", self.missing(part)["Hiring"])
        part, cards = self.part("projects")
        self.assertTrue(part["available"], part["reason"])
        # the ERP site is older: no payments, not "0 overdue"
        self.assertNotIn("payments", cards)
        self.assertTrue(self.missing(part)["Overdue payments"])

    def test_support_counts_this_months_tickets(self):
        _part, before = self.part("support")
        last_month = str(add_months(nowdate(), -1))[:7]
        _part, earlier = self.part("support", last_month)
        make_ticket(subject="CEO report ticket")
        _part, after = self.part("support")
        for key in ("tickets", "open_tickets"):
            self.assertEqual(int(after[key]["value"]), int(before[key]["value"]) + 1)
        for key in ("weeks", "types"):
            self.assertEqual(
                sum(self.rows(_part, key).values()), int(after["tickets"]["value"])
            )
        # last month's figure under the card is what last month's own report says
        self.assertIn(earlier["tickets"]["value"], after["tickets"]["delta_text"])

    def test_marketing_shows_leads_by_source_and_client_posts(self):
        part, cards = self.part("marketing")
        self.assertTrue(part["available"], part["reason"])
        self.assertEqual(cards["source_leads"]["value"], "9")
        self.assertEqual(cards["best_source"]["value"], "Website")
        self.assertEqual(self.rows(part, "sources"), {"Website": 6, "No source": 3})
        self.assertEqual(self.rows(part, "source_wins"), {"No source": 1})

    def test_marketing_keeps_the_half_its_reader_may_see(self):
        refused = frappe.PermissionError("Only the Digital Marketing Head")
        with patch.object(api.dm_report, "get_report", side_effect=refused):
            part, cards = self.part("marketing")
        self.assertTrue(part["available"])
        self.assertNotIn("published", cards)
        self.assertIn(
            "Digital Marketing Head", self.missing(part)["Client posts published"]
        )
        with patch.object(api.dm_report, "get_report", side_effect=refused):
            with patch.object(api, "lead_overview", side_effect=refused):
                part, _cards = self.part("marketing")
        self.assertFalse(part["available"])

    def test_the_scoreboard_names_only_the_best(self):
        first = get_first_day(add_months(nowdate(), -1))
        make_team_champion("Month", first, get_last_day(first), AGENT, 42)
        board = api.get_scoreboard(str(first)[:7])
        self.assertTrue(board["closed"])
        self.assertLessEqual(len(board["top"]), api.NAMES)
        self.assertIn(
            {
                "month": str(first)[:7],
                "user": AGENT,
                "name": "Abe Agent",
                "score": 42,
            },
            board["champions"],
        )

    def test_the_best_of_a_department_is_who_the_podium_ranks_first(self):
        def person(name, department, score, eligible=True):
            return {
                "user": name,
                "name": name,
                "department": department,
                "score": score,
                "eligible": eligible,
            }

        board = {
            "period": {"closed": True},
            "history": [],
            "people": [
                person("Ann", "ERP", 61),
                person("Bea", "Digital", 38),
                person("Cy", "ERP", 30),
                person("Dee", None, 20),
                person("Eli", "CRM", 1, eligible=False),
            ],
        }
        with patch.object(api, "get_team_dashboard", return_value=board):
            answer = api.get_scoreboard()
        self.assertEqual([p["name"] for p in answer["top"]], ["Ann", "Bea", "Cy"])
        self.assertEqual([p["name"] for p in answer["departments"]], ["Ann", "Bea"])

    def test_someone_who_left_is_never_named(self):
        def person(user, score):
            return {
                "user": user,
                "name": user,
                "department": "CRM",
                "score": score,
                "eligible": True,
            }

        def champion(user):
            return {
                "user": user,
                "name": user,
                "score": 9,
                "period_type": "Month",
                "start": "2026-01-01",
            }

        frappe.db.set_value("HD Agent", {"user": AGENT}, "is_active", 0)
        board = {
            "period": {"closed": False},
            "history": [champion(AGENT), champion(BOSS)],
            "people": [person(AGENT, 357.5), person(BOSS, 120)],
        }
        with patch.object(api, "get_team_dashboard", return_value=board):
            answer = api.get_scoreboard()
        for named in ("top", "departments", "champions"):
            with self.subTest(named):
                self.assertEqual([p["user"] for p in answer[named]], [BOSS])

        self.crm.lead_answers["get_overview"]["by_owner"][0] = {
            **SELLERS[0],
            "won": 5,
        }
        part, _cards = self.part("sales")
        self.assertEqual([p["user"] for p in part["top"]["people"]], [SELLER])
        self.assertNotIn("Abe Agent", " ".join(n["text"] for n in part["notes"]))

    def test_the_slides_show_what_the_page_shows(self):
        parts = [api.get_part(key) for key in api.PARTS]
        board = {
            "closed": True,
            "top": [{"name": "Cara Chief", "score": 91, "department": "Digital"}],
            "departments": [{"name": "Dana", "score": 90, "department": "Design"}],
            "champions": [{"name": "Moe", "score": 88, "month": "2026-11"}],
        }
        deck = ceo_report_deck.deck_context(parts, board, "December 2026")
        html = unescape(render_ceo_deck(deck))
        shown = [w for p in parts for c in p["cards"] for w in (c["label"], c["value"])]
        shown += [c["title"] for p in parts for c in p["charts"]]
        shown += [r["label"] for p in parts for c in p["charts"] for r in c["rows"]]
        shown += [n["text"] for p in parts for n in p["notes"]]
        shown += [m["label"] for p in parts for m in p["missing"]]
        for words in (*shown, "Cara Chief", "Dana", "November 2026", "Sia Seller"):
            with self.subTest(words):
                self.assertIn(words, html)
        for title in ("Money", "Top performers", "Against the month before"):
            self.assertIn(title, html)

    def test_a_refused_part_says_why_on_its_slide(self):
        self.crm.lead_answers["get_finance_report"] = OLDER_ERP
        parts = [api.get_part(key) for key in api.PARTS]
        board = {"closed": False, "top": [], "departments": [], "champions": []}
        deck = ceo_report_deck.deck_context(parts, board, "December 2026")
        html = unescape(render_ceo_deck(deck))
        refused = next(p for p in parts if p["key"] == "finance")
        self.assertIn(refused["reason"], html)
        self.assertIn("Not available", html)
        self.assertIn("Nobody has finished enough work yet", html)

    def test_the_slides_hold_only_the_picked_parts(self):
        with patch.object(api, "send_deck") as send:
            pages = pages_of(api.export_pdf, "cover", "support", "people")
            api.export_pdf(pages=pages)
        html = unescape(render_ceo_deck(send.call_args.args[0]))
        self.assertEqual(html.count('<div class="slide '), len(pages.split(",")))
        self.assertIn("HR · Support", html)
        for left_out in ("Amount invoiced", "Follow-ups overdue", "Top performers"):
            self.assertNotIn(left_out, html)

    def test_blocks_stay_on_their_slide_and_off_each_other(self):
        part = api.get_part("support")
        for cards, bars, notes in ((0, 1, 1), (7, 8, 9), (8, 5, 2), (5, 8, 0)):
            part["cards"] = [
                api.card(str(i), "Card", "5", "small print " * 9, now=5, before=4)
                for i in range(cards)
            ]
            rows = [(f"Bar {i}", i + 1) for i in range(bars)]
            part["charts"] = [api.chart(str(i), "Bars", rows) for i in range(3)]
            part["notes"] = [api.note("A long remark. " * 12, api.BAD)] * notes
            people = [
                {"name": f"P {i}", "score": 9, "department": "D", "month": "2026-01"}
                for i in range(12)
            ]
            board = {
                "closed": True,
                "top": people[:3],
                "departments": people,
                "champions": people,
            }
            parts = [{**part, "key": key} for key in api.PARTS]
            context = ceo_report_deck.deck_context(parts, board, "December 2026")
            for slide in context["slides"]:
                end = 0
                for block in slide["blocks"]:
                    with self.subTest(cards=cards, block=block["kind"]):
                        self.assertGreaterEqual(block["y"], end)
                        end = block["y"] + block["h"]
                        self.assertLessEqual(end, ceo_report_deck.BOTTOM)

    def test_a_change_reads_as_on_the_page(self):
        for now, before, text, expected in (
            (5, 5, str, "Same"),
            (9, 23, api.percent, "↓ 14 pts"),
            (3, 2, str, "↑ 50%"),
            (3, 0, str, "↑ from 0"),
        ):
            with self.subTest(expected):
                card = api.card("x", "X", text(now), now=now, before=before, text=text)
                self.assertEqual(ceo_report_deck.change_text(card), expected)
