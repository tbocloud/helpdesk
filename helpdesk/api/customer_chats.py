# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Support → Customer chats (TBO Copilot phase 32, step 6, docs/messages.md).

The Support chat in each customer's ERP (the TBO Support Client app) already reaches TBO Support:
Copilot's chat engine (`helpdesk.copilot.conversation`) answers it and keeps every message as an
HDS Conversation. Until now staff saw a chat only once its ticket existed. Here they see it live
while the AI talks, step in with "I'll answer", and reply.

Who: the people who work Support's tickets (System and Agent Managers and the ERP team,
`content_team.can_work_tickets`; never the Sales team, whose Tickets tick opens tickets only),
while HD Chatwoot Settings → Customer chats in Support is on.
Every call checks it.
"""

import contextlib
import json

import frappe
from frappe import _
from frappe.utils import cint, get_fullname
from pypika.terms import EmptyCriterion

from helpdesk.api.ticket_ai import text_to_html
from helpdesk.company_roles import require_action, ticked, ticked_company, users_ticked
from helpdesk.content_team import (
    ERP_EMPLOYEE_ROLE,
    is_content_only,
    is_dm_employee,
    is_sales_employee,
)
from helpdesk.copilot import conversation as engine
from helpdesk.tasky.permissions import ADMIN_ROLES, is_tasky_admin
from helpdesk.utils import add_assignment, agent_only, assigned_names_query

CONVERSATION, MESSAGE = "HDS Conversation", "HDS Conversation Message"
SETTINGS = "HD Chatwoot Settings"
ERP = "ERP"
VIEWS = ("waiting", "ai", "mine", "answered", "all")
PAGE = 30
SHOWN = 200
MAX_TEXT = 4096
MB = 1024 * 1024
EVENT = "helpdesk:customer-chat"
AUDIENCE_KEY = "helpdesk:customer-chat-audience"
AUDIENCE_SECONDS = 300
OPEN_STATES = (
    "Talking",
    "Summary",
    "Before a person",
    "Ticket raised",
    "With a person",
)
STATE_LABELS = {
    "Talking": "AI talking",
    "Summary": "AI talking",
    "Before a person": "Waiting for a person",
    "Ticket raised": "Ticket raised",
    "With a person": "With a person",
    "Closed": "Closed",
}
FIELD_LABELS = (
    ("title", "Title"),
    ("actual", "What happened"),
    ("expected", "What they expected"),
    ("steps", "Steps"),
    ("records", "Records"),
    ("since", "Since when"),
    ("scope", "One record or many"),
    ("worked_before", "Worked before"),
)


def enabled() -> bool:
    """The switch "Customer chats in Support" (HD Chatwoot Settings), off by default."""
    return bool(cint(frappe.get_cached_doc(SETTINGS).get("customer_chats")))


def can_use(user: str | None = None) -> bool:
    return enabled() and _works_chats(user or frappe.session.user)


def _works_chats(user: str) -> bool:
    return _answers_support(user) or ticked("customer-chats", user=user)


def _answers_support(user: str) -> bool:
    """Admins and the ERP team, who answer every customer."""
    if is_tasky_admin(user):
        return True
    walled = is_content_only(user) or is_dm_employee(user) or is_sales_employee(user)
    return ERP_EMPLOYEE_ROLE in frappe.get_roles(user) and not walled


def in_their_company(chat, ticket, user: str):
    """The chats of someone only their company role's tick lets in: their company's, by the
    ticket or the customer's projects; where the role says their own, the ones they have."""
    if _answers_support(user):
        return EmptyCriterion()
    company = ticked_company("customer-chats", user=user)
    if not company:
        return chat.ticket.isin(assigned_names_query("HD Ticket", user, finished=False))
    project = frappe.qb.DocType("Project")
    customers = (
        frappe.qb.from_(project)
        .select(project.customer)
        .where((project.division == company) & project.customer.isnotnull())
    )
    no_company = ticket.division.isnull() | (ticket.division == "")
    return (ticket.division == company) | (no_company & chat.customer.isin(customers))


def _require_use():
    if not can_use():
        frappe.throw(_("Customer chats aren't open to you."), frappe.PermissionError)


