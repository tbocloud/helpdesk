"""Who takes a ticket today (Phase 12, docs/ticket-owners.md; the owner's rules of 28 Nov 2026).

A customer's new ticket goes to its ticket owner, or the backup owner while the owner isn't
working (HDCustomer.ticket_owner_today), and beside them to the ticket's developer from Copilot
People (helpdesk.copilot.people.for_ticket: the customer's own Developers, then the common Seniors,
then the common Developers, taking turns). Never the customer's project team or "the least busy".
Working today means an active agent, not a Sales Employee, not on approved leave (a half day still
counts as working) and not set to Unavailable. An infrastructure alert goes to Infrastructure,
then Infrastructure Senior. A ticket with no customer follows the team's assignment rule
(overrides/assignment_rule.py), which never takes a customer's ticket or an alert.

When neither the owner nor the backup can take it, the project coordinators choose (their card,
helpdesk.copilot.people.tell_coordinators). Each morning, after the leave sync, the open tickets
of people on leave move along the same chain, and go back when they return if nobody worked on
them meanwhile. Each step leaves a line in the ticket's chat, so everyone sees why.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, formatdate, get_fullname, now_datetime

from helpdesk.automation import automation_user
from helpdesk.utils import add_assignment, remove_assignment

# status categories of tickets someone still has to work on
OPEN_CATEGORIES = ("Open", "Paused")
# a new ticket still unassigned after this long is brought to the coordinators
ASK_AFTER_MINUTES = 5
# once per ticket; its creation time too, so a number used again after a deletion asks again
ASKED_KEY = "ticket-nobody-free:{0}:{1}"


# --- who is working --------------------------------------------------------------------------


def working_today(users, day=None) -> set[str]:
    """The `users` who can take a ticket on `day` (today)."""
    from helpdesk.content_team import is_sales_employee
    from helpdesk.helpdesk.doctype.hd_customer.hd_customer import active_agents
    from helpdesk.overrides.assignment_rule import get_agents_by_category
    from helpdesk.work_calendar import on_leave

    users = [u for u in dict.fromkeys(users or []) if u]
    if not users:
        return set()
    working = {u for u in active_agents(users) if not is_sales_employee(u)}
    away = set(on_leave(day, users))
    return working - away - get_agents_by_category("Unavailable")


def absence(user: str, day=None) -> dict:
    """Why `user` is not taking tickets: {"away", "until" (the last day of their leave),
    "reason": leave, inactive or unavailable}."""
    from helpdesk.content_team import is_sales_employee
    from helpdesk.helpdesk.doctype.hd_customer.hd_customer import active_agents
    from helpdesk.overrides.assignment_rule import get_agents_by_category
    from helpdesk.work_calendar import on_leave

    leave = on_leave(day, [user])
    if user in leave:
        return {"away": user, "until": leave[user], "reason": "leave"}
    if user not in active_agents([user]) or is_sales_employee(user):
        reason = "inactive"
    elif user in get_agents_by_category("Unavailable"):
        reason = "unavailable"
    else:
        reason = None
    return {"away": user, "until": None, "reason": reason}


def open_load(users) -> dict[str, int]:
    """Open ticket assignments per user, the measure the least busy is picked by."""
    return {
        user: frappe.db.count(
            "ToDo",
            {"reference_type": "HD Ticket", "allocated_to": user, "status": "Open"},
        )
        for user in users
    }


def least_busy(users) -> str | None:
    users = list(dict.fromkeys(u for u in users if u))
    if not users:
        return None
    load = open_load(users)
    return min(users, key=lambda user: (load[user], user))


# --- the customer's people -----------------------------------------------------------------------


def customer_projects(customer: str | None) -> list[str]:
    """The customer's open projects, latest first."""
    if not customer:
        return []
    return frappe.get_all(
        "Project",
        filters={"customer": customer, "status": "Open"},
        pluck="name",
        order_by="modified desc",
    )


