"""The HR department's monthly report (docs/hr-monthly-report.md): every active agent's
tasks, time, leave and cost for one month (or a custom date range) against the period
before, with a PDF.

The hub's own records give the tasks, timesheets, leave (HD Leave, mirrored from the ERP
site) and the working days. The ERP site gives what only it keeps (TBO Smart's
hub_reports.get_hr_data): departments and designations, leave balances, attendance,
salaries and the projects' amounts (the reason given for a leave is never shown). It
decides who sees salaries; without them, or on an older ERP site, those numbers read as restricted or
N/A with the reason, never as 0."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.query_builder.functions import Date, IfNull, Sum
from frappe.utils import (
    add_days,
    cint,
    date_diff,
    flt,
    get_first_day,
    get_last_day,
    getdate,
    month_diff,
    nowdate,
)

from helpdesk import report_slides as slides
from helpdesk.api.dm_report import (
    DAYS_IN_A_MONTH,
    average,
    offered_months,
    pct,
    period_label,
    previous_period,
    rating,
    report_period,
)
from helpdesk.api.performance import sees_everyone, visible_employees
from helpdesk.company_roles import ticked, ticked_company
from helpdesk.divisions import active_company, company_people
from helpdesk.integrations.crm.leads import LeadsError, call_if_deployed, leads_on
from helpdesk.team_dashboard import assignees, logged_hours, send_backs
from helpdesk.utils import only_active
from helpdesk.work_calendar import counted_to, done_by, is_half_day, period_cutoff
from helpdesk.work_hours import day_limit, max_hours

ERP_API = "tbo_smart.api.hub_reports"
# the report's sections, as on the page; a download can hold just some of them
SECTIONS = ("overview", "people", "leave", "timeliness", "metrics", "review")
# a person with this much more (or less) than the team's average number of tasks
OVERLOADED, LIGHT = 1.5, 0.5
# a project's cost against its amount: at most this share is healthy, above 100% a loss
HEALTHY_COST_RATIO = 70
# needs support: a performance score below this, or this many overdue tasks
SUPPORT_SCORE, SUPPORT_OVERDUE = 60, 3
TOP_PERFORMERS = 3
MONTHLY = "Monthly"


# the HR pages, each opened by its own box of a company role
HR_FEATURES = ("hr-dashboard", "hr-steps", "hr-report", "hr-recruitment-report")


def can_see_report(user: str | None = None, features: tuple = HR_FEATURES) -> bool:
    """Admins, Agent Managers and HR: the people who see the whole team on Performance; and
    whoever's company role ticks one of `features`, for that company's people. The ERP site
    still answers each person only what their account there may read."""
    user = user or frappe.session.user
    return sees_everyone(user) or ticked(*features, user=user)


def require_access(*features: str):
    """`features`: the pages that read this; the HR report alone when none is given."""
    if not can_see_report(features=features or ("hr-report",)):
        frappe.throw(
            _("This page is for HR. Ask an admin to tick it in your role."),
            frappe.PermissionError,
        )


@frappe.whitelist()
def get_report(
    month: str | None = None,
    department: str | None = None,
    employee: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict:
    """The month's report (`month` is "2026-12"; this month when not given), or the
    days from `from_date` to `to_date` when both are given; for one department and/or
    one person when given."""
    require_access()
    return build(report_period(month, from_date, to_date), department, employee)


@frappe.whitelist()
def export_pdf(
    month: str | None = None,
    department: str | None = None,
    employee: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    sections: str | None = None,
):
    """The same report as a PDF, with the same period and filters, so it matches the
    page. `sections` ("overview,leave") keeps to those."""
    require_access()
    picked = slides.read_sections(sections, SECTIONS)
    report = build(report_period(month, from_date, to_date), department, employee)
    slides.send_deck(
        hr_deck(report, picked), _("HR monthly report"), pdf_filename(report)
    )


def pdf_filename(report: dict) -> str:
    parts = [
        "hr-report",
        f"{report['first']}-to-{report['last']}"
        if report["custom"]
        else report["month"],
    ]
    scope = report["filters"]
    for picked in (scope["department"], scope["employee_name"]):
        if picked:
            parts.append(frappe.scrub(picked).replace("_", "-"))
    return "-".join(parts)


def tidy(value: float) -> float | int:
    """A day or hour count to one decimal, whole numbers without the ".0"."""
    value = round(flt(value), 1)
    return int(value) if value.is_integer() else value


def pct_text(value) -> str:
    return "—" if value is None else f"{value}%"


def hr_deck(report: dict, sections: set[str] | None = None) -> "slides.Deck":
    """The period as slides (helpdesk/report_slides.py), every word written here; only
    the `sections` when given."""
    s, before = report["summary"], report["previous"]
    month, last = report["label"], report["previous_label"]
    deck = slides.Deck(f"{_('HR monthly report')} · {month}", month, sections=sections)
    earlier = _("in the previous period") if report["custom"] else _("last month")

    def was(key, text=str):
        value = before.get(key)
        return f"{text(value)} {earlier}" if value is not None else ""

    def level_tone(level):
        return slides.RATING_TONES.get(level)

    deck.cover(
        _("HR monthly report"),
        month,
        " ".join(
            filter(
                None,
                [
                    scope_text(report["filters"]),
                    _("People, tasks, timesheets and leave, compared with {0}.").format(
                        last
                    ),
                ],
            )
        ),
        [
            (_("People"), len(report["people"])),
            (_("Tasks completed"), s["completed"]),
            (_("On time"), pct_text(s["timely_pct"])),
            (_("Hours logged"), tidy(s["hours"])),
        ]
        if deck.has("overview")
        else [],
    )
    deck.part("overview")
    open_tasks = max(s["assigned"] - s["completed"] - s["overdue"], 0)
    undated = max(s["completed"] - s["on_time"] - s["late"], 0)
    deck.tiles(
        _("At a glance"),
        _("{0}, with {1} under each figure.").format(month, last),
        [
            {
                "label": _("Tasks assigned"),
                "value": s["assigned"],
                "sub": was("assigned"),
            },
            {
                "label": _("Tasks completed"),
                "value": s["completed"],
                "sub": was("completed"),
            },
            {
                "label": _("Timely completion"),
                "value": pct_text(s["timely_pct"]),
                "sub": was("timely_pct", pct_text),
            },
            {
                "label": _("Overdue"),
                "value": s["overdue"],
                "sub": _("not done by their due date, as the period ended"),
                "tone": "danger" if s["overdue"] else None,
            },
            {
                "label": _("Timesheet hours"),
                "value": tidy(s["hours"]),
                "sub": was("hours", tidy),
            },
            {
                "label": _("Utilization"),
                "value": pct_text(s["utilization_pct"]),
                "sub": was("utilization_pct", pct_text),
            },
            {
                "label": _("Leave taken"),
                "value": tidy(s["leave_days"]),
                "sub": _("working days"),
            },
            {
                "label": _("Performance score"),
                "value": "—" if s["score"] is None else f"{s['score']} / 100",
                "sub": _(s["level"]) if s["level"] else _("no work to rate yet"),
                "tone": level_tone(s["level"]),
            },
        ],
    )
    deck.charts(
        _("How the tasks ended"),
        _("The tasks due, and the team's figures against {0}.").format(last),
        {
            "title": _("The tasks due"),
            "kind": "donut",
            "center": _("tasks"),
            "empty": _("No task in this period."),
            "data": slides.ring(
                [
                    (_("Done on time"), s["on_time"], slides.TONE_COLORS["success"]),
                    (_("Done late"), s["late"], slides.TONE_COLORS["warning"]),
                    (_("Done, no due date"), undated, slides.STAGE_COLORS["blue"]),
                    (_("Overdue"), s["overdue"], slides.TONE_COLORS["danger"]),
                    (_("Still open"), open_tasks, slides.STAGE_COLORS["gray"]),
                ]
            ),
        },
        {
            "title": _("{0} against {1}").format(month, last),
            "kind": "bars",
            "empty": "",
            "data": slides.bar_chart(
                [
                    (
                        label,
                        flt(s[key]),
                        _("{0} · was {1}").format(text(s[key]), text(before.get(key))),
                    )
                    for label, key, text in (
                        (_("Timely completion"), "timely_pct", pct_text),
                        (_("Billable hours"), "billable_pct", pct_text),
                        (_("Utilization"), "utilization_pct", pct_text),
                        (_("Timesheet compliance"), "compliance_pct", pct_text),
                        (_("Rework rate"), "rework_pct", pct_text),
                    )
                ],
                top=100,
            ),
        },
    )
    rated = sorted(
        (p for p in report["people"] if p["score"] is not None),
        key=lambda p: -p["score"],
    )
    busiest = sorted(report["people"], key=lambda p: -flt(p["hours"]))[:12]
    deck.part("people")
    deck.charts(
        _("People"),
        _("Each person's performance score and the hours they logged."),
        {
            "title": _("Performance score"),
            "kind": "bars",
            "empty": _("Nobody had work in this period."),
            "data": slides.bar_chart(
                [
                    (
                        p["name"],
                        p["score"],
                        f"{p['score']} · {_(p['level'])}",
                        level_tone(p["level"]) or "neutral",
                    )
                    for p in rated[:12]
                ],
                top=100,
            ),
        },
        {
            "title": _("Hours logged"),
            "kind": "bars",
            "empty": _("No timesheet in this period."),
            "data": slides.bar_chart(
                [
                    (p["name"], flt(p["hours"]), _("{0} h").format(tidy(p["hours"])))
                    for p in busiest
                ]
            ),
        },
    )
    deck.table(
        _("Employee performance"),
        _("Each person's tasks, timeliness, hours and score, best first."),
        [
            {"key": "name", "label": _("Employee"), "width": "20%"},
            {"key": "assigned", "label": _("Assigned"), "num": True},
            {"key": "completed", "label": _("Completed"), "num": True},
            {"key": "overdue", "label": _("Overdue"), "num": True},
            {"key": "timely", "label": _("On time"), "num": True},
            {"key": "hours", "label": _("Hours"), "num": True},
            {"key": "utilization", "label": _("Utilization"), "num": True},
            {"key": "leave", "label": _("Leave (days)"), "num": True},
            {"key": "score", "label": _("Score"), "num": True},
            {"key": "level", "label": _("Level")},
        ],
        [
            {
                "name": p["name"],
                "assigned": p["assigned"],
                "completed": p["completed"],
                "overdue": p["overdue"],
                "timely": pct_text(p["timely_pct"]),
                "hours": tidy(p["hours"]),
                "utilization": pct_text(p["utilization_pct"]),
                "leave": tidy(p["leave_days"]),
                "score": "—" if p["score"] is None else p["score"],
                "level": _(p["level"]) if p["level"] else "—",
                "_tone_level": slides.TONE_COLORS[level_tone(p["level"])],
                "_tone_overdue": slides.TONE_COLORS["danger"] if p["overdue"] else None,
            }
            for p in sorted(report["people"], key=lambda p: -(p["score"] or -1))
        ],
        _("Nobody had work in this period."),
    )
    projects = sorted(
        report["timeliness"]["by_project"], key=lambda r: -r["completed"]
    )[:12]
    # the two sections share a slide; one picked alone has it to itself
    timeliness = {
        "title": _("On time, by project"),
        "kind": "bars",
        "empty": _("No task was completed in this period."),
        "data": slides.bar_chart(
            [
                (
                    r["name"],
                    flt(r["timely_pct"]),
                    _("{0} · {1} done").format(
                        pct_text(r["timely_pct"]), r["completed"]
                    ),
                    "success"
                    if (r["timely_pct"] or 0) >= 90
                    else ("warning" if (r["timely_pct"] or 0) >= 70 else "danger"),
                )
                for r in projects
            ],
            top=100,
        ),
    }
    leave = {
        "title": _("Leave taken (days)"),
        "kind": "bars",
        "empty": _("Nobody took leave in this period."),
        "data": slides.bar_chart(
            [
                (r["name"], flt(r["days"]), _("{0} days").format(tidy(r["days"])))
                for r in sorted(report["leaves"], key=lambda r: -flt(r["days"]))[:12]
            ]
        ),
    }
    if deck.has("timeliness") and deck.has("leave"):
        title = _("Timeliness")
        about = _(
            "The share of tasks done on time, by project, and where leave was taken."
        )
    elif deck.has("timeliness"):
        title = _("Timeliness")
        about = _("The share of tasks done on time, by project.")
    else:
        title, about = _("Leave"), _("Who took leave, and how many days.")
    deck.part("timeliness" if deck.has("timeliness") else "leave").charts(
        title,
        about,
        timeliness if deck.has("timeliness") else None,
        leave if deck.has("leave") else None,
    )
    highlights = report["highlights"]
    deck.part("metrics")
    top_label, support_label = _("Top performer"), _("Needs support")
    deck.table(
        _("Highlights"),
        _("Who did best in this period, and who needs support."),
        [
            {"key": "name", "label": _("Employee"), "width": "20%"},
            {"key": "group", "label": ""},
            {"key": "score", "label": _("Score"), "num": True},
            {"key": "completed", "label": _("Completed"), "num": True},
            {"key": "overdue", "label": _("Overdue"), "num": True},
            {"key": "why", "label": _("Why"), "width": "34%", "muted": True},
        ],
        [
            {
                "name": p["name"],
                "group": support_label if "why" in p else top_label,
                "_tone_group": slides.TONE_COLORS[
                    "warning" if "why" in p else "success"
                ],
                "score": "—" if p["score"] is None else p["score"],
                "completed": p["completed"],
                "overdue": p["overdue"],
                "why": ", ".join(p.get("why") or []) or "",
            }
            for p in highlights["top"] + highlights["support"]
        ],
        _("Nobody had work in this period."),
    )
    deck.part("review")
    deck.review(
        _("Monthly HR review"),
        _("{0} against {1}.").format(month, last),
        report["review"],
        (month, last),
    )
    return deck


def scope_text(filters: dict) -> str:
    """Who the report covers when it is filtered, for the PDF's cover."""
    picked = [
        _("Department: {0}").format(filters["department"])
        if filters["department"]
        else None,
        _("Employee: {0}").format(filters["employee_name"])
        if filters["employee_name"]
        else None,
    ]
    return " · ".join(p for p in picked if p) + "." if any(picked) else ""


