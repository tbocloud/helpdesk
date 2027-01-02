"""HR → Leave (docs/hr-dashboard.md): every employee's leave balances, the leave they took
this year, whether they are away today and their next leave. Balances and the year's leave
are the ERP site's (TBO Smart's get_hr_data, as the HR pages read it); today and the leave
ahead are the HR dashboard's. Reasons for leave are never passed on."""

from collections import Counter, defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import (
    add_days,
    cint,
    date_diff,
    flt,
    formatdate,
    get_last_day,
    getdate,
    nowdate,
)

from helpdesk import report_slides as slides
from helpdesk.api.dm_report import month_label, month_start, offered_months
from helpdesk.api.hr_dashboard import (
    ERP_ERRORS,
    HR_PAGES,
    UPCOMING_DAYS,
    HrSite,
    erp_error,
    leave_today,
    next_working_day,
    ranked,
    upcoming_leave,
)
from helpdesk.api.hr_report import (
    employee_choices,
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

# how far past a month the Leave calendar reads, for what its leave runs into
CALENDAR_MARGIN = 92
# the monthly leave report's sections, as on the page; a download can hold just some
REPORT_SECTIONS = ("summary", "taken", "balances")


@frappe.whitelist()
def get_employee_leave() -> dict:
    """Everyone's leave: those away today first, then by name."""
    require_access(*HR_PAGES)
    today = getdate(nowdate())
    # 1 January to today, so the balances are today's
    erp = erp_data(date(today.year, 1, 1), today, [])
    everyone = visible_employees(features=HR_PAGES)
    staff = staff_rows(everyone, employee_records(erp, everyone, HR_PAGES))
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


# --- the monthly leave report (/reports/hr-leave-report) ------------------------------


@frappe.whitelist()
def get_leave_report(month: str | None = None) -> dict:
    """One month's leave for every employee (docs/hr-dashboard.md, "Monthly leave report"):
    the leave taken in the month, the year's so far, and each balance at the month's end.
    The page picks one employee itself; the download takes `employee`."""
    require_access(*HR_PAGES)
    return leave_report(month_start(month))


@frappe.whitelist()
def export_leave_report(
    month: str | None = None, employee: str | None = None, sections: str | None = None
):
    """The report as slides, for one `employee` when given; `sections`
    ("summary,taken") keeps to those."""
    require_access(*HR_PAGES)
    picked = slides.read_sections(sections, REPORT_SECTIONS)
    report = leave_report(month_start(month))
    if employee:
        report["people"] = [p for p in report["people"] if p["key"] == employee]
    slides.send_deck(
        leave_deck(report, picked),
        _("Monthly leave report"),
        f"leave-report-{report['month']}"
        + (
            f"-{frappe.scrub(report['people'][0]['name'])}"
            if employee and report["people"]
            else ""
        ),
    )


def leave_report(first) -> dict:
    """The month up to its last day, or up to today in the month under way, so a balance
    is never one of the future. Two asks of the ERP site, because it counts a leave's days
    inside the period it is asked for (without holidays): the month's, and 1 January's to
    the month's end for the year so far (the same in January)."""
    today = getdate(nowdate())
    last = min(get_last_day(first), today)
    month_erp = erp_data(first, last, [])
    year_erp = (
        month_erp if first.month == 1 else erp_data(date(first.year, 1, 1), last, [])
    )
    everyone = visible_employees(features=HR_PAGES)
    staff = staff_rows(everyone, employee_records(month_erp, everyone, HR_PAGES))
    people = report_rows(staff, usable(month_erp), usable(year_erp))
    return {
        "month": str(first)[:7],
        "months": offered_months(),
        "as_of": str(last),
        "erp": erp_status(month_erp),
        "leave_types": leave_types(people),
        "people": people,
        # the page's Employee filter
        "employees": employee_choices(staff),
    }


def report_rows(staff: dict, month: dict, year: dict) -> list[dict]:
    """A row per employee, by name; taken and balances None (unknown, never 0) when the
    ERP site didn't answer."""
    known = "leaves" in month
    in_month, in_year = taken_by_employee(month), taken_by_employee(year)
    balances = month.get("leave_balances") or {}
    rows = []
    for key, person in staff.items():
        leaves = in_month[person["employee"]]
        balance = balances.get(person["employee"]) or {}
        rows.append(
            {
                "key": key,
                "employee": person["employee"],
                "name": person["name"],
                "department": person["team"],
                "leaves": sorted(leaves, key=lambda leave: leave["from_date"]),
                "taken": tidy(sum(lv["days"] for lv in leaves)) if known else None,
                "taken_year": tidy(
                    sum(lv["days"] for lv in in_year[person["employee"]])
                )
                if "leaves" in year
                else None,
                "balance": balance,
                "total_left": tidy(sum(flt(d) for d in balance.values()))
                if balance
                else None,
            }
        )
    return sorted(rows, key=lambda r: r["name"].lower())


def leave_deck(report: dict, sections: set[str] | None = None) -> "slides.Deck":
    """The report as slides: the month's figures, then the employees' table; only the
    `sections` when given. The leave taken and the balances are columns of one table."""
    month = month_label(f"{report['month']}-01")
    as_of = formatdate(report["as_of"], "d MMM yyyy")
    people = report["people"]
    known = report["erp"]["available"]
    deck = slides.Deck(
        f"{_('Monthly leave report')} · {month}", month, sections=sections
    )
    taken, balances = deck.has("taken"), deck.has("balances")
    if taken and balances:
        about = _(
            "Leave taken in {0} and the balance left on {1}, for each employee."
        ).format(month, as_of)
    elif balances:
        about = _("The balance left on {0}, for each employee.").format(as_of)
    else:
        about = _("Leave taken in {0}, for each employee.").format(month)
    deck.cover(
        _("Monthly leave report"),
        month,
        about,
        [
            (_("Employees"), len(people)),
            (_("Took leave"), sum(1 for p in people if p["taken"]) if known else "—"),
            (
                _("Days taken"),
                tidy(sum(p["taken"] or 0 for p in people)) if known else "—",
            ),
        ]
        if deck.has("summary")
        else [],
    )
    if not (taken or balances):
        return deck
    year = report["month"][:4]
    taken_columns = [
        {"key": "taken", "label": _("Taken in {0}").format(month), "width": "26%"},
        {"key": "taken_year", "label": _("Taken in {0}").format(year), "num": True},
    ]
    balance_columns = [
        *(
            {"key": f"left:{t}", "label": _("{0} left").format(t), "num": True}
            for t in report["leave_types"]
        ),
        {"key": "total_left", "label": _("Total left"), "num": True},
    ]
    if not known:
        note = report["erp"]["reason"]
    elif balances:
        note = _(
            "Days, as the ERP site counts them (without holidays). Left on {0}."
        ).format(as_of)
    else:
        note = _("Days, as the ERP site counts them (without holidays).")
    deck.table(
        _("Leave by employee"),
        note,
        [
            {"key": "name", "label": _("Employee"), "width": "22%"},
            *(taken_columns if taken else []),
            *(balance_columns if balances else []),
        ],
        [deck_row(p, report["leave_types"]) for p in people],
        _("No employee to show."),
        size=8,
    )
    return deck


def deck_row(p: dict, leave_types: list[str]) -> dict:
    """An employee's table row: the month's leave under its days, one leave a line. A
    leave type they have no allocation of is None, which the slide shows as a dash."""
    row = {
        "name": p["name"],
        "_sub_name": p["department"] or _("No department"),
        "taken": days_text(p["taken"]),
        "_sub_taken": "; ".join(
            f"{leave_dates(lv)} · {lv['leave_type'] or _('Leave')} ({days_text(lv['days'])})"
            for lv in p["leaves"]
        ),
        "taken_year": p["taken_year"],
        "total_left": p["total_left"],
    }
    for leave_type in leave_types:
        days = p["balance"].get(leave_type)
        row[f"left:{leave_type}"] = None if days is None else tidy(days)
    return row


def days_text(days) -> str | None:
    if days is None:
        return None
    return _("1 day") if days == 1 else _("{0} days").format(days)


def leave_dates(leave: dict) -> str:
    """ "22 Dec" or "29 Dec – 1 Jan"."""
    first, last = getdate(leave["from_date"]), getdate(leave["to_date"])
    if first == last:
        return formatdate(first, "d MMM")
    return f"{formatdate(first, 'd MMM')} – {formatdate(last, 'd MMM')}"


# --- the Leave dashboard (/hr/leave) -------------------------------------------------


@frappe.whitelist()
def get_leave_dashboard() -> dict:
    """The Leave step's dashboard (docs/hr-dashboard.md, "Leave dashboard"): who is out
    today, the year's leave by month and type, this month by department, a calendar of
    people on leave each day, average balances against what was allocated, and the leave
    in the next 30 days. Requests waiting for approval are the leave_requests part."""
    require_access(*HR_PAGES)
    today = getdate(nowdate())
    start = date(today.year, 1, 1)
    # 1 January to today: the year's leave so far, and today's balances
    erp = erp_data(start, today, [])
    everyone = visible_employees(features=HR_PAGES)
    records = employee_records(erp, everyone, HR_PAGES)
    staff = staff_rows(everyone, records)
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
    hub's mirror (HD Leave) of the listed employees. No reasons."""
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
            if leave.user in staff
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
    """This month's days and people, by department and by person, and last month's days
    (None in January, which this year's leave doesn't reach back before)."""
    days, people = defaultdict(float), defaultdict(set)
    leaves = defaultdict(list)
    for leave in taken:
        share = month_split(leave, start, today).get(today.month)
        if share:
            department = leave["department"] or _("No department")
            days[department] += share
            people[department].add(leave["key"])
            leaves[leave["key"]].append({**leave, "days": share})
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
        "per_person": month_people(leaves, staff),
    }


