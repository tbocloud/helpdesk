"""The Project Head report's rules (docs/project-head-report.md, "The rules"): what counts
as due, late, over the estimate, collected or expiring. The page, the PDF and the Excel
file all take their figures from here, so the same number reads the same everywhere.

`rows` are the report's project rows (helpdesk.api.project_report.project_rows)."""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, formatdate, getdate

from helpdesk.amc import AMC_EXPIRED
from helpdesk.helpdesk.doctype.hd_signoff_template.hd_signoff_template import UAT_STAGES

SETTINGS = "HD Work Settings"
# a project's status for the report, from its status, end date and work so far
STATES = ("active", "pending", "delayed", "on_hold", "completed", "cancelled")
OPEN_STATES = ("active", "pending", "delayed")
# the report's sections, as on the page; a download can hold just some of them
SECTIONS = (
    "summary",
    "projects",
    "insights",
    "delivery",
    "tasks",
    "hours",
    "finance",
    "amc",
    "team",
    "workload",
)
# due soon and due later, in days; also what splits late from very late
DUE_SOON = 7
DUE_LATER = 30
# an AMC contract is expiring within this many days
AMC_EXPIRING = 90
# needs attention: this many overdue tasks, or this share over its estimated hours,
# until HD Work Settings says otherwise
ATTENTION_OVERDUE_TASKS = 3
ATTENTION_OVER_ESTIMATE_PCT = 25
# a person with this many overdue tasks has frequent overdue tasks
FREQUENT_OVERDUE = 3
# a project ending within DUE_LATER days with less than this done needs a decision
AT_RISK_BELOW_PCT = 80
# signed go-live sign-offs of these stages say the project went live
GO_LIVE_STAGES = ("Go-Live Confirmation", "Website / Landing Page Go-Live")
SIGNED = "Signed Off"


def attention_limits() -> dict:
    """What makes an open project need attention (Settings → Tasks → Project report)."""
    settings = frappe.get_cached_doc(SETTINGS)
    return {
        "overdue_tasks": cint(settings.get("attention_overdue_tasks"))
        or ATTENTION_OVERDUE_TASKS,
        "over_estimate_pct": cint(settings.get("attention_over_estimate_pct"))
        or ATTENTION_OVER_ESTIMATE_PCT,
    }


def done_pct(done: int, total: int) -> int | None:
    """The share of tasks done, rounded down: 216 of 217 is 99%, never 100%."""
    return done * 100 // total if total else None


def is_open(row: dict) -> bool:
    return row["state"] in OPEN_STATES


def days_left(p, today) -> int | None:
    """Days to an open project's end date, below 0 once it is late; None without one."""
    if p.status != "Open" or not p.expected_end_date:
        return None
    return date_diff(p.expected_end_date, today)


# ----------------------------------------------------------------- the totals --


def due_within(row: dict, first: int, last: int) -> bool:
    return row["days_left"] is not None and first <= row["days_left"] <= last


def summary(rows: list[dict]) -> dict:
    """The number cards. The states add up to the total; the others can overlap."""
    open_rows = [r for r in rows if is_open(r)]

    def count(test, among=rows) -> int:
        return sum(bool(test(r)) for r in among)

    return {
        "total": len(rows),
        **{state: count(lambda r: r["state"] == state) for state in STATES},
        "due_7": count(lambda r: due_within(r, 0, DUE_SOON)),
        "due_30": count(lambda r: due_within(r, DUE_SOON + 1, DUE_LATER)),
        "late_30": count(lambda r: 0 < r["days_late"] <= DUE_LATER),
        "late_over_30": count(lambda r: r["days_late"] > DUE_LATER),
        "no_end_date": count(lambda r: not r["end"] and not r["ongoing"], open_rows),
        "done_still_open": count(lambda r: r["completion_pct"] == 100, open_rows),
        "attention": count(lambda r: r["attention"]),
        "with_overdue_tasks": count(lambda r: r["tasks"]["overdue"]),
        "estimated": count(lambda r: r["estimated_hours"]),
        "over_estimate": count(lambda r: r["over_estimate_pct"] is not None),
        "no_lead": count(lambda r: not r["manager"]),
        "tasks": {
            key: sum(r["tasks"][key] for r in rows)
            for key in ("total", "completed", "pending", "overdue")
        },
        **{
            key: round(sum(r[key] for r in rows), 2)
            for key in ("estimated_hours", "actual_hours", "range_hours")
        },
        # how far past the estimate the projects that have one are, taken together
        "over_estimate_pct": portfolio_over_estimate(rows),
        "open_completion_pct": average(r["completion_pct"] for r in open_rows),
    }


