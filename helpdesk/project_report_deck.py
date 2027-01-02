"""The Project Head report's PDF (docs/project-head-report.md, "The PDF"): the slides, from
what helpdesk.api.project_report.build returns with `downloads`. Nothing is worked out
here but where things go: every figure is the report's own, so the slides agree with each
other, the page and the Excel file."""

import math

from frappe import _
from frappe.utils import add_days, add_months, date_diff, flt, formatdate, getdate

from helpdesk import project_report_rules as rules
from helpdesk import slide_canvas as c
from helpdesk.api import project_report as pr
from helpdesk.report_slides import COVER, SLIDE_OPTIONS, number, short_money, whole
from helpdesk.slide_canvas import (
    AMBER,
    BLUE,
    BOTTOM,
    GAP,
    GRAY,
    GREEN,
    INK,
    LEFT,
    NAVY,
    RED,
    TEAL,
    TOP,
    VIOLET,
    WIDTH,
    bars,
    cell,
    columns,
    panel,
    remark,
    table,
    tiles,
    words,
)

TEMPLATE = "helpdesk/templates/slides/project_report.html"
STATE_COLORS = {
    "active": BLUE,
    "delayed": RED,
    "pending": GRAY,
    "on_hold": AMBER,
    "completed": GREEN,
    "cancelled": "#94a3b8",
}
# the delivery phases, in their order: colour
PHASE_COLORS = {
    "implementation": BLUE,
    "uat": AMBER,
    "go_live_pending": VIOLET,
    "live": GREEN,
}
# a timeline bar's colour by its kind (project_report_rules.timeline)
TIMELINE_COLORS = {
    "implementation": BLUE,
    "uat": AMBER,
    "go_live": VIOLET,
    "live": GREEN,
    "plain": TEAL,
    "late": RED,
}
AMC_COLORS = {
    "active": GREEN,
    "in_90": AMBER,
    "in_60": AMBER,
    "in_30": RED,
    "expired": RED,
    "none": GRAY,
}
PROJECT_ROWS = 15
TOP_BARS = 12
TASK_ROWS = 15
# the due tasks' slides; the Excel file has every one
TASK_SLIDES = 5
TIMELINE_ROWS = 11
# the timesheet grid's own projects and people, the rest summed up beside them
GRID_PROJECTS, GRID_PEOPLE = 9, 12
HEAT_DAYS, HEAT_PEOPLE = 31, 20
# the longest bar of actual against estimated, so one runaway estimate doesn't hide the rest
RATIO_TOP = 400


def send_deck(deck: dict, filename: str):
    from helpdesk.utils import send_report_pdf

    send_report_pdf(
        TEMPLATE,
        deck,
        filename,
        pdf_options=SLIDE_OPTIONS,
    )


def deck_context(report: dict, title: str) -> dict:
    return {
        "title": title,
        "foot": _("Internal project report") + " · " + pr.filter_line(report),
        "slides": Slides(report, title).slides,
    }


def day(value) -> str:
    return formatdate(value) if value else "—"


def percent(value) -> str:
    return "—" if value is None else f"{value}%"


def share(value, total) -> int:
    return round(flt(value) * 100 / flt(total)) if total else 0


def dash() -> dict:
    return cell("—", GRAY)


def named(value, missing: str) -> dict:
    return cell(value, bold=True) if value else cell(missing, GRAY)


def alarm(value, color=RED) -> dict:
    """A count that is bad news as soon as it isn't 0."""
    return cell(number(value), color, bold=True) if value else cell("0")


def over(actual, estimated) -> dict:
    """Actual hours, red once past the estimate."""
    past = estimated and actual > estimated
    return cell(rules.hours(actual), RED if past else None, bold=bool(past))


def layout(blocks: list[dict]) -> str:
    """What a slide's sketch shows in the page picker (report_slides.outline)."""
    kinds = {b["kind"] for b in blocks}
    return next(
        (
            name
            for kind, name in (
                ("table", "table"),
                ("panel", "charts"),
                ("tile", "tiles"),
            )
            if kind in kinds
        ),
        "notes",
    )