def _conversation(name: str):
    if not name or not frappe.db.exists(CONVERSATION, {"name": name, "channel": ERP}):
        frappe.throw(_("This chat was not found."), frappe.DoesNotExistError)
    chat, ticket = frappe.qb.DocType(CONVERSATION), frappe.qb.DocType("HD Ticket")
    seen = (
        frappe.qb.from_(chat)
        .left_join(ticket)
        .on(ticket.name == chat.ticket)
        .select(chat.name)
        .where(chat.name == name)
        .where(in_their_company(chat, ticket, frappe.session.user))
        .run()
    )
    if not seen:
        frappe.throw(_("This chat is another company's."), frappe.PermissionError)
    return frappe.get_doc(CONVERSATION, name)


# --- live updates -----------------------------------------------------------------------------------


def audience() -> list[str]:
    """Who gets a chat's live updates: the people who may use Customer chats (cached briefly)."""
    cached = frappe.cache().get_value(AUDIENCE_KEY)
    if cached is not None:
        return cached
    users = frappe.get_all(
        "Has Role",
        filters={
            "parenttype": "User",
            "role": ["in", [*ADMIN_ROLES, ERP_EMPLOYEE_ROLE]],
        },
        pluck="parent",
        distinct=True,
    ) + users_ticked("customer-chats")
    enabled = set(
        frappe.get_all(
            "User", filters={"name": ["in", users or [""]], "enabled": 1}, pluck="name"
        )
    )
    found = sorted(u for u in enabled if _works_chats(u))
    frappe.cache().set_value(AUDIENCE_KEY, found, expires_in_sec=AUDIENCE_SECONDS)
    return found


def notify(conversation: str, direction: str):
    """A new message in a customer's ERP chat: each Customer chats screen reloads it. Only its
    name and who wrote travel, and only to the people who may see the chats; nothing while the
    screen is switched off."""
    if not enabled():
        return
    for user in audience():
        frappe.publish_realtime(
            EVENT,
            {"conversation": conversation, "direction": direction},
            user=user,
            after_commit=True,
        )


# --- the list ---------------------------------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_customer_chats(
    view: str = "waiting",
    search: str | None = None,
    cursor: int | str | None = None,
    limit: int | str = PAGE,
) -> dict:
    """Customers' ERP chats, newest first. Every view but All and Answered leaves closed chats out."""
    _require_use()
    if view not in VIEWS:
        frappe.throw(_("Unknown view: {0}").format(view))
    start, size = max(cint(cursor), 0), min(max(cint(limit) or PAGE, 1), 100)
    chat = frappe.qb.DocType(CONVERSATION)
    ticket = frappe.qb.DocType("HD Ticket")
    message = frappe.qb.DocType(MESSAGE)
    query = (
        frappe.qb.from_(chat)
        .left_join(ticket)
        .on(ticket.name == chat.ticket)
        .select(
            chat.name,
            chat.customer,
            chat.connection,
            chat.site_user,
            chat.site_user_name,
            chat.title,
            chat.state,
            chat.ticket,
            chat.last_message_at,
            chat.asked_for_person,
            ticket._assign,
        )
        .where(chat.channel == ERP)
        .where(in_their_company(chat, ticket, frappe.session.user))
    )
    if view == "waiting":
        query = query.where(
            (chat.state == "Before a person")
            | ((chat.asked_for_person == 1) & (chat.state != "Closed"))
        )
    elif view == "ai":
        query = query.where(
            chat.state.isin(["Talking", "Summary"]) & chat.ticket.isnull()
        )
    elif view == "mine":
        query = query.where(
            chat.ticket.isin(
                assigned_names_query("HD Ticket", frappe.session.user, finished=False)
            )
        )
    elif view == "answered":
        # the AI answered from the knowledge base and nobody needed a ticket
        query = query.where(
            chat.ticket.isnull()
            & chat.name.isin(
                frappe.qb.from_(message)
                .select(message.conversation)
                .where(message.kind == "Answer")
            )
        )
    search = (search or "").strip()
    if search:
        like = f"%{search}%"
        query = query.where(
            chat.customer.like(like)
            | chat.site_user_name.like(like)
            | chat.site_user.like(like)
            | chat.title.like(like)
            | (chat.ticket == search)
        )
    rows = (
        query.orderby(chat.last_message_at, order=frappe.qb.desc)
        .limit(size + 1)
        .offset(start)
        .run(as_dict=True)
    )
    more = len(rows) > size
    rows = rows[:size]
    sites = _sites({r.connection for r in rows})
    return {
        "data": [_row(r, sites) for r in rows],
        "next_cursor": start + size if more else None,
    }


