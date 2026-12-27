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
from frappe.query_builder.functions import Date, Sum
from frappe.utils import (
    add_days,
    date_diff,
    flt,
    fmt_money,
    formatdate,
    get_first_day,
    get_last_day,
    getdate,
    nowdate,
)

from helpdesk import report_slides as slides
from helpdesk.amc import AMC, AMC_EXPIRED, CANCELLED, UNDER_AMC
from helpdesk.api.dm_report import average, pct
from helpdesk.api.hr_report import (
    ERP_API,
    HrMonth,
    erp_status,
    logged_by,
    people_names,
    project_estimates,
    project_hours,
    staff_rows,
    tidy,
)
from helpdesk.api.performance import sees_everyone, visible_employees
from helpdesk.company_roles import ticked
from helpdesk.integrations.crm.leads import LeadsError, call_if_deployed, leads_on
from helpdesk.support_contracts import ACTIVE
from helpdesk.tasky.permissions import PROJECT_MANAGER_ROLE, ticked_projects
from helpdesk.team_dashboard import assignees
from helpdesk.work_calendar import counted_to, done_by, period_cutoff

NOT_ALLOWED = "The Project Head report is for project managers and team leads."
MAX_RANGE_DAYS = 366
# a project's status for the report, from its status, end date and work so far
STATES = ("active", "pending", "delayed", "on_hold", "completed", "cancelled")
OPEN_STATES = ("active", "pending", "delayed")
# needs attention: this many overdue tasks, or this share over its estimated hours
ATTENTION_OVERDUE_TASKS = 3
ATTENTION_OVER_ESTIMATE_PCT = 20
# a person with this many overdue tasks has frequent overdue tasks
FREQUENT_OVERDUE = 3
# the most of anything a list in the report names
TOP = 3
TASK_LIST_LIMIT = 50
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
) -> dict:
    require_access()
    return build(
        read_filters(
            from_date, to_date, status, project, customer, member, manager, department
        )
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
):
    """The report as a PDF. With `project` it is that project's report, with `member`
    that person's performance report."""
    require_access()
    report = build(
        read_filters(
            from_date, to_date, status, project, customer, member, manager, department
        ),
        daily=True,
    )
    slides.send_deck(project_deck(report), report_title(report), file_name(report))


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
):
    """The report as an Excel workbook: a sheet per section."""
    require_access()
    report = build(
        read_filters(
            from_date, to_date, status, project, customer, member, manager, department
        ),
        daily=True,
    )
    frappe.response.filename = f"{file_name(report)}.xlsx"
    frappe.response.filecontent = workbook(excel_sheets(report))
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
    from_date, to_date, status, project, customer, member, manager, department=None
) -> dict:
    """The range (this month by default) and the narrowing filters, checked."""
    today = getdate(nowdate())
    first = getdate(from_date) if from_date else get_first_day(today)
    last = getdate(to_date) if to_date else get_last_day(today)
    if last < first:
        frappe.throw(_("The range ends before it starts."), frappe.ValidationError)
    if date_diff(last, first) >= MAX_RANGE_DAYS:
        frappe.throw(_("Pick a range of a year at most."), frappe.ValidationError)
    if status and status not in STATES:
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
    }


def narrowed(filters: dict) -> bool:
    return any(
        filters[key]
        for key in ("status", "project", "customer", "member", "manager", "department")
    )


# ----------------------------------------------------------------------- build --


def build(filters: dict, daily: bool = False) -> dict:
    """The report. `daily` adds each person's hours logged on each day of the range,
    which only the downloads carry."""
    user = frappe.session.user
    scope = own_projects(user)
    today = getdate(nowdate())
    everything = load_projects(scope)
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
    period = ProjectPeriod(filters["first"], filters["last"], only)
    staff = {
        k: v
        for k, v in all_staff.items()
        if (not filters["member"] or k == filters["member"])
        and (in_department is None or k in in_department)
    }
    people = sorted(period.person_rows(staff, None), key=department_order)
    if only is not None and not filters["member"]:
        people = [r for r in people if r["assigned"] or r["hours"]]
    period.add_estimates(people)

    projects = [p for p in projects if ran_in(p, filters, period, today)]
    names = [p.name for p in projects]
    erp = erp_payments(names)
    rows = project_rows(projects, logged, period, erp, today)
    summary = project_summary(rows)
    workload = workload_analysis(people)
    report = {
        "from_date": str(filters["first"]),
        "to_date": str(filters["last"]),
        "filters": {k: v for k, v in filters.items() if k not in ("first", "last")},
        "options": filter_options(everything, all_staff),
        "currency": (erp or {}).get("currency"),
        "erp": {**erp_status(erp), "expenses": _(EXPENSES_UNAVAILABLE)},
        "summary": summary,
        "projects": rows,
        "people": people,
        "tasks": period.task_list(lambda t: True, with_overdue=True),
        "workload": workload,
        "insights": insights(rows, people, workload, period, summary),
        "thresholds": {
            "attention_overdue_tasks": ATTENTION_OVERDUE_TASKS,
            "attention_over_estimate_pct": ATTENTION_OVER_ESTIMATE_PCT,
            "frequent_overdue": FREQUENT_OVERDUE,
        },
    }
    if daily:
        report["daily_hours"] = daily_hours(
            filters["first"], filters["last"], [p["user"] for p in people], only
        )
    return report


