"""The Finance monthly report, laid out as the Finance Director's slides
(docs/finance-monthly-report.md): the financial year till the report date, the month
against the one before, quotations, revenue, expense and profit by department and expense
type, the month's invoices and expense entries, what clients owe and what is owed to
suppliers, cash, and a review.

The rows come from the ERP site: TBO Smart's `hub_reports.get_finance_director_report`
reads them as the signed-in person, and that site decides who may see them. Everything
is added up here, and `slides` words it once for both the page and the PDF
(helpdesk/finance_director_deck.py), so the two always show the same figures.

Departments and expense types are named here, not on the ERP site, so finance can change
them without a TBO Smart release:
- a ledger line's department is its cost center's (ERP, Digital Marketing, else Common /
  admin), by the words in its name or its parents' names;
- a quotation's is its lead's: the lead type, else the lead department's name;
- an invoice's is its cost center's, else that of the client's quotations;
- an expense account's type is found by the words in its name or its parent's name; an
  account nothing matches is "Petty & other"."""

import re
from datetime import date

import frappe
from frappe import _
from frappe.utils import (
    add_months,
    cint,
    date_diff,
    flt,
    fmt_money,
    formatdate,
    getdate,
    nowdate,
)

from helpdesk.api.dm_report import (
    offered_months,
    period_label,
    previous_period,
    report_period,
)
from helpdesk.api.finance_report import (
    NOT_ALLOWED,
    OLDER_ERP,
    PICK_COMPANY,
    require_access,
    scope,
)
from helpdesk.divisions import DIVISION, active_division
from helpdesk.integrations.crm.leads import call_if_deployed, call_many

FINANCE_API = "tbo_smart.api.hub_reports"
METHOD = "get_finance_director_report"

# ----------------------------------------------------------------- departments --

ERP, DM, COMMON = "erp", "dm", "common"
DEPARTMENTS = (ERP, DM, COMMON)
# the same colours on every slide: (strong, light)
DEPARTMENT_COLORS = {
    ERP: ("#0e7490", "#b9dde5"),
    DM: ("#ee8a1f", "#fbd4a6"),
    COMMON: ("#94a3b8", "#d5dbe4"),
}
# words at the start of a word in a cost center's or lead department's name
DEPARTMENT_WORDS = {
    ERP: ("erp", "software", "odoo", "implementation", "development"),
    DM: ("digital", "marketing", "dm", "content", "social", "seo", "creative"),
}
# tbo_smart.sales.departments.LEAD_TYPES; a lead sold both goes through the ERP chain there
LEAD_TYPES = {
    "ERP / Software": ERP,
    "Content / Digital Marketing": DM,
    "ERP + Digital Marketing": ERP,
}

# --------------------------------------------------------------- expense types --

# (key, words at the start of a word in the account's or its parent's name); the first
# that matches wins, so the narrower come first. "other" takes the rest
EXPENSE_TYPES = (
    (
        "salaries",
        (
            "salar",
            "wage",
            "payroll",
            "bonus",
            "incentive",
            "gratuity",
            "provident",
            "pf",
            "esi",
            "stipend",
            "staff",
            "employee",
        ),
    ),
    ("cloud", ("cloud", "hosting", "server", "aws", "azure", "domain", "hetzner")),
    ("software", ("software", "subscription", "licen", "saas", "tool")),
    (
        "rent",
        (
            "rent",
            "office",
            "electric",
            "power",
            "maintenance",
            "water",
            "internet",
            "telephone",
            "building",
        ),
    ),
    ("ads", ("advertis", "ads", "promotion", "campaign", "marketing", "branding")),
    (
        "travel",
        ("travel", "conveyance", "fuel", "transport", "lodging", "taxi", "vehicle"),
    ),
    (
        "fees",
        (
            "professional",
            "legal",
            "audit",
            "consult",
            "accountan",
            "chartered",
            "filing",
        ),
    ),
    ("other", ()),
)
EXPENSE_TYPE_KEYS = tuple(key for key, _words in EXPENSE_TYPES)
EXPENSE_COLOR = "#c8508a"
REVENUE_COLOR = "#2f7de1"

# ----------------------------------------------------------------------- ageing --

BANDS = ("not_due", "1_30", "31_60", "61_90", "90_plus")
BAND_COLORS = {
    "not_due": "#8fb8a8",
    "1_30": "#e0a526",
    "31_60": "#ea7a2e",
    "61_90": "#d63b2f",
    "90_plus": "#8f1426",
}

CONVERTED = ("Ordered", "Partially Ordered")
TOP_PARTIES = 5
FOLLOW_UPS = 3
# the month's invoices and new bills on the overview
OVERVIEW_ROWS = 5


# -------------------------------------------------------------------- endpoints --


@frappe.whitelist()
def get_report(
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict:
    """The report for the month (`month` is "2027-01"; this month when not given), or the
    days from `from_date` to `to_date`, with its slides. `available` is false, with a
    `message`, on an older ERP site and on "All companies"."""
    require_access()
    report = build(report_period(month, from_date, to_date))
    if report["available"]:
        report["slides"] = slides(report)
    return report


@frappe.whitelist()
def export_pdf(
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    pages: str | None = None,
    outline: int | str = 0,
):
    """The same slides as a PDF. `pages` keeps to the slides picked from its `outline`,
    which lists them instead."""
    from helpdesk import finance_director_deck as deck
    from helpdesk.report_slides import outline as list_slides
    from helpdesk.report_slides import pick

    require_access()
    report = build(report_period(month, from_date, to_date))
    if not report["available"]:
        frappe.throw(report["message"])
    context = deck.deck_context(report, slides(report))
    if cint(outline):
        return list_slides(context["slides"])
    context["slides"] = pick(context["slides"], pages)
    period = (
        f"{report['first']}-to-{report['last']}"
        if report["custom"]
        else report["month"]
    )
    deck.send_deck(context, f"finance-report-{period}")


# ----------------------------------------------------------------- the figures --


def fetch(first, last, series: int) -> dict | None:
    """The ERP site's rows, or None when its TBO Smart is older; says why it failed."""
    return call_if_deployed(
        METHOD,
        api=FINANCE_API,
        permission_message=_(NOT_ALLOWED),
        from_date=str(first),
        to_date=str(last),
        series=series,
    )


def build(period: tuple) -> dict:
    """The report's figures for `period` (report_period's first day, last day and custom)."""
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
        **scope(),
    }
    if base["all_divisions"]:
        return {**base, "available": False, "message": _(PICK_COMPANY)}
    current, previous = call_many(
        METHOD,
        [
            {"from_date": str(first), "to_date": str(last), "series": 1},
            {
                "from_date": str(previous_first),
                "to_date": str(previous_last),
                "series": 0,
            },
        ],
        api=FINANCE_API,
    )
    current = current or fetch(first, last, 1)
    if current is None:
        return {**base, "available": False, "message": _(OLDER_ERP)}
    previous = previous or fetch(previous_first, previous_last, 0) or empty_rows()
    return {
        **base,
        "available": True,
        **Figures(current, previous, first, last, previous_last).report(),
    }


def empty_rows() -> dict:
    return {
        "period_ledger": [],
        "quotations": [],
        "invoices": [],
        "collected": 0,
        "receivables": [],
        "payables": [],
        "cash_flow": {"inflow": 0, "outflow": 0, "opening": 0, "closing": 0},
    }


def starts_a_word(words, name: str | None) -> bool:
    name = (name or "").casefold()
    return any(re.search(rf"(?<![a-z]){re.escape(word)}", name) for word in words)


def department_of_name(name: str | None) -> str | None:
    return next(
        (d for d, words in DEPARTMENT_WORDS.items() if starts_a_word(words, name)), None
    )


def as_on_date(last) -> date:
    """The day money is aged to: the report's last day, or today while it runs."""
    return min(getdate(last), getdate(nowdate()))


def band_of(days: int) -> str:
    if days <= 0:
        return "not_due"
    if days <= 30:
        return "1_30"
    if days <= 60:
        return "31_60"
    if days <= 90:
        return "61_90"
    return "90_plus"


