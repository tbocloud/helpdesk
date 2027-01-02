"""The Project Head report (docs/project-head-report.md): every project's status, progress,
hours and payments, and how the people on them are doing, for a date range, with a PDF and
an Excel download.

The hub's own Projects, Tasks and Timesheets give the projects, their progress and the
team's work; the ERP site gives the projects' amounts and payments (TBO Smart's
hub_reports.get_project_finance). A project's status and payments are as of today; its
tasks and hours, and the team's, stand as the chosen range ended (today while it runs). A figure the ERP site doesn't give
reads as N/A with the reason, never as 0."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.query_builder import Order
from frappe.query_builder.functions import Date, IfNull, Sum
from frappe.utils import (
    add_days,
    cint,
    date_diff,
    flt,
    fmt_money,
    formatdate,
    get_first_day,
    get_last_day,
    getdate,
    nowdate,
    strip_html,
)

from helpdesk import project_report_rules as rules
from helpdesk.amc import AMC, AMC_EXPIRED, CANCELLED
from helpdesk.api.dm_report import pct
from helpdesk.api.hr_report import (
    ERP_API,
    LIGHT,
    OVERLOADED,
    HrMonth,
    erp_status,
    logged_by,
    people_names,
    project_hours,
    staff_rows,
)
from helpdesk.api.performance import sees_everyone, visible_employees
from helpdesk.company_roles import ticked
from helpdesk.helpdesk.doctype.project.project import DELIVERY_DATES
from helpdesk.integrations.crm.leads import LeadsError, call_if_deployed, leads_on
from helpdesk.report_slides import outline as list_slides
from helpdesk.report_slides import pick, read_sections
from helpdesk.support_contracts import ACTIVE
from helpdesk.tasky.permissions import PROJECT_MANAGER_ROLE, ticked_projects
from helpdesk.team_dashboard import assignees
from helpdesk.utils import only_active
from helpdesk.work_calendar import counted_to, done_by, period_cutoff
from helpdesk.work_hours import day_limit

NOT_ALLOWED = "The Project Head report is for project managers and team leads."
MAX_RANGE_DAYS = 366
# the most of anything a list in the report names
TOP = 3
TASK_LIST_LIMIT = 50
# the most time entries a download or a drill-down carries
ENTRY_LIMIT = 5000
EXPENSES_UNAVAILABLE = (
    "Expenses aren't recorded against hub projects on the ERP site, so a project's "
    "expenses can't be shown yet."
)


# ----------------------------------------------------------------- who sees it --


def can_see_report(user: str | None = None) -> bool:
    """Everyone who sees the whole team, Project Managers (their own projects), and
    whoever's company role ticks it (that company's projects)."""
    user = user or frappe.session.user
    return (
        sees_everyone(user)
        or PROJECT_MANAGER_ROLE in frappe.get_roles(user)
        or ticked("project-report", user=user)
    )


def require_access():
    if not can_see_report():
        frappe.throw(_(NOT_ALLOWED), frappe.PermissionError)


def own_projects(user: str) -> set[str] | None:
    """The projects `user` may report on: None (all) for those who see everyone, else the
    projects they lead or are a member of; the company's (`ticked_projects`) for someone
    only their company role's tick lets in."""
    if sees_everyone(user):
        return None
    if PROJECT_MANAGER_ROLE not in frappe.get_roles(user):
        return ticked_projects("project-report", user=user)
    led = frappe.get_all("Project", filters={"project_lead": user}, pluck="name")
    member = frappe.get_all(
        "Project User", filters={"user": user, "parenttype": "Project"}, pluck="parent"
    )
    return set(led) | set(member)


def ticked_features(user: str) -> tuple:
    """What lets in someone who isn't a Project Manager: their company role's tick, which
    also shows that company's people."""
    return () if PROJECT_MANAGER_ROLE in frappe.get_roles(user) else ("project-report",)


# ------------------------------------------------------------------- endpoints --


@frappe.whitelist()
def get_report(
    from_date: str | None = None,
    to_date: str | None = None,
    status: str | None = None,
    project: str | None = None,
    customer: str | None = None,
    member: str | None = None,
    manager: str | None = None,
    department: str | None = None,
    project_type: str | None = None,
) -> dict:
    require_access()
    return build(
        read_filters(
            from_date,
            to_date,
            status,
            project,
            customer,
            member,
            manager,
            department,
            project_type,
        )
    )


@frappe.whitelist()
def get_time_entries(
    from_date: str | None = None,
    to_date: str | None = None,
    project: str | None = None,
    member: str | None = None,
) -> list[dict]:
    """The time logs behind a cell of the timesheet grid: a project's, a person's, or a
    person's on a project; `project` "" is the time logged on none."""
    require_access()
    filters = read_filters(from_date, to_date)
    everything, left_out = load_projects(own_projects(frappe.session.user))
    names = {p.name for p in everything}
    if project and project not in names:
        frappe.throw(_("You can't see this project."), frappe.PermissionError)
    scoped = own_projects(frappe.session.user) is not None
    return time_entries(
        filters,
        {project} if project else names if scoped else None,
        left_out,
        [{"user": member}] if member else None,
        no_project=project == "",
    )


@frappe.whitelist()
def export_pdf(
    from_date: str | None = None,
    to_date: str | None = None,
    status: str | None = None,
    project: str | None = None,
    customer: str | None = None,
    member: str | None = None,
    manager: str | None = None,
    department: str | None = None,
    project_type: str | None = None,
    pages: str | None = None,
    outline: int | str = 0,
):
    """The report as a PDF. With `project` it is that project's report, with `member`
    that person's performance report. `pages` keeps to the slides picked from its
    `outline`, which lists them instead."""
    from helpdesk.project_report_deck import deck_context, send_deck

    require_access()
    report = build(
        read_filters(
            from_date,
            to_date,
            status,
            project,
            customer,
            member,
            manager,
            department,
            project_type,
        ),
        downloads=True,
    )
    deck = deck_context(report, report_title(report))
    if cint(outline):
        return list_slides(deck["slides"])
    deck["slides"] = pick(deck["slides"], pages)
    send_deck(deck, file_name(report))


@frappe.whitelist()
def export_excel(
    from_date: str | None = None,
    to_date: str | None = None,
    status: str | None = None,
    project: str | None = None,
    customer: str | None = None,
    member: str | None = None,
    manager: str | None = None,
    department: str | None = None,
    project_type: str | None = None,
    sections: str | None = None,
):
    """The report as an Excel workbook: the sheets of its `sections`
    ("summary,hours"), or of all."""
    require_access()
    picked = read_sections(sections, rules.SECTIONS)
    report = build(
        read_filters(
            from_date,
            to_date,
            status,
            project,
            customer,
            member,
            manager,
            department,
            project_type,
        ),
        downloads=True,
    )
    frappe.response.filename = f"{file_name(report)}.xlsx"
    frappe.response.filecontent = workbook(excel_sheets(report, picked))
    frappe.response.type = "binary"


def workbook(sheets: list[tuple[str, list[list]]]) -> bytes:
    """An .xlsx with one sheet per (name, rows), the first row bold. (Frappe's make_xlsx
    saves a write-only workbook after one sheet, so it can't hold several.)"""
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets:
        sheet = wb.create_sheet(name[:31])
        for row in rows:
            sheet.append(row)
        for cell in sheet[1] if rows else ():
            cell.font = Font(bold=True)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


# --------------------------------------------------------------------- filters --