def average(values) -> int | None:
    known = [v for v in values if v is not None]
    return round(sum(known) / len(known)) if known else None


def portfolio_over_estimate(rows: list[dict]) -> int | None:
    estimated = [r for r in rows if r["estimated_hours"]]
    total = sum(r["estimated_hours"] for r in estimated)
    if not total:
        return None
    return round((sum(r["actual_hours"] for r in estimated) - total) * 100 / total)


def rollup(rows: list[dict], key: str, name_key: str) -> list[dict]:
    """The projects added up by `key` (their type, their lead), most projects first; those
    without one come last, under a None name."""
    groups = defaultdict(list)
    for r in rows:
        groups[r[key] or None].append(r)
    out = [
        {
            "key": value,
            "name": group[0][name_key] if value else None,
            "projects": len(group),
            **{state: sum(r["state"] == state for r in group) for state in STATES},
            "tasks": sum(r["tasks"]["total"] for r in group),
            "pending_tasks": sum(r["tasks"]["pending"] for r in group),
            "overdue_tasks": sum(r["tasks"]["overdue"] for r in group),
            **{
                hours: round(sum(r[hours] for r in group), 2)
                for hours in ("estimated_hours", "actual_hours", "range_hours")
            },
        }
        for value, group in groups.items()
    ]
    return sorted(
        out, key=lambda g: (g["key"] is None, -g["projects"], g["name"] or "")
    )


# (key, lowest %, highest %) of the completion bars
COMPLETION_STEPS = (
    ("0-25", 0, 25),
    ("26-50", 26, 50),
    ("51-75", 51, 75),
    ("76-99", 76, 99),
    ("100", 100, 100),
)


def completion_steps(rows: list[dict]) -> list[dict]:
    """How many projects are how far along; those without a task are counted apart."""
    steps = [{"key": "none", "count": sum(r["completion_pct"] is None for r in rows)}]
    for key, low, high in COMPLETION_STEPS:
        steps.append(
            {
                "key": key,
                "count": sum(
                    r["completion_pct"] is not None
                    and low <= r["completion_pct"] <= high
                    for r in rows
                ),
            }
        )
    return steps


def delayed_growth(rows: list[dict], today) -> list[dict]:
    """How the projects late today added up: a point where each end date passed, from the
    start of the first one's month (at most a year back, where the line starts with those
    already late) to today."""
    ends = sorted(getdate(r["end"]) for r in rows if r["state"] == "delayed")
    if not ends:
        return []
    start = max(ends[0], add_days(today, -365)).replace(day=1)
    points = [{"date": str(start), "count": sum(end < start for end in ends)}]
    for day in sorted({end for end in ends if end >= start}):
        points.append({"date": str(day), "count": sum(end <= day for end in ends)})
    return [*points, {"date": str(today), "count": len(ends)}]


# ------------------------------------------------------------------- open tasks --

DUE_GROUPS = ("overdue", "today", "week", "later", "none")


def due_group(left: int | None) -> str:
    """Where an open task falls by its days left; without a due date it has its own
    group, so it isn't lost."""
    if left is None:
        return "none"
    if left < 0:
        return "overdue"
    if left == 0:
        return "today"
    return "week" if left <= DUE_SOON else "later"


# --------------------------------------------------------------------- delivery --


def signoff_dates(names: list[str]) -> dict[str, dict]:
    """{project: the UAT and go-live dates its sign-offs hold}, cancelled ones left out.
    UAT is signed once every UAT sign-off of the project is."""
    if not names:
        return {}
    Signoff = frappe.qb.DocType("HD Project Signoff")
    signoffs = defaultdict(list)
    for s in (
        frappe.qb.from_(Signoff)
        .select(
            Signoff.project,
            Signoff.stage,
            Signoff.signoff_type,
            Signoff.status,
            Signoff.uat_start_date,
            Signoff.uat_end_date,
            Signoff.go_live_date,
            Signoff.signed_on,
        )
        .where(Signoff.project.isin(names) & (Signoff.status != "Cancelled"))
        .run(as_dict=True)
    ):
        signoffs[s.project].append(s)
    return {project: read_signoffs(rows) for project, rows in signoffs.items()}