class Slides:
    def __init__(self, report: dict, title: str):
        self.report = report
        self.rows = report["projects"]
        self.sum = report["summary"]
        self.states = {**pr.state_labels(), "active": _("Active")}
        self.currency = report["currency"]
        self.eyebrow = _("Project Head report") + " · " + pr.range_label(report)
        self.section = COVER
        self.slides: list[dict] = []
        filters = report["filters"]
        if filters["project"] and len(self.rows) == 1:
            self.title_slide(title)
            self.part("summary").one_project(self.rows[0])
            self.shared_slides(whole_report=False)
        elif filters["member"] and report["people"]:
            self.title_slide(title)
            self.part("summary").one_person(report["people"][0])
            self.part("tasks").due_tasks()
            self.part("hours").timesheets()
            self.part("workload").contribution()
        else:
            self.part("summary").overview()
            if self.rows:
                self.portfolio()
                self.shared_slides(whole_report=True)
                self.part("insights").insights()
                self.decisions()

    def part(self, section: str) -> "Slides":
        """The slides added next belong to `section` (project_report_rules.SECTIONS)."""
        self.section = section
        return self

    # --- putting slides together ----------------------------------------------------

    def add(self, title: str, note: str, blocks: list[dict]):
        self.slides.append(
            {
                "kind": "slide",
                "section": self.section,
                "layout": layout(blocks),
                "eyebrow": self.eyebrow,
                "title": title,
                "note": note,
                "blocks": blocks,
            }
        )

    def add_pages(self, title: str, note: str, rows: list, size: int, draw):
        """A slide per `size` rows; draw(rows, first, last) gives its blocks."""
        chunks = pages(rows, size) or [[]]
        for i, chunk in enumerate(chunks):
            numbered = (
                _("{0} ({1} of {2})").format(title, i + 1, len(chunks))
                if len(chunks) > 1
                else title
            )
            self.add(numbered, note, draw(chunk, i == 0, i == len(chunks) - 1))

    def title_slide(self, title: str):
        self.slides.append(
            {
                "kind": "title",
                "section": self.section,
                "layout": "cover",
                "eyebrow": _("Project Head report"),
                "title": title,
                "note": pr.filter_line(self.report),
            }
        )

    def state_parts(self, totals: dict, active_label=None) -> list[tuple]:
        """(label, count, colour) per status in use, for a chart and its legend; the main
        four always count, on hold and cancelled only when there are any."""
        return [
            (
                active_label
                if state == "active" and active_label
                else self.states[state],
                totals[state],
                color,
            )
            for state, color in STATE_COLORS.items()
            if totals[state] or state in ("active", "delayed")
        ]

    def money(self, value) -> str:
        return "—" if value is None else whole(value, self.currency)

    # --- the portfolio ----------------------------------------------------------------

    def overview(self):
        s = self.sum
        cards = [
            (_("Total projects"), number(s["total"]), "", NAVY),
            (_("In progress"), number(s["active"]), "", BLUE),
            (_("Completed"), number(s["completed"]), "", GREEN),
            (_("Due in 30 days"), number(s["due_7"] + s["due_30"]), "", AMBER),
            (_("Delayed"), number(s["delayed"]), "", RED),
        ]
        y, h = 308, 262
        left = panel(LEFT, y, 499, h, _("Projects by status"))
        parts = self.state_parts(s, _("In progress"))
        if s["total"]:
            c.pie(left, parts, 108, 142, 90)
            c.legend(left, parts, 226, 142, 256, 33 if len(parts) < 6 else 28)
        else:
            c.empty(left, _("No project in this period."))
        right = panel(
            LEFT + 499 + 18,
            y,
            WIDTH - 499 - 18,
            h,
            _("Delayed projects: how the number grew to {0}").format(s["delayed"]),
        )
        self.growth_line(right)
        self.slides.append(
            {
                "kind": "front",
                "section": self.section,
                "layout": "tiles",
                "eyebrow": _("Project Head report"),
                "title": _("Project overview"),
                "note": pr.filter_line(self.report),
                "blocks": [*tiles(234, cards, 60, wide=True), left, right],
            }
        )

    def growth_line(self, box: dict):
        points = self.report["delayed_growth"]
        if not points:
            c.empty(box, _("No project is delayed."))
            return
        x, y, w, h = 52, 44, box["w"] - 52 - 58, 160
        first, last = getdate(points[0]["date"]), getdate(points[-1]["date"])
        span = max(date_diff(last, first), 1)
        top = c.axis_top(points[-1]["count"])
        place = lambda p: (  # noqa: E731
            x + date_diff(p["date"], first) * w / span,
            y + h - p["count"] * h / top,
        )
        for value in (0, top // 2, top):
            level = y + h - value * h / top
            c.line(box, x, level, x + w, level)
            c.text(box, 8, level - 8, 34, value, "right", color=GRAY)
        months, month = [], first
        while month <= last:
            months.append(month)
            month = getdate(add_months(month, 1))
        every = math.ceil(len(months) / 7)
        for month in months[::every]:
            at = x + date_diff(month, first) * w / span
            # the last label is Today's
            if at < x + w - 46:
                label = formatdate(month, "d MMM")
                c.text(box, at - 30, y + h + 10, 60, label, "center", color=GRAY)
        c.text(box, x + w - 30, y + h + 10, 60, _("Today"), "center", color=GRAY)
        # flat to the day before the first one ran late
        at = [place(p) for p in points]
        if len(points) > 2 and points[0]["count"] == 0:
            at.insert(1, (max(at[1][0] - w / span, at[0][0]), at[0][1]))
        c.path(
            box,
            "M" + "L".join(f"{px:.1f} {py:.1f}" for px, py in at),
            stroke=RED,
            width=2.5,
        )
        dots = points[1:] if points[0]["count"] == 0 else points
        labelled = None
        for p in reversed(dots):
            px, py = place(p)
            c.circle(box, px, py, 4.5, RED)
            if labelled is None:
                c.text(box, px - 20, py + 8, 40, p["count"], "center", 14, INK, True)
                labelled = px
            elif labelled - px >= 90 and p["count"]:
                c.text(box, px - 40, py - 22, 40, p["count"], "center", 14, INK, True)
                labelled = px

    def portfolio(self):
        self.part("summary").counts()
        self.status_and_completion()
        self.by_type()
        self.part("projects").project_list()
        self.part("summary").by_lead()
        self.part("insights").attention()

    def counts(self):
        s, tasks = self.sum, self.sum["tasks"]
        of_all = lambda n: f"{share(n, s['total'])}%"  # noqa: E731
        paid = self.report["payments"]
        contracts = s["active_amc"]
        status = [
            (_("Total projects"), number(s["total"]), _("in the report period"), NAVY),
            (
                _("In progress"),
                number(s["active"]),
                of_all(s["active"]) + " · " + _("not past end date"),
                BLUE,
            ),
            (
                _("Delayed"),
                number(s["delayed"]),
                of_all(s["delayed"]) + " · " + _("past the end date"),
                RED,
            ),
            (
                _("Not started"),
                number(s["pending"]),
                of_all(s["pending"]) + " · " + _("no work logged yet"),
                GRAY,
            ),
            (
                _("On hold"),
                number(s["on_hold"]),
                of_all(s["on_hold"]) if s["on_hold"] else _("none at present"),
                AMBER,
            ),
            (
                _("Completed"),
                number(s["completed"]),
                of_all(s["completed"]) + " · " + _("closed"),
                GREEN,
            ),
        ]
        # the status cards add up to the total
        if s["cancelled"]:
            status.append(
                (
                    _("Cancelled"),
                    number(s["cancelled"]),
                    of_all(s["cancelled"]),
                    GRAY,
                )
            )
        groups = [
            (_("Project status"), status),
            (
                _("Due and delivery"),
                [
                    (
                        _("Due in 7 days"),
                        s["due_7"],
                        _("open, end date is near"),
                        AMBER,
                    ),
                    (
                        _("Due in 8–30 days"),
                        s["due_30"],
                        _("open, end date coming up"),
                        AMBER,
                    ),
                    (_("Late by 1–30 days"), s["late_30"], _("part of delayed"), RED),
                    (
                        _("Late by over 30 days"),
                        s["late_over_30"],
                        _("part of delayed"),
                        RED,
                    ),
                    (_("No end date"), s["no_end_date"], _("date to be added"), GRAY),
                    (
                        _("Tasks done, still open"),
                        s["done_still_open"],
                        _("review and close"),
                        GREEN,
                    ),
                ],
            ),
            (
                _("Needs action"),
                [
                    (
                        _("Need attention"),
                        s["attention"],
                        _("late, or well over hours"),
                        RED,
                    ),
                    (
                        _("With overdue tasks"),
                        s["with_overdue_tasks"],
                        _("projects"),
                        RED,
                    ),
                    (
                        _("Over estimated hours"),
                        s["over_estimate"],
                        _("of {0} with an estimate").format(s["estimated"]),
                        AMBER,
                    ),
                    (_("No project lead"), s["no_lead"], _("projects"), AMBER),
                    (
                        _("Under AMC"),
                        s["under_amc"],
                        _("{0} with a running contract").format(contracts)
                        if contracts
                        else _("no contract running"),
                        VIOLET,
                    ),
                    (
                        _("Payment overdue"),
                        paid["overdue_projects"] if paid["linked"] else _("No data"),
                        _("projects") if paid["linked"] else _("no amounts linked yet"),
                        RED if paid["overdue_projects"] else GRAY,
                    ),
                ],
            ),
            (
                _("Tasks and hours"),
                [
                    (
                        _("Total tasks"),
                        number(tasks["total"]),
                        _("across all projects"),
                        TEAL,
                    ),
                    (
                        _("Completed tasks"),
                        number(tasks["completed"]),
                        _("{0} of all tasks").format(
                            percent(rules.done_pct(tasks["completed"], tasks["total"]))
                        ),
                        GREEN,
                    ),
                    (
                        _("Pending tasks"),
                        number(tasks["pending"]),
                        _("overdue tasks included"),
                        AMBER,
                    ),
                    (
                        _("Overdue tasks"),
                        number(tasks["overdue"]),
                        _("past the due date"),
                        RED,
                    ),
                    (
                        _("Estimated hours"),
                        rules.hours(s["estimated_hours"]),
                        _("on {0} projects").format(s["estimated"]),
                        TEAL,
                    ),
                    (
                        _("Actual hours"),
                        rules.hours(s["actual_hours"]),
                        _("on all projects"),
                        TEAL,
                    ),
                ],
            ),
        ]
        blocks = []
        for i, (label, cards) in enumerate(groups):
            y = TOP + 138 * i
            blocks.append(words(LEFT, y + 4, WIDTH, label, "group-label"))
            blocks += tiles(y + 27, cards)
        self.add(
            _("Project counts in detail"),
            self.dated(
                _(
                    "The numbers behind the first slide: status, what is due, what needs action, tasks and hours."
                )
            ),
            blocks,
        )

    def dated(self, note: str) -> str:
        """The note, and for a range that is over, which day each kind of figure is from:
        status is always today's, tasks and hours are the range's last day's."""
        ended, today = self.report["to_date"], self.report["today"]
        if ended >= today:
            return note
        return (
            note
            + " "
            + _("Status as of {0}; tasks and hours as {1} ended.").format(
                day(today), day(ended)
            )
        )

    def status_and_completion(self):
        (lx, lw), (rx, rw) = columns(2, gap=18)
        h = BOTTOM - TOP
        left = panel(lx, TOP, lw, h, _("Projects by status"))
        parts = self.state_parts(self.sum)
        c.pie(left, parts, 113, 137, 81, 49, _("projects"))
        c.legend(left, parts, 230, 137, lw - 230 - 18, 29)
        c.text(left, 17, 262, lw - 34, _("Projects by completion"), bold=True)
        bars(
            left,
            [
                {
                    "name": label,
                    "parts": [(step["count"], TEAL)],
                    "text": number(step["count"]),
                }
                for label, step in zip(
                    (
                        _("No tasks yet"),
                        "0 – 25%",
                        "26 – 50%",
                        "51 – 75%",
                        "76 – 99%",
                        "100%",
                    ),
                    self.report["completion"],
                )
            ],
            100,
            32,
            y=290,
            h=h - 310,
            pitch=38,
        )
        started = sorted(
            (r for r in self.rows if rules.is_open(r) and r["tasks"]["total"]),
            key=lambda r: (
                r["tasks"]["completed"] / r["tasks"]["total"],
                -r["tasks"]["total"],
            ),
        )
        shown = started[:16]
        right = panel(rx, TOP, rw, h, _("Open projects, least complete first"))
        right["legend"] = [
            (self.states[state], STATE_COLORS[state])
            for state in rules.OPEN_STATES
            if any(r["state"] == state for r in shown)
        ]
        if not shown:
            c.empty(right, _("No open project has tasks."))
        bars(
            right,
            [
                {
                    "name": r["project_name"],
                    "parts": [(r["completion_pct"], STATE_COLORS[r["state"]])],
                    "text": f"{r['completion_pct']}% · "
                    + _("{0} of {1}").format(
                        r["tasks"]["completed"], r["tasks"]["total"]
                    ),
                }
                for r in shown
            ],
            212,
            108,
            top=100,
            h=h - 54 - (34 if len(started) > len(shown) else 14),
        )
        if len(started) > len(shown):
            c.text(
                right,
                17,
                h - 30,
                rw - 34,
                _("{0} more open projects are further along.").format(
                    len(started) - len(shown)
                ),
                color=GRAY,
            )
        self.add(
            _("Project status and completion"),
            self.dated(
                _("How many projects are in each status, and how far the work has got.")
            ),
            [left, right],
        )

    def group_columns(self) -> list[str]:
        """The status columns of the by-type table: those any project is in, and the main
        four."""
        return [
            state
            for state in STATE_COLORS
            if self.sum[state] or state in ("active", "delayed", "pending", "completed")
        ]

    def by_type(self):
        groups = self.report["by_type"]
        states = self.group_columns()
        cols = [(_("Project type"), 190, ""), (_("Projects"), 78, "r")]
        cols += [(self.states[state], 84, "r") for state in states]
        cols += [
            (_("Tasks"), 76, "r"),
            (_("Pending"), 76, "r"),
            (_("Overdue"), 76, "r"),
            (_("Est. h"), 86, "r"),
            (_("Actual h"), 86, "r"),
            (_("In period h"), 92, "r"),
        ]

        def line(g, name):
            return [
                name,
                number(g["projects"]),
                *(number(g[state]) for state in states),
                number(g["tasks"]),
                number(g["pending_tasks"]),
                alarm(g["overdue_tasks"]),
                rules.hours(g["estimated_hours"]),
                rules.hours(g["actual_hours"]),
                rules.hours(g["range_hours"]),
            ]

        missing = _("Type not set")
        body = [line(g, named(g["name"] and _(g["name"]), missing)) for g in groups]
        body.append(
            {"cells": line(self.totals(), cell(_("Total"), bold=True)), "total": True}
        )
        grid = table(LEFT, TOP, WIDTH, cols, body, row_h=31)
        y = TOP + c.table_height(grid) + GAP
        (lx, lw), (rx, rw) = columns(2, gap=18)
        h = min(BOTTOM - y, 70 + 40 * len(groups))
        left = panel(
            lx,
            y,
            lw,
            h,
            _("Status in each type"),
            [(self.states[state], STATE_COLORS[state]) for state in states],
        )
        name = lambda g: _(g["name"]) if g["name"] else missing  # noqa: E731
        bars(
            left,
            [
                {
                    "name": name(g),
                    "parts": [(g[state], STATE_COLORS[state]) for state in states],
                    "text": number(g["projects"]),
                }
                for g in groups
            ],
            140,
            36,
            pitch=38,
            track=False,
        )
        right = panel(rx, y, rw, h, _("Hours logged in the period, by type"))
        bars(
            right,
            [
                {
                    "name": name(g),
                    "parts": [(g["range_hours"], TEAL)],
                    "text": _("{0} h").format(rules.hours(g["range_hours"])),
                }
                for g in groups
            ],
            140,
            76,
            y=54,
            pitch=38,
        )
        self.add(
            _("Projects by type"),
            _("Different kinds of project, side by side."),
            [grid, left, right],
        )

    def totals(self) -> dict:
        """The whole report in the shape of a type's or a lead's line."""
        s = self.sum
        return {
            **{state: s[state] for state in rules.STATES},
            "projects": s["total"],
            "tasks": s["tasks"]["total"],
            "pending_tasks": s["tasks"]["pending"],
            "overdue_tasks": s["tasks"]["overdue"],
            **{k: s[k] for k in ("estimated_hours", "actual_hours", "range_hours")},
        }

    def project_list(self):
        order = {"delayed": 0, "active": 1, "pending": 1, "on_hold": 2, "completed": 3}
        rows = sorted(
            self.rows,
            key=lambda r: (
                order.get(r["state"], 4),
                r["end"] is None,
                r["end"] or "",
                r["project_name"],
            ),
        )
        cols = [
            (_("Project"), 206, ""),
            (_("Type"), 104, ""),
            (_("Project lead"), 118, ""),
            (_("Status"), 78, ""),
            (_("Start"), 79, ""),
            (_("End"), 79, ""),
            (_("Days left"), 64, "r"),
            (_("Completion"), 112, ""),
            (_("Tasks"), 50, "r"),
            (_("Done"), 50, "r"),
            (_("Pending"), 58, "r"),
            (_("Overdue"), 60, "r"),
            (_("Est. h"), 64, "r"),
            (_("Actual h"), 66, "r"),
        ]
        self.add_pages(
            _("Project list"),
            self.dated(
                _("All {0} projects: delayed first, then by nearest end date.").format(
                    len(rows)
                )
            ),
            rows,
            PROJECT_ROWS,
            lambda chunk, first, last: [
                table(
                    LEFT,
                    TOP,
                    WIDTH,
                    cols,
                    [self.project_line(r) for r in chunk],
                    row_h=34,
                )
            ],
        )

    def project_line(self, r: dict) -> list:
        color = STATE_COLORS[r["state"]]
        left = r["days_left"]
        if left is None:
            days = dash()
        elif left < 0:
            days = cell(_("{0} late").format(number(-left)), RED, bold=True)
        else:
            soon = left <= rules.DUE_LATER
            days = cell(number(left), AMBER if soon else None, bold=soon)
        done = r["completion_pct"]
        return [
            cell(r["project_name"], bold=True, wrap=True),
            cell(_(r["project_type"]), wrap=True)
            if r["project_type"]
            else cell(_("Not set"), GRAY),
            cell(r["manager_name"], wrap=True)
            if r["manager"]
            else cell(_("Not set"), GRAY),
            cell(self.states[r["state"]], color, bold=True),
            day(r["start"]) if r["start"] else dash(),
            _("Ongoing") if r["ongoing"] else day(r["end"]) if r["end"] else dash(),
            days,
            cell(_("No tasks"), GRAY)
            if done is None
            else cell(f"{done}%", bar=done, bar_color=color),
            number(r["tasks"]["total"]),
            number(r["tasks"]["completed"]),
            number(r["tasks"]["pending"]),
            alarm(r["tasks"]["overdue"]),
            rules.hours(r["estimated_hours"]) if r["estimated_hours"] else dash(),
            over(r["actual_hours"], r["estimated_hours"]),
        ]

    def by_lead(self):
        cols = [
            (_("Project lead"), 150, ""),
            (_("Projects"), 66, "r"),
            (_("Active"), 56, "r"),
            (_("Delayed"), 64, "r"),
            (_("Tasks"), 58, "r"),
            (_("Pending"), 64, "r"),
            (_("Overdue"), 66, "r"),
            (_("Est. h"), 68, "r"),
            (_("Actual h"), 70, "r"),
            (_("In period h"), 80, "r"),
        ]

        def line(g, name):
            return [
                name,
                number(g["projects"]),
                number(g["active"]),
                alarm(g["delayed"]),
                number(g["tasks"]),
                number(g["pending_tasks"]),
                number(g["overdue_tasks"]),
                rules.hours(g["estimated_hours"]),
                rules.hours(g["actual_hours"]),
                rules.hours(g["range_hours"]),
            ]

        most = max(g["projects"] for g in self.report["by_lead"])
        size = 15

        def draw(chunk, first, last):
            body = [line(g, named(g["name"], _("Not set"))) for g in chunk]
            if last:
                total = line(self.totals(), cell(_("Total"), bold=True))
                body.append({"cells": total, "total": True})
            grid = table(LEFT, TOP, 742, cols, body, row_h=32)
            h = c.table_height(grid)
            chart = panel(
                LEFT + 742 + 18,
                TOP,
                WIDTH - 742 - 18,
                h,
                _("Projects per lead"),
                [(_("Active"), BLUE), (_("Delayed"), RED), (_("Other"), GRAY)],
            )
            bars(
                chart,
                [
                    {
                        "name": g["name"] or _("Not set"),
                        "parts": [
                            (g["active"], BLUE),
                            (g["delayed"], RED),
                            (g["projects"] - g["active"] - g["delayed"], GRAY),
                        ],
                        "text": number(g["projects"]),
                    }
                    for g in chunk
                ],
                130,
                28,
                top=most,
                track=False,
                pitch=32,
            )
            return [grid, chart]

        self.add_pages(
            _("Project lead view"),
            _("Which lead holds which load, and where the delays sit."),
            self.report["by_lead"],
            size,
            draw,
        )

    def attention(self):
        rows = sorted(
            (r for r in self.rows if r["attention"]),
            key=lambda r: (
                -r["days_late"],
                -r["tasks"]["overdue"],
                -(r["over_estimate_pct"] or 0),
                r["project_name"],
            ),
        )
        limits = self.report["thresholds"]
        note = _(
            "{0}: past the end date, {1} or more overdue tasks, or {2}% or more over the estimated hours."
        ).format(
            _("1 project") if len(rows) == 1 else _("{0} projects").format(len(rows)),
            limits["attention_overdue_tasks"],
            limits["attention_over_estimate_pct"],
        )
        if not rows:
            self.add(
                _("Projects that need attention"),
                note,
                [
                    remark(
                        LEFT,
                        TOP,
                        WIDTH,
                        40,
                        _("Nothing to follow up."),
                        _("No project is late or past its limits."),
                        GREEN,
                    )
                ],
            )
            return
        # money and AMC only take a column when they are the reason anywhere
        other = lambda r: ", ".join(  # noqa: E731
            why
            for why, holds in (
                (_("Payment"), r["overdue_amount"] and rules.is_open(r)),
                (_("AMC expired"), r["amc_group"] == "expired"),
            )
            if holds
        )
        extra = any(other(r) for r in rows)
        cols = [
            (_("Project"), 218 if extra else 250, ""),
            (_("Lead"), 118 if extra else 140, ""),
            (_("Days late"), 52, "r"),
            (_("Overdue tasks"), 62, "r"),
            (_("Over est. h"), 70, "r"),
        ]
        if extra:
            cols.append((_("Also"), 88, ""))

        def line(r):
            late, tasks, past = (
                r["days_late"],
                r["tasks"]["overdue"],
                r["over_estimate_pct"],
            )
            cells = [
                cell(r["project_name"], bold=True),
                cell(r["manager_name"]) if r["manager"] else cell(_("Not set"), GRAY),
                cell(number(late), RED, bold=True) if late else dash(),
                cell(number(tasks), RED, bold=True) if tasks else dash(),
                cell(f"+{number(past)}%", AMBER, bold=True) if past else dash(),
            ]
            return [*cells, cell(other(r), RED)] if extra else cells

        def draw(chunk, first, last):
            half = math.ceil(len(chunk) / 2) if len(chunk) > 12 else len(chunk)
            sides = [side for side in (chunk[:half], chunk[half:]) if side]
            row_h = min(30, (BOTTOM - TOP - 34) // max(half, 1))
            return [
                table(x, TOP, w, cols, [line(r) for r in side], row_h=row_h, head_h=34)
                for (x, w), side in zip(columns(2, gap=18), sides)
            ]

        self.add_pages(_("Projects that need attention"), note, rows, 42, draw)

    # --- what the whole report and one project's share -----------------------------------

    def shared_slides(self, whole_report: bool):
        self.part("delivery").timeline(whole_report)
        self.tracker(whole_report)
        self.part("tasks")
        if whole_report:
            self.open_work()
        self.due_tasks()
        self.part("hours")
        if whole_report:
            self.project_hours()
        self.timesheets()
        self.part("finance").payments(whole_report)
        self.part("amc").amc(whole_report)
        if whole_report:
            self.part("team").team()
        self.part("workload")
        if whole_report:
            self.team_workload()
        self.contribution()

    # --- delivery -------------------------------------------------------------------

    def timeline(self, whole_report: bool):
        today = getdate(self.report["today"])
        first = getdate(
            add_months(getdate(self.report["from_date"]).replace(day=1), -6)
        )
        last = getdate(add_months(getdate(self.report["to_date"]).replace(day=1), 4))
        places = {phase: i for i, phase in enumerate(PHASE_COLORS)}
        shown = [
            r
            for r in self.rows
            if r["delivery"]
            or (rules.is_open(r) and r["start"] and (r["end"] or r["ongoing"]))
        ]
        # delivery projects first, by phase; then the others by end date
        shown.sort(
            key=lambda r: (
                r["delivery"] is None,
                places[r["delivery"]["phase"]] if r["delivery"] else 0,
                r["end"] or "9999",
                r["project_name"],
            )
        )
        # one project's dates are on its page; only delivery steps add to them
        if not whole_report and not any(r["delivery"] for r in shown):
            return
        undated = sum(rules.is_open(r) and r not in shown for r in self.rows)
        if not shown:
            if whole_report:
                self.add(
                    _("Project delivery timeline"),
                    _(
                        "Start, implementation, UAT, sign-off and go-live for each project."
                    ),
                    [
                        remark(
                            LEFT,
                            TOP,
                            WIDTH,
                            40,
                            _("Nothing to draw yet."),
                            _("No open project has a start and an end date."),
                            GRAY,
                        )
                    ],
                )
            return
        note = _("Start, implementation, UAT, sign-off and go-live on one time line.")
        if undated:
            note += " " + _(
                "{0} open projects without a start or an end date are left out."
            ).format(undated)
        pages_of_rows = list(pages(shown, TIMELINE_ROWS))
        for i, chunk in enumerate(pages_of_rows):
            title = _("Project delivery timeline")
            if len(pages_of_rows) > 1:
                title = _("{0} ({1} of {2})").format(title, i + 1, len(pages_of_rows))
            self.add(title, note, [self.timeline_panel(chunk, first, last, today)])

    def timeline_panel(self, rows, first, last, today) -> dict:
        keys = []
        if any(r["delivery"] for r in rows):
            keys = [
                (_("Implementation"), BLUE),
                (_("UAT"), AMBER),
                (_("Go-live preparation"), VIOLET),
                (_("Live / support"), GREEN),
            ]
        if any(not r["delivery"] for r in rows):
            keys += [(_("Start to end, no UAT"), TEAL), (_("Past its end date"), RED)]
        pitch = 37
        box = panel(
            LEFT, TOP, WIDTH, 92 + pitch * len(rows) + 24, _("Delivery phases"), keys
        )
        if any(r["delivery"] for r in rows):
            y = 41
            c.circle(box, WIDTH - 372, y, 5, "#ffffff", AMBER, 1.5)
            c.text(box, WIDTH - 362, y - 8, 90, _("UAT signed off"))
            c.diamond(box, WIDTH - 262, y, "#ffffff", GRAY, 6)
            hint = _("Go-live (filled = done, red = missed)")
            c.text(box, WIDTH - 250, y - 8, 236, hint)
        x, w, y = 230, WIDTH - 230 - 24, 78
        span = date_diff(last, first)

        def at(value) -> float:
            return x + max(0, min(date_diff(value, first), span)) * w / span

        bottom = y + pitch * len(rows)
        month = first
        while month < last:
            c.line(box, at(month), y - 4, at(month), bottom)
            c.text(
                box,
                at(month) + 4,
                y - 22,
                80,
                formatdate(month, "MMM yyyy"),
                size=11,
                color=GRAY,
            )
            month = getdate(add_months(month, 1))
        for i, r in enumerate(rows):
            top = y + pitch * i
            c.text(box, 17, top + 3, x - 34, r["project_name"], color=INK, bold=True)
            kind = _(r["project_type"]) if r["project_type"] else _("Type not set")
            c.text(box, 17, top + 18, x - 34, kind, size=10.5, color=GRAY, h=13)
            middle = top + pitch / 2
            for bar in r["timeline"]:
                start, end = getdate(bar["from"]), getdate(bar["to"])
                color, thin = TIMELINE_COLORS[bar["kind"]], bar["kind"] == "live"
                if end < first or start > last:
                    continue
                left, right = at(start), at(add_days(end, 1))
                thick = 5 if thin else 14
                faded = 0.35 if start > today else 1
                length = max(right - left - 1.5, 3)
                c.rect(box, left, middle - thick / 2, length, thick, color, 3, faded)
            self.milestones(box, r, at, middle, first, last, today)
        if first <= today <= last:
            c.dashes(box, at(today), y - 4, bottom + 4, RED)
            c.text(
                box, at(today) - 40, bottom + 6, 80, _("Today"), "center", 11, RED, True
            )
        return box

    @staticmethod
    def milestones(box, r, at, middle, first, last, today):
        d = r["delivery"] or {}
        signed = getdate(d["uat_signed"]) if d.get("uat_signed") else None
        if signed and first <= signed <= last:
            c.circle(box, at(signed), middle, 5, "#ffffff", AMBER, 1.5)
        live = getdate(d["went_live"]) if d.get("went_live") else None
        planned = getdate(d["go_live_planned"]) if d.get("go_live_planned") else None
        when = live or planned
        if when and first <= when <= last:
            fill = GREEN if live else "#ffffff"
            edge = GREEN if live else RED if when < today else GRAY
            c.diamond(box, at(when), middle, fill, edge)

    def tracker(self, whole_report: bool):
        rows = [r for r in self.rows if r["delivery"]]
        if not rows and not whole_report:
            return
        places = {phase: i for i, phase in enumerate(PHASE_COLORS)}
        rows.sort(
            key=lambda r: (
                places[r["delivery"]["phase"]],
                r["delivery"]["go_live_planned"] or "9999",
                r["project_name"],
            )
        )

        def count(phase) -> int:
            return sum(r["delivery"]["phase"] == phase for r in rows)

        cards = tiles(
            TOP,
            [
                (
                    _("In implementation"),
                    count("implementation"),
                    _("being built"),
                    BLUE,
                ),
                (_("In UAT"), count("uat"), _("waiting for client sign-off"), AMBER),
                (
                    _("Go-live pending"),
                    count("go_live_pending"),
                    _("signed off, not live yet"),
                    RED,
                ),
                (_("Live"), count("live"), _("delivered"), GREEN),
            ],
        )
        title = _("UAT sign-off and go-live tracker")
        note = _("Planned against actual dates, so a slipping delivery is easy to see.")
        y = TOP + 88 + GAP
        if not rows:
            text = _(
                "Add them under Delivery dates on a project's edit form, or send its UAT sign-off; the project then shows here and on the timeline."
            )
            self.add(
                title,
                note,
                [
                    *cards,
                    remark(
                        LEFT,
                        y,
                        WIDTH,
                        40,
                        _("No project has delivery dates yet."),
                        text,
                        GRAY,
                    ),
                ],
            )
            return
        labels = {
            "implementation": _("Implementation"),
            "uat": _("In UAT"),
            "go_live_pending": _("Go-live pending"),
            "live": _("Live"),
        }
        tones = {
            "implementation": BLUE,
            "uat": AMBER,
            "go_live_pending": RED,
            "live": GREEN,
        }
        cols = [
            (_("Project"), 134, ""),
            (_("Type"), 98, ""),
            (_("Lead"), 82, ""),
            (_("Start"), 80, ""),
            (_("Impl. end"), 80, ""),
            (_("Impl. period"), 64, ""),
            (_("UAT plan"), 80, ""),
            (_("Signed off"), 80, ""),
            (_("UAT status"), 107, ""),
            (_("Go-live plan"), 82, ""),
            (_("Went live"), 80, ""),
            (_("Go-live status"), 107, ""),
            (_("Phase"), 108, ""),
        ]

        def line(r):
            d = r["delivery"]
            days = d["implementation_days"]
            return [
                cell(r["project_name"], bold=True, wrap=True),
                cell(
                    _(r["project_type"] or "Not set"),
                    None if r["project_type"] else GRAY,
                    wrap=True,
                ),
                cell(r["manager_name"], wrap=True)
                if r["manager"]
                else cell(_("Not set"), GRAY),
                day(r["start"]),
                day(d["implementation_end"]),
                _("{0} days").format(days) if days and days > 0 else "—",
                day(d["uat_planned"]),
                day(d["uat_signed"]),
                self.step_badge(d["uat_days_late"], d["uat_signed"]),
                day(d["go_live_planned"]),
                day(d["went_live"]),
                self.step_badge(d["go_live_days_late"], d["went_live"]),
                cell(badge=(labels[d["phase"]], tones[d["phase"]])),
            ]

        self.add_pages(
            title,
            note,
            rows,
            12,
            lambda chunk, first, last: [
                *cards,
                table(
                    LEFT, y, WIDTH, cols, [line(r) for r in chunk], row_h=34, head_h=32
                ),
            ],
        )

    @staticmethod
    def step_badge(late: int | None, done) -> dict:
        """A step against its plan: on time, late, or how long it still has."""
        if late is None:
            return cell(badge=(_("Done"), GREEN)) if done else dash()
        if late > 0:
            return cell(
                badge=(
                    _("1 day late") if late == 1 else _("{0} days late").format(late),
                    AMBER if done else RED,
                )
            )
        if done:
            return cell(badge=(_("On time"), GREEN))
        if late == 0:
            return cell(badge=(_("due today"), AMBER))
        return cell(
            badge=(
                _("due in 1 day") if late == -1 else _("due in {0} days").format(-late),
                GRAY,
            )
        )

    # --- one project ------------------------------------------------------------------

    def one_project(self, r: dict):
        tasks, d = r["tasks"], r["delivery"] or {}
        cards = [
            (
                _("Completion"),
                percent(r["completion_pct"]) if tasks["total"] else _("No tasks"),
                _("{0} of {1} tasks done").format(tasks["completed"], tasks["total"]),
                BLUE,
            ),
            (
                _("Pending tasks"),
                number(tasks["pending"]),
                _("{0} overdue").format(tasks["overdue"]),
                RED if tasks["overdue"] else AMBER,
            ),
            self.hours_card(r),
            self.go_live_card(d),
            self.collected_card(r),
        ]
        y = TOP + 88 + GAP
        facts = [
            (_("Client"), r["customer"], None),
            (_("Type"), r["project_type"] and _(r["project_type"]), None),
            (_("Project lead"), r["manager_name"], None),
            (_("Status"), self.states[r["state"]], STATE_COLORS[r["state"]]),
            (_("Start date"), r["start"] and day(r["start"]), None),
            (
                _("End date"),
                _("Ongoing") if r["ongoing"] else r["end"] and day(r["end"]),
                RED if r["days_late"] else None,
            ),
            (
                _("Implementation period"),
                _("{0} days").format(d["implementation_days"])
                if d.get("implementation_days")
                else None,
                None,
            ),
            (_("UAT sign-off"), d.get("uat_signed") and day(d["uat_signed"]), None),
            (_("Go-live"), d.get("went_live") and day(d["went_live"]), None),
            (_("AMC"), pr.amc_state_text(r) if r["amc_status"] else None, None),
        ]
        left = panel(LEFT, y, 421, 46 + 32 * len(facts), r["project_name"])
        for i, (label, value, color) in enumerate(facts):
            top = 36 + 32 * i
            c.text(left, 17, top + 7, 150, label, size=13, h=18)
            c.text(
                left,
                170,
                top + 7,
                421 - 187,
                value or _("Not set"),
                "right",
                13,
                color or (INK if value else GRAY),
                bool(value),
                18,
            )
            if i < len(facts) - 1:
                c.line(left, 17, top + 32, 404, top + 32)
        x, w = LEFT + 421 + 18, WIDTH - 421 - 18
        people = r["contributions"]
        # the table and the chart share the height; a big team keeps those with most hours
        shown = people[:6] if len(people) > 7 else people
        cols = [
            (_("Project member"), 150, ""),
            (_("Role"), 150, ""),
            (_("Tasks"), 54, "r"),
            (_("Done"), 54, "r"),
            (_("Pending"), 60, "r"),
            (_("Overdue"), 62, "r"),
            (_("Est. h"), 66, "r"),
            (_("Actual h"), 70, "r"),
        ]
        line = lambda p, name: [  # noqa: E731
            name,
            p.get("role") or dash(),
            number(p["tasks"]),
            number(p["completed"]),
            number(p["pending"]),
            alarm(p["overdue"]),
            rules.hours(p["estimated_hours"]),
            over(p["hours"], p["estimated_hours"]),
        ]
        body = [line(p, cell(p["name"], bold=True)) for p in shown]
        if len(shown) < len(people):
            rest = people[len(shown) :]
            keys = (
                "tasks",
                "completed",
                "pending",
                "overdue",
                "estimated_hours",
                "hours",
            )
            others = {k: sum(p[k] for p in rest) for k in keys}
            body.append(line(others, cell(_("{0} others").format(len(rest)), GRAY)))
        # the project's own figures: a task two people share counts once
        total = {
            **tasks,
            "tasks": tasks["total"],
            "estimated_hours": r["estimated_hours"],
            "hours": r["actual_hours"],
        }
        body.append(
            {"cells": line(total, cell(_("Project"), bold=True)), "total": True}
        )
        grid = table(x, y, w, cols, body, row_h=24)
        blocks = [*tiles(TOP, cards), left, grid]
        y += c.table_height(grid) + GAP
        worked = [p for p in people if p["hours"] or p["estimated_hours"]][:6]
        if worked and BOTTOM - y > 60 + 14 * len(worked):
            chart = panel(
                x,
                y,
                w,
                min(BOTTOM - y, 54 + 30 * len(worked)),
                _("Hours by member: actual against estimate"),
            )
            bars(chart, [self.against(p["name"], p) for p in worked], 130, 110)
            blocks.append(chart)
        self.add(
            r["project_name"],
            _("The project at a glance: progress, people and dates."),
            blocks,
        )

    @staticmethod
    def against(name: str, p: dict, key="hours") -> dict:
        """A bar of actual hours against the estimate."""
        actual, estimated = p[key], p["estimated_hours"]
        color = GRAY if not estimated else RED if actual > estimated else TEAL
        return {
            "name": name,
            "parts": [(actual, color)],
            "text": _("{0} of {1} h").format(
                rules.hours(actual), rules.hours(estimated) if estimated else "—"
            ),
        }

    def hours_card(self, r: dict) -> tuple:
        actual, estimated = r["actual_hours"], r["estimated_hours"]
        if not estimated:
            return (_("Hours"), rules.hours(actual), _("no estimate"), TEAL)
        past = r["over_estimate_pct"]
        return (
            _("Hours"),
            f"{rules.hours(actual)} / {rules.hours(estimated)}",
            _("{0}% over estimate").format(past)
            if past is not None
            else _("actual / estimated"),
            RED if past is not None else TEAL,
        )

    @staticmethod
    def go_live_card(d: dict) -> tuple:
        late, live = d.get("go_live_days_late"), d.get("went_live")
        if live:
            return (_("Go-live"), day(live), _("went live"), GREEN)
        if late is None:
            return (_("Go-live"), _("Not planned"), _("no go-live date"), GRAY)
        planned = _("planned {0}").format(day(d["go_live_planned"]))
        if late > 0:
            return (_("Go-live"), _("{0} days late").format(late), planned, RED)
        return (_("Go-live"), _("In {0} days").format(-late), planned, BLUE)

    def collected_card(self, r: dict) -> tuple:
        if not r["amount"]:
            return (_("Collected"), _("No data"), _("no amount linked"), GRAY)
        received = flt(r["received"])
        return (
            _("Collected"),
            f"{math.floor(received * 100 / r['amount'])}%",
            _("{0} of {1}").format(self.money(received), self.money(r["amount"])),
            GREEN,
        )

    # --- tasks and hours ----------------------------------------------------------------

    def open_work(self):
        tasks = self.sum["tasks"]
        by = lambda key: sorted(  # noqa: E731
            (r for r in self.rows if r["tasks"][key]),
            key=lambda r: (-r["tasks"][key], r["project_name"]),
        )
        pending, overdue = by("pending"), by("overdue")
        cards = [
            (_("Total tasks"), number(tasks["total"]), _("all projects"), TEAL),
            (
                _("Pending"),
                number(tasks["pending"]),
                _("in {0} projects").format(len(pending)),
                AMBER,
            ),
            (
                _("Overdue"),
                number(tasks["overdue"]),
                _("in {0} projects").format(len(overdue)),
                RED,
            ),
            (
                _("Done"),
                percent(rules.done_pct(tasks["completed"], tasks["total"])),
                _("of all tasks"),
                GREEN,
            ),
        ]
        y = TOP + 88 + GAP
        blocks = tiles(TOP, cards)
        for (x, w), key, title, rows, color in zip(
            columns(2, gap=18),
            ("pending", "overdue"),
            (_("Pending tasks, highest first"), _("Overdue tasks, highest first")),
            (pending, overdue),
            (AMBER, RED),
        ):
            box = panel(x, y, w, BOTTOM - y, title)
            if not rows:
                c.empty(box, _("None."))
            bars(
                box,
                [
                    {
                        "name": r["project_name"],
                        "parts": [(r["tasks"][key], color)],
                        "text": number(r["tasks"][key]),
                    }
                    for r in rows[:TOP_BARS]
                ],
                240,
                40,
                h=BOTTOM - y - 38 - 34,
            )
            rest = rows[TOP_BARS:]
            if rest:
                c.text(
                    box,
                    17,
                    BOTTOM - y - 30,
                    w - 34,
                    _("{0} more projects have {1} between them.").format(
                        len(rest), sum(r["tasks"][key] for r in rest)
                    ),
                    color=GRAY,
                )
            blocks.append(box)
        self.add(
            _("Pending and overdue tasks by project"),
            _(
                "Where open work is piling up. Overdue tasks are part of the pending ones."
            ),
            blocks,
        )

    def due_tasks(self):
        tasks = self.report["open_tasks"]
        count = lambda group: sum(t["group"] == group for t in tasks)  # noqa: E731
        # a range that is over shows the tasks as its last day ended, so the next day's
        # are the ones that were about to fall due
        ended = self.report["to_date"]
        over_now = ended < self.report["today"]
        cards = [
            (_("Overdue"), count("overdue"), _("past the due date"), RED),
            (
                _("Due the next day") if over_now else _("Due today"),
                count("today"),
                day(add_days(ended, 1) if over_now else self.report["today"]),
                AMBER,
            ),
            (
                _("Due in 7 days"),
                count("week"),
                _("after that day") if over_now else _("after today"),
                AMBER,
            ),
            (_("Later"), count("later"), _("more than 7 days away"), GRAY),
            (_("No due date"), count("none"), _("date to be added"), GRAY),
        ]
        y = TOP + 88 + GAP
        title = _("Due task list")
        note = (
            _("Task-level follow-up, as {0} ended.").format(day(ended))
            if over_now
            else _("Task-level follow-up: what is late, due today and due this week.")
        )
        if not tasks:
            text = (
                _("Every task in this report is done.")
                if self.sum["tasks"]["total"]
                else _("No tasks in this report.")
            )
            self.add(
                title,
                note,
                [*tiles(TOP, cards), remark(LEFT, y, WIDTH, 40, "", text, GREEN)],
            )
            return
        shown = tasks[: TASK_ROWS * TASK_SLIDES]
        if len(shown) < len(tasks):
            note += " " + _(
                "The {0} most urgent of {1} open tasks; the Excel download lists every one."
            ).format(len(shown), len(tasks))
        cols = [
            (_("Task"), 300, ""),
            (_("Project"), 190, ""),
            (_("Assigned to"), 160, ""),
            (_("Due date"), 82, ""),
            (_("Due status"), 118, ""),
            (_("Task status"), 104, ""),
            (_("Est. h"), 60, "r"),
            (_("Actual h"), 66, "r"),
        ]

        def line(t):
            left = t["days_left"]
            if left is None:
                due = cell(badge=(_("No due date"), GRAY))
            elif left < 0:
                due = cell(
                    badge=(
                        _("1 day overdue")
                        if left == -1
                        else _("{0} days overdue").format(-left),
                        RED,
                    )
                )
            elif left == 0:
                due = cell(
                    badge=(_("Due the next day") if over_now else _("Due today"), AMBER)
                )
            else:
                label = (
                    _("Due in 1 day")
                    if left == 1
                    else _("Due in {0} days").format(left)
                )
                due = cell(badge=(label, AMBER if left <= rules.DUE_SOON else GRAY))
            return [
                cell(t["subject"], bold=True),
                cell(t["project_name"]),
                cell(", ".join(t["people"]))
                if t["people"]
                else cell(_("Nobody"), GRAY),
                day(t["due"]),
                due,
                _(t["status"]),
                rules.hours(t["estimated_hours"]) if t["estimated_hours"] else dash(),
                over(t["actual_hours"], t["estimated_hours"]),
            ]

        self.add_pages(
            title,
            note,
            shown,
            TASK_ROWS,
            lambda chunk, first, last: [
                *tiles(TOP, cards),
                table(LEFT, y, WIDTH, cols, [line(t) for t in chunk], row_h=27),
            ],
        )

    def project_hours(self):
        worked = sorted(
            (r for r in self.rows if r["actual_hours"]),
            key=lambda r: (-r["actual_hours"], r["project_name"]),
        )[:TOP_BARS]
        h = BOTTOM - TOP
        left = panel(
            LEFT,
            TOP,
            619,
            h,
            _("Actual against estimated hours, top {0}").format(TOP_BARS),
            [
                (_("Actual, within estimate"), TEAL),
                (_("Actual, over estimate"), RED),
                (_("No estimate"), GRAY),
                (_("Estimate"), INK),
            ],
        )
        if not worked:
            c.empty(left, _("No time is logged yet."))
        top = max(
            (max(r["actual_hours"], r["estimated_hours"]) for r in worked), default=1
        )
        bars(
            left,
            [
                {
                    **self.against(r["project_name"], r, "actual_hours"),
                    "mark": r["estimated_hours"] or None,
                }
                for r in worked
            ],
            196,
            122,
            top=top,
            y=62,
            pitch=40,
        )
        now = sorted(
            (r for r in self.rows if r["range_hours"]),
            key=lambda r: (-r["range_hours"], r["project_name"]),
        )[:TOP_BARS]
        right = panel(
            LEFT + 619 + 18,
            TOP,
            WIDTH - 619 - 18,
            h,
            _("Hours logged in the period, top {0}").format(TOP_BARS),
        )
        if not now:
            c.empty(right, _("No time was logged in this period."))
        bars(
            right,
            [
                {
                    "name": r["project_name"],
                    "parts": [(r["range_hours"], TEAL)],
                    "text": _("{0} h").format(rules.hours(r["range_hours"])),
                }
                for r in now
            ],
            212,
            70,
            y=62,
            pitch=40,
        )
        self.add(
            _("Project hours"),
            _(
                "Left: all the time spent on a project until now. Right: only the time of this period."
            ),
            [left, right],
        )

    def timesheets(self):
        grid = self.report["timesheets"]
        title = _("Project-wise timesheets")
        note = _("Who spent how many hours on which project, with the latest entries.")
        if not grid["total"]:
            self.add(
                title,
                note,
                [
                    remark(
                        LEFT,
                        TOP,
                        WIDTH,
                        40,
                        "",
                        _("No time was logged in this period."),
                        GRAY,
                    )
                ],
            )
            return
        names = {p["user"]: p for p in self.report["people"]}
        by_hours = sorted(grid["people"], key=lambda u: -names[u]["hours"])
        single = (
            lambda rows, size: rows if len(rows) <= size + 1 else rows[:size]
        )  # noqa: E731
        people = single(by_hours, GRID_PEOPLE)
        others = by_hours[len(people) :]
        on_projects = [r for r in grid["rows"] if r["project"]]
        rows = single(on_projects, GRID_PROJECTS)
        lines = [(named(r["project_name"], ""), [r]) for r in rows]
        rest = on_projects[len(rows) :]
        if rest:
            lines.append((cell(_("{0} other projects").format(len(rest)), GRAY), rest))
        no_project = [r for r in grid["rows"] if not r["project"]]
        if no_project:
            lines.append((cell(_("No project"), GRAY), no_project))
        spent = lambda group, users: round(  # noqa: E731
            sum(r["hours"].get(u, 0) for r in group for u in users), 2
        )
        cells = [
            [spent(group, [u]) for u in people]
            + ([spent(group, others)] if others else [])
            for _name, group in lines
        ]
        top = max((value for row in cells for value in row), default=1)

        def heat(value):
            if not value:
                return dash()
            fill, ink = c.shade(value, top)
            return cell(rules.hours(value), ink, heat=fill)

        cols = [(_("Project"), 180, "")]
        cols += [(names[u]["name"], 72, "c") for u in people]
        if others:
            cols.append((_("{0} others").format(len(others)), 72, "c"))
        cols.append((_("Total h"), 64, "r"))
        body = [
            [
                name,
                *(heat(v) for v in row),
                cell(rules.hours(spent(group, by_hours)), bold=True),
            ]
            for (name, group), row in zip(lines, cells)
        ]
        sums = [spent(grid["rows"], [u]) for u in people]
        if others:
            sums.append(spent(grid["rows"], others))
        body.append(
            {
                "cells": [
                    _("Total"),
                    *(rules.hours(v) for v in sums),
                    rules.hours(grid["total"]),
                ],
                "total": True,
            }
        )
        matrix = table(LEFT, TOP, WIDTH, cols, body, row_h=27, head_h=32)
        y = TOP + c.table_height(matrix) + GAP
        entries = self.report["entries"][: (BOTTOM - y - 27) // 26]
        latest = table(
            LEFT,
            y,
            WIDTH,
            [
                (_("Date"), 84, ""),
                (_("Member"), 140, ""),
                (_("Project"), 200, ""),
                (_("Task"), 300, ""),
                (_("What was done"), 380, ""),
                (_("Hours"), 60, "r"),
            ],
            [
                [
                    day(e["day"]),
                    e["name_of_person"],
                    cell(
                        e["project_name"] or _("No project"),
                        None if e["project"] else GRAY,
                        bold=bool(e["project"]),
                    ),
                    e["task"] or dash(),
                    e["note"] or dash(),
                    rules.hours(e["hours"]),
                ]
                for e in entries
            ],
            row_h=26,
        )
        self.add(title, note, [matrix, latest] if entries else [matrix])

    # --- payments -----------------------------------------------------------------------

    def payments(self, whole_report: bool):
        p = self.report["payments"]
        title = _("Payment collection overview")
        note = _(
            "How much is contracted, how much has come in, and what is still open."
        )
        if not p["linked"]:
            erp = self.report["erp"]
            why = (
                _("No project has an amount or an invoice linked on the ERP site.")
                if erp["available"]
                else erp["reason"]
            )
            blocks = tiles(
                TOP,
                [
                    (label, _("No data"), "", GRAY)
                    for label in (
                        _("Contract value"),
                        _("Collected"),
                        _("Due now"),
                        _("Overdue"),
                        _("Not yet due"),
                    )
                ],
                66,
            )
            blocks.append(
                remark(
                    LEFT,
                    TOP + 66 + GAP,
                    WIDTH,
                    40,
                    _("No payment data."),
                    why or "",
                    GRAY,
                )
            )
            self.add(title, note, blocks)
            return
        rows = sorted(
            (r for r in self.rows if r["amount"] or r["invoices"]),
            key=lambda r: (
                -(flt(r["amount"]) or flt(r["invoiced"])),
                r["project_name"],
            ),
        )
        if whole_report:
            self.collection(rows, p, title, note)
        self.payment_table(rows, p)
        if p["terms"]:
            self.payment_terms(rows, p)

    def collection(self, rows, p, title, note):
        blocks = tiles(
            TOP,
            [
                (
                    _("Contract value"),
                    self.money(p["amount"]),
                    _("{0} projects").format(p["linked"]),
                    BLUE,
                ),
                (
                    _("Collected"),
                    self.money(p["received"]),
                    _("{0}% of contract value").format(
                        share(p["received"], p["amount"])
                    ),
                    GREEN,
                ),
                (
                    _("Due now"),
                    self.money(p["due"]),
                    _("invoiced, inside due date"),
                    AMBER,
                ),
                (_("Overdue"), self.money(p["overdue"]), _("past the due date"), RED),
                (
                    _("Not yet due"),
                    self.money(p["not_due"]),
                    _("not invoiced yet"),
                    GRAY,
                ),
            ],
        )
        y = TOP + 88 + GAP
        blocks += tiles(
            y,
            [
                (
                    _("Fully collected"),
                    p["fully"],
                    _("complete payment received"),
                    GREEN,
                ),
                (_("Partly collected"), p["partly"], _("some of it received"), AMBER),
                (
                    _("Advance collected"),
                    p["advance_only"],
                    _("only the advance received"),
                    BLUE,
                ),
                (_("Not collected"), p["nothing"], _("no payment received"), RED),
            ],
        )
        y += 88 + GAP
        shown = rows[:TOP_BARS]
        box = panel(
            LEFT,
            y,
            WIDTH,
            min(BOTTOM - y, 72 + 30 * len(shown)),
            _("Collection by project"),
            self.money_keys(),
        )
        bars(
            box,
            [
                {
                    "name": r["project_name"],
                    "parts": [
                        (r["received"], GREEN),
                        (flt(r["outstanding"]) - flt(r["overdue_amount"]), AMBER),
                        (r["overdue_amount"], RED),
                        (r["to_invoice"], GRAY),
                    ],
                    "text": _("{0} of {1}").format(
                        short_money(r["received"], self.currency),
                        short_money(r["amount"] or r["invoiced"], self.currency),
                    ),
                }
                for r in shown
            ],
            230,
            130,
            track=False,
        )
        if len(shown) < len(rows):
            box["title"] = _("Collection by project, the {0} largest of {1}").format(
                len(shown), len(rows)
            )
        self.add(title, note, [*blocks, box])

    @staticmethod
    def money_keys() -> list[tuple]:
        return [
            (_("Collected"), GREEN),
            (_("Due now"), AMBER),
            (_("Overdue"), RED),
            (_("Not yet due"), GRAY),
        ]

    def payment_table(self, rows, p):
        statuses = {
            "paid": (_("Fully collected"), GREEN),
            "partly_paid": (_("Partly collected"), AMBER),
            "advance": (_("Advance collected"), BLUE),
            "pending": (_("Not collected"), RED),
        }
        # the advance is the first payment term, where the ERP site sends the terms
        terms = any(r["terms"] for r in rows)
        cols = [
            (_("Project"), 190, ""),
            (_("Client"), 130, ""),
            (_("Contract value"), 92, "r"),
        ]
        if terms:
            cols += [(_("Advance due"), 88, "r"), (_("Advance received"), 88, "r")]
        cols += [
            (_("Collected"), 88, "r"),
            (_("Due now"), 84, "r"),
            (_("Overdue"), 84, "r"),
            (_("Balance"), 88, "r"),
            (_("Collected %"), 116, ""),
            (_("Payment status"), 126, ""),
        ]
        due = lambda r: (  # noqa: E731
            None
            if r["outstanding"] is None
            else flt(r["outstanding"]) - flt(r["overdue_amount"])
        )

        def line(r):
            base = flt(r["amount"]) or flt(r["invoiced"])
            pct = math.floor(flt(r["received"]) * 100 / base) if base else None
            advance = r["terms"][0] if r["terms"] else None
            cells = [
                cell(r["project_name"], bold=True, wrap=True),
                cell(r["customer"] or "—", wrap=True),
                self.money(r["amount"]),
            ]
            if terms:
                cells += [
                    self.money(advance and advance["amount"]),
                    self.money(advance and advance["received"]),
                ]
            return [
                *cells,
                self.money(r["received"]),
                self.money(due(r)),
                cell(self.money(r["overdue_amount"]), RED, bold=True)
                if r["overdue_amount"]
                else self.money(r["overdue_amount"]),
                self.money(r["pending_amount"]),
                dash() if pct is None else cell(f"{pct}%", bar=pct, bar_color=GREEN),
                cell(badge=statuses[r["payment_status"]])
                if r["payment_status"]
                else dash(),
            ]

        total = [_("Total"), "", self.money(p["amount"])]
        if terms:
            firsts = [r["terms"][0] for r in rows if r["terms"]]
            total += [
                self.money(sum(t[k] for t in firsts)) for k in ("amount", "received")
            ]
        total += [
            self.money(p["received"]),
            self.money(p["due"]),
            self.money(p["overdue"]),
            self.money(p["pending"]),
            f"{share(p['received'], p['amount'])}%" if p["amount"] else "—",
            "",
        ]
        rule = [
            (_("Fully collected"), _("Nothing left to collect"), GREEN),
            (_("Partly collected"), _("Some received, some still open"), AMBER),
            (_("Advance collected"), _("Only the first payment term is paid"), BLUE),
            (_("Not collected"), _("No payment received"), RED),
        ]

        def draw(chunk, first, last):
            body = [line(r) for r in chunk]
            if last:
                body.append({"cells": total, "total": True})
            grid = table(LEFT, TOP, WIDTH, cols, body, row_h=31, head_h=32)
            y = TOP + c.table_height(grid) + GAP
            return [
                grid,
                *(
                    remark(x, y, w, 56, label, text, color, stacked=True)
                    for (x, w), (label, text, color) in zip(columns(4), rule)
                ),
            ]

        self.add_pages(
            _("Payment status by project"),
            _("Complete, partial, advance only or nothing received, for each project."),
            rows,
            13,
            draw,
        )

    def payment_terms(self, rows, p):
        terms = p["terms"]
        shown = terms[:7]
        cols = [
            (_("Payment term"), 170, ""),
            (_("Total"), 84, "r"),
            (_("Received"), 84, "r"),
            (_("Due now"), 80, "r"),
            (_("Overdue"), 80, "r"),
            (_("Not yet due"), 84, "r"),
        ]
        keys = ("amount", "received", "due", "overdue", "not_due")
        body = [
            [cell(t["term"], bold=True), *(self.money(t[k]) for k in keys)]
            for t in shown
        ]
        if len(terms) > len(shown):
            rest = terms[len(shown) :]
            body.append(
                [
                    cell(_("{0} other terms").format(len(rest)), GRAY),
                    *(self.money(sum(t[k] for t in rest)) for k in keys),
                ]
            )
        body.append(
            {
                "cells": [
                    _("Total"),
                    *(self.money(sum(t[k] for t in terms)) for k in keys),
                ],
                "total": True,
            }
        )
        (lx, lw), (rx, rw) = columns(2, gap=18)
        grid = table(rx, TOP, rw, cols, body, row_h=31)
        h = max(c.table_height(grid), 130)
        chart = panel(lx, TOP, lw, h, _("Collection by term"), self.money_keys())
        bars(
            chart,
            [
                {
                    "name": t["term"],
                    "parts": [
                        (t["received"], GREEN),
                        (t["due"], AMBER),
                        (t["overdue"], RED),
                        (t["not_due"], GRAY),
                    ],
                    "text": _("{0} of {1}").format(
                        short_money(t["received"], self.currency),
                        short_money(t["amount"], self.currency),
                    ),
                }
                for t in shown
            ],
            170,
            124,
            pitch=36,
            track=False,
        )
        blocks = [chart, grid]
        y = TOP + h + GAP
        with_terms = [r for r in rows if r["terms"]]
        room = (BOTTOM - y - 27) // 28
        states = {
            "received": (_("Received"), GREEN),
            "due": (_("Due now"), AMBER),
            "overdue": (_("Overdue"), RED),
            "not_due": (_("Not yet due"), GRAY),
        }
        # a column per term reads well up to five of them
        if len(terms) <= 5 and room >= 2:
            columns_ = [(_("Project"), 170, ""), (_("Contract value"), 100, "r")]
            columns_ += [(t["term"], 200, "") for t in terms]

            def term_cell(r, name):
                mine = next((t for t in r["terms"] if t["term"] == name), None)
                if not mine:
                    return dash()
                return cell(
                    self.money(mine["amount"]), c.SLATE, badge=states[mine["state"]]
                )

            blocks.append(
                table(
                    LEFT,
                    y,
                    WIDTH,
                    columns_,
                    [
                        [
                            cell(r["project_name"], bold=True),
                            self.money(r["amount"]),
                            *(term_cell(r, t["term"]) for t in terms),
                        ]
                        for r in with_terms[:room]
                    ],
                    row_h=28,
                )
            )
        self.add(
            _("Collection by payment term"),
            _("The same money, split by the milestone that releases it."),
            blocks,
        )

    # --- AMC ----------------------------------------------------------------------------

    def amc(self, whole_report: bool):
        rows = [r for r in self.rows if r["amc_group"]]
        if whole_report:
            self.amc_overview(rows)
        if rows:
            self.amc_list(rows)

    @staticmethod
    def amc_labels() -> dict:
        return {
            "active": _("Active"),
            "in_90": _("Expires in 61–90 days"),
            "in_60": _("Expires in 31–60 days"),
            "in_30": _("Expires in 0–30 days"),
            "expired": _("Expired"),
            "none": _("No contract"),
        }

    def amc_overview(self, rows):
        groups = {g["key"]: g for g in self.report["amc"]}
        soon = [groups[k] for k in ("in_90", "in_60", "in_30")]
        worth = lambda part: (  # noqa: E731
            " + ".join(
                whole(amount, currency) for currency, amount in totals(part).items()
            )
        )
        expiring = sum(g["count"] for g in soon)
        blocks = tiles(
            TOP,
            [
                (_("Under AMC"), len(rows), _("projects"), BLUE),
                (
                    _("Active contracts"),
                    self.sum["active_amc"],
                    _("running today"),
                    GREEN,
                ),
                (
                    _("Expiring in 90 days"),
                    expiring,
                    _("{0} to renew").format(worth(soon))
                    if worth(soon)
                    else _("part of active"),
                    AMBER,
                ),
                (
                    _("Expired"),
                    groups["expired"]["count"],
                    _("{0} not renewed").format(worth([groups["expired"]]))
                    if worth([groups["expired"]])
                    else _("not renewed"),
                    RED,
                ),
                (
                    _("No contract"),
                    groups["none"]["count"],
                    _("contract to be made"),
                    GRAY,
                ),
            ],
        )
        y = TOP + 88 + GAP
        title = _("AMC overview")
        note = _(
            "Projects under maintenance, contracts running out, and value to renew."
        )
        if not rows:
            text = _("No project in this report is under AMC.")
            self.add(title, note, [*blocks, remark(LEFT, y, WIDTH, 40, "", text, GRAY)])
            return
        labels = self.amc_labels()
        (lx, lw), (rx, rw) = columns(2, gap=18)
        h = 280
        count = panel(lx, y, lw, h, _("Contracts by time left"))
        bars(
            count,
            [
                {
                    "name": labels[key],
                    "parts": [(g["count"], AMC_COLORS[key])],
                    "text": number(g["count"]),
                }
                for key, g in groups.items()
            ],
            160,
            40,
            pitch=38,
        )
        # one bar can only add up one currency: the one most of the value is in
        whole_value = totals(groups.values())
        currency = max(whole_value, key=whole_value.get, default=self.currency)
        in_it = lambda g: sum(  # noqa: E731
            v["amount"] for v in g["value"] if v["currency"] == currency
        )
        value = panel(rx, y, rw, h, _("Contract value by time left"))
        bars(
            value,
            [
                {
                    "name": labels[key],
                    "parts": [(in_it(g), AMC_COLORS[key])],
                    "text": whole(in_it(g), currency) if in_it(g) else "—",
                }
                for key, g in groups.items()
            ],
            160,
            110,
            pitch=38,
        )
        blocks += [count, value]
        if len(whole_value) > 1:
            blocks.append(
                remark(
                    LEFT,
                    y + h + GAP,
                    WIDTH,
                    40,
                    "",
                    _(
                        "The value chart is in {0}; other currencies are in the contract list."
                    ).format(currency),
                    GRAY,
                )
            )
        self.add(title, note, blocks)

    def amc_list(self, rows):
        order = {
            "expired": 0,
            "in_30": 1,
            "in_60": 1,
            "in_90": 1,
            "active": 1,
            "none": 2,
        }
        rows = sorted(
            rows,
            key=lambda r: (
                order[r["amc_group"]],
                (r["amc"] or {}).get("days_left") or 0,
                r["project_name"],
            ),
        )
        badges = {
            "active": (_("Active"), GREEN),
            "in_90": (_("Expiring 61–90 days"), AMBER),
            "in_60": (_("Expiring 31–60 days"), AMBER),
            "in_30": (_("Expiring 0–30 days"), RED),
            "expired": (_("Expired"), RED),
            "none": (_("No contract"), GRAY),
        }
        actions = {
            "active": _("None"),
            "expired": _("Renew or close"),
            "none": _("Create contract"),
        }
        cols = [
            (_("Project"), 190, ""),
            (_("Client"), 150, ""),
            (_("AMC start"), 84, ""),
            (_("AMC expiry"), 84, ""),
            (_("Days left"), 96, ""),
            (_("AMC value"), 96, "r"),
            (_("Status"), 142, ""),
            (_("Time used"), 112, ""),
            (_("Next action"), 130, ""),
        ]
        today = self.report["today"]

        def line(r):
            a, group = r["amc"] or {}, r["amc_group"]
            color = AMC_COLORS[group]
            left = a.get("days_left")
            used = None
            if a.get("start") and a.get("end"):
                length = max(date_diff(a["end"], a["start"]), 1)
                gone = date_diff(today, a["start"])
                used = max(0, min(100, round(gone * 100 / length)))
            return [
                cell(r["project_name"], bold=True, wrap=True),
                cell(r["customer"] or "—", wrap=True),
                day(a.get("start")),
                day(a.get("end")),
                dash()
                if left is None
                else cell(
                    _("{0} days ago").format(-left)
                    if left < 0
                    else _("{0} days").format(left),
                    color,
                    bold=True,
                ),
                whole(a["value"], a["currency"]) if a.get("value") else dash(),
                cell(badge=badges[group]),
                dash() if used is None else cell(f"{used}%", bar=used, bar_color=color),
                actions.get(group, _("Send renewal quote")),
            ]

        self.add_pages(
            _("AMC contract list"),
            _("Every contract with its days left, most urgent first."),
            rows,
            15,
            lambda chunk, first, last: [
                table(LEFT, TOP, WIDTH, cols, [line(r) for r in chunk], row_h=34)
            ],
        )

    # --- the team -------------------------------------------------------------------------

    def busy_people(self) -> list[dict]:
        return [p for p in self.report["people"] if p["assigned"] or p["hours"]]

    def team(self):
        rows = sorted(
            self.busy_people(), key=lambda p: (-p["pending"], -p["assigned"], p["name"])
        )
        title = _("Team list and task load")
        note = _(
            "Each member's projects, tasks and hours for {0}. A task given to two people counts for both."
        ).format(pr.range_label(self.report))
        idle = [p["name"] for p in self.report["people"] if p not in rows]
        idle_line = _("No tasks or hours in this period: {0}.").format(", ".join(idle))
        if not rows:
            text = idle_line if idle else _("Nobody worked on these projects.")
            self.add(title, note, [remark(LEFT, TOP, WIDTH, 60, "", text, GRAY)])
            return
        departments = any(p["department"] for p in rows)
        cols = [(_("Team member"), 170, "")]
        if departments:
            cols.append((_("Department"), 130, ""))
        cols += [
            (_("Projects"), 60, "r"),
            (_("Tasks"), 56, "r"),
            (_("Completed"), 70, "r"),
            (_("Pending"), 62, "r"),
            (_("Overdue"), 62, "r"),
            (_("On time"), 60, "r"),
            (_("Completion"), 118, ""),
            (_("Est. h"), 66, "r"),
            (_("Actual h"), 68, "r"),
            (_("Logged h"), 70, "r"),
            (_("Overtime h"), 76, "r"),
        ]

        def line(p):
            done = p["completion_pct"]
            return [
                cell(p["name"], bold=True),
                *([p["department"] or dash()] if departments else []),
                number(p["projects"]),
                number(p["assigned"]),
                number(p["completed"]),
                number(p["pending"]),
                alarm(p["overdue"]),
                number(p["on_time"]),
                dash() if done is None else cell(f"{done}%", bar=done),
                rules.hours(p["estimated_hours"]) if p["estimated_hours"] else dash(),
                over(p["task_hours"], p["estimated_hours"]),
                rules.hours(p["hours"]),
                rules.hours(p["overtime"]) if p["overtime"] else "0",
            ]

        add = lambda key: sum(flt(p[key]) for p in rows)  # noqa: E731
        total = [
            _("Total"),
            *([""] if departments else []),
            "",
            number(add("assigned")),
            number(add("completed")),
            number(add("pending")),
            number(add("overdue")),
            number(add("on_time")),
            percent(rules.done_pct(int(add("completed")), int(add("assigned")))),
            rules.hours(add("estimated_hours")),
            rules.hours(add("task_hours")),
            rules.hours(add("hours")),
            rules.hours(add("overtime")),
        ]

        def draw(chunk, first, last):
            body = [line(p) for p in chunk]
            if last:
                body.append({"cells": total, "total": True})
            grid = table(LEFT, TOP, WIDTH, cols, body, row_h=30)
            blocks = [grid]
            if last and idle:
                y = TOP + c.table_height(grid) + 8
                blocks.append(remark(LEFT, y + 7, WIDTH, 56, "", idle_line, GRAY))
            return blocks

        self.add_pages(title, note, rows, 15, draw)

    def team_workload(self):
        with_tasks = sorted(
            (p for p in self.busy_people() if p["assigned"]),
            key=lambda p: (-p["assigned"], p["name"]),
        )
        if not with_tasks:
            return
        shown = with_tasks[:20]
        h = BOTTOM - TOP
        left = panel(
            LEFT,
            TOP,
            619,
            h,
            _("Tasks in the period"),
            [
                (_("Completed"), GREEN),
                (_("Pending, not overdue"), AMBER),
                (_("Overdue"), RED),
            ],
        )
        room = 34 if len(with_tasks) > len(shown) else 14
        bars(
            left,
            [
                {
                    "name": p["name"],
                    "parts": [
                        (p["completed"], GREEN),
                        (p["pending"] - p["overdue"], AMBER),
                        (p["overdue"], RED),
                    ],
                    "text": _("{0} open of {1}").format(p["pending"], p["assigned"]),
                }
                for p in shown
            ],
            140,
            108,
            h=h - 54 - room,
            track=False,
        )
        if len(with_tasks) > len(shown):
            text = _("{0} more people have fewer tasks.").format(
                len(with_tasks) - len(shown)
            )
            c.text(left, 17, h - 30, 585, text, color=GRAY)
        rated = sorted(
            (p for p in with_tasks if p["estimated_hours"]),
            key=lambda p: -p["task_hours"] / p["estimated_hours"],
        )

        def ratio(p) -> int:
            return round(p["task_hours"] * 100 / p["estimated_hours"])

        w = WIDTH - 619 - 18
        right = panel(LEFT + 619 + 18, TOP, w, h, _("Actual hours as % of estimate"))
        if not rated:
            c.empty(right, _("No task has an estimate."))
        bars(
            right,
            [
                {
                    "name": p["name"],
                    "parts": [
                        (min(ratio(p), RATIO_TOP), RED if ratio(p) > 100 else TEAL)
                    ],
                    "text": f"{number(ratio(p))}%",
                }
                for p in rated[:20]
            ],
            130,
            62,
            y=54,
            h=h - 54 - 56,
        )
        without = [p["name"] for p in with_tasks if not p["estimated_hours"]]
        text = _("Red = took longer than estimated.")
        if any(ratio(p) > RATIO_TOP for p in rated):
            text += " " + _("Bars stop at {0}%.").format(RATIO_TOP)
        if without:
            text += " " + _("Without an estimate, so not here: {0}.").format(
                ", ".join(without)
            )
        c.text(right, 17, h - 50, w - 34, text, color=GRAY, h=32, line_h=16)
        self.add(
            _("Team workload"),
            _(
                "Who is carrying the most open work, and how actual time compares with the estimate."
            ),
            [left, right],
        )

    def contribution(self):
        """Who logged how much on which day, 31 days to a slide; days nobody logged time
        in get none."""
        days = self.report["days"]
        sheets = []
        for start in range(0, len(days), HEAT_DAYS):
            span = days[start : start + HEAT_DAYS]
            people = self.logged_in(span)
            if people:
                sheets += [
                    (chunk, span, people) for chunk in pages(people, HEAT_PEOPLE)
                ]
        for i, (chunk, span, people) in enumerate(sheets):
            total = sum(p["hours"] for p in people)
            title = _("Team contribution")
            if len(sheets) > 1:
                title = _("{0} ({1} of {2})").format(title, i + 1, len(sheets))
            pitch = min(29, (BOTTOM - TOP - 78) // len(chunk))
            h = 66 + pitch * len(chunk) + 12
            left = panel(LEFT, TOP, 362, h, _("Hours logged, share of total"))
            bars(
                left,
                [
                    {
                        "name": p["name"],
                        "parts": [(p["hours"], TEAL)],
                        "text": f"{rules.hours(p['hours'])} h · {share(p['hours'], total)}%",
                    }
                    for p in chunk
                ],
                118,
                92,
                top=people[0]["hours"],
                y=66,
                h=pitch * len(chunk),
                pitch=pitch,
            )
            self.add(
                title,
                _("Share of the logged hours, and who logged time on which day."),
                [left, self.heat_grid(chunk, span, pitch, h)],
            )

    def logged_in(self, days: list[dict]) -> list[dict]:
        """Whoever logged time in the days, with their hours in them, the most first."""
        logged = self.report["daily_hours"]
        rows = []
        for p in self.report["people"]:
            mine = logged.get(p["user"], {})
            hours = sum(mine.get(d["date"], 0) for d in days)
            if hours:
                rows.append({"user": p["user"], "name": p["name"], "hours": hours})
        return sorted(rows, key=lambda p: (-p["hours"], p["name"]))

    def heat_grid(
        self, people: list[dict], days: list[dict], pitch: int, h: int
    ) -> dict:
        x, w = LEFT + 362 + 18, WIDTH - 362 - 18
        title = _(
            "Hours logged per day, {0} to {1} (darker = more hours, grey = day off or leave)"
        )
        box = panel(
            x, TOP, w, h, title.format(day(days[0]["date"]), day(days[-1]["date"]))
        )
        logged, away = self.report["daily_hours"], self.report["leave_days"]
        top = max((v for mine in logged.values() for v in mine.values()), default=1)
        start = 146
        step = min((w - start - 14) / len(days), 40)
        for i, d in enumerate(days):
            at = start + step * i
            when = getdate(d["date"])
            c.text(
                box, at, 34, step, formatdate(when, "EEEEE"), "center", 10, GRAY, h=13
            )
            c.text(box, at, 47, step, when.day, "center", 10, GRAY, h=13)
        for j, p in enumerate(people):
            y = 66 + pitch * j
            c.text(box, 17, y + pitch / 2 - 8, start - 26, p["name"])
            for i, d in enumerate(days):
                at = start + step * i
                value = logged.get(p["user"], {}).get(d["date"])
                off = d["off"] or d["date"] in away.get(p["user"], ())
                fill, ink = (
                    c.shade(value, top)
                    if value
                    else ("#dbe2ea" if off else "#f1f5f9", INK)
                )
                c.rect(box, at + 1, y + 1, step - 2, pitch - 2, fill, 2)
                if value:
                    text = (
                        number(round(value))
                        if value >= 10
                        else rules.hours(value).removesuffix(".0")
                    )
                    c.text(
                        box, at, y + pitch / 2 - 7, step, text, "center", 9.5, ink, h=14
                    )
        return box

    # --- one person ------------------------------------------------------------------------

    def one_person(self, p: dict):
        rows = self.report.get("member_projects") or []
        estimated = p["estimated_hours"]
        cards = [
            (_("Projects"), number(p["projects"]), _("worked on in this period"), BLUE),
            (
                _("Tasks"),
                number(p["assigned"]),
                _("{0} completed").format(p["completed"]),
                TEAL,
            ),
            (
                _("Pending"),
                number(p["pending"]),
                _("{0} overdue").format(p["overdue"]),
                RED if p["overdue"] else AMBER,
            ),
            (
                _("Hours logged"),
                rules.hours(p["hours"]),
                _("{0} estimated on their tasks").format(rules.hours(estimated))
                if estimated
                else _("no estimate on their tasks"),
                TEAL,
            ),
            (
                _("Completion"),
                percent(p["completion_pct"]),
                _("of assigned tasks"),
                GREEN,
            ),
        ]
        y = TOP + 88 + GAP
        cols = [
            (_("Project"), 250, ""),
            (_("From"), 86, ""),
            (_("To"), 86, ""),
            (_("Tasks"), 62, "r"),
            (_("Completed"), 76, "r"),
            (_("Pending"), 66, "r"),
            (_("Overdue"), 66, "r"),
            (_("Est. h"), 72, "r"),
            (_("Logged h"), 76, "r"),
            (_("Completion"), 124, ""),
        ]
        line = lambda r, name: [  # noqa: E731
            name,
            day(r.get("start")),
            day(r.get("end")),
            number(r["tasks"]),
            number(r["completed"]),
            number(r["pending"]),
            alarm(r["overdue"]),
            rules.hours(r["estimated_hours"]) if r["estimated_hours"] else dash(),
            over(r["hours"], r["estimated_hours"]),
            dash()
            if r["completion_pct"] is None
            else cell(f"{r['completion_pct']}%", bar=r["completion_pct"]),
        ]
        shown = rows[:5] if len(rows) > 6 else rows
        rest = rows[len(shown) :]
        keys = ("tasks", "completed", "pending", "overdue", "estimated_hours", "hours")

        def summed(group):
            out = {k: sum(r[k] for r in group) for k in keys}
            return {
                **out,
                "completion_pct": rules.done_pct(out["completed"], out["tasks"]),
            }

        body = [line(r, named(r["project_name"], _("No project"))) for r in shown]
        if rest:
            name = cell(_("{0} other projects").format(len(rest)), GRAY)
            body.append(line(summed(rest), name))
        everything = line(summed(rows), _("Total"))
        everything[1] = everything[2] = ""
        everything[-1] = percent(summed(rows)["completion_pct"])
        body.append({"cells": everything, "total": True})
        grid = table(LEFT, y, WIDTH, cols, body, row_h=26)
        blocks = [*tiles(TOP, cards), grid]
        y += c.table_height(grid) + GAP
        with_tasks = [r for r in shown if r["tasks"]]
        h = min(BOTTOM - y, 68 + 30 * len(shown))
        if rows and h > 100:
            (lx, lw), (rx, rw) = columns(2, gap=18)
            left = panel(
                lx,
                y,
                lw,
                h,
                _("Tasks by project"),
                [
                    (_("Completed"), GREEN),
                    (_("Pending, not overdue"), AMBER),
                    (_("Overdue"), RED),
                ],
            )
            bars(
                left,
                [
                    {
                        "name": r["project_name"] or _("No project"),
                        "parts": [
                            (r["completed"], GREEN),
                            (r["pending"] - r["overdue"], AMBER),
                            (r["overdue"], RED),
                        ],
                        "text": number(r["tasks"]),
                    }
                    for r in with_tasks
                ],
                180,
                36,
                track=False,
            )
            right = panel(rx, y, rw, h, _("Logged against estimated hours"))
            bars(
                right,
                [
                    self.against(r["project_name"] or _("No project"), r)
                    for r in shown
                    if r["hours"] or r["estimated_hours"]
                ],
                180,
                110,
                y=54,
            )
            blocks += [left, right]
        self.add(
            p["name"],
            _("One person's projects, tasks and hours in this period."),
            blocks,
        )

    # --- insights ----------------------------------------------------------------------------

    def insights(self):
        s, pay = self.sum, self.report["payments"]
        ending = sorted(
            (r for r in self.rows if rules.due_within(r, 0, rules.DUE_LATER)),
            key=lambda r: (r["days_left"], r["project_name"]),
        )
        finished = sum(
            r["state"] == "delayed" and r["completion_pct"] == 100 for r in self.rows
        )
        past = s["over_estimate_pct"]
        blocks = tiles(
            TOP,
            [
                (
                    _("Delayed projects"),
                    s["delayed"],
                    _("{0} already have every task done").format(finished),
                    RED,
                ),
                (
                    _("Ending in 30 days"),
                    len(ending),
                    _("open, see the list below"),
                    AMBER,
                ),
                (
                    _("Over the estimate")
                    if past is None or past >= 0
                    else _("Under the estimate"),
                    percent(None if past is None else abs(past)),
                    _("on projects with an estimate"),
                    RED if (past or 0) > 0 else GREEN,
                ),
                (_("No project lead"), s["no_lead"], _("nobody accountable"), AMBER),
                (
                    _("Payment data"),
                    _("{0} of {1}").format(pay["linked"], s["total"]),
                    _("projects have an amount linked"),
                    GRAY,
                ),
            ],
        )
        y = TOP + 88 + GAP
        h = BOTTOM - y
        boxes = columns(3, gap=18)
        late = sorted(
            (g for g in self.report["by_lead"] if g["delayed"]),
            key=lambda g: (-g["delayed"], g["name"] is None, g["name"] or ""),
        )[:TOP_BARS]
        first = panel(
            boxes[0][0], y, boxes[0][1], h, _("Delayed projects by lead"), color=RED
        )
        if not late:
            c.empty(first, _("No project is delayed."))
        bars(
            first,
            [
                {
                    "name": g["name"] or _("Not set"),
                    "parts": [(g["delayed"], RED)],
                    "text": number(g["delayed"]),
                }
                for g in late
            ],
            124,
            28,
            pitch=34,
        )
        over_hours = sorted(
            (r for r in self.rows if r["over_estimate_pct"] is not None),
            key=lambda r: r["estimated_hours"] - r["actual_hours"],
        )[:TOP_BARS]
        second = panel(
            boxes[1][0],
            y,
            boxes[1][1],
            h,
            _("Most hours over the estimate"),
            color=AMBER,
        )
        if not over_hours:
            c.empty(second, _("No project is over its estimate."))
        bars(
            second,
            [
                {
                    "name": r["project_name"],
                    "parts": [(r["actual_hours"] - r["estimated_hours"], RED)],
                    "text": f"+{rules.hours(r['actual_hours'] - r['estimated_hours'])} h",
                }
                for r in over_hours
            ],
            158,
            64,
            pitch=34,
        )
        x, w = boxes[2]
        third = panel(x, y, w, h, _("Ending in the next 30 days"), color=BLUE)
        blocks += [first, second, third]
        if ending:
            shown = ending[:12]
            blocks.append(
                table(
                    x + 16,
                    y + 38,
                    w - 32,
                    [
                        (_("Project"), 210, ""),
                        (_("Days"), 46, "r"),
                        (_("Done"), 54, "r"),
                    ],
                    [
                        [
                            cell(r["project_name"], bold=True),
                            number(r["days_left"]),
                            cell(
                                percent(r["completion_pct"]),
                                GRAY
                                if r["completion_pct"] is None
                                else GREEN
                                if r["completion_pct"] >= rules.AT_RISK_BELOW_PCT
                                else RED,
                                bold=True,
                            ),
                        ]
                        for r in shown
                    ],
                    row_h=28,
                    head_h=26,
                )
            )
            if len(ending) > len(shown):
                c.text(
                    third,
                    17,
                    h - 28,
                    w - 34,
                    _("and {0} more").format(len(ending) - len(shown)),
                    color=GRAY,
                )
        else:
            c.empty(third, _("No open project ends in the next 30 days."))
        self.add(
            _("Management insights"),
            self.dated(_("The portfolio in the order a project head would ask.")),
            blocks,
        )

    def decisions(self):
        tones = {"danger": RED, "warning": AMBER, "neutral": GRAY}
        cols = [
            (_("Point"), 260, ""),
            (_("What the data shows"), 640, ""),
            (_("Decision"), 276, ""),
        ]
        title = _("Management insights: decisions needed")
        note = self.dated(
            _("What the numbers say, and the decision each one asks for.")
        )
        rows = []
        for d in self.report["decisions"]:
            text = d["text"]
            if len(d["names"]) > 1:
                text += " " + name_list(d["names"], 8)
            # about this many characters fit a line of each column
            lines = max(
                math.ceil(len(text) / 98),
                math.ceil(len(d["title"]) / 34),
                math.ceil(len(d["decision"]) / 38),
            )
            rows.append(
                {
                    "cells": [
                        cell(d["title"], tones[d["tone"]], bold=True, lines=True),
                        cell(text, lines=True),
                        cell(d["decision"], bold=True, lines=True),
                    ],
                    "h": 20 + 16 * lines,
                }
            )
        if not rows:
            text = _("Nothing in this report asks for a decision.")
            self.add(title, note, [remark(LEFT, TOP, WIDTH, 40, "", text, GREEN)])
            return
        # as few slides as they need, each filled about the same
        fits = BOTTOM - TOP - 27
        height = sum(row["h"] for row in rows)
        share_of = min(fits, height / math.ceil(height / fits) + 40)
        chunks, room = [[]], 0
        for row in rows:
            if room + row["h"] > share_of:
                chunks.append([])
                room = 0
            chunks[-1].append(row)
            room += row["h"]
        for i, chunk in enumerate(chunks):
            numbered = (
                _("{0} ({1} of {2})").format(title, i + 1, len(chunks))
                if len(chunks) > 1
                else title
            )
            self.add(numbered, note, [table(LEFT, TOP, WIDTH, cols, chunk)])


def pages(rows: list, size: int) -> list[list]:
    """`rows` split over as few slides of `size` as they need, evenly, so the last one
    isn't left with a row or two."""
    count = max(1, math.ceil(len(rows) / size))
    each, extra = divmod(len(rows), count)
    out, at = [], 0
    for i in range(count):
        end = at + each + (i < extra)
        out.append(rows[at:end])
        at = end
    return out


def name_list(names: list[str], most: int) -> str:
    """The first names in words: "A, B and 3 more."."""
    if len(names) <= most:
        return ", ".join(names) + "."
    return _("{0} and {1} more.").format(", ".join(names[:most]), len(names) - most)


def totals(groups) -> dict[str, float]:
    """The groups' contract values added up per currency."""
    out: dict[str, float] = {}
    for g in groups:
        for value in g["value"]:
            out[value["currency"]] = out.get(value["currency"], 0) + value["amount"]
    return out
