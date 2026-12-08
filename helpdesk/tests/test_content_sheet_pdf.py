"""The Content Calendar's Sheet as a PDF: the period's posts under the Sheet's filters,
with the Sheet's columns. See docs/content-calendar.md "Sheet: PDF"."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, get_first_day, get_last_day, getdate, nowdate

from helpdesk import content_sheet_report as report
from helpdesk.api.content_board import export_sheet_pdf
from helpdesk.content_team import DM_EMPLOYEE_ROLE, ensure_role
from helpdesk.test_utils import (
    create_customer,
    hold_commits,
    make_content_post,
    make_content_project,
    make_content_user,
    make_tasky_user,
    run_as_user,
)

CUSTOMER = "Avera IoT Sheet PDF"
OTHER = "PrintagX Sheet PDF"
WRITER = ("writer@content-sheet-pdf.example", "Ajmal Rahman")
DESIGNER = ("designer@content-sheet-pdf.example", "Jasir Ali")
OUTSIDER = ("dev@content-sheet-pdf.example", "Rahul Nair")


class TestContentSheetPdf(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        ensure_role()
        for customer in (CUSTOMER, OTHER):
            create_customer(customer)
            make_content_project(customer)
        make_content_user(*WRITER, DM_EMPLOYEE_ROLE)
        make_content_user(*DESIGNER, DM_EMPLOYEE_ROLE)
        make_tasky_user(*OUTSIDER)

        today = getdate(nowdate())
        self.start, self.end = add_days(today, -3), add_days(today, 3)
        self.missed = make_content_post(
            "Funny video\nemployee working",
            CUSTOMER,
            status="Drafting",
            format="Video",
            publish_on=f"{add_days(today, -1)} 17:30:00",
            platforms="Instagram, Facebook",
            writer=WRITER[0],
            designer=DESIGNER[0],
            concept="Team at their desks, laughing",
            caption="<p>Line one<br>Line two</p><p>Tom &amp; Jerry</p>",
        ).name
        self.awaiting = make_content_post(
            "Revenue and profit",
            OTHER,
            status="Drafting",
            publish_on=f"{add_days(today, 2)} 19:15:00",
            writer=WRITER[0],
        ).name
        frappe.db.set_value("HD Content Post", self.awaiting, "status", "Client Review")
        self.cancelled = make_content_post(
            "Dropped idea", CUSTOMER, publish_on=f"{add_days(today, 1)} 10:00:00"
        ).name
        frappe.db.set_value("HD Content Post", self.cancelled, "status", "Cancelled")
        # outside the dates
        self.later = make_content_post(
            "Next month", CUSTOMER, publish_on=f"{add_days(today, 20)} 10:00:00"
        ).name

    def rows(self, **filters):
        return {
            r["name"]: r for r in report.build(self.start, self.end, **filters)["rows"]
        }

    def test_the_rows_are_the_sheets(self):
        built = report.build(self.start, self.end)
        rows = {r["name"]: r for r in built["rows"]}
        # the dates' posts, oldest first; cancelled ones only when asked for
        self.assertEqual(list(rows)[:2], [self.missed, self.awaiting])
        self.assertNotIn(self.cancelled, rows)
        self.assertNotIn(self.later, rows)
        missed = rows[self.missed]
        # the content plan's columns: number, date, type, status, concept, copy
        self.assertEqual(missed["number"], 1)
        self.assertEqual(
            missed["date"], add_days(getdate(nowdate()), -1).strftime("%d/%m/%y")
        )
        self.assertTrue(missed["time"].endswith("5:30 PM"))
        self.assertEqual((missed["format"], missed["client"]), ("Video", CUSTOMER))
        self.assertTrue(missed["missed"])
        self.assertEqual(missed["concept"], "Team at their desks, laughing")
        self.assertEqual(missed["copy_text"], "Funny video\nemployee working")
        self.assertEqual(missed["sub_copy"], "Line one\nLine two\nTom & Jerry")
        awaiting = rows[self.awaiting]
        self.assertFalse(awaiting["missed"])
        self.assertEqual(awaiting["approval"], "awaiting")
        self.assertTrue(built["with_customer"])
        self.assertEqual(built["counts"]["missed"], 1)
        self.assertEqual(built["counts"]["awaiting"], 1)

    def test_the_filters_are_the_sheets(self):
        self.assertEqual(list(self.rows(customer=OTHER)), [self.awaiting])
        self.assertFalse(
            report.build(self.start, self.end, customer=OTHER)["with_customer"]
        )
        self.assertIn(self.cancelled, self.rows(status="Cancelled"))
        self.assertEqual(list(self.rows(channel="Facebook")), [self.missed])
        # anyone on any role
        self.assertEqual(list(self.rows(person=DESIGNER[0])), [self.missed])
        self.assertEqual(set(self.rows(person=WRITER[0])), {self.missed, self.awaiting})
        text = report.build(self.start, self.end, customer=OTHER, person=WRITER[0])[
            "filters"
        ]
        self.assertIn(OTHER, text)
        self.assertIn(WRITER[1], text)

    def test_only_posts_the_person_may_read(self):
        self.assertEqual(
            run_as_user(
                OUTSIDER[0], lambda: report.build(self.start, self.end)["rows"]
            ),
            [],
        )

    def test_dates_are_checked(self):
        for start, end in (
            (None, self.end),
            (self.end, self.start),
            (self.start, add_days(self.start, 31)),
        ):
            self.assertRaises(frappe.ValidationError, report.build, start, end)

    def test_the_period_in_words(self):
        first = get_first_day(nowdate())
        self.assertEqual(
            report.period_text(first, getdate(get_last_day(first))),
            first.strftime("%B %Y"),
        )
        self.assertEqual(
            report.period_text(getdate("2026-11-23"), getdate("2026-11-29")),
            "23 – 29 Nov 2026",
        )
        self.assertEqual(
            report.period_text(getdate("2026-11-30"), getdate("2026-12-06")),
            "30 Nov – 06 Dec 2026",
        )
        self.assertEqual(
            report.period_text(getdate("2026-11-30"), getdate("2026-11-30")),
            "Mon 30 Nov 2026",
        )

    def test_a_long_post_goes_on_in_rows_of_its_own(self):
        # one row taller than the page prints under the repeated headings
        sentence = "A hand places a gift box behind the owner. "
        long = (sentence * 60).strip()
        row = {"concept": "Gift reveal", "copy_text": long, "sub_copy": "(Hook)"}
        lines = report.lines_of(row)
        self.assertGreater(len(lines), 3)
        self.assertEqual(lines[0]["concept"], "Gift reveal")
        self.assertIsNone(lines[1]["concept"])
        pieces = [line["piece"] for line in lines]
        self.assertTrue(
            all(len(p["text"]) <= report.PIECE_CHARS for p in pieces), pieces
        )
        self.assertTrue(all(p["text"].endswith(".") for p in pieces[:-1]))
        self.assertEqual(" ".join(p["text"] for p in pieces[:-1]), long)
        self.assertEqual(pieces[-1], {"text": "(Hook)", "sub": True, "label": True})
        empty = {"concept": "", "copy_text": "", "sub_copy": ""}
        self.assertEqual(report.lines_of(empty), [{}])

    def test_the_pdf_lists_the_posts(self):
        # without wkhtmltopdf the same page comes back ready to print
        with patch("shutil.which", return_value=None):
            export_sheet_pdf(str(self.start), str(self.end))
        html = frappe.response.filecontent
        self.assertIn("Content Calendar", html)
        self.assertIn("Funny video<br />employee working", html)
        self.assertIn("Team at their desks, laughing", html)
        self.assertIn("Tom &amp; Jerry", html)
        self.assertIn("Missed", html)
        self.assertIn("Awaiting client", html)
        self.assertNotIn("Dropped idea", html)
        self.assertTrue(
            frappe.response.filename.startswith(f"content-calendar-{self.start}")
        )