# ---------------------------------------------------------------------- the report --


def build(
    period: tuple, department: str | None = None, employee: str | None = None
) -> dict:
    """The report for `period` (report_period's first day, last day and custom)."""
    first, last, custom = period
    previous_first, previous_last = previous_period(first, last, custom)
    people = visible_employees(features=("hr-report",))
    current = HrMonth(first, last, custom)
    previous = HrMonth(previous_first, previous_last, custom)
    erp = erp_data(first, last, current.project_names())
    records = employee_records(erp, people, ("hr-report",))
    everyone = staff_rows(people, records)
    staff = pick_staff(everyone, department, employee)
    # in one company, its employees' work only: the hub's tasks and hours are everyone's
    one_company = active_company() or not sees_everyone(frappe.session.user)
    if department or employee or one_company:
        current.narrow(staff)
        previous.narrow(staff)
        if records is not None:
            records = [e for e in records if staff_key(e) in staff]
    rows = current.person_rows(staff, erp)
    summary = current.summary(rows)
    before = previous.summary(previous.person_rows(staff, None))
    summary["employees"] = headcount(records, last)
    before["employees"] = headcount(records, previous_last)
    projects = current.project_rows(erp, rows)
    return {
        "month": first.strftime("%Y-%m"),
        "custom": custom,
        "first": str(first),
        "last": str(last),
        "label": period_label(first, last, custom),
        "previous_label": period_label(previous_first, previous_last, custom),
        "months": offered_months(),
        "filters": {
            "department": department or None,
            "employee": employee or None,
            "employee_name": everyone[employee]["name"]
            if employee in everyone
            else None,
            "departments": sorted(
                {p["department"] for p in everyone.values() if p["department"]}
            ),
            "employees": employee_choices(everyone, picked=employee),
        },
        "currency": (erp or {}).get("currency"),
        "erp": {**erp_status(erp), "employees_from": employees_source(erp, records)},
        "summary": summary,
        "previous": before,
        "by_department": department_counts(rows),
        "people": rows,
        "leaves": current.leave_rows(staff, erp),
        "timeliness": {
            "by_team": current.timeliness_by(rows, lambda t, owner: owner),
            "by_project": current.timeliness_by(
                rows, lambda t, owner: t["project_name"] or t["project"]
            ),
            "overdue": current.task_list(lambda t: t["overdue"], with_overdue=True),
            "on_time": current.task_list(lambda t: t["on_time"]),
            "late": current.task_list(lambda t: t["late"]),
        },
        "projects": projects,
        "highlights": highlights(rows),
        "review": review(summary, before, rows, projects, erp),
    }


