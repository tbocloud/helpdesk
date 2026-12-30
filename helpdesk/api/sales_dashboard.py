"""The sales dashboards (docs/sales-dashboard.md): a salesperson's own day (Sales → Dashboard)
and the team's (Sales → Team dashboard). Every figure is read live from the ERP site through
the Leads proxies; nothing is stored here. Each page is one request that reads its parts one
after another, as the Leads Overview does: the hub and the ERP site share one worker pool,
so parallel requests would wait on each other (docs/leads.md, "How the Overview loads")."""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, flt, get_last_day, getdate, today

from helpdesk.api import call_batches, leads
from helpdesk.company_roles import ticked
from helpdesk.content_team import manages_sales, only_sales_team
from helpdesk.divisions import company_people
from helpdesk.integrations.crm.leads import LeadsError, call_if_deployed, require_leads
from helpdesk.utils import only_active

TEAM_PERIODS = (
    "today",
    "week",
    "month",
    "last_week",
    "last_month",
    "quarter",
    "year",
    "custom",
)
# the periods the ERP site doesn't name: read as a custom range of their dates
RANGE_PERIODS = ("last_week", "last_month", "quarter", "year", "custom")
# the longest range picked by hand: a year
MAX_RANGE_DAYS = 366
# a day that has ended no longer changes, so its calls are kept for an hour
CLOSED_DAY_TTL = 3600
FOLLOW_UP_ROWS = 3


@frappe.whitelist()
def get_my_dashboard(fresh: int | str = 0, month: str | None = None) -> dict:
    """The signed-in person's own figures: `calls` (Today's calls, never cached), `month`
    (their own leads this month: totals, pipeline, the AI's plan), `week` (called and
    contacted each day since Monday), `follow_ups` (counts and the first few due), `previous`
    (their own totals for the same days of the month before) and `money` (what their won
    deals have paid and what is still to collect). Each
    part is optional: one that fails is null with its message in `errors`. `month` ("YYYY-MM",
    a month before this one) reads `month` for that month instead; the rest stay today's."""
    require_leads()
    month = past_month(month)
    if manages_sales() and not ticked("sales-dashboard"):
        frappe.throw(
            _(
                "The Dashboard is a salesperson's own day. Sales Heads and Sales Managers follow the team on the Team dashboard."
            ),
            frappe.PermissionError,
        )
    user = frappe.session.user
    page = {
        "calls": None,
        "month": None,
        "week": None,
        "follow_ups": None,
        "previous": None,
        "money": None,
    }
    page["errors"] = read_parts(
        page,
        (
            ("calls", call_batches.get_my_calls),
            ("month", lambda: own_month(user, fresh, month)),
            ("week", lambda: week_calls(user, fresh, own=True)),
            ("follow_ups", lambda: own_follow_ups(user, fresh)),
            (
                "previous",
                lambda: previous_totals("month", month, user, fresh, with_money=True),
            ),
            ("money", lambda: team_money(team_when("month", month), user, fresh)),
        ),
    )
    page["picked_month"] = month
    return page