class Figures:
    """Everything the slides show, from the ERP site's rows for the period (with the year)
    and for the period before."""

    def __init__(self, current: dict, previous: dict, first, last, previous_last):
        self.cur, self.prev = current, previous
        self.first, self.last = getdate(first), getdate(last)
        self.as_on = as_on_date(last)
        self.previous_as_on = as_on_date(previous_last)
        self.year_start = getdate(current.get("year_start") or first)
        self.cost_centers = self.map_cost_centers(current.get("cost_centers") or [])
        self.types = self.map_accounts(current.get("accounts") or [])
        quotations = [self.quotation(q) for q in current.get("quotations") or []]
        self.year_quotations = quotations
        self.quotations = [q for q in quotations if getdate(q["date"]) >= self.first]
        self.customer_departments = {
            q["customer"]: q["department"]
            for q in quotations
            if q["department"] != COMMON
        }

    # --- naming -------------------------------------------------------------------

    def map_cost_centers(self, rows: list[dict]) -> dict:
        """{cost center: department}, by its own name and then its parents'."""
        by_name = {row["name"]: row for row in rows}
        named = {}
        for name in by_name:
            at, seen, found = name, set(), None
            while at and at not in seen and not found:
                seen.add(at)
                row = by_name.get(at) or {}
                found = department_of_name(
                    row.get("cost_center_name")
                ) or department_of_name(at)
                at = row.get("parent_cost_center")
            named[name] = found or COMMON
        return named

    def map_accounts(self, rows: list[dict]) -> dict:
        """{expense account: type key}."""
        return {
            row["name"]: next(
                (
                    key
                    for key, words in EXPENSE_TYPES
                    if words
                    and (
                        starts_a_word(words, row.get("account_name") or row["name"])
                        or starts_a_word(words, row.get("parent_account"))
                    )
                ),
                "other",
            )
            for row in rows
            if row.get("root_type") == "Expense"
        }

    def department(self, cost_center: str | None) -> str:
        if not cost_center:
            return COMMON
        return (
            self.cost_centers.get(cost_center)
            or department_of_name(cost_center)
            or COMMON
        )

    def sale_department(
        self,
        cost_centers: list,
        customer: str | None = None,
        lead: str | None = None,
    ) -> str:
        """An invoice's department, and its revenue's: the first of its cost centers that names
        one, else its client's quotations' (by the customer, or the lead it came from)."""
        for cost_center in cost_centers:
            department = self.department(cost_center) if cost_center else COMMON
            if department != COMMON:
                return department
        return (
            self.customer_departments.get(customer)
            or self.customer_departments.get(lead)
            or COMMON
        )

    def expense_type(self, account: str) -> str:
        if account in self.types:
            return self.types[account]
        return next(
            (
                key
                for key, words in EXPENSE_TYPES
                if words and starts_a_word(words, account)
            ),
            "other",
        )

    def quotation(self, row: dict) -> dict:
        department = (
            LEAD_TYPES.get(row.get("lead_type") or "")
            or department_of_name(row.get("lead_department"))
            or COMMON
        )
        status = row.get("status")
        return {
            "name": row["name"],
            "date": str(row["date"]),
            "customer": row.get("customer"),
            "customer_name": row.get("customer_name") or row.get("customer") or "",
            "department": department,
            "amount": flt(row.get("amount")),
            "converted": status in CONVERTED,
            "status": "converted"
            if status in CONVERTED
            else "lost"
            if status == "Lost"
            else "expired"
            if status == "Expired"
            else "open",
        }

    # --- adding up ----------------------------------------------------------------

    def books(self, rows: list[dict]) -> dict:
        """Revenue and expense of ledger rows, in all and by department and expense type."""
        by_department = {d: {"revenue": 0.0, "expense": 0.0} for d in DEPARTMENTS}
        by_type = {t: dict.fromkeys(DEPARTMENTS, 0.0) for t in EXPENSE_TYPE_KEYS}
        for row in rows:
            amount = flt(row["amount"])
            if row["root_type"] == "Income":
                # an invoice's revenue goes where the invoice does (sale_department)
                department = self.sale_department(
                    [row.get("cost_center"), row.get("invoice_cost_center")],
                    row.get("customer"),
                    row.get("lead"),
                )
                by_department[department]["revenue"] += amount
            else:
                department = self.department(row.get("cost_center"))
                by_department[department]["expense"] += amount
                by_type[self.expense_type(row["account"])][department] += amount
        revenue = sum(d["revenue"] for d in by_department.values())
        expense = sum(d["expense"] for d in by_department.values())
        return {
            "revenue": revenue,
            "expense": expense,
            "profit": revenue - expense,
            "by_department": by_department,
            "by_type": by_type,
        }

    def quote_totals(self, rows: list[dict]) -> dict:
        def total(part):
            count = len(part)
            converted = [q for q in part if q["converted"]]
            return {
                "count": count,
                "amount": sum(q["amount"] for q in part),
                "converted": len(converted),
                "converted_amount": sum(q["amount"] for q in converted),
                "rate": round(len(converted) * 100 / count) if count else None,
            }

        return {
            **total(rows),
            "by_department": {
                d: total([q for q in rows if q["department"] == d]) for d in DEPARTMENTS
            },
        }

    def month_keys(self) -> list[str]:
        keys, at = [], getdate(self.year_start.replace(day=1))
        while at <= self.last and len(keys) < 24:
            keys.append(str(at)[:7])
            at = getdate(add_months(at, 1))
        return keys

    def by_month(self) -> list[dict]:
        months = {
            key: {"month": key, "revenue": 0.0, "expense": 0.0}
            for key in self.month_keys()
        }
        for key in months:
            months[key]["quotes"] = {
                d: {"quoted": 0.0, "converted": 0.0} for d in DEPARTMENTS
            }
        for row in self.cur.get("ledger") or []:
            month = months.get(row.get("month"))
            if month:
                month["revenue" if row["root_type"] == "Income" else "expense"] += flt(
                    row["amount"]
                )
        for q in self.year_quotations:
            month = months.get(q["date"][:7])
            if month:
                month["quotes"][q["department"]]["quoted"] += q["amount"]
                if q["converted"]:
                    month["quotes"][q["department"]]["converted"] += q["amount"]
        for month in months.values():
            month["profit"] = month["revenue"] - month["expense"]
        return list(months.values())

    def owed(self, rows: list[dict], party: str, as_on) -> dict:
        """What is owed on open invoices or bills as on `as_on`: per row with its days
        overdue, grouped by party (largest first, days from the oldest due date), and in
        ageing bands, each invoice in its own band."""
        lines = []
        for row in rows:
            due = getdate(row.get("due_date") or row.get("posting_date") or as_on)
            days = date_diff(as_on, due)
            lines.append(
                {
                    **row,
                    "name": row.get(f"{party}_name") or row.get(party) or "",
                    "due_date": str(due),
                    "days": days,
                    "band": band_of(days),
                    "outstanding": flt(row["outstanding"]),
                }
            )
        total = sum(line["outstanding"] for line in lines)
        groups = {}
        for line in lines:
            group = groups.setdefault(
                line.get(party) or line["name"],
                {
                    "party": line.get(party),
                    "name": line["name"],
                    "count": 0,
                    "outstanding": 0.0,
                    "overdue": 0.0,
                    "oldest_due": line["due_date"],
                },
            )
            group["count"] += 1
            group["outstanding"] += line["outstanding"]
            if line["days"] > 0:
                group["overdue"] += line["outstanding"]
            group["oldest_due"] = min(group["oldest_due"], line["due_date"])
        parties = sorted(groups.values(), key=lambda g: -g["outstanding"])
        for group in parties:
            group["days"] = date_diff(as_on, getdate(group["oldest_due"]))
            group["share"] = group["outstanding"] * 100 / total if total else 0
        bands = {
            band: {
                "count": len(
                    {
                        line.get(party) or line["name"]
                        for line in lines
                        if line["band"] == band
                    }
                )
                if party == "customer"
                else sum(1 for line in lines if line["band"] == band),
                "amount": sum(
                    line["outstanding"] for line in lines if line["band"] == band
                ),
            }
            for band in BANDS
        }
        for band in bands.values():
            band["share"] = band["amount"] * 100 / total if total else 0
        return {
            "total": total,
            "overdue": sum(line["outstanding"] for line in lines if line["days"] > 0),
            "parties": parties,
            "lines": sorted(
                lines, key=lambda line: (line["due_date"], line.get("invoice") or "")
            ),
            "bands": bands,
        }

    def invoice(self, row: dict) -> dict:
        department = self.sale_department(
            [row.get("cost_center"), *(row.get("item_cost_centers") or [])],
            row.get("customer"),
            row.get("lead"),
        )
        total, balance = flt(row.get("total")), max(flt(row.get("outstanding")), 0)
        due = getdate(row.get("due_date") or row.get("posting_date"))
        if balance <= 0.005:
            status = "paid"
        elif due < self.as_on:
            status = "overdue"
        elif balance < total - 0.005:
            status = "partly_paid"
        else:
            status = "unpaid"
        return {
            "name": row["name"],
            "date": str(row.get("posting_date")),
            "customer_name": row.get("customer_name") or row.get("customer") or "",
            "department": department,
            "net": flt(row.get("net")),
            "tax": total - flt(row.get("net")),
            "total": total,
            "collected": total - balance,
            "balance": balance,
            "due_date": str(due),
            "status": status,
        }

    def expense_entry(self, row: dict) -> dict:
        details = " · ".join(
            part
            for part in (row.get("party_name") or row.get("party"), row.get("remarks"))
            if part
        )
        return {
            "date": str(row["date"]),
            "type": self.expense_type(row["account"]),
            "department": self.department(row.get("cost_center")),
            "details": details
            or (
                _("Salaries, {0} entries added up").format(row["grouped"])
                if row.get("grouped")
                else row.get("voucher_no") or ""
            ),
            "source": row.get("voucher_type") or "",
            "voucher": row.get("voucher_no"),
            "amount": flt(row["amount"]),
            "payment": (row.get("payment") or "Unpaid").casefold(),
        }

    def report(self) -> dict:
        cur, prev = self.cur, self.prev
        till_books = self.books(cur.get("ledger") or [])
        books = self.books(cur.get("period_ledger") or [])
        previous_books = self.books(prev.get("period_ledger") or [])
        previous_quotes = self.quote_totals(
            [self.quotation(q) for q in prev.get("quotations") or []]
        )
        owed = self.owed(cur.get("receivables") or [], "customer", self.as_on)
        bills = self.owed(cur.get("payables") or [], "supplier", self.as_on)
        previous_owed = self.owed(
            prev.get("receivables") or [], "customer", self.previous_as_on
        )
        previous_bills = self.owed(
            prev.get("payables") or [], "supplier", self.previous_as_on
        )
        invoices = [self.invoice(row) for row in cur.get("invoices") or []]
        cash = cur.get("cash_flow") or {}
        previous_cash = prev.get("cash_flow") or {}
        return {
            "currency": cur.get("currency"),
            "company": cur.get("company"),
            "year_start": str(self.year_start),
            "as_on": str(self.as_on),
            "till": {
                **till_books,
                "quotes": self.quote_totals(self.year_quotations),
                "by_month": self.by_month(),
            },
            "period": {
                **books,
                "quotes": self.quote_totals(self.quotations),
                "collected": flt(cur.get("collected")),
            },
            "previous": {
                **previous_books,
                "quotes": previous_quotes,
                "collected": flt(prev.get("collected")),
                "owed": previous_owed["total"],
                "owed_overdue": previous_owed["overdue"],
                "bills": previous_bills["total"],
                "bills_overdue": previous_bills["overdue"],
                "cash": {
                    key: flt(previous_cash.get(key))
                    for key in ("opening", "inflow", "outflow", "closing")
                },
            },
            "quotations": self.quotations,
            "invoices": invoices,
            "new_bills": sorted(
                (
                    line
                    for line in bills["lines"]
                    if line.get("posting_date")
                    and getdate(line["posting_date"]) >= self.first
                ),
                key=lambda line: line["due_date"],
            ),
            "expense_entries": [
                self.expense_entry(row) for row in cur.get("expense_entries") or []
            ],
            "owed": owed,
            "bills": bills,
            "cash": {
                "opening": flt(cash.get("opening")),
                "inflow": flt(cash.get("inflow")),
                "outflow": flt(cash.get("outflow")),
                "closing": flt(cash.get("closing")),
                "accounts": sorted(
                    cash.get("by_account") or [],
                    key=lambda a: -abs(flt(a.get("closing"))),
                ),
            },
        }