def read_filters(
    from_date,
    to_date,
    status=None,
    project=None,
    customer=None,
    member=None,
    manager=None,
    department=None,
    project_type=None,
) -> dict:
    """The range (this month by default) and the narrowing filters, checked."""
    today = getdate(nowdate())
    first = getdate(from_date) if from_date else get_first_day(today)
    last = getdate(to_date) if to_date else get_last_day(today)
    if last < first:
        frappe.throw(_("The range ends before it starts."), frappe.ValidationError)
    if date_diff(last, first) >= MAX_RANGE_DAYS:
        frappe.throw(_("Pick a range of a year at most."), frappe.ValidationError)
    if status and status not in rules.STATES:
        frappe.throw(_("Unknown project status."), frappe.ValidationError)
    return {
        "first": first,
        "last": last,
        "status": status or None,
        "project": project or None,
        "customer": customer or None,
        "member": member or None,
        "manager": manager or None,
        "department": department or None,
        "project_type": project_type or None,
    }


def narrowed(filters: dict) -> bool:
    return any(value for key, value in filters.items() if key not in ("first", "last"))


# ----------------------------------------------------------------------- build --


def build(filters: dict, downloads: bool = False) -> dict:
    """The report. `downloads` adds each person's hours on each day of the range and the
    time entries, which the page asks for only when they are opened."""
    user = frappe.session.user
    scope = own_projects(user)
    today = getdate(nowdate())
    everything, left_out = load_projects(scope)
    # tasks and hours as they stood at the range's end (today while it runs); the
    # project's status and payments are today's
    upto = counted_to(filters["last"])
    tasks = load_project_tasks([p.name for p in everything], filters["last"])
    logged = project_hours([p.name for p in everything], upto) if everything else {}
    for p in everything:
        p.stats = task_stats(tasks.get(p.name, []))
        p.state = state_of(p, logged.get(p.name, 0), today)
    all_staff = staff_rows(visible_employees(features=ticked_features(user)), None)
    in_department = (
        {u for u, r in all_staff.items() if r["department"] == filters["department"]}
        if filters["department"]
        else None
    )
    projects = [p for p in everything if keeps(p, filters, in_department)]
    names = [p.name for p in projects]

    # the team's work in the range, on the kept projects only once narrowed
    only = set(names) if narrowed(filters) or scope is not None else None
    period = ProjectPeriod(filters["first"], filters["last"], only, left_out)
    people = team_rows(period, all_staff, filters, in_department)
    if only is not None and not filters["member"]:
        people = [r for r in people if r["assigned"] or r["hours"]]

    projects = [p for p in projects if ran_in(p, filters, period, today)]
    names = [p.name for p in projects]
    erp = erp_payments(names)
    limits = rules.attention_limits()
    rows = project_rows(projects, logged, period, erp, today, limits)
    payments = rules.payment_summary(rows)
    amc = rules.amc_summary(rows)
    leads = {p.project_lead for p in everything if p.project_lead}
    report = {
        "from_date": str(filters["first"]),
        "to_date": str(filters["last"]),
        "today": str(today),
        "filters": {k: v for k, v in filters.items() if k not in ("first", "last")},
        "options": filter_options(everything, all_staff, picked=filters),
        "currency": (erp or {}).get("currency"),
        "erp": {**erp_status(erp), "expenses": _(EXPENSES_UNAVAILABLE)},
        "summary": {
            **rules.summary(rows),
            "overdue_payments": payments["overdue_projects"],
            "under_amc": sum(bool(r["amc_status"]) for r in rows),
            "active_amc": sum(
                g["count"]
                for g in amc
                if g["key"] in ("active", "in_90", "in_60", "in_30")
            ),
            "amc_expired": sum(r["amc_status"] == AMC_EXPIRED for r in rows),
            "amc_revenue": amc_revenue(rows),
        },
        "projects": rows,
        "by_type": rules.rollup(rows, "project_type", "project_type"),
        "by_lead": rules.rollup(rows, "manager", "manager_name"),
        "completion": rules.completion_steps(rows),
        "delayed_growth": rules.delayed_growth(rows, today),
        "payments": payments,
        "amc": amc,
        "open_tasks": open_tasks(projects, filters, upto),
        "people": people,
        "tasks": period.task_list(lambda t: True, with_overdue=True),
        "timesheets": timesheet_grid(rows, people, period),
        "days": day_list(period),
        "daily_hours": {
            p["user"]: period.by_day.get(p["user"], {}) for p in people if p["hours"]
        },
        "leave_days": leave_days(people, period),
        "workload": workload_analysis(people, leads),
        "decisions": rules.decisions(rows, people, erp_status(erp)["available"]),
        "thresholds": {
            "attention_overdue_tasks": limits["overdue_tasks"],
            "attention_over_estimate_pct": limits["over_estimate_pct"],
            "frequent_overdue": rules.FREQUENT_OVERDUE,
        },
    }
    if filters["member"]:
        report["member_projects"] = member_projects(
            filters["member"], projects, period, upto
        )
    if downloads:
        report["entries"] = time_entries(filters, only, left_out, people)
    return report


def team_rows(period, staff: dict, filters: dict, in_department) -> list[dict]:
    """Everyone the report counts: the team, and whoever else logged time in the range (an
    account closed since, say), so the team's hours add up to the projects' hours."""
    listed = dict(staff)
    if in_department is None:
        others = [
            user
            for user, hours in period.hours.items()
            if user not in staff and hours["hours"]
        ]
        names = shown_names(others)
        for user in others:
            listed[user] = {
                "user": user,
                "name": names.get(user, user),
                "image": None,
                "employee": None,
                "department": None,
                "designation": None,
                "team": None,
            }
    kept = {
        user: person
        for user, person in listed.items()
        if (not filters["member"] or user == filters["member"])
        and (in_department is None or user in in_department)
    }
    people = sorted(period.person_rows(kept, None), key=department_order)
    period.add_estimates(people)
    for person in people:
        person["name"] = shown_name(person["name"])
    return people


def day_list(period) -> list[dict]:
    """The range's days, up to today while it runs, and which of them are days off."""
    count = date_diff(period.until, period.first) + 1
    days = [add_days(period.first, i) for i in range(count)]
    return [{"date": str(day), "off": day not in period.days} for day in days]


def leave_days(people: list[dict], period) -> dict[str, list[str]]:
    """{person: the working days of the range they were on approved leave, a full day}."""
    out = {}
    for person in people:
        days = [
            str(day)
            for leave in period.leaves.get(person["user"], [])
            for day, part in leave["fractions"].items()
            if part == 1
        ]
        if days:
            out[person["user"]] = days
    return out


def timesheet_grid(rows: list[dict], people: list[dict], period) -> dict:
    """Hours in the range by project and person. Time logged on no project has a row of
    its own, so the grid adds up to the team's hours."""
    names = {r["project"]: r["project_name"] for r in rows}
    shown = [p["user"] for p in people if p["hours"]]
    grid = defaultdict(dict)
    for user in shown:
        for project, hours in period.hours[user]["by_project"].items():
            if hours:
                grid[project or ""][user] = round(hours, 2)
    lines = [
        {
            "project": project or None,
            "project_name": names.get(project) or project or None,
            "hours": hours,
            "total": round(sum(hours.values()), 2),
        }
        for project, hours in grid.items()
    ]
    return {
        "people": shown,
        "rows": sorted(lines, key=lambda r: (r["project"] is None, -r["total"])),
        "total": round(sum(line["total"] for line in lines), 2),
    }