def month_people(leaves: dict[str, list[dict]], staff: dict) -> list[dict]:
    """Who took leave this month, the most days first, each with their leave, earliest
    first; its days are those inside the month."""
    rows = [
        {
            "key": key,
            # someone the ERP site no longer lists as active has only their ID here
            "name": (staff.get(key) or {}).get("name") or key.removeprefix("employee:"),
            "department": taken[0]["department"],
            "days": tidy(sum(leave["days"] for leave in taken)),
            "leaves": [
                {
                    "leave_type": leave["leave_type"],
                    "from_date": str(leave["from_date"]),
                    "to_date": str(leave["to_date"]),
                    "days": tidy(leave["days"]),
                }
                for leave in sorted(taken, key=lambda leave: leave["from_date"])
            ],
        }
        for key, taken in leaves.items()
    ]
    return sorted(rows, key=lambda row: (-row["days"], row["name"].lower()))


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


# --- the Leave calendar (/hr/leave-calendar) ------------------------------------------


@frappe.whitelist()
def get_leave_calendar(month: str | None = None) -> dict:
    """One month's leave, past or ahead, approved and waiting for approval
    (docs/hr-dashboard.md, "Leave calendar"), with the month's days off. No reasons.
    Without the ERP site, the approved leave the hub mirrors, with a notice."""
    require_access(*HR_PAGES)
    first = calendar_month(month)
    last = getdate(get_last_day(first))
    # wider than the month: the day someone returns and who else is on leave look past it
    around = (add_days(first, -CALENDAR_MARGIN), add_days(last, CALENDAR_MARGIN))
    problem = None
    try:
        leaves = leave_applications(*around)
        if leaves is None:
            problem = _(
                "HRMS isn't installed on the ERP site, so it has no leave applications."
            )
    except ERP_ERRORS as e:
        leaves, problem = None, erp_error(e)
    if leaves is None:
        leaves = mirrored_leaves(*around)
    return {
        "month": str(first)[:7],
        "today": nowdate(),
        "erp": {"available": problem is None, "reason": problem},
        "days": [
            {k: day[k] for k in ("date", "off", "holiday")}
            for day in calendar_days([], [], first, last)
        ],
        "leaves": [
            calendar_leave(leave, leaves)
            for leave in sorted(
                leaves, key=lambda r: (r["from_date"], r["employee_name"].lower())
            )
            if leave["from_date"] <= last and leave["to_date"] >= first
        ],
    }