def erp_data(first, last, projects: list[str]) -> dict | None:
    """TBO Smart's get_hr_data for the month as the signed-in person; {"error": why}
    when the ERP site can't be asked or refuses, None before it has the method."""
    if not leads_on():
        return {"error": _("No ERP site is connected (Settings → CRM).")}
    try:
        return call_if_deployed(
            "get_hr_data",
            api=ERP_API,
            permission_message=_(
                "The ERP site didn't allow this: it needs HR Manager, HR User or "
                "System Manager there."
            ),
            from_date=str(first),
            to_date=str(last),
            hub_projects=frappe.as_json(projects),
        )
    except LeadsError as e:
        frappe.clear_last_message()
        return {"error": str(e)}


def erp_status(erp: dict | None) -> dict:
    """What the page says about the ERP's part: whether it came, and who may see what."""
    if erp is None:
        return {
            "available": False,
            "reason": _("The ERP site needs the latest TBO Smart for this part."),
        }
    if erp.get("error"):
        return {"available": False, "reason": erp["error"]}
    access = erp.get("access") or {}
    return {
        "available": True,
        "reason": None,
        "salaries": bool(access.get("salaries")),
        "working_days": erp.get("working_days"),
    }


def usable(erp: dict | None) -> dict:
    return erp if erp and not erp.get("error") else {}


def employee_records(
    erp: dict | None, people: list[dict], features: tuple
) -> list[dict] | None:
    """The active Employee records: the ERP site's when it answered, else the hub's own
    (it has none today); None when neither has any, so the headcount reads "—" rather
    than a count of accounts. Someone only their company role's tick lets in (`features`)
    sees the ERP site's, which are their company's, or just those of `people`."""
    records = active_employees(erp)
    if records is None or sees_everyone(frappe.session.user):
        return records
    if employees_source(erp, records) == "erp" and ticked_company(*features):
        return records
    seen = {p.user_id for p in people}
    return [r for r in records if r.get("user") in seen]


def active_employees(erp: dict | None) -> list[dict] | None:
    data = usable(erp)
    if "employees" in data:
        return data["employees"]
    if not frappe.db.exists("DocType", "Employee"):
        return None
    meta = frappe.get_meta("Employee")
    fields = ["user_id as user", "name as employee", "employee_name"] + [
        f for f in ("department", "designation", "date_of_joining") if meta.has_field(f)
    ]
    rows = frappe.get_all("Employee", filters={"status": "Active"}, fields=fields)
    return rows or None


def employees_source(erp: dict | None, records: list[dict] | None) -> str | None:
    if records is None:
        return None
    return "erp" if "employees" in usable(erp) else "hub"


