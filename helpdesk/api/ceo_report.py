"""The CEO report (docs/ceo-report.md): one month of the whole business on a page. Finance,
sales, people, projects and support, each with its number cards against the month before,
what needs a decision and what is going well, and the same as slides.

It counts nothing of its own that another report already counts: each part asks that
report (`get_report`, `get_head_report`), so its access rules hold and its figures are the
same. The page reads the parts side by side; one the ERP site refuses, or that is slow,
never holds up the rest, and says why instead of showing 0."""

import frappe
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import cint, flt, get_last_day, getdate

from helpdesk import report_slides as slides
from helpdesk.api import finance_report, hr_report, project_report, sales_report
from helpdesk.api.dashboard import HelpdeskDashboard
from helpdesk.api.dm_report import (
    month_label,
    month_start,
    offered_months,
    pct,
    previous_period,
)
from helpdesk.company_roles import ticked, ticked_company
from helpdesk.integrations.crm.leads import LeadsError
from helpdesk.project_report_rules import OPEN_STATES
from helpdesk.tasky.permissions import is_tasky_admin

# cash that covers fewer months of costs than this is a warning, then a danger
COVER_WATCH, COVER_LOW = 3, 1
# one client owing this share of everything owed is a risk of its own
ONE_CLIENT_PCT = 40
# tickets resolved within SLA under this need a look
SLA_WATCH_PCT = 80
# names listed in a sentence, and projects listed one by one
NAMES = 3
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
    available, reason, status, cards, notes, months}."""
    require_access()
    if part not in PARTS:
        frappe.throw(_("Unknown part of the report."), frappe.ValidationError)
    return {**read_part(part, month_start(month)), "months": offered_months()}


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
        "cards": [],
        "notes": [],
        "chart": None,
    }
    try:
        part["cards"], part["notes"], part["chart"] = PARTS[key](getdate(first))
    except (LeadsError, frappe.PermissionError) as e:
        # frappe.throw queued the message for a toast; the part shows it in place
        frappe.clear_last_message()
        return unavailable(part, str(e))
    except PartUnavailable as e:
        return unavailable(part, str(e))
    part["status"] = status_of(part["notes"])
    return part


class PartUnavailable(Exception):
    """The report behind a part has no figures, with the reason to show."""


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
        "value": "—" if value is None else str(value),
        "sub": sub,
        "hint": hint,
        "tone": tone,
        "delta": round(flt(now) - flt(before), 2) if changed else None,
        "delta_text": _("{0} last month").format(text(before)) if changed else None,
    }


def chart(title: str, rows: list[tuple], text=str) -> dict:
    """The bars under a department's cards on its slide, from (label, value) rows; a row
    of nothing is left out."""
    return {
        "title": title,
        "rows": [
            (label, value, text(value)) for label, value in rows if flt(value) > 0
        ],
    }


def note(text: str, tone: str) -> dict:
    return {"text": text, "tone": tone}


def percent(value) -> str:
    return "—" if value is None else f"{value}%"


def some(names: list[str]) -> str:
    """The first few names, and how many more there are."""
    rest = len(names) - NAMES
    listed = ", ".join(names[:NAMES])
    return _("{0} and {1} more").format(listed, rest) if rest > 0 else listed


def finance(first) -> tuple[list, list, dict]:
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
    bars = chart(
        _("Money this month"),
        [
            (_("Invoiced"), s["invoiced"]),
            (_("Collected"), s["collected"]),
            (_("Payroll and expenses"), costs),
        ],
        m,
    )
    return cards, notes, bars


def sales(first) -> tuple[list, list, dict]:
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
    best = max(report["team"], key=lambda r: r["won"], default=None)
    if best and best["won"]:
        notes.append(
            note(
                _("{0} won the most deals: {1}.").format(
                    best["full_name"], best["won"]
                ),
                GOOD,
            )
        )
    bars = chart(
        _("From new lead to won"),
        [
            (_("New leads"), s["new"]),
            (_("Meetings held"), s["meetings"]),
            (_("Proposals sent"), s["proposals"]),
            (_("Deals won"), s["won"]),
        ],
        n,
    )
    return cards, notes, bars


def people(first) -> tuple[list, list, dict]:
    report = hr_report.get_report(month=str(first)[:7])
    s, before = report["summary"], report["previous"]
    support, top = report["highlights"]["support"], report["highlights"]["top"]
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
    bars = chart(
        _("The month's tasks"),
        [
            (_("Done on time"), s["on_time"]),
            (_("Done late"), s["late"]),
            (_("Still overdue"), s["overdue"]),
        ],
    )
    return cards, notes, bars


def projects(first) -> tuple[list, list, dict]:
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
    bars = chart(
        _("Projects by status"),
        [
            (label, s[state])
            for state, label in project_report.state_labels().items()
            if state != "cancelled"
        ],
    )
    return cards, notes, bars


def support(first) -> tuple[list, list, dict]:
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
    bars = chart(
        _("Tickets this month"),
        [(_("New tickets"), now["created"]), (_("Resolved"), now["resolved"])],
    )
    return cards, notes, bars


def ticket_scope() -> dict:
    """Which tickets the support part counts, as the ticket dashboard's filters: all of them
    for an admin; the company's, or their own, for someone only their role's tick lets in."""
    user = frappe.session.user
    if is_tasky_admin(user):
        return {}
    company = ticked_company("ceo-report", user=user)
    return {"division": company} if company else {"agent": user}


def ticket_month(first, last) -> dict:
    board = HelpdeskDashboard(
        frappe._dict(from_date=str(first), to_date=str(last), **ticket_scope())
    )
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
    today = str(getdate())
    board = HelpdeskDashboard(
        frappe._dict(from_date=today, to_date=today, **ticket_scope())
    )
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
    "finance": finance,
    "sales": sales,
    "people": people,
    "projects": projects,
    "support": support,
}


def part_titles() -> dict:
    return {
        "finance": _("Finance"),
        "sales": _("Sales"),
        "people": _("People (HR)"),
        "projects": _("Projects"),
        "support": _("Support"),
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
        _("Finance, sales, people, projects and support on a few pages.")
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
            chart={
                "title": p["chart"]["title"],
                "kind": "bars",
                "data": slides.bar_chart(
                    [(*row, "info") for row in p["chart"]["rows"]]
                ),
                "empty": _("Nothing to count this month."),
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
