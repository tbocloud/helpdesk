from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, get_first_day, get_last_day, today

from helpdesk.api import client_report, dm_report
from helpdesk.team_dashboard import clear_cache
from helpdesk.test_utils import (
    create_customer,
    enable_meta,
    enable_meta_insights,
    hold_commits,
    make_content_option,
    make_content_package,
    make_content_post,
    make_content_project,
    make_content_user,
    make_daily_insight,
    make_department,
    make_dm_head,
    make_done_task,
    make_insights_connection,
    make_project,
    make_spent_boost,
    make_task,
    make_tasky_user,
    pages_of,
    render_deck,
    run_as_user,
)

CUSTOMER = "DM Report Client"
HEAD = "dm-report-head@example.com"
DESIGNER = "dm-report-designer@example.com"
EMPLOYEE = "dm-report-employee@example.com"


class TestDmReport(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        clear_cache()
        self.addCleanup(clear_cache)
        make_department("Digital")
        create_customer(CUSTOMER)
        make_dm_head(HEAD, "Report Head")
        make_content_user(EMPLOYEE, "Report Employee", "DM Employee")
        make_tasky_user(DESIGNER, "Report Designer")
        for post_type in ("Post", "Reel"):
            if not frappe.db.exists("HD Content Post Type", post_type):
                make_content_option("HD Content Post Type", post_type)
        # last month: over, so every post and task in it is due
        self.first = get_first_day(add_months(today(), -1))
        self.last = get_last_day(self.first)
        self.project = make_content_project(CUSTOMER)
        frappe.db.set_value("Project", self.project, "custom_department", "Digital")

    def day(self, n: int):
        return add_days(self.first, n - 1)

    def post(self, title: str, published: bool, **values):
        post = make_content_post(
            title,
            CUSTOMER,
            status="Drafting",
            publish_on=f"{self.day(10)} 10:00:00",
            **values,
        )
        if published:
            post.db_set(
                {"status": "Published", "published_on": f"{self.day(10)} 09:00:00"}
            )
        return post

    def department(self):
        month = dm_report.MonthData(self.first, self.last)
        return month.task_counts(month.tasks)

    def test_kind_of(self):
        self.assertEqual(dm_report.kind_of("Reel"), dm_report.REEL)
        self.assertEqual(dm_report.kind_of("Ai video"), dm_report.VIDEO)
        self.assertEqual(dm_report.kind_of("Newsletter"), dm_report.WRITTEN)
        self.assertEqual(dm_report.kind_of("Carousel"), dm_report.POSTER)
        self.assertEqual(dm_report.kind_of(None), dm_report.POSTER)

    def test_only_the_head_sees_it(self):
        self.assertTrue(dm_report.can_see_report(HEAD))
        self.assertFalse(dm_report.can_see_report(EMPLOYEE))
        with self.assertRaises(frappe.PermissionError):
            run_as_user(EMPLOYEE, dm_report.get_report)

    def test_future_month_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            dm_report.month_start(str(add_months(today(), 2))[:7])

    def test_counts_digital_and_content_tasks_due_in_the_month(self):
        before = self.department()
        make_done_task(self.project, "On time", DESIGNER, self.day(5), self.day(5))
        make_done_task(self.project, "Late", DESIGNER, self.day(9), self.day(5))
        make_task(self.project, "Overdue", self.day(6))
        other = make_project("DM Report ERP work").name
        make_done_task(other, "Not Digital", DESIGNER, self.day(5), self.day(5))

        after = self.department()
        self.assertEqual(after["assigned"] - before["assigned"], 3)
        self.assertEqual(after["completed"] - before["completed"], 2)
        self.assertEqual(after["on_time"] - before["on_time"], 1)
        self.assertEqual(after["delayed"] - before["delayed"], 1)
        self.assertEqual(after["overdue"] - before["overdue"], 1)

    def test_a_past_month_shows_its_tasks_as_they_were_at_its_end(self):
        before = self.department()
        # done only after the month ended: still open, and overdue, at its end
        make_done_task(self.project, "Done later", DESIGNER, today(), self.day(5))
        after = self.department()
        self.assertEqual(after["assigned"] - before["assigned"], 1)
        self.assertEqual(after["completed"] - before["completed"], 0)
        self.assertEqual(after["overdue"] - before["overdue"], 1)

    def test_client_row(self):
        make_content_package(
            CUSTOMER, [("Instagram", "Post", 3), ("Instagram", "Reel", 1)], enabled=1
        )
        poster = self.post("Launch poster", True, format="Post", campaign="Launch")
        self.post("Launch reel", False, format="Reel", campaign=" launch ")
        make_spent_boost(
            self.project, poster.name, self.day(1), self.day(10), 1000, currency="INR"
        )

        report = dm_report.build((self.first, self.last, False))
        row = next(c for c in report["clients"] if c["customer"] == CUSTOMER)
        self.assertEqual(row["target"], 4)
        self.assertEqual(row["published"], 1)
        self.assertEqual(row["kinds"]["poster"], {"planned": 1, "delivered": 1})
        self.assertEqual(row["kinds"]["reel"], {"planned": 1, "delivered": 0})
        self.assertEqual(row["pending"]["missed"], 1)
        self.assertEqual(row["ad_spend"], [{"currency": "INR", "amount": 1000}])
        self.assertIsNone(row["social"])
        # " launch " and "Launch" are one campaign, under the first spelling
        self.assertEqual(
            row["campaigns"],
            [
                {
                    "campaign": "Launch",
                    "planned": 2,
                    "published": 1,
                    "on_time_pct": 100,
                    "ad_spend": [{"currency": "INR", "amount": 1000}],
                }
            ],
        )

    def test_client_report_is_the_month_of_the_client(self):
        enable_meta()
        enable_meta_insights()
        make_insights_connection(self.project, customer=CUSTOMER)
        make_daily_insight(self.project, "Facebook", self.day(1), reach=100)
        make_daily_insight(self.project, "Facebook", self.day(20), reach=50)
        # the month before is only the comparison
        make_daily_insight(self.project, "Facebook", add_days(self.first, -1), reach=7)
        self.post("Client report post", True)

        month = str(self.first)[:7]
        client = run_as_user(
            HEAD, lambda: dm_report.get_client_report(CUSTOMER, month)
        )["report"]
        self.assertEqual([a["project"] for a in client["accounts"]], [self.project])
        facebook = next(
            p for p in client["social"]["platforms"] if p["platform"] == "Facebook"
        )
        self.assertEqual(facebook["current"]["reach"], 150)
        self.assertEqual(
            len(client["social"]["days"]), (self.last - self.first).days + 1
        )
        self.assertEqual(client["calendar"]["summary"]["posts"], 1)
        self.assertEqual(client["calendar"]["summary"]["published"], 1)
        self.assertIsInstance(client["highlights"], list)

        create_customer("DM Report No Meta")
        quiet = run_as_user(
            HEAD, lambda: dm_report.get_client_report("DM Report No Meta", month)
        )["report"]
        self.assertEqual(quiet["accounts"], [])
        self.assertIsNone(quiet["social"])
        self.assertEqual(quiet["calendar"]["summary"]["posts"], 0)

        with self.assertRaises(frappe.PermissionError):
            run_as_user(EMPLOYEE, lambda: dm_report.get_client_report(CUSTOMER, month))

    def test_boost_spend_is_shared_by_the_days_in_each_month(self):
        post = self.post("Boosted", True)
        # five days at the end of last month, five at the start of this one
        make_spent_boost(
            self.project,
            post.name,
            add_days(self.last, -4),
            add_days(self.last, 5),
            1000,
        )
        money = dm_report.Money(self.first, self.last)
        self.assertEqual(round(money.spend[CUSTOMER]["INR"]), 500)

    def test_team_row(self):
        poster = self.post("Designed poster", True, format="Post")
        make_done_task(
            self.project,
            "Design the poster",
            DESIGNER,
            self.day(8),
            self.day(9),
            content_post=poster.name,
            content_role="Designer",
        )

        report = dm_report.build((self.first, self.last, False))
        row = next(r for r in report["team"] if r["user"] == DESIGNER)
        self.assertEqual(row["posters"], 1)
        self.assertEqual(row["tasks"]["completed"], 1)
        self.assertEqual(row["tasks"]["on_time"], 1)
        self.assertEqual(row["performance"], 100)
        self.assertEqual(row["rating"], "Excellent")
        self.assertEqual(row["clients"], 1)
        # the Posters figure opens the tasks the details mark as a poster made
        task = next(
            t for t in report["details"]["tasks"] if t["subject"] == "Design the poster"
        )
        self.assertEqual(task["made"], "poster")

    def test_what_a_task_makes_depends_on_its_role(self):
        made = dm_report.made_kind
        self.assertEqual(made({"role": "Designer", "kind": "poster"}), "poster")
        self.assertEqual(made({"role": "Video Editor", "kind": "reel"}), "reel")
        self.assertEqual(made({"role": "All", "kind": "video"}), "video")
        self.assertEqual(made({"role": "Writer", "kind": "poster"}), "written")
        self.assertIsNone(made({"role": "Designer", "kind": "reel"}))
        self.assertIsNone(made({"role": None, "kind": None}))

    def test_details_behind_the_numbers(self):
        post = self.post("Detailed poster", True, format="Post")
        make_done_task(self.project, "Detail task", DESIGNER, self.day(5), self.day(5))
        make_spent_boost(
            self.project, post.name, self.day(1), self.day(10), 400, currency="INR"
        )

        details = dm_report.build((self.first, self.last, False))["details"]
        task = next(t for t in details["tasks"] if t["subject"] == "Detail task")
        self.assertEqual(task["users"], [DESIGNER])
        self.assertEqual(task["customer"], CUSTOMER)
        self.assertTrue(task["done"] and task["on_time"])
        self.assertEqual(task["due"], str(self.day(5)))
        self.assertIn(post.name, [p["name"] for p in details["posts"]])
        boost = next(b for b in details["boosts"] if b["post"] == post.name)
        self.assertEqual((boost["currency"], boost["spend"]), ("INR", 400))
        self.assertEqual(details["truncated"], [])

    def test_the_pdf_is_a_slide_deck(self):
        poster = self.post("Deck poster", True, format="Post")
        make_done_task(
            self.project,
            "Design the deck poster",
            DESIGNER,
            self.day(8),
            self.day(9),
            content_post=poster.name,
            content_role="Designer",
        )
        report = dm_report.build((self.first, self.last, False))
        html = render_deck(dm_report.dm_deck(report), "Digital Marketing")
        for heading in ("Content and leads", "Clients", "Team performance"):
            self.assertIn(heading, html)
        self.assertIn(CUSTOMER, html)
        designer = next(r for r in report["team"] if r["user"] == DESIGNER)
        self.assertIn(designer["name"], html)

    def test_the_pdf_carries_the_picked_clients_report(self):
        self.post("Client deck post", True)
        report = dm_report.build((self.first, self.last, False))
        deck = dm_report.dm_deck(report)
        own = len(deck.slides)
        client = client_report.build(CUSTOMER, self.first, self.last)
        deck.section(*client_report.client_heads(client, self.first, self.last))
        client_report.client_slides(deck, client, self.first, self.last)

        # the month's slides keep their head; the client's get the Client report's
        self.assertTrue(deck.slides[own - 1]["eyebrow"].startswith("Digital"))
        self.assertEqual(deck.slides[own]["kind"], "cover")
        self.assertEqual(deck.slides[own]["title"], CUSTOMER)
        self.assertTrue(
            all(CUSTOMER in s["eyebrow"] for s in deck.slides[own:]), deck.slides[own:]
        )
        html = render_deck(deck, "Digital Marketing")
        for heading in ("Team performance", "Highlights", "Content calendar"):
            self.assertIn(heading, html)

    def test_the_pdf_holds_only_the_picked_sections(self):
        self.post("Picked deck post", True)

        def deck(section):
            def export(**options):
                return dm_report.export_pdf(str(self.first)[:7], CUSTOMER, **options)

            with patch.object(dm_report.slides, "send_deck") as send:
                run_as_user(
                    HEAD, lambda: export(pages=pages_of(export, "cover", section))
                )
            return send.call_args.args[0]

        team = deck("team")
        self.assertEqual(team.slides[0]["hero"], [])
        self.assertEqual(
            {s["title"] for s in team.slides[1:]}, {"The team", "Team performance"}
        )
        # the picked client's own report comes with the clients
        titles = [s["title"] for s in deck("clients").slides]
        self.assertIn(CUSTOMER, titles)
        self.assertNotIn("The team", titles)

    def range_report(self, start: int, end: int) -> dict:
        """The report for days `start` to `end` of last month, as the head sees it."""
        return run_as_user(
            HEAD,
            lambda: dm_report.get_report(
                from_date=str(self.day(start)), to_date=str(self.day(end))
            ),
        )

    def test_a_custom_range_counts_its_own_days(self):
        make_content_package(CUSTOMER, [("Instagram", "Post", 4)], enabled=1)
        poster = self.post("Range poster", True, format="Post")
        make_spent_boost(
            self.project, poster.name, self.day(1), self.day(10), 1000, currency="INR"
        )
        report = self.range_report(1, 15)
        self.assertTrue(report["custom"])
        self.assertEqual(
            (report["first"], report["last"]), (str(self.day(1)), str(self.day(15)))
        )
        row = next(c for c in report["clients"] if c["customer"] == CUSTOMER)
        # 4 posts a month: a 15-day range's share is 2
        self.assertEqual((row["target"], row["published"]), (2, 1))
        self.assertEqual(row["ad_spend"], [{"currency": "INR", "amount": 1000}])

        # days 1-5: the post is on day 10, and half the boost's run
        early = self.range_report(1, 5)
        row = next(c for c in early["clients"] if c["customer"] == CUSTOMER)
        self.assertEqual(row["published"], 0)
        self.assertEqual(row["ad_spend"], [{"currency": "INR", "amount": 500}])

    def test_a_custom_range_is_set_against_as_many_days_before(self):
        first, last, custom = dm_report.report_period(
            None, str(self.day(1)), str(self.day(15))
        )
        self.assertTrue(custom)
        self.assertEqual(
            dm_report.previous_period(first, last, custom),
            (add_days(self.day(1), -15), add_days(self.day(1), -1)),
        )

    def test_a_custom_range_must_be_whole_and_in_order(self):
        for dates in (
            {"from_date": str(self.day(1))},
            {"from_date": str(self.day(5)), "to_date": str(self.day(1))},
        ):
            with self.assertRaises(frappe.ValidationError):
                run_as_user(HEAD, lambda dates=dates: dm_report.get_report(**dates))

    def test_the_pdf_follows_a_custom_range(self):
        self.post("Range deck post", True)
        start, end = str(self.day(1)), str(self.day(15))
        with patch.object(dm_report.slides, "send_deck") as send:
            run_as_user(
                HEAD,
                lambda: dm_report.export_pdf(
                    customer=CUSTOMER, from_date=start, to_date=end
                ),
            )
        deck, title, filename = send.call_args.args
        self.assertEqual(
            filename,
            f"digital-marketing-report-{start}-to-{end}-{frappe.scrub(CUSTOMER)}",
        )
        self.assertIn("in the previous period", render_deck(deck, title))