def time_entries(
    filters: dict,
    only: set[str] | None,
    left_out: set[str],
    people: list[dict] | None = None,
    no_project: bool = False,
) -> list[dict]:
    """The time logged in the range, the latest first: day, person, project, task, what
    was done and the hours; of `people` when given, `no_project` only those on none."""
    if only == set():
        return []
    Log = frappe.qb.DocType("Timesheet Detail")
    Sheet = frappe.qb.DocType("Timesheet")
    Project = frappe.qb.DocType("Project")
    Task = frappe.qb.DocType("Task")
    query = (
        frappe.qb.from_(Log)
        .join(Sheet)
        .on(Sheet.name == Log.parent)
        .left_join(Project)
        .on(Project.name == Log.project)
        .left_join(Task)
        .on(Task.name == Log.task)
        .select(
            Log.name,
            Date(Log.from_time).as_("day"),
            Sheet.owner.as_("user"),
            Log.project,
            Project.project_name,
            Task.subject.as_("task"),
            Log.description.as_("note"),
            Log.hours,
        )
        .where(
            (Log.parenttype == "Timesheet")
            & (Sheet.docstatus < 2)
            & (Log.hours > 0)
            & Log.from_time.between(
                f"{filters['first']} 00:00:00", f"{filters['last']} 23:59:59"
            )
        )
        .orderby(Log.from_time, order=Order.desc)
        .limit(ENTRY_LIMIT)
    )
    if only is not None:
        query = query.where(Log.project.isin(list(only)))
    if left_out:
        query = query.where(Log.project.isnull() | Log.project.notin(list(left_out)))
    if people is not None:
        query = query.where(Sheet.owner.isin([p["user"] for p in people] or [""]))
    if no_project:
        query = query.where(Log.project.isnull() | (Log.project == ""))
    entries = query.run(as_dict=True)
    names = shown_names({e.user for e in entries})
    for e in entries:
        e.day = str(e.day)
        e.name_of_person = names.get(e.user, e.user)
        e.hours = round(flt(e.hours), 2)
        # written in a rich text box; the report shows it as one plain line
        e.note = " ".join(strip_html(e.note or "").split())
    return entries


def open_tasks(projects: list, filters: dict, upto) -> list[dict]:
    """Every task still to do on the projects, the longest overdue first and those without
    a due date last; a person's own when the report is theirs."""
    picked = [
        (p, t)
        for p in projects
        for t in p.stats["tasks"]
        if not t["done"] and (not filters["member"] or filters["member"] in t["users"])
    ]
    names = shown_names({u for _p, t in picked for u in t["users"]})
    logged = defaultdict(float)
    for (task, _user), hours in task_hours(
        [t["name"] for _p, t in picked], upto
    ).items():
        logged[task] += hours
    cutoff = period_cutoff(filters["last"])
    rows = []
    for p, t in picked:
        left = date_diff(t["due"], cutoff) if t["due"] else None
        rows.append(
            {
                "name": t["name"],
                "subject": t["subject"],
                "project": p.name,
                "project_name": p.project_name or p.name,
                "users": t["users"],
                "people": [names.get(u, u) for u in t["users"]],
                "due": t["due"],
                "days_left": left,
                "group": rules.due_group(left),
                "status": t["status"],
                "priority": t["priority"],
                "estimated_hours": round(t["estimated"], 2) or None,
                "actual_hours": round(logged.get(t["name"], 0), 2),
            }
        )
    return sorted(
        rows, key=lambda t: (t["due"] is None, t["due"] or "", t["subject"] or "")
    )


def member_projects(user: str, projects: list, period, upto) -> list[dict]:
    """One person's work in the range, project by project."""
    by_name = {p.name: p for p in projects}
    mine = defaultdict(list)
    for t in period.tasks:
        if user in t["users"]:
            mine[t["project"]].append(t)
    tasks = [t["name"] for group in mine.values() for t in group]
    estimates = task_estimates(tasks)
    hours = (period.hours.get(user) or {"by_project": {}})["by_project"]
    rows = []
    for name in {*mine, *(p for p, h in hours.items() if h)}:
        group, p = mine.get(name, []), by_name.get(name)
        done = sum(t["done"] for t in group)
        rows.append(
            {
                "project": name or None,
                "project_name": (p.project_name if p else None) or name or None,
                "start": str(p.expected_start_date)
                if p and p.expected_start_date
                else None,
                "end": str(p.expected_end_date) if p and p.expected_end_date else None,
                "tasks": len(group),
                "completed": done,
                "pending": len(group) - done,
                "overdue": sum(t["overdue"] for t in group),
                "estimated_hours": round(
                    sum(estimates.get(t["name"], 0) for t in group), 2
                ),
                "hours": round(hours.get(name, 0), 2),
                "completion_pct": rules.done_pct(done, len(group)),
            }
        )
    return sorted(
        rows, key=lambda r: (-r["tasks"], -r["hours"], r["project_name"] or "")
    )


def shown_names(users) -> dict[str, str]:
    """{person: their name}, for the report: an account without a name shows the first
    part of its address, never the whole email."""
    return {user: shown_name(name) for user, name in people_names(users).items()}


def shown_name(name: str) -> str:
    return _("{0} (no name set)").format(name.split("@")[0]) if "@" in name else name


def department_order(person: dict) -> tuple:
    """Team members department by department (those without one last), then by name."""
    department = person["department"] or ""
    return (not department, department.casefold(), person["name"].casefold())


def load_projects(scope: set[str] | None) -> tuple[list, set[str]]:
    """The hub's projects (those in `scope` when it is set), with their members, and the
    names of the test projects left out of the report."""
    Project = frappe.qb.DocType("Project")
    query = frappe.qb.from_(Project).select(
        Project.name,
        Project.project_name,
        Project.customer,
        Project.status,
        Project.priority,
        Project.project_lead,
        Project.project_type,
        Project.expected_start_date,
        Project.expected_end_date,
        Project.amc_status,
        Project.ongoing,
        Project.exclude_from_reports,
        *(Project[field] for field in DELIVERY_DATES),
    )
    if scope is not None:
        if not scope:
            return [], set()
        query = query.where(Project.name.isin(list(scope)))
    found = query.orderby(Project.project_name).run(as_dict=True)
    left_out = {p.name for p in found if p.exclude_from_reports}
    projects = [p for p in found if p.name not in left_out]
    members = defaultdict(list)
    if projects:
        for row in frappe.get_all(
            "Project User",
            filters={
                "parenttype": "Project",
                "parent": ("in", [p.name for p in projects]),
            },
            fields=["parent", "user", "custom_role"],
            order_by="idx asc",
        ):
            members[row.parent].append(row)
    for p in projects:
        p.members = [row.user for row in members.get(p.name, [])]
        p.roles = {row.user: row.custom_role for row in members.get(p.name, [])}
    return projects, left_out


def load_project_tasks(names: list[str], last) -> dict[str, list[dict]]:
    """{project: its tasks}, every one but cancelled and template ones, whenever due, as
    they stood at the end of `last` (now while the range runs): done when completed by
    then, overdue when due before then and not done. One made after `last` wasn't there
    yet, unless its dates say it was (done or due by then, entered late)."""
    if not names:
        return {}
    Task = frappe.qb.DocType("Task")
    rows = (
        frappe.qb.from_(Task)
        .select(
            Task.name,
            Task.subject,
            Task.project,
            Task.status,
            Task.priority,
            Task["_assign"],
            Task.exp_end_date,
            Task.completed_on,
            Task.custom_estimated_hours,
            Task.creation,
        )
        .where(Task.project.isin(names) & Task.status.notin(["Cancelled", "Template"]))
        .run(as_dict=True)
    )
    cutoff = period_cutoff(last)
    out = defaultdict(list)
    for r in rows:
        done = done_by(r.status, r.completed_on, last)
        due = getdate(r.exp_end_date) if r.exp_end_date else None
        if getdate(r.creation) > last and not done and not (due and due <= last):
            continue
        out[r.project].append(
            {
                "name": r.name,
                "subject": r.subject,
                "priority": r.priority,
                # completed after the range: it was still open then
                "status": "Open" if r.status == "Completed" and not done else r.status,
                "users": assignees(r._assign),
                "due": str(due) if due else None,
                "estimated": flt(r.custom_estimated_hours),
                "completed_on": str(r.completed_on)
                if done and r.completed_on
                else None,
                "done": done,
                "days_overdue": date_diff(cutoff, due)
                if not done and due and due < cutoff
                else 0,
            }
        )
    return out


