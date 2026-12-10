# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, getdate, now_datetime

from helpdesk.helpdesk.report.content_delivery.content_delivery import (
    execute,
    health_key,
    percent,
    round_half_up,
)
from helpdesk.test_utils import create_customer, hold_commits, make_content_post

CUSTOMER = "Al Noor Trading LLC"


def report_row(**values) -> dict:
    """A report row with every count at zero, overridden by `values`."""
    keys = (
        "planned",
        "published",
        "on_time",
        "late",
        "overdue",
        "upcoming",
        "awaiting_client",
        "planning",
        "review",
        "ready",
        "approval_count",
    )
    return {
        **dict.fromkeys(keys, 0),
        "promised": None,
        "on_time_pct": None,
        "approval_hours": 0,
        "avg_approval_hours": None,
        **values,
    }


class TestDeliveryMath(FrappeTestCase):
    """The report rounds the way the page did."""

    def test_rounds_half_up_like_the_page(self):
        self.assertEqual(round_half_up(12.5), 13)
        self.assertEqual(round_half_up(2.5), 3)
        self.assertEqual(round_half_up(66.66), 67)
        self.assertEqual(round_half_up(1.25, 1), 1.3)
        # the page's Math.round((h / n) * 10) / 10 gives 926 here, so must this
        self.assertEqual(round_half_up(925.9499999999999, 1), 926.0)
        # whole percents, as the page shows them
        self.assertEqual(percent(2, 3), 67)
        self.assertEqual(percent(1, 8), 13)
        self.assertIsNone(percent(1, 0))

    def test_health_key_does_not_depend_on_the_language(self):
        self.assertEqual(health_key(report_row(planned=2, upcoming=2)), "nothing-due")
        self.assertEqual(health_key(report_row(planned=4, overdue=2)), "behind")
        self.assertEqual(
            health_key(
                report_row(
                    planned=4, overdue=1, published=3, on_time=3, on_time_pct=100
                )
            ),
            "at-risk",
        )
        self.assertEqual(
            health_key(report_row(planned=4, published=4, on_time=4, on_time_pct=100)),
            "on-track",
        )


class TestContentDelivery(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        create_customer(CUSTOMER)

    def test_counts_per_customer(self):
        today = now_datetime()
        on_time = make_content_post(
            "On time",
            CUSTOMER,
            status="Approved",
            publish_on=add_to_date(today, minutes=1),
        )
        on_time.status = "Published"
        on_time.published_url = "https://instagram.com/p/1"
        on_time.save()
        make_content_post(
            "Late", CUSTOMER, status="Drafting", publish_on=add_to_date(today, hours=-2)
        )
        waiting = make_content_post(
            "Waiting",
            CUSTOMER,
            status="Client Review",
            publish_on=add_to_date(today, hours=5),
        )
        waiting.db_set(
            {
                "sent_for_approval_on": add_to_date(today, hours=-10),
                "client_decided_on": add_to_date(today, hours=-4),
            }
        )

        _columns, rows, _msg, chart = execute(
            {
                "from_date": getdate(add_to_date(today, days=-1)),
                "to_date": getdate(add_to_date(today, days=1)),
                "customer": CUSTOMER,
            }
        )

        row = rows[0]
        self.assertEqual(row["customer"], CUSTOMER)
        self.assertEqual(row["planned"], 3)
        self.assertEqual(row["published"], 1)
        self.assertEqual(row["on_time"], 1)
        self.assertEqual(row["on_time_pct"], 100)
        self.assertEqual(row["awaiting_client"], 1)
        self.assertEqual(row["avg_approval_hours"], 6.0)
        self.assertGreaterEqual(row["overdue"], 1)
        # every post lands in exactly one delivery segment and one stage
        self.assertEqual(
            row["on_time"] + row["late"] + row["overdue"] + row["upcoming"],
            row["planned"],
        )
        self.assertEqual(sum(row["stages"].values()), row["planned"])
        self.assertEqual(row["stages"]["published"], 1)
        self.assertEqual(row["stages"]["review"], 1)
        self.assertEqual(chart["type"], "bar")