def headcount(records: list[dict] | None, last) -> int | None:
    """Active Employee records that had joined by `last` (all of them when the record
    has no joining date)."""
    if records is None:
        return None
    return sum(
        1
        for e in records
        if not e.get("date_of_joining")
        or getdate(e["date_of_joining"]) <= getdate(last)
    )


def staff_key(record: dict) -> str:
    """An Employee record's key in staff_rows: its user, or the Employee for someone
    without a hub account."""
    return record.get("user") or f"employee:{record['employee']}"


def employee_choices(staff: dict[str, dict], picked: str | None = None) -> list[dict]:
    """What the Employee filter offers, by name: the `staff` who still work here, plus the
    one already `picked`."""
    choices = [
        {"value": key, "label": p["name"], "department": p["department"]}
        for key, p in staff.items()
    ]
    return sorted(
        only_active(choices, keep=(picked,), key="value"),
        key=lambda e: e["label"].lower(),
    )


def pick_staff(
    staff: dict[str, dict], department: str | None, employee: str | None
) -> dict[str, dict]:
    """The people the report's filters keep: one department and/or one person."""
    return {
        key: person
        for key, person in staff.items()
        if (not department or person["department"] == department)
        and (not employee or key == employee)
    }


def staff_rows(people, records: list[dict] | None) -> dict[str, dict]:
    """The people the report lists: one per active Employee record when there are any
    (their hub work found through the Employee's user), else every active agent. `team`
    groups the team-wise numbers: the department, else the person's first helpdesk team."""
    agents = {p.user_id: p for p in people}
    teams = teams_of(list(agents))
    out = {}
    if records is None:
        # without the ERP site's Employee records, the active company is its hub members
        members = {p["user"] for p in company_people([{"user": u} for u in agents])}
        for p in (p for p in people if p.user_id in members):
            out[p.user_id] = {
                "user": p.user_id,
                "name": p.employee_name,
                "image": p.image,
                "employee": p.employee,
                "department": p.department,
                "designation": p.designation,
                "team": p.department or teams.get(p.user_id),
            }
        return out
    for e in records:
        agent = agents.get(e.get("user"))
        # someone without a hub account is still listed, with no hub work
        key = staff_key(e)
        out[key] = {
            "user": key,
            "name": e.get("employee_name") or (agent.employee_name if agent else key),
            "image": agent.image if agent else None,
            "employee": e["employee"],
            "department": e.get("department"),
            "designation": e.get("designation"),
            "team": e.get("department") or teams.get(e.get("user")),
        }
    return out


def teams_of(users: list[str]) -> dict[str, str]:
    """Each user's first enabled helpdesk team, by name."""
    member = frappe.qb.DocType("HD Team Member")
    team = frappe.qb.DocType("HD Team")
    found = {}
    for user, name in (
        frappe.qb.from_(member)
        .join(team)
        .on(team.name == member.parent)
        .select(member.user, member.parent)
        .where(
            (member.parenttype == "HD Team")
            & member.user.isin(users or [""])
            & (team.disabled == 0)
        )
        .orderby(member.parent)
        .run()
    ):
        found.setdefault(user, name)
    return found


