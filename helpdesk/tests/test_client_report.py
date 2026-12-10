import json
from unittest.mock import patch

import frappe
from frappe.utils import add_days, getdate, today

from helpdesk.api import client_report
from helpdesk.integrations.meta import connect, insights
from helpdesk.test_utils import (
    create_customer,
    enable_meta_messages,
    make_content_post_due,
    make_content_project,
    make_daily_insight,
    make_insights_connection,
    make_meta_connection,
    make_post_insight,
    make_task,
    run_as_user,
)
from helpdesk.tests.test_meta_insights import (
    CUSTOMER,
    HEAD,
    MEMBER,
    OTHER,
    OUTSIDER,
    MetaInsightsCase,
)

# a client with calendar posts and no Meta connection
CALENDAR_ONLY = "Client Report Calendar Only"


class ClientReportCase(MetaInsightsCase):
    def setUp(self):
        super().setUp()
        make_insights_connection(self.project, customer=CUSTOMER)
        other = make_content_project(OTHER)
        make_meta_connection(other, instagram=False, facebook_page_name="Other Page")
        self.first = getdate(add_days(today(), -14))
        self.last = getdate(add_days(today(), -8))
        for i in range(7):
            make_daily_insight(
                self.project,
                "Facebook",
                add_days(self.first, i),
                reach=100,
                views=200,
                engagements=10,
                follows=3,
                unfollows=1,
            )
            # the week before, for the comparison
            make_daily_insight(
                self.project, "Facebook", add_days(self.first, i - 7), reach=50
            )
            make_daily_insight(
                self.project,
                "Instagram",
                add_days(self.first, i),
                reach=300,
                profile_visits=5,
                link_clicks=2,
            )
        frappe.db.set_value(
            insights.DAILY, f"{self.project}-Facebook-{self.last}", "followers", 900
        )
        make_post_insight(
            self.project,
            "Instagram",
            "m-1",
            f"{self.first} 10:00:00",
            kind="Reel",
            reach=400,
            views=1000,
            reactions=30,
            saves=4,
            interactions=40,
        )
        make_post_insight(
            self.project,
            "Facebook",
            "p-1",
            f"{self.first} 12:00:00",
            kind="Image",
            reach=100,
            reactions=15,
            comments=3,
            interactions=20,
        )

    def report(self, user=HEAD, customer=CUSTOMER, first=None, last=None):
        return run_as_user(
            user,
            lambda: client_report.get_client_report(
                str(first or self.first), str(last or self.last), customer
            ),
        )


