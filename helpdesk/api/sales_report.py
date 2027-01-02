"""The sales reports (docs/sales-reports.md): a salesperson's month (the Sales Employee
report) and the team's month for a Sales Head (the Sales Head report), each with a PDF.

Every figure is read live from the ERP site through the Leads proxies (helpdesk.api.leads),
as the signed-in person, so the site's own sales scope decides whose leads they see. Stage
counts are where the leads stand now; meetings, proposals and wins are the month's. The
Sales Head report adds the team's sales (helpdesk.api.sales_dashboard) and each person's
targets (helpdesk.api.sales_targets). A part the ERP site refuses is left out with its
message in `errors`; the rest still shows."""

import frappe
from frappe import _
from frappe.utils import (
    add_months,
    cint,
    date_diff,
    flt,
    fmt_money,
    formatdate,
    get_first_day,
    get_fullname,
    get_last_day,
    getdate,
    nowdate,
    strip_html_tags,
)

from helpdesk import report_slides as slides
from helpdesk.api import leads
from helpdesk.api.dm_report import month_label, month_start, offered_months
from helpdesk.api.sales_dashboard import invoiced_by_person, read_parts
from helpdesk.api.sales_targets import progress_for, targets_for, warm_figures
from helpdesk.company_roles import ticked
from helpdesk.content_team import manages_sales, only_sales_team
from helpdesk.divisions import company_people
from helpdesk.integrations.crm.leads import (
    call,
    call_many,
    can_use_leads,
    require_leads,
)
from helpdesk.sales_targets import can_give_targets, target_people
from helpdesk.utils import only_active, report_brand, send_report_pdf

POSITIVE = "Positive / Interested"
FOLLOW_UP = "Follow-up Required"
NOT_RESPONDING = "Not Responding"
CLOSED_WON = "Closed – Won"
# a lead in one of these has had its first meeting, or been sent a proposal
MET_STAGES = (
    "First Meeting Completed",
    "Second Meeting Completed",
    "Third Meeting Completed",
    "Proposal Sent",
    "Negotiation",
    CLOSED_WON,
)
PROPOSED_STAGES = ("Proposal Sent", "Negotiation", CLOSED_WON)
# the ERP site's stage types (tbo_smart lead_pipeline/statuses.py)
WORKING_TYPES = ("Open", "Ongoing")
LOST_TYPE = "Lost"
WON_TYPE = "Won"
HOLD_TYPE = "On Hold"
# leads per tracker list: one page of the ERP site's list
PAGE = leads.MAX_PAGE
# each remark is one more read of a lead on the ERP site
REMARKS = 15
REMARK_LENGTH = 200
# a whole report is kept this long: opening it again, or its slides, doesn't read it again
REPORT_TTL = 300
# a brief report reads its first parts only: last month and the money, for the cards
BRIEF_PARTS = 2
# the observations' thresholds
NOT_RESPONDING_SHARE = 20
LOST_SHARE = 30
NAMES = 5
# `employee` for everyone's month in one report
EVERYONE = "all"


class SalesReportForbiddenError(frappe.PermissionError):
    pass


# ----------------------------------------------------------------- who sees it --


def can_see_employee_report(user: str | None = None) -> bool:
    """Everyone with Leads: a salesperson sees their own month."""
    return can_use_leads(user)


def can_see_head_report(user: str | None = None) -> bool:
    """A Sales Head or Sales Manager, whoever sets sales targets, or whoever's company role
    ticks it."""
    user = user or frappe.session.user
    return can_use_leads(user) and (
        manages_sales(user)
        or can_give_targets(user)
        or ticked("sales-head-report", user=user)
    )


def require_head():
    if not can_see_head_report():
        frappe.throw(
            _("Only Sales Heads and Sales Managers can see the Sales Head report."),
            SalesReportForbiddenError,
        )
    leads.refuse_team("sales-head-report")


def report_person(employee: str | None) -> str | None:
    """Whose month the signed-in person may read: their own, or anyone's as a manager (the
    ERP site still refuses someone outside their sales scope); None for everyone's, which
    the Sales Head report's readers may see."""
    user = frappe.session.user
    if employee == EVERYONE:
        require_head()
        return None
    if not employee or employee == user:
        return user
    if not can_see_head_report(user):
        frappe.throw(
            _("You can only see your own sales report."), SalesReportForbiddenError
        )
    return employee


# -------------------------------------------------------------------- endpoints --


@frappe.whitelist()
def get_employee_report(
    month: str | None = None,
    employee: str | None = None,
    fresh: int | str = 0,
    brief: int | str = 0,
) -> dict:
    """One salesperson's month (`month` "2026-12", this month when not given): the
    signed-in person's own, or `employee`'s ("all": everyone's) for a manager. `brief`: see
    `kept_report`."""
    require_leads()
    first, person = month_start(month), report_person(employee)
    return kept_report(
        {"kind": "employee", "month": str(first), "employee": person},
        lambda brief: build_employee(first, person, fresh, brief),
        fresh,
        cint(brief),
    )


@frappe.whitelist()
def get_head_report(
    month: str | None = None,
    employee: str | None = None,
    fresh: int | str = 0,
    brief: int | str = 0,
) -> dict:
    """The sales team's month for a Sales Head or Sales Manager, or only `employee`'s part
    of it. `brief`: see `kept_report`."""
    require_leads()
    require_head()
    first, person = month_start(month), report_person(employee or EVERYONE)
    return kept_report(
        {"kind": "head", "month": str(first), "employee": person},
        lambda brief: build_head(first, person, fresh, brief),
        fresh,
        cint(brief),
    )


@frappe.whitelist()
def export_employee_pdf(
    month: str,
    employee: str | None = None,
    pages: str | None = None,
    outline: int | str = 0,
):
    """The Sales report as slides; `pages` keeps to the slides picked from its `outline`,
    which lists them instead."""
    report = get_employee_report(month, employee)
    return send_pdf(
        report,
        _("Sales report: {0}").format(report["employee_name"]),
        f"sales-report-{report['employee'] or EVERYONE}-{report['month']}",
        pages,
        cint(outline),
    )


@frappe.whitelist()
def export_head_pdf(
    month: str,
    employee: str | None = None,
    pages: str | None = None,
    outline: int | str = 0,
):
    """The Sales Head report as slides, the team's or `employee`'s; `pages` keeps to the
    slides picked from its `outline`, which lists them instead."""
    report = get_head_report(month, employee)
    title, filename = _("Sales Head report"), "sales-head-report"
    if report["employee"]:
        title = _("Sales Head report: {0}").format(report["employee_name"])
        filename += f"-{report['employee']}"
    return send_pdf(
        report, title, f"{filename}-{report['month']}", pages, cint(outline)
    )


# ---------------------------------------------------------------------- the reports --


def kept_report(params: dict, build, fresh, brief) -> dict:
    """The report, from the person's cache for `REPORT_TTL` once it was read without an
    error. `brief` answers with the number cards and the stages only, in a few reads, for
    the page to show while it asks for the rest; the whole report when it is kept."""
    if brief:
        kept = None if cint(fresh) else leads.cached("sales_report", params)
        return kept or build(True)
    return leads.cached_read(
        "sales_report",
        params,
        REPORT_TTL,
        fresh,
        lambda: build(False),
        keep=lambda report: not report["errors"],
    )