def project_members(projects: list[str], roles) -> list[str]:
    if not projects:
        return []
    return list(
        dict.fromkeys(
            frappe.get_all(
                "Project User",
                filters={
                    "parenttype": "Project",
                    "parent": ["in", projects],
                    "custom_role": ["in", list(roles)],
                    "user": ["is", "set"],
                },
                pluck="user",
                order_by="idx asc",
            )
        )
    )


def coordinators(customer: str | None) -> list[str]:
    """The Project Coordinators of the customer's open projects."""
    from helpdesk.tasky.permissions import COORDINATOR_PROJECT_ROLE

    return project_members(customer_projects(customer), (COORDINATOR_PROJECT_ROLE,))


def admins() -> list[str]:
    """The enabled people with an admin role (tasky.permissions.ADMIN_ROLES)."""
    from helpdesk.tasky.permissions import ADMIN_ROLES

    users = frappe.get_all(
        "Has Role",
        filters={"role": ["in", list(ADMIN_ROLES)], "parenttype": "User"},
        pluck="parent",
        distinct=True,
    )
    return sorted(
        u
        for u in users
        if u not in ("Administrator", "Guest")
        and frappe.db.get_value("User", u, "enabled")
    )


# --- the chain -----------------------------------------------------------------------------------


def pick(customer) -> dict | None:
    """The customer's owner, else its backup, whoever is working today: {"user", "step": owner
    or backup, "backup": not the owner, "away", "until", "reason"}. None when neither is (or none
    is set): the project coordinators choose; never the project team or the team's rule (the
    owner, 28 Nov 2026)."""
    if not customer:
        return None
    doc = (
        frappe.get_doc("HD Customer", customer)
        if isinstance(customer, str)
        else customer
    )
    return doc.ticket_owner_today()


def why_text(found: dict) -> str:
    """Why someone other than the owner took it, in a few words, or ""."""
    away = found.get("away")
    if not away:
        return ""
    name = get_fullname(away)
    if found.get("reason") == "leave" and found.get("until"):
        return _("{0} is on leave until {1}").format(
            name, formatdate(found["until"], "EEE d MMM")
        )
    if found.get("reason") == "unavailable":
        return _("{0} is set to Unavailable").format(name)
    if found.get("reason") == "inactive":
        return _("{0} is inactive").format(name)
    return ""


def chat_line(ticket: str, text: str):
    """A line in the ticket's chat (a note, not news for Teams). Never stops the caller."""
    from helpdesk.copilot import thread

    thread.post(str(ticket), {"title": "", "lines": [text], "tone": "note"})


def tell_chat_about(ticket: str, found: dict, customer: str):
    """The assignment of a new ticket, and why, in its chat."""
    name = get_fullname(found["user"])
    why = why_text(found)
    if found["step"] == "owner":
        text = _("Assigned to {0}, {1}'s ticket owner.").format(name, customer)
    else:
        text = _("Assigned to {0}, {1}'s backup ticket owner, because {2}.").format(
            name, customer, why
        )
    chat_line(ticket, text)


# --- nobody free ----------------------------------------------------------------------------------


def ask_for_unassigned():
    """Scheduler: a customer's open ticket nobody has taken a few minutes after it came in
    (everyone who could take it is away) goes to the customer's coordinators, else the
    admins, working today. Once per ticket; not one Copilot People's coordinators were already
    asked about (`custom_copilot_waiting`)."""
    since = add_days(now_datetime(), -2)
    before = add_to_date(now_datetime(), minutes=-ASK_AFTER_MINUTES)
    for row in frappe.get_all(
        "HD Ticket",
        filters={
            "status_category": "Open",
            "customer": ["is", "set"],
            "creation": ["between", [since, before]],
            "custom_copilot_waiting": ["!=", 1],
        },
        fields=["name", "customer", "subject", "_assign"],
    ):
        if frappe.parse_json(row._assign or "[]"):
            continue
        ask_coordinators(row.name, row.customer, row.subject)


