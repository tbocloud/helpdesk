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
from helpdesk.api.sales_targets import progress_for, targets_for
from helpdesk.content_team import manages_sales, only_sales_team
from helpdesk.integrations.crm.leads import (
    LeadsError,
    call,
    can_use_leads,
    require_leads,
)
from helpdesk.sales_targets import can_give_targets, target_people
from helpdesk.utils import send_report_pdf

POSITIVE = "Positive / Interested"
FOLLOW_UP = "Follow-up Required"
NOT_RESPONDING = "Not Responding"
# a lead in one of these has had its first meeting, or been sent a proposal
MET_STAGES = (
    "First Meeting Completed",
    "Second Meeting Completed",
    "Third Meeting Completed",
    "Proposal Sent",
    "Negotiation",
    "Closed – Won",
)
PROPOSED_STAGES = ("Proposal Sent", "Negotiation", "Closed – Won")
# the ERP site's stage types (tbo_smart lead_pipeline/statuses.py)
WORKING_TYPES = ("Open", "Ongoing")
LOST_TYPE = "Lost"
WON_TYPE = "Won"
# leads per tracker list: one page of the ERP site's list
PAGE = leads.MAX_PAGE
# each remark is one more read of a lead on the ERP site
REMARKS = 15
REMARK_LENGTH = 200
# the observations' thresholds
NOT_RESPONDING_SHARE = 20
LOST_SHARE = 30
NAMES = 5


class SalesReportForbiddenError(frappe.PermissionError):
    pass


# ----------------------------------------------------------------- who sees it --


def can_see_employee_report(user: str | None = None) -> bool:
    """Everyone with Leads: a salesperson sees their own month."""
    return can_use_leads(user)


def can_see_head_report(user: str | None = None) -> bool:
    """A Sales Head or Sales Manager, or whoever sets sales targets."""
    user = user or frappe.session.user
    return can_use_leads(user) and (manages_sales(user) or can_give_targets(user))


def require_head():
    if not can_see_head_report():
        frappe.throw(
            _("Only Sales Heads and Sales Managers can see the Sales Head report."),
            SalesReportForbiddenError,
        )
    leads.refuse_team()


def report_person(employee: str | None) -> str:
    """Whose month the signed-in person may read: their own, or anyone's as a manager (the
    ERP site still refuses someone outside their sales scope)."""
    user = frappe.session.user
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
    month: str | None = None, employee: str | None = None, fresh: int | str = 0
) -> dict:
    """One salesperson's month (`month` "2026-12", this month when not given): the
    signed-in person's own, or `employee`'s for a manager."""
    require_leads()
    return build_employee(month_start(month), report_person(employee), fresh)


@frappe.whitelist()
def get_head_report(month: str | None = None, fresh: int | str = 0) -> dict:
    """The sales team's month for a Sales Head or Sales Manager."""
    require_leads()
    require_head()
    return build_head(month_start(month), fresh)


@frappe.whitelist()
def export_employee_pdf(month: str, employee: str | None = None):
    require_leads()
    report = build_employee(month_start(month), report_person(employee), 0)
    send_pdf(
        report,
        _("Sales report: {0}").format(report["employee_name"]),
        f"sales-report-{report['employee']}-{report['month']}",
    )


@frappe.whitelist()
def export_head_pdf(month: str):
    require_leads()
    require_head()
    report = build_head(month_start(month), 0)
    send_pdf(report, _("Sales Head report"), f"sales-head-report-{report['month']}")


# ---------------------------------------------------------------------- the reports --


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


def build_employee(first, employee: str, fresh) -> dict:
    bounds = month_bounds(first)
    overview = read_overview(bounds, employee, fresh)
    report = {
        **bounds,
        "kind": "employee",
        "stages_on": stages_read_on(bounds, overview),
        "months": offered_months(),
        "employee": employee,
        "employee_name": get_fullname(employee),
        "people": [],
        "currency": overview.get("currency"),
        "summary": summary(overview),
        "pipeline": stage_rows(overview.get("pipeline") or []),
        "previous": None,
        "money": None,
        "targets": None,
        "tracker": None,
    }
    if can_see_head_report():
        people, _empty = only_sales_team(overview.get("people") or [], keep=(employee,))
        report["people"] = people
    report["errors"] = read_parts(
        report,
        [
            ("previous", lambda: previous_totals(bounds, employee, fresh)),
            (
                "money",
                lambda: sales_money(
                    ("custom", bounds["first"], bounds["to_date"]), fresh, employee
                ),
            ),
            (
                "targets",
                lambda: people_targets(
                    first,
                    [{"user": employee, "full_name": report["employee_name"]}],
                    fresh,
                ),
            ),
            ("tracker", lambda: tracker(bounds, employee)),
        ],
    )
    report["observations"] = employee_observations(report, overview)
    return report