def month_bounds(first) -> dict:
    """The month as the reads take it: the 1st to its last day, or to today while it runs;
    and the whole month before, to compare."""
    last = get_last_day(first)
    previous = get_first_day(add_months(first, -1))
    return {
        "month": str(first)[:7],
        "first": str(first),
        "last": str(last),
        "to_date": str(min(getdate(last), getdate(nowdate()))),
        "previous_month": str(previous)[:7],
        "previous_first": str(previous),
        "previous_last": str(get_last_day(previous)),
        # a month that is over shows its stages as they stood on its last day
        "stages_asked": str(last) if getdate(last) < getdate(nowdate()) else None,
    }


def read_overview(bounds: dict, owner: str | None, fresh, previous=False) -> dict:
    if previous:
        return leads.read_overview(
            "custom", bounds["previous_first"], bounds["previous_last"], owner, fresh
        )
    return leads.read_overview(
        "custom",
        bounds["first"],
        bounds["to_date"],
        owner,
        fresh,
        stages_on=bounds["stages_asked"],
    )


def stages_read_on(bounds: dict, overview: dict) -> str | None:
    """The day the stage figures stand on: the month's last day when the ERP site counted
    them then; None when they are today's (this month, or an older TBO Smart)."""
    said = overview.get("stages_on")
    return str(said)[:10] if bounds["stages_asked"] and said else None


def person_fields(overview: dict, employee: str | None) -> dict:
    """Whose report it is (None: everyone's), and whom its reader may pick instead: the
    active company's sales team, for a manager."""
    people = []
    if can_see_head_report():
        people, _empty = only_sales_team(overview.get("people") or [], keep=(employee,))
        people = only_active(company_people(people, keep=(employee,)), keep=(employee,))
    return {
        "employee": employee,
        "employee_name": get_fullname(employee) if employee else _("Everyone"),
        "people": people,
    }


def build_employee(first, employee: str | None, fresh, brief=False) -> dict:
    """One salesperson's report, or everyone's when `employee` is None."""
    bounds = month_bounds(first)
    overview = read_overview(bounds, employee, fresh)
    report = {
        **bounds,
        "kind": "employee",
        "brief": bool(brief),
        "stages_on": stages_read_on(bounds, overview),
        "months": offered_months(),
        **person_fields(overview, employee),
        "currency": overview.get("currency"),
        "summary": summary(overview),
        "pipeline": stage_rows(overview.get("pipeline") or []),
        "previous": None,
        "money": None,
        "targets": None,
        "tracker": None,
    }
    parts = [
        ("previous", lambda: previous_totals(bounds, employee, fresh)),
        (
            "money",
            lambda: sales_money(
                ("custom", bounds["first"], bounds["to_date"]), fresh, employee
            ),
        ),
        ("targets", lambda: report_targets(first, report, fresh)),
        ("tracker", lambda: tracker(bounds, employee)),
    ]
    report["errors"] = read_parts(report, parts[:BRIEF_PARTS] if brief else parts)
    report["observations"] = [] if brief else employee_observations(report, overview)
    return report


def build_head(first, employee: str | None, fresh, brief=False) -> dict:
    """The team's report, or only `employee`'s part of it."""
    bounds = month_bounds(first)
    overview = read_overview(bounds, employee, fresh)
    by_owner = overview.get("by_owner") or []
    if employee:
        by_owner = [row for row in by_owner if row["user"] == employee]
    else:
        by_owner, _empty = only_sales_team(by_owner)
    report = {
        **bounds,
        "kind": "head",
        "brief": bool(brief),
        "stages_on": stages_read_on(bounds, overview),
        "months": offered_months(),
        **person_fields(overview, employee),
        "currency": overview.get("currency"),
        "summary": summary(overview),
        "pipeline": stage_rows(overview.get("pipeline") or []),
        "previous": None,
        "money": None,
        "revenue": None,
        "overdue_owners": None,
        "targets": None,
        "tracker": None,
    }
    when = ("custom", bounds["first"], bounds["to_date"])
    parts = [
        ("previous", lambda: previous_totals(bounds, employee, fresh)),
        ("money", lambda: sales_money(when, fresh, employee)),
        (
            "revenue",
            lambda: invoiced_by_person(
                when, {"people": by_owner, "by_owner": by_owner}, fresh
            ),
        ),
        (
            "overdue_owners",
            # one person's are the number card's
            lambda: None if employee else overdue_by_owner(overview, bounds, fresh),
        ),
        ("targets", lambda: report_targets(first, report, fresh)),
        ("tracker", lambda: tracker(bounds, employee)),
    ]
    report["errors"] = read_parts(report, parts[:BRIEF_PARTS] if brief else parts)
    report["team"] = team_rows(by_owner, report["revenue"], report["targets"])
    report["observations"] = [] if brief else head_observations(report, overview)
    return report


def summary(overview: dict) -> dict:
    """The tiles: leads by where they stand now, and the month's meetings, proposals and
    wins."""
    pipeline = overview.get("pipeline") or []
    totals = overview.get("totals") or {}

    def count(keep) -> int:
        return sum(cint(row.get("count")) for row in pipeline if keep(row))

    total = count(lambda r: True)
    return {
        "total": total,
        "active": count(lambda r: r.get("type") in WORKING_TYPES),
        "interested": count(lambda r: r.get("stage") == POSITIVE),
        "follow_up": count(lambda r: r.get("stage") == FOLLOW_UP),
        "not_responding": count(lambda r: r.get("stage") == NOT_RESPONDING),
        "lost": count(lambda r: r.get("type") == LOST_TYPE),
        "won_now": count(lambda r: r.get("type") == WON_TYPE),
        "hold": count(lambda r: r.get("type") == HOLD_TYPE),
        "new": cint(totals.get("new")),
        "meetings": cint(totals.get("meetings")),
        "proposals": cint(totals.get("quotations_sent")),
        "won": cint(totals.get("won")),
        # lost in the month: what the Closed / lost card's link lists
        "lost_month": cint(totals.get("lost")),
        "overdue": cint(totals.get("overdue")),
        "stale": cint(totals.get("stale")),
        "stale_days": cint(overview.get("stale_days")),
    }


def previous_totals(bounds: dict, owner: str | None, fresh) -> dict:
    """Last month's meetings, proposals, wins and new leads, to compare the tiles with."""
    totals = read_overview(bounds, owner, fresh, previous=True).get("totals") or {}
    return {
        "new": cint(totals.get("new")),
        "meetings": cint(totals.get("meetings")),
        "proposals": cint(totals.get("quotations_sent")),
        "won": cint(totals.get("won")),
        "lost_month": cint(totals.get("lost")),
    }