class HrMonth:
    """A month's (or a custom range's) tasks, time and leave on the hub, and what they
    add up to."""

    def __init__(self, first, last, custom: bool = False):
        self.first, self.last = first, last
        # a project's value for a month, scaled to a custom range's days
        self.months = (date_diff(last, first) + 1) / DAYS_IN_A_MONTH if custom else 1
        # the people a filtered report keeps (narrow); None is everyone
        self.users: set[str] | None = None
        today = getdate(nowdate())
        # a month in progress counts the working days up to today only
        self.until = min(last, today)
        self.days = self.working_days()
        self.tasks = self.load_tasks()
        self.hours = self.load_hours()
        self.leaves = self.load_leaves()

    # --- loading ------------------------------------------------------------------

    def working_days(self) -> dict:
        """{day: the hours it holds} for the month's working days up to `until`."""
        days, day = {}, self.first
        while day <= self.until:
            hours = max_hours(day)
            if hours:
                days[day] = hours
            day = add_days(day, 1)
        return days

    def load_tasks(self) -> list[dict]:
        """Every assigned task due in the month (or, with no due date, made in it),
        cancelled ones left out: the Digital report's rule, for every department."""
        Task = frappe.qb.DocType("Task")
        Project = frappe.qb.DocType("Project")
        start, end = f"{self.first} 00:00:00", f"{self.last} 23:59:59"
        rows = (
            frappe.qb.from_(Task)
            .left_join(Project)
            .on(Project.name == Task.project)
            .select(
                Task.name,
                Task.subject,
                Task.project,
                Task["_assign"],
                Task.status,
                Task.priority,
                Task.exp_end_date,
                Task.completed_on,
                Task.reopen_count,
                Project.project_name,
            )
            .where(Task.status != "Cancelled")
            .where(
                Task.exp_end_date[self.first : self.last]
                | (Task.exp_end_date.isnull() & Task.creation[start:end])
            )
            .run(as_dict=True)
        )
        rows = [r for r in rows if assignees(r._assign)]
        sent_back = send_backs([r.name for r in rows])
        # a past month as it ended: done by its last day, overdue by then
        cutoff = period_cutoff(self.last)
        tasks = []
        for r in rows:
            done = done_by(r.status, r.completed_on, self.last)
            due = getdate(r.exp_end_date) if r.exp_end_date else None
            completed = getdate(r.completed_on) if done and r.completed_on else None
            late_by = date_diff(completed, due) if done and due and completed else 0
            tasks.append(
                {
                    "name": r.name,
                    "subject": r.subject,
                    "project": r.project,
                    "project_name": r.project_name,
                    "priority": r.priority,
                    # completed after a past month: it was still open then
                    "status": "Open"
                    if r.status == "Completed" and not done
                    else r.status,
                    "users": assignees(r._assign),
                    "due": str(due) if due else None,
                    "completed_on": str(completed) if completed else None,
                    "done": done,
                    "on_time": bool(done and due and completed and late_by <= 0),
                    "late": bool(done and due and completed and late_by > 0),
                    "late_by": max(late_by, 0),
                    "overdue": bool(not done and due and due < cutoff),
                    "days_overdue": date_diff(cutoff, due)
                    if not done and due and due < cutoff
                    else 0,
                    "reworked": bool(sent_back.get(r.name) or cint(r.reopen_count)),
                }
            )
        return tasks

    def load_hours(self) -> dict:
        """{user: {"hours", "billable", "by_project": {project: hours},
        "logged_days", "overtime"}}. Hours are the Scoreboard's (logged_hours: a day
        never counts for more than the work day); billable is the billable share of
        what was logged, overtime what was logged past the work day and
        the approved overtime sheets (docs/overtime.md)."""
        out = defaultdict(
            lambda: {
                "hours": 0.0,
                "billable": 0.0,
                "by_project": defaultdict(float),
                "logged_days": 0,
                "overtime": 0.0,
            }
        )
        for row in logged_hours(self.first, self.last):
            out[row["user"]]["hours"] += row["hours"]
            out[row["user"]]["by_project"][row["project"]] += row["hours"]
        Log = frappe.qb.DocType("Timesheet Detail")
        Sheet = frappe.qb.DocType("Timesheet")
        on_sheet = IfNull(Sheet.overtime_sheet, "") != ""
        raw = (
            frappe.qb.from_(Log)
            .join(Sheet)
            .on(Sheet.name == Log.parent)
            .select(
                Sheet.owner.as_("user"),
                Date(Log.from_time).as_("day"),
                Log.custom_billable.as_("billable"),
                on_sheet.as_("overtime"),
                Sum(Log.hours).as_("hours"),
            )
            .where(
                (Log.parenttype == "Timesheet")
                & (Sheet.docstatus < 2)
                & Log.from_time.between(
                    f"{self.first} 00:00:00", f"{self.last} 23:59:59"
                )
            )
            .groupby(Sheet.owner, Date(Log.from_time), Log.custom_billable, on_sheet)
            .run(as_dict=True)
        )
        days, billable = defaultdict(float), defaultdict(float)
        logged = defaultdict(float)
        for r in raw:
            if r.overtime:
                out[r.user]["overtime"] += flt(r.hours)
            else:
                days[(r.user, getdate(r.day))] += flt(r.hours)
            logged[r.user] += flt(r.hours)
            if r.billable:
                billable[r.user] += flt(r.hours)
        for (user, day), hours in days.items():
            out[user]["logged_days"] += 1
            out[user]["overtime"] += max(0.0, hours - day_limit(day))
        for user, total in logged.items():
            if total:
                out[user]["billable"] = out[user]["hours"] * billable[user] / total
        return out

    def load_leaves(self) -> dict:
        """{user: [{"leave_type", "from_date", "to_date", "days"}]}: HD Leave (the ERP
        site's approved leave) in the month, counted on working days, half days as 0.5."""
        rows = frappe.get_all(
            "HD Leave",
            filters={
                "from_date": ("<=", self.last),
                "to_date": (">=", self.first),
            },
            fields=[
                "user",
                "leave_type",
                "from_date",
                "to_date",
                "half_day",
                "half_day_date",
            ],
            order_by="from_date asc",
        )
        out = defaultdict(list)
        for leave in rows:
            # {working day: 1, or 0.5 for a half day}
            fractions = {}
            day = max(getdate(leave.from_date), self.first)
            last = min(getdate(leave.to_date), self.last)
            while day <= last:
                if max_hours(day):
                    fractions[day] = 0.5 if is_half_day(leave, day) else 1
                day = add_days(day, 1)
            out[leave.user].append(
                {
                    "leave_type": leave.leave_type,
                    "from_date": str(leave.from_date),
                    "to_date": str(leave.to_date),
                    "days": tidy(sum(fractions.values())),
                    "fractions": fractions,
                }
            )
        return out

    def narrow(self, staff: dict):
        """Keep only the tasks and leave of the picked people, and their projects. Hours stay
        whole: a project's value is shared out over everyone's hours on it."""
        self.users = set(staff)
        self.tasks = [t for t in self.tasks if self.users & set(t["users"])]
        self.leaves = {u: rows for u, rows in self.leaves.items() if u in self.users}

    def project_names(self) -> list[str]:
        projects = {t["project"] for t in self.tasks if t["project"]}
        for user, hours in self.hours.items():
            if self.users is None or user in self.users:
                projects |= {p for p in hours["by_project"] if p}
        return sorted(projects)

    # --- people -------------------------------------------------------------------

    def leave_taken(self, user: str) -> tuple[float, float]:
        """(days, work hours) a person's leave took from the working days so far."""
        days = hours = 0.0
        for leave in self.leaves.get(user, []):
            for day, fraction in leave["fractions"].items():
                if day in self.days:
                    days += fraction
                    hours += self.days[day] * fraction
        return days, hours

    def person_rows(self, staff: dict, erp: dict | None) -> list[dict]:
        """One row per active agent (items 13–26, 57–63)."""
        salaries = usable(erp).get("salaries") or {}
        # a salary is monthly: its hour cost comes from the whole calendar month
        month_first = getdate(get_first_day(self.first))
        full_month_hours = sum(
            max_hours(add_days(month_first, i))
            for i in range(date_diff(get_last_day(month_first), month_first) + 1)
        )
        rows = []
        for user, person in staff.items():
            mine = [t for t in self.tasks if user in t["users"]]
            done = [t for t in mine if t["done"]]
            late = [t for t in done if t["late"]]
            timed = [t for t in done if t["on_time"] or t["late"]]
            hours = self.hours.get(user) or {
                "hours": 0.0,
                "billable": 0.0,
                "by_project": {},
                "logged_days": 0,
                "overtime": 0.0,
            }
            leave_days = sum(leave["days"] for leave in self.leaves.get(user, []))
            away_days, away_hours = self.leave_taken(user)
            available = max(0.0, sum(self.days.values()) - away_hours)
            work_days = max(0.0, len(self.days) - away_days)
            projects = {t["project"] for t in mine if t["project"]} | {
                p for p in hours["by_project"] if p
            }
            completion = pct(len(done), len(mine))
            timely = pct(len(timed) - len(late), len(timed))
            compliance = (
                min(100, pct(hours["logged_days"], work_days)) if work_days else None
            )
            # nothing to rate without tasks or time: unrated, not 0
            score = (
                average([completion, timely, compliance])
                if mine or hours["hours"]
                else None
            )
            salary = salaries.get(user)
            row = {
                **person,
                "projects": len(projects),
                "assigned": len(mine),
                "completed": len(done),
                "on_time": len(timed) - len(late),
                "late": len(late),
                "overdue": sum(t["overdue"] for t in mine),
                "timely_pct": timely,
                "completion_pct": completion,
                "avg_delay": round(sum(t["late_by"] for t in late) / len(late), 1)
                if late
                else None,
                "hours": tidy(hours["hours"]),
                "billable_hours": round(hours["billable"], 1),
                "billable_pct": pct(hours["billable"], hours["hours"]),
                "leave_days": tidy(leave_days),
                "leave_instances": len(self.leaves.get(user, [])),
                "available_hours": round(available, 1),
                "utilization_pct": pct(hours["hours"], available),
                "compliance_pct": compliance,
                "overtime": tidy(hours["overtime"]),
                "reworked": sum(t["reworked"] for t in done),
                "rework_pct": pct(sum(t["reworked"] for t in done), len(done)),
                "score": score,
                "level": rating(score),
                "by_project": dict(hours["by_project"]),
                # the salary cost of an hour: a month's gross over the month's work hours
                "hour_cost": flt(salary) / full_month_hours
                if salary and full_month_hours
                else None,
                "salary": salary,
            }
            rows.append(row)
        self.workload(rows)
        rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0), r["name"]))
        return rows

    @staticmethod
    def workload(rows: list[dict]):
        """Item 62: each person's tasks against the team's average."""
        busy = [r["assigned"] for r in rows if r["assigned"]]
        mean = sum(busy) / len(busy) if busy else 0
        for r in rows:
            if not mean or not r["assigned"]:
                r["workload"] = "none" if not r["assigned"] else None
            elif r["assigned"] >= mean * OVERLOADED:
                r["workload"] = "high"
            elif r["assigned"] <= mean * LIGHT:
                r["workload"] = "light"
            else:
                r["workload"] = "balanced"

    # --- the whole team -------------------------------------------------------------

    def summary(self, rows: list[dict]) -> dict:
        """Items 1–12: the month for everyone (a task shared by several people counts
        once here)."""
        done = [t for t in self.tasks if t["done"]]
        late = sum(t["late"] for t in done)
        timed = sum(t["on_time"] or t["late"] for t in done)
        hours = sum(r["hours"] for r in rows)
        billable = sum(r["billable_hours"] for r in rows)
        available = sum(r["available_hours"] for r in rows)
        score = average([r["score"] for r in rows if r["assigned"] or r["hours"]])
        return {
            "employees": len(rows),
            "assigned": len(self.tasks),
            "completed": len(done),
            "on_time": timed - late,
            "late": late,
            "overdue": sum(t["overdue"] for t in self.tasks),
            "timely_pct": pct(timed - late, timed),
            "hours": tidy(hours),
            "billable_pct": pct(billable, hours),
            "leave_days": tidy(sum(r["leave_days"] for r in rows)),
            "utilization_pct": pct(hours, available),
            "compliance_pct": average(
                [r["compliance_pct"] for r in rows if r["compliance_pct"] is not None]
            ),
            "overtime": tidy(sum(r["overtime"] for r in rows)),
            "rework_pct": pct(sum(t["reworked"] for t in done), len(done)),
            "score": score,
            "level": rating(score),
        }

    def timeliness_by(self, rows: list[dict], key) -> list[dict]:
        """Items 40–41: timely completion grouped by `key(task, owner's department)`.
        A task shared across departments counts once in each."""
        team = {r["user"]: r["team"] or _("No team") for r in rows}
        groups = defaultdict(
            lambda: {"completed": 0, "on_time": 0, "late": 0, "overdue": 0}
        )
        for t in self.tasks:
            names = {
                key(t, team.get(u, _("No team")))
                for u in t["users"]
                if self.users is None or u in self.users
            }
            for name in names:
                if not name:
                    continue
                g = groups[name]
                g["completed"] += t["done"]
                g["on_time"] += t["on_time"]
                g["late"] += t["late"]
                g["overdue"] += t["overdue"]
        return sorted(
            (
                {
                    "name": name,
                    **g,
                    "timely_pct": pct(g["on_time"], g["on_time"] + g["late"]),
                }
                for name, g in groups.items()
            ),
            key=lambda g: (-g["completed"], g["name"]),
        )

    def task_list(self, keep, with_overdue: bool = False) -> list[dict]:
        """Items 42–43: the tasks `keep` picks, with who has them."""
        names = people_names({u for t in self.tasks for u in t["users"]})
        out = []
        for t in self.tasks:
            if not keep(t):
                continue
            out.append(
                {
                    "name": t["name"],
                    "subject": t["subject"],
                    "project": t["project_name"] or t["project"],
                    "users": t["users"],
                    "people": [names.get(u, u) for u in t["users"]],
                    "late_by": t["late_by"],
                    "due": t["due"],
                    "completed_on": t["completed_on"],
                    "priority": t["priority"],
                    "status": t["status"],
                    "days_overdue": t["days_overdue"] if with_overdue else None,
                }
            )
        out.sort(key=lambda t: (-(t["days_overdue"] or 0), t["due"] or "", t["name"]))
        return out

    def leave_rows(
        self, staff: dict, erp: dict | None, everyone: bool = False
    ) -> list[dict]:
        """Items 27–34: each person's leave, from the ERP site when it answered (types,
        balances, attendance), else the hub's mirror of approved leave. The reason a person
        gave is left out: the owner asked for it to be hidden (2026-12-15). Only people
        with leave or attendance in the month, unless `everyone`."""
        data = usable(erp)
        # by employee, not user: an employee may have no hub account
        erp_leaves = defaultdict(list)
        for leave in data.get("leaves") or []:
            erp_leaves[leave["employee"]].append(leave)
        balances = data.get("leave_balances") or {}
        attendance = data.get("attendance") or {}
        rows = []
        for user, person in staff.items():
            employee = person["employee"]
            leaves = erp_leaves.get(employee) if data else None
            if leaves is None:
                leaves = self.leaves.get(user, [])
            marked = attendance.get(employee)
            if not everyone and not leaves and not marked:
                continue
            rows.append(
                {
                    "user": user,
                    "name": person["name"],
                    "department": person["department"],
                    "leaves": [
                        {
                            "leave_type": leave.get("leave_type"),
                            "from_date": str(leave.get("from_date")),
                            "to_date": str(leave.get("to_date")),
                            "days": tidy(flt(leave.get("days"))),
                        }
                        for leave in leaves
                    ],
                    "days": tidy(sum(flt(leave.get("days")) for leave in leaves)),
                    "instances": len(leaves),
                    "balance": balances.get(employee),
                    "present": (marked or {}).get("present"),
                    "absent": (marked or {}).get("absent"),
                    "half_day": (marked or {}).get("half_day"),
                }
            )
        rows.sort(key=lambda r: (-r["days"], r["name"]))
        return rows

    # --- projects -----------------------------------------------------------------

    def project_rows(self, erp: dict | None, people: list[dict]) -> list[dict]:
        """Items 44–56: each project worked on in the month, its amount from the ERP
        site and its cost from the hours logged on it at each person's hour cost."""
        names = self.project_names()
        if not names:
            return []
        data = usable(erp)
        amounts = data.get("projects") or {}
        sees_salaries = bool((data.get("access") or {}).get("salaries"))
        Project = frappe.qb.DocType("Project")
        info = {
            r.name: r
            for r in frappe.qb.from_(Project)
            .select(
                Project.name,
                Project.project_name,
                Project.customer,
                Project.status,
                Project.expected_start_date,
                Project.expected_end_date,
            )
            .where(Project.name.isin(names))
            .run(as_dict=True)
        }
        estimates = project_estimates(names)
        actual = project_hours(names, counted_to(self.last))
        hour_cost = {p["user"]: p["hour_cost"] for p in people}
        person_name = {p["user"]: p["name"] for p in people}
        rows = []
        for name in names:
            p = info.get(name) or frappe._dict(name=name)
            erp_project = amounts.get(name) or {}
            everyones_hours = {
                user: hours["by_project"].get(name, 0)
                for user, hours in self.hours.items()
                if hours["by_project"].get(name)
            }
            # a filtered report: the picked people's hours, set against their share of
            # what the project earned
            month_hours = {
                user: h
                for user, h in everyones_hours.items()
                if self.users is None or user in self.users
            }
            share = (
                sum(month_hours.values()) / sum(everyones_hours.values())
                if everyones_hours
                else 1
            )
            employees = {
                u
                for t in self.tasks
                if t["project"] == name
                for u in t["users"]
                if self.users is None or u in self.users
            }
            employees |= set(month_hours)
            cost = None
            costs = []
            if sees_salaries:
                costs = [
                    {
                        "name": person_name.get(user, user),
                        "hours": tidy(hours),
                        "cost": round(hours * hour_cost[user], 2)
                        if hour_cost.get(user)
                        else None,
                    }
                    for user, hours in sorted(month_hours.items(), key=lambda i: -i[1])
                ]
                cost = round(sum(c["cost"] or 0 for c in costs), 2)
            amount = erp_project.get("amount")
            billing = erp_project.get("billing_type")
            value = month_value(
                amount, billing, p.expected_start_date, p.expected_end_date
            )
            if value is not None:
                value = round(value * self.months, 2)
            earned = round(value * share, 2) if value is not None else None
            margin = (
                round(earned - cost, 2)
                if earned is not None and cost is not None
                else None
            )
            ratio = pct(cost, earned) if earned and cost is not None else None
            rows.append(
                {
                    "project": name,
                    "project_name": p.project_name or name,
                    "customer": p.customer or erp_project.get("customer"),
                    "status": p.status,
                    "amount": amount,
                    "billing_type": billing,
                    "month_value": value,
                    "start": str(p.expected_start_date)
                    if p.expected_start_date
                    else None,
                    "end": str(p.expected_end_date) if p.expected_end_date else None,
                    "estimated_hours": round(estimates.get(name, 0), 1) or None,
                    "actual_hours": round(actual.get(name, 0), 1),
                    "month_hours": round(sum(month_hours.values()), 1),
                    "employees": sorted(person_name.get(u, u) for u in employees),
                    "costs": costs if sees_salaries else None,
                    "cost": cost,
                    "margin": margin,
                    "margin_pct": pct(margin, earned)
                    if margin is not None and earned
                    else None,
                    "cost_ratio": ratio,
                    "status_label": affordability(ratio),
                }
            )
        self.value_of_work(people, rows)
        rows.sort(key=lambda r: (-(r["month_hours"] or 0), r["project_name"]))
        return rows

    def value_of_work(self, people: list[dict], projects: list[dict]):
        """Item 57: what each person's work was worth this month (their share of each
        project's hours times the project's value for the month), next to their salary."""
        value = {p["project"]: p["month_value"] for p in projects}
        totals = defaultdict(float)
        for hours in self.hours.values():
            for project, h in hours["by_project"].items():
                totals[project] += h
        for person in people:
            hours = (self.hours.get(person["user"]) or {}).get("by_project") or {}
            worth = [
                value[p] * h / totals[p]
                for p, h in hours.items()
                if value.get(p) is not None and totals[p]
            ]
            person["work_value"] = round(sum(worth), 2) if worth else None
            person.pop("by_project", None)