def task_stats(tasks: list[dict]) -> dict:
    done = sum(t["done"] for t in tasks)
    overdue = [t for t in tasks if t["days_overdue"]]
    return {
        "total": len(tasks),
        "completed": done,
        "pending": len(tasks) - done,
        "overdue": len(overdue),
        "completion_pct": rules.done_pct(done, len(tasks)),
        "estimated": sum(t["estimated"] for t in tasks),
        "assignees": {u for t in tasks for u in t["users"]},
        "overdue_tasks": sorted(overdue, key=lambda t: -t["days_overdue"]),
        "tasks": tasks,
    }


def state_of(p, hours_logged: float, today) -> str:
    """Completed, on hold and cancelled as the project says; an open one is delayed past
    its expected end date, pending before any task is done or any hour logged, else
    active."""
    if p.status == "Cancelled":
        return "cancelled"
    if p.status == "Completed":
        return "completed"
    if p.status == "On hold":
        return "on_hold"
    if p.expected_end_date and getdate(p.expected_end_date) < today:
        return "delayed"
    if not p.stats["completed"] and not hours_logged:
        return "pending"
    return "active"


def keeps(p, filters: dict, in_department: set[str] | None = None) -> bool:
    """Whether the project passes the filters; with a department, someone of it
    (`in_department`) is on the project's team."""
    if filters["project"] and p.name != filters["project"]:
        return False
    if filters["customer"] and p.customer != filters["customer"]:
        return False
    if filters["manager"] and p.project_lead != filters["manager"]:
        return False
    if filters["project_type"] and p.project_type != filters["project_type"]:
        return False
    if filters["status"] and p.state != filters["status"]:
        return False
    member = filters["member"]
    if member and member not in p.members and member not in p.stats["assignees"]:
        return False
    if in_department is not None and not in_department & (
        set(p.members) | p.stats["assignees"]
    ):
        return False
    return True


def ran_in(p, filters: dict, period, today) -> bool:
    """Whether the project belongs to the range: its dates overlap it (an open project
    runs until today, however late), or the team worked on it then (a task due or done
    in it, or hours logged in it). A project with no dates spans all time."""
    first, last = filters["first"], filters["last"]
    start = getdate(p.expected_start_date) if p.expected_start_date else None
    end = getdate(p.expected_end_date) if p.expected_end_date else None
    if end and p.status not in ("Completed", "Cancelled"):
        end = max(end, today)
    if (not start or start <= last) and (not end or end >= first):
        return True
    if any(t["project"] == p.name for t in period.tasks):
        return True
    if any(
        t["completed_on"] and getdate(t["completed_on"]) >= first
        for t in p.stats["tasks"]
    ):
        return True
    return any(h["by_project"].get(p.name) for h in period.hours.values())


def filter_options(projects: list, staff: dict, picked: dict) -> dict:
    """What the page's filters offer: the projects the person may see, their clients,
    managers and members who still work here (and the ones already `picked`), and the
    departments of the people on them."""
    users = {p.project_lead for p in projects if p.project_lead}
    users |= {u for p in projects for u in p.members}
    users |= {u for p in projects for u in p.stats["assignees"]}
    names = shown_names(users)
    managers = sorted({p.project_lead for p in projects if p.project_lead})

    def choices(people, field):
        rows = [{"value": u, "label": names.get(u, u)} for u in people]
        return only_active(rows, keep=(picked[field],), key="value")

    return {
        "projects": [
            {"value": p.name, "label": p.project_name or p.name} for p in projects
        ],
        "customers": sorted({p.customer for p in projects if p.customer}),
        "types": sorted({p.project_type for p in projects if p.project_type}),
        "managers": choices(managers, "manager"),
        "members": sorted(
            choices(users, "member"), key=lambda o: o["label"].casefold()
        ),
        "departments": sorted(
            {staff[u]["department"] for u in users if u in staff} - {None, ""},
            key=str.casefold,
        ),
    }


# ------------------------------------------------------------------- the team --


class ProjectPeriod(HrMonth):
    """The HR report's month of tasks, time and leave for any range, kept to `only` the
    given projects when the report is narrowed and without the `left_out` (test) ones; a
    person's overtime stays theirs: it is a property of their day, not of a project.

    Hours are counted as entered in the time logs, so a project's, a person's and a day's
    figures add up to the same total. (The HR report caps a day at the work day.)"""

    def __init__(self, first, last, only: set[str] | None, left_out: set[str]):
        self.only = only
        self.left_out = left_out
        # {person: {day: hours}}
        self.by_day: dict[str, dict[str, float]] = {}
        super().__init__(first, last)

    def counts(self, project: str | None) -> bool:
        return project not in self.left_out and (
            self.only is None or project in self.only
        )

    def load_tasks(self) -> list[dict]:
        return [t for t in super().load_tasks() if self.counts(t["project"])]

    def load_hours(self) -> dict:
        Log = frappe.qb.DocType("Timesheet Detail")
        Sheet = frappe.qb.DocType("Timesheet")
        on_sheet = IfNull(Sheet.overtime_sheet, "") != ""
        rows = (
            frappe.qb.from_(Log)
            .join(Sheet)
            .on(Sheet.name == Log.parent)
            .select(
                Sheet.owner.as_("user"),
                Log.project,
                Date(Log.from_time).as_("day"),
                on_sheet.as_("overtime"),
                Log.custom_billable.as_("billable"),
                Sum(Log.hours).as_("hours"),
            )
            .where(
                (Log.parenttype == "Timesheet")
                & (Sheet.docstatus < 2)
                & Log.from_time.between(
                    f"{self.first} 00:00:00", f"{self.last} 23:59:59"
                )
            )
            .groupby(
                Sheet.owner,
                Log.project,
                Date(Log.from_time),
                Log.custom_billable,
                on_sheet,
            )
            .run(as_dict=True)
        )
        out = defaultdict(
            lambda: {
                "hours": 0.0,
                "billable": 0.0,
                "by_project": defaultdict(float),
                "logged_days": 0,
                "overtime": 0.0,
            }
        )
        whole_days = defaultdict(float)
        kept_days = defaultdict(lambda: defaultdict(float))
        for r in rows:
            hours, day = flt(r.hours), getdate(r.day)
            # an approved overtime sheet is overtime whole (docs/overtime.md)
            whole_days[(r.user, day)] += 0 if r.overtime else hours
            if not self.counts(r.project):
                continue
            entry = out[r.user]
            entry["overtime"] += hours if r.overtime else 0
            entry["hours"] += hours
            entry["by_project"][r.project] += hours
            entry["billable"] += hours if r.billable else 0
            kept_days[r.user][str(day)] += hours
        for (user, day), hours in whole_days.items():
            if user in out:
                out[user]["logged_days"] += 1
                out[user]["overtime"] += max(0.0, hours - day_limit(day))
        self.by_day = {
            user: {day: round(hours, 2) for day, hours in days.items() if hours}
            for user, days in kept_days.items()
        }
        return out

    @staticmethod
    def workload(rows: list[dict]):
        """A person's load is their open tasks against the team's average, or more hours
        logged than they had: finishing many tasks doesn't make anyone overloaded."""
        waiting = [r["assigned"] - r["completed"] for r in rows]
        busy = [count for count in waiting if count]
        mean = sum(busy) / len(busy) if busy else 0
        for r, count in zip(rows, waiting):
            if not r["assigned"] and not r["hours"]:
                r["workload"] = "none"
            elif (r["utilization_pct"] or 0) > 100 or (
                count and count >= mean * OVERLOADED and count > 1
            ):
                r["workload"] = "high"
            elif count <= mean * LIGHT:
                r["workload"] = "light"
            else:
                r["workload"] = "balanced"

    def add_estimates(self, people: list[dict]):
        """Each person's estimated hours on their tasks of the range against the hours
        they logged on those tasks (whenever), and their pending tasks."""
        names = [t["name"] for t in self.tasks]
        estimates = task_estimates(names)
        logged = task_hours(names, counted_to(self.last))
        for person in people:
            mine = [t["name"] for t in self.tasks if person["user"] in t["users"]]
            estimated = sum(estimates.get(name, 0) for name in mine)
            actual = sum(logged.get((name, person["user"]), 0) for name in mine)
            person["pending"] = person["assigned"] - person["completed"]
            person["estimated_hours"] = round(estimated, 2) if estimated else None
            person["task_hours"] = round(actual, 2)
            person["hours"] = round(flt(self.hours[person["user"]]["hours"]), 2)
            person["overtime"] = round(flt(person["overtime"]), 2)
            person["completion_pct"] = rules.done_pct(
                person["completed"], person["assigned"]
            )