def overdue_by_owner(overview: dict, bounds: dict, fresh) -> list[dict]:
    """The leads with a follow-up overdue now, per lead owner, most first; `user` None for
    the leads nobody owns. Everyone with open leads is counted, not only the sales team:
    a lead left with someone else still needs its follow-up. Each count is the total of the
    list its row opens. The overview's `totals.overdue` counts follow-ups, not leads, and
    `get_sales_activity` goes by whom each is allocated to, so neither gives this."""
    owners = [row for row in overview.get("by_owner") or [] if cint(row.get("open"))]
    total = (overview.get("totals") or {}).get("overdue_leads")
    if total is None:
        counts = leads.cached_read(
            "overdue_by_owner",
            {},
            leads.READ_TTL,
            fresh,
            lambda: ask_overdue([None, *(row["user"] for row in owners)], bounds),
        )
        total = counts[None]
    else:
        counts = {row["user"]: cint(row.get("overdue")) for row in owners}
    rows = [
        {
            "user": row["user"],
            "full_name": row.get("full_name") or row["user"],
            "open": cint(row["open"]),
            "overdue": counts[row["user"]],
        }
        for row in owners
        if counts.get(row["user"])
    ]
    rows.sort(key=lambda row: -row["overdue"])
    unowned = cint(total) - sum(row["overdue"] for row in rows)
    if unowned > 0:
        rows.append(
            {
                "user": None,
                "full_name": _("No owner"),
                "open": None,
                "overdue": unowned,
            }
        )
    return rows


def ask_overdue(owners: list[str | None], bounds: dict) -> dict:
    """{owner: their leads overdue now} (None: everyone's), a read each: for a TBO Smart
    whose overview doesn't count them."""
    params = {
        "metric": "overdue",
        "view": "all",
        "page_length": 1,
        "period": "custom",
        "from_date": bounds["first"],
        "to_date": bounds["to_date"],
    }
    reads = [{**params, "owner": owner} for owner in owners]
    # one that failed is asked again on its own, to say why
    return {
        read["owner"]: cint((page or call("list_leads", **read) or {}).get("total"))
        for read, page in zip(reads, call_many("list_leads", reads))
    }


def stage_rows(pipeline: list[dict]) -> list[dict]:
    """The stages that hold leads, in pipeline order, with their share of all the leads."""
    total = sum(cint(row.get("count")) for row in pipeline)
    return [
        {
            "stage": row["stage"],
            "type": row.get("type"),
            "color": row.get("color"),
            "count": cint(row["count"]),
            "share": share(cint(row["count"]), total),
        }
        for row in pipeline
        if cint(row.get("count"))
    ]


def share(part, whole) -> float | None:
    return round(flt(part) * 100 / flt(whole), 1) if flt(whole) else None


def lead_row(row: dict) -> dict:
    """A lead as the report lists it: the client (the organisation, or the person when it
    has none), who to speak to and their number."""
    organization = (row.get("company_name") or "").strip()
    contact = (row.get("lead_name") or "").strip()
    return {
        "name": row["name"],
        "organization": organization or contact or row["name"],
        "contact": contact,
        "mobile": row.get("mobile_no") or "",
        "owner": row.get("lead_owner"),
        "owner_name": row.get("owner_name") or row.get("lead_owner") or "",
        "stage": row.get("tbo_stage"),
        "next_follow_up": row.get("next_follow_up"),
    }


def tracker(bounds: dict, owner: str | None) -> dict:
    """The leads met or sent a proposal in the month: whether each has had its first
    meeting and a proposal, and the latest remark on it (the first `REMARKS`)."""
    when = {
        "period": "custom",
        "from_date": bounds["first"],
        "to_date": bounds["to_date"],
    }
    met = leads.list_leads(metric="meetings", owner=owner, page_length=PAGE, **when)
    sent = leads.list_leads(metric="quotations", owner=owner, page_length=PAGE, **when)
    met_names = {row["name"] for row in met.get("rows") or []}
    sent_names = {row["name"] for row in sent.get("rows") or []}
    rows, seen = [], set()
    for row in (met.get("rows") or []) + (sent.get("rows") or []):
        if row["name"] in seen:
            continue
        seen.add(row["name"])
        stage = row.get("tbo_stage")
        rows.append(
            {
                **lead_row(row),
                "first_meeting": row["name"] in met_names or stage in MET_STAGES,
                "proposal_sent": row["name"] in sent_names
                or stage in PROPOSED_STAGES
                or proposal_went(row),
                "remark": None,
            }
        )
    # asked of the site itself: the leads came from a list it gave this person, so the hub's
    # own page checks (a BD's own leads only) have nothing to add
    asked = rows[:REMARKS]
    answers = call_many("get_lead", [{"name": row["name"]} for row in asked])
    for row, answer in zip(asked, answers):
        row["remark"] = latest_remark(answer)
    return {
        "rows": rows,
        "meetings": cint(met.get("total")),
        "proposals": cint(sent.get("total")),
        "remarks_for": min(len(rows), REMARKS),
    }


def proposal_went(row: dict) -> bool:
    quotation = row.get("latest_quotation") or {}
    proposal = row.get("latest_proposal") or {}
    return bool(quotation.get("tbo_sent_on") or proposal.get("sent_on"))


def latest_remark(answer: dict | None) -> str | None:
    """The newest note on a lead (`get_lead`'s answer), else what its newest meeting said;
    None when the ERP site didn't show it."""
    timeline = (answer or {}).get("timeline") or []
    for kind in ("note", "meeting"):
        item = next(
            (i for i in timeline if i.get("kind") == kind and i.get("text")), None
        )
        if item:
            text = " ".join(strip_html_tags(item["text"]).split())
            return text[:REMARK_LENGTH] + ("…" if len(text) > REMARK_LENGTH else "")
    return None


def sales_money(when: tuple, fresh, owner: str | None = None) -> dict | None:
    """The month's proposals in money, what was invoiced (the revenue: None from a TBO
    Smart older than that figure), what was paid (`advances`: what a won deal is worth
    here, never the won value typed at Closed - Won) and what is still to collect, for
    everyone or for `owner`'s leads. None while the ERP site is older than all of this.
    """
    money = leads.read_proposal_money(*when, owner, fresh)
    if not money.get("available"):
        return None
    totals = money.get("totals") or {}
    return {
        key: flt(totals.get(key))
        for key in (
            "proposals_sent",
            "proposals_value",
            "won",
            "advances",
            "to_collect",
            "overdue",
        )
    } | {
        "invoiced": None
        if totals.get("invoiced") is None
        else flt(totals.get("invoiced")),
        # the rows behind the totals, for the cards' details; `invoices` and `receipts` are
        # None from a TBO Smart that doesn't list them
        "splits": [
            row for row in money.get("splits") or [] if flt(row.get("outstanding")) > 0
        ],
        "invoices": money.get("invoices"),
        "receipts": money.get("receipts"),
    }


def report_targets(first, report: dict, fresh) -> list[dict]:
    """The targets of the report's one salesperson, or the whole team's."""
    if for_everyone(report):
        return team_targets(first, fresh)
    person = {"user": report["employee"], "full_name": report["employee_name"]}
    return people_targets(first, [person], fresh)


def team_targets(first, fresh) -> list[dict]:
    """Everyone the signed-in person gives targets to, with their targets this month."""
    return people_targets(first, target_people(), fresh)