@frappe.whitelist()
def get_team_dashboard(
    period: str = "today",
    owner: str | None = None,
    fresh: int | str = 0,
    department: str | None = None,
    source: str | None = None,
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict:
    """The team's figures for `period` (today, week, month, last_week, last_month, quarter,
    year, or custom from `from_date` to `to_date`; with month, `month`, "YYYY-MM", is the
    month picked: a past one whole), everyone's or one person's:
    `overview` (the Leads Overview's totals, pipeline, funnel, AI counts and each person's
    leads), `sales_users` (whom the person picker offers: the active company's
    enabled Sales Users on the ERP site),
    `people` (each salesperson's calls in the period), `week` (each one's calls per
    day since Monday), `handed_out` (today's call batches by slot), `previous` (the same
    days of the period before, with what was invoiced in them), `revenue` (each
    salesperson's invoiced value, everyone's view only) and `money` (invoiced, collected
    and still to collect). Revenue is what was invoiced, never the won value (the owner,
    2026-12-21). `department` and `source` keep every figure to the leads of that lead
    department and lead source; the batches handed out follow the department only (they
    aren't counted per lead), and the money and revenue aren't read at all (the ERP site
    doesn't count money per department or source). The overview is
    required; the rest are optional, with their messages in `errors`. Not for BDs."""
    require_leads()
    leads.refuse_team("sales-team-dashboard")
    if period not in TEAM_PERIODS:
        frappe.throw(_("Pick a period."))
    month = past_month(month) if period == "month" else None
    dates = (from_date, to_date) if period == "custom" else (None, None)
    when = team_when(period, month, *dates)
    owner = owner or None
    narrow = {"department": department or None, "source": source or None}
    overview = team_overview(when, owner, fresh, **narrow)
    page = {
        "period": period,
        "month": month,
        "overview": overview,
        "sales_users": None,
        "people": None,
        "week": None,
        "handed_out": None,
        "previous": None,
        "revenue": None,
        "money": None,
    }
    parts = [
        ("sales_users", lambda: erp_sales_users(owner, fresh)),
        ("people", lambda: team_calls(when, owner, fresh, **narrow)),
        ("week", lambda: week_calls(owner, fresh, **narrow)),
        ("handed_out", lambda: handed_out_today(narrow["department"])),
        (
            "previous",
            lambda: previous_totals(
                period, month, owner, fresh, *dates, **narrow, with_money=True
            ),
        ),
    ]
    if not any(narrow.values()):
        parts.append(("money", lambda: team_money(when, owner, fresh)))
        if not owner:
            parts.append(("revenue", lambda: invoiced_by_person(when, overview, fresh)))
    page["errors"] = read_parts(page, parts)
    # the picker offers the active company's people; cut only here, as the revenue above
    # counts whoever invoiced in the company, a member of it or not
    overview["people"] = company_people(overview["people"], keep=(owner,))
    return page


def read_parts(page: dict, parts) -> dict:
    """Fills `page` with each part's answer; a part the ERP site refuses stays null and
    its message is returned by part, for the card's own error state."""
    errors = {}
    for part, read in parts:
        try:
            page[part] = read()
        except LeadsError as e:
            # frappe.throw queued the message for a toast; the card shows it in place
            frappe.clear_last_message()
            errors[part] = str(e)
    return errors


def own_month(user: str, fresh, month: str | None = None) -> dict:
    """The person's own leads this month (or `month`, a past one), as the ERP site's overview
    counts them."""
    overview = leads.read_overview(*team_when("month", month), user, fresh)
    ai = overview.get("ai") or {}
    return {
        "from_date": overview.get("from_date"),
        "to_date": overview.get("to_date"),
        "totals": overview.get("totals") or {},
        "pipeline": overview.get("pipeline") or [],
        "plan": ((ai.get("plan") or {}).get("rows") or []) if ai.get("enabled") else [],
    }


def own_follow_ups(user: str, fresh) -> dict:
    """How many of the person's follow-ups are due when, and the first few to make."""
    counts = leads.get_follow_up_counts(owner=user, fresh=fresh)
    rows = leads.list_leads(view="follow_up", owner=user, page_length=FOLLOW_UP_ROWS)
    return {
        "counts": counts,
        "rows": rows.get("rows") or [],
        "total": cint(rows.get("total")),
    }


def team_overview(
    when: tuple, owner: str | None, fresh, department=None, source=None
) -> dict:
    """The Overview's figures for the period, with its people cut to the sales team."""
    overview = leads.read_overview(
        *when, owner, fresh, source=source, department=department
    )
    ai = overview.get("ai") or {}
    people, _empty = only_sales_team(overview.get("people") or [], keep=(owner,))
    by_owner, _empty = only_sales_team(overview.get("by_owner") or [], keep=(owner,))
    return {
        "from_date": overview.get("from_date"),
        "to_date": overview.get("to_date"),
        "stale_days": overview.get("stale_days"),
        "totals": overview.get("totals") or {},
        "pipeline": overview.get("pipeline") or [],
        "funnel": overview.get("funnel") or [],
        "ai": {
            key: ai.get(key)
            for key in ("enabled", "high_intent", "unhappy", "stage_suggested")
        },
        "people": people,
        "currency": overview.get("currency"),
        "by_owner": by_owner,
    }


def erp_sales_users(owner: str | None, fresh) -> list[dict] | None:
    """The ERP site's enabled Sales Users the signed-in person may see, of the active company
    (every company's on "All companies"), with or without leads and whatever their role on the
    hub, unless they left here; `owner`, already picked, stays. None while the ERP site is older than this."""
    intake = leads.read_erp_intake(fresh)
    if intake is None:
        return None
    people = company_people(intake.get("people") or [], keep=(owner,))
    return only_active(people, keep=(owner,))


def past_month(month: str | None, day=None) -> str | None:
    """`month` ("YYYY-MM") when it is a month before this one; None for this month or none
    picked (the running month, read as the ERP site's own month period)."""
    if not month:
        return None
    try:
        start = getdate(f"{month}-01")
    except Exception:
        frappe.throw(_("Pick a month as YYYY-MM."))
    this_month = getdate(day or today()).replace(day=1)
    if start > this_month:
        frappe.throw(_("That month hasn't started yet."))
    return None if start == this_month else f"{start:%Y-%m}"


def team_when(
    period: str,
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> tuple:
    """(period, from_date, to_date) as the Leads reads take it: a past month, and the
    periods the ERP site doesn't name (last week, last month, the quarter, the year, dates
    picked), are a custom range of their days; the rest go as they are."""
    if month:
        start = getdate(f"{month}-01")
        return "custom", str(start), str(get_last_day(start))
    if period in RANGE_PERIODS:
        start, end = period_range(period, from_date, to_date)
        return "custom", str(start), str(end)
    return period, None, None


def period_range(period: str, from_date=None, to_date=None, day=None) -> tuple:
    """The first and last day of a period the ERP site doesn't name: last week (Monday to
    Sunday), last month (whole), this quarter and this year (to today), or the dates picked
    (at most MAX_RANGE_DAYS)."""
    day = getdate(day or today())
    if period == "last_week":
        start = add_days(day, -day.weekday() - 7)
        return start, add_days(start, 6)
    if period == "last_month":
        start = add_months(day.replace(day=1), -1)
        return start, getdate(get_last_day(start))
    if period == "quarter":
        return day.replace(month=(day.month - 1) // 3 * 3 + 1, day=1), day
    if period == "year":
        return day.replace(month=1, day=1), day
    if not (from_date and to_date):
        frappe.throw(_("Pick a from and a to date."))
    start, end = getdate(from_date), getdate(to_date)
    if end < start:
        frappe.throw(_("The to date comes before the from date."))
    if (end - start).days >= MAX_RANGE_DAYS:
        frappe.throw(_("Pick at most a year."))
    return start, end


def previous_bounds(
    period: str,
    day=None,
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> tuple:
    """The same stretch of the period before, so a running period is compared like for
    like: yesterday for today, last week's Monday to the same weekday, last month's 1st to
    the same date (its last day when that month is shorter). A past month has ended, so it
    is compared with the whole month before it. Last week and last month are compared with
    the week and month before them, the quarter and the year with the same days of the
    quarter and year before, dates picked with as many days just before them."""
    if month:
        start = add_months(getdate(f"{month}-01"), -1)
        return start, getdate(get_last_day(start))
    if period in RANGE_PERIODS:
        start, end = period_range(period, from_date, to_date, day)
        if period == "last_week":
            return add_days(start, -7), add_days(end, -7)
        if period == "last_month":
            before = add_months(start, -1)
            return before, getdate(get_last_day(before))
        if period == "quarter":
            return add_months(start, -3), add_months(end, -3)
        if period == "year":
            return add_months(start, -12), add_months(end, -12)
        days = (end - start).days + 1
        return add_days(start, -days), add_days(start, -1)
    day = getdate(day or today())
    if period == "today":
        start = add_days(day, -1)
        return start, start
    if period == "week":
        start = add_days(day, -day.weekday() - 7)
        return start, add_days(day, -7)
    start = add_months(day.replace(day=1), -1)
    return start, min(add_months(day, -1), get_last_day(start))


def previous_totals(
    period: str,
    month: str | None,
    owner: str | None,
    fresh,
    from_date: str | None = None,
    to_date: str | None = None,
    department=None,
    source=None,
    with_money: bool = False,
) -> dict:
    """The Overview's totals for the same days of the period before (`previous_bounds`),
    and with `with_money` (never while a department or source narrows the page: money
    isn't counted that way) what was invoiced in them; `invoiced` is None otherwise, or
    while the ERP site is older than the figure."""
    start, end = previous_bounds(
        period, month=month, from_date=from_date, to_date=to_date
    )
    overview = leads.read_overview(
        "custom",
        str(start),
        str(end),
        owner,
        fresh,
        source=source,
        department=department,
    )
    invoiced = None
    if with_money and not (department or source):
        money = leads.read_proposal_money("custom", str(start), str(end), owner, fresh)
        figure = (money.get("totals") or {}).get("invoiced")
        invoiced = None if figure is None else flt(figure)
    return {
        "from_date": str(start),
        "to_date": str(end),
        "totals": overview.get("totals") or {},
        "invoiced": invoiced,
    }


def invoiced_by_person(when: tuple, overview: dict, fresh) -> list[dict]:
    """Each salesperson's invoiced value in the period (their leads' invoices, TBO Smart
    `hub-leads-api.md` §2.8.1), most first, with the deals they won; only people with
    something invoiced. Added up from the ERP site's list of the period's invoices; one too
    old to list them, or with more than it lists, is asked person by person (cached a minute).
    """
    everyone = leads.read_proposal_money(*when, None, fresh)
    listed = everyone.get("invoices")
    by_person = None
    if listed is not None and cint(everyone.get("invoices_total")) <= len(listed):
        by_person = {}
        for row in listed:
            owner = row.get("lead_owner")
            by_person[owner] = by_person.get(owner, 0.0) + flt(row.get("amount"))
    won = {row["user"]: cint(row.get("won")) for row in overview["by_owner"]}
    rows = []
    for person in overview["people"]:
        if by_person is None:
            money = leads.read_proposal_money(*when, person["user"], fresh)
            invoiced = flt((money.get("totals") or {}).get("invoiced"))
        else:
            invoiced = flt(by_person.get(person["user"]), 2)
        if invoiced <= 0:
            continue
        rows.append(
            {
                "user": person["user"],
                "full_name": person.get("full_name") or person["user"],
                "won": won.get(person["user"], 0),
                "invoiced": invoiced,
            }
        )
    return sorted(rows, key=lambda r: (-r["invoiced"], -r["won"]))


def team_money(when: tuple, owner: str | None, fresh) -> dict | None:
    """What was invoiced in the period, what the won deals have paid and what is still to
    collect, as the Overview's "Proposals & money" counts it. None while the ERP site is
    older than this; `invoiced` None while it is older than that figure."""
    money = leads.read_proposal_money(*when, owner, fresh)
    if not money.get("available"):
        return None
    totals = money.get("totals") or {}
    return {
        "currency": money.get("currency"),
        **{
            key: flt(totals.get(key))
            for key in ("proposals_value", "advances", "to_collect", "overdue")
        },
        "invoiced": None
        if totals.get("invoiced") is None
        else flt(totals.get("invoiced")),
    }


def team_calls(
    when: tuple, owner: str | None, fresh, department=None, source=None
) -> list[dict] | None:
    """Each salesperson's calls in the period: handed out (`given`), `called` and
    `contacted` (someone answered). None while the ERP site is older than this."""
    analysis = leads.read_lead_analysis(
        *when, owner, fresh, source=source, department=department
    )
    if not analysis.get("available"):
        return None
    rows, _empty = only_sales_team(analysis.get("calling") or [], keep=(owner,))
    return [calling_row(row) for row in rows]


def week_calls(
    owner: str | None, fresh, own: bool = False, department=None, source=None
) -> dict | None:
    """Called and contacted per person for each day from Monday to today, counted as Today's
    calls counts them (the ERP site's calling analysis, one day at a time). `own` keeps only
    the signed-in person; otherwise the sales team. None while the ERP site is older."""
    day = getdate(today())
    days = [add_days(day, -offset) for offset in range(day.weekday(), -1, -1)]
    people: dict[str, dict] = {}
    for index, date in enumerate(days):
        answer = day_analysis(
            date,
            owner,
            fresh if date == day else 0,
            leads.narrowing(source, department),
        )
        if answer is None:
            return None
        rows = answer.get("calling") or []
        if own:
            rows = [r for r in rows if r.get("user") == frappe.session.user]
        else:
            rows, _empty = only_sales_team(rows, keep=(owner,))
        for row in rows:
            person = people.setdefault(
                row["user"],
                {
                    "user": row["user"],
                    "full_name": row.get("full_name") or row["user"],
                    "called": [0] * len(days),
                    "contacted": [0] * len(days),
                },
            )
            person["called"][index] = cint(row.get("called"))
            person["contacted"][index] = cint(row.get("reached"))
    return {"days": [str(d) for d in days], "people": list(people.values())}


def day_analysis(
    date, owner: str | None, fresh, narrow: dict | None = None
) -> dict | None:
    """The ERP site's calling analysis for one day; a day that has ended is kept an hour.
    `narrow`: the lead source and department picked (`leads.narrowing`)."""
    ttl = leads.READ_TTL if date == getdate(today()) else CLOSED_DAY_TTL
    params = {"period": "custom", "from_date": str(date), "to_date": str(date)}
    narrow = narrow or {}
    return leads.cached_read(
        "analysis_day",
        {**params, "owner": owner, **narrow},
        ttl,
        fresh,
        lambda: leads.applied(
            call_if_deployed("get_lead_analysis", **params, owner=owner, **narrow),
            narrow,
        ),
        keep=lambda answer: answer is not None,
    )


def calling_row(row: dict) -> dict:
    """One salesperson's calls: handed out, called and contacted as Today's calls counts
    them, then the call log's dialled calls, missed calls, talk time and overdue follow-ups."""
    return {
        "user": row.get("user"),
        "full_name": row.get("full_name") or row.get("user"),
        "given": cint(row.get("given")),
        "called": cint(row.get("called")),
        "contacted": cint(row.get("reached")),
        "calls": cint(row.get("calls")),
        "missed": cint(row.get("missed")),
        "talk_seconds": cint(row.get("talk_seconds")),
        "overdue": cint(row.get("overdue")),
    }


def handed_out_today(department: str | None = None) -> list[dict] | None:
    """Today's call batches by slot and department, in the order the slots start: the leads
    handed out and how many were called; only `department`'s when given. None while the ERP
    site is older than this."""
    report = call_batches.get_call_batches_report()
    if not report.get("available"):
        return None
    slots: dict[tuple, dict] = {}
    for person in report.get("people") or []:
        if department and person.get("department") != department:
            continue
        for batch in person.get("batches") or []:
            key = (batch.get("slot"), person.get("department"))
            slot = slots.setdefault(
                key,
                {
                    "slot": key[0],
                    "department": key[1],
                    "starts_at": str(batch.get("starts_at") or ""),
                    "size": 0,
                    "called": 0,
                },
            )
            slot["size"] += cint(batch.get("size"))
            slot["called"] += cint(batch.get("called"))
            starts = [slot["starts_at"], str(batch.get("starts_at") or "")]
            slot["starts_at"] = min(filter(None, starts), default="")
    return sorted(slots.values(), key=lambda s: (s["starts_at"], s["department"] or ""))
