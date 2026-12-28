"""The HR dashboard (docs/hr-dashboard.md): today's leave, the month's leave, timesheets and
performance by department, and work anniversaries, from the hub and TBO Smart's
get_hr_data (as the HR monthly report reads them); recruitment, payroll, appraisals and
leave waiting for approval read from HRMS on the ERP site, each on its own so one that
can't be read never holds up the rest. Payroll shows only to someone the ERP site lets see
salaries. A daily job tells the hub's HR people about each work anniversary."""

from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.desk.doctype.notification_settings.notification_settings import (
    is_email_notifications_enabled,
)
from frappe.utils import (
    add_days,
    add_months,
    cint,
    date_diff,
    flt,
    get_first_day,
    get_last_day,
    getdate,
    nowdate,
)

from helpdesk import recruitment_emails
from helpdesk.api import hr_steps
from helpdesk.api.careers import forget_openings
from helpdesk.api.hr_report import (
    HrMonth,
    employee_records,
    employees_source,
    erp_data,
    erp_status,
    headcount,
    highlights,
    require_access,
    staff_rows,
    tidy,
    usable,
)
from helpdesk.api.performance import sees_everyone, visible_employees
from helpdesk.chat_notifications import helpdesk_url
from helpdesk.chat_notifications import is_enabled as chat_is_on
from helpdesk.divisions import active_company, crm_client
from helpdesk.integrations.crm.client import CRMClient, CRMError
from helpdesk.integrations.crm.leads import (
    HR_API,
    LeadsError,
    LeadsNotDeployedError,
    call,
)
from helpdesk.team_dashboard import logged_hours
from helpdesk.utils import brand_name
from helpdesk.work_calendar import is_half_day
from helpdesk.work_hours import max_hours
from helpdesk.work_reminders import new_notification

HR_ROLES = ("HR Manager", "HR User")
# the boxes of a company role that open these pages
HR_PAGES = ("hr-dashboard", "hr-steps")
UPCOMING_DAYS = 30
# how long an ERP part is kept before it is read again (Refresh reads it at once)
CACHE_SECONDS = 300
NOTICE_PREFIX = "work-anniversary"
SOON_PREFIX = "work-anniversary-soon"
WISH_PREFIX = "work-anniversary-wish"
DASHBOARD_LINK = "/reports/hr-dashboard"
LEVELS = ("Excellent", "Good", "Average", "Needs improvement")
# a goal in one of these is no longer being worked on
OPEN_GOAL_DONE = ("Completed", "Archived", "Closed")
# pay periods on the payroll card's chart
PAY_PERIODS = 6


# --- the dashboard ------------------------------------------------------------------


@frappe.whitelist()
def get_dashboard() -> dict:
    """Today, this month's leave, timesheets and scores by department, and anniversaries."""
    require_access(*HR_PAGES)
    today = getdate(nowdate())
    first, last = get_first_day(today), get_last_day(today)
    month = HrMonth(first, last)
    erp = erp_data(first, last, [])
    remember_salary_access(erp)
    people = visible_employees(features=HR_PAGES)
    records = employee_records(erp, people, HR_PAGES)
    staff = staff_rows(people, records)
    if active_company() or not sees_everyone(frappe.session.user):
        month.narrow(staff)
    rows = month.person_rows(staff, erp)
    on_leave = leave_today(staff, today, erp)
    logged = logged_today(today)
    signed_in = signed_in_today(today)
    return {
        "today": str(today),
        "working_day": bool(max_hours(today)),
        "month": first.strftime("%Y-%m"),
        "erp": {**erp_status(erp), "employees_from": employees_source(erp, records)},
        "currency": (erp or {}).get("currency"),
        "headcount": headcount(records, today) if records is not None else len(staff),
        "today_status": today_status(staff, on_leave, logged, signed_in, today),
        "week_hours": week_hours(staff, today),
        "leave": leave_overview(staff, month, erp, today),
        "departments": department_rows(rows, staff, on_leave, logged),
        "performance": performance(rows),
        "anniversaries": anniversaries(records, today),
        "hr_people": len(hr_users()),
    }


@frappe.whitelist()
def refresh():
    """Forget the ERP parts read in the last few minutes, so the next reads are fresh."""
    require_access(*HR_PAGES)
    forget_parts()


def forget_parts():
    """The signed-in person's ERP parts; others' are read again within CACHE_SECONDS. The
    public careers site reads its job openings again too."""
    forget_openings()
    for part in (*PARTS, "salaries"):
        frappe.cache.delete_value(cache_key(part))