def _sites(connections: set) -> dict:
    if not connections:
        return {}
    return dict(
        frappe.get_all(
            "HDS Support Connection",
            filters={"name": ["in", list(connections)]},
            fields=["name", "site_url"],
            as_list=True,
        )
    )


def _last_line(conversation: str) -> tuple[str, str]:
    last = frappe.get_all(
        MESSAGE,
        filters={"conversation": conversation},
        fields=["text", "direction"],
        order_by="creation desc",
        limit=1,
    )
    if not last:
        return "", ""
    return " ".join((last[0].text or "").split())[:140], last[0].direction


def _assignees(raw) -> list[dict]:
    users = []
    with contextlib.suppress(ValueError, TypeError):
        users = json.loads(raw or "[]")
    return [{"user": u, "name": get_fullname(u)} for u in users]


def _row(r, sites: dict) -> dict:
    text, direction = _last_line(r.name)
    return {
        "name": r.name,
        "customer": r.customer or "",
        "site": sites.get(r.connection, ""),
        "user": r.site_user_name or r.site_user or "",
        "title": r.title or "",
        "state": STATE_LABELS.get(r.state or "", r.state or ""),
        "asked_for_person": bool(r.asked_for_person),
        "ticket": str(r.ticket or ""),
        "assignees": _assignees(r._assign),
        "last_message": text,
        "last_from": direction,
        "last_message_at": r.last_message_at,
    }


# --- one chat ---------------------------------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_customer_chat(name: str) -> dict:
    """The chat, what the AI gathered so far, what the customer saw, and the ticket."""
    _require_use()
    doc = _conversation(name)
    messages = frappe.get_all(
        MESSAGE,
        filters={"conversation": doc.name},
        fields=[
            "name",
            "direction",
            "kind",
            "text",
            "card",
            "files",
            "delivered",
            "creation",
        ],
        order_by="creation desc",
        limit=SHOWN,
    )
    messages.reverse()
    context = {}
    with contextlib.suppress(ValueError, TypeError):
        context = json.loads(doc.context or "{}") or {}
    sites = _sites({doc.connection})
    ticket_row = frappe._dict(
        frappe.db.get_value("HD Ticket", doc.ticket, ["_assign"], as_dict=True) or {}
    )
    return {
        "chat": _row(
            frappe._dict(doc.as_dict(), _assign=ticket_row.get("_assign")), sites
        ),
        "context": {
            "page": context.get("page_route") or "",
            "doctype": context.get("ref_doctype") or "",
            "docname": context.get("ref_docname") or "",
            "roles": _roles(context.get("user_roles")),
            "error": context.get("shown_error") or "",
        },
        "gathered": [
            {"label": _(label), "value": doc.get(field)}
            for field, label in FIELD_LABELS
            if doc.get(field)
        ],
        "ticket": _ticket(doc.ticket),
        "open_tickets": _open_tickets(doc.customer, doc.ticket),
        "messages": [_message(m) for m in messages],
        "can_take_over": doc.state in OPEN_STATES and doc.state != "With a person",
        # the site's app takes pictures and PDFs from us (TBO Support Client `chat_files`)
        "can_send_files": engine.can_send_files(doc),
    }