# ------------------------------------------------------------------- the words --


def symbol(currency: str | None) -> str:
    if not currency:
        return ""
    return frappe.db.get_value("Currency", currency, "symbol", cache=True) or currency


def full(amount, currency) -> str:
    """₹ 13,83,131; −₹ 1,10,356 below 0."""
    amount = round(flt(amount))
    text = fmt_money(abs(amount), 0, currency)
    return f"−{text}" if amount < 0 else text


def units(currency) -> tuple:
    if currency == "INR":
        return ((1e7, "Cr", 2), (1e5, "L", 2), (1e3, "K", 1))
    return ((1e9, "B", 2), (1e6, "M", 2), (1e3, "K", 1))


def short(amount, currency) -> str:
    """₹ 36.80 L, ₹ 1.02 Cr, ₹ 54.0 K; under a thousand in full."""
    amount = flt(amount)
    size = next(((s, u, p) for s, u, p in units(currency) if abs(amount) >= s), None)
    if not size:
        return full(amount, currency)
    value = f"{abs(amount) / size[0]:.{size[2]}f}"
    text = f"{symbol(currency)} {value} {size[1]}".strip()
    return f"−{text}" if amount < 0 else text


def tick(value, currency) -> str:
    """An axis label: 6 L, 150 K, 0."""
    size = next(((s, u) for s, u, _p in units(currency) if abs(value) >= s), None)
    if not size:
        return f"{value:g}"
    return f"{value / size[0]:g} {size[1]}"


def axis(values, currency) -> dict:
    """An axis from 0 with three round steps over the largest of `values`."""
    top = max([flt(v) for v in values] + [0])
    if top <= 0:
        step = 1
    else:
        raw = top / 3
        power = 10 ** (len(str(int(raw))) - 1) if raw >= 1 else 1
        step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw)
    return {
        "top": step * 3,
        "ticks": [
            {"value": step * i, "label": tick(step * i, currency)} for i in range(4)
        ],
    }


def count(value) -> str:
    return fmt_money(flt(value), 0)


def pct(value) -> str:
    return "—" if value is None else f"{round(value)}%"


def date_text(value) -> str:
    return formatdate(value) if value else "—"


def month_name(key: str) -> str:
    return getdate(f"{key}-01").strftime("%b")


def department_labels() -> dict:
    return {ERP: _("ERP"), DM: _("Digital Marketing"), COMMON: _("Common / admin")}


def short_department_labels() -> dict:
    return {ERP: _("ERP"), DM: _("Digital Mktg"), COMMON: _("Common")}


def expense_type_labels() -> dict:
    return {
        "salaries": _("Salaries"),
        "rent": _("Rent & office"),
        "cloud": _("Cloud & hosting"),
        "software": _("Software subscriptions"),
        "ads": _("Ads & promotion"),
        "travel": _("Travel"),
        "other": _("Petty & other"),
        "fees": _("Professional fees"),
    }


def short_expense_type_labels() -> dict:
    return {
        "salaries": _("Salaries"),
        "rent": _("Rent"),
        "cloud": _("Cloud"),
        "software": _("Software"),
        "ads": _("Ads"),
        "travel": _("Travel"),
        "other": _("Petty"),
        "fees": _("Fees"),
    }


def band_labels() -> dict:
    return {
        "not_due": _("Not due"),
        "1_30": _("1–30 days"),
        "31_60": _("31–60 days"),
        "61_90": _("61–90 days"),
        "90_plus": _("Over 90 days"),
    }


STATUS_BADGES = {
    "converted": "good",
    "paid": "good",
    "open": "info",
    "unpaid": "info",
    "partly_paid": "warn",
    "expired": "warn",
    "lost": "bad",
    "overdue": "bad",
}


def status_labels() -> dict:
    return {
        "converted": _("Converted"),
        "open": _("Open"),
        "lost": _("Lost"),
        "expired": _("Expired"),
        "paid": _("Paid"),
        "unpaid": _("Unpaid"),
        "partly_paid": _("Partly paid"),
        "overdue": _("Overdue"),
    }


# ------------------------------------------------------------------ the slides --


def tax_name() -> str:
    """The sales tax's name in the active company's country: GST in India, VAT in the Gulf
    companies (as `useTaxName` on the proposals). Without a company the hub is India's."""
    division = active_division()
    country = frappe.db.get_value(DIVISION, division, "country") if division else None
    return "GST" if not country or country == "India" else "VAT"


def cell(
    text="", badge=None, tone=None, dot=None, bold=False, muted=False, bar=None
) -> dict:
    """A table cell: words, with a coloured `dot` before them or as a `badge` (good, info,
    warn, bad); `tone` good or bad colours the words; `bar` is a bar that long (a
    percentage) instead."""
    return {
        "text": text,
        "badge": badge,
        "tone": tone,
        "dot": dot,
        "bold": bold,
        "muted": muted,
        "bar": bar,
    }


def badge(text: str, tone: str) -> dict:
    return cell(text, badge=tone)