def leave_today(staff: dict, today, erp: dict | None) -> list[dict]:
    """Who is on leave today: HD Leave (the ERP site's approved leave, mirrored hourly),
    and from the ERP's own answer anyone the mirror lacks, such as an employee without a
    hub account; the reason given is never read."""
    rows = frappe.get_all(
        "HD Leave",
        filters={"from_date": ("<=", today), "to_date": (">=", today)},
        fields=[
            "user",
            "employee_name",
            "leave_type",
            "from_date",
            "to_date",
            "half_day",
            "half_day_date",
        ],
        order_by="employee_name asc",
    )
    mirrored = {leave.user for leave in rows}
    key_of = {person["employee"]: key for key, person in staff.items()}
    for leave in usable(erp).get("leaves") or []:
        key = key_of.get(leave.get("employee"))
        covers = getdate(leave["from_date"]) <= today <= getdate(leave["to_date"])
        if key and key not in mirrored and covers:
            rows.append(frappe._dict(leave, user=key))
    out = []
    # only the people listed: the ERP site's Employee permissions decide who they are
    for leave in (leave for leave in rows if leave.user in staff):
        person = staff[leave.user]
        out.append(
            {
                "user": leave.user,
                "name": person.get("name") or leave.employee_name or leave.user,
                "department": person.get("department") or person.get("team"),
                "designation": person.get("designation"),
                "leave_type": leave.leave_type,
                "from_date": str(leave.from_date),
                "to_date": str(leave.to_date),
                "half_day": is_half_day(leave, today),
                "back_on": str(next_working_day(leave.to_date)),
            }
        )
    return sorted(out, key=lambda r: r["name"])


def next_working_day(day) -> date:
    """The first working day after `day` (a fortnight on at most)."""
    day = getdate(day)
    for _i in range(14):
        day = add_days(day, 1)
        if max_hours(day):
            return day
    return day


def logged_today(today) -> dict[str, float]:
    """{user: hours} logged today (the Scoreboard's hours)."""
    hours = defaultdict(float)
    for row in logged_hours(today, today):
        hours[row["user"]] += flt(row["hours"])
    return {user: round(h, 1) for user, h in hours.items() if h}


def signed_in_today(today) -> set[str]:
    """Users seen on the hub today: Frappe sets User.last_active at sign-in and at least
    every ten minutes while a session is in use, so someone who stayed signed in from an
    earlier day counts too."""
    rows = frappe.qb.get_query(
        "User",
        fields=["name"],
        filters={"enabled": 1, "last_active": (">=", today)},
    ).run(as_dict=True)
    return {row.name for row in rows}


def week_hours(staff: dict, today) -> float:
    """Hours the listed people logged from Monday to today (the Scoreboard's hours)."""
    monday = add_days(today, -today.weekday())
    return tidy(
        sum(flt(r["hours"]) for r in logged_hours(monday, today) if r["user"] in staff)
    )


def today_status(
    staff: dict, on_leave: list[dict], logged: dict, signed_in: set[str], today
) -> dict:
    """Today's ring: on leave all day, on a half day, logged time, not logged yet; and who
    is present: everyone listed who signed in to the hub today and isn't on leave all day.
    Not present is everyone else who isn't on leave, an employee without a hub account
    included (`has_account` false), since they can't sign in."""
    away = {r["user"] for r in on_leave if not r["half_day"]}
    half = {r["user"] for r in on_leave if r["half_day"]}
    listed = set(staff)
    logged_in = {u for u in logged if u in listed and u not in away}
    others = listed - away - half - logged_in
    present = (listed & signed_in) - away
    return {
        "present": len(present),
        "present_people": people_list(staff, present, half),
        "not_present_people": people_list(staff, listed - present - away - half),
        "on_leave": len(away),
        "half_day": len(half),
        "logged": len(logged_in),
        "not_logged": len(others),
        "people_on_leave": on_leave,
        "not_logged_people": sorted(
            (
                {
                    "user": u,
                    "name": staff[u]["name"],
                    "department": staff[u]["department"] or staff[u]["team"],
                }
                for u in others
                if not u.startswith("employee:")
            ),
            key=lambda p: p["name"],
        ),
    }


def people_list(
    staff: dict, users: set[str], half: set[str] = frozenset()
) -> list[dict]:
    """`users` by name, each with their department, whether they are on a half day, and
    whether they have a hub account (a staff key of `employee:<id>` has none)."""
    return sorted(
        (
            {
                "user": u,
                "name": staff[u]["name"],
                "department": staff[u]["department"] or staff[u]["team"],
                "half_day": u in half,
                "has_account": not u.startswith("employee:"),
            }
            for u in users
        ),
        key=lambda p: p["name"],
    )


def leave_overview(staff: dict, month: HrMonth, erp: dict | None, today) -> dict:
    """The month's leave by type and department, everyone's days and balances (when the
    ERP site sends them), and who is away in the next 30 days."""
    by_type, by_department = defaultdict(float), defaultdict(float)
    for user, leaves in month.leaves.items():
        person = staff.get(user) or {}
        for leave in leaves:
            by_type[leave["leave_type"] or _("Leave")] += leave["days"]
            by_department[person.get("team") or _("No department")] += leave["days"]
    people = [
        {
            k: r[k]
            for k in ("user", "name", "department", "days", "instances", "balance")
        }
        for r in month.leave_rows(staff, erp, everyone=True)
    ]
    return {
        "days": tidy(sum(by_type.values())),
        "people": len([p for p in people if p["days"]]),
        "by_type": ranked(by_type),
        "by_department": ranked(by_department),
        "per_person": people,
        "upcoming": upcoming_leave(staff, today),
        "balances_from_erp": "leave_balances" in usable(erp),
    }