def people_targets(first, people: list[dict], fresh) -> list[dict]:
    """Each of `people` ({user, full_name}) with targets this month: every target that
    counts something, with what they reached, every KPI with its state, and who set
    them. The callers decide whose targets the signed-in person may see."""
    targets = targets_for(first, [p["user"] for p in people])
    elapsed = month_elapsed(first)
    warm_figures(first, targets, fresh)
    rows = []
    for person in people:
        target = targets.get(person["user"])
        if not target:
            continue
        progress = progress_for(person["user"], first, target["criteria"])
        counted = progress.get("criteria") or {}
        criteria = []
        for criterion in target["criteria"]:
            if criterion.get("info_only"):
                continue
            achieved = (counted.get(criterion["criterion"]) or {}).get("achieved")
            goal = criterion.get("target")
            percent = (
                round(flt(achieved) * 100 / flt(goal))
                if criterion.get("measure") and achieved is not None and flt(goal)
                else None
            )
            criteria.append(
                {
                    "criterion": criterion["criterion"],
                    "value_type": criterion["value_type"],
                    "target": goal,
                    "achieved": achieved,
                    "percent": percent,
                    "kpi_status": criterion.get("kpi_status") or "",
                    "behind": percent is not None and percent < elapsed,
                }
            )
        rows.append(
            {
                "user": person["user"],
                "full_name": person["full_name"],
                "state": progress.get("state"),
                "reason": progress.get("reason"),
                "assigned_by_name": target.get("assigned_by_name"),
                "criteria": criteria,
            }
        )
    return rows


def month_elapsed(first) -> int:
    """How much of the month has gone, in percent: 100 once it is over."""
    last = getdate(get_last_day(first))
    today = getdate(nowdate())
    if today >= last:
        return 100
    return round((date_diff(today, first) + 1) * 100 / (date_diff(last, first) + 1))


def team_rows(
    by_owner: list[dict], revenue: list[dict] | None, targets: list[dict] | None
) -> list[dict]:
    """Each salesperson's month in one row, most invoiced first: their leads, meetings,
    proposals, wins and what was invoiced on their leads (the revenue, never the won
    value typed at Closed - Won; None when it wasn't counted), and how many of their
    counted targets they have reached."""
    invoiced = {r["user"]: r["invoiced"] for r in revenue or []}
    reached = {}
    for person in targets or []:
        counted = [c for c in person["criteria"] if c["percent"] is not None]
        if counted:
            reached[person["user"]] = {
                "reached": sum(1 for c in counted if c["percent"] >= 100),
                "counted": len(counted),
            }
    rows = [
        {
            "user": row["user"],
            "full_name": row.get("full_name") or row["user"],
            "new": cint(row.get("new")),
            "contacted": cint(row.get("contacted")),
            "open": cint(row.get("open")),
            "meetings": cint(row.get("meetings_held")),
            "proposals": cint(row.get("quotations_sent")),
            "won": cint(row.get("won")),
            "invoiced": None if revenue is None else invoiced.get(row["user"], 0.0),
            "targets": reached.get(row["user"]),
        }
        for row in by_owner
    ]
    return sorted(
        rows,
        key=lambda r: (
            -(r["invoiced"] or 0),
            -r["won"],
            -r["meetings"],
            r["full_name"],
        ),
    )


# ------------------------------------------------------------------ observations --


def money(amount, currency) -> str:
    return fmt_money(flt(amount), currency=currency)


def note(text: str, tone: str | None = None) -> dict:
    return {"text": text, "tone": tone}


def stage_observations(report: dict, overview: dict) -> list[dict]:
    """What the leads' stages say, for one person or the team."""
    s = report["summary"]
    notes = []
    if report["pipeline"]:
        largest = max(report["pipeline"], key=lambda r: r["count"])
        notes.append(
            note(
                _("{0} is the largest stage: {1} of {2} leads ({3}%).").format(
                    largest["stage"],
                    largest["count"],
                    s["total"],
                    round(largest["share"]),
                )
            )
        )
    responding = share(s["not_responding"], s["total"])
    if responding is not None and responding >= NOT_RESPONDING_SHARE:
        notes.append(
            note(
                _(
                    "{0} leads ({1}%) are not responding. Try another time of day or a WhatsApp message."
                ).format(s["not_responding"], round(responding)),
                "warning",
            )
        )
    if s["follow_up"] or s["overdue"]:
        text = _("{0} leads need a follow-up.").format(s["follow_up"])
        if s["overdue"]:
            text += " " + _("{0} follow-ups are past their day.").format(s["overdue"])
        notes.append(note(text, "danger" if s["overdue"] else None))
    lost = share(s["lost"], s["total"])
    if lost is not None and lost >= LOST_SHARE:
        reasons = overview.get("lost_reasons") or []
        text = _("{0}% of the leads are closed as lost.").format(round(lost))
        if reasons:
            text += " " + _("The commonest reason this month: {0}.").format(
                reasons[0]["reason"]
            )
        notes.append(note(text))
    if s["stale"]:
        notes.append(
            note(
                _("{0} open leads have had no touch for {1} days or more.").format(
                    s["stale"], s["stale_days"]
                ),
                "warning",
            )
        )
    return notes


def meeting_observation(report: dict) -> dict | None:
    """Meetings against proposals, naming the clients met with no proposal yet."""
    s = report["summary"]
    if not s["meetings"] and not s["proposals"]:
        return note(_("No meeting held and no proposal sent this month."), "warning")
    text = " ".join(
        (
            _("Meetings held this month: {0}.").format(s["meetings"]),
            _("Proposals sent: {0}.").format(s["proposals"]),
        )
    )
    waiting = [
        row["organization"]
        for row in (report["tracker"] or {}).get("rows") or []
        if row["first_meeting"] and not row["proposal_sent"]
    ]
    if waiting:
        text += " " + _("Met, no proposal yet: {0}.").format(
            ", ".join(waiting[:NAMES])
            + (
                _(" and {0} more").format(len(waiting) - NAMES)
                if len(waiting) > NAMES
                else ""
            )
        )
    return note(text)


def won_observation(report: dict) -> dict:
    s = report["summary"]
    if not s["won"]:
        return note(_("Nothing was won this month."))
    # a won deal is worth what was invoiced and paid, never the won value typed at
    # Closed - Won
    cash = report.get("money")
    if not cash:
        return note(_("Won this month: {0}.").format(s["won"]), "success")
    return note(
        _("Won this month: {0}; {1}.").format(s["won"], invoiced_and_paid(report)),
        "success",
    )


def invoiced_and_paid(report: dict, amount=money) -> str:
    """The month's money in words: what was invoiced (left out by an ERP site too old to
    count it) and what was paid; `amount` formats each (the slides use whole units)."""
    cash, currency = report["money"], report["currency"]
    paid = _("{0} paid").format(amount(cash["advances"], currency))
    if cash.get("invoiced") is None:
        return paid
    return _("{0} invoiced, {1}").format(amount(cash["invoiced"], currency), paid)


