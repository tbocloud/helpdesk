"""The CEO report (docs/ceo-report.md): one month of the whole business on a page. Sales,
accounts, HR, projects, support and marketing, each with one headline figure, its number
cards against the month before and its charts; the Scoreboard's top performers; and the
departments as slides.

It counts nothing of its own that another report already counts: each part asks that
report (`get_report`, `get_head_report`), so its access rules hold and its figures are the
same. The page reads the parts side by side; one the ERP site refuses, or that is slow,
never holds up the rest, and says why instead of showing 0."""

from collections import Counter

import frappe
from frappe import _
from frappe.query_builder.functions import Count, Date
from frappe.utils import cint, flt, formatdate, get_last_day, getdate

from helpdesk import customer_health
from helpdesk import report_slides as slides
from helpdesk.api import (
    dm_report,
    finance_report,
    hr_recruitment,
    hr_report,
    leads,
    project_report,
    sales_report,
)
from helpdesk.api.dashboard import HelpdeskDashboard
from helpdesk.api.dm_report import (
    month_label,
    month_start,
    offered_months,
    pct,
    previous_period,
)
from helpdesk.api.team_dashboard import get_team_dashboard
from helpdesk.company_roles import ticked, ticked_company
from helpdesk.integrations.crm.leads import LeadsError
from helpdesk.project_report_rules import OPEN_STATES
from helpdesk.tasky.permissions import is_tasky_admin
from helpdesk.utils import only_active

# cash that covers fewer months of costs than this is a warning, then a danger
COVER_WATCH, COVER_LOW = 3, 1
# one client owing this share of everything owed is a risk of its own
ONE_CLIENT_PCT = 40
# tickets resolved within SLA under this need a look
SLA_WATCH_PCT = 80
# posts published on time under this need a look
POSTS_WATCH_PCT = 80
# names listed in a sentence, projects listed one by one, and places on a podium
NAMES = 3
# what a card says when there is no figure to give; such a card is not shown
NO_FIGURE = "—"
# bars in a chart of clients, costs or departments; the rest of a longer list is left out
BARS = 8
GOOD, WATCH, BAD = "success", "warning", "danger"


def can_see_report(user: str | None = None) -> bool:
    """System Managers and Agent Managers, the people every report in it is open to, and
    whoever's company role ticks it: each part still keeps its own report's access."""
    user = user or frappe.session.user
    return is_tasky_admin(user) or ticked("ceo-report", user=user)


def require_access():
    if not can_see_report():
        frappe.throw(
            _(
                "Only admins, Agent Managers and roles with it ticked see the CEO report."
            ),
            frappe.PermissionError,
        )


# ------------------------------------------------------------------- endpoints --


@frappe.whitelist()
def get_part(part: str, month: str | None = None) -> dict:
    """One department's month (`month` "2026-12", this month when not given): {key, title,
    available, reason, status, ring, cards, notes, charts, missing, top, month, months}."""
    require_access()
    if part not in PARTS:
        frappe.throw(_("Unknown part of the report."), frappe.ValidationError)
    first = month_start(month)
    return {
        **read_part(part, first),
        "month": str(first)[:7],
        "months": offered_months(),
    }


@frappe.whitelist()
def get_scoreboard(month: str | None = None) -> dict:
    """The month's top performers, as the Scoreboard ranks them: `top` (the first three who
    did enough work to count), `departments` (the best of each one, from the same ranking,
    so the two never disagree) and `champions` (this year's, month by month, as kept when
    each month closed). Only the best who still work here are named: nobody's low place is
    sent, and someone who left gives their place to the next."""
    require_access()
    first = month_start(month)
    board = get_team_dashboard(period="month", day=str(first))
    ranked = [
        {k: person[k] for k in ("user", "name", "score", "department")}
        for person in only_active(board["people"])
        if person["eligible"]
    ]
    best = {}
    for person in ranked:
        if person["department"]:
            best.setdefault(person["department"], person)
    return {
        "month": str(first)[:7],
        "closed": board["period"]["closed"],
        "top": ranked[:NAMES],
        "departments": list(best.values()),
        "champions": [
            {"month": h["start"][:7], **{k: h[k] for k in ("user", "name", "score")}}
            for h in only_active(board["history"][::-1])
            if h["period_type"] == "Month"
        ],
    }


@frappe.whitelist()
def export_pdf(month: str | None = None, sections: str | None = None):
    """Every part as slides, for the same month as the page; `sections`
    ("finance,sales") keeps to those."""
    require_access()
    picked = slides.read_sections(sections, PARTS)
    first = month_start(month)
    parts = [read_part(key, first) for key in PARTS if key in picked]
    slides.send_deck(
        ceo_deck(parts, month_label(first)),
        _("CEO report"),
        f"ceo-report-{str(first)[:7]}",
    )


# -------------------------------------------------------------------- the parts --