def ranked(totals: dict) -> list[dict]:
    return sorted(
        ({"label": k, "days": tidy(v)} for k, v in totals.items() if v),
        key=lambda r: (-r["days"], r["label"]),
    )


def upcoming_leave(staff: dict, today) -> list[dict]:
    """Leave starting after today, within UPCOMING_DAYS, in the order it starts."""
    rows = frappe.get_all(
        "HD Leave",
        filters={
            "from_date": (
                "between",
                [add_days(today, 1), add_days(today, UPCOMING_DAYS)],
            )
        },
        fields=[
            "user",
            "employee_name",
            "leave_type",
            "from_date",
            "to_date",
            "half_day",
        ],
        order_by="from_date asc, employee_name asc",
    )
    out = []
    # only the people listed: the ERP site's Employee permissions decide who they are
    for leave in (leave for leave in rows if leave.user in staff):
        person = staff[leave.user]
        days = sum(
            1
            for i in range(date_diff(leave.to_date, leave.from_date) + 1)
            if max_hours(add_days(leave.from_date, i))
        )
        out.append(
            {
                "user": leave.user,
                "name": person.get("name") or leave.employee_name or leave.user,
                "department": person.get("department") or person.get("team"),
                "leave_type": leave.leave_type,
                "from_date": str(leave.from_date),
                "to_date": str(leave.to_date),
                "days": 0.5 if cint(leave.half_day) and days == 1 else days,
                "starts_in": date_diff(leave.from_date, today),
            }
        )
    return out


def department_rows(
    rows: list[dict], staff: dict, on_leave: list[dict], logged: dict
) -> list[dict]:
    """Timesheets and scores per department (else team) this month, with its people."""
    away = {r["user"] for r in on_leave}
    groups = defaultdict(list)
    for r in rows:
        groups[(staff.get(r["user"]) or {}).get("team") or _("No department")].append(r)
    out = []
    for name, people in groups.items():
        hours = sum(flt(p["hours"]) for p in people)
        available = sum(flt(p["available_hours"]) for p in people)
        scored = [p["score"] for p in people if p["score"] is not None]
        compliance = [
            p["compliance_pct"] for p in people if p["compliance_pct"] is not None
        ]
        out.append(
            {
                "department": name,
                "people": len(people),
                "hours": tidy(hours),
                "available_hours": tidy(available),
                "utilization_pct": round(hours * 100 / available)
                if available
                else None,
                "compliance_pct": round(sum(compliance) / len(compliance))
                if compliance
                else None,
                "score": round(sum(scored) / len(scored)) if scored else None,
                "overtime": tidy(sum(flt(p["overtime"]) for p in people)),
                "on_leave_today": sum(1 for p in people if p["user"] in away),
                "logged_today": sum(1 for p in people if p["user"] in logged),
                "levels": level_counts(people),
                "members": sorted(
                    (member(p, logged) for p in people),
                    key=lambda m: (-(m["score"] or -1), m["name"]),
                ),
            }
        )
    return sorted(out, key=lambda d: (-d["people"], d["department"]))


def member(row: dict, logged: dict) -> dict:
    """A person's month, without their salary."""
    return {
        "user": row["user"],
        "name": row["name"],
        "designation": row.get("designation"),
        "hours": row["hours"],
        "available_hours": row["available_hours"],
        "utilization_pct": row["utilization_pct"],
        "compliance_pct": row["compliance_pct"],
        "score": row["score"],
        "level": row["level"],
        "leave_days": row["leave_days"],
        "overtime": row["overtime"],
        "completed": row["completed"],
        "assigned": row["assigned"],
        "overdue": row["overdue"],
        "today": logged.get(row["user"], 0),
    }


def level_counts(rows: list[dict]) -> dict:
    counts = dict.fromkeys(LEVELS, 0)
    counts["Not rated"] = 0
    for r in rows:
        counts[r["level"] if r["score"] is not None else "Not rated"] += 1
    return counts


def performance(rows: list[dict]) -> dict:
    scored = [r["score"] for r in rows if r["score"] is not None]
    return {
        "score": round(sum(scored) / len(scored)) if scored else None,
        "rated": len(scored),
        "levels": level_counts(rows),
        **highlights(rows),
    }


# --- work anniversaries -------------------------------------------------------------


def anniversary_on(joined, today) -> date | None:
    """The next anniversary of `joined` on or after `today` (29 February on the 28th in
    other years); None before the first full year."""
    joined, today = getdate(joined), getdate(today)
    for year in (today.year, today.year + 1):
        day = (
            28
            if (joined.month, joined.day) == (2, 29) and not leap(year)
            else joined.day
        )
        when = date(year, joined.month, day)
        if when >= today:
            return when if year > joined.year else None
    return None


def leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def anniversary_rows(employees: list[dict], today, within: int) -> list[dict]:
    """Employees whose work anniversary falls in the next `within` days (today included)."""
    out = []
    for e in employees:
        if not e.get("date_of_joining"):
            continue
        when = anniversary_on(e["date_of_joining"], today)
        if not when or date_diff(when, today) > within:
            continue
        out.append(
            {
                "employee": e.get("employee") or e.get("name"),
                "user": e.get("user") or e.get("user_id"),
                "name": e.get("employee_name") or e.get("employee") or e.get("name"),
                "first_name": e.get("first_name"),
                # where the employee's own wish goes (`wish`)
                "email": e.get("prefered_email")
                or e.get("company_email")
                or e.get("user_id"),
                "department": e.get("department"),
                "designation": e.get("designation"),
                "company": e.get("company"),
                "date_of_joining": str(getdate(e["date_of_joining"])),
                "date": str(when),
                "years": when.year - getdate(e["date_of_joining"]).year,
                "in_days": date_diff(when, today),
            }
        )
    return sorted(out, key=lambda r: (r["in_days"], r["name"]))


def anniversaries(records: list[dict] | None, today) -> dict:
    """Today's and the next 30 days' work anniversaries, from the Employee records'
    joining dates; why there are none when the records don't say."""
    if records is None:
        return {
            "available": False,
            "reason": _("No Employee records to read joining dates from."),
            "rows": [],
        }
    if not any(e.get("date_of_joining") for e in records):
        return {
            "available": False,
            "reason": _("The Employee records have no joining dates."),
            "rows": [],
        }
    return {
        "available": True,
        "reason": None,
        "rows": anniversary_rows(records, today, UPCOMING_DAYS),
    }


def hr_users(roles: tuple = HR_ROLES) -> list[str]:
    """Enabled users with any of `roles` (HR Manager or HR User): the people told about
    anniversaries."""
    has_role = frappe.qb.DocType("Has Role")
    user = frappe.qb.DocType("User")
    return sorted(
        set(
            frappe.qb.from_(has_role)
            .join(user)
            .on(user.name == has_role.parent)
            .select(has_role.parent)
            .where(
                (has_role.parenttype == "User")
                & has_role.role.isin(roles)
                & (user.enabled == 1)
            )
            .run(pluck=True)
        )
    )


def notify_work_anniversaries():
    """Daily: each HR person gets a notice (the bell, and their phone with push on) for
    every employee whose work anniversary is today, and each HR Manager one some days
    ahead (Settings → Recruitment emails, a week unless changed; asked for on 2026-12-18
    and 2026-12-27), so there is time to plan; both are emailed with the wording set
    there. The employee can be wished on the day too, when that is switched on. Joining
    dates are the ERP site's Employee records, read through the CRM connection as the
    leave sync reads them."""
    if not frappe.db.get_single_value("HD CRM Settings", "enabled"):
        return
    settings = frappe.get_doc(recruitment_emails.SETTINGS)
    recipients = hr_users()
    managers = hr_users(("HR Manager",))
    if not (recipients or cint(settings.wish_employees)):
        return
    try:
        employees = CRMClient.from_settings().get_list(
            "Employee",
            [
                "name",
                "employee_name",
                "first_name",
                "user_id",
                "company_email",
                "prefered_email",
                "company",
                "department",
                "designation",
                "date_of_joining",
            ],
            [["status", "=", "Active"]],
        )
    except CRMError as e:
        frappe.log_error(f"Work anniversaries: {e}", "HR dashboard")
        return
    today = getdate(nowdate())
    ahead = cint(settings.remind_hr_days)
    for row in anniversary_rows(employees, today, ahead):
        if row["in_days"] == 0:
            for user in recipients:
                send_notice(user, row, NOTICE_PREFIX, settings)
            wish(row, settings)
        else:
            # within the days ahead: a day the job missed still gets its notice, once
            for user in managers:
                send_notice(user, row, SOON_PREFIX, settings)


def send_notice(user: str, row: dict, prefix: str, settings):
    """One notice a year per person and anniversary: today's (NOTICE_PREFIX) or the days
    ahead's (SOON_PREFIX), in the bell, by chat when it is on and on the phone, and by
    email with the wording of Settings → Recruitment emails."""
    key = f"{prefix}:{row['employee']}:{getdate(row['date']).year}"
    if frappe.db.exists("HD Notification", {"user_to": user, "dedupe_key": key}):
        return
    where = f" ({row['department']})" if row.get("department") else ""
    years = years_text(row["years"])
    joined = frappe.format(row["date_of_joining"], "Date")
    if prefix == NOTICE_PREFIX:
        message = _("{0}{1} completes {2} at work today: joined {3}.").format(
            row["name"], where, years, joined
        )
    else:
        message = _("{0}{1} completes {2} at work in {3}, on {4}: joined {5}.").format(
            row["name"],
            where,
            years,
            days_text(row["in_days"]),
            getdate(row["date"]).strftime("%a %d %b"),
            joined,
        )
    # the Employee is the ERP site's, so its name isn't checked against the hub's; its
    # email is the one below, so the notice's own goes only as a chat message
    notice = new_notification(
        user,
        "Employee",
        row["employee"],
        message,
        DASHBOARD_LINK,
        dedupe_key=key,
        ignore_links=True,
        chat_or_email=chat_is_on(),
    )
    if notice and is_email_notifications_enabled(user):
        kind = "anniversary_today" if prefix == NOTICE_PREFIX else "anniversary_soon"
        values = anniversary_values(row)
        values.update(
            days_left=days_text(row["in_days"]),
            dashboard_link=helpdesk_url(DASHBOARD_LINK),
        )
        email_about_anniversary(settings, kind, user, values)