def employee_observations(report: dict, overview: dict) -> list[dict]:
    notes = [
        won_observation(report),
        meeting_observation(report),
        *stage_observations(report, overview),
    ]
    before = report["previous"]
    if before:
        notes.append(
            note(
                _("Last month: {0} meetings, {1} proposals, {2} won.").format(
                    before["meetings"], before["proposals"], before["won"]
                )
            )
        )
    return notes


def head_observations(report: dict, overview: dict) -> list[dict]:
    notes = [won_observation(report)]
    # one person isn't ranked, and `meeting_observation` says it when they met nobody
    team = report["team"] if for_everyone(report) else []
    sellers = [row for row in team if row["invoiced"]]
    if sellers:
        notes.append(
            note(
                _("Top seller: {0}, {1} invoiced, {2} won.").format(
                    sellers[0]["full_name"],
                    money(sellers[0]["invoiced"], report["currency"]),
                    sellers[0]["won"],
                )
            )
        )
    no_meetings = [row["full_name"] for row in team if not row["meetings"]]
    if team and no_meetings:
        notes.append(
            note(
                _("No meeting this month: {0}.").format(", ".join(no_meetings)),
                "warning",
            )
        )
    behind = [
        person["full_name"]
        for person in report["targets"] or []
        if any(c["behind"] for c in person["criteria"])
    ]
    if behind:
        notes.append(
            note(
                _("Behind the month's pace on a target: {0}.").format(
                    ", ".join(behind)
                ),
                "danger",
            )
        )
    notes.append(meeting_observation(report))
    cash = report["money"]
    if cash and cash["overdue"]:
        notes.append(
            note(
                _("{0} is overdue from won deals.").format(
                    money(cash["overdue"], report["currency"])
                ),
                "danger",
            )
        )
    return notes + stage_observations(report, overview)


# ---------------------------------------------------------------------- the PDF --

# the deck's tones (docs/sales-reports.md, "The download"): good is won, reached or
# collected; plain a figure still in progress; watch needs attention; bad is lost, behind
# or overdue; muted on hold or nothing yet. The template draws each in one colour
GOOD, PLAIN, WATCH, BAD, MUTED = "good", "plain", "watch", "bad", "muted"
# Leads by stage: the working stages split by what they say about the lead
FRESH_STAGES = ("New Lead", "Contacted", "Email Sent")
STUCK_STAGES = (NOT_RESPONDING, FOLLOW_UP, "Old Follow-up")
# what fits a slide, so nothing runs off its page
TEAM_CARDS = 4
TARGET_ROWS = 9
BOARD_CARDS = 3
NOTES_PER_COLUMN = 4
ACTIVITY_ROWS = 6
BOARD_REMARK = 110
# a funnel step converts well from 50%, fairly from 20%
GOOD_STEP = 50
FAIR_STEP = 20


def send_pdf(
    report: dict, title: str, filename: str, pages: str | None, outline: int
) -> list[dict] | None:
    """Answers with the `pages` of the deck as a PDF, or returns its `outline`."""
    made, brand = deck(report, title), report_brand()
    listed = deck_pages(made, closing=bool(brand["letter_head_footer"]))
    if outline:
        return slides.outline(listed)
    send_report_pdf(
        "helpdesk/templates/sales_report_pdf.html",
        {
            "title": title,
            "report": report,
            "deck": keep_pages(made, listed, pages),
            "brand": brand,
        },
        filename,
        pdf_options=slides.SLIDE_OPTIONS,
    )


def for_everyone(report: dict) -> bool:
    """Either report with nobody picked: the whole team's."""
    return not report.get("employee")


def deck(report: dict, title: str) -> dict:
    """What the slides show, worded and laid out here: the template's formatter could
    split a translated string, and its WebKit can't measure a chart."""
    month = month_label(report["first"])
    head = report["kind"] == "head"
    result = {
        "head": head,
        "everyone": for_everyone(report),
        "eyebrow": f"{title} · {month}",
        "who": _("Sales team") if for_everyone(report) else report["employee_name"],
        "errors": report["errors"],
        "cover": cover_slide(report, month),
        "glance": glance_slide(report, month),
        "stages": stages_slide(report),
        "targets": targets_slide(report),
        "board": board_slide(report),
        "notes": notes_slide(report),
        "closing": True,
    }
    if head:
        result["sales"] = sales_slide(report)
        result["team"] = {"pages": slides.pages(team_cards(report), TEAM_CARDS)}
    return result


def deck_pages(made: dict, closing: bool) -> list[dict]:
    """The deck's slides in the template's order, for report_slides.outline and pick: the
    `key` of each in `made` and, where that holds several, which one it is (`at`).
    `closing` when there is a Letter Head footer to close on."""
    listed = []
    for key, section, title, layout in (
        ("cover", slides.COVER, _("Cover"), "cover"),
        ("glance", "summary", made["glance"]["title"], "tiles"),
        ("stages", "pipeline", _("Leads by stage"), "charts"),
        ("sales", "sales", _("Sales value"), "charts"),
        ("team", "team", _("Team performance"), "cards"),
        ("targets", "targets", _("Sales targets"), "charts"),
        ("board", "pipeline", _("Deal board"), "cards"),
        ("notes", "summary", _("Key observations & next moves"), "notes"),
        ("closing", slides.CLOSING, _("Thank you"), "cover"),
    ):
        if key not in made or (key == "closing" and not closing):
            continue
        several = made[key].get("pages") if isinstance(made[key], dict) else None
        for at in range(len(several)) if several else [None]:
            listed.append(
                {
                    "key": key,
                    "at": at,
                    "section": section,
                    "title": title,
                    "layout": layout,
                }
            )
    return listed


def keep_pages(made: dict, listed: list[dict], pages: str | None) -> dict:
    """`made` with the picked slides of `listed` only. The cover's figures are the
    summary's, so they go with it."""
    kept = slides.pick(listed, pages)
    result = dict(made)
    for key in {slide["key"] for slide in listed}:
        at = [slide["at"] for slide in kept if slide["key"] == key]
        if not at:
            result[key] = None
        elif at != [None]:
            result[key] = {**made[key], "pages": [made[key]["pages"][i] for i in at]}
    if result["cover"] and not any(s["section"] == "summary" for s in kept):
        result["cover"] = {**result["cover"], "tiles": []}
    return result


def percent(value) -> str:
    """A share as a slide prints it: one decimal under 10%, whole above; — for none."""
    if value is None:
        return "—"
    return f"{value:.1f}%" if value < 10 else f"{round(value)}%"


def of_leads(count, total) -> str:
    return _("{0} of leads").format(percent(share(count, total)))


def change_from(now: int, before: int | None) -> tuple[str, str]:
    """This month's figure against last month's, as a chip's words and tone."""
    if before is None:
        return _("this month"), PLAIN
    if now == before:
        return _("same as last month"), PLAIN
    arrow = "↑" if now > before else "↓"
    text = _("{0} from {1}").format(arrow, slides.number(before))
    return text, GOOD if now > before else WATCH


def initials(name: str) -> str:
    return "".join(word[0] for word in name.split()[:2]).upper()


