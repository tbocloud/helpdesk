"""A lead's discovery checklists (docs/lead-checklists.md): filled in over the lead's
meetings, kept in the hub (HD Lead Checklist), downloaded as a PDF (blank, in full or for one
meeting), and listed on Leads → Checklists.

A person may open a lead's checklists when they may open the lead: every call reads the lead
through `leads.get_lead`, which asks the ERP site (or the hub's copy) as them."""

import re

import frappe
from frappe import _
from frappe.query_builder.functions import Count, IfNull
from frappe.utils import cint, format_datetime, get_fullname

from helpdesk.api import leads as leads_api
from helpdesk.divisions import leads_site
from helpdesk.integrations.crm.leads import require_leads
from helpdesk.lead_checklists import (
    CHECKLISTS,
    checklists_for,
    meeting_label,
    translated,
)
from helpdesk.utils import report_brand, send_report_pdf

DOCTYPE = "HD Lead Checklist"
# they see every lead's checklists on the list; others the ones they filled in or changed
MANAGER_ROLES = {"System Manager", "Agent Manager"}
MAX_PAGE = 100
SAVED_FIELDS = ["checklist", "answers", "meetings", "ticked", "total", "modified"]
PDF_DATE = "d MMMM yyyy, h:mm a"


@frappe.whitelist()
def get_lead_checklists(lead: str) -> dict:
    """The lead, and each checklist for its type with what was saved on it. A checklist
    saved before the lead's type changed comes too."""
    found = read_lead(lead)
    saved = {
        row.checklist: row
        for row in frappe.get_all(
            DOCTYPE, filters=site_filters(lead), fields=SAVED_FIELDS
        )
    }
    names = [
        name
        for name in CHECKLISTS
        if name in checklists_for(found["lead_type"]) or name in saved
    ]
    return {
        **found,
        "checklists": [
            {**translated(name), **saved_summary(saved.get(name))} for name in names
        ],
    }


@frappe.whitelist()
def get_lead_checklist_status(lead: str) -> dict:
    """Whether the lead's checklists are all saved and every box ticked, and how many
    meetings they have been filled in over: the lead page opens the checklist for a later
    meeting only while something is left. Read from the hub alone (no ERP call)."""
    require_leads()
    rows = frappe.get_all(
        DOCTYPE,
        filters=site_filters(lead),
        fields=["checklist", "lead_type", "ticked", "total", "meetings"],
    )
    return {
        "complete": is_complete(rows),
        "meetings": max([len(parse(row.meetings, [])) for row in rows] or [0]),
    }


@frappe.whitelist(methods=["POST"])
def save_lead_checklist(
    lead: str,
    checklist: str,
    answers: dict | str,
    meeting_no: int | str = 1,
    notes: str | None = None,
    meeting: str | None = None,
) -> dict:
    """Keep the lead's `checklist` answers (all of them: what is left out is cleared) as
    filled in at its meeting `meeting_no` (1 for the first), with that meeting's `notes`."""
    if checklist not in CHECKLISTS:
        frappe.throw(_("There is no {0} checklist.").format(checklist))
    found = read_lead(lead)
    name = frappe.db.get_value(DOCTYPE, {**site_filters(lead), "checklist": checklist})
    doc = (
        frappe.get_doc(DOCTYPE, name)
        if name
        else frappe.new_doc(DOCTYPE).update(
            {"lead": lead, "checklist": checklist, "crm_source": leads_site() or None}
        )
    )
    doc.update(
        {
            "lead_name": found["lead_name"],
            "lead_type": found["lead_type"],
            "answers": parse(answers, {}),
        }
    )
    doc.flags.round = cint(meeting_no) or 1
    doc.flags.round_notes = notes
    if meeting and frappe.db.get_value("HD Meeting", meeting, "lead") == lead:
        doc.flags.round_meeting = meeting
    # who may fill it in is whoever may open the lead (checked above), not a desk role
    doc.save(ignore_permissions=True)
    return saved_summary(doc)


@frappe.whitelist()
def download_lead_checklist(
    checklist: str,
    lead: str | None = None,
    meeting_no: int | str | None = None,
    view: int | str = 0,
):
    """The checklist as an A4 PDF: for `lead` what was saved, in full or (with `meeting_no`) what
    one meeting covered, what is still pending and its notes; without a lead, blank to print
    and fill in by hand."""
    require_leads()
    if not CHECKLISTS.get(checklist, {}).get("sections"):
        frappe.throw(_("The {0} checklist isn't ready yet.").format(checklist))
    found = read_lead(lead) if lead else {}
    row = (
        frappe.db.get_value(
            DOCTYPE,
            {**site_filters(lead), "checklist": checklist},
            SAVED_FIELDS,
            as_dict=True,
        )
        if lead
        else None
    )
    answers = parse(row and row.answers, {})
    meetings = printed_meetings(parse(row and row.meetings, []))
    number = cint(meeting_no)
    meeting = next((m for m in meetings if m["no"] == number), None)
    if number and not meeting:
        frappe.throw(
            _("The checklist wasn't filled in at the {0}.").format(
                meeting_label(number)
            )
        )
    mode = "meeting" if meeting else "full" if lead else "blank"
    spec = translated(checklist)
    send_report_pdf(
        "helpdesk/templates/lead_checklist_pdf.html",
        {
            "brand": report_brand(),
            "mode": mode,
            "checklist": spec,
            "sections": printed_sections(spec, answers, number if meeting else 0),
            "lead": lead,
            "lead_name": found.get("lead_name"),
            "lead_type": found.get("lead_type"),
            "meetings": meetings,
            "meeting": meeting,
            "progress": row and {"ticked": row.ticked, "total": row.total},
        },
        "_".join(
            re.sub(r"[^\w-]+", "_", part).strip("_")
            for part in (
                "Checklist",
                checklist,
                found.get("lead_name") or _("blank"),
                meeting["label"] if meeting else "",
            )
            if part
        ),
        orientation="Portrait",
        inline=bool(cint(view)),
    )


