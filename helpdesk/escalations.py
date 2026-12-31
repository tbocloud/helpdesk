"""Answering and closing escalations (docs/follow-ups.md, "Answering an escalation").

An escalated task or a ticket past its SLA (L2 and above) asks its assignee why, in a dialog
that comes back until they answer: a reason and the day it will be done. Until that day the
item leaves the attention list, the notices and the digest of everyone else it had climbed to;
the assignee keeps it. When the day passes and it is still escalated, it returns to all of them
marked as a missed promise, and the assignee is asked again. "Not my work" stays with them all.

A ticket that needs no answer (a greeting, a test, a duplicate) is closed with an outcome,
several at once, by its assignee or a manager.
"""

from dataclasses import replace

import frappe
from frappe import _
from frappe.utils import escape_html, formatdate, get_fullname, getdate, now_datetime

from helpdesk.tasky.permissions import is_tasky_admin
from helpdesk.work_reminders import _assignees

ANSWER = "HD Escalation Answer"
TICKET = "HD Ticket"
RULES = ("overdue", "sla")
ANSWERABLE = ("Task", TICKET)
CLOSE_AT_MOST = 50
MAX_NOTE = 500
# whoever hands work out has to act on this one, so it stays on their list
NOT_MINE = "Not my work"
OUTCOMES = (
    "Answered by phone or elsewhere",
    "No request in it",
    "Duplicate",
    "The customer went quiet",
    "Not for us",
    "Other",
)


def is_escalated(f) -> bool:
    return f.level >= 2 and f.rule in RULES


def latest_answers(items) -> dict[tuple[str, str], dict]:
    """{(doctype, name): the newest answer} of the escalated follow-ups in `items`, when it is
    by someone who still has the work: a new assignee answers for themselves."""
    owners = {(f.doctype, f.name): f.owners for f in items if is_escalated(f)}
    if not owners:
        return {}
    rows = frappe.get_all(
        ANSWER,
        filters={"reference_name": ("in", list({name for _dt, name in owners}))},
        fields=[
            "user",
            "reference_doctype",
            "reference_name",
            "reason",
            "note",
            "until",
            "creation",
        ],
        order_by="creation desc",
        limit_page_length=0,
    )
    found = {}
    for row in rows:
        key = (row.reference_doctype, str(row.reference_name))
        if key not in found and row.user in owners.get(key, []):
            found[key] = row
    return found


def stands(answer, today=None) -> bool:
    """The promised day has not passed."""
    return bool(answer) and getdate(answer.until) >= getdate(today or now_datetime())


def drop_answered(follow_ups: list, today=None) -> list:
    """Takes an answered escalation off everyone but its assignees until the promised day."""
    answers = latest_answers(follow_ups)
    if not answers:
        return follow_ups
    kept = []
    for f in follow_ups:
        answer = answers.get((f.doctype, f.name)) if is_escalated(f) else None
        if stands(answer, today) and answer.reason != NOT_MINE:
            f = replace(f, recipients=[u for u in f.recipients if u in f.owners])
        kept.append(f)
    return kept


def answer_card(answer, today=None) -> dict | None:
    """What a list shows of the answer."""
    if not answer:
        return None
    return {
        "reason": answer.reason,
        "note": answer.note,
        "until": str(answer.until),
        "by": get_fullname(answer.user),
        "missed": not stands(answer, today),
    }


def questions_for(user: str) -> list[dict]:
    """The person's own escalated work without an answer that still stands, the most
    pressing first."""
    from helpdesk import follow_ups

    items = [
        f
        for f in follow_ups.escalations()
        if user in f.owners and f.doctype in ANSWERABLE
    ]
    answers = latest_answers(items)
    asked, seen = [], set()
    for f in items:
        key = (f.doctype, f.name)
        if key in seen or stands(answers.get(key)):
            continue
        seen.add(key)
        asked.append({**follow_ups._row(f), "answer": answer_card(answers.get(key))})
    return asked


