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
from frappe.utils import (
    add_months,
    flt,
    fmt_money,
    formatdate,
    get_first_day,
    get_last_day,
)

from helpdesk.api.dm_report import month_label, month_start, offered_months
from helpdesk.integrations.crm.leads import call_if_deployed
from helpdesk.tasky.permissions import is_tasky_admin
from helpdesk.utils import send_report_pdf

# the hub opens the page for these; the ERP site still decides who sees amounts
FINANCE_ROLES = ("Agent Manager", "Accounts Manager", "Accounts User")
FINANCE_API = "tbo_smart.api.hub_reports"
OLDER_ERP = "The Finance report needs the latest TBO Smart on the ERP site."
NOT_ALLOWED = "The ERP site only shows its accounts to finance users. Ask its admin to check your roles there."

# the ERP site's ageing buckets (tbo_smart.api.finance.receivables.BUCKETS), oldest last
BUCKETS = ("not_due", "0_30", "31_60", "61_90", "90_plus")
OVERDUE_BUCKETS = BUCKETS[1:]
LATE_BUCKETS = ("61_90", "90_plus")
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
    user = user or frappe.session.user
    return is_tasky_admin(user) or bool(
        set(FINANCE_ROLES) & set(frappe.get_roles(user))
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
def get_report(month: str | None = None) -> dict:
    """The month's report (`month` is "2026-12"; this month when not given).
    `available` is false, with a `message`, on an older ERP site."""
    require_access()
    return build(month_start(month))


@frappe.whitelist()
def export_pdf(month: str):
    require_access()
    report = build(month_start(month))
    if not report["available"]:
        frappe.throw(report["message"])
    currency = report["currency"]
    send_report_pdf(
        "helpdesk/templates/finance_report_pdf.html",
        {
            "title": _("Finance monthly report"),
            "report": report,
            # whole sentences here, so the template's formatter can't split one
            "subtitle": " · ".join(
                filter(
                    None,
                    (
                        report["company"],
                        month_label(report["first"]),
                        _("compared with {0}").format(
                            month_label(f"{report['previous_month']}-01")
                        ),
                    ),
                )
            ),
            "side_lines": lambda by, on: (
                _("Confidential: internal finance report"),
                _("Prepared by {0}").format(by),
                _("Generated {0}").format(on),
            ),
            "summary_cards": summary_cards(report),
            "current_label": month_label(report["first"]),
            "previous_label": month_label(f"{report['previous_month']}-01"),
            "bucket_labels": bucket_labels(),
            "restricted": _(
                "Restricted to HR Managers and System Managers on the ERP site"
            ),
            "money": lambda amount: money(amount, currency),
            "date": lambda day: formatdate(day) if day else "—",
        },
        f"finance-report-{report['month']}",
    )


# ---------------------------------------------------------------------- the report --


def fetch(first, last) -> dict | None:
    """The ERP site's figures for one month, or None when its TBO Smart is older."""
    return call_if_deployed(
        "get_finance_report",
        api=FINANCE_API,
        permission_message=_(NOT_ALLOWED),
        from_date=str(first),
        to_date=str(last),
    )


def build(first) -> dict:
    last = get_last_day(first)
    previous_first = get_first_day(add_months(first, -1))
    base = {
        "month": str(first)[:7],
        "first": str(first),
        "last": str(last),
        "previous_month": str(previous_first)[:7],
        "months": offered_months(),
        "unavailable": UNAVAILABLE,
    }
    current = fetch(first, last)
    if current is None:
        return {**base, "available": False, "message": _(OLDER_ERP)}
    previous = fetch(previous_first, get_last_day(previous_first)) or {}
    return {
        **base,
        **current,
        "available": True,
        "previous": previous.get("summary") or {},
        "quotation_counts": grouped(current["quotations"], QUOTATION_GROUPS),
        "invoice_counts": grouped(current["invoices"], INVOICE_GROUPS),
        "review": review(current, previous.get("summary") or {}),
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
                _("Collected of the month's invoicing"),
                collected_pct,
                pct(before.get("collected"), before.get("invoiced")),
                percent,
                "danger" if low_collection else None,
            ),
            row(None, _("Advances received"), s["advances"], before.get("advances")),
        ],
        "note": _("Only {0}% of the month's invoicing was collected.").format(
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
        "note": _("Next month: pay {0} across {1} suppliers.").format(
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


# ---------------------------------------------------------------------- the PDF --


def bucket_labels() -> dict:
    return {
        "not_due": _("Not due"),
        "0_30": _("1–30 days"),
        "31_60": _("31–60 days"),
        "61_90": _("61–90 days"),
        "90_plus": _("90+ days"),
    }


def summary_cards(report: dict) -> list[dict]:
    """Section 1's cards for the PDF, labelled here so a translated string isn't split
    by the template's formatter."""
    s = report["summary"]
    before = report["previous"]
    currency = report["currency"]
    m = lambda amount: money(amount, currency)  # noqa: E731

    def last_month(key, as_money=True):
        if key not in before:
            return _("No figures last month")
        return _("{0} last month").format(m(before[key]) if as_money else before[key])

    cards = [
        (
            _("Quotation value"),
            m(s["quotation_value"]),
            _("{0} quotations").format(s["quotations"]),
        ),
        (
            _("Invoices raised"),
            str(s["invoices"]),
            last_month("invoices", as_money=False),
        ),
        (_("Amount invoiced"), m(s["invoiced"]), last_month("invoiced")),
        (_("Advances received"), m(s["advances"]), last_month("advances")),
        (_("Amount collected"), m(s["collected"]), last_month("collected")),
        (_("Outstanding"), m(s["outstanding"]), _("across open client invoices")),
        (_("Expected collections"), m(s["expected_collections"]), _("due this month")),
        (_("Expenses"), m(s["expenses"]), last_month("expenses")),
        (_("Payroll"), m(s["payroll"]), last_month("payroll")),
        (_("Payables"), m(s["payables"]), _("unpaid supplier bills")),
        (_("Net cash flow"), m(s["net_cash_flow"]), last_month("net_cash_flow")),
        (
            _("Cash and bank"),
            m(s["closing_balance"]),
            _("{0} at the start of the month").format(m(s["opening_balance"])),
        ),
    ]
    return [{"label": label, "value": value, "sub": sub} for label, value, sub in cards]