def task_estimates(names: list[str]) -> dict[str, float]:
    if not names:
        return {}
    Task = frappe.qb.DocType("Task")
    return {
        r[0]: flt(r[1])
        for r in frappe.qb.from_(Task)
        .select(Task.name, Task.custom_estimated_hours)
        .where(Task.name.isin(names))
        .run()
    }


def task_hours(names: list[str], upto=None) -> dict[tuple[str, str], float]:
    """{(task, person): hours they logged on it}, by the end of `upto` when given."""
    if not names:
        return {}
    Log = frappe.qb.DocType("Timesheet Detail")
    Sheet = frappe.qb.DocType("Timesheet")
    return {
        (r[0], r[1]): flt(r[2])
        for r in frappe.qb.from_(Log)
        .join(Sheet)
        .on(Sheet.name == Log.parent)
        .select(Log.task, Sheet.owner, Sum(Log.hours))
        .where(
            (Log.parenttype == "Timesheet")
            & (Sheet.docstatus < 2)
            & Log.task.isin(names)
            & logged_by(Log, upto)
        )
        .groupby(Log.task, Sheet.owner)
        .run()
    }


def contributions(names: list[str], upto=None) -> dict[str, dict[str, float]]:
    """{project: {person: hours they logged on it}}, by the end of `upto` when given."""
    if not names:
        return {}
    Log = frappe.qb.DocType("Timesheet Detail")
    Sheet = frappe.qb.DocType("Timesheet")
    out = defaultdict(dict)
    for project, user, hours in (
        frappe.qb.from_(Log)
        .join(Sheet)
        .on(Sheet.name == Log.parent)
        .select(Log.project, Sheet.owner, Sum(Log.hours))
        .where(
            (Log.parenttype == "Timesheet")
            & (Sheet.docstatus < 2)
            & Log.project.isin(names)
            & logged_by(Log, upto)
        )
        .groupby(Log.project, Sheet.owner)
        .run()
    ):
        out[project][user] = flt(hours)
    return out


def workload_analysis(people: list[dict], leads: set[str]) -> dict:
    """Who logs the most and least, who has the most projects, who is overloaded, who has
    room (never someone who leads projects, `leads`), and who keeps running late (lists of
    users)."""
    worked = sorted(
        (r for r in people if r["hours"]), key=lambda r: (-r["hours"], r["name"])
    )
    with_projects = sorted(
        (r for r in people if r["projects"]), key=lambda r: (-r["projects"], r["name"])
    )
    overloaded = [r for r in people if r["workload"] == "high"]
    capacity = [
        r
        for r in people
        if r["workload"] == "light" and r["user"] not in {*leads, "Administrator"}
    ]
    late = sorted(
        (r for r in people if r["overdue"] >= rules.FREQUENT_OVERDUE),
        key=lambda r: (-r["overdue"], r["name"]),
    )
    users = lambda rows: [r["user"] for r in rows]  # noqa: E731
    return {
        "most_hours": users(worked[:TOP]),
        "least_hours": users(worked[::-1][:TOP]) if len(worked) > TOP else [],
        "most_projects": users(with_projects[:TOP]),
        "overloaded": users(
            sorted(overloaded, key=lambda r: (-r["pending"], r["name"]))
        ),
        "capacity": users(sorted(capacity, key=lambda r: (r["pending"], r["name"]))),
        "frequent_overdue": users(late),
    }


# ------------------------------------------------------------------ the projects --


def project_rows(
    projects: list, logged: dict, period, erp, today, limits: dict
) -> list[dict]:
    """Sections 2 and 3: each project's people, dates, progress, hours and payments."""
    names = [p.name for p in projects]
    given = contributions(names, counted_to(period.last))
    in_range = defaultdict(lambda: defaultdict(float))
    for user, hours in period.hours.items():
        for project, h in hours["by_project"].items():
            in_range[project][user] += h
    users = {p.project_lead for p in projects if p.project_lead}
    for p in projects:
        users |= set(p.members) | p.stats["assignees"] | set(given.get(p.name, {}))
        users |= set(in_range[p.name])
    names_of = shown_names(users)
    signed = rules.signoff_dates(names)
    amc = amc_contracts(names)
    amc_currency = frappe.db.get_default("currency")
    payments = (
        ((erp or {}).get("projects") or {}) if not (erp or {}).get("error") else {}
    )
    rows = []
    for p in projects:
        stats = p.stats
        estimated = round(stats["estimated"], 2)
        actual = round(logged.get(p.name, 0), 2)
        team = set(p.members) | stats["assignees"]
        money = payments.get(p.name)
        row = {
            "project": p.name,
            "project_name": p.project_name or p.name,
            "customer": p.customer,
            "manager": p.project_lead,
            "manager_name": names_of.get(p.project_lead) if p.project_lead else None,
            "members": sorted(names_of.get(u, u) for u in team),
            "status": p.status,
            "state": p.state,
            "priority": p.priority,
            "project_type": p.project_type,
            "start": str(p.expected_start_date) if p.expected_start_date else None,
            "end": str(p.expected_end_date) if p.expected_end_date else None,
            "ongoing": bool(p.ongoing),
            "days_left": rules.days_left(p, today),
            "days_late": date_diff(today, p.expected_end_date)
            if p.state == "delayed"
            else 0,
            "tasks": {
                k: stats[k] for k in ("total", "completed", "pending", "overdue")
            },
            "completion_pct": stats["completion_pct"],
            "estimated_hours": estimated,
            "actual_hours": actual,
            "over_estimate_pct": pct(actual - estimated, estimated)
            if estimated and actual > estimated
            else None,
            "range_hours": round(sum(in_range[p.name].values()), 2),
            "contributions": contributions_of(
                p, given.get(p.name, {}), in_range[p.name], names_of
            ),
            "overdue_tasks": [
                {
                    **t,
                    "project": p.project_name or p.name,
                    "people": [names_of.get(u, u) for u in t["users"]],
                    "late_by": 0,
                }
                for t in stats["overdue_tasks"][:TASK_LIST_LIMIT]
            ],
            **payment_figures(money, erp),
            "amc_status": p.amc_status or None,
            "amc": amc_figures(amc.get(p.name), today, amc_currency),
            "delivery": rules.delivery_figures(p, signed.get(p.name), today),
        }
        row["timeline"] = rules.timeline(row, today)
        row["amc_group"] = rules.amc_group(row)
        row["attention"] = attention_reasons(row, erp, limits)
        rows.append(row)
    return rows


def contributions_of(p, given: dict, in_range: dict, names: dict) -> list[dict]:
    """Everyone on the project (its members, whoever has a task or logged time on it),
    with their tasks and hours there, the most hours first."""
    rows = []
    for user in {*p.members, *p.stats["assignees"], *given, *in_range}:
        tasks = [t for t in p.stats["tasks"] if user in t["users"]]
        done = sum(t["done"] for t in tasks)
        rows.append(
            {
                "user": user,
                "name": names.get(user, user),
                "role": p.roles.get(user) or None,
                "tasks": len(tasks),
                "completed": done,
                "pending": len(tasks) - done,
                "overdue": sum(bool(t["days_overdue"]) for t in tasks),
                "estimated_hours": round(sum(t["estimated"] for t in tasks), 2),
                "hours": round(given.get(user, 0), 2),
                "range_hours": round(in_range.get(user, 0), 2),
            }
        )
    return sorted(rows, key=lambda c: (-c["hours"], -c["tasks"], c["name"]))