def answer(user: str, doctype: str, name: str, reason: str, until, note: str = ""):
    """The assignee says why it isn't done and when it will be."""
    from helpdesk import follow_ups

    if doctype not in ANSWERABLE:
        frappe.throw(_("Only tasks and tickets are escalated."))
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    if user not in _assignees(frappe.db.get_value(doctype, doc.name, "_assign")):
        frappe.throw(
            _("Only the person it's assigned to can answer for it."),
            frappe.PermissionError,
        )
    found = [
        f
        for f in follow_ups.escalations()
        if f.doctype == doctype and f.name == str(doc.name)
    ]
    if not found:
        frappe.throw(_("This isn't escalated any more."))
    saved = frappe.get_doc(
        {
            "doctype": ANSWER,
            "user": user,
            "reference_doctype": doctype,
            "reference_name": str(doc.name),
            "reason": reason,
            "note": note,
            "until": until,
            "level": max(f.level for f in found),
        }
    ).insert(ignore_permissions=True)
    text = _("{0} answered the escalation: {1}. To be done by {2}.").format(
        get_fullname(user), _(saved.reason), formatdate(saved.until)
    )
    if saved.note:
        text += " " + saved.note
    doc.add_comment("Info", escape_html(text))
    follow_ups.clear_notice(user, doctype, str(doc.name))
    return answer_card(saved)


def close_tickets(user: str, tickets: list, outcome: str, note: str = "") -> dict:
    """Closes tickets that need nothing more, with why, each on its own: {closed, failed}.
    Its assignee or a manager; the ticket's own rules still apply."""
    note = (note or "").strip()
    if outcome not in OUTCOMES:
        frappe.throw(_("Choose why it can be closed."))
    if outcome == "Other" and not note:
        frappe.throw(_("Write a line to explain."))
    if len(note) > MAX_NOTE:
        frappe.throw(_("Keep it under {0} characters.").format(MAX_NOTE))
    names = list(dict.fromkeys(str(t) for t in tickets or []))
    if not names:
        frappe.throw(_("Choose a ticket first."))
    if len(names) > CLOSE_AT_MOST:
        frappe.throw(_("Close at most {0} at a time.").format(CLOSE_AT_MOST))

    closed, failed = [], []
    for name in names:
        frappe.db.savepoint("close_escalation")
        try:
            _close_ticket(user, name, outcome, note)
            closed.append(name)
        except Exception as e:  # noqa: BLE001 - one refused ticket must not stop the others
            frappe.db.rollback(save_point="close_escalation")
            failed.append({"name": name, "why": _why(e, name)})
    # what the tickets' own checks said is in `failed`, not in a dialog for each
    frappe.clear_messages()
    if closed:
        from helpdesk import follow_ups

        follow_ups.clear_cache()
    return {"closed": closed, "failed": failed}


def _close_ticket(user: str, name: str, outcome: str, note: str) -> None:
    if not frappe.db.exists(TICKET, name):
        frappe.throw(_("Ticket {0} was not found.").format(name))
    doc = frappe.get_doc(TICKET, name)
    if not frappe.has_permission(TICKET, "write", doc=doc, user=user) or not (
        user in _assignees(doc.get("_assign")) or is_tasky_admin(user)
    ):
        frappe.throw(
            _("Only its assignee or a manager can close it."), frappe.PermissionError
        )
    if doc.status_category == "Resolved":
        return
    doc.status = "Closed"
    doc.save(ignore_permissions=True)
    text = _("{0} closed it from the escalations: {1}.").format(
        get_fullname(user), _(outcome)
    )
    doc.add_comment("Info", escape_html(f"{text} {note}".strip()))


def _why(e: Exception, name: str) -> str:
    if isinstance(e, frappe.ValidationError | frappe.PermissionError) and str(e):
        return frappe.utils.strip_html(str(e))
    frappe.log_error(
        title=f"Escalated ticket {name} not closed", message=frappe.get_traceback()
    )
    return _("It couldn't be closed. Open it and try there.")
