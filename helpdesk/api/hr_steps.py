"""The employee journey's steps on the HR dashboard (docs/hr-dashboard.md) that read only
HRMS on the ERP site: onboarding, employees, attendance, training, engagement, expenses and
separation. Each answers the counts its card shows (None when the site has no such doctype,
so the card reads "—"), a chart and the rows its page lists. They run as ERP parts
(`hr_dashboard.get_part`), so each is read on its own and kept a few minutes. Reasons,
descriptions and birth years are never passed on."""

from collections import defaultdict

from frappe import _
from frappe.utils import (
    add_days,
    add_months,
    cint,
    date_diff,
    flt,
    get_first_day,
    get_last_day,
    getdate,
)

from helpdesk.work_calendar import holidays_between

EMPLOYEE_FIELDS = [
    "name",
    "employee_name",
    "user_id",
    "department",
    "designation",
    "date_of_joining",
    "date_of_birth",
    "relieving_date",
    "final_confirmation_date",
    "status",
]
UPCOMING_DAYS = 30
CHART_MONTHS = 12
TRAINING_MONTHS = 6
# how far back a finished training still needs its results and feedback
TRAINING_FOLLOW_UP_DAYS = 90
DONE_TASK = ("Completed", "Cancelled", "Template")


# --- shared reading -----------------------------------------------------------------


def within(value, start, end) -> bool:
    return bool(value) and getdate(start) <= getdate(value) <= getdate(end)


def text(value) -> str | None:
    return str(value) if value else None


def count(rows: list | None, keep=None) -> int | None:
    """How many rows pass `keep`; None when the doctype isn't on the site."""
    if rows is None:
        return None
    return sum(1 for r in rows if keep is None or keep(r))


def live(rows: list | None) -> list[dict]:
    """Rows that aren't cancelled."""
    return [r for r in rows or [] if cint(r.get("docstatus")) < 2]


def month_series(days: list, today, months: int) -> list[dict]:
    """How many of `days` fall in each of the last `months` months, oldest first."""
    first = get_first_day(add_months(today, -(months - 1)))
    counts = defaultdict(int)
    for day in days:
        if day and getdate(day) >= first and getdate(day) <= get_last_day(today):
            counts[getdate(day).strftime("%Y-%m")] += 1
    return [
        {
            "month": (m := add_months(first, i)).strftime("%Y-%m"),
            "value": counts[m.strftime("%Y-%m")],
        }
        for i in range(months)
    ]


def by_label(values: list, order: tuple = ()) -> list[dict]:
    """[{label, value}] of how often each value comes, `order` first, then the most."""
    counts = defaultdict(int)
    for value in values:
        counts[value or _("Not set")] += 1
    known = [{"label": k, "value": counts.pop(k)} for k in order if k in counts]
    rest = sorted(
        ({"label": k, "value": v} for k, v in counts.items()),
        key=lambda r: (-r["value"], r["label"]),
    )
    return known + rest


def employees(site) -> list[dict] | None:
    """Every Employee record, whatever its status (exits need the ones who left)."""
    return site.rows("Employee", EMPLOYEE_FIELDS)


def active(people: list[dict] | None) -> list[dict]:
    return [e for e in people or [] if e.get("status") == "Active"]


def person(e: dict) -> dict:
    """An employee as the pages list them: never their birth date."""
    return {
        "employee": e.get("name"),
        "employee_name": e.get("employee_name") or e.get("name"),
        "department": e.get("department"),
        "designation": e.get("designation"),
        "date_of_joining": text(e.get("date_of_joining")),
    }