def read_part(key: str, first) -> dict:
    part = {
        "key": key,
        "title": part_titles()[key],
        "available": True,
        "reason": None,
        "status": None,
        "ring": None,
        "cards": [],
        "notes": [],
        "charts": [],
        "missing": [],
        "top": None,
    }
    try:
        part.update(PARTS[key](getdate(first)))
    except (LeadsError, frappe.PermissionError) as e:
        # frappe.throw queued the message for a toast; the part shows it in place
        frappe.clear_last_message()
        return unavailable(part, str(e))
    except PartUnavailable as e:
        return unavailable(part, str(e))
    part["status"] = status_of(part["notes"])
    return only_figures(part)


def only_figures(part: dict) -> dict:
    """`part` without the cards and charts that have nothing to show this month, each named
    in `missing` with its reason."""
    cards = [c for c in part["cards"] if c["value"] != NO_FIGURE]
    charts = [c for c in part["charts"] if c["rows"]]
    missing = [
        {"label": c["label"], "reason": c["sub"]}
        for c in part["cards"]
        if c["value"] == NO_FIGURE
    ] + [
        {"label": c["title"], "reason": c["empty"]}
        for c in part["charts"]
        if not c["rows"]
    ]
    return {**part, "cards": cards, "charts": charts, "missing": missing}


class PartUnavailable(Exception):
    """The report behind a part has no figures, with the reason to show."""


def asked(read) -> tuple:
    """(`read()`'s answer, None), or (None, why) when that report refuses: for a figure a
    part can do without."""
    try:
        return read(), None
    except (LeadsError, frappe.PermissionError) as e:
        frappe.clear_last_message()
        return None, str(e)


def unavailable(part: dict, reason: str) -> dict:
    return {**part, "available": False, "reason": reason}


def status_of(notes: list[dict]) -> str:
    """A department is as well as its worst note: act now, watch, or on track."""
    tones = {n["tone"] for n in notes}
    return BAD if BAD in tones else WATCH if WATCH in tones else GOOD


def card(
    key, label, value, sub="", hint="", tone=None, now=None, before=None, text=str
):
    """A number card. `now` and `before` are the bare figures behind a change against the
    month before, which `text` words."""
    changed = now is not None and before is not None
    return {
        "key": key,
        "label": label,
        "value": NO_FIGURE if value is None else str(value),
        "sub": sub,
        "hint": hint,
        "tone": tone,
        "delta": round(flt(now) - flt(before), 2) if changed else None,
        "delta_text": _("{0} last month").format(text(before)) if changed else None,
        "now": flt(now) if changed else None,
        "before": flt(before) if changed else None,
        "before_text": text(before) if changed else None,
    }


def ring(value, label: str) -> dict | None:
    """A department's headline figure out of 100, drawn as a ring; None without one."""
    return (
        None
        if value is None
        else {"percent": round(min(max(flt(value), 0), 100)), "label": label}
    )


def chart(key, title, rows: list[tuple], text=str, kind="bars", empty="", note=""):
    """A chart under a department's cards, from (label, value, tone) rows; blue without a
    tone. A row of nothing is left out. `kind` is "bars", or "donut" for the parts of one
    whole. `empty` says why there is nothing to draw. The slide shows a part's first one."""
    return {
        "key": key,
        "title": title,
        "kind": kind,
        "rows": [
            {
                "label": row[0],
                "value": flt(row[1]),
                "text": text(row[1]),
                "tone": row[2] if len(row) > 2 else "info",
            }
            for row in rows
            if flt(row[1]) > 0
        ],
        "empty": empty or _("Nothing to count this month."),
        "note": note,
    }


def note(text: str, tone: str) -> dict:
    return {"text": text, "tone": tone}


def percent(value) -> str:
    return NO_FIGURE if value is None else f"{value}%"


def some(names: list[str]) -> str:
    """The first few names, and how many more there are."""
    rest = len(names) - NAMES
    listed = ", ".join(names[:NAMES])
    return _("{0} and {1} more").format(listed, rest) if rest > 0 else listed