@frappe.whitelist()
def list_lead_checklists(
    search: str | None = None,
    checklist: str | None = None,
    start: int | str = 0,
    page_length: int | str = 20,
) -> dict:
    """The filled-in checklists, latest first: every one for managers, the ones a person
    filled in or last changed for anyone else."""
    require_leads()
    table = frappe.qb.DocType(DOCTYPE)
    # each ERP site numbers its leads on its own: another site's are other leads
    query = frappe.qb.from_(table).where(IfNull(table.crm_source, "") == leads_site())
    if not (
        frappe.session.user == "Administrator"
        or MANAGER_ROLES & set(frappe.get_roles())
    ):
        query = query.where(
            (table.owner == frappe.session.user)
            | (table.modified_by == frappe.session.user)
        )
    if checklist:
        query = query.where(table.checklist == checklist)
    if search and search.strip():
        like = f"%{search.strip()}%"
        query = query.where((table.lead_name.like(like)) | (table.lead.like(like)))
    total = query.select(Count("*")).run()[0][0]
    rows = (
        query.select(
            table.name,
            table.lead,
            table.lead_name,
            table.lead_type,
            table.checklist,
            table.ticked,
            table.total,
            table.meetings,
            table.owner,
            table.modified,
            table.modified_by,
        )
        .orderby(table.modified, order=frappe.qb.desc)
        .limit(min(max(cint(page_length), 1), MAX_PAGE))
        .offset(max(cint(start), 0))
        .run(as_dict=True)
    )
    for row in rows:
        row["meetings"] = [
            {"no": m["no"], "label": m["label"]}
            for m in printed_meetings(parse(row.meetings, []))
        ]
        row["modified_by_name"] = get_fullname(row.modified_by)
        row["owner_name"] = get_fullname(row.owner)
    return {
        "rows": rows,
        "total": total,
        "checklists": [name for name, spec in CHECKLISTS.items() if spec["sections"]],
    }


def site_filters(lead: str) -> dict:
    """The filters for `lead`'s checklists on the person's ERP site: each site numbers
    its leads on its own, so the same name on another site is another lead."""
    site = leads_site()
    return {"lead": lead, "crm_source": site or ("is", "not set")}


def read_lead(lead: str) -> dict:
    """The lead's name and type, once the person may open it (`leads.get_lead` refuses
    otherwise)."""
    require_leads()
    found = leads_api.get_lead(lead).get("lead") or {}
    return {
        "lead": lead,
        "lead_name": found.get("lead_name") or found.get("company_name") or lead,
        "lead_type": found.get("tbo_lead_type") or None,
    }


def is_complete(rows: list) -> bool:
    """Every checklist of the lead's type (as last saved) is saved, with every box ticked."""
    if not rows:
        return False
    saved = {row.checklist: row for row in rows}
    needed = checklists_for(rows[0].lead_type)
    return all(
        name in saved and saved[name].ticked >= saved[name].total
        for name in needed
        if CHECKLISTS[name]["sections"]
    )


def parse(value, empty):
    value = frappe.parse_json(value) if isinstance(value, str) else value
    return value if isinstance(value, type(empty)) else empty


def saved_summary(row) -> dict:
    """What the dialog shows of a saved checklist (nothing saved: empty answers)."""
    if not row:
        return {
            "answers": {},
            "meetings": [],
            "saved_on": None,
            "saved_by_name": None,
            "ticked": 0,
        }
    return {
        "answers": parse(row.answers, {}),
        "meetings": printed_meetings(parse(row.meetings, [])),
        "saved_on": str(row.modified),
        "ticked": row.ticked,
        "total": row.total,
    }


def printed_meetings(meetings: list) -> list[dict]:
    """The meetings it was filled in over, each with its label and who saved it when."""
    return [
        {
            **m,
            "label": meeting_label(cint(m.get("no"))),
            "saved_by_name": get_fullname(m.get("saved_by"))
            if m.get("saved_by")
            else "",
            "saved_on_text": format_datetime(m["saved_on"], PDF_DATE)
            if m.get("saved_on")
            else "",
        }
        for m in meetings
        if isinstance(m, dict) and cint(m.get("no"))
    ]


