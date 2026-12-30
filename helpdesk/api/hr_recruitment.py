"""The recruitment report (docs/hr-recruitment-report.md): what HR did in recruitment in one
month (or a custom date range) against the period before (vacancies open, applicants received, interviews scheduled,
offers made, people who joined), by vacancy, by the HR person who recorded it and by source,
with every record listed, as a PDF and an Excel workbook.

All of it is HRMS on the active division's ERP site, read through TBO Smart's get_hr_rows as
the signed-in person (hr_dashboard.HrSite), so the ERP site's permissions decide what they
see. Applicants' emails and phone numbers are left out."""

from collections import Counter, defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_time

from helpdesk import report_slides as slides
from helpdesk.api.dm_report import (
    offered_months,
    pct,
    period_label,
    previous_period,
    report_period,
)
from helpdesk.api.hr_dashboard import ERP_ERRORS, HrSite, erp_error, hhmm
from helpdesk.api.hr_report import pct_text, people_names, require_access
from helpdesk.api.project_report import workbook
from helpdesk.divisions import crm_client
from helpdesk.recruitment_emails import time_text

# the report's sections, as on the page; a download can hold just some of them
SECTIONS = (
    "summary",
    "vacancies",
    "recruiters",
    "applicants",
    "interviews",
    "offers",
    "joined",
)
OPENING_FIELDS = [
    "name",
    "job_title",
    "designation",
    "department",
    "status",
    "planned_vacancies",
    "posted_on",
    "closes_on",
    "closed_on",
    "creation",
    "modified",
]
APPLICANT_FIELDS = [
    "name",
    "applicant_name",
    "job_title",
    "designation",
    "status",
    "source",
    "creation",
    "owner",
]
INTERVIEW_FIELDS = [
    "name",
    "job_applicant",
    "job_opening",
    "interview_round",
    "scheduled_on",
    "from_time",
    "to_time",
    "status",
    "owner",
]
OFFER_FIELDS = [
    "name",
    "job_applicant",
    "applicant_name",
    "designation",
    "status",
    "offer_date",
    "owner",
]
JOINED_FIELDS = [
    "name",
    "employee_name",
    "designation",
    "department",
    "date_of_joining",
    "job_applicant",
]
# an interview whose result isn't in yet
INTERVIEW_WAITING = ("Pending", "Under Review", "Scheduled")
# the summary's figures, in the order the files list them
FIGURES = (
    "openings",
    "new_openings",
    "closed_openings",
    "vacancies",
    "applicants",
    "interviews",
    "interviewed",
    "cleared",
    "interview_rejected",
    "interview_waiting",
    "offers",
    "accepted",
    "offer_declined",
    "offer_waiting",
    "acceptance_pct",
    "joined",
)


