"""HR → Leave → Download leave report (docs/hr-dashboard.md, "Employee leave balance
report"): a PDF with each employee's entitlement and balance of each leave type. Read from
the ERP site as the signed-in person; reasons for leave are never passed on."""

import textwrap
from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, formatdate, getdate, nowdate

from helpdesk import report_slides as slides
from helpdesk.api.hr_dashboard import ERP_ERRORS, HR_PAGES, HrSite, erp_error
from helpdesk.api.hr_report import (
    employee_choices,
    employee_records,
    erp_data,
    erp_status,
    require_access,
    staff_rows,
    tidy,
)
from helpdesk.api.performance import visible_employees

# the longest period the ERP site answers for, in days from its first to its last
MAX_SPAN = 366
# a slide cuts off what runs past it, so its rows are counted by their height, in pixels: the
# room under the table's head, a row's padding and a line of its text
TABLE_HEIGHT = 470
ROW_PADDING = 18
LINE_HEIGHT = 19
# the characters a line holds in each column whose text can wrap, on the narrow side
LINE_CHARS = {
    "employee": 9,
    "name": 16,
    "department": 14,
    "designation": 12,
    "branch": 9,
    "leave_type": 10,
}
APPROVAL_STATUSES = ("Open", "Approved", "Rejected")
LEAVE_STATUSES = ("Upcoming", "On leave", "Completed")
# the filters on the employee, as rows name them
PERSON_FILTERS = ("department", "branch", "designation")


@frappe.whitelist()
def get_filters() -> dict:
    """What the download's filters offer, or why the ERP site can't be asked."""
    require_access(*HR_PAGES)
    today = getdate(nowdate())
    erp = erp_data(today, today, [])
    status = erp_status(erp)
    if not status["available"]:
        return {"erp": status}
    staff = listed_staff(erp)
    start, end = date(today.year, 1, 1), date(today.year, 12, 31)
    try:
        people = with_branches(staff)
        records = [*allocations(start, end), *applications(start, end)]
    except ERP_ERRORS as e:
        return {"erp": {"available": False, "reason": erp_error(e)}}
    listed = {p["employee"] for p in people.values()}
    return {
        "erp": status,
        "employees": employee_choices(staff),
        "leave_types": sorted(
            {r["leave_type"] for r in records if r["employee"] in listed}
        ),
        **{
            f"{key}_options": sorted({p[key] for p in people.values() if p[key]})
            for key in PERSON_FILTERS
        },
    }


@frappe.whitelist()
def export_report(
    from_date: str,
    to_date: str,
    employee: str | None = None,
    department: str | None = None,
    branch: str | None = None,
    designation: str | None = None,
    leave_type: str | None = None,
    approval_status: str | None = None,
    leave_status: str | None = None,
):
    """The report of from_date..to_date as a PDF, narrowed by the filters given."""
    require_access(*HR_PAGES)
    start, end = read_period(from_date, to_date)
    if approval_status and approval_status not in APPROVAL_STATUSES:
        frappe.throw(_("Unknown approval status."))
    if leave_status and leave_status not in LEAVE_STATUSES:
        frappe.throw(_("Unknown leave status."))
    filters = {
        "employee": employee,
        "department": department,
        "branch": branch,
        "designation": designation,
        "leave_type": leave_type,
        "approval_status": approval_status,
        "leave_status": leave_status,
    }
    report = build(start, end, filters)
    slides.send_deck(
        balance_deck(report),
        _("Employee leave balance report"),
        f"employee-leave-balance-{start}-to-{end}",
    )


def read_period(from_date: str, to_date: str) -> tuple[date, date]:
    start, end = getdate(from_date), getdate(to_date)
    if not start or not end or end < start:
        frappe.throw(_("Pick a start date and an end date on or after it."))
    if date_diff(end, start) > MAX_SPAN:
        frappe.throw(_("Pick a period of at most a year."))
    if start > getdate(nowdate()):
        frappe.throw(_("Pick a start date that isn't after today."))
    return start, end


