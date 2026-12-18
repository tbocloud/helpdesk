"""HR → Leave (docs/hr-dashboard.md): every employee's leave balances, the leave they took
this year, whether they are away today and their next leave. Balances and the year's leave
are the ERP site's (TBO Smart's get_hr_data, as the HR pages read it); today and the leave
ahead are the HR dashboard's. Reasons for leave are never passed on."""

from collections import Counter, defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate, nowdate

from helpdesk.api.hr_dashboard import (
    UPCOMING_DAYS,
    HrSite,
    leave_today,
    ranked,
    upcoming_leave,
)
from helpdesk.api.hr_report import (
    employee_records,
    erp_data,
    erp_status,
    headcount,
    require_access,
    staff_rows,
    tidy,
    usable,
)
from helpdesk.api.performance import visible_employees
from helpdesk.integrations.crm.leads import LeadsError
from helpdesk.work_calendar import day_off_reason
from helpdesk.work_hours import is_working_day


@frappe.whitelist()
def get_employee_leave() -> dict:
    """Everyone's leave: those away today first, then by name."""
    require_access()
    today = getdate(nowdate())
    # 1 January to today, so the balances are today's
    erp = erp_data(date(today.year, 1, 1), today, [])
    staff = staff_rows(visible_employees(), employee_records(erp))
    people = people_rows(staff, erp, today)
    return {
        "today": str(today),
        "year": today.year,
        "erp": erp_status(erp),
        "leave_types": leave_types(people),
        "people": people,
    }


def people_rows(staff: dict, erp: dict | None, today) -> list[dict]:
    data = usable(erp)
    balances = data.get("leave_balances") or {}
    taken = taken_by_employee(data)
    away = {leave["user"]: leave for leave in leave_today(staff, today, erp)}
    ahead = defaultdict(list)
    for leave in upcoming_leave(staff, today):
        ahead[leave["user"]].append(leave)
    rows = []
    for user, person in staff.items():
        leaves = taken[person["employee"]]
        rows.append(
            {
                "user": user,
                "name": person["name"],
                "department": person["team"],
                "designation": person["designation"],
                "away": away.get(user),
                "upcoming": ahead[user],
                "leaves": leaves,
                # unknown, not 0, without the ERP: the hub mirrors only recent leave
                "taken": tidy(sum(leave["days"] for leave in leaves))
                if "leaves" in data
                else None,
                "balance": balances.get(person["employee"]) or {},
            }
        )
    return sorted(rows, key=lambda r: (r["away"] is None, r["name"].lower()))


def taken_by_employee(data: dict) -> dict[str, list[dict]]:
    """{employee: their approved leave this year up to today, latest first}."""
    out = defaultdict(list)
    for leave in data.get("leaves") or []:
        out[leave["employee"]].append(
            {
                "leave_type": leave.get("leave_type"),
                "from_date": str(leave["from_date"]),
                "to_date": str(leave["to_date"]),
                "days": tidy(flt(leave.get("days"))),
            }
        )
    for leaves in out.values():
        leaves.sort(key=lambda leave: leave["from_date"], reverse=True)
    return out


def leave_types(people: list[dict]) -> list[str]:
    """The leave types anyone has a balance of, the most common first."""
    counts = Counter(kind for p in people for kind in p["balance"])
    return sorted(counts, key=lambda kind: (-counts[kind], kind))


# --- the Leave dashboard (/hr/leave) -------------------------------------------------


@frappe.whitelist()
def get_leave_dashboard() -> dict:
    """The Leave step's dashboard (docs/hr-dashboard.md, "Leave dashboard"): who is out
    today, the year's leave by month and type, this month by department, a calendar of
    people on leave each day, average balances against what was allocated, and the leave
    in the next 30 days. Requests waiting for approval are the leave_requests part."""
    require_access()
    today = getdate(nowdate())
    start = date(today.year, 1, 1)
    # 1 January to today: the year's leave so far, and today's balances
    erp = erp_data(start, today, [])
    records = employee_records(erp)
    staff = staff_rows(visible_employees(), records)
    taken = year_leaves(staff, erp, start, today)
    ahead = upcoming_leave(staff, today)
    by_month = defaultdict(float)
    for leave in taken:
        for month, days in month_split(leave, start, today).items():
            by_month[month] += days
    balances = usable(erp).get("leave_balances") or {}
    return {
        "today": str(today),
        "erp": erp_status(erp),
        "headcount": headcount(records, today) if records is not None else len(staff),
        "out_today": leave_today(staff, today, erp),
        "by_month": [
            {"month": f"{today.year}-{m:02d}", "days": tidy(by_month[m])}
            for m in range(1, today.month + 1)
        ],
        "by_type": ranked(by_type(taken)),
        "month": month_summary(taken, staff, start, today),
        "calendar": calendar_days(taken, ahead, start, add_days(today, UPCOMING_DAYS)),
        "upcoming": ahead,
        "balances": balance_summary(balances, allocations(today)),
        "employee_balances": balances,
    }