def finance(first) -> dict:
    report = finance_report.get_report(month=str(first)[:7])
    if not report["available"]:
        raise PartUnavailable(report["message"])
    s, before = report["summary"], report["previous"]
    m = lambda amount: slides.whole(amount, report["currency"])  # noqa: E731
    collected = finance_report.pct(s["collected"], s["invoiced"])
    costs = flt(s["payroll"]) + flt(s["expenses"])
    costs_before = (
        flt(before.get("payroll")) + flt(before.get("expenses")) if before else None
    )
    cover = (
        round(max(flt(s["closing_balance"]), 0) / costs_before, 1)
        if costs_before
        else None
    )
    owing = max(
        report["receivables"], key=lambda r: flt(r["outstanding"]), default=None
    )
    owing_pct = (
        finance_report.pct(owing["outstanding"], s["outstanding"]) if owing else None
    )
    late = sum(
        finance_report.overdue(r, finance_report.LATE_BUCKETS)
        for r in report["receivables"]
    )
    paid = sum(cint(d.get("employees")) for d in report["payroll"]["by_department"])
    low_collection = (
        collected is not None and collected < finance_report.LOW_COLLECTION_PCT
    )
    cover_tone = (
        None
        if cover is None
        else BAD
        if cover < COVER_LOW
        else WATCH
        if cover < COVER_WATCH
        else GOOD
    )
    one_client = owing_pct is not None and owing_pct >= ONE_CLIENT_PCT

    def change(key):
        return {"now": s[key], "before": before.get(key), "text": m}

    cards = [
        card(
            "invoiced",
            _("Invoiced"),
            m(s["invoiced"]),
            hint=_("The month's sales invoices, tax included."),
            **change("invoiced"),
        ),
        card(
            "collected",
            _("Collected"),
            m(s["collected"]),
            _("{0} of the month's invoicing").format(percent(collected))
            if collected is not None
            else "",
            _("Client payments received in the month, whichever invoice they pay."),
            WATCH if low_collection else GOOD if collected is not None else None,
            **change("collected"),
        ),
        card(
            "outstanding",
            _("Outstanding"),
            m(s["outstanding"]),
            _("{0} is over 60 days late").format(m(late)) if late else "",
            _("What clients still owe at the end of the month, on every invoice."),
            BAD if late else None,
            **change("outstanding"),
        ),
        card(
            "costs",
            _("Payroll and expenses"),
            m(costs),
            _("{0} payroll, {1} expenses").format(m(s["payroll"]), m(s["expenses"])),
            _(
                "Gross pay on the month's salary slips, plus expense claims and purchase bills. Payroll is 0 until the month's slips are made."
            ),
            now=costs,
            before=costs_before,
            text=m,
        ),
        card(
            "net_cash",
            _("Net cash flow"),
            m(s["net_cash_flow"]),
            hint=_("Money into the cash and bank accounts, less money out of them."),
            tone=BAD if flt(s["net_cash_flow"]) < 0 else GOOD,
            **change("net_cash_flow"),
        ),
        card(
            "cash",
            _("Cash and bank"),
            m(s["closing_balance"]),
            hint=_("The balance of every cash and bank account at the month's end."),
            **change("closing_balance"),
        ),
        card(
            "cover",
            _("Cash cover"),
            None if cover is None else _("{0} months").format(cover),
            _("at last month's costs")
            if cover is not None
            else _("no costs last month to go by"),
            _(
                "How long the cash and bank balance would pay last month's payroll and expenses if nothing more came in."
            ),
            cover_tone,
        ),
        card(
            "per_person",
            _("Invoiced per person"),
            m(flt(s["invoiced"]) / paid) if paid else None,
            _("{0} people paid").format(paid) if paid else _("no salary slips yet"),
            _("The month's invoicing divided by the people on its payroll."),
        ),
    ]
    notes = []
    if cover_tone in (WATCH, BAD):
        notes.append(
            note(
                _("Cash covers {0} months of costs at last month's level.").format(
                    cover
                ),
                cover_tone,
            )
        )
    if late:
        notes.append(
            note(_("{0} owed by clients is over 60 days late.").format(m(late)), BAD)
        )
    if one_client:
        notes.append(
            note(
                _("{0} owes {1} of everything outstanding ({2}).").format(
                    finance_report.client_name(owing),
                    percent(owing_pct),
                    m(owing["outstanding"]),
                ),
                WATCH,
            )
        )
    if low_collection:
        notes.append(
            note(
                _("Only {0} of the month's invoicing was collected.").format(
                    percent(collected)
                ),
                WATCH,
            )
        )
    if flt(s["net_cash_flow"]) < 0:
        notes.append(
            note(
                _("{0} more went out than came in.").format(m(-s["net_cash_flow"])),
                WATCH,
            )
        )
    if before and flt(s["invoiced"]) > flt(before.get("invoiced")):
        notes.append(
            note(
                _("Invoicing is up on last month: {0} against {1}.").format(
                    m(s["invoiced"]), m(before.get("invoiced"))
                ),
                GOOD,
            )
        )
    labels = finance_report.bucket_labels()
    clients = sorted(report["receivables"], key=lambda r: -flt(r["invoiced"]))
    spent = [
        (_("Payroll"), s["payroll"]),
        *(
            (c["category"], c["amount"])
            for c in (report.get("expenses") or {}).get("by_category") or []
        ),
    ]
    charts = [
        chart(
            "money",
            _("Money this month"),
            [
                (_("Invoiced"), s["invoiced"]),
                (_("Collected"), s["collected"]),
                (_("Payroll and expenses"), costs),
            ],
            m,
        ),
        chart(
            "owed",
            _("Money owed, by how late it is"),
            [
                (
                    labels[key],
                    sum(flt((r["buckets"] or {}).get(key)) for r in clients),
                    finance_report.BUCKET_TONES.get(key, BAD),
                )
                for key in finance_report.BUCKETS
            ],
            m,
            empty=_("No client owes anything."),
        ),
        chart(
            "clients",
            _("Top clients by invoicing"),
            [
                (finance_report.client_name(r), r["invoiced"], GOOD)
                for r in clients[:BARS]
            ],
            m,
            empty=_("Nothing was invoiced this month."),
        ),
        chart(
            "spent",
            _("Where the money went"),
            sorted(spent, key=lambda row: -flt(row[1]))[:BARS],
            m,
            empty=_("No costs are recorded for this month yet."),
        ),
    ]
    return {
        "ring": ring(collected, _("of invoicing collected")),
        "cards": cards,
        "notes": notes,
        "charts": charts,
    }