@frappe.whitelist()
def get_leave_balances() -> dict:
    """Today's balances for the calendar's details, apart from the month so it needn't
    wait for them: {employee: {leave type: {left, allocated}}}, allocated None when the
    ERP site can't say."""
    require_access(*HR_PAGES)
    today = getdate(nowdate())
    balances = usable(erp_data(today, today, [])).get("leave_balances") or {}
    allocated = allocations(today) if balances else None
    return {
        employee: {
            leave_type: {
                "left": tidy(flt(left)),
                "allocated": tidy(flt(allocated.get(employee, {}).get(leave_type)))
                if allocated is not None
                else None,
            }
            for leave_type, left in types.items()
        }
        for employee, types in balances.items()
    }


def calendar_month(month: str | None) -> date:
    """The first day of `month` ("2026-12"), this month's without one. Unlike a report's
    month it may be ahead: leave is planned."""
    if not month:
        return getdate(nowdate()).replace(day=1)
    try:
        return date.fromisoformat(f"{month}-01")
    except ValueError:
        frappe.throw(_("Pick a month like 2026-12."))


def leave_applications(first, last) -> list[dict] | None:
    """The Leave Applications touching first..last that are approved or waiting for
    approval, as the signed-in person may read them; None without HRMS."""
    rows = HrSite().rows(
        "Leave Application",
        [
            "name",
            "employee",
            "employee_name",
            "department",
            "leave_type",
            "from_date",
            "to_date",
            "total_leave_days",
            "half_day",
            "half_day_date",
            "status",
            "docstatus",
            "posting_date",
            "leave_approver",
            "leave_approver_name",
        ],
        [
            ["from_date", "<=", str(last)],
            ["to_date", ">=", str(first)],
            ["status", "in", ["Open", "Approved"]],
            ["docstatus", "<", 2],
        ],
    )
    if rows is None:
        return None
    return [
        {
            **leave_basics(r),
            "days": tidy(flt(r["total_leave_days"])),
            "waiting": r["status"] == "Open",
            "applied_on": str(r["posting_date"]) if r["posting_date"] else None,
            "approver": r["leave_approver_name"] or r["leave_approver"],
        }
        for r in rows
        # HrSite leaves a filter to us when the site ignored it. An approved leave counts
        # once submitted, as everywhere else
        if (r["status"], cint(r["docstatus"])) in (("Open", 0), ("Approved", 1))
        and getdate(r["from_date"]) <= last
        and getdate(r["to_date"]) >= first
    ]