def amc_contracts(names: list[str]) -> dict[str, list]:
    """{project: its AMC contracts, cancelled ones left out, the one that ends last at the
    end}: the contracts its AMC status (helpdesk/amc.py) stands on."""
    if not names:
        return {}
    Contract = frappe.qb.DocType("HD Support Contract")
    contracts = (
        frappe.qb.from_(Contract)
        .select(
            Contract.name,
            Contract.project,
            Contract.contract_name,
            Contract.status,
            Contract.start_date,
            Contract.end_date,
            Contract.contract_value,
            Contract.currency,
        )
        .where(
            Contract.project.isin(names)
            & (Contract.contract_type == AMC)
            & (Contract.status != CANCELLED)
        )
        .orderby(Contract.end_date)
        .run(as_dict=True)
    )
    by_project = defaultdict(list)
    for contract in contracts:
        by_project[contract.project].append(contract)
    return by_project


def amc_figures(contracts: list | None, today, currency: str | None) -> dict | None:
    """A project's AMC in brief, from its contract that ends last: days_left is below 0
    once it has ended, `running` while it is Active and today is in its dates. `revenue`
    is the value of all its AMC contracts, renewals included."""
    if not contracts:
        return None
    last = contracts[-1]
    start = getdate(last.start_date) if last.start_date else None
    end = getdate(last.end_date) if last.end_date else None
    return {
        "contract": last.name,
        "contract_name": last.contract_name or last.name,
        "start": str(start) if start else None,
        "end": str(end) if end else None,
        "days_left": date_diff(end, today) if end else None,
        "running": last.status == ACTIVE
        and (not start or start <= today)
        and (not end or end >= today),
        "value": flt(last.contract_value) or None,
        "revenue": round(sum(flt(c.contract_value) for c in contracts), 2),
        "currency": last.currency or currency,
        "contracts": len(contracts),
    }


def payment_figures(money: dict | None, erp) -> dict:
    """Section 3's figures for one project; all None when the ERP site didn't answer."""
    known = bool(erp) and not erp.get("error")
    if not known:
        return {
            "amount": None,
            "billing_type": None,
            "invoiced": None,
            "received": None,
            "outstanding": None,
            "overdue_amount": None,
            "to_invoice": None,
            "pending_amount": None,
            "next_due": None,
            "payment_status": None,
            "terms": [],
            "invoices": [],
        }
    money = money or {}
    amount = money.get("amount")
    invoiced = flt(money.get("invoiced"))
    received = flt(money.get("received"))
    outstanding = flt(money.get("outstanding"))
    overdue = flt(money.get("overdue"))
    invoices = money.get("invoices") or []
    # a fixed price still to invoice; a monthly one is invoiced month by month
    to_invoice = (
        round(max(flt(amount) - invoiced, 0), 2)
        if amount and money.get("billing_type") != "Monthly"
        else None
    )
    # still to collect against the quotation: invoiced and unpaid, and not invoiced yet;
    # unknown for a monthly project not invoiced yet
    pending = (
        round(outstanding + (to_invoice or 0), 2)
        if invoices or to_invoice is not None
        else None
    )
    terms = rules.split_terms(
        money.get("terms") or [], received, overdue, outstanding - overdue
    )

    # nothing invoiced yet: the money read "—", not 0, so it isn't taken for a figure
    def billed(value):
        return round(value, 2) if invoices else None

    return {
        "amount": amount,
        "billing_type": money.get("billing_type"),
        "invoiced": billed(invoiced),
        "received": billed(received),
        "outstanding": billed(outstanding),
        "overdue_amount": billed(overdue),
        "to_invoice": to_invoice,
        "pending_amount": pending,
        "next_due": money.get("next_due"),
        "payment_status": rules.payment_status(amount, received, pending, terms),
        "terms": terms,
        "invoices": invoices,
    }


def attention_reasons(row: dict, erp, limits: dict) -> list[str]:
    """Why a project needs attention now; empty when it doesn't. The work and money
    only count while it is open; an expired AMC on any project but a cancelled one,
    since a project's AMC mostly runs after it is completed."""
    reasons = []
    if row["state"] in rules.OPEN_STATES:
        reasons += open_project_risks(row, erp, limits)
    if row["amc_status"] == AMC_EXPIRED and row["state"] != "cancelled":
        reasons.append(
            _("AMC expired on {0}").format(formatdate(row["amc"]["end"]))
            if row["amc"] and row["amc"]["end"]
            else _("AMC expired")
        )
    return reasons


def open_project_risks(row: dict, erp, limits: dict) -> list[str]:
    currency = (erp or {}).get("currency")
    reasons = []
    if row["days_late"]:
        reasons.append(_("{0} days past its end date").format(row["days_late"]))
    if row["overdue_amount"]:
        reasons.append(_("{0} overdue").format(money(row["overdue_amount"], currency)))
    if row["tasks"]["overdue"] >= limits["overdue_tasks"]:
        reasons.append(_("{0} overdue tasks").format(row["tasks"]["overdue"]))
    if (row["over_estimate_pct"] or 0) >= limits["over_estimate_pct"]:
        reasons.append(
            _("{0}% over its estimated hours").format(row["over_estimate_pct"])
        )
    return reasons


def amc_revenue(rows: list[dict]) -> list[dict]:
    """The value of the projects' AMC contracts, a total per currency, the largest first."""
    totals = defaultdict(float)
    for r in rows:
        if r["amc"] and r["amc"]["revenue"]:
            totals[r["amc"]["currency"]] += r["amc"]["revenue"]
    return [
        {"currency": currency, "amount": round(amount, 2)}
        for currency, amount in sorted(totals.items(), key=lambda t: -t[1])
    ]


def erp_payments(names: list[str]) -> dict | None:
    """TBO Smart's get_project_finance as the signed-in person; {"error": why} when the
    ERP site can't be asked or refuses, None before it has the method."""
    if not leads_on():
        return {"error": _("No ERP site is connected (Settings → CRM).")}
    if not names:
        return {"projects": {}}
    try:
        return call_if_deployed(
            "get_project_finance",
            api=ERP_API,
            permission_message=_(
                "The ERP site didn't allow this: it needs a finance role, Projects "
                "Manager or System Manager there."
            ),
            hub_projects=frappe.as_json(names),
        )
    except LeadsError as e:
        frappe.clear_last_message()
        return {"error": str(e)}


# --------------------------------------------------------------- PDF and Excel --


def money(amount, currency) -> str:
    if amount is None:
        return "—"
    return (
        fmt_money(flt(amount), currency=currency) if currency else f"{flt(amount):,.2f}"
    )


def range_label(report: dict) -> str:
    first, last = report["from_date"], report["to_date"]
    if first == last:
        return formatdate(first)
    return _("{0} to {1}").format(formatdate(first), formatdate(last))


def state_labels() -> dict:
    return {
        "active": _("Active"),
        "pending": _("Not started"),
        "delayed": _("Delayed"),
        "on_hold": _("On hold"),
        "completed": _("Completed"),
        "cancelled": _("Cancelled"),
    }


def payment_labels() -> dict:
    return {
        "paid": _("Fully collected"),
        "partly_paid": _("Partly collected"),
        "advance": _("Advance collected"),
        "pending": _("Not collected"),
    }


def report_title(report: dict) -> str:
    """The PDF's title: one project's or one person's report when narrowed to it."""
    f = report["filters"]
    if f["project"] and len(report["projects"]) == 1:
        return _("Project report: {0}").format(report["projects"][0]["project_name"])
    if f["member"] and report["people"]:
        return _("Employee performance: {0}").format(report["people"][0]["name"])
    return _("Project Head report")


