# Copyright (c) 2027, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The work report by email: tasks, performance and timesheets of the team, without opening the
hub (the owner, 2 Jan 2027). docs/work-report.md.

- every working day at 18:45: that day;
- Monday 08:45: last week, Monday to Sunday, with the AI's reading of it;
- the 1st at 08:45: last month, the same.

The numbers are the Scoreboard's own (helpdesk.team_dashboard): the same rows, weights and
score, so the mail and the page never disagree. It goes to the people listed in HD Work Settings
and always by email, also to someone who switched the hub's other emails off: an admin put them
on this list for it. Nobody listed: nothing is sent.
"""

from html import escape

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, formatdate, get_last_day, getdate, nowdate

from helpdesk import overtime
from helpdesk import team_dashboard as board
from helpdesk.chat_notifications import helpdesk_url
from helpdesk.recurrence import working_day_checker
from helpdesk.work_calendar import on_leave
from helpdesk.work_reminders import enabled_users

SETTINGS = "HD Work Settings"
LATE_SHOWN = 10
CELL = "padding:6px 10px;border-bottom:1px solid #e2e8ee;"


def send_daily() -> None:
    """18:45 (hooks.py), on working days."""
    today = getdate(nowdate())
    if working_day_checker(today, today)(today):
        send("today", today, today)


def send_closed() -> None:
    """08:45 (hooks.py): last week on a Monday, last month on the 1st."""
    today = getdate(nowdate())
    if today.weekday() == 0:
        send("week", add_days(today, -7), add_days(today, -1))
    if today.day == 1:
        end = add_days(today, -1)
        send("month", end.replace(day=1), end)


def recipients() -> list[str]:
    listed = frappe.get_cached_doc(SETTINGS).get("work_report_recipients") or []
    return enabled_users(row.user for row in listed)


def send(period: str, start, end) -> None:
    people = recipients()
    if not people:
        return
    report = build(period, start, end)
    subject, message = compose(report)
    for user in people:
        try:
            frappe.sendmail(recipients=user, subject=subject, message=message)
        except Exception:  # noqa: BLE001 - one person's mail must not stop the rest
            frappe.log_error(title=f"Work report not sent to {user}")


# --- the numbers ---------------------------------------------------------------


def build(period: str, start, end) -> dict:
    """The report of the team from `start` to `end`, both included."""
    start, end = getdate(start), getdate(end)
    data = board.collect(start, end, with_overdue=True)
    before = board.collect(*_previous(period, start, end), with_overdue=False)
    everyone = lambda row: True  # noqa: E731
    ranked = board.rank(board.tally(data, lambda row: "all")["all"], period)
    extra = overtime.totals(start, end)
    info = board.people_info([r["user"] for r in ranked])
    label = (
        _("the week of {0}").format(formatdate(start, "d MMM yyyy"))
        if period == "week"
        else board.period_label(period, start, end)
    )
    team = board.totals(data, everyone)
    report = {
        "period": period,
        "label": label,
        "team": team,
        "before": board.totals(before, everyone),
        "people": [
            {
                "name": info[r["user"]]["name"],
                "score": r["score"],
                "tasks": r["stats"]["tasks"],
                "on_time_pct": board.pct(r["stats"]["on_time"], r["stats"]["dated"]),
                "overdue": r["stats"]["overdue"],
                "slips": r["stats"]["slips"],
                "hours": round(r["stats"]["hours"], 1),
                "overtime": flt(extra.get(r["user"], {}).get("approved")),
            }
            for r in ranked
            if r["user"] in info and info[r["user"]]["enabled"]
        ],
        "no_time": _without_time(data, start, end),
        "late": _late_tasks(data["overdue"]),
        "overtime_waiting": frappe.db.count(
            overtime.SHEET, {"status": overtime.WAITING}
        ),
        "analysis": None,
    }
    if period not in board.QUIET_PERIODS and ranked:
        analysis = board.write_analysis(
            board.analysis_facts(_("The whole team"), label, ranked, team)
        )
        report["analysis"] = analysis if analysis["status"] == "ready" else None
    return report


def _previous(period: str, start, end) -> tuple:
    """The day, week or month before, to compare with. Before a day comes the last working day."""
    if period == "week":
        return add_days(start, -7), add_days(end, -7)
    if period == "month":
        last = add_days(start, -1)
        return last.replace(day=1), get_last_day(last)
    first = add_days(start, -14)
    works = working_day_checker(first, start)
    day = add_days(start, -1)
    while day > first and not works(day):
        day = add_days(day, -1)
    return day, day


def _without_time(data: dict, start, end) -> list[str]:
    """Names of agents with open tasks or tickets who logged no time at all in the period. Someone
    on leave today is left out of a day's list."""
    from helpdesk.follow_ups import open_work_owners

    logged = {row["user"] for row in data["hours"] if row["hours"] > 0}
    agents = set(frappe.get_all("HD Agent", {"is_active": 1}, pluck="user"))
    missing = (open_work_owners() & agents) - logged
    if start == end:
        missing -= set(on_leave(start))
    return [
        info["name"]
        for info in sorted(
            board.people_info(enabled_users(missing)).values(), key=lambda i: i["name"]
        )
    ]