def build_head(first, fresh) -> dict:
    bounds = month_bounds(first)
    overview = read_overview(bounds, None, fresh)
    by_owner, _empty = only_sales_team(overview.get("by_owner") or [])
    report = {
        **bounds,
        "kind": "head",
        "stages_on": stages_read_on(bounds, overview),
        "months": offered_months(),
        "currency": overview.get("currency"),
        "summary": summary(overview),
        "pipeline": stage_rows(overview.get("pipeline") or []),
        "previous": None,
        "money": None,
        "revenue": None,
        "targets": None,
        "tracker": None,
    }
    when = ("custom", bounds["first"], bounds["to_date"])
    report["errors"] = read_parts(
        report,
        [
            ("previous", lambda: previous_totals(bounds, None, fresh)),
            ("money", lambda: sales_money(when, fresh)),
            (
                "revenue",
                lambda: invoiced_by_person(
                    when, {"people": by_owner, "by_owner": by_owner}, fresh
                ),
            ),
            ("targets", lambda: team_targets(first, fresh)),
            ("tracker", lambda: tracker(bounds, None)),
        ],
    )
    report["team"] = team_rows(by_owner, report["revenue"], report["targets"])
    report["observations"] = head_observations(report, overview)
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
    for row in rows[:REMARKS]:
        row["remark"] = latest_remark(row["name"])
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


def latest_remark(lead: str) -> str | None:
    """The newest note on the lead, else what its newest meeting said; None when the ERP
    site won't show it. Asked of the site itself: the lead came from a list it gave this
    person, so the hub's own page checks (a BD's own leads only) have nothing to add."""
    try:
        timeline = (call("get_lead", name=lead) or {}).get("timeline") or []
    except LeadsError:
        frappe.clear_last_message()
        return None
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
    everyone or for `owner`'s leads. None while the ERP site is older than all of this."""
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
        else flt(totals.get("invoiced"))
    }


def team_targets(first, fresh) -> list[dict]:
    """Everyone the signed-in person gives targets to, with their targets this month."""
    return people_targets(first, target_people(), fresh)


def people_targets(first, people: list[dict], fresh) -> list[dict]:
    """Each of `people` ({user, full_name}) with targets this month: every target that
    counts something, with what they reached, every KPI with its state, and who set
    them. The callers decide whose targets the signed-in person may see."""
    targets = targets_for(first, [p["user"] for p in people])
    elapsed = month_elapsed(first)
    rows = []
    for person in people:
        target = targets.get(person["user"])
        if not target:
            continue
        progress = progress_for(person["user"], first, target["criteria"], fresh)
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


def invoiced_and_paid(report: dict) -> str:
    """The month's money in words: what was invoiced (left out by an ERP site too old to
    count it) and what was paid."""
    cash, currency = report["money"], report["currency"]
    paid = _("{0} paid").format(money(cash["advances"], currency))
    if cash.get("invoiced") is None:
        return paid
    return _("{0} invoiced, {1}").format(money(cash["invoiced"], currency), paid)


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
    team = report["team"]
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

# rows per slide, so a table never runs off its page
TRACKER_ROWS = 9
TEAM_ROWS = 10
# target cards side by side on a slide, and the targets in one card (a person with more
# goes on in a second card)
TARGET_PEOPLE = 2
TARGET_ROWS = 10
NOTES_PER_SLIDE = 6
# the slides' colours carry meaning only (the owner asked, 2026-12-21): the brand teal for
# a plain figure, green for won, reached or collected, red for lost, overdue or behind, and
# gray for leads on hold or a target not done
PLAIN = "#17657f"
GOOD = slides.TONE_COLORS["success"]
BAD = slides.TONE_COLORS["danger"]
MUTED = "#94a3b8"
# a stage's bar by what the stage means, not the ERP site's colour for it
TYPE_COLORS = {"Open": PLAIN, "Ongoing": PLAIN, WON_TYPE: GOOD, LOST_TYPE: BAD}
# the At a glance cards, in pdf_tiles' order: only Won and Closed / lost mean something
TILE_ACCENTS = (PLAIN, PLAIN, PLAIN, PLAIN, PLAIN, GOOD, BAD)


def send_pdf(report: dict, title: str, filename: str):
    send_report_pdf(
        "helpdesk/templates/sales_report_pdf.html",
        {
            "title": title,
            "report": report,
            "deck": deck(report, title),
            "yes": _("Yes"),
            "no": _("No"),
        },
        filename,
        pdf_options=slides.SLIDE_OPTIONS,
    )