def wish(row: dict, settings):
    """The employee's own email on the day, when Settings → Recruitment emails says so:
    to their preferred email, else their company one, else their user's. Once a day, as
    the job may run again."""
    address = row.get("email")
    if not (cint(settings.wish_employees) and address):
        return
    key = f"{WISH_PREFIX}:{row['employee']}:{row['date']}"
    if frappe.cache.get_value(key, expires=True):
        return
    frappe.cache.set_value(key, 1, expires_in_sec=2 * 24 * 3600)
    email_about_anniversary(
        settings, "anniversary_wish", address, anniversary_values(row)
    )


def anniversary_values(row: dict) -> dict:
    """What the anniversary emails fill in about the employee."""
    return {
        "employee_name": row["name"],
        "first_name": row.get("first_name") or row["name"].split(" ")[0],
        "years": years_text(row["years"]),
        "department": row.get("department") or "—",
        "designation": row.get("designation") or "—",
        "joined_on": recruitment_emails.date_text(getdate(row["date_of_joining"])),
        "anniversary_date": recruitment_emails.date_text(getdate(row["date"])),
        "company_name": row.get("company") or brand_name(),
    }


def email_about_anniversary(settings, kind: str, address: str, values: dict):
    try:
        recruitment_emails.send(settings, kind, [address], values)
    except frappe.OutgoingEmailError:
        # no sending account yet; the notice is still in the bell
        frappe.log_error(
            f"Work anniversary email not sent to {address}", "HR dashboard"
        )


def years_text(years: int) -> str:
    return _("1 year") if years == 1 else _("{0} years").format(years)


def days_text(days: int) -> str:
    return _("1 day") if days == 1 else _("{0} days").format(days)


def ensure_roles():
    """HR Manager and HR User, created on migrate so they can be given: they see the HR
    pages and get the anniversary notices."""
    for role in HR_ROLES:
        if frappe.db.exists("Role", role):
            continue
        frappe.get_doc(
            {
                "doctype": "Role",
                "role_name": role,
                "desk_access": 1,
                "home_page": "/helpdesk" + DASHBOARD_LINK,
            }
        ).insert(ignore_permissions=True)


# --- the ERP parts: read from HRMS on the ERP site ----------------------------------

PARTS = (
    "recruitment",
    "payroll",
    "appraisals",
    "leave_requests",
    *hr_steps.READERS,
)


@frappe.whitelist()
def get_part(part: str) -> dict:
    """One of PARTS, read from the ERP site as its API user (kept a few minutes);
    {"error": why} when it can't be read. Payroll only for someone the ERP site lets see
    salaries."""
    require_access(*HR_PAGES)
    if part not in PARTS:
        frappe.throw(_("Unknown part: {0}").format(part))
    if part == "payroll" and not salary_access():
        return {
            "restricted": True,
            "error": _(
                "Payroll is for HR Managers: the ERP site decides who sees salaries."
            ),
        }
    key = cache_key(part)
    cached = frappe.cache.get_value(key, expires=True)
    if cached is not None:
        return cached
    try:
        answer = READERS[part](HrSite(), getdate(nowdate()))
        # the step pages open each record on the ERP site
        answer["erp_url"] = crm_client().base
    except ERP_ERRORS as e:
        return {"error": erp_error(e)}
    frappe.cache.set_value(key, answer, expires_in_sec=CACHE_SECONDS)
    return answer


# what reading HRMS on the ERP site can raise when it can't be read
ERP_ERRORS = (LeadsError, CRMError)


def erp_error(e: Exception) -> str:
    """What an HR page says for one of ERP_ERRORS. `call` has already shown a Leads error
    as a message, which the page's own wording replaces."""
    if isinstance(e, LeadsError):
        frappe.clear_last_message()
    if isinstance(e, LeadsNotDeployedError):
        return not_deployed_message()
    return str(e)


def cache_key(part: str, user: str | None = None) -> str:
    """Per person and division: the ERP site answers each person what their own
    permissions there let them read."""
    from helpdesk.divisions import active_division

    return (
        f"hr_dashboard:{part}:{active_division() or ''}:{user or frappe.session.user}"
    )


def remember_salary_access(erp: dict | None) -> bool:
    """The ERP site's word on whether the person may see salaries, kept for the payroll
    part (which reads as the API user) so it needn't ask again. Only an answer is kept: an
    ERP site that failed or is too old to say would otherwise hide payroll until it expires."""
    answer = usable(erp)
    allowed = bool((answer.get("access") or {}).get("salaries"))
    if answer:
        frappe.cache.set_value(salary_key(), allowed, expires_in_sec=CACHE_SECONDS * 2)
    return allowed


def salary_key() -> str:
    """Per division, like the parts: a person may see salaries on one ERP site only."""
    return salary_key_of(frappe.session.user)