def file_name(report: dict) -> str:
    f = report["filters"]
    scope = (
        f["project"] or (f["member"] or "").split("@")[0] or f["department"] or "all"
    )
    return frappe.scrub(
        f"project-report-{scope}-{report['from_date']}-{report['to_date']}"
    )


def filter_line(report: dict) -> str:
    f, o = report["filters"], report["options"]
    label = lambda options, value: next(  # noqa: E731
        (x["label"] for x in options if x["value"] == value), value
    )
    parts = [range_label(report)]
    if f["status"]:
        parts.append(state_labels()[f["status"]])
    if f["project"]:
        parts.append(label(o["projects"], f["project"]))
    if f["customer"]:
        parts.append(f["customer"])
    if f["manager"]:
        parts.append(_("led by {0}").format(label(o["managers"], f["manager"])))
    if f["member"]:
        parts.append(_("team member {0}").format(label(o["members"], f["member"])))
    if f["project_type"]:
        parts.append(_(f["project_type"]))
    if f["department"]:
        parts.append(_("department {0}").format(f["department"]))
    return " · ".join(parts)


def summary_cards(report: dict) -> list[dict]:
    s, labels, pay = report["summary"], state_labels(), report["payments"]
    cards = [(_("Total projects"), s["total"])]
    cards += [(labels[state], s[state]) for state in rules.STATES]
    cards += [
        (_("Over estimated hours"), s["over_estimate"]),
        (_("Overdue payments"), s["overdue_payments"]),
        (_("Fully paid projects"), pay["fully"]),
        (_("Projects with money to collect"), pay["pending_projects"]),
        (_("Total AMC projects"), s["under_amc"]),
        (_("Active AMC projects"), s["active_amc"]),
        (_("Expired AMC projects"), s["amc_expired"]),
        (_("AMC revenue"), amc_revenue_text(s["amc_revenue"])),
    ]
    return [{"label": label, "value": value} for label, value in cards]


def amc_revenue_text(revenue: list[dict]) -> str:
    return " + ".join(money(r["amount"], r["currency"]) for r in revenue) or "—"


def amc_state_text(row: dict) -> str:
    """Where a project's AMC stands, in words, for the PDF and Excel."""
    amc = row["amc"]
    if row["amc_status"] == AMC_EXPIRED:
        if amc and amc["days_left"] is not None:
            return _("Expired {0} days ago").format(max(-amc["days_left"], 0))
        return _("Expired")
    if amc and amc["running"]:
        return _("Active, {0} days left").format(amc["days_left"])
    return _("Under AMC, no contract running")


def workload_lines(report: dict) -> list[dict]:
    """Section 6 for the PDF and Excel: each finding with the people it names."""
    w = report["workload"]
    people = {p["user"]: p for p in report["people"]}

    def named(users, figure):
        return ", ".join(
            f"{people[u]['name']} ({figure(people[u])})" for u in users if u in people
        ) or _("Nobody")

    hours = lambda p: _("{0} h").format(p["hours"])  # noqa: E731
    return [
        {"label": _("Most hours logged"), "text": named(w["most_hours"], hours)},
        {"label": _("Fewest hours logged"), "text": named(w["least_hours"], hours)},
        {
            "label": _("Most projects"),
            "text": named(w["most_projects"], lambda p: p["projects"]),
        },
        {
            "label": _("Excessive workload"),
            "text": named(
                w["overloaded"], lambda p: _("{0} tasks").format(p["assigned"])
            ),
        },
        {
            "label": _("Available capacity"),
            "text": named(
                w["capacity"], lambda p: _("{0} tasks").format(p["assigned"])
            ),
        },
        {
            "label": _("Frequent overdue tasks"),
            "text": named(
                w["frequent_overdue"], lambda p: _("{0} overdue").format(p["overdue"])
            ),
        },
    ]


def excel_sheets(
    report: dict, sections: set[str] | None = None
) -> list[tuple[str, list[list]]]:
    """(sheet name, rows) of the `sections` (all without); money as numbers, so Excel can add them up."""
    states, payments = state_labels(), payment_labels()
    head = [[report_title(report)], [filter_line(report)]]
    if report["currency"]:
        head.append([_("Money in {0}").format(report["currency"])])
    summary = head + [[]] + [[c["label"], c["value"]] for c in summary_cards(report)]
    projects = [
        [
            _("Project"),
            _("Type"),
            _("Client"),
            _("Project lead"),
            _("Team"),
            _("Status"),
            _("Start"),
            _("End"),
            _("Days left"),
            _("Tasks"),
            _("Completed"),
            _("Pending"),
            _("Overdue"),
            _("Completion %"),
            _("Estimated hours"),
            _("Actual hours"),
            _("Over estimate %"),
            _("Hours in range"),
            _("Needs attention"),
        ]
    ] + [
        [
            r["project_name"],
            _(r["project_type"]) if r["project_type"] else "",
            r["customer"] or "",
            r["manager_name"] or "",
            ", ".join(r["members"]),
            states[r["state"]],
            r["start"] or "",
            _("Ongoing") if r["ongoing"] else r["end"] or "",
            r["days_left"],
            r["tasks"]["total"],
            r["tasks"]["completed"],
            r["tasks"]["pending"],
            r["tasks"]["overdue"],
            r["completion_pct"],
            r["estimated_hours"] or None,
            r["actual_hours"],
            r["over_estimate_pct"],
            r["range_hours"],
            "; ".join(r["attention"]),
        ]
        for r in report["projects"]
    ]
    members = [
        [
            _("Project"),
            _("Team member"),
            _("Role"),
            _("Tasks"),
            _("Completed"),
            _("Pending"),
            _("Overdue"),
            _("Estimated hours"),
            _("Hours"),
            _("Hours in range"),
        ]
    ]
    members += [
        [
            r["project_name"],
            p["name"],
            p["role"] or "",
            p["tasks"],
            p["completed"],
            p["pending"],
            p["overdue"],
            p["estimated_hours"] or None,
            p["hours"],
            p["range_hours"],
        ]
        for r in report["projects"]
        for p in r["contributions"]
    ]
    finance = [
        [
            _("Project"),
            _("Client"),
            _("Quotation amount"),
            _("Invoiced"),
            _("Received"),
            _("Pending"),
            _("Outstanding"),
            _("Overdue"),
            _("Still to invoice"),
            _("Payment status"),
            _("Next due"),
        ]
    ] + [
        [
            r["project_name"],
            r["customer"] or "",
            r["amount"],
            r["invoiced"],
            r["received"],
            r["pending_amount"],
            r["outstanding"],
            r["overdue_amount"],
            r["to_invoice"],
            payments.get(r["payment_status"], "") if r["payment_status"] else "",
            r["next_due"] or "",
        ]
        for r in report["projects"]
    ]
    finance.append([])
    finance.append([report["erp"]["expenses"]])
    team = [
        [
            _("Team member"),
            _("Department"),
            _("Projects"),
            _("Tasks"),
            _("Completed"),
            _("Pending"),
            _("Overdue"),
            _("On time"),
            _("Late"),
            _("Completion %"),
            _("Hours logged"),
            _("Estimated hours on their tasks"),
            _("Hours on their tasks"),
            _("Overtime"),
            _("Hours used %"),
            _("Workload"),
        ]
    ] + [
        [
            p["name"],
            p["department"] or "",
            p["projects"],
            p["assigned"],
            p["completed"],
            p["pending"],
            p["overdue"],
            p["on_time"],
            p["late"],
            p["completion_pct"],
            p["hours"],
            p["estimated_hours"],
            p["task_hours"],
            p["overtime"],
            p["utilization_pct"],
            p["workload"] or "",
        ]
        for p in report["people"]
    ]
    amc = [
        [
            _("Project"),
            _("Client"),
            _("Manager"),
            _("AMC status"),
            _("AMC contract"),
            _("Start"),
            _("Expiry"),
            _("Days left"),
            _("AMC amount"),
            _("All its AMC contracts"),
            _("Currency"),
        ]
    ] + [
        [
            r["project_name"],
            r["customer"] or "",
            r["manager_name"] or "",
            amc_state_text(r),
            r["amc"]["contract_name"] if r["amc"] else "",
            (r["amc"] or {}).get("start") or "",
            (r["amc"] or {}).get("end") or "",
            (r["amc"] or {}).get("days_left"),
            (r["amc"] or {}).get("value"),
            (r["amc"] or {}).get("revenue"),
            (r["amc"] or {}).get("currency") or "",
        ]
        for r in report["projects"]
        if r["amc_status"]
    ]
    workload = [[line["label"], line["text"]] for line in workload_lines(report)]
    decisions = [
        [_("Point"), _("What the data shows"), _("Decision"), _("Projects")]
    ] + [
        [d["title"], d["text"], d["decision"], ", ".join(d["names"])]
        for d in report["decisions"]
    ]
    open_ = [
        [
            _("Task"),
            _("Project"),
            _("Assigned to"),
            _("Due"),
            _("Days left"),
            _("Status"),
            _("Priority"),
            _("Estimated hours"),
            _("Actual hours"),
        ]
    ] + [
        [
            t["subject"],
            t["project_name"],
            ", ".join(t["people"]),
            t["due"] or "",
            t["days_left"],
            t["status"],
            t["priority"] or "",
            t["estimated_hours"],
            t["actual_hours"],
        ]
        for t in report["open_tasks"]
    ]
    tasks = [
        [_("Task"), _("Project"), _("Assigned to"), _("Due"), _("Done"), _("Status")]
    ]
    tasks += [
        [
            t["subject"],
            t["project"] or "",
            ", ".join(t["people"]),
            t["due"] or "",
            t["completed_on"] or "",
            t["status"],
        ]
        for t in report["tasks"]
    ]
    # each sheet with the sections it belongs to; the project list says why one needs attention
    sheets = [
        (("summary",), _("Summary"), summary),
        (("projects", "insights"), _("Projects"), projects),
        (
            ("summary",),
            _("Project types"),
            group_sheet(report["by_type"], _("Project type")),
        ),
        (
            ("summary",),
            _("Project leads"),
            group_sheet(report["by_lead"], _("Project lead")),
        ),
        (("projects",), _("Project members"), members),
        (("delivery",), _("Delivery"), delivery_sheet(report)),
        (("tasks",), _("Open tasks"), open_),
        (("finance",), _("Payments"), finance),
        (("finance",), _("Payment terms"), terms_sheet(report)),
        (("amc",), _("AMC"), amc),
        (("team",), _("Team"), team),
        (("hours",), _("Timesheets"), timesheet_sheet(report)),
        (("hours",), _("Time entries"), entry_sheet(report)),
        (("workload",), _("Daily hours"), daily_sheet(report)),
        (("workload",), _("Workload"), workload),
        (("insights",), _("Decisions"), decisions),
        (("team",), _("Tasks in range"), tasks),
    ]
    return [
        (name, rows)
        for belongs, name, rows in sheets
        if sections is None or sections & set(belongs)
    ]