def month_value(amount, billing, start, end) -> float | None:
    """What a project is worth in one month: a monthly amount as it is, a fixed one
    spread over the project's months (unknown without both dates)."""
    if amount is None:
        return None
    if billing == MONTHLY:
        return flt(amount)
    if start and end and getdate(end) >= getdate(start):
        return round(flt(amount) / (month_diff(end, start) or 1), 2)
    return None


def affordability(ratio: int | None) -> str | None:
    if ratio is None:
        return None
    if ratio > 100:
        return "loss"
    return "healthy" if ratio <= HEALTHY_COST_RATIO else "tight"


def project_estimates(projects: list[str]) -> dict[str, float]:
    Task = frappe.qb.DocType("Task")
    return {
        r[0]: flt(r[1])
        for r in frappe.qb.from_(Task)
        .select(Task.project, Sum(Task.custom_estimated_hours))
        .where(Task.project.isin(projects) & (Task.status != "Cancelled"))
        .groupby(Task.project)
        .run()
    }


def project_hours(projects: list[str], upto=None) -> dict[str, float]:
    """The hours logged on each project: ever, or by the end of `upto` (a past period's
    last day, so it shows the hours as they stood then)."""
    Log = frappe.qb.DocType("Timesheet Detail")
    Sheet = frappe.qb.DocType("Timesheet")
    return {
        r[0]: flt(r[1])
        for r in frappe.qb.from_(Log)
        .join(Sheet)
        .on(Sheet.name == Log.parent)
        .select(Log.project, Sum(Log.hours))
        .where(
            (Log.parenttype == "Timesheet")
            & (Sheet.docstatus < 2)
            & Log.project.isin(projects)
            & logged_by(Log, upto)
        )
        .groupby(Log.project)
        .run()
    }