def build(start: date, end: date, filters: dict) -> dict:
    """Leave taken and balances are as of `end`, or today while the period runs, so a
    balance never counts leave not yet taken; pending leave is the whole period's."""
    today = getdate(nowdate())
    as_of = min(end, today)
    erp = answered(erp_data(start, as_of, []))
    staff = listed_staff(erp)
    try:
        people = with_branches(staff)
        allocated = allocations(start, as_of)
        applied = applications(start, end)
    except ERP_ERRORS as e:
        frappe.throw(erp_error(e))
    before = {}
    if any(a["from_date"] < start for a in allocated):
        eve = add_days(start, -1)
        before = answered(erp_data(eve, eve, [])).get("leave_balances") or {}
    chosen = {
        key: person
        for key, person in people.items()
        if (not filters.get("employee") or key == filters["employee"])
        and all(not filters.get(f) or person[f] == filters[f] for f in PERSON_FILTERS)
    }
    rows = balance_rows(chosen, start, end, erp, before, allocated, applied)
    if filters.get("leave_type"):
        rows = [r for r in rows if r["leave_type"] == filters["leave_type"]]
    if filters.get("approval_status") or filters.get("leave_status"):
        matching = {
            (a["employee"], a["leave_type"])
            for a in applied
            if application_matches(a, filters, today)
        }
        rows = [r for r in rows if (r["employee"], r["leave_type"]) in matching]
    picked = people.get(filters.get("employee"))
    return {
        "from_date": start,
        "to_date": end,
        "as_of": as_of,
        "filters": {**filters, "employee": picked["name"] if picked else None},
        "rows": rows,
    }


def answered(erp: dict | None) -> dict:
    """The ERP site's answer; refused when there is none, as a PDF of dashes would pass
    for a report."""
    status = erp_status(erp)
    if not status["available"]:
        frappe.throw(
            _(
                "The leave report comes from the ERP site, which didn't answer: {0}"
            ).format(status["reason"])
        )
    return erp


def listed_staff(erp: dict) -> dict[str, dict]:
    """The active employees the HR pages show the signed-in person."""
    everyone = visible_employees(features=HR_PAGES)
    return staff_rows(everyone, employee_records(erp, everyone, HR_PAGES))


def with_branches(staff: dict[str, dict]) -> dict[str, dict]:
    """{staff key: employee, name, department, designation, branch}."""
    branches = {
        row["name"]: row["branch"]
        for row in hrms_rows(
            "Employee", ["name", "branch"], [["status", "=", "Active"]]
        )
    }
    return {
        key: {
            "employee": person["employee"],
            "name": person["name"],
            "department": person["team"],
            "designation": person["designation"],
            "branch": branches.get(person["employee"]),
        }
        for key, person in staff.items()
    }


def hrms_rows(doctype: str, fields: list[str], filters: list) -> list[dict]:
    rows = HrSite().rows(doctype, fields, filters)
    if rows is None:
        frappe.throw(_("HRMS isn't installed on the ERP site, so it has no leave."))
    return rows


def allocations(start: date, end: date) -> list[dict]:
    """The submitted Leave Allocations in force on any day of start..end."""
    rows = hrms_rows(
        "Leave Allocation",
        [
            "employee",
            "leave_type",
            "from_date",
            "to_date",
            "new_leaves_allocated",
            "total_leaves_allocated",
            "docstatus",
        ],
        [
            ["docstatus", "=", 1],
            ["from_date", "<=", str(end)],
            ["to_date", ">=", str(start)],
        ],
    )
    return [r for r in with_dates(rows, start, end) if cint(r["docstatus"]) == 1]