def sales(first) -> dict:
    report = sales_report.get_head_report(month=str(first)[:7], brief=1)
    s, before, deals = report["summary"], report["previous"] or {}, report["money"]
    win_rate = pct(s["won"], s["won"] + s["lost_month"])
    n = slides.number

    def change(key):
        return {"now": s[key], "before": before.get(key), "text": n}

    cards = [
        card(
            "new_leads",
            _("New leads"),
            n(s["new"]),
            hint=_("Leads that came in during the month."),
            **change("new"),
        ),
        card(
            "pipeline",
            _("Active pipeline"),
            n(s["active"]),
            _("{0} interested").format(n(s["interested"])),
            _(
                "Leads still being worked: at the month's end for a past month, today for this one."
            ),
        ),
        card(
            "meetings",
            _("Meetings held"),
            n(s["meetings"]),
            hint=_("Meetings completed with leads in the month."),
            **change("meetings"),
        ),
        card(
            "proposals",
            _("Proposals sent"),
            n(s["proposals"]),
            _("worth {0}").format(
                slides.whole(deals["proposals_value"], report["currency"])
            )
            if deals
            else "",
            _("Leads sent a proposal in the month, each counted once."),
            **change("proposals"),
        ),
        card(
            "won",
            _("Deals won"),
            n(s["won"]),
            _("{0} of deals decided").format(percent(win_rate))
            if win_rate is not None
            else "",
            _(
                "Leads won in the month, and their share of the leads won or lost in it."
            ),
            GOOD if s["won"] else None,
            **change("won"),
        ),
        card(
            "follow_ups",
            _("Follow-ups overdue"),
            n(s["overdue"]),
            _("right now"),
            _("Leads whose next follow-up day has passed, whichever month is picked."),
            BAD if s["overdue"] else GOOD,
        ),
    ]
    notes = []
    if s["overdue"]:
        notes.append(
            note(_("{0} lead follow-ups are overdue.").format(n(s["overdue"])), WATCH)
        )
    if s["stale"]:
        notes.append(
            note(
                _("{0} leads have had no contact for {1} days or more.").format(
                    n(s["stale"]), s["stale_days"]
                ),
                WATCH,
            )
        )
    if not s["won"]:
        notes.append(note(_("No deal was won this month."), WATCH))
    sellers = sorted(
        (r for r in only_active(report["team"]) if r["won"]),
        key=lambda r: (-r["won"], r["full_name"]),
    )
    if sellers:
        best = sellers[0]
        notes.append(
            note(
                _("{0} won the most deals: {1}.").format(
                    best["full_name"], best["won"]
                ),
                GOOD,
            )
        )
    overview = lead_overview(first)
    charts = [
        chart(
            "funnel",
            _("From new lead to won"),
            [
                (_("New leads"), s["new"]),
                (_("Meetings held"), s["meetings"]),
                (_("Proposals sent"), s["proposals"]),
                (_("Deals won"), s["won"], GOOD),
            ],
            n,
        ),
        chart(
            "stages",
            _("Pipeline by stage"),
            [
                (_(row["stage"]), row["count"])
                for row in report["pipeline"]
                if row["type"] in sales_report.WORKING_TYPES
            ],
            n,
            empty=_("No leads are being worked."),
        ),
        chart(
            "lost",
            _("Why deals were lost"),
            [
                (
                    _(row["reason"]) if row["reason"] else _("No reason given"),
                    row["count"],
                    BAD,
                )
                for row in (overview.get("lost_reasons") or [])[:BARS]
            ],
            n,
            empty=_("No deal was lost this month."),
        ),
    ]
    return {
        "ring": ring(win_rate, _("of deals decided were won")),
        "cards": cards,
        "notes": notes,
        "charts": charts,
        "top": {
            "title": _("Top sellers"),
            "about": _("The most deals won in the month."),
            "people": [
                {
                    "user": r["user"],
                    "name": r["full_name"],
                    "value": n(r["won"]),
                    "sub": _("deal won") if r["won"] == 1 else _("deals won"),
                }
                for r in sellers[:NAMES]
            ],
        },
    }


def lead_overview(first) -> dict:
    """The month's leads on the ERP site, the read the Sales Head report starts from (kept
    for a few minutes, so asking again is free). Its reader must see that report."""
    leads.require_leads()
    sales_report.require_head()
    return sales_report.read_overview(sales_report.month_bounds(first), None, 0)