def won_clients(report: dict, user: str | None = None) -> list[str]:
    """The tracker's leads won, someone's when `user` is given."""
    return [
        row["organization"]
        for row in (report["tracker"] or {}).get("rows") or []
        if row["stage"] == CLOSED_WON and (not user or row["owner"] == user)
    ]


def deals(count: int) -> str:
    return (_("{0} deal") if count == 1 else _("{0} deals")).format(count)


def won_worth(report: dict, amount=slides.whole) -> str:
    """What the month's won deals are worth on a slide: what was invoiced, else what was
    paid (a TBO Smart too old to count invoices), never the won value typed at Closed -
    Won; the deals' count when the ERP site counts no money at all."""
    cash = report.get("money")
    if not cash:
        return deals(report["summary"]["won"])
    value = cash["invoiced"] if cash.get("invoiced") is not None else cash["advances"]
    return amount(value, report["currency"])


def cover_slide(report: dict, month: str) -> dict:
    s = report["summary"]
    head = report["kind"] == "head"
    meetings_text, meetings_tone = change_from(
        s["meetings"], (report["previous"] or {}).get("meetings")
    )
    lede = (
        _("Leads as they stand {0}; meetings, proposals and wins in {1}.").format(
            stages_when(report), month
        )
        if for_everyone(report)
        else _(
            "{0}'s leads as they stand {1}; meetings, proposals and wins in {2}."
        ).format(report["employee_name"], stages_when(report), month)
    )
    return {
        "kicker": _("Monthly sales review"),
        "title": _("Sales Head") if head else _("Sales"),
        "accent": _("Report"),
        "month": month,
        "lede": lede,
        "tiles": [
            {
                "icon": "trophy",
                "label": _("Won this month"),
                "value": won_worth(report, slides.short_money),
                "chip": _("Good") if s["won"] else _("None yet"),
                "tone": GOOD if s["won"] else MUTED,
            },
            {
                "icon": "activity",
                "label": _("Leads in progress"),
                "value": slides.number(s["active"]),
                "chip": _("In progress"),
                "tone": PLAIN,
            },
            {
                "icon": "calendar-check",
                "label": _("Meetings held"),
                "value": slides.number(s["meetings"]),
                "chip": meetings_text,
                "tone": meetings_tone,
            },
            overdue_card(s),
        ],
        "key": [
            (_("Good"), GOOD),
            (_("In progress"), PLAIN),
            (_("Needs attention"), WATCH),
            (_("Act now"), BAD),
        ],
    }


def overdue_card(s: dict) -> dict:
    """The follow-ups past their day now, on the cover and at a glance."""
    return {
        "icon": "alarm-clock",
        "label": _("Follow-ups overdue"),
        "value": slides.number(s["overdue"]),
        "chip": _("Act now") if s["overdue"] else _("All clear"),
        "tone": BAD if s["overdue"] else GOOD,
    }


def glance_slide(report: dict, month: str) -> dict:
    s = report["summary"]
    currency = report["currency"]
    names = won_clients(report)
    worth = invoiced_and_paid(report, slides.whole) if report.get("money") else ""
    return {
        "title": _("{0} at a glance").format(month),
        "lede": (
            _("{0} leads, {1} still in progress; {2} won this month.").format(
                slides.number(s["total"]), slides.number(s["active"]), deals(s["won"])
            )
            + (" " + _("Worth {0}.").format(worth) if worth else "")
            if s["won"]
            else _(
                "{0} leads, {1} still in progress; no deal won this month yet."
            ).format(slides.number(s["total"]), slides.number(s["active"]))
        ),
        "won": {
            "value": won_worth(report),
            "worth": worth,
            "note": deals(s["won"]) if s["won"] else _("No deal closed yet"),
            "clients": names[:2],
            "tone": GOOD if s["won"] else MUTED,
        },
        # two columns of two: Total leads over Interested, Active pipeline over Closed / lost
        "cards": [
            {
                "icon": "users",
                "label": _("Total leads"),
                "value": slides.number(s["total"]),
                "sub": _("in the lead database")
                if for_everyone(report)
                else _("assigned to {0}").format(report["employee_name"]),
                "tone": PLAIN,
            },
            {
                "icon": "sparkles",
                "label": _("Interested"),
                "value": slides.number(s["interested"]),
                "sub": of_leads(s["interested"], s["total"]),
                "tone": WATCH,
            },
            {
                "icon": "activity",
                "label": _("Active pipeline"),
                "value": slides.number(s["active"]),
                "sub": of_leads(s["active"], s["total"]),
                "tone": PLAIN,
            },
            {
                "icon": "circle-x",
                "label": _("Closed / lost"),
                "value": slides.number(s["lost_month"]),
                "sub": _("this month"),
                "tone": BAD,
            },
        ],
        "overdue": overdue_card(s),
        "standing": slides.donut(
            [
                {"label": _("Active"), "value": s["active"], "tone": PLAIN},
                {"label": _("Lost"), "value": s["lost"], "tone": BAD},
                {"label": _("Won"), "value": s["won_now"], "tone": GOOD},
                {"label": _("On hold"), "value": s["hold"], "tone": MUTED},
            ]
        ),
        "funnel": funnel(report),
    }


def funnel(report: dict) -> list[dict]:
    """The month from new lead to won: each step's count, its share of the new leads, and
    how much of the step before it carried on (`step`)."""
    s = report["summary"]
    meetings_text, meetings_tone = change_from(
        s["meetings"], (report["previous"] or {}).get("meetings")
    )
    steps = [
        ("users", _("New leads"), s["new"], PLAIN, None),
        ("calendar-check", _("Meetings"), s["meetings"], PLAIN, meetings_text),
        ("file-text", _("Proposals"), s["proposals"], PLAIN, None),
        ("trophy", _("Won"), s["won"], GOOD, None),
    ]
    rows = []
    for i, (icon, label, value, tone, chip) in enumerate(steps):
        of_new = share(value, s["new"])
        carried = share(value, steps[i - 1][2]) if i else None
        rows.append(
            {
                "icon": icon,
                "label": label,
                "value": slides.number(value),
                "tone": tone,
                "chip": {"text": chip, "tone": meetings_tone}
                if chip and meetings_tone != PLAIN
                else None,
                "width": min(of_new or 0, 100),
                "sub": (
                    _("100% — this month's intake")
                    if s["new"]
                    else _("No new leads this month")
                )
                if not i
                else _("{0} of new leads").format(percent(of_new)),
                "step": {
                    "text": percent(carried),
                    "tone": MUTED
                    if carried is None
                    else GOOD
                    if carried >= GOOD_STEP
                    else WATCH
                    if carried >= FAIR_STEP
                    else BAD,
                }
                if i
                else None,
            }
        )
    return rows


def stage_tone(stage: str) -> str:
    if stage in FRESH_STAGES:
        return PLAIN
    return WATCH if stage in STUCK_STAGES else GOOD