def read_signoffs(signoffs: list) -> dict:
    uat = [s for s in signoffs if s.signoff_type == "UAT" or s.stage in UAT_STAGES]
    live = [s for s in signoffs if s.stage in GO_LIVE_STAGES]
    signed_live = [s for s in live if s.status == SIGNED]

    def first(values):
        return min((getdate(v) for v in values if v), default=None)

    def last(values):
        return max((getdate(v) for v in values if v), default=None)

    return {
        "uat_start_date": first(s.uat_start_date for s in uat),
        "uat_planned_signoff": last(s.uat_end_date for s in uat),
        "uat_signoff_date": last(s.signed_on for s in uat)
        if uat and all(s.status == SIGNED for s in uat)
        else None,
        "planned_go_live": last(s.go_live_date for s in uat + live),
        "go_live_date": last(s.go_live_date or s.signed_on for s in signed_live),
    }


def delivery_figures(p, signed: dict | None, today) -> dict | None:
    """A project's way to go-live: planned against actual dates and the phase it is in.
    A signed sign-off is the evidence, so it counts before the date typed on the project;
    the plan is the project's, else the sign-off's. None when it has no delivery date."""
    signed = signed or {}

    def pick(*values):
        return next((getdate(v) for v in values if v), None)

    def plan(field):
        return pick(p.get(field), signed.get(field))

    def actual(field):
        return pick(signed.get(field), p.get(field))

    uat_start = plan("uat_start_date")
    uat_plan = plan("uat_planned_signoff")
    uat_signed = actual("uat_signoff_date")
    live_plan = plan("planned_go_live")
    went_live = actual("go_live_date")
    built = getdate(p.implementation_end_date) if p.implementation_end_date else None
    if not any((built, uat_start, uat_plan, uat_signed, live_plan, went_live)):
        return None
    # the build ends where UAT starts, unless its end is set
    built = built or (add_days(uat_start, -1) if uat_start else None)
    start = getdate(p.expected_start_date) if p.expected_start_date else None
    if went_live:
        phase = "live"
    elif uat_signed:
        phase = "go_live_pending"
    elif (uat_start and uat_start <= today) or (built and built < today):
        phase = "uat"
    else:
        phase = "implementation"
    text = lambda day: str(day) if day else None  # noqa: E731
    return {
        "implementation_end": text(built),
        "implementation_days": date_diff(built, start) + 1 if built and start else None,
        "uat_start": text(uat_start),
        "uat_planned": text(uat_plan),
        "uat_signed": text(uat_signed),
        "uat_days_late": behind(uat_plan, uat_signed, today),
        "go_live_planned": text(live_plan),
        "went_live": text(went_live),
        "go_live_days_late": behind(live_plan, went_live, today),
        "phase": phase,
    }


def timeline(row: dict, today) -> list[dict]:
    """A project's bars on the delivery time line, {from, to, kind}: its phases, or its
    dates alone when it has no delivery dates. A step past its plan and not done runs on
    to today, as a late project does."""
    read = lambda value: getdate(value) if value else None  # noqa: E731
    start, end = read(row["start"]), read(row["end"])
    bars: list[dict] = []

    def add(kind, first, last):
        if first and last and last >= first:
            bars.append({"kind": kind, "from": str(first), "to": str(last)})

    d = row["delivery"]
    if not d:
        if row["days_late"]:
            add("plain", start, end)
            add("late", max(start, add_days(end, 1)) if start else None, today)
        else:
            add("plain", start, end or (max(start, today) if start else None))
        return bars

    signed, live = read(d["uat_signed"]), read(d["went_live"])
    uat, uat_plan = read(d["uat_start"]), read(d["uat_planned"])
    live_plan = read(d["go_live_planned"])
    running = lambda planned: max(planned, today) if planned else today  # noqa: E731
    built = read(d["implementation_end"]) or signed or live
    if not built:
        built = running(uat_plan or live_plan)
    add("implementation", start, built)
    at = uat or add_days(built, 1)
    if uat or uat_plan or signed:
        until = signed or (running(uat_plan) if at <= today else uat_plan or at)
        add("uat", at, until)
        at = max(at, add_days(until, 1))
    if live_plan or live:
        add("go_live", at, live or (running(live_plan) if signed else live_plan))
    if live and live < today:
        add("live", live, today)
    return bars


def behind(planned, actual, today) -> int | None:
    """Days a step is behind its plan: when it was done, else as of today (below 0 while
    it is still to come)."""
    return date_diff(actual or today, planned) if planned else None


# --------------------------------------------------------------------- payments --