def salary_key_of(user: str) -> str:
    return cache_key("salaries", user)


def salary_access() -> bool:
    # expires=True: a miss kept in the request's local cache would hide the answer
    # remembered just below, and refuse someone the ERP site lets see salaries
    allowed = frappe.cache.get_value(salary_key(), expires=True)
    if allowed is None:
        today = getdate(nowdate())
        return remember_salary_access(
            erp_data(get_first_day(today), get_last_day(today), [])
        )
    return bool(allowed)


class HrSite:
    """Reads HRMS doctypes through TBO Smart's hub_hr.get_hr_rows as the signed-in person,
    so the ERP site's own permissions decide what they see. It answers only the asked
    fields the site has (they differ between HRMS versions); a field it hasn't reads None."""

    def __init__(self):
        self.missing: list[str] = []

    def rows(self, doctype: str, wanted: list[str], filters=None) -> list[dict] | None:
        """The rows, or None when the site has no such doctype (HRMS not installed)."""
        answer = call(
            "get_hr_rows",
            api=HR_API,
            permission_message=_(
                "The ERP site didn't allow this: it needs HR Manager, HR User or "
                "System Manager there."
            ),
            doctype=doctype,
            fields=frappe.as_json(wanted),
            filters=frappe.as_json(filters or []),
        )
        if answer.get("missing"):
            self.missing.append(doctype)
            return None
        return [{f: row.get(f) for f in wanted} for row in answer.get("rows") or []]


def recruitment(site: HrSite, today) -> dict:
    """Open vacancies with their applicants, interviews in the last week and the next
    month, and offers of the last two months."""
    openings = site.rows(
        "Job Opening",
        [
            "name",
            "job_title",
            "designation",
            "department",
            "status",
            "planned_vacancies",
            "posted_on",
            "closes_on",
            "location",
            "employment_type",
        ],
        [["status", "=", "Open"]],
    )
    if openings is None:
        return {
            "missing": _(
                "HRMS isn't installed on the ERP site, so it has no Job Openings."
            )
        }
    openings = [o for o in openings if o["status"] == "Open"]
    names = [o["name"] for o in openings]
    applicants = []
    if names:
        applicants = (
            site.rows(
                "Job Applicant",
                ["name", "applicant_name", "job_title", "status", "creation", "source"],
                [["job_title", "in", names]],
            )
            or []
        )
    applicants = [a for a in applicants if a["job_title"] in names]
    applicant_names = {a["name"]: a["applicant_name"] for a in applicants}
    interviews = (
        site.rows(
            "Interview",
            [
                "name",
                "job_applicant",
                "job_opening",
                "interview_round",
                "designation",
                "scheduled_on",
                "from_time",
                "to_time",
                "status",
            ],
            [["scheduled_on", ">=", str(add_days(today, -7))]],
        )
        or []
    )
    offers = (
        site.rows(
            "Job Offer",
            [
                "name",
                "job_applicant",
                "applicant_name",
                "designation",
                "status",
                "offer_date",
            ],
            [["offer_date", ">=", str(add_days(today, -60))]],
        )
        or []
    )
    by_opening = defaultdict(lambda: defaultdict(int))
    for a in applicants:
        by_opening[a["job_title"]][a["status"] or "Open"] += 1
    pipeline = defaultdict(int)
    for a in applicants:
        pipeline[a["status"] or "Open"] += 1
    interviews = [
        i
        for i in interviews
        if i["scheduled_on"] and str(i["scheduled_on"]) >= str(add_days(today, -7))
    ]
    for i in interviews:
        i["applicant_name"] = (
            applicant_names.get(i["job_applicant"]) or i["job_applicant"]
        )
        i["scheduled_on"] = str(i["scheduled_on"])
        for t in ("from_time", "to_time"):
            i[t] = hhmm(i[t])
    upcoming = sorted(
        (
            i
            for i in interviews
            if i["scheduled_on"] >= str(today)
            and i["status"] in ("Pending", "Scheduled", None)
        ),
        key=lambda i: (i["scheduled_on"], i["from_time"] or ""),
    )
    week_end = str(add_days(today, 7))
    offers = [
        o
        for o in offers
        if o["offer_date"] and str(o["offer_date"]) >= str(add_days(today, -60))
    ]
    for o in offers:
        o["offer_date"] = str(o["offer_date"])
    return {
        "openings": sorted(
            (
                {
                    **o,
                    "posted_on": str(o["posted_on"]) if o["posted_on"] else None,
                    "closes_on": str(o["closes_on"]) if o["closes_on"] else None,
                    "vacancies": cint(o["planned_vacancies"]) or None,
                    "applicants": sum(by_opening[o["name"]].values()),
                    "by_status": dict(by_opening[o["name"]]),
                    "days_open": date_diff(today, o["posted_on"])
                    if o["posted_on"]
                    else None,
                }
                for o in openings
            ),
            key=lambda o: (o["closes_on"] or "9999", o["job_title"] or ""),
        ),
        "pipeline": dict(pipeline),
        "upcoming_interviews": upcoming[:20],
        "recent_results": sorted(
            (
                i
                for i in interviews
                if i["scheduled_on"] < str(today)
                or i["status"] in ("Cleared", "Rejected", "Under Review")
            ),
            key=lambda i: i["scheduled_on"],
            reverse=True,
        )[:10],
        "offers": sorted(offers, key=lambda o: o["offer_date"], reverse=True)[:10],
        "totals": {
            "openings": len(openings),
            "vacancies": sum(cint(o["planned_vacancies"]) for o in openings),
            "applicants": len(applicants),
            "interviews_this_week": sum(
                1 for i in upcoming if i["scheduled_on"] <= week_end
            ),
            "interviews_upcoming": len(upcoming),
            "offers_waiting": sum(
                1 for o in offers if o["status"] == "Awaiting Response"
            ),
            "offers_accepted": sum(1 for o in offers if o["status"] == "Accepted"),
        },
    }