def overdue_badge(days: int) -> dict:
    """ "276 days" red past 90, amber past 30, blue under it; "Not due" green."""
    if days <= 0:
        return badge(_("Not due"), "good")
    tone = "bad" if days > 90 else "warn" if days > 30 else "info"
    return badge(_("{0} days").format(days), tone)


def signed(value, text: str) -> dict:
    return cell(
        text, tone="bad" if value < -0.5 else "good" if value > 0.5 else None, bold=True
    )


def slides(report: dict) -> list[dict]:
    """The report's slides, worded: [{id, section, title, note, rows: [{blocks}]}], each
    block with its `span` of 12 columns. The page draws them as they are; the PDF places
    them on 1280 x 720 slides and carries a long table over as many slides as it needs."""
    return Words(report).slides()


class Words:
    def __init__(self, report: dict):
        self.r = report
        self.currency = report["currency"]
        self.tax = tax_name()
        self.departments = department_labels()
        self.short_departments = short_department_labels()
        self.types = expense_type_labels()
        self.short_types = short_expense_type_labels()
        self.statuses = status_labels()
        self.bands = band_labels()
        self.label = report["label"]
        self.before = report["previous_label"]
        self.till_label = _("{0} to {1}").format(
            date_text(report["year_start"]), date_text(report["last"])
        )
        self.period_dates = _("{0} to {1}").format(
            date_text(report["first"]), date_text(report["last"])
        )
        self.before_word = (
            report["previous_label"].split(" ")[0]
            if not report["custom"]
            else _("Before")
        )

    def full(self, value) -> str:
        return full(value, self.currency)

    def short(self, value) -> str:
        return short(value, self.currency)

    def dot(self, department: str) -> dict:
        return cell(self.departments[department], dot=DEPARTMENT_COLORS[department][0])

    def slides(self) -> list[dict]:
        return [
            self.till_date(),
            self.this_month(),
            self.quotations_by_department(),
            self.quotations_this_month(),
            self.revenue_expense_profit(),
            self.expense_by_type(),
            self.expense_entries(),
            self.invoices_and_collections(),
            self.ageing(),
            self.outstanding_clients(),
            self.outstanding_suppliers(),
            self.pending_bills(),
            self.cash_flow(),
            self.review(),
        ]

    def slide(
        self, key: str, section: str, title: str, note: str, rows: list[list[dict]]
    ) -> dict:
        return {
            "id": key,
            "section": section,
            "title": title,
            "note": note,
            "rows": [{"blocks": [b for b in row if b]} for row in rows if any(row)],
        }

    # --- blocks ---------------------------------------------------------------------

    def tile(self, label, value, sub="", bar=None, strong=False) -> dict:
        return {
            "label": label,
            "value": value,
            "sub": sub,
            "bar": bar,
            "strong": strong,
        }

    def department_mix(self, quotes: dict, books: dict, title: str) -> dict:
        """Quoted against converted for ERP and Digital Marketing, then the expense split."""
        top = max([quotes["by_department"][d]["amount"] for d in (ERP, DM)] + [1])
        groups = []
        for d in (ERP, DM):
            q = quotes["by_department"][d]
            strong, light = DEPARTMENT_COLORS[d]
            groups.append(
                {
                    "label": self.departments[d],
                    "summary": _("{0} quotations").format(q["count"]),
                    "converted": _("{0} converted").format(q["converted"]),
                    "rate": pct(q["rate"]),
                    "bars": [
                        {
                            "value": q["amount"],
                            "share": q["amount"] * 100 / top,
                            "color": light,
                            "text": _("{0} quoted").format(self.short(q["amount"])),
                        },
                        {
                            "value": q["converted_amount"],
                            "share": q["converted_amount"] * 100 / top,
                            "color": strong,
                            "text": _("{0} converted").format(
                                self.short(q["converted_amount"])
                            ),
                        },
                    ],
                }
            )
        expense = books["expense"]
        return {
            "kind": "mix",
            "span": 4,
            "title": title,
            "groups": groups,
            "empty": None if quotes["count"] else _("No quotation in this period"),
            "split": {
                "label": _("Expense by department"),
                "total": self.short(expense),
                "parts": [
                    {
                        "label": self.short_departments[d],
                        "value": books["by_department"][d]["expense"],
                        "share": books["by_department"][d]["expense"] * 100 / expense
                        if expense > 0
                        else 0,
                        "color": DEPARTMENT_COLORS[d][0],
                        "text": self.short(books["by_department"][d]["expense"]),
                    }
                    for d in DEPARTMENTS
                ],
            },
        }

    def bars(self, title, rows, span=4, legend=None, empty=None) -> dict:
        """Horizontal bars: rows of (label, [(value, colour)], text), the longest full."""
        top = max(
            [sum(max(flt(v), 0) for v, _c in parts) for _l, parts, _t in rows] + [0]
        )
        return {
            "kind": "bars",
            "span": span,
            "title": title,
            "legend": legend or [],
            "empty": empty if not top else None,
            "rows": [
                {
                    "label": label,
                    "parts": [
                        {
                            "share": max(flt(v), 0) * 100 / top if top else 0,
                            "color": color,
                        }
                        for v, color in parts
                    ],
                    "text": text,
                }
                for label, parts, text in rows
            ],
        }

    def columns(self, title, labels, series, span=6, empty=None) -> dict:
        """Grouped columns: `series` [(label, colour, values)] over `labels`."""
        values = [v for _l, _c, vs in series for v in vs]
        scale = axis(values, self.currency)
        return {
            "kind": "columns",
            "span": span,
            "title": title,
            "legend": [{"label": label, "color": color} for label, color, _v in series],
            "labels": labels,
            "ticks": scale["ticks"],
            "series": [
                {
                    "color": color,
                    "values": [max(flt(v), 0) * 100 / scale["top"] for v in vs],
                    "texts": [self.short(v) for v in vs],
                }
                for _label, color, vs in series
            ],
            "empty": empty if not any(flt(v) for v in values) else None,
        }

    def table(
        self,
        columns,
        rows,
        total=None,
        title=None,
        note=None,
        span=12,
        empty=None,
        size=None,
    ) -> dict:
        """`columns` [(label, weight, align)]; `rows` lists of cells or words; `total` a
        last row in bold. `size` rows a slide in the PDF (it works one out without)."""
        return {
            "kind": "table",
            "span": span,
            "title": title,
            "note": note,
            "columns": [
                {"label": label, "weight": weight, "align": align}
                for label, weight, align in columns
            ],
            "rows": [
                [c if isinstance(c, dict) else cell(c) for c in row] for row in rows
            ],
            "total": [c if isinstance(c, dict) else cell(c, bold=True) for c in total]
            if total
            else None,
            "empty": empty,
            "size": size,
        }

    def expense_types(self, books: dict, title: str, span=4) -> dict:
        totals = {t: sum(books["by_type"][t].values()) for t in EXPENSE_TYPE_KEYS}
        order = sorted(EXPENSE_TYPE_KEYS, key=lambda t: -totals[t])
        return self.bars(
            title,
            [
                (self.types[t], [(totals[t], EXPENSE_COLOR)], self.short(totals[t]))
                for t in order
            ],
            span,
            empty=_("No expense in this period"),
        )

    def party_table(self, title: str, parties: list[dict], label: str, span=6) -> dict:
        top = max([p["outstanding"] for p in parties[:TOP_PARTIES]] + [1])
        return self.table(
            [
                (label, 5, ""),
                ("", 3, ""),
                (_("Outstanding"), 2.2, "r"),
                (_("Overdue by"), 1.8, "r"),
            ],
            [
                [
                    p["name"],
                    cell(bar=p["outstanding"] * 100 / top),
                    cell(self.full(p["outstanding"]), bold=True),
                    overdue_badge(p["days"]),
                ]
                for p in parties[:TOP_PARTIES]
            ],
            title=title,
            span=span,
            empty=_("Nothing is owed"),
        ) | {"plain": True}

    # --- 1 and 2 ----------------------------------------------------------------------

    def till_date(self) -> dict:
        r = self.r
        t, q = r["till"], r["till"]["quotes"]
        owed, bills = r["owed"], r["bills"]
        margin = t["profit"] * 100 / t["revenue"] if t["revenue"] else None
        tiles = {
            "kind": "tiles",
            "span": 12,
            "tiles": [
                self.tile(
                    _("Total quotations"),
                    count(q["count"]),
                    _("{0} quoted").format(self.short(q["amount"])),
                ),
                self.tile(
                    _("Converted"),
                    count(q["converted"]),
                    f"{pct(q['rate'])} · {self.short(q['converted_amount'])}",
                    bar=q["rate"] or 0,
                ),
                self.tile(
                    _("Total revenue"),
                    self.short(t["revenue"]),
                    _("invoiced, excluding {0}").format(self.tax),
                ),
                self.tile(
                    _("Total expense"), self.short(t["expense"]), _("all expense types")
                ),
                self.tile(
                    _("Net profit"),
                    self.short(t["profit"]),
                    _("{0} of revenue").format(f"{margin:.1f}%")
                    if margin is not None
                    else "",
                    strong=True,
                ),
                self.tile(
                    _("Clients owe us"),
                    self.short(owed["total"]),
                    _("{0} clients · {1} late").format(
                        len(owed["parties"]), self.short(owed["overdue"])
                    ),
                ),
                self.tile(
                    _("Pending bills to pay"),
                    self.short(bills["total"]),
                    _("{0} bills · {1} late").format(
                        len(bills["lines"]), self.short(bills["overdue"])
                    ),
                ),
            ],
        }
        months = t["by_month"]
        return self.slide(
            "till_date",
            "overview",
            _("Total till date"),
            _("{0}, all departments").format(self.till_label),
            [
                [tiles],
                [
                    self.department_mix(
                        q, t, _("Quotations and expense by department")
                    ),
                    self.columns(
                        _("Revenue and expense by month"),
                        [month_name(m["month"]) for m in months],
                        [
                            (
                                _("Revenue"),
                                REVENUE_COLOR,
                                [m["revenue"] for m in months],
                            ),
                            (
                                _("Expense"),
                                EXPENSE_COLOR,
                                [m["expense"] for m in months],
                            ),
                        ],
                        span=4,
                        empty=_("Nothing booked in this period"),
                    ),
                    self.expense_types(t, _("Expense by type")),
                ],
                [
                    self.party_table(
                        _("Top clients to collect from"), owed["parties"], _("Client")
                    ),
                    self.party_table(
                        _("Top suppliers to pay"), bills["parties"], _("Supplier")
                    ),
                ],
            ],
        )

    def this_month(self) -> dict:
        r = self.r
        p, b = r["period"], r["previous"]
        q, pq = p["quotes"], b["quotes"]
        before = self.before_word

        def under(text):
            return _("{0}: {1}").format(before, text)

        tiles = {
            "kind": "tiles",
            "span": 12,
            "tiles": [
                self.tile(
                    _("Quotations"), count(q["count"]), under(count(pq["count"]))
                ),
                self.tile(
                    _("Converted"),
                    count(q["converted"]),
                    f"{pct(q['rate'])} · {under(count(pq['converted']))}",
                    bar=q["rate"] or 0,
                ),
                self.tile(
                    _("Quotation amount"),
                    self.short(q["amount"]),
                    under(self.short(pq["amount"])),
                ),
                self.tile(
                    _("Revenue"),
                    self.short(p["revenue"]),
                    under(self.short(b["revenue"])),
                ),
                self.tile(
                    _("Expense"),
                    self.short(p["expense"]),
                    under(self.short(b["expense"])),
                ),
                self.tile(
                    _("Net profit"),
                    self.short(p["profit"]),
                    under(self.short(b["profit"])),
                    strong=True,
                ),
                self.tile(
                    _("Collected"),
                    self.short(p["collected"]),
                    under(self.short(b["collected"])),
                ),
            ],
        }
        dep = p["by_department"]
        invoices = r["invoices"]
        return self.slide(
            "this_month",
            "overview",
            _("This month: {0}").format(self.label) if not r["custom"] else self.label,
            _("{0}, with {1} under each figure.").format(
                self.period_dates, self.before
            ),
            [
                [tiles],
                [
                    self.department_mix(
                        q, p, _("Quotations and expense by department")
                    ),
                    self.bars(
                        _("Revenue and expense by department"),
                        [
                            (
                                _("ERP revenue"),
                                [(dep[ERP]["revenue"], DEPARTMENT_COLORS[ERP][0])],
                                self.short(dep[ERP]["revenue"]),
                            ),
                            (
                                _("ERP expense"),
                                [(dep[ERP]["expense"], DEPARTMENT_COLORS[ERP][1])],
                                self.short(dep[ERP]["expense"]),
                            ),
                            (
                                _("Digital Mktg revenue"),
                                [(dep[DM]["revenue"], DEPARTMENT_COLORS[DM][0])],
                                self.short(dep[DM]["revenue"]),
                            ),
                            (
                                _("Digital Mktg expense"),
                                [(dep[DM]["expense"], DEPARTMENT_COLORS[DM][1])],
                                self.short(dep[DM]["expense"]),
                            ),
                            (
                                _("Common expense"),
                                [
                                    (
                                        dep[COMMON]["expense"],
                                        DEPARTMENT_COLORS[COMMON][0],
                                    )
                                ],
                                self.short(dep[COMMON]["expense"]),
                            ),
                        ],
                        empty=_("Nothing booked in this period"),
                    ),
                    self.expense_types(p, _("Expense by type")),
                ],
                [
                    self.table(
                        [
                            (_("Client"), 3, ""),
                            (_("Department"), 3, ""),
                            (_("Invoiced"), 2, "r"),
                            (_("Balance"), 2, "r"),
                            (_("Status"), 2, "r"),
                        ],
                        [
                            [
                                i["customer_name"],
                                self.dot(i["department"]),
                                self.full(i["total"]),
                                cell(self.full(i["balance"]), bold=True),
                                badge(
                                    self.statuses[i["status"]],
                                    STATUS_BADGES[i["status"]],
                                ),
                            ]
                            for i in invoices[:OVERVIEW_ROWS]
                        ],
                        title=_("Invoices raised this month"),
                        note=_("including {0}").format(self.tax)
                        + (
                            f" · {_('{0} more on the invoices slide').format(len(invoices) - OVERVIEW_ROWS)}"
                            if len(invoices) > OVERVIEW_ROWS
                            else ""
                        ),
                        span=6,
                        empty=_("No invoice in this period"),
                    )
                    | {"plain": True},
                    self.table(
                        [
                            (_("Supplier"), 3.2, ""),
                            (_("Bill"), 2.2, ""),
                            (_("Due"), 2, "r"),
                            (_("To pay"), 2, "r"),
                            (_("Overdue by"), 1.8, "r"),
                        ],
                        [
                            [
                                b_["name"],
                                b_.get("invoice") or "",
                                date_text(b_["due_date"]),
                                cell(self.full(b_["outstanding"]), bold=True),
                                overdue_badge(b_["days"]),
                            ]
                            for b_ in r["new_bills"][:OVERVIEW_ROWS]
                        ],
                        title=_("New supplier bills still to pay"),
                        span=6,
                        empty=_("No new bill is waiting to be paid"),
                    )
                    | {"plain": True},
                ],
            ],
        )

    # --- 3 and 4: quotations --------------------------------------------------------

    def quotations_by_department(self) -> dict:
        r = self.r
        months = r["till"]["by_month"]
        labels = [month_name(m["month"]) for m in months]
        charts = []
        for d in (ERP, DM):
            strong, light = DEPARTMENT_COLORS[d]
            charts.append(
                self.columns(
                    _("{0}: quotation amount by month").format(self.departments[d]),
                    labels,
                    [
                        (
                            _("Quoted"),
                            light,
                            [m["quotes"][d]["quoted"] for m in months],
                        ),
                        (
                            _("Converted"),
                            strong,
                            [m["quotes"][d]["converted"] for m in months],
                        ),
                    ],
                    empty=_("No quotation in this period"),
                )
            )
        now, till = r["period"]["quotes"], r["till"]["quotes"]
        shown = [
            d
            for d in DEPARTMENTS
            if d != COMMON
            or now["by_department"][d]["count"]
            or till["by_department"][d]["count"]
        ]

        def figures(x):
            return [
                count(x["count"]),
                count(x["converted"]),
                pct(x["rate"]),
                self.full(x["amount"]),
                self.full(x["converted_amount"]),
            ]

        table = self.table(
            [
                (_("Department"), 2.4, ""),
                (_("This month") if not r["custom"] else _("This period"), 1.3, "r"),
                (_("Converted"), 1.3, "r"),
                (_("Rate"), 0.9, "r"),
                (_("Quoted"), 1.8, "r"),
                (_("Converted amount"), 1.9, "r"),
                (_("Till date"), 1.1, "r"),
                (_("Converted"), 1.3, "r"),
                (_("Rate"), 0.9, "r"),
                (_("Quoted"), 1.8, "r"),
                (_("Converted amount"), 1.9, "r"),
            ],
            [
                [self.dot(d)]
                + figures(now["by_department"][d])
                + figures(till["by_department"][d])
                for d in shown
            ],
            total=[_("Total")] + figures(now) + figures(till),
        )
        return self.slide(
            "quotations_by_department",
            "quotations",
            _("Quotations by department"),
            _("Quoted and converted, by month and by department."),
            [charts, [table]],
        )

    def quotations_this_month(self) -> dict:
        rows = self.r["quotations"]
        converted = [q for q in rows if q["converted"]]
        return self.slide(
            "quotations_this_month",
            "quotations",
            _("Quotations this month")
            if not self.r["custom"]
            else _("Quotations in this period"),
            _("Every quotation sent in {0}, before tax.").format(self.label),
            [
                [
                    self.table(
                        [
                            (_("Quotation"), 2, ""),
                            (_("Date"), 1.4, ""),
                            (_("Client"), 3.6, ""),
                            (_("Department"), 2.2, ""),
                            (_("Amount (excl. {0})").format(self.tax), 2, "r"),
                            (_("Status"), 1.4, "r"),
                        ],
                        [
                            [
                                q["name"],
                                date_text(q["date"]),
                                q["customer_name"],
                                self.dot(q["department"]),
                                cell(self.full(q["amount"]), bold=True),
                                badge(
                                    self.statuses[q["status"]],
                                    STATUS_BADGES[q["status"]],
                                ),
                            ]
                            for q in rows
                        ],
                        total=[
                            _("{0} quotations").format(len(rows)),
                            "",
                            "",
                            "",
                            self.full(sum(q["amount"] for q in rows)),
                            _("{0} converted").format(len(converted)),
                        ],
                        empty=_("No quotation in this period"),
                    )
                ]
            ],
        )

    # --- 5 to 7: the books ----------------------------------------------------------

    def revenue_expense_profit(self) -> dict:
        r = self.r
        t, p = r["till"], r["period"]
        months = t["by_month"]
        td = t["by_department"]

        def thousand(value):
            return signed(value, f"{value / 1000:,.1f}".replace("-", "−"))

        month_table = self.table(
            [(_("{0} thousand").format(symbol(self.currency)), 1.5, "")]
            + [(month_name(m["month"]), 1, "r") for m in months]
            + [(_("Till date"), 1.2, "r")],
            [
                [_("Revenue")]
                + [f"{m['revenue'] / 1000:,.1f}" for m in months]
                + [f"{t['revenue'] / 1000:,.1f}"],
                [_("Expense")]
                + [f"{m['expense'] / 1000:,.1f}" for m in months]
                + [f"{t['expense'] / 1000:,.1f}"],
            ],
            total=[cell(_("Net profit"), bold=True)]
            + [thousand(m["profit"]) for m in months]
            + [cell(f"{t['profit'] / 1000:,.1f}".replace("-", "−"), bold=True)],
        )

        def contribution(d):
            now, till = p["by_department"][d], td[d]
            return [
                self.dot(d),
                self.full(now["revenue"]),
                self.full(now["expense"]),
                signed(
                    now["revenue"] - now["expense"],
                    self.full(now["revenue"] - now["expense"]),
                )
                | {"bold": False},
                self.full(till["revenue"]),
                self.full(till["expense"]),
                signed(
                    till["revenue"] - till["expense"],
                    self.full(till["revenue"] - till["expense"]),
                )
                | {"bold": False},
            ]

        department_table = self.table(
            [
                (_("Department"), 2.2, ""),
                (
                    _("Revenue this month")
                    if not r["custom"]
                    else _("Revenue this period"),
                    2,
                    "r",
                ),
                (_("Own expense"), 2, "r"),
                (_("Contribution"), 2, "r"),
                (_("Revenue till date"), 2, "r"),
                (_("Own expense"), 2, "r"),
                (_("Contribution"), 2, "r"),
            ],
            [contribution(d) for d in DEPARTMENTS],
            total=[
                _("Total"),
                self.full(p["revenue"]),
                self.full(p["expense"]),
                self.full(p["profit"]),
                self.full(t["revenue"]),
                self.full(t["expense"]),
                self.full(t["profit"]),
            ],
        )
        return self.slide(
            "revenue_expense_profit",
            "books",
            _("Revenue, expense and profit"),
            _(
                "Month by month, and what each department brings in after its own costs."
            ),
            [
                [
                    self.columns(
                        _("Revenue and expense by month"),
                        [month_name(m["month"]) for m in months],
                        [
                            (
                                _("Revenue"),
                                REVENUE_COLOR,
                                [m["revenue"] for m in months],
                            ),
                            (
                                _("Expense"),
                                EXPENSE_COLOR,
                                [m["expense"] for m in months],
                            ),
                        ],
                        empty=_("Nothing booked in this period"),
                    ),
                    self.bars(
                        _("Till date by department"),
                        [
                            (
                                _("ERP revenue"),
                                [(td[ERP]["revenue"], DEPARTMENT_COLORS[ERP][0])],
                                self.short(td[ERP]["revenue"]),
                            ),
                            (
                                _("ERP expense"),
                                [(td[ERP]["expense"], DEPARTMENT_COLORS[ERP][1])],
                                self.short(td[ERP]["expense"]),
                            ),
                            (
                                _("Digital Mktg revenue"),
                                [(td[DM]["revenue"], DEPARTMENT_COLORS[DM][0])],
                                self.short(td[DM]["revenue"]),
                            ),
                            (
                                _("Digital Mktg expense"),
                                [(td[DM]["expense"], DEPARTMENT_COLORS[DM][1])],
                                self.short(td[DM]["expense"]),
                            ),
                            (
                                _("Common expense"),
                                [(td[COMMON]["expense"], DEPARTMENT_COLORS[COMMON][0])],
                                self.short(td[COMMON]["expense"]),
                            ),
                        ],
                        span=6,
                        empty=_("Nothing booked in this period"),
                    ),
                ],
                [month_table],
                [department_table],
            ],
        )

    def expense_by_type(self) -> dict:
        r = self.r
        t, p, b = r["till"], r["period"], r["previous"]

        def total(books, key):
            return sum(books["by_type"][key].values())

        till_total = t["expense"]
        order = sorted(EXPENSE_TYPE_KEYS, key=lambda k: -total(t, k))
        stacked = self.bars(
            _("Till date, by type and department"),
            [
                (
                    self.types[k],
                    [
                        (t["by_type"][k][d], DEPARTMENT_COLORS[d][0])
                        for d in DEPARTMENTS
                    ],
                    self.short(total(t, k)),
                )
                for k in order
            ],
            span=6,
            legend=[
                {"label": self.departments[d], "color": DEPARTMENT_COLORS[d][0]}
                for d in DEPARTMENTS
            ],
            empty=_("No expense in this period"),
        )
        month_order = sorted(EXPENSE_TYPE_KEYS, key=lambda k: -total(p, k))
        against = self.columns(
            _("This month against {0}").format(self.before_word)
            if not r["custom"]
            else _("This period against the one before"),
            [self.short_types[k] for k in month_order],
            [
                (
                    self.label.split(" ")[0] if not r["custom"] else _("This period"),
                    EXPENSE_COLOR,
                    [total(p, k) for k in month_order],
                ),
                (self.before_word, "#f2c6da", [total(b, k) for k in month_order]),
            ],
            empty=_("No expense in this period"),
        )

        def amount(value):
            return self.full(value) if abs(value) >= 0.5 else cell("—", muted=True)

        table = self.table(
            [
                (_("Expense type"), 2.2, ""),
                (_("ERP"), 1.3, "r"),
                (_("Digital Marketing"), 1.6, "r"),
                (_("Common"), 1.3, "r"),
                (
                    _("{0} total").format(self.label.split(" ")[0])
                    if not r["custom"]
                    else _("Period total"),
                    1.4,
                    "r",
                ),
                (self.before_word, 1.3, "r"),
                (_("Till date"), 1.4, "r"),
                (_("Share"), 0.9, "r"),
            ],
            [
                [self.types[k]]
                + [amount(p["by_type"][k][d]) for d in DEPARTMENTS]
                + [
                    self.full(total(p, k)),
                    self.full(total(b, k)),
                    self.full(total(t, k)),
                    pct(total(t, k) * 100 / till_total if till_total else None),
                ]
                for k in order
            ],
            total=[_("Total")]
            + [self.full(p["by_department"][d]["expense"]) for d in DEPARTMENTS]
            + [
                self.full(p["expense"]),
                self.full(b["expense"]),
                self.full(till_total),
                "100%" if till_total else "—",
            ],
        )
        return self.slide(
            "expense_by_type",
            "books",
            _("Expense by type"),
            _("What the money went on, this month, last month and till date."),
            [[stacked, against], [table]],
        )

    def expense_entries(self) -> dict:
        rows = self.r["expense_entries"]
        payments = {
            "paid": badge(_("Paid"), "good"),
            "unpaid": badge(_("Unpaid"), "info"),
            "overdue": badge(_("Overdue"), "bad"),
        }
        paid = sum(e["amount"] for e in rows if e["payment"] == "paid")
        return self.slide(
            "expense_entries",
            "books",
            _("Expense entries this month")
            if not self.r["custom"]
            else _("Expense entries in this period"),
            _("Every expense booked in {0}, paid or still to pay.").format(self.label),
            [
                [
                    self.table(
                        [
                            (_("Date"), 1.3, ""),
                            (_("Expense type"), 2, ""),
                            (_("Department"), 1.9, ""),
                            (_("Details"), 3.6, ""),
                            (_("Source"), 1.6, ""),
                            (_("Amount"), 1.4, "r"),
                            (_("Payment"), 1.3, "r"),
                        ],
                        [
                            [
                                date_text(e["date"]),
                                self.types[e["type"]],
                                self.dot(e["department"]),
                                e["details"],
                                e["source"],
                                self.full(e["amount"]),
                                payments.get(e["payment"], payments["unpaid"]),
                            ]
                            for e in rows
                        ],
                        total=[
                            _("{0} entries").format(len(rows)),
                            "",
                            "",
                            "",
                            "",
                            self.full(sum(e["amount"] for e in rows)),
                            _("{0} paid").format(self.full(paid)),
                        ],
                        empty=_("No expense in this period"),
                    )
                ]
            ],
        )

    # --- 8: invoices ----------------------------------------------------------------

    def invoices_and_collections(self) -> dict:
        rows = self.r["invoices"]
        invoiced = sum(i["total"] for i in rows)
        collected = sum(i["collected"] for i in rows)
        unpaid = [i for i in rows if i["balance"] > 0.005]
        late = [i for i in rows if i["status"] == "overdue"]
        tiles = {
            "kind": "tiles",
            "span": 12,
            "tiles": [
                self.tile(
                    _("Invoiced including {0}").format(self.tax),
                    self.full(invoiced),
                    _("{0} invoices").format(len(rows)),
                ),
                self.tile(
                    _("Collected"),
                    self.full(collected),
                    _("{0} of this month's invoices").format(
                        pct(collected * 100 / invoiced if invoiced else None)
                    ),
                ),
                self.tile(
                    _("Still unpaid"),
                    self.full(sum(i["balance"] for i in unpaid)),
                    _("{0} invoices").format(len(unpaid)),
                ),
                self.tile(
                    _("Already overdue"),
                    self.full(sum(i["balance"] for i in late)),
                    _("{0} invoices").format(len(late)),
                ),
            ],
        }
        table = self.table(
            [
                (_("Invoice"), 1.5, ""),
                (_("Date"), 1.3, ""),
                (_("Client"), 2.4, ""),
                (_("Department"), 2, ""),
                (_("Net"), 1.3, "r"),
                (self.tax, 1.1, "r"),
                (_("Total"), 1.3, "r"),
                (_("Collected"), 1.3, "r"),
                (_("Balance"), 1.3, "r"),
                (_("Due"), 1.3, "r"),
                (_("Status"), 1.3, "r"),
            ],
            [
                [
                    i["name"],
                    date_text(i["date"]),
                    i["customer_name"],
                    self.dot(i["department"]),
                    self.full(i["net"]),
                    self.full(i["tax"]),
                    self.full(i["total"]),
                    self.full(i["collected"]),
                    cell(self.full(i["balance"]), bold=True),
                    date_text(i["due_date"]),
                    badge(self.statuses[i["status"]], STATUS_BADGES[i["status"]]),
                ]
                for i in rows
            ],
            total=[
                _("Total"),
                "",
                "",
                "",
                self.full(sum(i["net"] for i in rows)),
                self.full(sum(i["tax"] for i in rows)),
                self.full(invoiced),
                self.full(collected),
                self.full(invoiced - collected),
                "",
                "",
            ],
            empty=_("No invoice in this period"),
        )
        return self.slide(
            "invoices",
            "invoices",
            _("Invoices and collections this month")
            if not self.r["custom"]
            else _("Invoices and collections in this period"),
            _(
                "Every invoice raised in {0}, what came in, and what is still unpaid."
            ).format(self.label),
            [[tiles], [table]],
        )

    # --- 9 to 12: what is owed ------------------------------------------------------

    def ageing(self) -> dict:
        r = self.r

        def card(title, owed, counted):
            return {
                "kind": "ageing",
                "span": 6,
                "title": title,
                "total": self.full(owed["total"]),
                "counted": counted,
                "bands": [
                    {
                        "label": self.bands[band],
                        "color": BAND_COLORS[band],
                        "count": count(owed["bands"][band]["count"]),
                        "amount": self.full(owed["bands"][band]["amount"]),
                        "share": owed["bands"][band]["share"],
                        "share_text": pct(owed["bands"][band]["share"]),
                    }
                    for band in BANDS
                ],
            }

        return self.slide(
            "ageing",
            "owed",
            _("Overdue ageing: clients and suppliers"),
            _(
                "How late the money is, counted from the due date to {0}. Each invoice and bill sits in its own band."
            ).format(date_text(r["as_on"])),
            [
                [
                    card(_("Clients owe us"), r["owed"], _("Clients")),
                    card(_("We owe suppliers"), r["bills"], _("Bills")),
                ]
            ],
        )

    def outstanding_clients(self) -> dict:
        owed = self.r["owed"]
        return self.slide(
            "outstanding_clients",
            "owed",
            _("Outstanding clients"),
            _(
                "What each client owes on open invoices as on {0}, largest first, overdue from the oldest invoice."
            ).format(date_text(self.r["as_on"])),
            [
                [
                    self.table(
                        [
                            (_("Client"), 4, ""),
                            (_("Code"), 1.6, ""),
                            (_("Outstanding"), 2, "r"),
                            (_("Overdue"), 2, "r"),
                            (_("Share"), 1, "r"),
                            (_("Oldest due"), 1.6, "r"),
                            (_("Overdue by"), 1.5, "r"),
                        ],
                        [
                            [
                                cell(p["name"], bold=True),
                                p["party"] or "",
                                self.full(p["outstanding"]),
                                self.full(p["overdue"]),
                                f"{p['share']:.1f}%",
                                date_text(p["oldest_due"]),
                                overdue_badge(p["days"]),
                            ]
                            for p in owed["parties"]
                        ],
                        total=[
                            _("{0} clients").format(len(owed["parties"])),
                            "",
                            self.full(owed["total"]),
                            self.full(owed["overdue"]),
                            "100%" if owed["total"] else "—",
                            "",
                            "",
                        ],
                        empty=_("No client owes anything"),
                    )
                ]
            ],
        )

    def outstanding_suppliers(self) -> dict:
        bills = self.r["bills"]
        return self.slide(
            "outstanding_suppliers",
            "owed",
            _("Outstanding suppliers"),
            _(
                "Pending bills grouped by supplier, largest first, with days overdue from the oldest bill."
            ),
            [
                [
                    self.table(
                        [
                            (_("Supplier"), 4, ""),
                            (_("Bills"), 0.9, "r"),
                            (_("To pay"), 2, "r"),
                            (_("Overdue"), 2, "r"),
                            (_("Share"), 1, "r"),
                            (_("Oldest due"), 1.6, "r"),
                            (_("Overdue by"), 1.5, "r"),
                        ],
                        [
                            [
                                cell(p["name"], bold=True),
                                count(p["count"]),
                                self.full(p["outstanding"]),
                                self.full(p["overdue"]),
                                f"{p['share']:.1f}%",
                                date_text(p["oldest_due"]),
                                overdue_badge(p["days"]),
                            ]
                            for p in bills["parties"]
                        ],
                        total=[
                            _("{0} suppliers").format(len(bills["parties"])),
                            count(len(bills["lines"])),
                            self.full(bills["total"]),
                            self.full(bills["overdue"]),
                            "100%" if bills["total"] else "—",
                            "",
                            "",
                        ],
                        empty=_("No supplier bill is waiting to be paid"),
                    )
                ]
            ],
        )

    def pending_bills(self) -> dict:
        lines = self.r["bills"]["lines"]
        return self.slide(
            "pending_bills",
            "owed",
            _("Pending bills to pay"),
            _("Every unpaid supplier bill, oldest due date first."),
            [
                [
                    self.table(
                        [
                            (_("Supplier"), 4, ""),
                            (_("Bill"), 2, ""),
                            (_("Due"), 1.5, "r"),
                            (_("Overdue by"), 1.5, "r"),
                            (_("To pay"), 1.8, "r"),
                        ],
                        [
                            [
                                cell(line["name"], bold=True),
                                line.get("invoice") or "",
                                date_text(line["due_date"]),
                                overdue_badge(line["days"]),
                                self.full(line["outstanding"]),
                            ]
                            for line in lines
                        ],
                        total=[
                            _("All bills"),
                            _("{0} bills").format(len(lines)),
                            "",
                            "",
                            self.full(sum(line["outstanding"] for line in lines)),
                        ],
                        empty=_("No supplier bill is waiting to be paid"),
                    )
                    | {
                        "compact": True,
                        "page_total": True,
                        "amounts": [line["outstanding"] for line in lines],
                        "currency": self.currency,
                    }
                ]
            ],
        )

    # --- 13: cash -------------------------------------------------------------------

    def cash_flow(self) -> dict:
        r = self.r
        c = r["cash"]
        tiles = {
            "kind": "tiles",
            "span": 12,
            "tiles": [
                self.tile(
                    _("Opening balance"), self.full(c["opening"]), date_text(r["first"])
                ),
                self.tile(
                    _("Came in"),
                    self.full(c["inflow"]),
                    _("client payments and other receipts"),
                ),
                self.tile(
                    _("Went out"), self.full(c["outflow"]), _("salaries, bills, claims")
                ),
                self.tile(
                    _("Closing balance"),
                    self.full(c["closing"]),
                    date_text(r["last"]),
                    strong=True,
                ),
            ],
        }
        accounts = c["accounts"]
        shown = accounts[:4]
        return self.slide(
            "cash_flow",
            "cash",
            _("Cash flow"),
            _(
                "What came in and went out in {0}, and each account's balance. Money moved between the company's own accounts is left out."
            ).format(self.label),
            [
                [tiles],
                [
                    self.bars(
                        _("In and out"),
                        [
                            (
                                _("Opening"),
                                [(c["opening"], "#94a3b8")],
                                self.full(c["opening"]),
                            ),
                            (
                                _("Came in"),
                                [(c["inflow"], REVENUE_COLOR)],
                                self.full(c["inflow"]),
                            ),
                            (
                                _("Went out"),
                                [(c["outflow"], EXPENSE_COLOR)],
                                self.full(c["outflow"]),
                            ),
                            (
                                _("Closing"),
                                [(c["closing"], DEPARTMENT_COLORS[ERP][0])],
                                self.full(c["closing"]),
                            ),
                        ],
                        span=6,
                        empty=_("No cash or bank movement in this period"),
                    ),
                    {
                        **self.bars(
                            _("Closing balance by account"),
                            [
                                (
                                    a["account"],
                                    [(flt(a["closing"]), DEPARTMENT_COLORS[ERP][0])],
                                    self.full(a["closing"]),
                                )
                                for a in shown
                            ],
                            span=6,
                            empty=_("The ERP site has no cash or bank account"),
                        ),
                        "table": self.table(
                            [
                                (_("Account"), 3, ""),
                                (_("Opening"), 1.4, "r"),
                                (_("Closing"), 1.4, "r"),
                            ],
                            [
                                [
                                    a["account"],
                                    self.full(a["opening"]),
                                    self.full(a["closing"]),
                                ]
                                for a in accounts
                            ],
                        ),
                    },
                ],
                [
                    self.bars(
                        _("Can we pay the bills?"),
                        [
                            (
                                _("Cash and bank"),
                                [(c["closing"], DEPARTMENT_COLORS[ERP][0])],
                                self.full(c["closing"]),
                            ),
                            (
                                _("Overdue bills"),
                                [(r["bills"]["overdue"], "#d63b2f")],
                                self.full(r["bills"]["overdue"]),
                            ),
                            (
                                _("Overdue from clients"),
                                [(r["owed"]["overdue"], REVENUE_COLOR)],
                                self.full(r["owed"]["overdue"]),
                            ),
                        ],
                        span=12,
                    )
                ],
            ],
        )

    # --- 14: the review -------------------------------------------------------------

    def review(self) -> dict:
        r = self.r
        p, b, t = r["period"], r["previous"], r["till"]
        q, pq, tq = p["quotes"], b["quotes"], t["quotes"]
        owed, bills, c, pc = r["owed"], r["bills"], r["cash"], b["cash"]
        dash = "—"
        labels = [self.label, self.before, _("Till date")]

        def money_row(label, now, before, till=None, tone=False):
            row = {
                "label": label,
                "now": self.full(now),
                "before": self.full(before),
                "till": dash if till is None else self.full(till),
            }
            if tone:
                row["tones"] = [
                    ("good" if v > 0.5 else "bad" if v < -0.5 else None)
                    for v in (now, before, till if till is not None else 0)
                ]
            return row

        cards = [
            {
                "title": _("Quotations"),
                "rows": [
                    {
                        "label": _("Quotations sent"),
                        "now": count(q["count"]),
                        "before": count(pq["count"]),
                        "till": count(tq["count"]),
                    },
                    {
                        "label": _("Converted"),
                        "now": count(q["converted"]),
                        "before": count(pq["converted"]),
                        "till": count(tq["converted"]),
                    },
                    money_row(
                        _("Quotation amount"), q["amount"], pq["amount"], tq["amount"]
                    ),
                    money_row(
                        _("Converted amount"),
                        q["converted_amount"],
                        pq["converted_amount"],
                        tq["converted_amount"],
                    ),
                ],
            },
            {
                "title": _("Revenue, expense and profit"),
                "rows": [
                    money_row(
                        _("ERP revenue"),
                        p["by_department"][ERP]["revenue"],
                        b["by_department"][ERP]["revenue"],
                        t["by_department"][ERP]["revenue"],
                    ),
                    money_row(
                        _("Digital Marketing revenue"),
                        p["by_department"][DM]["revenue"],
                        b["by_department"][DM]["revenue"],
                        t["by_department"][DM]["revenue"],
                    ),
                    money_row(
                        _("Total expense"), p["expense"], b["expense"], t["expense"]
                    ),
                    money_row(
                        _("Net profit"),
                        p["profit"],
                        b["profit"],
                        t["profit"],
                        tone=True,
                    ),
                ],
            },
            {
                "title": _("Clients and suppliers"),
                "rows": [
                    money_row(_("Clients owe us"), owed["total"], b["owed"]),
                    money_row(
                        _("Overdue from clients"), owed["overdue"], b["owed_overdue"]
                    ),
                    money_row(_("Pending bills to pay"), bills["total"], b["bills"]),
                    money_row(_("Overdue bills"), bills["overdue"], b["bills_overdue"]),
                ],
            },
            {
                "title": _("Cash"),
                "rows": [
                    money_row(_("Opening balance"), c["opening"], pc["opening"]),
                    money_row(_("Came in"), c["inflow"], pc["inflow"]),
                    money_row(_("Went out"), c["outflow"], pc["outflow"]),
                    money_row(_("Closing balance"), c["closing"], pc["closing"]),
                ],
            },
        ]

        def follow(parties):
            return ", ".join(
                f"{p['name']} ({self.full(p['outstanding'])}"
                + (
                    f", {_('{0} days').format(p['days'])})"
                    if p["days"] > 0
                    else f", {_('not due')})"
                )
                for p in parties[:FOLLOW_UPS]
            ) or _("Nothing to follow up.")

        return self.slide(
            "review",
            "review",
            _("Monthly finance review") if not r["custom"] else _("Finance review"),
            _("{0} against {1} and the total till date.").format(
                self.label, self.before
            ),
            [
                [
                    {"kind": "review", "span": 6, "labels": labels, **card}
                    for card in cards[:2]
                ],
                [
                    {"kind": "review", "span": 6, "labels": labels, **card}
                    for card in cards[2:]
                ],
                [
                    {
                        "kind": "follow",
                        "span": 12,
                        "title": _("Follow up first"),
                        "lines": [
                            {"lead": _("Collect:"), "text": follow(owed["parties"])},
                            {"lead": _("Pay:"), "text": follow(bills["parties"])},
                        ],
                    }
                ],
            ],
        )