def people(first) -> dict:
    report = hr_report.get_report(month=str(first)[:7])
    s, before = report["summary"], report["previous"]
    support, top = (only_active(report["highlights"][k]) for k in ("support", "top"))
    level = slides.RATING_TONES.get(s["level"])

    def change(key, text=str):
        return {"now": s[key], "before": before.get(key), "text": text}

    cards = [
        card(
            "people",
            _("People"),
            s["employees"],
            "" if s["employees"] is not None else (report["erp"]["reason"] or ""),
            _("Active employees who had joined by the month's end."),
            **change("employees"),
        ),
        card(
            "score",
            _("Performance score"),
            s["score"],
            _(s["level"]) if s["level"] else _("nothing to rate yet"),
            _(
                "The average score out of 100 of everyone with work in the month, as the HR report rates it."
            ),
            level,
            **change("score"),
        ),
        card(
            "utilization",
            _("Available hours used"),
            percent(s["utilization_pct"]),
            _("{0} hours logged").format(slides.number(s["hours"])),
            _("Hours logged on timesheets, out of the team's working hours."),
            **change("utilization_pct", percent),
        ),
        card(
            "on_time",
            _("Tasks done on time"),
            percent(s["timely_pct"]),
            _("{0} of {1} tasks completed").format(s["completed"], s["assigned"]),
            _("Of the completed tasks that had a due date, the share done by it."),
            **change("timely_pct", percent),
        ),
        card(
            "leave",
            _("Leave taken"),
            _("{0} days").format(s["leave_days"]),
            hint=_("Days of approved leave in the month, everyone's together."),
            **change("leave_days"),
        ),
        card(
            "need_support",
            _("People who need support"),
            len(support),
            hint=_(
                "People with a low score or many overdue tasks, as the HR report lists them."
            ),
            tone=WATCH if support else GOOD,
        ),
    ]
    notes = []
    if support:
        notes.append(
            note(
                _("Need support: {0}.").format(some([p["name"] for p in support])),
                WATCH,
            )
        )
    if s["overdue"]:
        notes.append(
            note(
                _("{0} of the month's tasks are still overdue.").format(s["overdue"]),
                WATCH,
            )
        )
    if top:
        notes.append(
            note(_("Top performers: {0}.").format(some([p["name"] for p in top])), GOOD)
        )
    hours, leave = Counter(), Counter()
    for person in report["people"]:
        hours[person["department"] or _("No department")] += flt(person["hours"])
    for person in report["leaves"]:
        for taken in person["leaves"]:
            leave[taken["leave_type"] or _("No type")] += flt(taken["days"])
    charts = [
        chart(
            "tasks",
            _("The month's tasks"),
            [
                (_("Done on time"), s["on_time"], GOOD),
                (_("Done late"), s["late"], WATCH),
                (_("Still overdue"), s["overdue"], BAD),
            ],
            kind="donut",
        ),
        chart(
            "departments",
            _("People by department"),
            [
                (d["department"] or _("No department"), d["count"])
                for d in report["by_department"][:BARS]
            ],
        ),
        chart(
            "hours",
            _("Hours logged by department"),
            hours.most_common(BARS),
            lambda h: _("{0} h").format(hr_report.tidy(h)),
            empty=_("No hours were logged this month."),
        ),
        chart(
            "leave_types",
            _("Leave by type"),
            leave.most_common(BARS),
            lambda d: _("{0} days").format(hr_report.tidy(d)),
            empty=_("Nobody took leave this month."),
        ),
        hiring(first),
    ]
    return {
        "ring": ring(s["score"], _("average performance score")),
        "cards": cards,
        "notes": notes,
        "charts": charts,
    }


def hiring(first) -> dict:
    """The month's recruitment, from application to joining."""
    report, reason = asked(lambda: hr_recruitment.get_report(month=str(first)[:7]))
    s = (report or {}).get("summary") or {}
    return chart(
        "hiring",
        _("Hiring"),
        [
            (_("Applicants"), s.get("applicants")),
            (_("Interviews"), s.get("interviews")),
            (_("Offers made"), s.get("offers")),
            (_("Joined"), s.get("joined"), GOOD),
        ],
        empty=reason
        or report.get("error")
        or report.get("missing")
        or _("No hiring this month."),
    )