def _roles(value) -> list[str]:
    """The user's roles as a list: the TBO Support Client sends them as JSON text, and the page
    lists them (anything else in their place showed no chat at all)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = value.split(",")
    if not isinstance(value, list):
        return []
    return [str(role).strip() for role in value if str(role).strip()]


def _message(m) -> dict:
    card, files = None, []
    with contextlib.suppress(ValueError, TypeError):
        card = json.loads(m.card) if m.card else None
    with contextlib.suppress(ValueError, TypeError):
        files = json.loads(m.files) if m.files else []
    return {
        "name": m.name,
        "from": m.direction,
        "kind": m.kind,
        "text": m.text or "",
        "card": card,
        "files": [_file(m.direction, f) for f in files if isinstance(f, dict)],
        "delivered": bool(m.delivered),
        "at": m.creation,
    }


def _file(direction: str, f: dict) -> dict:
    """A file by its name; one we sent opens here too (the customer's stay on their site, and
    reach the ticket when it is raised)."""
    ours = direction != "Customer" and bool(f.get("file"))
    return {
        "name": f.get("file_name") or f.get("name") or _("File"),
        "url": (f.get("file_url") or "") if ours else "",
        "type": (f.get("type") or "File") if ours else "",
    }


def _ticket(ticket: str | None) -> dict | None:
    if not ticket:
        return None
    t = frappe.db.get_value(
        "HD Ticket",
        ticket,
        ["name", "subject", "status", "priority", "_assign"],
        as_dict=True,
    )
    if not t:
        return None
    return {
        "name": str(t.name),
        "subject": t.subject,
        "status": t.status,
        "priority": t.priority,
        "assignees": _assignees(t._assign),
    }


def _open_tickets(customer: str | None, current: str | None) -> list[dict]:
    """The customer's other open tickets that the person viewing may read (get_list applies the
    ticket's permission rules, such as tickets restricted to their agent group)."""
    if not customer:
        return []
    return [
        {"name": str(t.name), "subject": t.subject, "status": t.status}
        for t in frappe.get_list(
            "HD Ticket",
            filters={
                "customer": customer,
                "status_category": ["in", ["Open", "Paused"]],
                "name": ["!=", current or ""],
            },
            fields=["name", "subject", "status"],
            order_by="creation desc",
            limit=5,
        )
    ]


# --- actions ----------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@agent_only
def take_over(name: str) -> dict:
    """ "I'll answer": the AI stops; a ticket is raised from the chat if there is none (without
    starting Copilot: the person may start it); the ticket is the person's; the customer sees them
    join."""
    from helpdesk.copilot.assistant import card

    _require_use()
    require_action("customer-chats", "edit")
    doc = _conversation(name)
    doc = frappe.get_doc(CONVERSATION, doc.name, for_update=True)
    if doc.state not in OPEN_STATES:
        frappe.throw(_("This chat is closed."))
    if not doc.ticket:
        raised = engine._raise(doc, transcript_only=True, start_copilot=False)
        doc.reload()
        engine._deliver(doc, raised)
    else:
        if doc.state != "With a person":
            doc.db_set("state", "With a person", update_modified=False)
        # the person answers from here: Copilot's investigation on the ticket stops, so none of
        # its stage messages reach the customer after the person's reply
        _stop_copilot(str(doc.ticket), frappe.session.user)
    if not _assignees(frappe.db.get_value("HD Ticket", doc.ticket, "_assign")):
        add_assignment(
            {
                "assign_to": [frappe.session.user],
                "doctype": "HD Ticket",
                "name": str(doc.ticket),
            },
            ignore_permissions=True,
        )
    person = get_fullname(frappe.session.user)
    first = (person or "").split(" ")[0] or _("Someone")
    text = (
        "انضم {0} من فريق TBO Support إلى المحادثة.".format(first)
        if doc.language == "ar"
        else _("{0} from TBO Support joined the chat.").format(first)
    )
    engine.tell(doc.ticket, "Agent", "Text", text, card(person or "", [text]))
    return {"ticket": str(doc.ticket)}


def _stop_copilot(ticket: str, user: str):
    from helpdesk.copilot import runs

    run = runs.active_run(ticket)
    if run and run.state in runs.CANCELLABLE:
        runs.transition(
            run,
            "Cancelled",
            runs.SYSTEM,
            note=_("{0} took the chat over").format(get_fullname(user) or user),
        )