def ask_coordinators(ticket: str, customer: str, subject: str = "") -> list[str]:
    """Ask the customer's coordinators (else the admins) working today to assign someone;
    once per ticket. Returns who was asked."""
    from helpdesk.work_reminders import notify_users

    key = ASKED_KEY.format(ticket, frappe.db.get_value("HD Ticket", ticket, "creation"))
    if frappe.cache.get_value(key, expires=True):
        return []
    people = []
    for group in (coordinators(customer), admins()):
        working = working_today(group)
        people = [u for u in group if u in working]
        if people:
            break
    if not people:
        return []
    frappe.cache.set_value(key, 1, expires_in_sec=7 * 24 * 3600)
    notify_users(
        people,
        "HD Ticket",
        ticket,
        _(
            "Nobody is free to take ticket #{0} from {1}: {2}. Everyone who usually takes it is away; please assign someone."
        ).format(ticket, customer, subject),
        notification_type="Reminder",
    )
    chat_line(
        ticket,
        _(
            "Nobody who usually takes this ticket is working today; {0} asked to assign someone."
        ).format(", ".join(get_fullname(u) for u in people)),
    )
    return people


# --- leave: moving tickets and giving them back ---------------------------------------------------------


def daily():
    """Scheduler, after the morning leave sync: give back what the returning people had, then
    move the tickets of people on leave today."""
    give_back()
    hand_over_from_leave()


def hand_over_from_leave(day=None) -> list[dict]:
    """Every open ticket whose assignees are all on leave today goes to the next in the chain: a
    customer's ticket to its owner or backup and its developer, an alert to Infrastructure or
    Infrastructure Senior, any other ticket to the team's rule. When nobody is free, the
    coordinators choose. Returns [{"ticket", "from", "to"}]."""
    from helpdesk.work_calendar import on_leave

    away = on_leave(day)
    if not away:
        return []
    moved = []
    tickets = frappe.get_all(
        "ToDo",
        filters={
            "reference_type": "HD Ticket",
            "status": "Open",
            "allocated_to": ["in", list(away)],
        },
        pluck="reference_name",
        distinct=True,
    )
    for name in tickets:
        ticket = frappe.get_doc("HD Ticket", name)
        if ticket.status_category not in OPEN_CATEGORIES:
            continue
        assignees = _open_assignees(name)
        if not assignees or any(user not in away for user in assignees):
            continue  # someone working still has it
        try:
            to = _move(ticket, assignees, away)
        except Exception:
            frappe.log_error(title=f"Could not move ticket {name} from people on leave")
            continue
        moved.append({"ticket": name, "from": assignees, "to": to})
    return moved


def _open_assignees(ticket: str) -> list[str]:
    return frappe.get_all(
        "ToDo",
        filters={
            "reference_type": "HD Ticket",
            "reference_name": str(ticket),
            "status": "Open",
        },
        pluck="allocated_to",
    )


def _move(ticket, assignees: list[str], away: dict) -> str | None:
    """Give `ticket` to the next people in the chain instead of `assignees` (all away)."""
    from helpdesk.consts import ALERT_TICKET_TYPE
    from helpdesk.copilot import people

    first = assignees[0]
    until = away.get(first)
    for user in assignees:
        remove_assignment("HD Ticket", ticket.name, user, ignore_permissions=True)
    alert = ticket.get("ticket_type") == ALERT_TICKET_TYPE
    by_people = alert or bool(ticket.customer)
    if by_people:
        given = []
        found = None if alert else pick(ticket.customer)
        if found:
            given.append(found["user"])
        developer = people.for_ticket(ticket.customer, ticket.name)
        if not developer["no_developer"] and developer["user"] not in given + [None]:
            given.append(developer["user"])
        for user in given:
            add_assignment(
                {
                    "assign_to": [user],
                    "doctype": "HD Ticket",
                    "name": ticket.name,
                    "assigned_by": automation_user(),
                },
                ignore_permissions=True,
            )
    else:
        # the team's assignment rule, which only picks people working today
        from frappe.automation.doctype.assignment_rule.assignment_rule import apply

        apply(frappe.get_doc("HD Ticket", ticket.name))
        given = _open_assignees(ticket.name)[:1]
    to = given[0] if given else None
    if not ticket.get("custom_away_assignee"):
        frappe.db.set_value(
            "HD Ticket",
            ticket.name,
            {"custom_away_assignee": first, "custom_moved_on": now_datetime()},
            update_modified=False,
        )
    why = _("{0} is on leave until {1}").format(
        get_fullname(first), formatdate(until, "EEE d MMM")
    )
    if given:
        names = ", ".join(get_fullname(u) for u in given)
        _log(ticket.name, _("moved to {0}: {1}").format(names, why))
        chat_line(ticket.name, _("Moved to {0}: {1}.").format(names, why))
        from helpdesk.work_reminders import notify_users

        notify_users(
            given,
            "HD Ticket",
            ticket.name,
            _("Ticket #{0} from {1} moved to you while {2}: {3}").format(
                ticket.name, ticket.customer or _("no customer"), why, ticket.subject
            ),
            notification_type="New Ticket",
        )
    else:
        _log(ticket.name, _("unassigned: {0}, and nobody is free").format(why))
        chat_line(
            ticket.name, _("Unassigned: {0}, and nobody else is free.").format(why)
        )
    if by_people and people.waits_for_a_choice(
        frappe.get_doc("HD Ticket", ticket.name)
    ):
        # no owner or backup (or, for an alert, nobody in Infrastructure): the coordinators choose
        people.tell_coordinators(ticket.name)
    return to