def projects(first) -> dict:
    report = project_report.get_report(
        from_date=str(first), to_date=str(get_last_day(first))
    )
    s, rows = report["summary"], report["projects"]
    paid_for = report["erp"]["available"]
    running = sum(s[state] for state in OPEN_STATES)
    cards = [
        card(
            "open",
            _("Open projects"),
            running,
            _("{0} completed").format(s["completed"]),
            _("Projects worked on or due in the month, with their status as of today."),
        ),
        card(
            "delayed",
            _("Delayed"),
            s["delayed"],
            hint=_("Open projects past their end date."),
            tone=BAD if s["delayed"] else GOOD,
        ),
        card(
            "progress",
            _("Average progress"),
            percent(s["open_completion_pct"]),
            _("across open projects"),
            _("The average share of tasks done on the open projects."),
        ),
        card(
            "attention",
            _("Need attention"),
            s["attention"],
            hint=_(
                "Projects that are late, over their hours, behind on payments or with an expired AMC."
            ),
            tone=WATCH if s["attention"] else GOOD,
        ),
        card(
            "payments",
            _("Overdue payments"),
            s["overdue_payments"] if paid_for else None,
            _("projects") if paid_for else (report["erp"]["reason"] or ""),
            _("Projects with an invoice past its due date."),
            (BAD if s["overdue_payments"] else GOOD) if paid_for else None,
        ),
        card(
            "amc",
            _("Under AMC"),
            s["under_amc"],
            _("{0} expired").format(s["amc_expired"]),
            _("Projects under an annual maintenance contract."),
            WATCH if s["amc_expired"] else None,
        ),
    ]
    # the latest first: a late open project is the one a client is waiting for
    risky = sorted(
        (r for r in rows if r["attention"]), key=lambda r: -(r["days_late"] or 0)
    )
    notes = [
        note(
            f"{r['project_name']}: {', '.join(r['attention'])}.",
            BAD if r["days_late"] else WATCH,
        )
        for r in risky[:NAMES]
    ]
    if len(risky) > NAMES:
        notes.append(
            note(
                _("{0} more projects need attention.").format(len(risky) - NAMES), WATCH
            )
        )
    if running and not s["delayed"]:
        notes.append(note(_("No open project is past its end date."), GOOD))
    tones = {"pending": "neutral", "delayed": BAD, "on_hold": WATCH, "completed": GOOD}
    late = sorted((r for r in rows if r["days_late"]), key=lambda r: -r["days_late"])
    charts = [
        chart(
            "states",
            _("Projects by status"),
            [
                (label, s[state], tones.get(state, "info"))
                for state, label in project_report.state_labels().items()
                if state != "cancelled"
            ],
            kind="donut",
            empty=_("No project ran in this month."),
            note=_("As of today, whichever month is picked."),
        ),
        chart(
            "late",
            _("Most delayed projects"),
            [(r["project_name"], r["days_late"], BAD) for r in late[:BARS]],
            lambda d: _("{0} days").format(d),
            empty=_("No open project is past its end date."),
        ),
    ]
    return {
        "ring": ring(s["open_completion_pct"], _("average progress")),
        "cards": cards,
        "notes": notes,
        "charts": charts,
    }


def support(first) -> dict:
    """The tickets, counted as the ticket dashboard counts them, for whole months."""
    before_first, before_last = previous_period(first, get_last_day(first), False)
    now = ticket_month(first, get_last_day(first))
    before = ticket_month(before_first, before_last)
    met, waiting = now["sla_pct"], open_tickets()

    def change(key, text=str):
        return {"now": now[key], "before": before[key], "text": text}

    cards = [
        card(
            "tickets",
            _("New tickets"),
            now["created"],
            hint=_("Tickets created in the month."),
            **change("created"),
        ),
        card(
            "resolved",
            _("Resolved"),
            now["resolved"],
            hint=_("Tickets resolved in the month, whenever they were created."),
            **change("resolved"),
        ),
        card(
            "open_tickets",
            _("Open now"),
            waiting,
            _("right now"),
            _("Tickets still open, whichever month is picked."),
        ),
        card(
            "sla",
            _("Resolved within SLA"),
            percent(met),
            hint=_("Of the month's tickets that are resolved, the share within SLA."),
            tone=None if met is None else WATCH if met < SLA_WATCH_PCT else GOOD,
            **change("sla_pct", percent),
        ),
    ]
    notes = []
    if met is not None and met < SLA_WATCH_PCT:
        notes.append(
            note(
                _("Only {0} of resolved tickets were within SLA.").format(percent(met)),
                WATCH,
            )
        )
    if now["created"] > now["resolved"]:
        notes.append(
            note(
                _("More tickets came in ({0}) than were resolved ({1}).").format(
                    now["created"], now["resolved"]
                ),
                WATCH,
            )
        )
    elif now["resolved"]:
        notes.append(
            note(
                _("The team resolved as many tickets as came in, or more: {0}.").format(
                    now["resolved"]
                ),
                GOOD,
            )
        )
    charts = [
        chart(
            "tickets",
            _("Tickets this month"),
            [
                (_("New tickets"), now["created"]),
                (_("Resolved"), now["resolved"], GOOD),
            ],
        ),
        chart("weeks", _("New tickets by week"), tickets_by_week(first)),
        chart("types", _("New tickets by type"), tickets_by_type(first)[:BARS]),
        health_chart(),
    ]
    return {
        "ring": ring(met, _("resolved within SLA")),
        "cards": cards,
        "notes": notes,
        "charts": charts,
    }


def tickets_by(field, first) -> list[tuple]:
    """(value, count) of the month's new tickets by `field(ticket)`, in the same scope as
    the cards."""
    board = ticket_board(first, get_last_day(first))
    value = field(board.ticket)
    query = (
        frappe.qb.from_(board.ticket)
        .select(value, Count(board.ticket.name))
        .where(board.ticket.creation >= board.from_date)
        .where(board.ticket.creation < board.to_date_next)
        .groupby(value)
    )
    for condition in board.qb_conds:
        query = query.where(condition)
    return list(query.run())


def tickets_by_type(first) -> list[tuple]:
    counts = tickets_by(lambda ticket: ticket.ticket_type, first)
    return sorted(
        ((kind or _("No type"), count) for kind, count in counts),
        key=lambda row: -row[1],
    )