def mirrored_leaves(first, last) -> list[dict]:
    """The approved leave of first..last in HD Leave, of the listed people."""
    staff = staff_rows(visible_employees(features=HR_PAGES), None)
    rows = frappe.get_all(
        "HD Leave",
        filters={"from_date": ("<=", last), "to_date": (">=", first)},
        fields=[
            "leave_application as name",
            "user",
            "leave_type",
            "from_date",
            "to_date",
            "half_day",
            "half_day_date",
        ],
    )
    return [
        {
            **leave_basics(
                {
                    **r,
                    "employee": staff[r.user]["employee"] or r.user,
                    "employee_name": staff[r.user]["name"],
                    "department": staff[r.user]["team"],
                }
            ),
            "days": tidy(mirror_days(r, getdate(r.from_date), getdate(r.to_date))),
            "waiting": False,
            "applied_on": None,
            "approver": None,
        }
        for r in rows
        if r.user in staff
    ]


def leave_basics(row: dict) -> dict:
    """What a Leave Application and its mirror share, with dates as dates and the one day
    that is a half (`half_day_on`)."""
    first, last = getdate(row["from_date"]), getdate(row["to_date"])
    half_day_on = None
    if cint(row["half_day"]):
        half_day_on = row["half_day_date"] or (first if first == last else None)
    return {
        "name": row["name"],
        "employee": row["employee"],
        "employee_name": row["employee_name"] or row["employee"],
        "department": row["department"],
        "leave_type": row["leave_type"],
        "from_date": first,
        "to_date": last,
        "half_day_on": getdate(half_day_on) if half_day_on else None,
    }


def calendar_leave(leave: dict, leaves: list[dict]) -> dict:
    """A leave as the page shows it, given all the leave around it."""
    first, last = leave["from_date"], leave["to_date"]
    half_day_on = leave["half_day_on"]
    return {
        **leave,
        "from_date": str(first),
        "to_date": str(last),
        "half_day_on": str(half_day_on) if half_day_on else None,
        "returns_on": returns_on(leave, leaves),
        # the hub's calendar has no working day in it (another holiday list applies): it
        # still shows, on those days off
        "on_days_off": not any(
            is_working_day(add_days(first, i))
            for i in range(date_diff(last, first) + 1)
        ),
        "others": others_on_leave(leave, leaves),
    }


def returns_on(leave: dict, leaves: list[dict]) -> str | None:
    """The first working day after the leave that no other approved leave of theirs
    covers; None for a half day alone, as they work the rest of it."""
    if leave["half_day_on"] and leave["from_date"] == leave["to_date"]:
        return None
    day = next_working_day(leave["to_date"])
    following = sorted(
        (
            other
            for other in leaves
            if other["employee"] == leave["employee"]
            and other["name"] != leave["name"]
            and not other["waiting"]
            and other["half_day_on"] != other["from_date"]
        ),
        key=lambda other: other["from_date"],
    )
    for other in following:
        if other["from_date"] <= day <= other["to_date"]:
            day = next_working_day(other["to_date"])
    return str(day)


def others_on_leave(leave: dict, leaves: list[dict]) -> list[dict]:
    """The rest of the department on leave on any of the same dates, each once: approved
    when any of their leave is."""
    others = {}
    for other in leaves:
        if (
            other["employee"] != leave["employee"]
            and leave["department"]
            and other["department"] == leave["department"]
            and other["from_date"] <= leave["to_date"]
            and other["to_date"] >= leave["from_date"]
        ):
            waiting = others.get(other["employee"], other)["waiting"]
            others[other["employee"]] = {
                "name": other["employee_name"],
                "waiting": waiting and other["waiting"],
            }
    return sorted(others.values(), key=lambda other: other["name"].lower())