def applications(start: date, end: date) -> list[dict]:
    """The Leave Applications touching start..end: waiting for approval, approved or
    rejected. A decision counts once submitted, as everywhere else."""
    rows = hrms_rows(
        "Leave Application",
        [
            "employee",
            "leave_type",
            "from_date",
            "to_date",
            "total_leave_days",
            "status",
            "docstatus",
        ],
        [
            ["from_date", "<=", str(end)],
            ["to_date", ">=", str(start)],
            ["status", "in", list(APPROVAL_STATUSES)],
            ["docstatus", "<", 2],
        ],
    )
    return [
        r
        for r in with_dates(rows, start, end)
        if r["status"] in APPROVAL_STATUSES
        and cint(r["docstatus"]) == (0 if r["status"] == "Open" else 1)
    ]


def with_dates(rows: list[dict], start: date, end: date) -> list[dict]:
    """`rows` with dates as dates, those touching start..end only: HrSite leaves a filter
    to us when the site ignored it."""
    rows = [
        {**r, "from_date": getdate(r["from_date"]), "to_date": getdate(r["to_date"])}
        for r in rows
    ]
    return [r for r in rows if r["from_date"] <= end and r["to_date"] >= start]


def balance_rows(
    people: dict[str, dict],
    start: date,
    end: date,
    erp: dict,
    before: dict,
    allocated: list[dict],
    applied: list[dict],
) -> list[dict]:
    """A row per employee and leave type they were allocated, took or asked for, by name;
    someone with none has one row without a type. What an allocation would say is None for
    a type they have none of (leave without pay)."""
    given, taken, pending = defaultdict(list), defaultdict(float), defaultdict(float)
    for allocation in allocated:
        given[allocation["employee"], allocation["leave_type"]].append(allocation)
    for leave in erp.get("leaves") or []:
        taken[leave["employee"], leave["leave_type"]] += flt(leave["days"])
    for leave in applied:
        if leave["status"] == "Open":
            pending[leave["employee"], leave["leave_type"]] += days_inside(
                leave, start, end
            )
    left = erp.get("leave_balances") or {}
    types = defaultdict(set)
    for employee, leave_type in (*given, *taken, *pending):
        types[employee].add(leave_type)
    year = str(start.year) if start.year == end.year else f"{start.year}–{end.year}"
    rows = []
    for person in sorted(people.values(), key=lambda p: p["name"].lower()):
        employee = person["employee"]
        for leave_type in sorted(types[employee]) or [None]:
            key = (employee, leave_type)
            opening, new = entitlement(
                given[key], start, (before.get(employee) or {}).get(leave_type)
            )
            rows.append(
                {
                    **person,
                    "leave_type": leave_type,
                    "opening": opening,
                    "allocated": new,
                    "taken": tidy(taken[key]),
                    "pending": tidy(pending[key]),
                    "balance": number((left.get(employee) or {}).get(leave_type)),
                    "year": year,
                }
            )
    return rows


def entitlement(
    allocated: list[dict], start: date, left_before: float | None
) -> tuple[float | None, float | None]:
    """(opening balance, newly allocated) of one leave type. An allocation already running
    when the period starts opens with what was left the day before; else the first one of
    the period opens with the days it carried forward."""
    if not allocated:
        return None, None
    starting = sorted(
        (a for a in allocated if a["from_date"] >= start), key=lambda a: a["from_date"]
    )
    new = tidy(sum(flt(a["new_leaves_allocated"]) for a in starting))
    if len(starting) < len(allocated):
        return number(left_before), new
    first = starting[0]
    carried = flt(first["total_leaves_allocated"]) - flt(first["new_leaves_allocated"])
    return tidy(carried), new


def number(days) -> float | None:
    return None if days is None else tidy(flt(days))


def days_inside(leave: dict, start: date, end: date) -> float:
    """An application's days inside start..end. The ERP site counts them without holidays,
    so one reaching past the period is shared out by its calendar days."""
    first, last = leave["from_date"], leave["to_date"]
    inside = date_diff(min(last, end), max(first, start)) + 1
    return flt(leave["total_leave_days"]) * inside / (date_diff(last, first) + 1)