def year_leaves(staff: dict, erp: dict | None, start, today) -> list[dict]:
    """The approved leave of 1 January to today, each with whose it is (`key`, the staff
    key), its department and its days inside the year so far: the ERP site's, else the
    hub's mirror (HD Leave). No reasons."""
    key_of = {person["employee"]: key for key, person in staff.items()}
    data = usable(erp)
    if "leaves" in data:
        rows = [
            {
                "key": key_of.get(leave["employee"]) or f"employee:{leave['employee']}",
                "leave_type": leave.get("leave_type"),
                "from_date": getdate(leave["from_date"]),
                "to_date": getdate(leave["to_date"]),
                "days": flt(leave.get("days")),
            }
            for leave in data["leaves"]
        ]
    else:
        rows = [
            {
                "key": leave.user,
                "leave_type": leave.leave_type,
                "from_date": getdate(leave.from_date),
                "to_date": getdate(leave.to_date),
                "days": mirror_days(leave, start, today),
            }
            for leave in frappe.get_all(
                "HD Leave",
                filters={"from_date": ("<=", today), "to_date": (">=", start)},
                fields=["user", "leave_type", "from_date", "to_date", "half_day"],
            )
        ]
    for row in rows:
        row["department"] = (staff.get(row["key"]) or {}).get("team")
    return rows


def mirror_days(leave, start, end) -> float:
    """The working days of a mirrored leave inside start..end; a half day counts 0.5."""
    first, last = max(getdate(leave.from_date), start), min(getdate(leave.to_date), end)
    days = sum(
        1
        for i in range(date_diff(last, first) + 1)
        if is_working_day(add_days(first, i))
    )
    return 0.5 if cint(leave.half_day) and days == 1 else days


def month_split(leave: dict, start, end) -> dict[int, float]:
    """{month: days} of a leave inside start..end. The ERP site counts a leave's days
    without its holidays, so one spanning months is shared out by its calendar days in
    each."""
    first, last = max(leave["from_date"], start), min(leave["to_date"], end)
    span = date_diff(last, first) + 1
    if span <= 0:
        return {}
    calendar = Counter(add_days(first, i).month for i in range(span))
    return {month: leave["days"] * n / span for month, n in calendar.items()}


def by_type(taken: list[dict]) -> dict[str, float]:
    out = defaultdict(float)
    for leave in taken:
        out[leave["leave_type"] or _("Leave")] += leave["days"]
    return out


def month_summary(taken: list[dict], staff: dict, start, today) -> dict:
    """This month's days and people, by department, and last month's days (None in
    January, which this year's leave doesn't reach back before)."""
    days, people = defaultdict(float), defaultdict(set)
    for leave in taken:
        share = month_split(leave, start, today).get(today.month)
        if share:
            department = leave["department"] or _("No department")
            days[department] += share
            people[department].add(leave["key"])
    last = 0.0
    if today.month > 1:
        last = sum(
            month_split(leave, start, today).get(today.month - 1, 0) for leave in taken
        )
    return {
        "days": tidy(sum(days.values())),
        "people": len(set().union(*people.values())) if people else 0,
        "last_month_days": tidy(last) if today.month > 1 else None,
        "by_department": [
            {**row, "people": len(people[row["label"]])} for row in ranked(days)
        ],
    }


def calendar_days(taken: list[dict], ahead: list[dict], start, end) -> list[dict]:
    """Each day from `start` to `end`: how many people are on leave (working days only)
    and, on a day off, whether it is a holiday (named) or a weekly off."""
    away = defaultdict(set)
    leaves = [(leave["key"], leave["from_date"], leave["to_date"]) for leave in taken]
    leaves += [
        (leave["user"], getdate(leave["from_date"]), getdate(leave["to_date"]))
        for leave in ahead
    ]
    for key, first, last in leaves:
        for i in range(date_diff(min(last, end), max(first, start)) + 1):
            away[add_days(max(first, start), i)].add(key)
    weekly = {_("a weekly off"), _("a Saturday off")}
    out = []
    for i in range(date_diff(end, start) + 1):
        day = add_days(start, i)
        working = is_working_day(day)
        reason = "" if working else day_off_reason(day)
        out.append(
            {
                "date": str(day),
                "people": len(away[day]) if working else 0,
                "off": None if working else "weekly" if reason in weekly else "holiday",
                "holiday": reason if reason and reason not in weekly else None,
            }
        )
    return out


def allocations(today) -> dict | None:
    """{employee: {leave_type: days allocated}} of the allocations running today, from the
    ERP site; None when it can't say (an older TBO Smart, or no HRMS)."""
    try:
        rows = HrSite().rows(
            "Leave Allocation",
            ["employee", "leave_type", "total_leaves_allocated"],
            [
                ["docstatus", "=", 1],
                ["from_date", "<=", str(today)],
                ["to_date", ">=", str(today)],
            ],
        )
    except LeadsError:
        frappe.clear_last_message()
        return None
    if rows is None:
        return None
    out = defaultdict(lambda: defaultdict(float))
    for row in rows:
        out[row["employee"]][row["leave_type"]] += flt(row["total_leaves_allocated"])
    return out


def balance_summary(balances: dict, allocated: dict | None) -> dict:
    """The average days left per employee for each leave type, against the average
    allocated when the ERP site lets the hub read allocations; and all types together."""
    left, given = defaultdict(list), defaultdict(list)
    for employee, types in balances.items():
        for leave_type, days in types.items():
            left[leave_type].append(flt(days))
            if allocated is not None:
                given[leave_type].append(
                    flt(allocated.get(employee, {}).get(leave_type))
                )
    rows = [
        {
            "leave_type": leave_type,
            "people": len(days),
            "left": round(sum(days) / len(days), 1),
            "allocated": round(sum(given[leave_type]) / len(days), 1)
            if allocated is not None
            else None,
        }
        for leave_type, days in left.items()
    ]
    totals = [sum(flt(d) for d in types.values()) for types in balances.values()]
    return {
        "types": sorted(rows, key=lambda r: (-r["people"], r["leave_type"])),
        "total": round(sum(totals) / len(totals), 1) if totals else None,
    }