def group_sheet(groups: list[dict], label: str) -> list[list]:
    """The projects per type or per lead, with a total line."""
    states = state_labels()
    figures = (
        "projects",
        *rules.STATES,
        "tasks",
        "pending_tasks",
        "overdue_tasks",
        "estimated_hours",
        "actual_hours",
        "range_hours",
    )
    head = [
        label,
        _("Projects"),
        *(states[state] for state in rules.STATES),
        _("Tasks"),
        _("Pending"),
        _("Overdue"),
        _("Estimated hours"),
        _("Actual hours"),
        _("Hours in range"),
    ]
    rows = [[g["name"] or _("Not set"), *(g[key] for key in figures)] for g in groups]
    total = [flt(sum(g[key] for g in groups), 2) for key in figures]
    return [head, *rows, [_("Total"), *total]]


def delivery_sheet(report: dict) -> list[list]:
    phases = {
        "implementation": _("Implementation"),
        "uat": _("In UAT"),
        "go_live_pending": _("Go-live pending"),
        "live": _("Live"),
    }
    keys = (
        "implementation_end",
        "implementation_days",
        "uat_start",
        "uat_planned",
        "uat_signed",
        "uat_days_late",
        "go_live_planned",
        "went_live",
        "go_live_days_late",
    )
    head = [
        _("Project"),
        _("Project lead"),
        _("Phase"),
        _("Start"),
        _("Implementation end"),
        _("Implementation days"),
        _("UAT start"),
        _("UAT planned sign-off"),
        _("UAT signed off"),
        _("UAT days behind"),
        _("Planned go-live"),
        _("Went live"),
        _("Go-live days behind"),
    ]
    return [head] + [
        [
            r["project_name"],
            r["manager_name"] or "",
            phases[r["delivery"]["phase"]],
            r["start"] or "",
            *(r["delivery"][key] for key in keys),
        ]
        for r in report["projects"]
        if r["delivery"]
    ]


def terms_sheet(report: dict) -> list[list]:
    """Each project's payment terms with the money received, due and not due yet."""
    head = [
        _("Project"),
        _("Payment term"),
        _("Share %"),
        _("Amount"),
        _("Received"),
        _("Due now"),
        _("Overdue"),
        _("Not yet due"),
    ]
    keys = ("term", "portion", "amount", "received", "due", "overdue", "not_due")
    return [head] + [
        [r["project_name"], *(term[key] for key in keys)]
        for r in report["projects"]
        for term in r["terms"]
    ]


def timesheet_sheet(report: dict) -> list[list]:
    """Hours in the range, a row per project and a column per person."""
    grid = report["timesheets"]
    names = {p["user"]: p["name"] for p in report["people"]}
    rows = [
        [
            line["project_name"] or _("No project"),
            *(line["hours"].get(user) for user in grid["people"]),
            line["total"],
        ]
        for line in grid["rows"]
    ]
    each = [
        flt(sum(line["hours"].get(user, 0) for line in grid["rows"]), 2)
        for user in grid["people"]
    ]
    return [
        [_("Project"), *(names[user] for user in grid["people"]), _("Total")],
        *rows,
        [_("Total"), *each, grid["total"]],
    ]


def entry_sheet(report: dict) -> list[list]:
    head = [
        _("Date"),
        _("Team member"),
        _("Project"),
        _("Task"),
        _("What was done"),
        _("Hours"),
    ]
    return [head] + [
        [
            e["day"],
            e["name_of_person"],
            e["project_name"] or "",
            e["task"] or "",
            e["note"],
            e["hours"],
        ]
        for e in report["entries"]
    ]


def range_days(report: dict) -> list:
    first, last = getdate(report["from_date"]), getdate(report["to_date"])
    return [add_days(first, i) for i in range(date_diff(last, first) + 1)]


def daily_sheet(report: dict) -> list[list]:
    """Each team member's hours logged on each day of the range, department by
    department, with each one's total and each day's."""
    days = range_days(report)
    logged = report.get("daily_hours", {})
    rows = [
        [_("Team member"), _("Department")]
        + [formatdate(d, "EEE dd MMM") for d in days]
        + [_("Total")]
    ]
    for p in report["people"]:
        mine = logged.get(p["user"], {})
        hours = [mine.get(str(d)) for d in days]
        rows.append(
            [p["name"], p["department"] or ""]
            + hours
            + [flt(sum(h or 0 for h in hours), 2)]
        )
    totals = [
        flt(sum(logged.get(p["user"], {}).get(str(d), 0) for p in report["people"]), 2)
        for d in days
    ]
    rows.append([_("Total"), ""] + [t or None for t in totals] + [flt(sum(totals), 2)])
    note = _(
        "Hours as entered in the time logs (once the report is narrowed, only those on its projects), so they add up to the Team sheet's."
    )
    rows += [[], [note]]
    return rows