def stages_slide(report: dict) -> dict:
    s = report["summary"]
    pipeline = report["pipeline"]

    def rows(kind, tone=None):
        return slides.bars(
            [
                {
                    "label": row["stage"],
                    "value": row["count"],
                    "text": slides.number(row["count"]),
                    "tone": tone or stage_tone(row["stage"]),
                }
                for row in pipeline
                if row["type"] in kind
            ]
        )

    return {
        "lede": _(
            "Where the {0} leads stand {1}, split into what is still moving and what has dropped out."
        ).format(slides.number(s["total"]), stages_when(report)),
        "working": rows(WORKING_TYPES),
        "active": slides.number(s["active"]),
        "active_share": of_leads(s["active"], s["total"]),
        "lost": rows((LOST_TYPE,), BAD),
        "lost_count": slides.number(s["lost"]),
        "lost_share": of_leads(s["lost"], s["total"]),
        "won": slides.number(s["won_now"]),
        "won_note": _("Closed – Won · {0}").format(
            percent(share(s["won_now"], s["total"]))
        ),
        "hold": slides.number(s["hold"]),
        "hold_note": _("Parked · {0}").format(percent(share(s["hold"], s["total"]))),
        "key": [
            (_("Fresh — not yet engaged"), PLAIN),
            (_("Moving towards a deal"), GOOD),
            (_("Stuck — needs follow-up"), WATCH),
        ],
    }


def sales_slide(report: dict) -> dict:
    """The money: what was invoiced (the revenue, never the won value: docs/sales-reports.md),
    proposals and collections as columns, the top seller by what was invoiced, and each
    salesperson's meetings and proposals."""
    currency = report["currency"]
    cash = report["money"]

    def amount(value):
        return "—" if value is None else slides.whole(value, currency)

    columns = (
        [
            (_("Invoiced"), cash["invoiced"], GOOD),
            (_("Proposals"), cash["proposals_value"], PLAIN),
            (_("Collected"), cash["advances"], GOOD),
            (_("To collect"), cash["to_collect"], WATCH),
            (_("Overdue"), cash["overdue"], BAD),
        ]
        if cash
        else []
    )
    top = max((flt(value) for _label, value, _tone in columns), default=0)
    team = report["team"]
    seller = next((row for row in team if row["invoiced"]), None)
    active = sorted(team, key=lambda r: -(r["meetings"] + r["proposals"]))
    most = max((r["meetings"] + r["proposals"] for r in active), default=0)
    return {
        "lede": _(
            "{0} invoiced and {1} in proposals; {2} collected, {3} still to collect, {4} overdue."
        ).format(
            amount(cash["invoiced"]),
            amount(cash["proposals_value"]),
            amount(cash["advances"]),
            amount(cash["to_collect"]),
            amount(cash["overdue"]),
        )
        if cash
        else _("The ERP site doesn't count this month's money yet."),
        "columns": [
            {
                "label": label,
                "text": "—" if value is None else slides.short_money(value, currency),
                "height": round(flt(value) * 100 / top) if top else 0,
                "tone": tone,
            }
            for label, value, tone in columns
        ],
        "key": [
            (_("Invoiced / collected"), GOOD),
            (_("In proposals"), PLAIN),
            (_("Waiting to collect"), WATCH),
        ]
        + ([(_("Overdue"), BAD)] if cash and cash["overdue"] else []),
        "seller": {
            "name": seller["full_name"],
            "note": " · ".join(
                [
                    (_("{0} win") if seller["won"] == 1 else _("{0} wins")).format(
                        seller["won"]
                    ),
                    *won_clients(report, seller["user"])[:2],
                ]
            ),
            "value": slides.whole(seller["invoiced"], currency),
        }
        if seller
        else None,
        "seller_title": _("Top seller")
        if for_everyone(report)
        else _("Invoiced on their leads"),
        "activity": [
            {
                "name": r["full_name"],
                "text": f"{r['meetings']} · {r['proposals']}",
                "width": round((r["meetings"] + r["proposals"]) * 100 / most)
                if most
                else 0,
                "idle": not (r["meetings"] or r["proposals"]),
            }
            for r in active[:ACTIVITY_ROWS]
        ],
    }


def team_cards(report: dict) -> list[dict]:
    """A card per salesperson, most invoiced first, each with what stands out about their
    month: top seller, most meetings (among the team, not for one person picked), behind
    on a target or no meeting."""
    team = report["team"]
    currency = report["currency"]
    behind = {
        person["user"]
        for person in report["targets"] or []
        if any(c["behind"] for c in person["criteria"])
    }
    ranked = team if for_everyone(report) else []
    seller = next((row["user"] for row in ranked if row["invoiced"]), None)
    busiest = max(ranked, key=lambda r: r["meetings"], default=None)
    busiest = busiest["user"] if busiest and busiest["meetings"] else None
    cards = []
    for row in team:
        badge = (
            (_("Top seller"), GOOD)
            if row["user"] == seller
            else (_("Most meetings"), PLAIN)
            if row["user"] == busiest
            else (_("Behind targets"), BAD)
            if row["user"] in behind
            else (_("No meetings"), WATCH)
            if not row["meetings"]
            else (None, MUTED)
        )
        targets = row["targets"]
        cards.append(
            {
                "name": row["full_name"],
                "initials": initials(row["full_name"]),
                "badge": badge[0],
                "tone": badge[1],
                "rows": [
                    (_("New leads"), row["new"], None),
                    (_("Contacted"), row["contacted"], None),
                    (_("Open"), row["open"], None),
                    (
                        _("Meetings"),
                        row["meetings"],
                        PLAIN if row["user"] == busiest else None,
                    ),
                    (_("Proposals"), row["proposals"], None),
                    (_("Won"), row["won"], GOOD if row["won"] else None),
                ],
                "invoiced": "—"
                if row["invoiced"] is None
                else slides.whole(row["invoiced"], currency),
                "invoiced_tone": GOOD if row["invoiced"] else MUTED,
                "targets": f"{targets['reached']} / {targets['counted']}"
                if targets
                else "—",
                "targets_tone": MUTED
                if not targets
                else GOOD
                if targets["reached"] == targets["counted"]
                else BAD
                if not targets["reached"]
                else WATCH,
            }
        )
    return cards


def targets_slide(report: dict) -> dict:
    """Each person's targets as bars of percent against the month's pace, two people
    head to head a slide (one salesperson's report has them alone); a pair with more targets
    than fit goes on in a second slide."""
    first = getdate(report["first"])
    last = getdate(get_last_day(first))
    days = date_diff(last, first) + 1
    gone = min(date_diff(getdate(nowdate()), first) + 1, days)
    pace = month_elapsed(first)
    people = [target_side(p, report["currency"]) for p in report["targets"] or []]
    pages = []
    everyone = for_everyone(report)
    for pair in slides.pages(people, 2 if everyone else 1):
        if not pair:
            break
        labels = list(dict.fromkeys(label for p in pair for label in p["cells"]))
        setters = {p["assigned"] for p in pair}
        shared = setters.pop() if len(setters) == 1 else ""
        for i, chunk in enumerate(slides.pages(labels, TARGET_ROWS)):
            pages.append(
                {
                    "people": pair,
                    "assigned": shared,
                    "continued": bool(i),
                    "rows": [
                        {"label": label, "cells": [p["cells"].get(label) for p in pair]}
                        for label in chunk
                    ],
                }
            )
    return {
        "pages": pages,
        "pace": pace,
        "lede": _(
            "Each bar is % of target. Dashed line = the month's pace ({0} of {1} days ≈ {2}%)."
        ).format(gone, days, pace),
        "empty": _("Nobody has targets for this month.")
        if everyone
        else _("No targets were set for {0} this month.").format(
            report["employee_name"]
        ),
        "key": [(_("Reached"), GOOD), (_("On pace"), PLAIN), (_("Behind pace"), BAD)],
    }