TERM_STATES = ("received", "overdue", "due", "not_due")


def split_terms(terms: list[dict], received, overdue, due) -> list[dict]:
    """The quotation's payment terms with each one's money: what came in covers the
    earliest terms first, then what is overdue, then what is due; the rest isn't due yet.
    So the terms add up to the project's own figures."""
    left = {"received": flt(received), "overdue": flt(overdue), "due": flt(due)}
    out = []
    for term in terms:
        room = flt(term["amount"])
        split = {}
        for state in ("received", "overdue", "due"):
            split[state] = round(min(room, left[state]), 2)
            left[state] -= split[state]
            room -= split[state]
        split["not_due"] = round(max(room, 0), 2)
        out.append(
            {
                "term": term["term"],
                "portion": flt(term.get("portion")) or None,
                "amount": flt(term["amount"]),
                **split,
                # the term in one word: what is wrong with it first
                "state": next(
                    (s for s in ("overdue", "due", "not_due") if split[s] > 0),
                    "received",
                ),
            }
        )
    return out


def payment_status(amount, received, pending, terms: list[dict]) -> str | None:
    """Fully collected, then nothing, then the advance alone, else partly collected."""
    if not amount and pending is None:
        return None
    if pending is not None and pending <= 0:
        return "paid"
    if flt(received) <= 0:
        return "pending"
    if terms and flt(received) <= terms[0]["amount"]:
        return "advance"
    return "partly_paid"


def payment_summary(rows: list[dict]) -> dict:
    """The money of the projects that have any, and how many are collected how far."""
    linked = [r for r in rows if r["amount"] or r["invoices"]]
    total = lambda key: round(sum(flt(r[key]) for r in linked), 2)  # noqa: E731
    return {
        "linked": len(linked),
        "amount": total("amount"),
        "received": total("received"),
        "overdue": total("overdue_amount"),
        "due": round(total("outstanding") - total("overdue_amount"), 2),
        "not_due": total("to_invoice"),
        "pending": total("pending_amount"),
        **{
            status: sum(r["payment_status"] == key for r in linked)
            for status, key in (
                ("fully", "paid"),
                ("partly", "partly_paid"),
                ("advance_only", "advance"),
                ("nothing", "pending"),
            )
        },
        "overdue_projects": sum(bool(r["overdue_amount"]) for r in linked),
        "pending_projects": sum(bool(r["pending_amount"]) for r in linked),
        "terms": term_totals(linked),
    }


def term_totals(rows: list[dict]) -> list[dict]:
    """Every project's payment terms added up by the term's name, in their own order."""
    totals: dict[str, dict] = {}
    for r in rows:
        for term in r["terms"]:
            total = totals.setdefault(
                term["term"],
                {
                    "term": term["term"],
                    "amount": 0.0,
                    **dict.fromkeys(TERM_STATES, 0.0),
                },
            )
            for key in ("amount", *TERM_STATES):
                total[key] = round(total[key] + term[key], 2)
    return list(totals.values())


# -------------------------------------------------------------------------- AMC --

AMC_GROUPS = ("active", "in_90", "in_60", "in_30", "expired", "none")


def amc_group(row: dict) -> str | None:
    """Where a project's AMC stands by its days left; None for a project without an AMC.
    A contract in its last 90 days is still active, and says how soon it ends."""
    if not row["amc_status"]:
        return None
    amc = row["amc"]
    if row["amc_status"] == AMC_EXPIRED:
        return "expired"
    if not amc or not amc["running"]:
        return "none"
    left = amc["days_left"]
    if left is None or left > AMC_EXPIRING:
        return "active"
    return "in_30" if left <= 30 else "in_60" if left <= 60 else "in_90"


def amc_summary(rows: list[dict]) -> list[dict]:
    """Per AMC_GROUPS: how many projects, and what their latest contracts are worth, a
    total per currency."""
    out = []
    for group in AMC_GROUPS:
        members = [r for r in rows if r["amc_group"] == group]
        values = defaultdict(float)
        for r in members:
            if r["amc"] and r["amc"]["value"]:
                values[r["amc"]["currency"]] += r["amc"]["value"]
        out.append(
            {
                "key": group,
                "count": len(members),
                "value": [
                    {"currency": currency, "amount": round(amount, 2)}
                    for currency, amount in sorted(values.items(), key=lambda v: -v[1])
                ],
            }
        )
    return out


# -------------------------------------------------------------------- decisions --