class TestSocial(ClientReportCase):
    def test_totals_compare_with_the_period_before(self):
        social = self.report()["report"]["social"]
        facebook, instagram = social["platforms"]
        self.assertEqual(facebook["platform"], "Facebook")
        self.assertEqual(facebook["current"]["reach"], 700)
        self.assertEqual(facebook["previous"]["reach"], 350)
        self.assertEqual(facebook["current"]["net_follows"], 14)
        self.assertEqual(facebook["followers"], 900)
        self.assertEqual(
            (
                instagram["current"]["profile_visits"],
                instagram["current"]["link_clicks"],
            ),
            (35, 14),
        )
        self.assertEqual(social["days"][0], str(self.first))
        self.assertEqual(social["series"]["Facebook"]["reach"], [100] * 7)

    def test_content_posts_and_kinds(self):
        social = self.report()["report"]["social"]
        self.assertEqual(
            [p["name"] for p in social["posts"]], ["Instagram-m-1", "Facebook-p-1"]
        )
        self.assertEqual(
            social["content"],
            {
                "posts": 2,
                "videos": 1,
                "video_views": 1000,
                "likes": 45,
                "comments": 3,
                "shares": 0,
                "saves": 4,
            },
        )
        self.assertEqual(social["kinds"][0]["kind"], "Reel")
        # (40 + 20) interactions over (400 + 100) reached
        self.assertEqual(social["engagement_rate"], 12.0)
        # two posts: the top list already shows them all
        self.assertEqual(social["lowest"], [])

    def test_lowest_posts_once_there_are_enough(self):
        for i in range(5):
            make_post_insight(
                self.project,
                "Facebook",
                f"low-{i}",
                f"{self.first} 15:0{i}:00",
                reach=10 + i,
            )
        lowest = self.report()["report"]["social"]["lowest"]
        self.assertEqual(
            [p["name"] for p in lowest], [f"Facebook-low-{i}" for i in range(5)]
        )

    def test_numbers_meta_cannot_give_say_why(self):
        social = self.report()["report"]["social"]
        self.assertIn("Views replace them", social["unavailable"]["impressions"])
        self.assertNotIn("profile_visits", social["unavailable"])

        # Instagram refused profile views: N/A there, Facebook still counts
        frappe.db.set_value(
            connect.CONNECTION,
            self.project,
            "insights_unavailable",
            json.dumps(["profile_views"]),
        )
        social = self.report()["report"]["social"]
        facebook, instagram = social["platforms"]
        self.assertIn("didn't give", instagram["unavailable"]["profile_visits"])
        self.assertNotIn("profile_visits", facebook["unavailable"])
        self.assertNotIn("profile_visits", social["unavailable"])

        # both refused: the number itself is N/A
        frappe.db.set_value(
            connect.CONNECTION,
            self.project,
            "insights_unavailable",
            json.dumps(["profile_views", "page_views_total"]),
        )
        unavailable = self.report()["report"]["social"]["unavailable"]
        self.assertIn("didn't give", unavailable["profile_visits"])
        self.assertNotIn("link_clicks", unavailable)

    def test_without_instagram_facebook_gives_profile_visits(self):
        social = self.report(customer=OTHER)["report"]["social"]
        self.assertNotIn("profile_visits", social["unavailable"])
        self.assertEqual([p["platform"] for p in social["platforms"]], ["Facebook"])

    def test_the_delivery_report_sections(self):
        social = self.report()["report"]["social"]
        self.assertEqual(
            [p["name"] for p in social["by_engagement"]],
            ["Instagram-m-1", "Facebook-p-1"],
        )
        # interactions per person reached, by platform and kind of post
        self.assertEqual(
            [(f["platform"], f["kind"], f["rate"]) for f in social["formats"]],
            [("Facebook", "Image", 20.0), ("Instagram", "Reel", 10.0)],
        )
        weekday = getdate(self.first).weekday()
        self.assertEqual(
            [
                (s["weekday"], s["slot"], s["rate"])
                for s in social["best_times"]["slots"]
            ],
            [(weekday, 3, 10.0), (weekday, 4, 20.0)],
        )
        self.assertEqual(social["series"]["Facebook"]["follows"], [3] * 7)

    def test_the_audience_is_instagram_only(self):
        social = self.report()["report"]["social"]
        self.assertIn("Facebook", social["audience_unavailable"])
        self.assertIn("100 followers", social["audience_unavailable"]["Instagram"])
        frappe.db.set_value(
            connect.CONNECTION,
            self.project,
            "audience",
            json.dumps({"Instagram": {"age": {"25-34": 120}}}),
        )
        social = self.report()["report"]["social"]
        self.assertEqual(social["audience"], {"Instagram": {"age": {"25-34": 120}}})
        self.assertNotIn("Instagram", social["audience_unavailable"])

    def test_messages_say_why_they_are_missing(self):
        def reason():
            return self.report()["report"]["social"]["unavailable"].get("messages")

        self.assertIn("switched off", reason())
        enable_meta_messages()
        self.assertIn("Connect Meta again", reason())
        frappe.db.set_value(connect.CONNECTION, self.project, "messages_allowed", 1)
        self.assertIsNone(reason())

    def test_instagram_follows_count_from_100_followers(self):
        frappe.db.set_value(
            insights.DAILY, f"{self.project}-Instagram-{self.last}", "followers", 80
        )
        instagram = self.report()["report"]["social"]["platforms"][1]
        self.assertFalse(instagram["follows_counted"])

    def test_a_period_still_running_compares_as_many_days(self):
        # this week so far: two days with numbers, against the two days before them
        first = getdate(add_days(today(), -2))
        for i in range(-2, 2):
            make_daily_insight(
                self.project, "Facebook", add_days(first, i), reach=10, views=1
            )
        social = self.report(first=first, last=add_days(first, 6))["report"]["social"]
        facebook = social["platforms"][0]
        self.assertEqual(facebook["current"]["reach"], 20)
        self.assertEqual(facebook["previous"]["reach"], 20)

    def test_highlights_say_what_changed(self):
        texts = [h["text"] for h in self.report()["report"]["highlights"]]
        # Instagram has no numbers the week before, so only Facebook is compared
        self.assertIn("Reach up 100% on the period before.", texts)
        self.assertIn("New followers: 14.", texts)
        self.assertTrue(any(t.startswith("Best post:") for t in texts))