def target_side(person: dict, currency: str) -> dict:
    """A person's targets for the slide: each one's reached and set figures in words, its
    bar and its tone (reached, on pace or behind it)."""

    def text(value, kind):
        if value is None:
            return "—"
        if kind == "Amount":
            return slides.short_money(value, currency)
        if kind == "Percent":
            return f"{flt(value):g}%"
        return f"{flt(value):g}"

    cells = {}
    for c in person["criteria"]:
        if c["value_type"] == "Text":
            cells[c["criterion"]] = {
                "text": c["kpi_status"] or _("Not done yet"),
                "percent": "",
                "width": 100 if c["kpi_status"] else 0,
                "tone": GOOD if c["kpi_status"] else MUTED,
            }
            continue
        reached = c["percent"] is not None and c["percent"] >= 100
        cells[c["criterion"]] = {
            "text": f"{text(c['achieved'], c['value_type'])} / {text(c['target'], c['value_type'])}",
            "percent": f"{c['percent']}%" if c["percent"] is not None else "",
            "width": min(c["percent"] or 0, 100),
            "tone": GOOD if reached else BAD if c["behind"] else PLAIN,
        }
    reached = sum(
        1
        for c in person["criteria"]
        if c["value_type"] != "Text" and (c["percent"] or 0) >= 100
    )
    return {
        "name": person["full_name"],
        "initials": initials(person["full_name"]),
        "reason": person["reason"],
        "reached": _("{0} reached").format(reached),
        "tone": GOOD if reached else BAD,
        "assigned": _("Set by {0}").format(person["assigned_by_name"])
        if person.get("assigned_by_name")
        else "",
        "cells": cells,
    }


def board_slide(report: dict) -> dict:
    """The tracker's leads as a board: met with no proposal yet, proposal sent, won; a
    lead lost since stays where it got to, its stage in red."""
    tracker = report["tracker"] or {"rows": [], "remarks_for": 0}
    types = {row["stage"]: row["type"] for row in report["pipeline"]}
    everyone = for_everyone(report)
    columns = {"met": [], "sent": [], "won": []}
    for i, row in enumerate(tracker["rows"]):
        key = (
            "won"
            if row["stage"] == CLOSED_WON
            else "sent"
            if row["proposal_sent"]
            else "met"
        )
        remark = row["remark"] or ""
        columns[key].append(
            {
                "name": row["organization"],
                "owner": row["owner_name"] if everyone else "",
                "stage": row["stage"] or "—",
                "lost": types.get(row["stage"]) == LOST_TYPE,
                "remark": remark[:BOARD_REMARK]
                + ("…" if len(remark) > BOARD_REMARK else ""),
                "no_remark": _("No remark yet.") if i < tracker["remarks_for"] else "",
            }
        )
    open_count = {
        key: sum(1 for card in cards if not card["lost"])
        for key, cards in columns.items()
    }
    s = report["summary"]
    pages = max(
        (len(slides.pages(cards, BOARD_CARDS)) for cards in columns.values()),
        default=1,
    )
    return {
        "lede": _(
            "The {0} leads met or sent a proposal this month, by where they stand now."
        ).format(len(tracker["rows"])),
        "columns": [
            {
                "key": "met",
                "icon": "hourglass",
                "title": _("Met — proposal pending"),
                "tone": WATCH,
            },
            {
                "key": "sent",
                "icon": "file-text",
                "title": _("Proposal sent"),
                "tone": PLAIN,
            },
            {"key": "won", "icon": "trophy", "title": _("Won"), "tone": GOOD},
        ],
        "counts": {key: len(cards) for key, cards in columns.items()},
        "pages": [
            {
                # said here, not by the template: a picked page keeps its own content
                "first": n == 0,
                **{
                    key: cards[n * BOARD_CARDS : (n + 1) * BOARD_CARDS]
                    for key, cards in columns.items()
                },
            }
            for n in range(pages)
        ],
        "empty": not tracker["rows"],
        "won_value": won_worth(report),
        "won_worth": invoiced_and_paid(report, slides.whole)
        if report.get("money")
        else "",
        "next": _(
            "Next to convert: {0} proposals out and {1} meetings waiting for a proposal."
        ).format(open_count["sent"], open_count["met"]),
    }


def notes_slide(report: dict) -> dict:
    """The observations in three columns by how urgent they are, and the next moves
    under them."""
    groups = [
        {"key": "danger", "title": _("Act now"), "icon": "zap", "tone": BAD},
        {"key": "warning", "title": _("Watch"), "icon": "eye", "tone": WATCH},
        {"key": "good", "title": _("Good & notes"), "icon": "thumbs-up", "tone": GOOD},
    ]
    items = {"danger": [], "warning": [], "good": []}
    for n in report["observations"]:
        items[n["tone"] if n["tone"] in ("danger", "warning") else "good"].append(
            n["text"]
        )
    pages = max(
        (len(slides.pages(texts, NOTES_PER_COLUMN)) for texts in items.values()),
        default=1,
    )
    return {
        "groups": groups,
        "pages": [
            {
                "last": n == pages - 1,
                **{
                    key: texts[n * NOTES_PER_COLUMN : (n + 1) * NOTES_PER_COLUMN]
                    for key, texts in items.items()
                },
            }
            for n in range(pages)
        ],
        "moves": next_moves(report),
    }


def next_moves(report: dict) -> list[str]:
    s = report["summary"]
    # only the Sales Head report reads the money
    cash = report.get("money") or {}
    currency = report["currency"]
    waiting = sum(
        1
        for row in (report["tracker"] or {}).get("rows") or []
        if row["first_meeting"] and not row["proposal_sent"]
    )
    moves = []
    if s["overdue"]:
        moves.append(
            _("Clear {0} overdue follow-ups").format(slides.number(s["overdue"]))
        )
    if waiting:
        moves.append(_("Send proposals to the {0} met leads").format(waiting))
    if cash.get("to_collect"):
        moves.append(
            _("Collect {0}").format(slides.whole(cash["to_collect"], currency))
        )
    if cash.get("overdue"):
        moves.append(
            _("Chase {0} overdue").format(slides.whole(cash["overdue"], currency))
        )
    if s["stale"]:
        moves.append(
            _("Re-engage {0} untouched leads").format(slides.number(s["stale"]))
        )
    return moves


def stages_when(report: dict) -> str:
    """When the stage figures stand: "on 30 Apr 2026" for a month that is over, else today."""
    on = report.get("stages_on")
    return _("on {0}").format(formatdate(on, "d MMM yyyy")) if on else _("today")