def decisions(rows: list[dict], people: list[dict], erp_available: bool) -> list[dict]:
    """What the figures ask the project head to decide, the most urgent first: {key, tone,
    title, text, decision, projects, people}; the names behind each are listed in it."""
    out = []

    def add(key, tone, title, text, decision, projects=(), users=()):
        out.append(
            {
                "key": key,
                "tone": tone,
                "title": title,
                "text": text,
                "decision": decision,
                "projects": [r["project"] for r in projects],
                "names": [r["project_name"] for r in projects],
                "people": list(users),
            }
        )

    finished = [
        r for r in rows if r["state"] == "delayed" and r["completion_pct"] == 100
    ]
    if finished:
        add(
            "finished",
            "danger",
            _("Close or re-date finished projects"),
            _("{0} marked delayed with every task done.").format(
                projects_text(len(finished))
            ),
            _("Close them, or set a new end date"),
            finished,
        )
    ending = sorted(
        (
            r
            for r in rows
            if due_within(r, 0, DUE_LATER)
            and r["completion_pct"] is not None
            and r["completion_pct"] < AT_RISK_BELOW_PCT
        ),
        key=lambda r: r["days_left"],
    )
    for r in ending:
        soon = r["days_left"] <= DUE_SOON
        add(
            "at_risk",
            "danger" if soon else "warning",
            (_("Rescue {0}") if soon else _("Check {0}")).format(r["project_name"]),
            _(
                "Ends {0} with {1}% done; pending tasks: {2}, overdue: {3}; {4} h logged, {5}."
            ).format(
                formatdate(r["end"]),
                r["completion_pct"],
                r["tasks"]["pending"],
                r["tasks"]["overdue"],
                hours(r["actual_hours"]),
                _("{0} h estimated").format(hours(r["estimated_hours"]))
                if r["estimated_hours"]
                else _("no estimate"),
            ),
            _("Add people or agree a new date")
            if soon
            else _("Confirm the plan and the owner"),
            [r],
        )
    estimated = [r for r in rows if r["estimated_hours"]]
    over = sorted(
        (r for r in estimated if r["over_estimate_pct"] is not None),
        key=lambda r: r["estimated_hours"] - r["actual_hours"],
    )
    if over:
        add(
            "estimates",
            "warning",
            _("Fix estimates"),
            _(
                "{0} of {1} projects with an estimate have passed it. {2} used {3} h against {4} h."
            ).format(
                len(over),
                len(estimated),
                over[0]["project_name"],
                hours(over[0]["actual_hours"]),
                hours(over[0]["estimated_hours"]),
            ),
            _("Re-estimate, or record the extra scope"),
            over,
        )
    leaderless = [r for r in rows if not r["manager"]]
    if leaderless:
        add(
            "no_lead",
            "warning",
            _("Assign project leads"),
            _("{0} without a lead.").format(projects_text(len(leaderless))),
            _("Name one lead for each"),
            leaderless,
        )
    for p in sorted(
        (p for p in people if p["overdue"] >= FREQUENT_OVERDUE),
        key=lambda p: (-p["overdue"], p["name"]),
    ):
        add(
            "overdue_person",
            "warning",
            _("Look at {0}'s open tasks").format(p["name"]),
            _("{0} open tasks, {1} of them overdue, with {2} h logged.").format(
                p["pending"], p["overdue"], hours(p["hours"])
            ),
            _("Re-assign or re-date tasks"),
            users=[p["user"]],
        )
    unlinked = erp_available and not any(r["amount"] or r["invoices"] for r in rows)
    no_contract = [r for r in rows if r["amc_group"] == "none"]
    if unlinked and rows:
        add(
            "payments",
            "neutral",
            _("Link payments"),
            _("No project has an amount or an invoice linked on the ERP site."),
            _("Accounts to link them"),
        )
    if no_contract:
        add(
            "amc_contract",
            "neutral",
            _("Make the missing AMC contracts"),
            _("{0} under AMC with no contract running.").format(
                projects_text(len(no_contract))
            ),
            _("Create or renew the contract"),
            no_contract,
        )
    return out


def projects_text(count: int) -> str:
    return _("1 project is") if count == 1 else _("{0} projects are").format(count)


def hours(value) -> str:
    """Hours with one decimal, so a column of them lines up: 1,175.5. Half rounds up, as
    in the browser, so 4.25 h reads the same on the page and in the PDF."""
    tenths = Decimal(str(flt(value))).quantize(Decimal("0.1"), ROUND_HALF_UP)
    return f"{tenths:,}"