def deck(report: dict, title: str) -> dict:
    """What the slides show, worded and laid out here: the template's formatter could
    split a translated string, and its WebKit can't measure a chart."""
    s = report["summary"]
    currency = report["currency"]
    month = month_label(report["first"])
    head = report["kind"] == "head"
    who = _("Sales team") if head else report["employee_name"]
    stage_bars = slides.bars(
        [
            {
                "label": row["stage"],
                "value": row["count"],
                "text": _("{0} · {1}%").format(row["count"], round(row["share"] or 0)),
                "color": TYPE_COLORS.get(row["type"], MUTED),
            }
            for row in report["pipeline"]
        ]
    )
    standing = [
        {"label": _("Active"), "value": s["active"], "color": PLAIN},
        {"label": _("Won"), "value": s["won_now"], "color": GOOD},
        {"label": _("Lost"), "value": s["lost"], "color": BAD},
    ]
    work = slides.bars(
        [
            {"label": _("New leads"), "value": s["new"], "color": PLAIN},
            {"label": _("Meetings"), "value": s["meetings"], "color": PLAIN},
            {"label": _("Proposals"), "value": s["proposals"], "color": PLAIN},
            {"label": _("Won"), "value": s["won"], "color": GOOD},
        ]
    )
    result = {
        "stages_when": stages_when(report),
        "eyebrow": f"{title} · {month}",
        "foot": f"{who} · {month}",
        "kicker": _("Sales Head report") if head else _("Sales Employee report"),
        "who": who,
        "month": month,
        "lede": _(
            "Leads as they stand today; meetings, proposals and wins in {0}."
        ).format(month),
        "tiles": [
            {**tile, "accent": TILE_ACCENTS[i]}
            for i, tile in enumerate(pdf_tiles(report))
        ],
        "plain": PLAIN,
        "good": GOOD,
        "stage_bars": stage_bars,
        "stage_key": [
            {"label": _("In progress"), "color": PLAIN},
            {"label": _("Won"), "color": GOOD},
            {"label": _("Lost"), "color": BAD},
            {"label": _("On hold"), "color": MUTED},
        ],
        "standing_donut": slides.donut(standing),
        "work_bars": work,
        "tracker": report["tracker"] or {"rows": [], "remarks_for": 0},
        "tracker_pages": slides.pages(
            (report["tracker"] or {}).get("rows") or [], TRACKER_ROWS
        ),
        "note_pages": slides.pages(report["observations"], NOTES_PER_SLIDE),
        "tone_labels": {
            "success": _("Good"),
            "warning": _("Watch"),
            "danger": _("Act now"),
            None: _("Note"),
        },
        "errors": report["errors"],
        "target_pages": slides.pages(
            [
                card
                for p in report["targets"] or []
                for card in target_cards(target_card(p, currency))
            ],
            TARGET_PEOPLE,
        ),
        "targets_note": _(
            "Each person's targets for the month against what they reached. Red is "
            "behind the month's pace."
        )
        if head
        else _(
            "{0}'s targets for the month against what they reached. Red is behind the "
            "month's pace."
        ).format(report["employee_name"]),
        "targets_empty": _("Nobody has targets for this month.")
        if head
        else _("No targets were set for {0} this month.").format(
            report["employee_name"]
        ),
    }
    if head:
        result.update(head_deck(report))
    return result


def head_deck(report: dict) -> dict:
    currency = report["currency"]
    cash = report["money"]
    revenue = [r for r in report["revenue"] or [] if r["invoiced"]]
    return {
        "money_tiles": [
            {
                "label": label,
                "value": "—" if value is None else slides.whole(value, currency),
                "accent": accent,
            }
            for label, value, accent in (
                (_("Invoiced"), (cash or {}).get("invoiced"), GOOD),
                (_("Proposals value"), (cash or {}).get("proposals_value"), PLAIN),
                (_("Collected"), (cash or {}).get("advances"), GOOD),
                (_("Still to collect"), (cash or {}).get("to_collect"), PLAIN),
                (
                    _("Overdue"),
                    (cash or {}).get("overdue"),
                    BAD if flt((cash or {}).get("overdue")) else PLAIN,
                ),
            )
        ]
        if cash
        else None,
        "revenue_bars": slides.bars(
            [
                {
                    "label": r["full_name"],
                    "value": r["invoiced"],
                    "text": slides.whole(r["invoiced"], currency),
                    "color": GOOD,
                }
                for r in revenue
            ]
        ),
        "activity_bars": slides.bars(
            [
                {
                    "label": r["full_name"],
                    "value": r["meetings"] + r["proposals"],
                    "text": _("{0} meetings · {1} proposals").format(
                        r["meetings"], r["proposals"]
                    ),
                    "color": PLAIN,
                }
                for r in sorted(
                    report["team"], key=lambda r: -(r["meetings"] + r["proposals"])
                )[:TEAM_ROWS]
                if r["meetings"] or r["proposals"]
            ]
        ),
        "team_pages": slides.pages(
            [
                {
                    **r,
                    "invoiced_text": "—"
                    if r["invoiced"] is None
                    else slides.whole(r["invoiced"], currency),
                }
                for r in report["team"]
            ],
            TEAM_ROWS,
        ),
    }