def logged_by(Log, upto):
    """The timesheet rows logged by the end of `upto`; every row without it."""
    return Log.from_time <= f"{upto} 23:59:59" if upto else Log.name.isnotnull()


def people_names(users) -> dict[str, str]:
    users = sorted(u for u in users if u)
    if not users:
        return {}
    return dict(
        frappe.get_all(
            "User",
            filters={"name": ("in", users)},
            fields=["name", "full_name"],
            as_list=True,
        )
    )


def department_counts(rows: list[dict]) -> list[dict]:
    """Item 2: people per department, and per designation inside it."""
    groups = defaultdict(lambda: defaultdict(int))
    for r in rows:
        groups[r["department"] or ""][r["designation"] or ""] += 1
    return sorted(
        (
            {
                "department": department,
                "count": sum(roles.values()),
                "roles": sorted(
                    ({"designation": d, "count": c} for d, c in roles.items()),
                    key=lambda r: -r["count"],
                ),
            }
            for department, roles in groups.items()
        ),
        key=lambda g: (-g["count"], g["department"]),
    )


def highlights(rows: list[dict]) -> dict:
    """Items 64–65: the best scores of people who had work, and who needs a hand."""
    worked = [r for r in rows if r["assigned"] and r["score"] is not None]
    top = sorted(worked, key=lambda r: (-r["score"], -r["completed"]))[:TOP_PERFORMERS]
    support = [
        r
        for r in rows
        if (r["score"] is not None and r["assigned"] and r["score"] < SUPPORT_SCORE)
        or r["overdue"] >= SUPPORT_OVERDUE
    ]
    return {
        "top": [person_brief(r) for r in top],
        "support": [
            {**person_brief(r), "why": support_reasons(r)}
            for r in sorted(support, key=lambda r: (r["score"] or 0, -r["overdue"]))
        ],
    }