def tickets_by_week(first) -> list[tuple]:
    """The month in sevens from the 1st, each with its new tickets."""
    counts = dict(tickets_by(lambda ticket: Date(ticket.creation), first))
    last, rows = getdate(get_last_day(first)), []
    for start in range(1, last.day + 1, 7):
        days = [
            first.replace(day=d) for d in range(start, min(start + 6, last.day) + 1)
        ]
        rows.append(
            (
                f"{days[0].day}–{formatdate(days[-1], 'd MMM')}",
                sum(counts.get(day, 0) for day in days),
            )
        )
    return rows


def health_chart() -> dict:
    """The customers by health, as the customer pages judge it now: those the person may
    read, without the ones there is nothing to judge on."""
    health = customer_health.all_health()
    counts = Counter(
        health[name]["status"] for name in customer_health.readable(health)
    )
    unjudged = counts[customer_health.NO_DATA]
    return chart(
        "health",
        _("Customer health"),
        [
            (_("Healthy"), counts[customer_health.HEALTHY], GOOD),
            (_("Watch"), counts[customer_health.WATCH], WATCH),
            (_("At risk"), counts[customer_health.AT_RISK], BAD),
        ],
        kind="donut",
        empty=_("No customer has enough activity to judge yet."),
        note=_("As of today. {0} customers have nothing to judge yet.").format(unjudged)
        if unjudged
        else _("As of today."),
    )


def marketing(first) -> dict:
    """The leads by where they came from (TBO's own), and the posts the Digital team
    published for clients. Each has its own readers, so one can be missing."""
    overview, no_leads = asked(lambda: lead_overview(first))
    report, no_posts = asked(lambda: dm_report.get_report(month=str(first)[:7]))
    if overview is None and report is None:
        raise PartUnavailable(no_leads)
    sources = sorted(
        (
            (
                r.get("value") or _("No source"),
                cint(r["new"]),
                cint(r["won"]),
            )
            for r in (overview or {}).get("by_source") or []
        ),
        key=lambda row: (-row[1], -row[2], row[0]),
    )
    department = (report or {}).get("department") or {}
    posts = department.get("posts") or {}
    before = (department.get("previous") or {}).get("posts") or {}
    on_time = posts.get("on_time_pct")

    def change(key, text=str):
        return {"now": posts.get(key), "before": before.get(key), "text": text}

    cards = [
        card(
            "source_leads",
            _("New leads"),
            None if overview is None else slides.number(sum(r[1] for r in sources)),
            no_leads or "",
            _("Leads that came in during the month, from every source."),
        ),
        card(
            "best_source",
            _("Best source"),
            sources[0][0] if sources and sources[0][1] else None,
            _("{0} new, {1} won").format(*sources[0][1:])
            if sources and sources[0][1]
            else no_leads or _("no new leads yet"),
            _("The source most of the month's new leads came from."),
        ),
        card(
            "published",
            _("Client posts published"),
            posts.get("published"),
            _("{0} planned").format(posts["posts"]) if posts else no_posts or "",
            _("Posts the Digital team planned for clients in the month and published."),
            **change("published"),
        ),
        card(
            "posts_on_time",
            _("Posts published on time"),
            percent(on_time),
            _("{0} missed").format(posts["missed"]) if posts else no_posts or "",
            _("Of the month's published posts, the share out by their posting time."),
            tone=None
            if on_time is None
            else WATCH
            if on_time < POSTS_WATCH_PCT
            else GOOD,
            **change("on_time_pct", percent),
        ),
    ]
    notes = []
    if on_time is not None and on_time < POSTS_WATCH_PCT:
        notes.append(
            note(
                _("Only {0} of published posts went out on time.").format(
                    percent(on_time)
                ),
                WATCH,
            )
        )
    if posts.get("missed"):
        notes.append(
            note(_("{0} planned posts were missed.").format(posts["missed"]), WATCH)
        )
    winner = max(sources, key=lambda r: r[2], default=None)
    if winner and winner[2]:
        notes.append(
            note(
                _("{0} brought the most deals won: {1}.").format(winner[0], winner[2]),
                GOOD,
            )
        )
    charts = [
        chart(
            "sources",
            _("New leads by source"),
            [row[:2] for row in sources[:BARS]],
            slides.number,
            empty=no_leads or _("No new leads this month."),
        ),
        chart(
            "source_wins",
            _("Deals won by source"),
            [
                (label, won, GOOD)
                for label, _new, won in sorted(sources, key=lambda r: -r[2])[:BARS]
            ],
            slides.number,
            empty=no_leads or _("No deal was won this month."),
        ),
        chart(
            "posts",
            _("Client posts"),
            [
                (_("On time"), posts.get("on_time"), GOOD),
                (_("Late"), posts.get("published", 0) - posts.get("on_time", 0), WATCH),
                (_("Missed"), posts.get("missed"), BAD),
                (_("Still to come"), posts.get("upcoming"), "neutral"),
            ],
            kind="donut",
            empty=no_posts or _("No posts were planned this month."),
        ),
    ]
    return {
        "ring": ring(on_time, _("of published posts were on time")),
        "cards": cards,
        "notes": notes,
        "charts": charts,
    }