@frappe.whitelist(methods=["POST"])
@agent_only
def send_reply(name: str, text: str = "", files: list | str | None = None) -> dict:
    """A person's reply: a reply on the ticket, as from the ticket page, so it reaches the customer's
    chat at once (and by email where the ticket page's reply would). A chat without a person yet is
    taken over first.

    `files`: the File URLs of the person's own fresh uploads, pictures and PDFs. They go on the
    ticket, and with the reply to the customer's chat when the site's app takes them (`chat_files`).
    A site without that update gets the text only, and the answer's `note` says so."""
    _require_use()
    require_action("customer-chats", "edit")
    doc = _conversation(name)
    text = (text or "").strip()
    uploads = _uploads(files)
    if not text and not uploads:
        frappe.throw(_("Write a message or add a file first."))
    if len(text) > MAX_TEXT:
        frappe.throw(_("A message is at most {0} characters.").format(MAX_TEXT))
    if not doc.ticket or doc.state != "With a person":
        take_over(name)
        doc.reload()
    ticket = frappe.get_doc("HD Ticket", doc.ticket)
    for file, _content in uploads:
        # on the ticket, as the ticket page's own attachments are
        file.db_set(
            {"attached_to_doctype": "HD Ticket", "attached_to_name": str(ticket.name)},
            update_modified=False,
        )
    to_chat = bool(uploads) and engine.can_send_files(doc)
    if to_chat:
        frappe.flags[engine.REPLY_FILES_FLAG] = {
            "ticket": str(ticket.name),
            "files": [engine.chat_file(file, content) for file, content in uploads],
        }
    try:
        ticket.reply_via_agent(
            message=text_to_html(text),
            attachments=[file.name for file, _content in uploads],
        )
    finally:
        frappe.flags.pop(engine.REPLY_FILES_FLAG, None)
    answer = {"ticket": str(ticket.name), "files_sent": to_chat}
    if uploads and not to_chat:
        answer["note"] = (
            _(
                "Your text went to the chat without the files: this customer's site can't receive files yet; update the TBO Support Client app. The files are on the ticket."
            )
            if text
            else _(
                "Nothing went to the chat: this customer's site can't receive files yet; update the TBO Support Client app. The files are on the ticket."
            )
        )
    return answer


def _uploads(files) -> list[tuple]:
    """The person's own fresh uploads, as (File, content): pictures and PDFs, within the limits a
    customer's chat takes (`conversation.MAX_CHAT_FILES` and the sizes)."""
    urls = frappe.parse_json(files) if isinstance(files, str) else (files or [])
    if not isinstance(urls, list):
        frappe.throw(_("Files must be a list."))
    urls = list(dict.fromkeys(str(url) for url in urls))
    if len(urls) > engine.MAX_CHAT_FILES:
        frappe.throw(
            _("At most {0} files in one message.").format(engine.MAX_CHAT_FILES)
        )
    each, total = engine.MAX_CHAT_FILE_MB * MB, engine.MAX_CHAT_TOTAL_MB * MB
    found, size = [], 0
    table = frappe.qb.DocType("File")
    for url in urls:
        # not attached to anything yet; NULL spelled out, since Frappe 15 turns
        # ["in", ["", None]] into IN ('', NULL), which never matches NULL
        names = (
            frappe.qb.from_(table)
            .select(table.name)
            .where(table.file_url == url)
            .where(table.owner == frappe.session.user)
            .where(
                table.attached_to_doctype.isnull() | (table.attached_to_doctype == "")
            )
            .orderby(table.creation, order=frappe.qb.desc)
            .limit(1)
            .run(pluck=True)
        )
        if not names:
            frappe.throw(_("A file to send was not found among your uploads."))
        file = frappe.get_doc("File", names[0])
        content = file.get_content()
        if isinstance(content, str):
            content = content.encode()
        if not engine.chat_file_type(file.file_name, content):
            frappe.throw(
                _(
                    "{0}: only pictures (PNG, JPG, GIF, WebP) and PDFs go to a customer's chat."
                ).format(file.file_name)
            )
        if len(content) > each:
            frappe.throw(
                _("{0} is bigger than {1} MB.").format(
                    file.file_name, engine.MAX_CHAT_FILE_MB
                )
            )
        size += len(content)
        if size > total:
            frappe.throw(
                _("The files of one message are at most {0} MB together.").format(
                    engine.MAX_CHAT_TOTAL_MB
                )
            )
        found.append((file, content))
    return found