def target_card(person: dict, currency: str) -> dict:
    """A person's targets for the slide: each one's reached and set figures in words,
    and the meter's colour (green when reached, red when behind the month's pace)."""

    def text(value, kind):
        if value is None:
            return "—"
        if kind == "Amount":
            return slides.whole(value, currency)
        if kind == "Percent":
            return f"{flt(value):g}%"
        return f"{flt(value):g}"

    rows = []
    for c in person["criteria"]:
        if c["value_type"] == "Text":
            rows.append(
                {
                    "label": c["criterion"],
                    "text": c["kpi_status"] or _("Not done yet"),
                    "percent": 100 if c["kpi_status"] else 0,
                    "color": GOOD if c["kpi_status"] else MUTED,
                }
            )
            continue
        reached = c["percent"] is not None and c["percent"] >= 100
        rows.append(
            {
                "label": c["criterion"],
                "text": _("{0} of {1}").format(
                    text(c["achieved"], c["value_type"]),
                    text(c["target"], c["value_type"]),
                ),
                "percent": c["percent"],
                "color": GOOD if reached else (BAD if c["behind"] else PLAIN),
            }
        )
    reached = sum(
        1
        for c in person["criteria"]
        if c["value_type"] != "Text" and (c["percent"] or 0) >= 100
    )
    return {
        "full_name": person["full_name"],
        "reason": person["reason"],
        "reached": _("{0} reached").format(reached) if reached else "",
        "assigned": _("Set by {0}").format(person["assigned_by_name"])
        if person.get("assigned_by_name")
        else "",
        "rows": rows,
    }


def target_cards(card: dict) -> list[dict]:
    """A person's card split every TARGET_ROWS targets, so every target is shown and
    none runs out of its card; the cards after the first say they go on."""
    chunks = slides.pages(card["rows"], TARGET_ROWS)
    return [
        {
            **card,
            "rows": rows,
            "full_name": card["full_name"]
            if i == 0
            else _("{0} (continued)").format(card["full_name"]),
            "reason": card["reason"] if i == 0 else None,
            "reached": card["reached"] if i == 0 else "",
        }
        for i, rows in enumerate(chunks)
    ]


def stages_when(report: dict) -> str:
    """When the stage figures stand: "on 30 Apr 2026" for a month that is over, else today."""
    on = report.get("stages_on")
    return _("on {0}").format(formatdate(on, "d MMM yyyy")) if on else _("today")


def pdf_tiles(report: dict) -> list[dict]:
    """The number cards, worded here so a translated string isn't split by the
    template's formatter."""
    s = report["summary"]
    before = report["previous"] or {}

    def percent_of_total(count):
        value = share(count, s["total"])
        return _("{0}% of all leads").format(round(value)) if value is not None else ""

    def last_month(key):
        return (
            _("{0} last month").format(before[key])
            if key in before
            else _("this month")
        )

    tiles = [
        (
            _("Total leads"),
            s["total"],
            _("assigned to {0}").format(report["employee_name"])
            if report["kind"] == "employee"
            else _("in the lead database"),
        ),
        (_("Active pipeline"), s["active"], percent_of_total(s["active"])),
        (_("Interested"), s["interested"], percent_of_total(s["interested"])),
        (_("Meetings completed"), s["meetings"], last_month("meetings")),
        (
            _("Proposals sent"),
            s["proposals"],
            _("of {0} meetings").format(s["meetings"]),
        ),
        (
            _("Won"),
            s["won"],
            invoiced_and_paid(report) if report.get("money") else "",
        ),
        (
            _("Closed / lost"),
            s["lost_month"],
            _("{0} in a lost stage {1}").format(s["lost"], stages_when(report)),
        ),
    ]
    return [{"label": label, "value": value, "sub": sub} for label, value, sub in tiles]