def person_brief(row: dict) -> dict:
    return {
        "user": row["user"],
        "name": row["name"],
        "department": row["department"],
        "score": row["score"],
        "level": row["level"],
        "completed": row["completed"],
        "overdue": row["overdue"],
    }


def support_reasons(row: dict) -> list[str]:
    reasons = []
    if row["overdue"] >= SUPPORT_OVERDUE:
        reasons.append(_("{0} tasks overdue").format(row["overdue"]))
    if row["timely_pct"] is not None and row["timely_pct"] < SUPPORT_SCORE:
        reasons.append(_("{0}% on time").format(row["timely_pct"]))
    if row["compliance_pct"] is not None and row["compliance_pct"] < SUPPORT_SCORE:
        reasons.append(
            _("timesheets on {0}% of working days").format(row["compliance_pct"])
        )
    return reasons


# ------------------------------------------------------------------------ the review --


def review(summary, before, rows, projects, erp) -> list[dict]:
    """Items 67–71 as a report: per summary its figures this month and last month, and
    a note only where a figure needs a name or a reason. Worked out from the numbers
    above (no AI)."""
    s, b = summary, before

    def row(drill, label, now, then=None, text=str, tone=None):
        return {
            "drill": drill,
            "label": label,
            "value": "—" if now is None else text(now),
            "previous": None if then is None else text(then),
            "tone": tone,
        }

    rated = [r for r in rows if r["score"] is not None]
    level_tone = {"Excellent": "success", "Good": "success", "Average": "warning"}
    performance = {
        "key": "performance",
        "title": _("Overall employee performance"),
        "rows": [
            row(
                "score",
                _("Performance level"),
                _(s["level"]) if s["level"] else None,
                _(b["level"]) if b["level"] else None,
                tone=level_tone.get(s["level"], "danger") if s["level"] else None,
            ),
            row("score", _("Score out of 100"), s["score"], b["score"]),
            row("rated", _("People with work"), len(rated)),
            row(
                "good",
                _("Rated Good or Excellent"),
                sum(r["score"] >= 75 for r in rated),
            ),
        ],
        "note": None
        if s["score"] is not None
        else _("No tasks or timesheets in this period to rate yet."),
    }
    attendance = {
        "key": "attendance",
        "title": _("Attendance & leave"),
        "rows": [
            # only the leave taken, against last month: a head count and the
            # timesheet days beside it confused
            row("leave", _("Leave taken (days)"), s["leave_days"], b["leave_days"]),
        ],
        "note": None,
    }
    tasks = {
        "key": "tasks",
        "title": _("Task completion & delay"),
        "rows": [
            row("assigned", _("Tasks due"), s["assigned"], b["assigned"]),
            row("completed", _("Completed"), s["completed"], b["completed"]),
            row("late", _("Completed late"), s["late"], b["late"]),
            row(
                "overdue",
                _("Still overdue"),
                s["overdue"],
                tone="danger" if s["overdue"] else None,
            ),
            row(
                "timely", _("Done on time"), s["timely_pct"], b["timely_pct"], pct_text
            ),
            row(
                "rework",
                _("Had to be redone"),
                s["rework_pct"],
                b["rework_pct"],
                pct_text,
            ),
        ],
        "note": None,
    }
    status = erp_status(erp)
    costed = [p for p in projects if p["cost_ratio"] is not None]
    losing = [p["project_name"] for p in costed if p["status_label"] == "loss"]
    if costed:
        cost_note = (
            _("Cost more than they earned: {0}.").format(", ".join(losing))
            if losing
            else None
        )
    elif not status["available"]:
        cost_note = _("Project costs need the ERP site: {0}").format(status["reason"])
    elif not status.get("salaries"):
        cost_note = _("Project costs need salary access on the ERP site.")
    else:
        cost_note = _("No project has both an amount and logged hours in this period.")
    cost = {
        "key": "cost",
        "title": _("Project cost efficiency"),
        "rows": [
            row("projects", _("Projects worked on"), len(projects)),
            row("costed", _("Projects with costs"), len(costed) if costed else None),
            row(
                "healthy",
                _("Healthy (cost within {0}%)").format(HEALTHY_COST_RATIO),
                sum(p["status_label"] == "healthy" for p in costed) if costed else None,
                tone="success" if costed else None,
            ),
            row(
                "tight",
                _("Tight"),
                sum(p["status_label"] == "tight" for p in costed) if costed else None,
                tone="warning" if costed else None,
            ),
            row(
                "loss",
                _("Loss"),
                len(losing) if costed else None,
                tone="danger" if losing else None,
            ),
        ],
        "note": cost_note,
    }
    heavy = [r["name"] for r in rows if r.get("workload") == "high"]
    workload = {
        "key": "workload",
        "title": _("Employee workload & utilization"),
        "rows": [
            row(
                "utilization",
                _("Available hours used"),
                s["utilization_pct"],
                b["utilization_pct"],
                pct_text,
            ),
            row("hours", _("Hours logged"), s["hours"], b["hours"]),
            row("overtime", _("Overtime hours"), s["overtime"], b["overtime"]),
            row("heavy", _("People with a heavy load"), len(heavy)),
        ],
        "note": _("Carrying the most tasks: {0}.").format(", ".join(heavy[:5]))
        if heavy
        else None,
    }
    return [performance, attendance, tasks, cost, workload]
