# Copyright (c) 2027, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Copilot and the Helpdesk's pages: staff work in the Helpdesk only, never in Frappe's own forms
(/app/...), so what Copilot says, links to and makes is always a page they can open there
(the owner, 2 Jan 2027). docs/tbo-copilot.md, "Always the Helpdesk"."""

import re
from urllib.parse import parse_qs, quote, unquote, urlsplit

import frappe
from frappe.utils import get_fullname, get_url

RECURRING = "HD Recurring Task"
# a record's own page; the rest have none
RECORD_PAGES = {
    "HD Ticket": "/helpdesk/tickets/{0}",
    "Task": "/helpdesk/my-work?task={0}",
    "Project": "/helpdesk/projects/{0}",
    "HD Customer": "/helpdesk/customers/{0}",
    "Contact": "/helpdesk/contacts/{0}",
    "HD Team": "/helpdesk/teams/{0}",
    "HD Article": "/helpdesk/kb/articles/{0}",
}
# the page where records without one of their own are listed
LIST_PAGES = {
    "HD Ticket": "/helpdesk/tickets",
    "Task": "/helpdesk/my-work",
    "Project": "/helpdesk/projects",
    "HD Customer": "/helpdesk/customers",
    "Contact": "/helpdesk/contacts",
    "HD Team": "/helpdesk/teams",
    "HD Article": "/helpdesk/kb",
    "HD Agent": "/helpdesk/agents",
    "Timesheet": "/helpdesk/timesheets",
    "HD Meeting": "/helpdesk/meetings",
}
# what staff call the page at a path, by its first part
NAMES = {
    "home": "Home",
    "tickets": "Tickets",
    "my-work": "My Work",
    "my-board": "Board",
    "my-tasks": "My tasks",
    "in-progress": "In progress",
    "calendar": "Calendar",
    "timesheets": "Timesheets",
    "projects": "Projects",
    "project-status": "Project status",
    "templates": "Templates",
    "overview": "Overview",
    "team": "Team",
    "customers": "Customers",
    "contacts": "Contacts",
    "agents": "Agents",
    "teams": "Teams",
    "kb": "Knowledge base",
    "leads": "Leads",
    "messages": "Messages",
    "customer-chats": "Customer chats",
    "meetings": "Meetings",
    "content": "Content calendar",
    "hr": "HR",
    "reports": "Reports",
    "expenses": "Expenses",
    "notifications": "Notifications",
}
# in a path, the name of a record there
PAGE_RECORDS = {
    "tickets": "HD Ticket",
    "customers": "HD Customer",
    "contacts": "Contact",
    "teams": "HD Team",
}
SAFE_NAME = re.compile(r"[^\w .@&()+-]")
# a link to a Frappe form or list, as a tool's result has it: the whole address, or only its path
BACKEND_LINK = re.compile(
    r"(?:https?://[^\s/<>()\[\]\"']+)?/(?:app|desk)/([a-z0-9-]+)(?:/([^\s<>()\[\]\"',]+))?"
)

GUIDE = """The Helpdesk is the only place staff work in. They never open the backend (Frappe's own forms and
lists, any address with /app/): never send them there, never name a DocType to them, and never give such an address.
Say where something is by its Helpdesk page:
- My Work: a person's open tasks and tickets, and under "Coming up" the recurring work that is theirs. A lead picks
  a person at the top to see theirs.
- Projects, and in a project: Board, Timeline, Recurring (what repeats), Files, Overdue.
- Tickets, Customers, Contacts, Leads, Messages, Calendar, Timesheets, Team, Knowledge base.
"this page", "here", "this person" or "this project" means the page open on their screen, when it is given below.
After something is made or changed, say on which page it shows now, and when not yet, when it will. What has no
Helpdesk page is not made before you have told them that it won't be seen in the Helpdesk."""


def record_page(doctype: str, name: str, project: str | None = None) -> str | None:
    """The Helpdesk page of a record; None when it has none (never its Frappe form)."""
    if doctype == RECURRING:
        project = project or frappe.db.get_value(RECURRING, name, "project")
        return get_url(f"/helpdesk/projects/{project}/recurring") if project else None
    page = RECORD_PAGES.get(doctype)
    if page:
        # a slash or a space in a customer's name
        return get_url(page.format(quote(str(name), safe="")))
    page = LIST_PAGES.get(doctype)
    return get_url(page) if page else None


def in_helpdesk(text: str) -> str:
    """An answer's words with every backend address replaced by its Helpdesk page, or by the
    record's name when it has none."""
    slugs = {
        doctype.lower().replace(" ", "-"): doctype
        for doctype in (*RECORD_PAGES, *LIST_PAGES, RECURRING)
    }
    host = urlsplit(get_url()).netloc

    def replaced(match):
        site = urlsplit(match.group(0)).netloc
        if site and site != host:
            return match.group(0)  # another system's address is not ours to change
        doctype = slugs.get(match.group(1))
        raw = match.group(2) or ""
        # the sentence's own full stop is not part of the name
        name = unquote(raw.rstrip(".:;!?")).split("?")[0]
        ending = raw[len(raw.rstrip(".:;!?")) :]
        if name.startswith("view"):  # /app/task/view/list
            name = ""
        if doctype and name and frappe.db.exists(doctype, name):
            return (record_page(doctype, name) or name) + ending
        if doctype in LIST_PAGES and not name:
            return get_url(LIST_PAGES[doctype]) + ending
        return (name or "Helpdesk") + ending

    return BACKEND_LINK.sub(replaced, text)


def describe(page: str | None) -> str:
    """The Helpdesk page open beside the panel, in words for the model; "" when it says nothing.
    `page` comes from the browser: only records that exist, and that the current user may read,
    are named."""
    parts = urlsplit(str(page or "")[:500])
    steps = [unquote(step) for step in parts.path.split("/") if step]
    if steps[:1] == ["helpdesk"]:
        steps = steps[1:]
    if not steps or steps[0] not in NAMES:
        return ""
    query = parse_qs(parts.query)
    said = NAMES[steps[0]]
    if steps[0] == "my-work":
        person = (query.get("user") or [""])[0]
        if person and frappe.db.exists("User", person):
            said = f"My Work of {get_fullname(person)} ({person})"
        task = _readable("Task", (query.get("task") or [""])[0])
        if task:
            said += f", with Task {task} open"
    elif steps[0] == "projects" and len(steps) > 1:
        project = _readable("Project", steps[1])
        if not project:
            return ""
        title = frappe.db.get_value("Project", project, "project_name")
        said = f"Project {project} ({title})"
        if len(steps) > 2:
            tab = {"kanban": "board"}.get(steps[2], steps[2])
            said += f", its {SAFE_NAME.sub('', tab)[:30]} tab"
    elif steps[0] in PAGE_RECORDS and len(steps) > 1:
        doctype = PAGE_RECORDS[steps[0]]
        name = _readable(doctype, steps[1])
        if not name:
            return ""
        said = f"{doctype} {name}"
    elif len(steps) > 1:
        # kept on the ERP site, or only a part of the page
        said += ": " + " / ".join(SAFE_NAME.sub("", step)[:60] for step in steps[1:4])
    return said


def _readable(doctype: str, name: str) -> str | None:
    if not name or not frappe.db.exists(doctype, name):
        return None
    return name if frappe.has_permission(doctype, "read", name) else None