def printed_sections(spec: dict, answers: dict, meeting_no: int = 0) -> list[dict]:
    """The checklist's sections as the PDF prints them, each part in one shape:

    - checks: `items` of `{label, done, notes, met}` (`met`: the meeting it was covered in),
      the rows added after the checklist's own (boxes to tick print as checks too);
    - fields: `items` of `{label, answer, multiline}` (a Yes / No question prints as one);
    - table: `columns`, `ticks` and `rows` of `{cells, done, met}`.

    For one meeting (`meeting_no`), a check part splits into `covered` (ticked at it), `pending`
    (not ticked by then) and `earlier` (how many were ticked before); only answered fields
    and filled rows are kept, and a section with nothing to print is left out."""
    sections = []
    for section in spec["sections"]:
        parts = [printed_part(part, answers, meeting_no) for part in section["parts"]]
        parts = [part for part in parts if part]
        if parts or not meeting_no:
            sections.append({**section, "parts": parts})
    return sections


def printed_part(part: dict, answers: dict, meeting_no: int) -> dict | None:
    if part["kind"] in ("checks", "picks"):
        added = answers.get(part["id"]) if part["kind"] == "checks" else None
        items = [
            check_line(item["label"], answers.get(item["id"])) for item in part["items"]
        ] + [
            check_line(row.get("topic") or _("Other"), row)
            for row in (added if isinstance(added, list) else [])
            if isinstance(row, dict)
        ]
        if not meeting_no:
            return {"kind": "checks", "items": items}
        covered = [i for i in items if i["round"] == meeting_no]
        pending = [i for i in items if not i["done"] or i["round"] > meeting_no]
        earlier = len([i for i in items if i["done"] and i["round"] < meeting_no])
        return {
            "kind": "checks",
            "covered": covered,
            "pending": pending,
            "earlier": earlier,
        }
    if part["kind"] == "yesno":
        items = [
            {"label": item["label"], "answer": yes_no_line(answers.get(item["id"]))}
            for item in part["items"]
        ]
        if meeting_no:
            items = [i for i in items if i["answer"]]
        return {"kind": "fields", "items": items} if items else None
    if part["kind"] == "fields":
        items = [
            {
                "label": item["label"],
                "answer": answers.get(item["id"]) or "",
                "multiline": item.get("multiline"),
            }
            for item in part["items"]
        ]
        if meeting_no:
            items = [i for i in items if i["answer"]]
        return {"kind": "fields", "items": items} if items else None
    rows = table_rows(part, answers.get(part["id"]), filled_only=bool(meeting_no))
    return (
        {
            "kind": "table",
            "columns": part["columns"],
            "ticks": part["ticks"],
            "rows": rows,
        }
        if rows
        else None
    )


def yes_no_line(answer) -> str:
    """ "Yes", "Yes: <detail>" or "No", translated, a file attached named after it; empty
    when not answered."""
    answer = answer if isinstance(answer, dict) else {}
    if answer.get("answer") not in ("Yes", "No"):
        return ""
    said = _(answer["answer"])
    extra = [
        answer.get("detail") or "",
        _("{0} attached").format(answer["file_name"])
        if answer.get("file_name")
        else "",
    ]
    extra = " · ".join(part for part in extra if part)
    return f"{said}: {extra}" if extra else said


def check_line(label: str, answer) -> dict:
    answer = answer if isinstance(answer, dict) else {}
    number = cint(answer.get("round")) if answer.get("done") else 0
    return {
        "label": label,
        "done": bool(answer.get("done")),
        "notes": answer.get("notes") or "",
        "round": number,
        "met": meeting_label(number) if number else "",
    }


def table_rows(part: dict, given, filled_only: bool = False) -> list[dict]:
    """A table's rows to print: a fixed table's labels with their answers, an open one's
    filled rows (at least its blank ones, to fill in by hand, unless `filled_only`). Each
    row is its cells in column order, whether it is ticked and in which meeting."""
    given = given if isinstance(given, list) else []
    columns = [c["id"] for c in part["columns"]]
    if part["rows"]:
        rows = [
            {
                **(given[i] if i < len(given) and isinstance(given[i], dict) else {}),
                columns[0]: label,
            }
            for i, label in enumerate(part["rows"])
        ]
        has_value = columns[1:]
    else:
        rows = [
            row
            for row in given
            if isinstance(row, dict) and any(row.get(c) for c in columns)
        ]
        if not filled_only:
            rows += [{}] * max(part["blank_rows"] - len(rows), 0)
        has_value = columns
    if filled_only:
        rows = [
            row for row in rows if row.get("done") or any(row.get(c) for c in has_value)
        ]
    return [
        {
            "cells": [row.get(c) or "" for c in columns],
            "done": bool(row.get("done")),
            "met": meeting_label(cint(row.get("round")))
            if row.get("done") and cint(row.get("round"))
            else "",
        }
        for row in rows
    ]