def ticket_scope() -> dict:
    """Which tickets the support part counts, as the ticket dashboard's filters: all of them
    for an admin; the company's, or their own, for someone only their role's tick lets in."""
    user = frappe.session.user
    if is_tasky_admin(user):
        return {}
    company = ticked_company("ceo-report", user=user)
    return {"division": company} if company else {"agent": user}


def ticket_board(first, last) -> HelpdeskDashboard:
    return HelpdeskDashboard(
        frappe._dict(from_date=str(first), to_date=str(last), **ticket_scope())
    )


def ticket_month(first, last) -> dict:
    board = ticket_board(first, last)
    ticket = board.ticket
    done = ticket.status.isin(board.resolved_statuses or [""])
    settled = board.get_metric_data(ticket.name, Count, done)[0]
    fulfilled = board.get_metric_data(
        ticket.name, Count, done & (ticket.agreement_status == "Fulfilled")
    )[0]
    return {
        "created": board.get_metric_data(ticket.name, Count)[0],
        "resolved": board.get_metric_data(
            ticket.name, Count, done, ticket.resolution_date
        )[0],
        "sla_pct": pct(fulfilled, settled),
    }


def open_tickets() -> int:
    board = ticket_board(getdate(), getdate())
    query = (
        frappe.qb.from_(board.ticket)
        .select(Count(board.ticket.name))
        .where(board.ticket.status.isin(board.open_statuses or [""]))
    )
    for condition in board.qb_conds:
        query = query.where(condition)
    return query.run()[0][0]


# in the order the page and the slides show them
PARTS = {
    "sales": sales,
    "finance": finance,
    "people": people,
    "projects": projects,
    "support": support,
    "marketing": marketing,
}


def part_titles() -> dict:
    return {
        "sales": _("Sales"),
        "finance": _("Accounts"),
        "people": _("HR"),
        "projects": _("Projects"),
        "support": _("Support"),
        "marketing": _("Marketing"),
    }


# ------------------------------------------------------------------- the slides --


def tone_labels() -> dict:
    return {GOOD: _("Good"), WATCH: _("Watch"), BAD: _("Act now")}


def ceo_deck(parts: list[dict], month: str) -> "slides.Deck":
    title = _("CEO report")
    deck = slides.Deck(f"{title} · {month}", _("Confidential") + " · " + month)
    ready = {p["key"]: {c["key"]: c for c in p["cards"]} for p in parts}
    # the cover takes the first four there are: the later ones stand in for a refused part
    hero = [
        (ready[part][key]["label"], ready[part][key]["value"])
        for part, key in (
            ("finance", "invoiced"),
            ("finance", "cash"),
            ("sales", "won"),
            ("projects", "open"),
            ("people", "people"),
            ("support", "tickets"),
        )
        if key in ready.get(part, {})
    ]
    deck.cover(
        title,
        month,
        _("Every department on a few pages.")
        if len(parts) == len(PARTS)
        else " · ".join(p["title"] for p in parts),
        hero,
    )
    labels = tone_labels()
    status = {GOOD: _("On track"), WATCH: _("Watch"), BAD: _("Act now")}
    deck.tiles(
        _("How each department is doing"),
        _("Each one is as well as its most serious point on the next slide."),
        [
            {
                "label": p["title"],
                "value": status[p["status"]] if p["available"] else _("Not available"),
                "sub": first_point(p),
                "tone": p["status"] or "neutral",
            }
            for p in parts
        ],
        per_row=3,
    )
    points = [
        {"text": f"{p['title']}: {n['text']}", "tone": n["tone"]}
        for p in parts
        for n in p["notes"]
    ]
    decide = sorted(
        (n for n in points if n["tone"] != GOOD), key=lambda n: n["tone"] != BAD
    )
    well = [n for n in points if n["tone"] == GOOD]
    if decide:
        deck.notes(_("Needs your attention"), None, decide, labels)
    if well:
        deck.notes(_("Going well"), None, well, labels)
    for p in parts:
        if not p["available"]:
            deck.notes(
                p["title"],
                None,
                [{"text": p["reason"], "tone": WATCH}],
                {WATCH: _("Not available")},
            )
            continue
        deck.tiles(
            p["title"],
            _("{0}, with last month under the figures that have one.").format(month),
            [
                {
                    "label": c["label"],
                    "value": c["value"],
                    "sub": " · ".join(filter(None, (c["delta_text"], c["sub"]))),
                    # a card that says neither good nor bad is blue, never a palette red
                    "tone": c["tone"] or "info",
                }
                for c in p["cards"]
            ],
            chart=p["charts"]
            and {
                "title": p["charts"][0]["title"],
                "kind": "bars",
                "data": slides.bar_chart(
                    [
                        (row["label"], row["value"], row["text"], row["tone"])
                        for row in p["charts"][0]["rows"]
                    ]
                ),
                "empty": p["charts"][0]["empty"],
                # clear of the foot when a card's small print takes two lines
                "height": 185,
            },
            per_row=4 if len(p["cards"]) in (4, 8) else 3,
        )
    return deck


def first_point(part: dict) -> str:
    if not part["available"]:
        return part["reason"]
    worst = next((n for n in part["notes"] if n["tone"] == part["status"]), None)
    return worst["text"] if worst else _("Nothing needs attention.")