def hhmm(value) -> str | None:
    """A Time field ("9:30:00", or a duration from the API) as "09:30"."""
    if not value:
        return None
    hours, _sep, rest = str(value).partition(":")
    try:
        return f"{int(hours):02d}:{rest[:2] or '00'}"
    except ValueError:
        return None


def payroll(site: HrSite, today) -> dict:
    """The latest pay period's salary slips (this month's, else the last with any):
    gross, deductions and net, by department, against the period before; the net pay of
    the last six periods, and this month's additional salary entries."""
    since = get_first_day(add_months(today, -(PAY_PERIODS - 1)))
    slips = site.rows(
        "Salary Slip",
        [
            "name",
            "employee",
            "employee_name",
            "department",
            "start_date",
            "end_date",
            "gross_pay",
            "total_deduction",
            "net_pay",
            "status",
            "docstatus",
            "currency",
        ],
        [["start_date", ">=", str(since)], ["docstatus", "<", 2]],
    )
    if slips is None:
        return {
            "missing": _(
                "HRMS isn't installed on the ERP site, so it has no salary slips."
            )
        }
    slips = [
        s
        for s in slips
        if cint(s["docstatus"]) < 2
        and s["start_date"]
        and str(s["start_date"]) >= str(since)
    ]
    periods = sorted({str(s["start_date"]) for s in slips}, reverse=True)
    additional = additional_salary(site, today)
    if not periods:
        return {"period": None, "currency": None, "additional": additional}
    current = [s for s in slips if str(s["start_date"]) == periods[0]]
    before = [
        s for s in slips if len(periods) > 1 and str(s["start_date"]) == periods[1]
    ]
    by_department = defaultdict(lambda: {"people": 0, "gross": 0.0, "net": 0.0})
    for s in current:
        d = by_department[s["department"] or _("No department")]
        d["people"] += 1
        d["gross"] += flt(s["gross_pay"])
        d["net"] += flt(s["net_pay"])
    return {
        "currency": next((s["currency"] for s in current if s["currency"]), None),
        "period": {
            "start": periods[0],
            "end": str(max(getdate(s["end_date"]) for s in current if s["end_date"]))
            if any(s["end_date"] for s in current)
            else None,
            "slips": len(current),
            "submitted": sum(1 for s in current if cint(s["docstatus"]) == 1),
            "draft": sum(1 for s in current if cint(s["docstatus"]) == 0),
            **totals(current),
        },
        "previous": {"start": periods[1], "slips": len(before), **totals(before)}
        if before
        else None,
        "history": [
            {
                "start": start,
                "net": totals([s for s in slips if str(s["start_date"]) == start])[
                    "net"
                ],
            }
            for start in reversed(periods[:PAY_PERIODS])
        ],
        "additional": additional,
        "by_department": sorted(
            (
                {
                    "department": k,
                    **{
                        f: round(v, 2) if isinstance(v, float) else v
                        for f, v in d.items()
                    },
                }
                for k, d in by_department.items()
            ),
            key=lambda d: -d["gross"],
        ),
    }


def additional_salary(site: HrSite, today) -> int | None:
    """Additional Salary entries (bonuses, arrears) for this month's payroll, not
    cancelled; None when the site has none of them."""
    first, last = get_first_day(today), get_last_day(today)
    rows = site.rows(
        "Additional Salary",
        ["name", "payroll_date", "docstatus"],
        [["payroll_date", "between", [str(first), str(last)]], ["docstatus", "<", 2]],
    )
    if rows is None:
        return None
    return sum(
        1
        for r in rows
        if cint(r["docstatus"]) < 2
        and r["payroll_date"]
        and first <= getdate(r["payroll_date"]) <= last
    )


def totals(slips: list[dict]) -> dict:
    return {
        "gross": round(sum(flt(s["gross_pay"]) for s in slips), 2),
        "deductions": round(sum(flt(s["total_deduction"]) for s in slips), 2),
        "net": round(sum(flt(s["net_pay"]) for s in slips), 2),
    }