def quarter_start(today):
    today = getdate(today)
    return today.replace(month=3 * ((today.month - 1) // 3) + 1, day=1)


# --- 02 onboarding ------------------------------------------------------------------


def onboarding(site, today) -> dict:
    """Who joins this month, the onboardings under way and their overdue tasks, and whose
    probation (the confirmation date) ends in the next 30 days."""
    people = employees(site)
    first, last = get_first_day(today), get_last_day(today)
    boardings = site.rows(
        "Employee Onboarding",
        [
            "name",
            "employee",
            "employee_name",
            "job_applicant",
            "department",
            "designation",
            "date_of_joining",
            "boarding_status",
            "project",
            "docstatus",
        ],
        [["docstatus", "<", 2]],
    )
    running = [
        b for b in live(boardings) if b["boarding_status"] in ("Pending", "In Process")
    ]
    projects = {b["project"] for b in running if b["project"]}
    overdue = None
    if boardings is not None:
        tasks = (
            site.rows(
                "Task",
                ["name", "subject", "project", "status", "exp_end_date"],
                [["project", "in", sorted(projects)]],
            )
            if projects
            else []
        )
        overdue = [
            t
            for t in tasks or []
            if t["project"] in projects
            and t["status"] not in DONE_TASK
            and t["exp_end_date"]
            and getdate(t["exp_end_date"]) < today
        ]
    joiners = [e for e in people or [] if within(e.get("date_of_joining"), first, last)]
    confirm_by = add_days(today, UPCOMING_DAYS)
    probation = [
        e
        for e in active(people)
        if within(e.get("final_confirmation_date"), today, confirm_by)
    ]
    late_by_project = defaultdict(int)
    for t in overdue or []:
        late_by_project[t["project"]] += 1
    return {
        "counts": {
            "joining": None if people is None else len(joiners),
            "in_progress": None if boardings is None else len(running),
            "tasks_overdue": None if overdue is None else len(overdue),
            "probation_ending": None if people is None else len(probation),
        },
        "chart": month_series(
            [e.get("date_of_joining") for e in people or []], today, CHART_MONTHS
        ),
        "rows": {
            "onboarding": sorted(
                (
                    {
                        "name": b["name"],
                        "employee_name": b["employee_name"] or b["job_applicant"],
                        "department": b["department"],
                        "designation": b["designation"],
                        "date_of_joining": text(b["date_of_joining"]),
                        "status": b["boarding_status"],
                        "tasks_overdue": late_by_project[b["project"]],
                    }
                    for b in running
                ),
                key=lambda r: r["date_of_joining"] or "",
            ),
            "joiners": sorted(
                (person(e) for e in joiners), key=lambda r: r["date_of_joining"] or ""
            ),
            "probation": sorted(
                (
                    {
                        **person(e),
                        "confirmation_date": text(e["final_confirmation_date"]),
                    }
                    for e in probation
                ),
                key=lambda r: r["confirmation_date"],
            ),
        },
    }


# --- 03 employees -------------------------------------------------------------------


def employee_steps(site, today) -> dict:
    """The active headcount by department, promotions and transfers this quarter, and the
    work anniversaries of the next 30 days."""
    from helpdesk.api.hr_dashboard import anniversaries, hr_users

    people = employees(site)
    staff = active(people)
    start = quarter_start(today)
    moves = {}
    for doctype, day in (
        ("Employee Promotion", "promotion_date"),
        ("Employee Transfer", "transfer_date"),
    ):
        rows = site.rows(
            doctype,
            ["name", "employee", "employee_name", "department", day, "docstatus"],
            [["docstatus", "=", 1], [day, ">=", str(start)]],
        )
        moves[doctype] = (
            None
            if rows is None
            else [
                {
                    "name": r["name"],
                    "employee_name": r["employee_name"] or r["employee"],
                    "department": r["department"],
                    "date": text(r[day]),
                }
                for r in rows
                if cint(r["docstatus"]) == 1 and within(r[day], start, today)
            ]
        )
    turning = anniversaries(staff if people is not None else None, today)
    return {
        "counts": {
            "active": None if people is None else len(staff),
            "promotions": count(moves["Employee Promotion"]),
            "transfers": count(moves["Employee Transfer"]),
            "anniversaries": None if people is None else len(turning["rows"]),
        },
        "chart": by_label([e.get("department") for e in staff]),
        "anniversaries": turning,
        "hr_people": len(hr_users()),
        "rows": {
            "employees": sorted(
                (person(e) for e in staff), key=lambda r: r["employee_name"]
            ),
            "promotions": moves["Employee Promotion"] or [],
            "transfers": moves["Employee Transfer"] or [],
        },
    }


# --- 04 attendance and shifts -------------------------------------------------------


def attendance(site, today) -> dict:
    """Today's attendance as marked on the ERP site (present, absent, late) and the shift
    requests waiting for approval."""
    marked = site.rows(
        "Attendance",
        [
            "name",
            "employee",
            "employee_name",
            "department",
            "attendance_date",
            "status",
            "shift",
            "late_entry",
            "early_exit",
            "docstatus",
        ],
        [["attendance_date", "=", str(today)], ["docstatus", "=", 1]],
    )
    marked = (
        None
        if marked is None
        else [
            r
            for r in marked
            if cint(r["docstatus"]) == 1 and getdate(r["attendance_date"]) == today
        ]
    )
    requests = site.rows(
        "Shift Request",
        [
            "name",
            "employee",
            "employee_name",
            "department",
            "shift_type",
            "from_date",
            "to_date",
            "status",
            "docstatus",
        ],
        [["docstatus", "=", 0]],
    )
    waiting = [r for r in requests or [] if cint(r["docstatus"]) == 0]
    return {
        "counts": {
            "present": count(
                marked, lambda r: r["status"] in ("Present", "Work From Home")
            ),
            "absent": count(marked, lambda r: r["status"] == "Absent"),
            "late": count(marked, lambda r: cint(r["late_entry"])),
            "marked": count(marked),
            "shift_requests": None if requests is None else len(waiting),
        },
        "rows": {
            "today": sorted(
                (
                    {
                        "name": r["name"],
                        "employee_name": r["employee_name"] or r["employee"],
                        "department": r["department"],
                        "status": r["status"],
                        "shift": r["shift"],
                        "late_entry": cint(r["late_entry"]),
                        "early_exit": cint(r["early_exit"]),
                    }
                    for r in marked or []
                ),
                key=lambda r: r["employee_name"] or "",
            ),
            "shift_requests": sorted(
                (
                    {
                        "name": r["name"],
                        "employee_name": r["employee_name"] or r["employee"],
                        "department": r["department"],
                        "shift_type": r["shift_type"],
                        "from_date": text(r["from_date"]),
                        "to_date": text(r["to_date"]),
                    }
                    for r in waiting
                ),
                key=lambda r: r["from_date"] or "",
            ),
        },
    }


# --- 08 training --------------------------------------------------------------------


def training(site, today) -> dict:
    """This month's training events, the programmes running, and the events of the last
    90 days still waiting for their results or feedback."""
    events = site.rows(
        "Training Event",
        [
            "name",
            "event_name",
            "training_program",
            "type",
            "start_time",
            "end_time",
            "event_status",
            "docstatus",
        ],
        [["start_time", ">=", str(get_first_day(add_months(today, -TRAINING_MONTHS)))]],
    )
    events = live(events) if events is not None else None
    programs = site.rows("Training Program", ["name", "status"])
    recorded = {
        r["training_event"]
        for r in live(site.rows("Training Result", ["training_event", "docstatus"]))
    }
    answered = {
        r["training_event"]
        for r in live(site.rows("Training Feedback", ["training_event", "docstatus"]))
    }
    first, last = get_first_day(today), get_last_day(today)
    since = add_days(today, -TRAINING_FOLLOW_UP_DAYS)
    finished = [
        e
        for e in events or []
        if e["event_status"] == "Completed" and within(e["start_time"], since, today)
    ]
    return {
        "counts": {
            "this_month": count(events, lambda e: within(e["start_time"], first, last)),
            "programs": count(programs, lambda p: p.get("status") == "Scheduled"),
            "results_due": None
            if events is None
            else sum(1 for e in finished if e["name"] not in recorded),
            "feedback_due": None
            if events is None
            else sum(1 for e in finished if e["name"] not in answered),
        },
        "chart": month_series(
            [e["start_time"] for e in events or []], today, TRAINING_MONTHS
        ),
        "rows": {
            "events": sorted(
                (
                    {
                        "name": e["name"],
                        "event_name": e["event_name"] or e["name"],
                        "training_program": e["training_program"],
                        "type": e["type"],
                        "start": text(e["start_time"]),
                        "status": e["event_status"],
                        "results": e["name"] in recorded,
                        "feedback": e["name"] in answered,
                    }
                    for e in events or []
                    if getdate(e["start_time"]) >= add_days(today, -UPCOMING_DAYS)
                ),
                key=lambda r: r["start"] or "",
            ),
        },
    }


# --- 09 engagement ------------------------------------------------------------------


def engagement(site, today) -> dict:
    """Birthdays in the next 30 days (the day only, never the year), this month's holidays
    (the hub's calendar, synced from the ERP site) and grievances by status, without what
    they are about."""
    from helpdesk.api.hr_dashboard import anniversary_on

    people = employees(site)
    first, last = get_first_day(today), get_last_day(today)
    birthdays = []
    for e in active(people):
        if not e.get("date_of_birth"):
            continue
        day = anniversary_on(e["date_of_birth"], today)
        if day and date_diff(day, today) <= UPCOMING_DAYS:
            birthdays.append(
                {
                    "employee_name": e.get("employee_name") or e["name"],
                    "department": e.get("department"),
                    "date": str(day),
                    "in_days": date_diff(day, today),
                }
            )
    holidays = holidays_between(first, last, weekly_off=False)
    grievances = site.rows(
        "Employee Grievance",
        [
            "name",
            "raised_by",
            "employee_name",
            "grievance_type",
            "date",
            "status",
            "resolution_date",
            "docstatus",
        ],
        [["docstatus", "<", 2]],
    )
    grievances = live(grievances) if grievances is not None else None
    return {
        "counts": {
            "birthdays": None if people is None else len(birthdays),
            "holidays": len(holidays),
            "grievances_open": count(
                grievances, lambda g: g["status"] in ("Open", "Investigated")
            ),
            "grievances_resolved": count(
                grievances,
                lambda g: g["status"] == "Resolved"
                and within(g["resolution_date"], first, last),
            ),
        },
        "chart": by_label(
            [g["status"] for g in grievances or []],
            ("Open", "Investigated", "Resolved", "Invalid"),
        ),
        "rows": {
            "birthdays": sorted(
                birthdays, key=lambda r: (r["in_days"], r["employee_name"])
            ),
            "holidays": [
                {"date": str(h["date"]), "description": h["description"]}
                for h in holidays
            ],
            "grievances": sorted(
                (
                    {
                        "name": g["name"],
                        "employee_name": g["employee_name"] or g["raised_by"],
                        "grievance_type": g["grievance_type"],
                        "date": text(g["date"]),
                        "status": g["status"],
                    }
                    for g in grievances or []
                    if g["status"] in ("Open", "Investigated")
                ),
                key=lambda r: r["date"] or "",
            ),
        },
    }


# --- 10 expenses and advances -------------------------------------------------------


def expenses(site, today) -> dict:
    """Expense claims waiting, advances not yet settled, travel requests waiting and the
    employee loans running; this month's claims by approval."""
    first = get_first_day(today)
    claims = site.rows(
        "Expense Claim",
        [
            "name",
            "employee",
            "employee_name",
            "department",
            "posting_date",
            "total_claimed_amount",
            "approval_status",
            "status",
            "docstatus",
            "currency",
        ],
        [["docstatus", "<", 2]],
    )
    claims = live(claims) if claims is not None else None
    pending = [
        c
        for c in claims or []
        if cint(c["docstatus"]) == 0 and c["approval_status"] != "Rejected"
    ]
    advances = site.rows(
        "Employee Advance",
        [
            "name",
            "employee",
            "employee_name",
            "department",
            "posting_date",
            "advance_amount",
            "pending_amount",
            "status",
            "docstatus",
            "currency",
        ],
        [["docstatus", "=", 1]],
    )
    outstanding = [
        a
        for a in advances or []
        if cint(a["docstatus"]) == 1
        and a["status"] not in ("Claimed", "Returned", "Cancelled")
    ]
    travel = site.rows(
        "Travel Request",
        [
            "name",
            "employee",
            "employee_name",
            "travel_type",
            "purpose_of_travel",
            "docstatus",
        ],
        [["docstatus", "=", 0]],
    )
    loans = site.rows(
        "Loan",
        [
            "name",
            "applicant_type",
            "applicant_name",
            "loan_amount",
            "status",
            "docstatus",
        ],
        [["applicant_type", "=", "Employee"], ["docstatus", "=", 1]],
    )
    return {
        "counts": {
            "claims_pending": None if claims is None else len(pending),
            "advances_outstanding": None if advances is None else len(outstanding),
            "travel_pending": count(travel, lambda t: cint(t["docstatus"]) == 0),
            "loans": count(
                loans,
                lambda loan: loan["applicant_type"] == "Employee"
                and cint(loan["docstatus"]) == 1
                and loan["status"] not in ("Closed", "Loan Closure Requested"),
            ),
        },
        "chart": by_label(
            [
                c["approval_status"]
                for c in claims or []
                if c["posting_date"] and getdate(c["posting_date"]) >= first
            ],
            ("Draft", "Approved", "Rejected"),
        ),
        "rows": {
            "claims": sorted(
                (
                    {
                        "name": c["name"],
                        "employee_name": c["employee_name"] or c["employee"],
                        "department": c["department"],
                        "date": text(c["posting_date"]),
                        "amount": flt(c["total_claimed_amount"]),
                        "currency": c["currency"],
                        "status": c["approval_status"],
                    }
                    for c in pending
                ),
                key=lambda r: r["date"] or "",
            ),
            "advances": sorted(
                (
                    {
                        "name": a["name"],
                        "employee_name": a["employee_name"] or a["employee"],
                        "department": a["department"],
                        "date": text(a["posting_date"]),
                        "amount": flt(a["pending_amount"] or a["advance_amount"]),
                        "currency": a["currency"],
                        "status": a["status"],
                    }
                    for a in outstanding
                ),
                key=lambda r: r["date"] or "",
            ),
        },
    }


# --- 11 separation ------------------------------------------------------------------


def separation(site, today) -> dict:
    """Who leaves this month, the separations under way, full and final settlements not
    paid, and the attrition of the last 12 months (leavers against the average headcount)."""
    people = employees(site)
    first, last = get_first_day(today), get_last_day(today)
    year_ago = add_months(today, -12)
    leavers = [
        e for e in people or [] if within(e.get("relieving_date"), year_ago, today)
    ]
    separations = site.rows(
        "Employee Separation",
        [
            "name",
            "employee",
            "employee_name",
            "department",
            "designation",
            "resignation_letter_date",
            "boarding_status",
            "docstatus",
        ],
        [["docstatus", "<", 2]],
    )
    running = [
        s
        for s in live(separations)
        if s["boarding_status"] in ("Pending", "In Process")
    ]
    settlements = site.rows(
        "Full and Final Statement",
        ["name", "employee", "employee_name", "status", "docstatus"],
        [["docstatus", "<", 2]],
    )
    return {
        "counts": {
            "exits": count(
                people, lambda e: within(e.get("relieving_date"), first, last)
            ),
            "in_progress": None if separations is None else len(running),
            "settlements_due": count(
                live(settlements) if settlements is not None else None,
                lambda s: s["status"] != "Paid",
            ),
            "attrition_pct": None
            if people is None
            else attrition(people, leavers, year_ago),
        },
        "chart": month_series(
            [e.get("relieving_date") for e in people or []], today, CHART_MONTHS
        ),
        "rows": {
            "separations": sorted(
                (
                    {
                        "name": s["name"],
                        "employee_name": s["employee_name"] or s["employee"],
                        "department": s["department"],
                        "designation": s["designation"],
                        "date": text(s["resignation_letter_date"]),
                        "status": s["boarding_status"],
                    }
                    for s in running
                ),
                key=lambda r: r["date"] or "",
            ),
            "exits": sorted(
                (
                    {**person(e), "relieving_date": text(e["relieving_date"])}
                    for e in leavers
                ),
                key=lambda r: r["relieving_date"],
                reverse=True,
            ),
        },
    }


def attrition(people: list[dict], leavers: list[dict], start) -> float | None:
    """Leavers of the last 12 months against the headcount averaged over its two ends."""

    def employed_on(e, day) -> bool:
        joined = e.get("date_of_joining")
        left = e.get("relieving_date")
        return (not joined or getdate(joined) <= day) and (
            not left or getdate(left) > day
        )

    then = sum(1 for e in people if employed_on(e, getdate(start)))
    now = len(active(people))
    average = (then + now) / 2
    return round(len(leavers) * 100 / average, 1) if average else None


READERS = {
    "onboarding": onboarding,
    "employees": employee_steps,
    "attendance": attendance,
    "training": training,
    "engagement": engagement,
    "expenses": expenses,
    "separation": separation,
}