def department_order(person: dict) -> tuple:
    """Team members department by department (those without one last), then by name."""
    department = person["department"] or ""
    return (not department, department.casefold(), person["name"].casefold())


def daily_hours(first, last, users: list[str], only: set[str] | None) -> dict:
    """{user: {day: hours}}: the hours each person logged on each day of the range, as
    entered in their time logs (not capped at the work day), on `only` those projects
    when the report is narrowed."""
    if not users or only == set():
        return {}
    Log = frappe.qb.DocType("Timesheet Detail")
    Sheet = frappe.qb.DocType("Timesheet")
    query = (
        frappe.qb.from_(Log)
        .join(Sheet)
        .on(Sheet.name == Log.parent)
        .select(Sheet.owner, Date(Log.from_time), Sum(Log.hours))
        .where(
            (Log.parenttype == "Timesheet")
            & (Sheet.docstatus < 2)
            & Sheet.owner.isin(users)
            & Log.from_time.between(f"{first} 00:00:00", f"{last} 23:59:59")
        )
        .groupby(Sheet.owner, Date(Log.from_time))
    )
    if only is not None:
        query = query.where(Log.project.isin(list(only)))
    out = defaultdict(dict)
    for user, day, hours in query.run():
        out[user][str(day)] = flt(hours, 2)
    return dict(out)


def load_projects(scope: set[str] | None) -> list:
    """The hub's projects (those in `scope` when it is set), with their members."""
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
    )
    if scope is not None:
        if not scope:
            return []
        query = query.where(Project.name.isin(list(scope)))
    projects = query.orderby(Project.project_name).run(as_dict=True)
    members = defaultdict(list)
    if projects:
        for row in frappe.get_all(
            "Project User",
            filters={
                "parenttype": "Project",
                "parent": ("in", [p.name for p in projects]),
            },
            fields=["parent", "user"],
            order_by="idx asc",
        ):
            members[row.parent].append(row.user)
    for p in projects:
        p.members = members.get(p.name, [])
    return projects