def _late_tasks(overdue: list[dict]) -> dict:
    """{count, rows}: the open tasks past their due date, the oldest first."""
    names = [t["name"] for t in overdue]
    who = {t["name"]: t["users"] for t in overdue}
    rows = (
        frappe.get_all(
            "Task",
            filters={"name": ("in", names)},
            fields=["name", "subject", "exp_end_date"],
            order_by="exp_end_date asc, name asc",
            limit=LATE_SHOWN,
        )
        if names
        else []
    )
    info = board.people_info([u for r in rows for u in who[r.name]])
    today = getdate(nowdate())
    return {
        "count": len(names),
        "rows": [
            {
                "name": r.name,
                "subject": r.subject,
                "days": (today - getdate(r.exp_end_date)).days,
                "people": ", ".join(info[u]["name"] for u in who[r.name] if u in info),
            }
            for r in rows
        ],
    }


# --- the mail ------------------------------------------------------------------


def compose(report: dict) -> tuple[str, str]:
    """(subject, HTML): plain tables with their styles inline, as mail programs need them."""
    team, before = report["team"], report["before"]
    subject = _("Work report, {0}: {1} tasks done, {2} late, {3} h logged").format(
        report["label"], team["tasks"], team["overdue"], team["hours"]
    )
    parts = [
        _table(
            [
                "",
                report["label"][:1].upper() + report["label"][1:],
                _("Before"),
            ],
            [
                [_("Tasks done"), team["tasks"], before["tasks"]],
                [
                    _("Done on time"),
                    _percent(team["on_time_pct"]),
                    _percent(before["on_time_pct"]),
                ],
                [_("Hours logged"), team["hours"], before["hours"]],
                [_("Late now"), team["overdue"], "–"],
            ],
        )
    ]
    analysis = report["analysis"]
    if analysis:
        parts.append(_heading(_("In short")))
        parts.append(f"<p>{escape(analysis['summary'])}</p>")
        for title, lines in (
            (_("Risks"), analysis["risks"]),
            (_("Who needs help"), analysis["needs_help"]),
        ):
            if lines:
                parts.append(f"<p><strong>{escape(title)}</strong></p>")
                items = "".join(f"<li>{escape(line)}</li>" for line in lines)
                parts.append(f"<ul>{items}</ul>")
    if report["people"]:
        parts.append(_heading(_("People")))
        parts.append(
            _table(
                [
                    _("Name"),
                    _("Done"),
                    _("On time"),
                    _("Late now"),
                    _("Dates moved"),
                    _("Hours"),
                    _("Overtime"),
                    _("Score"),
                ],
                [
                    [
                        p["name"],
                        p["tasks"],
                        _percent(p["on_time_pct"]),
                        p["overdue"],
                        p["slips"],
                        p["hours"],
                        p["overtime"] or "–",
                        p["score"],
                    ]
                    for p in report["people"]
                ],
            )
        )
    parts.append(_heading(_("Timesheets")))
    parts.append(
        "<p>{0}</p>".format(
            escape(
                _("No time logged: {0}.").format(", ".join(report["no_time"]))
                if report["no_time"]
                else _("Everyone with open work logged time.")
            )
        )
    )
    if cint(report["overtime_waiting"]):
        parts.append(
            "<p>{0}</p>".format(
                _link(
                    "/timesheets",
                    _("Overtime sheets waiting for a decision: {0}").format(
                        report["overtime_waiting"]
                    ),
                )
            )
        )
    late = report["late"]
    if late["rows"]:
        parts.append(
            _heading(
                _("Late tasks, the oldest {0} of {1}").format(
                    len(late["rows"]), late["count"]
                )
            )
        )
        items = []
        for row in late["rows"]:
            task = _link(f"/my-work?task={row['name']}", row["subject"])
            about = _("{0} days late").format(row["days"])
            who = row["people"] or _("nobody has it")
            items.append(f"<li>{task} · {escape(who)} · {escape(about)}</li>")
        parts.append(f"<ul>{''.join(items)}</ul>")
    parts.append(
        "<p>{0} · {1} · {2}</p>".format(
            _link("/team-dashboard", _("Scoreboard")),
            _link("/timesheets", _("Timesheets")),
            _link("/overview", _("Overview")),
        )
    )
    return subject, "\n".join(parts)


def _percent(value) -> str:
    return "–" if value is None else f"{value}%"


def _heading(text: str) -> str:
    return f'<h3 style="margin:24px 0 8px;font-size:16px;">{escape(text)}</h3>'


def _link(path: str, text: str) -> str:
    return f'<a href="{escape(helpdesk_url(path))}">{escape(text)}</a>'


def _table(head: list, rows: list[list]) -> str:
    def cells(tag, values):
        # the first column is words, the rest numbers
        return "".join(
            f'<{tag} style="{CELL}text-align:{"left" if i == 0 else "right"};">{escape(str(v))}</{tag}>'
            for i, v in enumerate(values)
        )

    body = "".join(f"<tr>{cells('td', row)}</tr>" for row in rows)
    return (
        '<table style="border-collapse:collapse;width:100%;font-size:14px;">'
        f"<tr>{cells('th', head)}</tr>{body}</table>"
    )