def appraisals(site: HrSite, today) -> dict:
    """The appraisal cycle under way (else the latest): each appraisal's status and final
    score, and the averages by department; with the goals past their end date and the
    performance feedback still in draft."""
    cycles = site.rows(
        "Appraisal Cycle",
        ["name", "cycle_name", "start_date", "end_date", "status"],
    )
    if cycles is None:
        return {
            "missing": _(
                "HRMS on the ERP site has no appraisal cycles (HRMS 15 or later)."
            )
        }
    follow_up = goals_and_feedback(site, today)
    if not cycles:
        return {"cycle": None, **follow_up}
    cycle = sorted(
        cycles,
        key=lambda c: (c["status"] == "In Progress", str(c["start_date"] or "")),
        reverse=True,
    )[0]
    rows = (
        site.rows(
            "Appraisal",
            [
                "name",
                "employee",
                "employee_name",
                "department",
                "designation",
                "appraisal_cycle",
                "status",
                "final_score",
                "self_score",
                "docstatus",
            ],
            [["appraisal_cycle", "=", cycle["name"]]],
        )
        or []
    )
    rows = [
        r
        for r in rows
        if r["appraisal_cycle"] == cycle["name"] and cint(r["docstatus"]) < 2
    ]
    by_status = defaultdict(int)
    departments = defaultdict(list)
    for r in rows:
        by_status[r["status"] or "Draft"] += 1
        if r["final_score"] is not None and flt(r["final_score"]):
            departments[r["department"] or _("No department")].append(
                flt(r["final_score"])
            )
    scores = [s for v in departments.values() for s in v]
    return {
        "cycle": {
            "name": cycle["name"],
            "title": cycle["cycle_name"] or cycle["name"],
            "start_date": str(cycle["start_date"]) if cycle["start_date"] else None,
            "end_date": str(cycle["end_date"]) if cycle["end_date"] else None,
            "status": cycle["status"],
        },
        "count": len(rows),
        "in_progress": sum(1 for r in rows if cint(r["docstatus"]) == 0),
        "self_due": sum(
            1 for r in rows if cint(r["docstatus"]) == 0 and not flt(r["self_score"])
        ),
        **follow_up,
        "by_status": dict(by_status),
        "average": round(sum(scores) / len(scores), 2) if scores else None,
        "by_department": sorted(
            (
                {"department": k, "average": round(sum(v) / len(v), 2), "rated": len(v)}
                for k, v in departments.items()
            ),
            key=lambda d: -d["average"],
        ),
        "rows": sorted(
            (
                {
                    k: r[k]
                    for k in (
                        "employee",
                        "employee_name",
                        "department",
                        "designation",
                        "status",
                        "final_score",
                    )
                }
                for r in rows
            ),
            key=lambda r: (-(flt(r["final_score"]) or 0), r["employee_name"] or ""),
        ),
    }


def goals_and_feedback(site: HrSite, today) -> dict:
    """Goals still open past their end date, and performance feedback not submitted;
    None for either when the site has no such doctype."""
    goals = site.rows(
        "Goal",
        ["name", "status", "end_date", "is_group"],
        [["status", "not in", list(OPEN_GOAL_DONE)], ["end_date", "<", str(today)]],
    )
    feedback = site.rows(
        "Employee Performance Feedback", ["name", "docstatus"], [["docstatus", "=", 0]]
    )
    return {
        "goals_off_track": None
        if goals is None
        else sum(
            1
            for g in goals
            if not cint(g["is_group"])
            and g["status"] not in OPEN_GOAL_DONE
            and g["end_date"]
            and getdate(g["end_date"]) < today
        ),
        "feedback_open": None
        if feedback is None
        else sum(1 for f in feedback if cint(f["docstatus"]) == 0),
    }


def leave_requests(site: HrSite, today) -> dict:
    """Leave applications waiting for approval, in the order they start; no reasons."""
    rows = site.rows(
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
            "status",
            "posting_date",
            "docstatus",
        ],
        [["status", "=", "Open"], ["docstatus", "=", 0]],
    )
    if rows is None:
        return {
            "missing": _(
                "HRMS isn't installed on the ERP site, so it has no leave applications."
            )
        }
    rows = [r for r in rows if r["status"] == "Open" and cint(r["docstatus"]) == 0]
    return {
        "rows": sorted(
            (
                {
                    **{
                        k: r[k]
                        for k in (
                            "name",
                            "employee",
                            "employee_name",
                            "department",
                            "leave_type",
                            "half_day",
                        )
                    },
                    "from_date": str(r["from_date"]),
                    "to_date": str(r["to_date"]),
                    "days": tidy(flt(r["total_leave_days"])),
                    "posting_date": str(r["posting_date"])
                    if r["posting_date"]
                    else None,
                    "waiting_days": date_diff(today, r["posting_date"])
                    if r["posting_date"]
                    else None,
                }
                for r in rows
            ),
            key=lambda r: r["from_date"],
        )
    }


READERS = {
    "recruitment": recruitment,
    "payroll": payroll,
    "appraisals": appraisals,
    "leave_requests": leave_requests,
    **hr_steps.READERS,
}


def not_deployed_message() -> str:
    """What an HR page says when the ERP site's TBO Smart lacks the hub HR call it made,
    instead of the Leads wording `call` gives."""
    return _("The ERP site needs the latest TBO Smart for the HR pages.")