def application_matches(leave: dict, filters: dict, today: date) -> bool:
    """Whether one application has both the statuses asked for. Without an approval status,
    rejected leave isn't upcoming, under way or completed."""
    approval = filters.get("approval_status")
    if approval and leave["status"] != approval:
        return False
    if not filters.get("leave_status"):
        return True
    if not approval and leave["status"] == "Rejected":
        return False
    if leave["from_date"] > today:
        when = "Upcoming"
    elif leave["to_date"] < today:
        when = "Completed"
    else:
        when = "On leave"
    return when == filters["leave_status"]


def balance_deck(report: dict) -> "slides.Deck":
    rows = report["rows"]
    day = lambda value: formatdate(value, "d MMM yyyy")  # noqa: E731
    period = f"{day(report['from_date'])} – {day(report['to_date'])}"
    title = _("Employee leave balance report")
    picked = filters_text(report["filters"])
    deck = slides.Deck(f"{title} · {period}", period)
    lede = _("Each employee's leave entitlement and the balance left on {0}.").format(
        day(report["as_of"])
    )
    deck.cover(
        title,
        period,
        f"{lede} {picked}".strip(),
        [
            (_("Employees"), len({r["employee"] for r in rows})),
            (_("Days taken"), tidy(sum(r["taken"] for r in rows))),
            (_("Days pending"), tidy(sum(r["pending"] for r in rows))),
            (_("Days left"), tidy(sum(r["balance"] or 0 for r in rows))),
        ],
    )
    columns = [
        {"key": "number", "label": _("Sl. No."), "width": "4%"},
        {"key": "employee", "label": _("Employee ID"), "width": "9%"},
        {"key": "name", "label": _("Employee name"), "width": "14%"},
        {"key": "department", "label": _("Department"), "width": "12%"},
        {"key": "designation", "label": _("Designation"), "width": "11%"},
        {"key": "branch", "label": _("Branch"), "width": "8%"},
        {"key": "leave_type", "label": _("Leave type"), "width": "9%"},
        *(
            {"key": key, "label": label, "num": True, "wrap": True, "width": "7%"}
            for key, label in (
                ("opening", _("Opening leave balance")),
                ("allocated", _("Total leave allocated")),
                ("taken", _("Total leave taken")),
                ("pending", _("Pending leave")),
                ("balance", _("Leave balance")),
            )
        ),
        {"key": "year", "label": _("Year"), "num": True},
    ]
    note = _(
        "Days. Taken and balance are as of {0}; pending is leave waiting for approval. — means no allocation."
    ).format(day(report["as_of"]))
    numbered = [
        # a blank is a dash on the slide, as None is
        {k: None if v == "" else v for k, v in {"number": i, **row}.items()}
        for i, row in enumerate(rows, 1)
    ]
    for page in slide_pages(numbered):
        deck.table(
            _("Leave balance by employee"),
            note,
            columns,
            page,
            _("No leave matches these filters."),
            size=len(page),
        )
    return deck


def slide_pages(rows: list[dict]) -> list[list[dict]]:
    """`rows` split into slides by the height they need; one empty slide without any."""
    pages, room = [[]], TABLE_HEIGHT
    for row in rows:
        lines = max(
            len(textwrap.wrap(str(row[key] or "—"), chars))
            for key, chars in LINE_CHARS.items()
        )
        height = ROW_PADDING + lines * LINE_HEIGHT
        if pages[-1] and height > room:
            pages.append([])
            room = TABLE_HEIGHT
        pages[-1].append(row)
        room -= height
    return pages


def filters_text(filters: dict) -> str:
    """ "Department: Sales · Leave type: Casual Leave"."""
    labels = {
        "employee": _("Employee"),
        "department": _("Department"),
        "branch": _("Branch"),
        "designation": _("Designation"),
        "leave_type": _("Leave type"),
        "approval_status": _("Approval status"),
        "leave_status": _("Leave status"),
    }
    return " · ".join(
        f"{label}: {filters[key]}" for key, label in labels.items() if filters.get(key)
    )
