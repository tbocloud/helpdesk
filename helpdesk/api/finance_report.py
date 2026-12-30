"""The Finance department's monthly report (docs/finance-monthly-report.md): the month's
quotations, invoices, collections, receivables, payroll, expenses, payables and cash, against
the month before, with a review written from the numbers and a PDF.

The figures live on the ERP site: TBO Smart's `hub_reports.get_finance_report` reads them as
the signed-in person, and that site decides who sees them (finance users) and who sees
salaries. The hub adds the month before, the status counts and the review. A figure the ERP
site doesn't give is never shown as 0: `UNAVAILABLE` names it and says why."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import date_diff, flt, fmt_money, formatdate

from helpdesk import report_slides as slides
from helpdesk.api.dm_report import (
    DAYS_IN_A_MONTH,
    offered_months,
    period_label,
    previous_period,
    report_period,
)
from helpdesk.company_roles import ticked
from helpdesk.divisions import DIVISION, active_division, divisions_on
from helpdesk.integrations.crm.leads import call_if_deployed, call_many
from helpdesk.tasky.permissions import is_tasky_admin

# the hub opens the page for these; the ERP site still decides who sees amounts
FINANCE_ROLES = ("Agent Manager", "Accounts Manager", "Accounts User")
FINANCE_API = "tbo_smart.api.hub_reports"
OLDER_ERP = "The Finance report needs the latest TBO Smart on the ERP site."
PICK_COMPANY = "Each company keeps its own accounts, in its own currency. Pick a company to see its finance figures."
NOT_ALLOWED = "The ERP site only shows its accounts to finance users. Ask its admin to check your roles there."

# the report's sections, as on the page; a download can hold just some of them
SECTIONS = ("summary", "receivables", "billing", "costs", "cash", "review")
# the ERP site's ageing buckets (tbo_smart.api.finance.receivables.BUCKETS), oldest last
BUCKETS = ("not_due", "0_30", "31_60", "61_90", "90_plus")
OVERDUE_BUCKETS = BUCKETS[1:]
LATE_BUCKETS = ("61_90", "90_plus")
# how worrying money that late is; the rest is danger
BUCKET_TONES = {"not_due": "success", "0_30": "info", "31_60": "warning"}
# ERPNext's Quotation and Sales Invoice statuses, grouped as the report counts them
QUOTATION_GROUPS = {
    "accepted": ("Ordered", "Partially Ordered"),
    "pending": ("Draft", "Open", "Replied"),
    "lost": ("Lost", "Expired", "Cancelled"),
}
INVOICE_GROUPS = {
    "paid": ("Paid",),
    "partly_paid": ("Partly Paid", "Partly Paid and Discounted"),
    "unpaid": ("Unpaid", "Unpaid and Discounted", "Overdue", "Overdue and Discounted"),
    "credit": ("Return", "Credit Note Issued", "Cancelled"),
}
# the review's thresholds
LOW_COLLECTION_PCT = 60
LATE_SHARE_PCT = 20
FOLLOW_UPS = 5

UNAVAILABLE = {
    "other_income": _(
        "The ERP site doesn't split other income from customer receipts yet."
    ),
    "proforma": _(
        "Proforma and advance invoices aren't kept apart from invoices on the ERP site."
    ),
    "follow_up": _(
        "Follow-up dates and remarks stay on the ERP site's receivables page."
    ),
    "payroll_by_project": _(
        "Salaries aren't allocated to clients or projects on the ERP site; the HR report costs projects from timesheets."
    ),
    "statutory": _("Statutory deductions aren't read from the ERP site yet."),
    "expense_rows": _(
        "Single expenses with their vendors and receipts stay on the ERP site; the report adds them up by category."
    ),
    "cash_breakdown": _(
        "The ERP site gives the month's inflow and outflow, not what each payment was for."
    ),
    "next_month": _("Collections expected next month show in next month's report."),
}


# ----------------------------------------------------------------- who sees it --


def can_see_report(user: str | None = None) -> bool:
    """Admins, accounts users and whoever's company role ticks it. The ERP site still
    answers each person only what their account there may read."""
    user = user or frappe.session.user
    return (
        is_tasky_admin(user)
        or bool(set(FINANCE_ROLES) & set(frappe.get_roles(user)))
        or ticked("finance-report", user=user)
    )


def require_access():
    if not can_see_report():
        frappe.throw(
            _(
                "Only admins, Agent Managers and accounts users can see the Finance report."
            ),
            frappe.PermissionError,
        )


# -------------------------------------------------------------------- endpoints --


@frappe.whitelist()
def get_report(
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict:
    """The month's report (`month` is "2026-12"; this month when not given), or the
    days from `from_date` to `to_date` when both are given. `available` is false, with
    a `message`, on an older ERP site and on "All companies"."""
    require_access()
    return build(report_period(month, from_date, to_date))


@frappe.whitelist()
def export_pdf(
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    sections: str | None = None,
):
    """The same report as a PDF, for the same period, so it matches the page.
    `sections` ("summary,cash") keeps to those."""
    require_access()
    picked = slides.read_sections(sections, SECTIONS)
    report = build(report_period(month, from_date, to_date))
    if not report["available"]:
        frappe.throw(report["message"])
    period = (
        f"{report['first']}-to-{report['last']}"
        if report["custom"]
        else report["month"]
    )
    slides.send_deck(
        finance_deck(report, picked),
        _("Finance monthly report"),
        f"finance-report-{period}",
    )


# ---------------------------------------------------------------------- the report --


def fetch(first, last) -> dict | None:
    """The ERP site's figures for a month or a range, or None when its TBO Smart is
    older."""
    return call_if_deployed(
        "get_finance_report",
        api=FINANCE_API,
        permission_message=_(NOT_ALLOWED),
        from_date=str(first),
        to_date=str(last),
    )


def build(period: tuple) -> dict:
    """The report for `period` (report_period's first day, last day and custom)."""
    first, last, custom = period
    previous_first, previous_last = previous_period(first, last, custom)
    base = {
        "month": str(first)[:7],
        "custom": custom,
        "first": str(first),
        "last": str(last),
        "label": period_label(first, last, custom),
        "previous_label": period_label(previous_first, previous_last, custom),
        "months": offered_months(),
        "unavailable": UNAVAILABLE,
        **scope(),
    }
    if base["all_divisions"]:
        # the ERP site would answer for its default company: the group, with no accounts
        return {**base, "available": False, "message": _(PICK_COMPANY)}
    # both periods at once; one that failed is asked again on its own, to say why
    current, previous = call_many(
        "get_finance_report",
        [
            {"from_date": str(first), "to_date": str(last)},
            {"from_date": str(previous_first), "to_date": str(previous_last)},
        ],
        api=FINANCE_API,
    )
    current = current or fetch(first, last)
    if current is None:
        return {**base, "available": False, "message": _(OLDER_ERP)}
    if custom:
        scale_budgets(current, first, last)
    previous = previous or fetch(previous_first, previous_last) or {}
    return {
        **base,
        **current,
        "available": True,
        "previous": previous.get("summary") or {},
        "quotation_counts": grouped(current["quotations"], QUOTATION_GROUPS),
        "invoice_counts": grouped(current["invoices"], INVOICE_GROUPS),
        "review": review(current, previous.get("summary") or {}),
    }


def scale_budgets(data: dict, first, last):
    """The ERP site sends each category's budget for a month (a twelfth of the year's):
    a custom range gets its share of it, by days."""
    share = (date_diff(last, first) + 1) / DAYS_IN_A_MONTH
    for category in (data.get("expenses") or {}).get("by_category") or []:
        if category.get("budget") is not None:
            category["budget"] = round(flt(category["budget"]) * share, 2)


def scope() -> dict:
    """Which company the page is shown in: the active one's name (`division`), and
    `all_divisions` on "All companies", where there is no report: each company keeps its
    own books, in its own currency (docs/companies.md)."""
    division = active_division()
    return {
        "division": frappe.db.get_value(DIVISION, division, "division_name")
        if division
        else None,
        "all_divisions": not division and divisions_on(),
    }


def grouped(rows: list[dict], groups: dict) -> dict:
    """{group: {count, amount}} of quotations or invoices by status, plus `all`; each
    row is given its `group` (None for a status no group counts), for the page to list."""
    counts = {key: {"count": 0, "amount": 0.0} for key in (*groups, "all")}
    for row in rows:
        row["group"] = next(
            (k for k, statuses in groups.items() if row.get("status") in statuses), None
        )
        for key in ("all", row["group"]):
            if key:
                counts[key]["count"] += 1
                counts[key]["amount"] += flt(row.get("grand_total"))
    return counts


def client_name(row: dict) -> str:
    """The client's name; its ID from an ERP site older than TBO Smart v1.39.1."""
    return row.get("customer_name") or row["customer"]


def named(row: dict, key: str) -> dict:
    """A slide table's cell for a client or supplier (`key`): its name, with the ID under
    it; the ID alone from an ERP site older than TBO Smart v1.39.1."""
    name = row.get(f"{key}_name") or row[key]
    return {key: name, f"_sub_{key}": row[key] if name != row[key] else None}


def pct(part, whole) -> int | None:
    return round(flt(part) * 100 / flt(whole)) if flt(whole) else None


def money(amount, currency) -> str:
    return fmt_money(flt(amount), currency=currency)


def overdue(row: dict, buckets=OVERDUE_BUCKETS) -> float:
    return sum(flt((row.get("buckets") or {}).get(key)) for key in buckets)


def budget_variance(categories: list[dict]) -> tuple[float, float] | None:
    """(actual, budget) of the categories that have a budget; None when none has."""
    budgeted = [c for c in categories if c.get("budget") is not None]
    if not budgeted:
        return None
    return sum(flt(c["amount"]) for c in budgeted), sum(
        flt(c["budget"]) for c in budgeted
    )


def review(data: dict, before: dict) -> list[dict]:
    """Section 9 as a report: four summaries, each its figures this month and last month
    (`before` is last month's summary), a tone only where the colour says how it went,
    and a note only where a risk or next month's step needs saying. Every row names
    the `drill` the page opens behind it (None when there are no rows to show)."""
    s = data["summary"]
    m = lambda amount: money(amount, data["currency"])  # noqa: E731

    def row(drill, label, now, then=None, text=m, tone=None):
        return {
            "drill": drill,
            "label": label,
            "value": "—" if now is None else text(now),
            "previous": None if then is None else text(then),
            "tone": tone,
        }

    def percent(value):
        return f"{value}%"

    owing = [r for r in data["receivables"] if flt(r["outstanding"]) > 0]
    late = [r for r in owing if overdue(r, LATE_BUCKETS) > 0]
    follow_ups = sorted(
        (r for r in owing if overdue(r) > 0), key=lambda r: -overdue(r)
    )[:FOLLOW_UPS]
    collected_pct = pct(s["collected"], s["invoiced"])
    late_share = pct(
        sum(overdue(r, ("90_plus",)) for r in data["receivables"]), s["outstanding"]
    )
    variance = budget_variance(data["expenses"]["by_category"])
    cash = data["cash_flow"]
    suppliers = defaultdict(float)
    for bill in data["payables"]:
        suppliers[bill["supplier"]] += flt(bill["outstanding"])

    low_collection = collected_pct is not None and collected_pct < LOW_COLLECTION_PCT
    revenue = {
        "key": "revenue",
        "title": _("Revenue and collections"),
        "rows": [
            row(
                "invoices", _("Revenue invoiced"), s["invoiced"], before.get("invoiced")
            ),
            row(
                "invoices",
                _("Invoices raised"),
                s["invoices"],
                before.get("invoices"),
                str,
            ),
            row("collected", _("Collected"), s["collected"], before.get("collected")),
            row(
                "collected",
                _("Collected of the period's invoicing"),
                collected_pct,
                pct(before.get("collected"), before.get("invoiced")),
                percent,
                "danger" if low_collection else None,
            ),
            row(None, _("Advances received"), s["advances"], before.get("advances")),
        ],
        "note": _("Only {0}% of the period's invoicing was collected.").format(
            collected_pct
        )
        if low_collection
        else None,
    }
    receivables = {
        "key": "receivables",
        "title": _("Receivables"),
        "rows": [
            row(
                "outstanding",
                _("Owed by clients"),
                s["outstanding"],
                before.get("outstanding"),
            ),
            row("outstanding", _("Clients owing"), len(owing), text=str),
            row(
                "late",
                _("Clients more than 60 days overdue"),
                len(late),
                text=str,
                tone="danger" if late else None,
            ),
            row(
                "very_late",
                _("Owed for more than 90 days"),
                late_share,
                text=percent,
                tone="danger"
                if late_share is not None and late_share >= LATE_SHARE_PCT
                else None,
            ),
            row(
                "expected",
                _("Expected to come in"),
                s["expected_collections"],
                before.get("expected_collections"),
            ),
        ],
        "note": _("Follow up with: {0}.").format(
            ", ".join(
                _("{0} ({1} overdue)").format(client_name(r), m(overdue(r)))
                for r in follow_ups
            )
        )
        if follow_ups
        else None,
    }
    over_budget = variance is not None and variance[0] > variance[1]
    spending = {
        "key": "spending",
        "title": _("Payroll, expenses and payables"),
        "rows": [
            row("payroll", _("Payroll"), s["payroll"], before.get("payroll")),
            row("expenses", _("Expenses"), s["expenses"], before.get("expenses")),
            row(
                "expenses",
                _("Against budget"),
                None
                if variance is None
                else (
                    _("{0} over").format(m(variance[0] - variance[1]))
                    if over_budget
                    else _("{0} under").format(m(variance[1] - variance[0]))
                ),
                text=str,
                tone=None
                if variance is None
                else ("danger" if over_budget else "success"),
            ),
            row(
                "payables",
                _("Owed to suppliers"),
                s["payables"],
                before.get("payables"),
            ),
            row(
                "payables", _("Supplier bills waiting"), len(data["payables"]), text=str
            ),
        ],
        "note": _("To pay next: {0} across {1} suppliers.").format(
            m(sum(suppliers.values())), len(suppliers)
        )
        if suppliers
        else None,
    }
    position = {
        "key": "cash",
        "title": _("Cash position"),
        "rows": [
            row(
                "accounts",
                _("Opening balance"),
                s["opening_balance"],
                before.get("opening_balance"),
            ),
            row("accounts", _("Cash in"), cash["inflow"]),
            row("accounts", _("Cash out"), cash["outflow"]),
            row(
                "accounts",
                _("Net cash flow"),
                s["net_cash_flow"],
                before.get("net_cash_flow"),
                tone="danger" if flt(s["net_cash_flow"]) < 0 else None,
            ),
            row(
                "accounts",
                _("Closing balance"),
                s["closing_balance"],
                before.get("closing_balance"),
            ),
        ],
        "note": _("More went out than came in.")
        if flt(s["net_cash_flow"]) < 0
        else None,
    }
    return [revenue, receivables, spending, position]


# ------------------------------------------------------------------- the slides --


def bucket_labels() -> dict:
    return {
        "not_due": _("Not due"),
        "0_30": _("1–30 days"),
        "31_60": _("31–60 days"),
        "61_90": _("61–90 days"),
        "90_plus": _("90+ days"),
    }


def finance_deck(report: dict, sections: set[str] | None = None) -> "slides.Deck":
    """The period as slides (helpdesk/report_slides.py), every word written here; only
    the `sections` when given."""
    s, before, currency = report["summary"], report["previous"], report["currency"]
    m = lambda amount: money(amount, currency)  # noqa: E731
    w = lambda amount: slides.whole(amount, currency)  # noqa: E731
    day = lambda value: formatdate(value) if value else "—"  # noqa: E731
    month, last = report["label"], report["previous_label"]
    custom = report["custom"]
    title = " · ".join(filter(None, (_("Finance monthly report"), report["company"])))
    deck = slides.Deck(
        f"{title} · {month}",
        _("Confidential: internal finance report") + " · " + month,
        sections=sections,
    )

    def was(key, as_money=True):
        if key not in before:
            return (
                _("No figures for the previous period")
                if custom
                else _("No figures last month")
            )
        value = w(before[key]) if as_money else before[key]
        return (
            _("{0} in the previous period").format(value)
            if custom
            else _("{0} last month").format(value)
        )

    deck.cover(
        title,
        month,
        _(
            "Quotations, invoices, collections, spending and cash, compared with {0}."
        ).format(last),
        [
            (_("Invoiced"), w(s["invoiced"])),
            (_("Collected"), w(s["collected"])),
            (_("Outstanding"), w(s["outstanding"])),
            (_("Cash and bank"), w(s["closing_balance"])),
        ]
        if deck.has("summary")
        else [],
    )
    deck.part("summary")
    net = flt(s["net_cash_flow"])
    deck.tiles(
        _("Monthly financial summary"),
        _("{0}, with {1} under each figure.").format(month, last),
        [
            {
                "label": _("Quotation value"),
                "value": w(s["quotation_value"]),
                "sub": _("{0} quotations").format(s["quotations"]),
            },
            {
                "label": _("Amount invoiced"),
                "value": w(s["invoiced"]),
                "sub": was("invoiced"),
            },
            {
                "label": _("Amount collected"),
                "value": w(s["collected"]),
                "sub": was("collected"),
            },
            {
                "label": _("Advances received"),
                "value": w(s["advances"]),
                "sub": was("advances"),
            },
            {
                "label": _("Outstanding"),
                "value": w(s["outstanding"]),
                "sub": _("across open client invoices"),
            },
            {
                "label": _("Expected collections"),
                "value": w(s["expected_collections"]),
                "sub": _("due in this period"),
            },
            {"label": _("Expenses"), "value": w(s["expenses"]), "sub": was("expenses")},
            {"label": _("Payroll"), "value": w(s["payroll"]), "sub": was("payroll")},
            {
                "label": _("Payables"),
                "value": w(s["payables"]),
                "sub": _("unpaid supplier bills"),
            },
            {
                "label": _("Net cash flow"),
                "value": w(net),
                "sub": was("net_cash_flow"),
                "tone": "danger" if net < 0 else "success" if net > 0 else None,
            },
            {
                "label": _("Cash and bank"),
                "value": w(s["closing_balance"]),
                "sub": _("{0} at the start of the period").format(
                    w(s["opening_balance"])
                ),
            },
            {
                "label": _("Invoices raised"),
                "value": s["invoices"],
                "sub": was("invoices", as_money=False),
            },
        ],
    )

    receivables = sorted(report["receivables"], key=lambda r: -flt(r["outstanding"]))
    labels = bucket_labels()
    deck.part("receivables")
    deck.charts(
        _("Receivables"),
        _("What clients owe, by how late it is, and who owes the most."),
        {
            "title": _("Outstanding by age"),
            "kind": "donut",
            "center": _("outstanding"),
            "empty": _("Nothing is outstanding."),
            "data": slides.ring(
                [
                    (
                        labels[key],
                        round(overdue_total(receivables, key)),
                        slides.TONE_COLORS[BUCKET_TONES.get(key, "danger")],
                    )
                    for key in BUCKETS
                ],
                text=w,
            ),
        },
        {
            "title": _("Largest balances"),
            "kind": "bars",
            "empty": _("Nothing is outstanding."),
            "data": slides.bar_chart(
                [
                    (client_name(r), flt(r["outstanding"]), w(r["outstanding"]))
                    for r in receivables[:12]
                ]
            ),
        },
    )
    deck.table(
        _("Receivables by client"),
        _("Invoiced, collected and still owed, with what is overdue."),
        [
            {"key": "customer", "label": _("Client"), "width": "26%"},
            {"key": "invoiced", "label": _("Invoiced"), "num": True},
            {"key": "collected", "label": _("Collected"), "num": True},
            {"key": "outstanding", "label": _("Outstanding"), "num": True},
            {"key": "overdue", "label": _("Overdue"), "num": True},
            {"key": "late", "label": _("Over 60 days"), "num": True},
            {"key": "oldest", "label": _("Oldest due"), "num": True},
        ],
        [
            {
                **named(r, "customer"),
                "invoiced": m(r["invoiced"]),
                "collected": m(r["collected"]),
                "outstanding": m(r["outstanding"]),
                "overdue": m(overdue(r)),
                "late": m(overdue(r, LATE_BUCKETS)),
                "_tone_late": slides.TONE_COLORS["danger"]
                if overdue(r, LATE_BUCKETS)
                else None,
                "oldest": day(r.get("oldest_due")),
            }
            for r in receivables
        ],
        _("No client owes anything."),
    )
    deck.table(
        _("Expected collections"),
        _("Invoices falling due in this period."),
        [
            {"key": "customer", "label": _("Client"), "width": "34%"},
            {"key": "invoice", "label": _("Invoice"), "muted": True},
            {"key": "due", "label": _("Due"), "num": True},
            {"key": "amount", "label": _("Amount"), "num": True},
        ],
        [
            {
                **named(r, "customer"),
                "invoice": r["invoice"],
                "due": day(r.get("due_date")),
                "amount": m(r["amount"]),
            }
            for r in report["forecast"]
        ],
        _("No invoice falls due in this period."),
    )

    q, inv = report["quotation_counts"], report["invoice_counts"]
    tone = slides.TONE_COLORS
    deck.part("billing")
    deck.charts(
        _("Quotations and invoices"),
        _("The period's quotations and invoices by where they stand."),
        {
            "title": _("Quotations · {0}").format(w(q["all"]["amount"])),
            "kind": "donut",
            "center": _("quotations"),
            "empty": _("No quotation in this period."),
            "data": slides.ring(
                [
                    (_("Accepted"), q["accepted"]["count"], tone["success"]),
                    (_("Pending"), q["pending"]["count"], tone["info"]),
                    (_("Lost or expired"), q["lost"]["count"], tone["danger"]),
                ]
            ),
        },
        {
            "title": _("Invoices · {0}").format(w(inv["all"]["amount"])),
            "kind": "donut",
            "center": _("invoices"),
            "empty": _("No invoice in this period."),
            "data": slides.ring(
                [
                    (_("Paid"), inv["paid"]["count"], tone["success"]),
                    (_("Partly paid"), inv["partly_paid"]["count"], tone["warning"]),
                    (_("Unpaid"), inv["unpaid"]["count"], tone["danger"]),
                    (_("Credit or cancelled"), inv["credit"]["count"], tone[None]),
                ]
            ),
        },
    )
    invoice_tones = {"paid": "success", "partly_paid": "warning", "unpaid": "danger"}
    deck.table(
        _("Invoices raised"),
        _("Every invoice of the period, and what is still unpaid on it."),
        [
            {"key": "name", "label": _("Invoice"), "width": "18%"},
            {"key": "customer", "label": _("Client"), "width": "26%"},
            {"key": "posted", "label": _("Date"), "num": True},
            {"key": "due", "label": _("Due"), "num": True},
            {"key": "total", "label": _("Amount"), "num": True},
            {"key": "unpaid", "label": _("Unpaid"), "num": True},
            {"key": "status", "label": _("Status")},
        ],
        [
            {
                "name": r["name"],
                **named(r, "customer"),
                "posted": day(r.get("posting_date")),
                "due": day(r.get("due_date")),
                "total": m(r["grand_total"]),
                "unpaid": m(r["outstanding_amount"]),
                "status": _(r["status"]) if r.get("status") else "—",
                "_tone_status": tone[invoice_tones.get(r.get("group"))],
            }
            for r in report["invoices"]
        ],
        _("No invoice in this period."),
    )

    payroll, expenses = report["payroll"], report["expenses"]
    deck.part("costs")
    deck.charts(
        _("Payroll and expenses"),
        _("Salaries by department, and spending by category against its budget.")
        if payroll.get("rows")
        else _(
            "Salaries by department, and spending by category against its budget. "
            "Each person's pay is restricted to HR Managers and System Managers on "
            "the ERP site."
        ),
        {
            "title": _("Gross payroll by department"),
            "kind": "bars",
            "empty": _("No salary slip in this period."),
            "data": slides.bar_chart(
                [
                    (
                        p["department"] or _("No department"),
                        flt(p["gross"]),
                        _("{0} · {1} people").format(w(p["gross"]), p["employees"]),
                    )
                    for p in sorted(
                        payroll["by_department"], key=lambda p: -flt(p["gross"])
                    )[:12]
                ]
            ),
        },
        {
            "title": _("Expenses by category"),
            "kind": "bars",
            "empty": _("No expense in this period."),
            "data": slides.bar_chart(
                [
                    expense_bar(e, w)
                    for e in sorted(
                        expenses["by_category"], key=lambda e: -flt(e["amount"])
                    )[:12]
                ]
            ),
        },
    )
    if payroll.get("rows"):
        deck.table(
            _("Payroll by employee"),
            _("Gross and net pay on each salary slip."),
            [
                {"key": "name", "label": _("Employee"), "width": "34%"},
                {"key": "department", "label": _("Department")},
                {"key": "gross", "label": _("Gross"), "num": True},
                {"key": "net", "label": _("Net"), "num": True},
            ],
            [
                {
                    "name": p["employee_name"],
                    "department": p["department"] or "—",
                    "gross": m(p["gross"]),
                    "net": m(p["net"]),
                }
                for p in payroll["rows"]
            ],
            _("No salary slip in this period."),
        )
    deck.table(
        _("Payables"),
        _("Unpaid supplier bills."),
        [
            {"key": "supplier", "label": _("Supplier"), "width": "34%"},
            {"key": "invoice", "label": _("Bill"), "muted": True},
            {"key": "due", "label": _("Due"), "num": True},
            {"key": "outstanding", "label": _("Outstanding"), "num": True},
        ],
        [
            {
                **named(r, "supplier"),
                "invoice": r["invoice"],
                "due": day(r.get("due_date")),
                "outstanding": m(r["outstanding"]),
            }
            for r in report["payables"]
        ],
        _("No supplier bill is unpaid."),
    )
    cash = report["cash_flow"]
    deck.part("cash")
    deck.charts(
        _("Cash flow"),
        _("What came in and went out, and each account's balance."),
        {
            "title": _("In and out"),
            "kind": "bars",
            "empty": "",
            "data": slides.bar_chart(
                [
                    (_("Opening"), flt(cash["opening"]), w(cash["opening"]), None),
                    (_("Came in"), flt(cash["inflow"]), w(cash["inflow"]), "success"),
                    (_("Went out"), flt(cash["outflow"]), w(cash["outflow"]), "danger"),
                    (_("Closing"), flt(cash["closing"]), w(cash["closing"]), "info"),
                ]
            ),
        },
        {
            "title": _("Closing balance by account"),
            "kind": "bars",
            "empty": _("No bank or cash account."),
            "data": slides.bar_chart(
                [
                    (
                        a["account"],
                        max(flt(a["closing"]), 0),
                        _("{0} · was {1}").format(w(a["closing"]), w(a["opening"])),
                    )
                    for a in sorted(
                        cash["by_account"], key=lambda a: -flt(a["closing"])
                    )[:12]
                ]
            ),
        },
    )
    deck.part("review")
    deck.review(
        _("Monthly finance review"),
        _("{0} against {1}.").format(month, last),
        report["review"],
        (month, last),
    )
    return deck


def overdue_total(receivables: list[dict], bucket: str) -> float:
    return sum(flt((r.get("buckets") or {}).get(bucket)) for r in receivables)


def expense_bar(category: dict, whole) -> tuple:
    """A category's bar: red when it went over its budget."""
    amount, budget = flt(category["amount"]), category.get("budget")
    if budget is None:
        return (category["category"], amount, whole(amount))
    text = _("{0} of {1} budget").format(whole(amount), whole(budget))
    return (
        category["category"],
        amount,
        text,
        "danger" if amount > flt(budget) else None,
    )