def load_project_tasks(names: list[str], last) -> dict[str, list[dict]]:
    """{project: its tasks}, every one but cancelled and template ones, whenever due, as
    they stood at the end of `last` (now while the range runs): done when completed by
    then, overdue when due before then and not done."""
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
        )
        .where(Task.project.isin(names) & Task.status.notin(["Cancelled", "Template"]))
        .run(as_dict=True)
    )
    cutoff = period_cutoff(last)
    out = defaultdict(list)
    for r in rows:
        done = done_by(r.status, r.completed_on, last)
        due = getdate(r.exp_end_date) if r.exp_end_date else None
        out[r.project].append(
            {
                "name": r.name,
                "subject": r.subject,
                "priority": r.priority,
                # completed after the range: it was still open then
                "status": "Open" if r.status == "Completed" and not done else r.status,
                "users": assignees(r._assign),
                "due": str(due) if due else None,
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
        "completion_pct": pct(done, len(tasks)),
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


def filter_options(projects: list, staff: dict) -> dict:
    """What the page's filters offer: the projects the person may see, their clients,
    managers and members, and the departments of the people on them."""
    users = {p.project_lead for p in projects if p.project_lead}
    users |= {u for p in projects for u in p.members}
    users |= {u for p in projects for u in p.stats["assignees"]}
    names = people_names(users)
    managers = sorted({p.project_lead for p in projects if p.project_lead})
    return {
        "projects": [
            {"value": p.name, "label": p.project_name or p.name} for p in projects
        ],
        "customers": sorted({p.customer for p in projects if p.customer}),
        "managers": [{"value": u, "label": names.get(u, u)} for u in managers],
        "members": sorted(
            ({"value": u, "label": names.get(u, u)} for u in users),
            key=lambda o: o["label"].casefold(),
        ),
        "departments": sorted(
            {staff[u]["department"] for u in users if u in staff} - {None, ""},
            key=str.casefold,
        ),
    }


# ------------------------------------------------------------------- the team --


class ProjectPeriod(HrMonth):
    """The HR report's month of tasks, time and leave for any range, kept to `only` the
    given projects when the report is narrowed (a person's overtime stays theirs: it is a
    property of their day, not of a project)."""

    def __init__(self, first, last, only: set[str] | None):
        self.only = only
        super().__init__(first, last)

    def load_tasks(self) -> list[dict]:
        tasks = super().load_tasks()
        if self.only is None:
            return tasks
        return [t for t in tasks if t["project"] in self.only]

    def load_hours(self) -> dict:
        hours = super().load_hours()
        if self.only is None:
            return hours
        for entry in hours.values():
            total = entry["hours"]
            kept = {p: h for p, h in entry["by_project"].items() if p in self.only}
            entry["by_project"] = defaultdict(float, kept)
            entry["hours"] = sum(kept.values())
            entry["billable"] = (
                entry["billable"] * entry["hours"] / total if total else 0.0
            )
        return hours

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
            person["estimated_hours"] = round(estimated, 1) if estimated else None
            person["task_hours"] = round(actual, 1)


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


def workload_analysis(people: list[dict]) -> dict:
    """Section 5: who logs the most and least, who has the most projects, who is
    overloaded, who has room, and who keeps running late (lists of users)."""
    worked = sorted(
        (r for r in people if r["hours"]), key=lambda r: (-r["hours"], r["name"])
    )
    with_projects = sorted(
        (r for r in people if r["projects"]), key=lambda r: (-r["projects"], r["name"])
    )
    overloaded = [
        r
        for r in people
        if r["workload"] == "high" or (r["utilization_pct"] or 0) > 100
    ]
    # room for more: a light share of the range's tasks (the HR report's workload), or
    # hours logged with no task due; someone with neither isn't working on projects
    capacity = [
        r
        for r in people
        if r not in overloaded
        and (r["workload"] == "light" or (r["workload"] == "none" and r["hours"]))
    ]
    late = sorted(
        (r for r in people if r["overdue"] >= FREQUENT_OVERDUE),
        key=lambda r: (-r["overdue"], r["name"]),
    )
    users = lambda rows: [r["user"] for r in rows]  # noqa: E731
    return {
        "most_hours": users(worked[:TOP]),
        "least_hours": users(worked[::-1][:TOP]) if len(worked) > TOP else [],
        "most_projects": users(with_projects[:TOP]),
        "overloaded": users(
            sorted(overloaded, key=lambda r: (-r["assigned"], r["name"]))
        ),
        "capacity": users(sorted(capacity, key=lambda r: (r["assigned"], r["name"]))),
        "frequent_overdue": users(late),
    }


# ------------------------------------------------------------------ the projects --


def project_rows(projects: list, logged: dict, period, erp, today) -> list[dict]:
    """Sections 2 and 3: each project's people, dates, progress, hours and payments."""
    names = [p.name for p in projects]
    given = contributions(names, counted_to(period.last))
    estimates = project_estimates(names) if names else {}
    in_range = defaultdict(lambda: defaultdict(float))
    for user, hours in period.hours.items():
        for project, h in hours["by_project"].items():
            in_range[project][user] += h
    users = {p.project_lead for p in projects if p.project_lead}
    for p in projects:
        users |= set(p.members) | p.stats["assignees"] | set(given.get(p.name, {}))
    names_of = people_names(users)
    amc = amc_contracts(names)
    amc_currency = frappe.db.get_default("currency")
    payments = (
        ((erp or {}).get("projects") or {}) if not (erp or {}).get("error") else {}
    )
    rows = []
    for p in projects:
        stats = p.stats
        estimated = round(estimates.get(p.name, 0), 1)
        actual = round(logged.get(p.name, 0), 1)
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
            "range_hours": round(sum(in_range[p.name].values()), 1),
            "contributions": sorted(
                (
                    {
                        "user": user,
                        "name": names_of.get(user, user),
                        "hours": round(hours, 1),
                        "range_hours": round(in_range[p.name].get(user, 0), 1),
                    }
                    for user, hours in given.get(p.name, {}).items()
                ),
                key=lambda c: -c["hours"],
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
        }
        row["attention"] = attention_reasons(row, erp)
        rows.append(row)
    return rows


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
    if not amount and not invoices:
        status = None
    elif pending is not None and pending <= 0:
        status = "paid"
    elif received > 0:
        status = "partly_paid"
    else:
        status = "pending"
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
        "payment_status": status,
        "invoices": invoices,
    }


def attention_reasons(row: dict, erp) -> list[str]:
    """Why a project needs attention now; empty when it doesn't. The work and money
    only count while it is open; an expired AMC on any project but a cancelled one,
    since a project's AMC mostly runs after it is completed."""
    reasons = []
    if row["state"] in OPEN_STATES:
        reasons += open_project_risks(row, erp)
    if row["amc_status"] == AMC_EXPIRED and row["state"] != "cancelled":
        reasons.append(
            _("AMC expired on {0}").format(formatdate(row["amc"]["end"]))
            if row["amc"] and row["amc"]["end"]
            else _("AMC expired")
        )
    return reasons


def open_project_risks(row: dict, erp) -> list[str]:
    currency = (erp or {}).get("currency")
    reasons = []
    if row["days_late"]:
        reasons.append(_("{0} days past its end date").format(row["days_late"]))
    if row["overdue_amount"]:
        reasons.append(_("{0} overdue").format(money(row["overdue_amount"], currency)))
    if row["tasks"]["overdue"] >= ATTENTION_OVERDUE_TASKS:
        reasons.append(_("{0} overdue tasks").format(row["tasks"]["overdue"]))
    if (row["over_estimate_pct"] or 0) > ATTENTION_OVER_ESTIMATE_PCT:
        reasons.append(
            _("{0}% over its estimated hours").format(row["over_estimate_pct"])
        )
    return reasons


def project_summary(rows: list[dict]) -> dict:
    """Section 1: projects by status, and the ones that need a look."""
    by_state = {state: sum(r["state"] == state for r in rows) for state in STATES}
    open_rows = [r for r in rows if r["state"] in OPEN_STATES]
    return {
        "total": len(rows),
        **by_state,
        "over_estimate": sum(bool(r["over_estimate_pct"]) for r in rows),
        "overdue_tasks": sum(bool(r["tasks"]["overdue"]) for r in open_rows),
        "overdue_payments": sum(bool(r["overdue_amount"]) for r in rows),
        "fully_paid": sum(r["payment_status"] == "paid" for r in rows),
        "pending_payments": sum(bool(r["pending_amount"]) for r in rows),
        "attention": sum(bool(r["attention"]) for r in rows),
        "under_amc": sum(r["amc_status"] == UNDER_AMC for r in rows),
        "active_amc": sum(
            r["amc_status"] == UNDER_AMC and bool(r["amc"]) and r["amc"]["running"]
            for r in rows
        ),
        "amc_expired": sum(r["amc_status"] == AMC_EXPIRED for r in rows),
        "amc_revenue": amc_revenue(rows),
        "open_completion_pct": average(
            [r["completion_pct"] for r in open_rows if r["completion_pct"] is not None]
        ),
    }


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


# ------------------------------------------------------------------- insights --


def insights(rows, people, workload, period, summary) -> list[dict]:
    """Section 6 as a report: three cards of figures (ReviewCards on the page), each row
    naming the list it opens, and a note only where names help."""

    def row(drill, label, value, tone=None, text=str):
        return {
            "drill": drill,
            "label": label,
            "value": "—" if value is None else text(value),
            "previous": None,
            "tone": tone,
        }

    def percent(value):
        return f"{value}%"

    by_user = {p["user"]: p["name"] for p in people}
    attention = [r for r in rows if r["attention"]]
    late_tasks = [
        r for r in rows if r["state"] in OPEN_STATES and r["tasks"]["overdue"]
    ]
    unpaid = [r for r in rows if r["overdue_amount"]]
    done = [t for t in period.tasks if t["done"]]
    timed = [t for t in done if t["on_time"] or t["late"]]
    on_time = sum(t["on_time"] for t in timed)
    projects_card = {
        "key": "projects",
        "title": _("Projects needing attention"),
        "rows": [
            row(
                "attention",
                _("Need attention now"),
                len(attention),
                "danger" if attention else None,
            ),
            row(
                "over_estimate",
                _("Over their estimated hours"),
                summary["over_estimate"],
                "warning" if summary["over_estimate"] else None,
            ),
            row(
                "overdue_tasks",
                _("With overdue tasks"),
                len(late_tasks),
                "warning" if late_tasks else None,
            ),
            row("delayed", _("Past their end date"), summary["delayed"]),
            row(
                "overdue_payments",
                _("With overdue payments"),
                len(unpaid),
                "danger" if unpaid else None,
            ),
            row(
                "pending_payments",
                _("With payments pending"),
                summary["pending_payments"],
            ),
        ],
        "note": _("First: {0}.").format(
            ", ".join(r["project_name"] for r in attention[:TOP])
        )
        if attention
        else None,
    }
    team_card = {
        "key": "team",
        "title": _("Team"),
        "rows": [
            row(
                "frequent_overdue",
                _("People with {0}+ overdue tasks").format(FREQUENT_OVERDUE),
                len(workload["frequent_overdue"]),
                "danger" if workload["frequent_overdue"] else None,
            ),
            row(
                "overloaded",
                _("Need work moved off them"),
                len(workload["overloaded"]),
                "warning" if workload["overloaded"] else None,
            ),
            row("capacity", _("Have room for more"), len(workload["capacity"])),
        ],
        "note": _("Move work from {0} to {1}.").format(
            ", ".join(by_user[u] for u in workload["overloaded"][:TOP]),
            ", ".join(by_user[u] for u in workload["capacity"][:TOP]),
        )
        if workload["overloaded"] and workload["capacity"]
        else None,
    }
    progress_card = {
        "key": "progress",
        "title": _("Overall progress"),
        "rows": [
            row(
                "open",
                _("Open projects"),
                summary["active"] + summary["pending"] + summary["delayed"],
            ),
            row(
                "open",
                _("Average completion of open projects"),
                summary["open_completion_pct"],
                text=percent,
            ),
            row(
                "tasks_done",
                _("Tasks due in the range done"),
                pct(len(done), len(period.tasks)),
                text=percent,
            ),
            row(
                "tasks_on_time",
                _("Done on time"),
                pct(on_time, len(timed)),
                text=percent,
            ),
            row(
                "hours",
                _("Hours logged in the range"),
                tidy(sum(p["hours"] for p in people)),
            ),
        ],
        "note": None,
    }
    return [projects_card, team_card, progress_card]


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
        "paid": _("Fully paid"),
        "partly_paid": _("Partially paid"),
        "pending": _("Pending"),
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
        parts.append(_("managed by {0}").format(label(o["managers"], f["manager"])))
    if f["member"]:
        parts.append(_("team member {0}").format(label(o["members"], f["member"])))
    if f["department"]:
        parts.append(_("department {0}").format(f["department"]))
    return " · ".join(parts)


def summary_cards(report: dict) -> list[dict]:
    s, labels = report["summary"], state_labels()
    cards = [(_("Total projects"), s["total"])]
    cards += [(labels[state], s[state]) for state in STATES]
    cards += [
        (_("Over estimated hours"), s["over_estimate"]),
        (_("Overdue payments"), s["overdue_payments"]),
        (_("Fully paid projects"), s["fully_paid"]),
        (_("Pending payment projects"), s["pending_payments"]),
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


STATE_TONES = {
    "active": "info",
    "pending": None,
    "delayed": "danger",
    "on_hold": "warning",
    "completed": "success",
    "cancelled": None,
}
PAYMENT_TONES = {
    "paid": "success",
    "partly_paid": "warning",
    "pending": "warning",
}


def project_deck(report: dict) -> "slides.Deck":
    """The report as slides (helpdesk/report_slides.py), every word written here."""
    s, currency = report["summary"], report["currency"]
    states, payments = state_labels(), payment_labels()
    tone = slides.TONE_COLORS
    m = lambda amount: money(amount, currency)  # noqa: E731
    w = (
        lambda amount: "—" if amount is None else slides.whole(amount, currency)
    )  # noqa: E731
    day = lambda value: formatdate(value) if value else "—"  # noqa: E731
    percent = lambda value: "—" if value is None else f"{value}%"  # noqa: E731
    title, period = report_title(report), range_label(report)
    rows, people = report["projects"], report["people"]
    deck = slides.Deck(
        f"{title} · {period}", _("Internal project report") + " · " + period
    )
    deck.cover(
        title,
        period,
        filter_line(report),
        [
            (_("Projects"), s["total"]),
            (_("Delayed"), s["delayed"]),
            (_("Need attention"), s["attention"]),
            (_("Open work done"), percent(s["open_completion_pct"])),
        ],
    )
    deck.tiles(
        _("Overall project summary"),
        _("Projects by status, and the ones that need a look."),
        [
            {"label": _("Total projects"), "value": s["total"], "sub": period},
            *(
                {
                    "label": states[state],
                    "value": s[state],
                    "sub": _("{0}% of the projects").format(
                        pct(s[state], s["total"]) or 0
                    ),
                    "tone": STATE_TONES[state] if s[state] else "neutral",
                }
                for state in ("active", "delayed", "on_hold", "completed")
            ),
            {
                "label": _("Need attention"),
                "value": s["attention"],
                "sub": _("late, overdue, over their hours, or AMC expired"),
                "tone": "danger" if s["attention"] else None,
            },
            {
                "label": _("Over estimated hours"),
                "value": s["over_estimate"],
                "sub": _("logged more than estimated"),
                "tone": "warning" if s["over_estimate"] else None,
            },
            {
                "label": _("Overdue payments"),
                "value": s["overdue_payments"] if report["erp"]["available"] else "—",
                "sub": _("{0} with money still to come").format(s["pending_payments"])
                if report["erp"]["available"]
                else _("the ERP site didn't answer"),
                "tone": "danger" if s["overdue_payments"] else None,
            },
        ],
    )
    open_rows = [r for r in rows if r["state"] in OPEN_STATES]
    deck.charts(
        _("Where the projects stand"),
        _("Every project by status, and how far the open ones have got."),
        {
            "title": _("Projects by status"),
            "kind": "donut",
            "center": _("projects"),
            "empty": _("No project matches."),
            "data": slides.ring(
                [
                    (
                        states[state],
                        s[state],
                        tone[STATE_TONES[state]]
                        if STATE_TONES[state]
                        else slides.STAGE_COLORS["gray"],
                    )
                    for state in STATES
                ]
            ),
        },
        {
            "title": _("Open projects, least done first"),
            "kind": "bars",
            "empty": _("No open project."),
            "data": slides.bar_chart(
                [
                    (
                        r["project_name"],
                        r["completion_pct"] or 0,
                        _("{0} · {1} of {2}").format(
                            percent(r["completion_pct"]),
                            r["tasks"]["completed"],
                            r["tasks"]["total"],
                        ),
                        "danger" if r["state"] == "delayed" else "info",
                    )
                    for r in sorted(open_rows, key=lambda r: r["completion_pct"] or 0)[
                        :12
                    ]
                ],
                top=100,
            ),
        },
    )
    attention = [r for r in rows if r["attention"]]
    if attention:
        deck.table(
            _("Projects that need attention"),
            _(
                "Open projects that are late, have overdue money or tasks, or ran over their hours, and projects whose AMC has expired."
            ),
            [
                {"key": "name", "label": _("Project"), "width": "26%"},
                {"key": "manager", "label": _("Manager")},
                {"key": "why", "label": _("Why"), "width": "50%"},
            ],
            [
                {
                    "name": r["project_name"],
                    "manager": r["manager_name"] or "—",
                    "why": "; ".join(r["attention"]),
                    "_tone_why": tone["danger"],
                }
                for r in attention
            ],
            "",
        )
    deck.table(
        _("Project-wise performance"),
        _("Each project's dates, tasks and hours."),
        [
            {"key": "name", "label": _("Project"), "width": "22%"},
            {"key": "manager", "label": _("Manager")},
            {"key": "status", "label": _("Status")},
            {"key": "end", "label": _("Expected end"), "num": True},
            {"key": "tasks", "label": _("Tasks"), "num": True},
            {"key": "overdue", "label": _("Overdue"), "num": True},
            {"key": "done", "label": _("Complete"), "num": True},
            {"key": "estimated", "label": _("Est. h"), "num": True},
            {"key": "actual", "label": _("Actual h"), "num": True},
            {"key": "range", "label": _("In range h"), "num": True},
        ],
        [
            {
                "name": r["project_name"],
                "manager": r["manager_name"] or "—",
                "status": states[r["state"]],
                "_tone_status": tone[STATE_TONES[r["state"]]],
                "end": day(r["end"]),
                "tasks": r["tasks"]["total"],
                "overdue": r["tasks"]["overdue"],
                "_tone_overdue": tone["danger"] if r["tasks"]["overdue"] else None,
                "done": percent(r["completion_pct"]),
                "estimated": r["estimated_hours"] or "—",
                "actual": r["actual_hours"],
                "_tone_actual": tone["danger"] if r["over_estimate_pct"] else None,
                "range": r["range_hours"],
            }
            for r in rows
        ],
        _("No project matches."),
    )
    hours = sorted(
        (r for r in rows if r["estimated_hours"] or r["actual_hours"]),
        key=lambda r: -r["actual_hours"],
    )[:12]
    busiest = sorted(
        (r for r in rows if r["range_hours"]), key=lambda r: -r["range_hours"]
    )[:12]
    deck.charts(
        _("Hours"),
        _(
            "Hours logged against each project's estimate, and where the range's time went."
        ),
        {
            "title": _("Actual of estimated hours"),
            "kind": "bars",
            "empty": _("No hours estimated or logged."),
            "data": slides.bar_chart(
                [
                    (
                        r["project_name"],
                        r["actual_hours"],
                        _("{0} of {1} h").format(
                            r["actual_hours"], r["estimated_hours"] or "—"
                        ),
                        "danger"
                        if r["over_estimate_pct"]
                        else "success"
                        if r["estimated_hours"]
                        else None,
                    )
                    for r in hours
                ]
            ),
        },
        {
            "title": _("Hours in the range"),
            "kind": "bars",
            "empty": _("No hours logged in the range."),
            "data": slides.bar_chart(
                [
                    (
                        r["project_name"],
                        r["range_hours"],
                        _("{0} h").format(r["range_hours"]),
                    )
                    for r in busiest
                ]
            ),
        },
    )
    if report["erp"]["available"]:
        billed = [r for r in rows if r["amount"] or r["invoiced"]]
        totals = {
            key: sum(flt(r[key]) for r in rows)
            for key in (
                "amount",
                "received",
                "outstanding",
                "overdue_amount",
                "pending_amount",
            )
        }
        deck.tiles(
            _("Payment & collection overview"),
            _("What the clients have paid, and what is still to collect."),
            [
                {
                    "label": _("Fully paid projects"),
                    "value": s["fully_paid"],
                    "sub": _("everything quoted is received"),
                    "tone": "success" if s["fully_paid"] else None,
                },
                {
                    "label": _("Pending payment projects"),
                    "value": s["pending_payments"],
                    "sub": _("{0} with an overdue invoice").format(
                        s["overdue_payments"]
                    ),
                    "tone": "warning" if s["pending_payments"] else None,
                },
                {
                    "label": _("Total amount received"),
                    "value": w(totals["received"]),
                    "sub": _("of {0} quoted").format(w(totals["amount"])),
                    "tone": "success",
                },
                {
                    "label": _("Total pending amount"),
                    "value": w(totals["pending_amount"]),
                    "sub": _("{0} of it overdue").format(w(totals["overdue_amount"])),
                    "tone": "danger" if totals["overdue_amount"] else "warning",
                },
            ],
        )
        deck.charts(
            _("Project financial overview"),
            report["erp"]["expenses"],
            {
                "title": _("Invoiced money"),
                "kind": "donut",
                "center": _("invoiced"),
                "empty": _("Nothing invoiced on these projects."),
                "data": slides.ring(
                    [
                        (_("Received"), round(totals["received"]), tone["success"]),
                        (
                            _("Due, not overdue"),
                            round(totals["outstanding"] - totals["overdue_amount"]),
                            tone["warning"],
                        ),
                        (_("Overdue"), round(totals["overdue_amount"]), tone["danger"]),
                    ],
                    text=w,
                ),
            },
            {
                "title": _("Still owed, by project"),
                "kind": "bars",
                "empty": _("Nothing is owed on these projects."),
                "data": slides.bar_chart(
                    [
                        (
                            r["project_name"],
                            flt(r["outstanding"]),
                            w(r["outstanding"]),
                            "danger" if r["overdue_amount"] else "warning",
                        )
                        for r in sorted(rows, key=lambda r: -flt(r["outstanding"]))[:12]
                        if r["outstanding"]
                    ]
                ),
            },
        )
        deck.table(
            _("Payments by project"),
            _("Quotation, received and still to collect on each project."),
            [
                {"key": "name", "label": _("Project"), "width": "24%"},
                {"key": "amount", "label": _("Quotation"), "num": True},
                {"key": "invoiced", "label": _("Invoiced"), "num": True},
                {"key": "received", "label": _("Received"), "num": True},
                {"key": "pending", "label": _("Pending"), "num": True},
                {"key": "overdue", "label": _("Overdue"), "num": True},
                {"key": "status", "label": _("Payment status")},
                {"key": "next", "label": _("Next due"), "num": True},
            ],
            [
                {
                    "name": r["project_name"],
                    "amount": m(r["amount"]),
                    "invoiced": m(r["invoiced"]),
                    "received": m(r["received"]),
                    "pending": m(r["pending_amount"]),
                    "overdue": m(r["overdue_amount"]),
                    "_tone_overdue": tone["danger"] if r["overdue_amount"] else None,
                    "status": payments.get(r["payment_status"], "—"),
                    "_tone_status": tone[PAYMENT_TONES.get(r["payment_status"])],
                    "next": day(r["next_due"]),
                }
                for r in billed
            ],
            _("No project has an amount or an invoice on the ERP site."),
        )
    else:
        deck.notes(
            _("Project financial overview"),
            None,
            [
                {
                    "text": _(
                        "Payments come from the ERP site, which didn't answer: {0}"
                    ).format(report["erp"]["reason"]),
                    "tone": "warning",
                },
                {"text": report["erp"]["expenses"], "tone": None},
            ],
            {"warning": _("Not available"), None: _("Note")},
        )
    amc_slides(deck, report)
    deck.charts(
        _("The team"),
        _(
            "Each person's share of their tasks done, and the hours they logged in the range."
        ),
        {
            "title": _("Tasks done"),
            "kind": "bars",
            "empty": _("Nobody had tasks in the range."),
            "data": slides.bar_chart(
                [
                    (
                        p["name"],
                        p["completion_pct"] or 0,
                        _("{0} · {1} of {2}").format(
                            percent(p["completion_pct"]), p["completed"], p["assigned"]
                        ),
                        "danger" if p["overdue"] >= FREQUENT_OVERDUE else "success",
                    )
                    for p in sorted(
                        (p for p in people if p["assigned"]),
                        key=lambda p: -(p["completion_pct"] or 0),
                    )[:12]
                ],
                top=100,
            ),
        },
        {
            "title": _("Hours logged"),
            "kind": "bars",
            "empty": _("No hours logged in the range."),
            "data": slides.bar_chart(
                [
                    (p["name"], flt(p["hours"]), _("{0} h").format(p["hours"]))
                    for p in sorted(
                        (p for p in people if p["hours"]),
                        key=lambda p: -flt(p["hours"]),
                    )[:12]
                ]
            ),
        },
    )
    deck.table(
        _("Individual team performance"),
        _("Each person's projects, tasks and hours in the range."),
        [
            {"key": "name", "label": _("Team member"), "width": "18%"},
            {"key": "department", "label": _("Department")},
            {"key": "projects", "label": _("Projects"), "num": True},
            {"key": "assigned", "label": _("Tasks"), "num": True},
            {"key": "completed", "label": _("Done"), "num": True},
            {"key": "overdue", "label": _("Overdue"), "num": True},
            {"key": "on_time", "label": _("On time"), "num": True},
            {"key": "done", "label": _("Complete"), "num": True},
            {"key": "hours", "label": _("Hours"), "num": True},
            {"key": "estimate", "label": _("Est. vs actual h"), "num": True},
            {"key": "overtime", "label": _("Overtime"), "num": True},
        ],
        [
            {
                "name": p["name"],
                "department": p["department"] or "—",
                "projects": p["projects"],
                "assigned": p["assigned"],
                "completed": p["completed"],
                "overdue": p["overdue"],
                "_tone_overdue": tone["danger"]
                if p["overdue"] >= FREQUENT_OVERDUE
                else None,
                "on_time": p["on_time"],
                "done": percent(p["completion_pct"]),
                "hours": p["hours"],
                "estimate": f"{p['estimated_hours'] or '—'} / {p['task_hours']}",
                "overtime": p["overtime"],
            }
            for p in people
        ],
        _("Nobody had work in the range."),
    )
    daily_slides(deck, report)
    deck.notes(
        _("Team workload and contribution"),
        _("Who logs the most, who has room, and who keeps running late."),
        [
            {"text": f"{line['label']}: {line['text']}", "tone": WORKLOAD_TONES[i]}
            for i, line in enumerate(workload_lines(report))
        ],
        {
            None: _("Contribution"),
            "danger": _("Overloaded"),
            "success": _("Has room"),
            "warning": _("Running late"),
        },
    )
    deck.review(_("Management insights"), period, report["insights"], ("", ""))
    return deck


def amc_slides(deck: "slides.Deck", report: dict):
    """The AMC overview: the projects under AMC, running and expired, the contracts'
    value, and each project's AMC."""
    s = report["summary"]
    tone = slides.TONE_COLORS
    deck.tiles(
        _("AMC overview"),
        _("Projects under an annual maintenance contract, and the contracts' value."),
        [
            {
                "label": _("Total AMC projects"),
                "value": s["under_amc"],
                "sub": _("under AMC now"),
            },
            {
                "label": _("Active AMC projects"),
                "value": s["active_amc"],
                "sub": _("with an AMC contract running today"),
                "tone": "success" if s["active_amc"] else None,
            },
            {
                "label": _("Expired AMC projects"),
                "value": s["amc_expired"],
                "sub": _("to renew with the client"),
                "tone": "danger" if s["amc_expired"] else None,
            },
            {
                "label": _("AMC revenue"),
                "value": amc_revenue_text(s["amc_revenue"]),
                "sub": _("their AMC contracts, renewals included"),
            },
        ],
    )
    # expired first, the longest ago at the top; then by when the AMC ends
    amc_rows = sorted(
        (r for r in report["projects"] if r["amc_status"]),
        key=lambda r: (
            r["amc_status"] != AMC_EXPIRED,
            (r["amc"] or {}).get("end") or "",
        ),
    )
    deck.table(
        _("AMC-wise details"),
        _("Each project's latest AMC contract."),
        [
            {"key": "name", "label": _("Project"), "width": "22%"},
            {"key": "client", "label": _("Client")},
            {"key": "contract", "label": _("AMC contract")},
            {"key": "start", "label": _("Start"), "num": True},
            {"key": "end", "label": _("Expiry"), "num": True},
            {"key": "value", "label": _("AMC amount"), "num": True},
            {"key": "status", "label": _("Status")},
        ],
        [
            {
                "name": r["project_name"],
                "client": r["customer"] or "—",
                "contract": r["amc"]["contract_name"] if r["amc"] else _("None"),
                "start": formatdate(r["amc"]["start"])
                if r["amc"] and r["amc"]["start"]
                else "—",
                "end": formatdate(r["amc"]["end"])
                if r["amc"] and r["amc"]["end"]
                else "—",
                "value": money(r["amc"]["value"], r["amc"]["currency"])
                if r["amc"]
                else "—",
                "status": amc_state_text(r),
                "_tone_status": tone["danger"]
                if r["amc_status"] == AMC_EXPIRED
                else tone["success"]
                if r["amc"] and r["amc"]["running"]
                else None,
            }
            for r in amc_rows
        ],
        _("No project is under AMC."),
    )


# the tone of each workload_lines finding, in its order
WORKLOAD_TONES = (None, None, None, "danger", "success", "warning")


def excel_sheets(report: dict) -> list[tuple[str, list[list]]]:
    """(sheet name, rows) per section; money as numbers, so Excel can add them up."""
    states, payments = state_labels(), payment_labels()
    head = [[report_title(report)], [filter_line(report)]]
    if report["currency"]:
        head.append([_("Money in {0}").format(report["currency"])])
    summary = head + [[]] + [[c["label"], c["value"]] for c in summary_cards(report)]
    projects = [
        [
            _("Project"),
            _("Client"),
            _("Manager"),
            _("Team"),
            _("Status"),
            _("Start"),
            _("Expected end"),
            _("Tasks"),
            _("Completed"),
            _("Pending"),
            _("Overdue"),
            _("Completion %"),
            _("Estimated hours"),
            _("Actual hours"),
            _("Hours in range"),
            _("Needs attention"),
        ]
    ] + [
        [
            r["project_name"],
            r["customer"] or "",
            r["manager_name"] or "",
            ", ".join(r["members"]),
            states[r["state"]],
            r["start"] or "",
            r["end"] or "",
            r["tasks"]["total"],
            r["tasks"]["completed"],
            r["tasks"]["pending"],
            r["tasks"]["overdue"],
            r["completion_pct"],
            r["estimated_hours"] or None,
            r["actual_hours"],
            r["range_hours"],
            "; ".join(r["attention"]),
        ]
        for r in report["projects"]
    ]
    contributions_sheet = [
        [_("Project"), _("Team member"), _("Hours"), _("Hours in range")]
    ]
    contributions_sheet += [
        [r["project_name"], c["name"], c["hours"], c["range_hours"]]
        for r in report["projects"]
        for c in r["contributions"]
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
    insight_rows = [[_("Summary"), _("Measure"), _("Value")]]
    for card in report["insights"]:
        insight_rows += [[card["title"], r["label"], r["value"]] for r in card["rows"]]
        if card["note"]:
            insight_rows.append([card["title"], card["note"], ""])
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
    return [
        (_("Summary"), summary),
        (_("Projects"), projects),
        (_("Time per person"), contributions_sheet),
        (_("Payments"), finance),
        (_("AMC"), amc),
        (_("Team"), team),
        (_("Daily hours"), daily_sheet(report)),
        (_("Workload"), workload),
        (_("Insights"), insight_rows),
        (_("Tasks in range"), tasks),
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
    rows += [
        [],
        [
            _(
                "Hours as entered in the time logs (once the report is narrowed, only "
                "those on its projects). The Team sheet's hours count a day for no "
                "more than the work day; the rest is its overtime."
            )
        ],
    ]
    return rows


def daily_slides(deck: "slides.Deck", report: dict):
    """The daily hours, a week (Monday to Sunday, within the range) to a table, listing
    those who logged time that week."""
    logged = report.get("daily_hours", {})
    days = range_days(report)
    weeks = [days[:1]]
    for d in days[1:]:
        if d.weekday() == 0:
            weeks.append([])
        weeks[-1].append(d)
    note = _("Hours as entered in the time logs, day by day.")
    if not any(logged.values()):
        deck.table(
            _("Daily logged hours"),
            note,
            [{"key": "name", "label": _("Team member")}],
            [],
            _("No hours logged in the range."),
        )
        return
    for week in weeks:
        rows = []
        for p in report["people"]:
            mine = logged.get(p["user"], {})
            hours = [mine.get(str(d)) for d in week]
            if not any(hours):
                continue
            row = {"name": p["name"], "total": tidy(flt(sum(h or 0 for h in hours), 2))}
            row.update({str(d): tidy(h) if h else "—" for d, h in zip(week, hours)})
            rows.append(row)
        if not rows:
            continue
        deck.table(
            _("Daily logged hours"),
            _("{0} to {1}. {2}").format(
                formatdate(week[0]), formatdate(week[-1]), note
            ),
            [{"key": "name", "label": _("Team member"), "width": "22%"}]
            + [
                {"key": str(d), "label": formatdate(d, "EEE d"), "num": True}
                for d in week
            ]
            + [{"key": "total", "label": _("Total"), "num": True}],
            rows,
            _("No hours logged this week."),
        )