@frappe.whitelist()
def get_report(
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict:
    """The month's report (`month` is "2026-12"; this month when not given), or the
    days from `from_date` to `to_date` when both are given; {"error": why} when the ERP
    site can't be read, {"missing": why} without HRMS."""
    require_access("hr-recruitment-report")
    period = report_period(month, from_date, to_date)
    try:
        return build(period)
    except ERP_ERRORS as e:
        return {"error": erp_error(e)}


@frappe.whitelist()
def export_pdf(
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    sections: str | None = None,
):
    """The same report as a PDF, for the same period, so it matches the page.
    `sections` ("summary,offers") keeps to those."""
    require_access("hr-recruitment-report")
    picked = slides.read_sections(sections, SECTIONS)
    report = readable(month, from_date, to_date)
    slides.send_deck(
        recruitment_deck(report, picked),
        _("Recruitment report"),
        download_name(report),
    )


@frappe.whitelist()
def export_excel(
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    sections: str | None = None,
):
    """The report as an Excel workbook: the sheets of its `sections`
    ("summary,offers"), or of all."""
    require_access("hr-recruitment-report")
    picked = slides.read_sections(sections, SECTIONS)
    report = readable(month, from_date, to_date)
    frappe.response.filename = f"{download_name(report)}.xlsx"
    frappe.response.filecontent = workbook(excel_sheets(report, picked))
    frappe.response.type = "binary"


def download_name(report: dict) -> str:
    period = (
        f"{report['first']}-to-{report['last']}"
        if report["custom"]
        else report["month"]
    )
    return f"recruitment-report-{period}"


def readable(month, from_date, to_date) -> dict:
    """The period's report for a download, which can only say why it failed."""
    period = report_period(month, from_date, to_date)
    try:
        report = build(period)
    except ERP_ERRORS as e:
        frappe.throw(erp_error(e))
    if report.get("missing"):
        frappe.throw(report["missing"])
    return report


def build(period: tuple) -> dict:
    """The report for `period` (report_period's first day, last day and custom)."""
    first, last, custom = period
    previous_first, previous_last = previous_period(first, last, custom)
    rows = read_rows(HrSite(), previous_first, last)
    if rows is None:
        return {
            "missing": _(
                "HRMS isn't installed on the ERP site, so it has no recruitment."
            )
        }
    current = RecruitmentMonth(rows, first, last)
    previous = RecruitmentMonth(rows, previous_first, previous_last)
    names = people_names(current.recorders())
    return {
        "month": first.strftime("%Y-%m"),
        "custom": custom,
        "first": str(first),
        "last": str(last),
        "label": period_label(first, last, custom),
        "previous_label": period_label(previous_first, previous_last, custom),
        "months": offered_months(),
        "erp_url": crm_client().base,
        "summary": current.summary(),
        "previous": previous.summary(),
        "by_opening": current.by_opening(),
        "by_recruiter": current.by_recruiter(names),
        "by_source": current.by_source(),
        "applicants": current.applicant_rows(names),
        "interviews": current.interview_rows(names),
        "offers": current.offer_rows(names),
        "joined": current.joined_rows(),
    }


def read_rows(site: HrSite, start, end) -> dict | None:
    """Every Job Opening, and the applicants, interviews, offers and joiners dated from
    `start` to `end`, with each applicant they name; None without HRMS. The ERP site leaves
    out a filter on a field it hasn't, so RecruitmentMonth checks the dates again."""
    openings = site.rows("Job Opening", OPENING_FIELDS)
    if openings is None:
        return None
    start, end = str(start), str(end)

    def dated(field):
        return [[field, ">=", start], [field, "<=", end]]

    applicants = (
        site.rows(
            "Job Applicant",
            APPLICANT_FIELDS,
            [["creation", ">=", start], ["creation", "<", str(add_days(end, 1))]],
        )
        or []
    )
    interviews = site.rows("Interview", INTERVIEW_FIELDS, dated("scheduled_on")) or []
    offers = site.rows("Job Offer", OFFER_FIELDS, dated("offer_date")) or []
    joined = site.rows("Employee", JOINED_FIELDS, dated("date_of_joining")) or []
    known = {a["name"]: a for a in applicants}
    named = {
        row["job_applicant"]
        for row in (*interviews, *offers, *joined)
        if row.get("job_applicant")
    } - set(known)
    if named:
        for a in (
            site.rows(
                "Job Applicant", APPLICANT_FIELDS, [["name", "in", sorted(named)]]
            )
            or []
        ):
            known.setdefault(a["name"], a)
    return {
        "openings": openings,
        "applicants": applicants,
        "interviews": interviews,
        "offers": offers,
        "joined": joined,
        "known": known,
    }


def day(value) -> str | None:
    """A Date or Datetime as "YYYY-MM-DD"."""
    return str(value)[:10] if value else None


class RecruitmentMonth:
    """One month of `read_rows`: the vacancies open in it and what was dated in it."""

    def __init__(self, rows: dict, first, last):
        self.first, self.last = str(first), str(last)
        self.known = rows["known"]
        self.all_openings = {o["name"]: o for o in rows["openings"]}
        self.openings = [o for o in rows["openings"] if self.was_open(o)]
        self.applicants = self.dated(rows["applicants"], "creation")
        self.interviews = self.dated(rows["interviews"], "scheduled_on")
        self.offers = self.dated(rows["offers"], "offer_date")
        self.joined = self.dated(rows["joined"], "date_of_joining")

    def inside(self, value) -> bool:
        return bool(value) and self.first <= day(value) <= self.last

    def dated(self, rows: list[dict], field: str) -> list[dict]:
        return sorted(
            (r for r in rows if self.inside(r.get(field))),
            key=lambda r: day(r[field]),
            reverse=True,
        )

    def posted(self, opening: dict) -> str | None:
        return day(opening.get("posted_on") or opening.get("creation"))

    def closed(self, opening: dict) -> str | None:
        """When a closed vacancy closed: HRMS's closed_on, else its closing date, else
        when it was last changed."""
        return day(
            opening.get("closed_on")
            or opening.get("closes_on")
            or opening.get("modified")
        )

    def was_open(self, opening: dict) -> bool:
        posted = self.posted(opening)
        if posted and posted > self.last:
            return False
        if opening.get("status") == "Closed":
            closed = self.closed(opening)
            return bool(closed) and closed >= self.first
        return True

    def closed_here(self, opening: dict) -> bool:
        return opening.get("status") == "Closed" and self.inside(self.closed(opening))

    def opening_of(self, applicant: str | None) -> str | None:
        return (self.known.get(applicant) or {}).get("job_title")

    def interview_opening(self, interview: dict) -> str | None:
        return interview.get("job_opening") or self.opening_of(
            interview.get("job_applicant")
        )

    def opening_title(self, opening: str | None) -> str | None:
        row = self.all_openings.get(opening) or {}
        return row.get("job_title") or row.get("designation") or opening

    def applicant_name(self, applicant: str | None) -> str | None:
        return (self.known.get(applicant) or {}).get("applicant_name") or applicant

    def summary(self) -> dict:
        interviews = Counter(i.get("status") for i in self.interviews)
        offers = Counter(o.get("status") for o in self.offers)
        return {
            "openings": len(self.openings),
            "new_openings": sum(
                1 for o in self.openings if self.inside(self.posted(o))
            ),
            "closed_openings": sum(1 for o in self.openings if self.closed_here(o)),
            "vacancies": sum(cint(o.get("planned_vacancies")) for o in self.openings),
            "applicants": len(self.applicants),
            "interviews": len(self.interviews),
            "interviewed": len(
                {i["job_applicant"] for i in self.interviews if i.get("job_applicant")}
            ),
            "cleared": interviews["Cleared"],
            "interview_rejected": interviews["Rejected"],
            "interview_waiting": sum(interviews[s] for s in INTERVIEW_WAITING)
            + interviews[None],
            "offers": len(self.offers),
            "accepted": offers["Accepted"],
            "offer_declined": offers["Rejected"],
            "offer_waiting": offers["Awaiting Response"],
            "acceptance_pct": pct(offers["Accepted"], len(self.offers)),
            "joined": len(self.joined),
        }

    def by_opening(self) -> list[dict]:
        """Each vacancy open in the month, and any other one the month's records name."""
        counts = defaultdict(Counter)
        for a in self.applicants:
            counts[a.get("job_title")]["applicants"] += 1
        for i in self.interviews:
            counts[self.interview_opening(i)]["interviews"] += 1
        for o in self.offers:
            opening = self.opening_of(o.get("job_applicant"))
            counts[opening]["offers"] += 1
            counts[opening]["accepted"] += o.get("status") == "Accepted"
        for e in self.joined:
            counts[self.opening_of(e.get("job_applicant"))]["joined"] += 1
        names = [o["name"] for o in self.openings] + [
            n for n in counts if n not in {o["name"] for o in self.openings}
        ]
        rows = []
        for name in names:
            row = self.all_openings.get(name) or {}
            rows.append(
                {
                    "opening": name,
                    "title": self.opening_title(name) if name else None,
                    "department": row.get("department"),
                    "status": row.get("status"),
                    "vacancies": cint(row.get("planned_vacancies")) or None,
                    "posted_on": self.posted(row) if row else None,
                    **{
                        k: counts[name][k]
                        for k in (
                            "applicants",
                            "interviews",
                            "offers",
                            "accepted",
                            "joined",
                        )
                    },
                }
            )
        return sorted(
            rows,
            key=lambda r: (r["opening"] is None, -r["applicants"], r["title"] or ""),
        )

    def recorders(self) -> set[str]:
        return {
            r["owner"]
            for r in (*self.applicants, *self.interviews, *self.offers)
            if r.get("owner")
        }

    def by_recruiter(self, names: dict[str, str]) -> list[dict]:
        """Who in HR recorded the month's applicants, interviews and offers on the ERP
        site."""
        counts = defaultdict(Counter)
        for kind, rows in (
            ("applicants", self.applicants),
            ("interviews", self.interviews),
            ("offers", self.offers),
        ):
            for r in rows:
                counts[r.get("owner")][kind] += 1
        for o in self.offers:
            counts[o.get("owner")]["accepted"] += o.get("status") == "Accepted"
        return sorted(
            (
                {
                    "user": user,
                    "name": names.get(user) or user,
                    **{
                        k: c[k]
                        for k in ("applicants", "interviews", "offers", "accepted")
                    },
                }
                for user, c in counts.items()
            ),
            key=lambda r: (
                r["user"] is None,
                -(r["applicants"] + r["interviews"] + r["offers"]),
                r["name"] or "",
            ),
        )

    def by_source(self) -> list[dict]:
        counts = Counter(a.get("source") or None for a in self.applicants)
        return [
            {"source": source, "applicants": n}
            for source, n in sorted(
                counts.items(), key=lambda kv: (-kv[1], kv[0] or "￿")
            )
        ]

    def applicant_rows(self, names: dict[str, str]) -> list[dict]:
        return [
            {
                "name": a["name"],
                "applicant_name": a.get("applicant_name") or a["name"],
                "opening": self.opening_title(a.get("job_title")),
                "designation": a.get("designation"),
                "source": a.get("source"),
                "status": a.get("status") or "Open",
                "date": day(a["creation"]),
                "by": names.get(a.get("owner")) or a.get("owner"),
            }
            for a in self.applicants
        ]

    def interview_rows(self, names: dict[str, str]) -> list[dict]:
        return [
            {
                "name": i["name"],
                "job_applicant": i.get("job_applicant"),
                "applicant_name": self.applicant_name(i.get("job_applicant")),
                "opening": self.opening_title(self.interview_opening(i)),
                "round": i.get("interview_round"),
                "date": day(i["scheduled_on"]),
                "time": " – ".join(
                    time_text(get_time(t))
                    for t in (hhmm(i.get("from_time")), hhmm(i.get("to_time")))
                    if t
                )
                or None,
                "status": i.get("status") or "Pending",
                "by": names.get(i.get("owner")) or i.get("owner"),
            }
            for i in self.interviews
        ]

    def offer_rows(self, names: dict[str, str]) -> list[dict]:
        return [
            {
                "name": o["name"],
                "job_applicant": o.get("job_applicant"),
                "applicant_name": o.get("applicant_name")
                or self.applicant_name(o.get("job_applicant")),
                "opening": self.opening_title(self.opening_of(o.get("job_applicant"))),
                "designation": o.get("designation"),
                "date": day(o["offer_date"]),
                "status": o.get("status"),
                "by": names.get(o.get("owner")) or o.get("owner"),
            }
            for o in self.offers
        ]

    def joined_rows(self) -> list[dict]:
        return [
            {
                "name": e["name"],
                "employee_name": e.get("employee_name") or e["name"],
                "designation": e.get("designation"),
                "department": e.get("department"),
                "opening": self.opening_title(self.opening_of(e.get("job_applicant"))),
                "date": day(e["date_of_joining"]),
            }
            for e in self.joined
        ]


# --------------------------------------------------------------------- the files --


def figure_labels() -> dict[str, str]:
    return {
        "openings": _("Vacancies open"),
        "new_openings": _("New vacancies"),
        "closed_openings": _("Vacancies closed"),
        "vacancies": _("Posts to fill"),
        "applicants": _("Applicants"),
        "interviews": _("Interviews scheduled"),
        "interviewed": _("Applicants interviewed"),
        "cleared": _("Interviews cleared"),
        "interview_rejected": _("Interviews rejected"),
        "interview_waiting": _("Interviews awaiting result"),
        "offers": _("Offers made"),
        "accepted": _("Offers accepted"),
        "offer_declined": _("Offers declined"),
        "offer_waiting": _("Offers awaiting response"),
        "acceptance_pct": _("Offer acceptance"),
        "joined": _("Joined"),
    }


def figure_text(key: str, value):
    return pct_text(value) if key == "acceptance_pct" else value


def column_sets() -> dict[str, list[tuple[str, str]]]:
    """Each list's (key, label) columns, shared by the PDF and the workbook."""
    return {
        "by_opening": [
            ("title", _("Vacancy")),
            ("department", _("Department")),
            ("status", _("Status")),
            ("vacancies", _("Posts")),
            ("applicants", _("Applicants")),
            ("interviews", _("Interviews")),
            ("offers", _("Offers")),
            ("accepted", _("Accepted")),
            ("joined", _("Joined")),
        ],
        "by_recruiter": [
            ("name", _("Recorded by")),
            ("applicants", _("Applicants")),
            ("interviews", _("Interviews")),
            ("offers", _("Offers")),
            ("accepted", _("Accepted")),
        ],
        "applicants": [
            ("applicant_name", _("Applicant")),
            ("opening", _("Vacancy")),
            ("source", _("Source")),
            ("status", _("Status")),
            ("date", _("Applied on")),
            ("by", _("Recorded by")),
        ],
        "interviews": [
            ("applicant_name", _("Applicant")),
            ("opening", _("Vacancy")),
            ("round", _("Round")),
            ("date", _("Date")),
            ("time", _("Time")),
            ("status", _("Status")),
            ("by", _("Scheduled by")),
        ],
        "offers": [
            ("applicant_name", _("Applicant")),
            ("designation", _("Designation")),
            ("opening", _("Vacancy")),
            ("date", _("Offer date")),
            ("status", _("Status")),
            ("by", _("Made by")),
        ],
        "joined": [
            ("employee_name", _("Employee")),
            ("designation", _("Designation")),
            ("department", _("Department")),
            ("opening", _("Vacancy")),
            ("date", _("Joined on")),
        ],
    }


def blank_named(rows: list[dict], key: str, word: str) -> list[dict]:
    """`rows` with an empty `key` worded, for the files."""
    return [{**r, key: r[key] or word} for r in rows]


def excel_sheets(report: dict, sections: set[str]) -> list[tuple[str, list[list]]]:
    """(sheet name, rows) of the `sections`; By source comes with the summary, as its
    chart does on the page."""
    labels = figure_labels()
    month, last = report["label"], report["previous_label"]
    summary = (
        _("Summary"),
        [
            [_("Recruitment report"), month],
            [],
            [_("Figure"), month, last],
            *(
                [
                    labels[k],
                    figure_text(k, report["summary"][k]),
                    figure_text(k, report["previous"][k]),
                ]
                for k in FIGURES
            ),
        ],
    )
    columns = column_sets()

    def sheet(key, title, rows):
        cols = columns[key]
        return (
            title,
            [
                [label for _key, label in cols],
                *([cell(r.get(k)) for k, _label in cols] for r in rows),
            ],
        )

    sheets = [
        ("summary", summary),
        (
            "vacancies",
            sheet(
                "by_opening",
                _("By vacancy"),
                blank_named(report["by_opening"], "title", _("No vacancy")),
            ),
        ),
        (
            "recruiters",
            sheet(
                "by_recruiter",
                _("By recruiter"),
                blank_named(report["by_recruiter"], "name", _("Unknown")),
            ),
        ),
        (
            "summary",
            (
                _("By source"),
                [
                    [_("Source"), _("Applicants")],
                    *(
                        [s["source"] or _("Not given"), s["applicants"]]
                        for s in report["by_source"]
                    ),
                ],
            ),
        ),
        ("applicants", sheet("applicants", _("Applicants"), report["applicants"])),
        ("interviews", sheet("interviews", _("Interviews"), report["interviews"])),
        ("offers", sheet("offers", _("Offers"), report["offers"])),
        ("joined", sheet("joined", _("Joined"), report["joined"])),
    ]
    return [named for section, named in sheets if section in sections]


def cell(value):
    """Unknown stays blank, never 0."""
    return "" if value is None else value


def recruitment_deck(report: dict, sections: set[str] | None = None) -> "slides.Deck":
    """The month as slides (helpdesk/report_slides.py), every word written here; only
    the `sections` when given."""
    s, before = report["summary"], report["previous"]
    labels = figure_labels()
    month, last = report["label"], report["previous_label"]
    deck = slides.Deck(f"{_('Recruitment report')} · {month}", month, sections=sections)
    deck.cover(
        _("Recruitment report"),
        month,
        _(
            "Vacancies, applicants, interviews, offers and joiners, compared with {0}."
        ).format(last),
        [(labels[k], s[k]) for k in ("applicants", "interviews", "offers", "joined")]
        if deck.has("summary")
        else [],
    )
    deck.part("summary")

    def tile(key):
        return {
            "label": labels[key],
            "value": figure_text(key, s[key]),
            "sub": (
                _("{0} in the previous period")
                if report["custom"]
                else _("{0} last month")
            ).format(figure_text(key, before[key]))
            if before[key] is not None
            else "",
        }

    deck.tiles(
        _("At a glance"),
        _("{0}, with {1} under each figure.").format(month, last),
        [
            tile(k)
            for k in (
                "openings",
                "vacancies",
                "applicants",
                "interviews",
                "cleared",
                "offers",
                "acceptance_pct",
                "joined",
            )
        ],
    )
    deck.charts(
        _("From applicant to joiner"),
        _("The recruitment at each stage, and where applicants came from."),
        {
            "title": _("Stages"),
            "kind": "bars",
            "empty": _("No recruitment in this period."),
            "data": slides.bar_chart(
                [
                    (labels[k], s[k], str(s[k]))
                    for k in (
                        "applicants",
                        "interviewed",
                        "offers",
                        "accepted",
                        "joined",
                    )
                ]
            )
            if s["applicants"] or s["interviews"] or s["offers"] or s["joined"]
            else [],
        },
        {
            "title": _("Applicants by source"),
            "kind": "donut",
            "center": _("applicants"),
            "empty": _("No applicants in this period."),
            "data": slides.ring(
                [
                    (r["source"] or _("Not given"), r["applicants"], slides.color(i))
                    for i, r in enumerate(report["by_source"])
                ]
            ),
        },
    )
    columns = column_sets()

    def table(section, key, title, note, rows, empty, numbers=()):
        deck.part(section).table(
            title,
            note,
            [
                {"key": k, "label": label, "num": k in numbers}
                for k, label in columns[key]
            ],
            [
                {k: "—" if r.get(k) is None else r[k] for k, _l in columns[key]}
                for r in rows
            ],
            empty,
        )

    counts = ("vacancies", "applicants", "interviews", "offers", "accepted", "joined")
    table(
        "vacancies",
        "by_opening",
        _("By vacancy"),
        _("Each vacancy open in this period and what came of it."),
        blank_named(report["by_opening"], "title", _("No vacancy")),
        _("No vacancy was open in this period."),
        counts,
    )
    table(
        "recruiters",
        "by_recruiter",
        _("By recruiter"),
        _("Who in HR recorded the period's applicants, interviews and offers."),
        blank_named(report["by_recruiter"], "name", _("Unknown")),
        _("Nothing was recorded in this period."),
        counts,
    )
    table(
        "applicants",
        "applicants",
        _("Applicants"),
        None,
        report["applicants"],
        _("No applicants in this period."),
    )
    table(
        "interviews",
        "interviews",
        _("Interviews"),
        None,
        report["interviews"],
        _("No interviews in this period."),
    )
    table(
        "offers",
        "offers",
        _("Offers"),
        None,
        report["offers"],
        _("No offers in this period."),
    )
    table(
        "joined",
        "joined",
        _("Joined"),
        None,
        report["joined"],
        _("Nobody joined in this period."),
    )
    return deck