class TestCalendar(ClientReportCase):
    def setUp(self):
        super().setUp()
        create_customer(CALENDAR_ONLY)
        self.missed = make_content_post_due(
            "Missed post", CALENDAR_ONLY, -2, task_mode="No tasks"
        )
        self.waiting = make_content_post_due(
            "Waiting post", CALENDAR_ONLY, 1, task_mode="No tasks"
        )
        frappe.db.set_value(
            "HD Content Post", self.waiting.name, "status", "Client Review"
        )
        project = make_content_project(CALENDAR_ONLY)
        make_task(
            project,
            "Write the missed post",
            exp_end_date=add_days(today(), -3),
            content_post=self.missed.name,
        )

    def calendar_report(self):
        return self.report(
            customer=CALENDAR_ONLY,
            first=add_days(today(), -7),
            last=add_days(today(), 7),
        )["report"]

    def test_a_client_without_meta_gets_the_calendar(self):
        report = self.calendar_report()
        self.assertIsNone(report["social"])
        calendar = report["calendar"]
        self.assertEqual(
            (calendar["summary"]["posts"], calendar["summary"]["missed"]), (2, 1)
        )
        self.assertEqual(calendar["approvals"]["with_client"], 1)
        self.assertEqual(calendar["approvals"]["in_production"], 1)
        self.assertEqual(calendar["tasks"], {"pending": 1, "overdue": 1})

    def test_highlights_name_what_needs_doing(self):
        texts = [h["text"] for h in self.calendar_report()["highlights"]]
        self.assertIn("Posts that missed their planned day: 1.", texts)
        self.assertIn("Posts waiting on the client's approval: 1.", texts)
        self.assertIn("Overdue tasks: 1.", texts)


class TestAccess(ClientReportCase):
    def test_the_content_team_sees_only_their_clients(self):
        clients = [c["customer"] for c in self.report(MEMBER)["clients"]]
        self.assertEqual(clients, [CUSTOMER])
        head_clients = {c["customer"]: c["accounts"] for c in self.report()["clients"]}
        self.assertEqual(head_clients[CUSTOMER], 1)
        self.assertIn(OTHER, head_clients)
        self.assertRaises(frappe.PermissionError, self.report, MEMBER, OTHER)
        self.assertRaises(frappe.PermissionError, self.report, OUTSIDER)
        self.assertEqual(self.report(OUTSIDER, customer=None)["clients"], [])

    def test_pdf_download(self):
        with patch("shutil.which", return_value=None):
            run_as_user(
                HEAD,
                lambda: client_report.export_pdf(
                    CUSTOMER, str(self.first), str(self.last)
                ),
            )
        html = frappe.response.filecontent
        for text in ("Client report", "Daily reach on Facebook", "Content calendar"):
            self.assertIn(text, html)
        self.assertTrue(frappe.response.filename.endswith(".html"))

    def test_delivery_report_pdf(self):
        frappe.db.set_value(
            connect.CONNECTION,
            self.project,
            "audience",
            json.dumps({"Instagram": {"gender": {"F": 30, "M": 10}}}),
        )
        with patch("shutil.which", return_value=None):
            run_as_user(
                HEAD,
                lambda: client_report.export_delivery_pdf(
                    CUSTOMER, str(self.first), str(self.last)
                ),
            )
        html = frappe.response.filecontent
        for text in (
            "Delivery report",
            "The accounts reached 2,800 people",
            "Daily reach on Instagram",
            "New followers per week",
            "Engagement rate by post format",
            "What people did",
            "Profile actions",
            "Best time to post",
            "Women",
            "75%",
            "Top posts",
            "Metric definitions",
        ):
            self.assertIn(text, html)
        # the calendar is the Client report's, not this one's
        self.assertNotIn("Content calendar", html)
        self.assertTrue(frappe.response.filename.startswith("delivery-report-"))

    def test_delivery_report_pdf_follows_the_same_check(self):
        self.assertRaises(
            frappe.PermissionError,
            run_as_user,
            MEMBER,
            lambda: client_report.export_delivery_pdf(
                OTHER, str(self.first), str(self.last)
            ),
        )

    def test_the_pdf_follows_the_same_check(self):
        self.assertRaises(
            frappe.PermissionError,
            run_as_user,
            MEMBER,
            lambda: client_report.export_pdf(OTHER, str(self.first), str(self.last)),
        )

    def test_a_long_period_is_refused(self):
        self.assertRaises(
            frappe.ValidationError,
            client_report.get_client_report,
            "2025-01-01",
            "2026-06-01",
        )