def give_back(day=None) -> list[str]:
    """Tickets moved away from someone on leave go back to them once they work again, if
    nobody worked on the ticket since; otherwise they stay. Returns the tickets given back."""
    back = []
    for row in frappe.get_all(
        "HD Ticket",
        filters={"custom_away_assignee": ["is", "set"]},
        fields=["name", "status_category", "custom_away_assignee", "custom_moved_on"],
    ):
        person = row.custom_away_assignee
        if row.status_category in OPEN_CATEGORIES and person not in working_today(
            [person], day
        ):
            continue  # still away
        if row.status_category in OPEN_CATEGORIES and not worked_on_since(
            row.name, row.custom_moved_on
        ):
            for user in _open_assignees(row.name):
                remove_assignment("HD Ticket", row.name, user, ignore_permissions=True)
            add_assignment(
                {
                    "assign_to": [person],
                    "doctype": "HD Ticket",
                    "name": row.name,
                    "assigned_by": automation_user(),
                },
                ignore_permissions=True,
            )
            _log(
                row.name,
                _("given back to {0}, who is back").format(get_fullname(person)),
            )
            chat_line(
                row.name,
                _(
                    "Back with {0}: they are working again and nobody worked on it meanwhile."
                ).format(get_fullname(person)),
            )
            back.append(row.name)
        frappe.db.set_value(
            "HD Ticket",
            row.name,
            {"custom_away_assignee": None, "custom_moved_on": None},
            update_modified=False,
        )
    return back


def worked_on_since(ticket: str, since) -> bool:
    """Whether a person replied, commented or wrote in the ticket's chat since `since`."""
    if not since:
        return True
    bot = automation_user()
    # Copilot's own updates to the customer are sent as the automation user
    if frappe.db.exists(
        "Communication",
        {
            "reference_doctype": "HD Ticket",
            "reference_name": str(ticket),
            "sent_or_received": "Sent",
            "creation": [">", since],
            "owner": ["!=", bot],
        },
    ):
        return True
    if frappe.db.exists(
        "HD Ticket Comment",
        {
            "reference_ticket": str(ticket),
            "creation": [">", since],
            "commented_by": ["!=", bot],
        },
    ):
        return True
    chat = frappe.db.get_value("HDS Copilot Chat", {"ticket": str(ticket)})
    return bool(
        chat
        and frappe.db.exists(
            "HDS Copilot Chat Message",
            {"chat": chat, "direction": "In", "creation": [">", since]},
        )
    )


def _log(ticket: str, action: str):
    from helpdesk.helpdesk.doctype.hd_ticket_activity.hd_ticket_activity import (
        log_ticket_activity,
    )

    activity = log_ticket_activity(ticket, action)
    activity.db_set("owner", automation_user(), update_modified=False)
