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
            # a Messages chat is its front desk's, not the customer's coordinators'
            "custom_section": ["!=", "Messages"],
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
    """The open tickets of people on leave today move on (the review of 30 Nov 2026).

    A customer's ticket or an alert moves per side: the ticket owner or backup TBO AI gave it to
    goes to whichever of the two is working, the developer TBO AI gave it to goes to the next
    developer (an alert: the next in Infrastructure), and the other side keeps it meanwhile.
    Someone a person assigned moves only when everyone on the ticket is away, as does any other
    ticket (to the team's rule). When nobody is free, the coordinators choose. Each move is
    noted per person (`give_back`). Returns [{"ticket", "from", "to"}]."""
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
        everyone_away = all(user in away for user in assignees)
        sides = _sides(ticket) if _by_people(ticket) else None
        leaving = [
            user
            for user in assignees
            if user in away and (everyone_away or user in (sides or {}))
        ]
        if not leaving:
            continue  # someone working still has it
        try:
            to = _move(ticket, leaving, away, sides)
        except Exception:
            frappe.log_error(title=f"Could not move ticket {name} from people on leave")
            continue
        moved.append({"ticket": name, "from": leaving, "to": to})
    return moved


def _by_people(ticket) -> bool:
    """A customer's ticket or an alert: Copilot People and the customer's owners name who takes
    it, never the team's rule. A Messages chat stays with its front desk's team rule."""
    from helpdesk.consts import ALERT_TICKET_TYPE

    if ticket.get("custom_section") == "Messages":
        return False
    return ticket.get("ticket_type") == ALERT_TICKET_TYPE or bool(ticket.customer)


def _sides(ticket) -> dict[str, str]:
    """{user: "owner" or "developer"} for the people TBO AI gave the ticket to: "owner" for the
    customer's ticket owner and backup, "developer" for the rest (an alert's Infrastructure)."""
    from helpdesk.consts import ALERT_TICKET_TYPE

    given = frappe.get_all(
        "ToDo",
        filters={
            "reference_type": "HD Ticket",
            "reference_name": str(ticket.name),
            "status": "Open",
            "assigned_by": automation_user(),
        },
        pluck="allocated_to",
    )
    owners = set()
    if ticket.customer and ticket.get("ticket_type") != ALERT_TICKET_TYPE:
        owners = set(
            frappe.db.get_value(
                "HD Customer", ticket.customer, ["ticket_owner", "backup_ticket_owner"]
            )
            or ()
        )
    return {user: "owner" if user in owners else "developer" for user in given}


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


def _move(ticket, leaving: list[str], away: dict, sides: dict | None) -> str | None:
    """Give `ticket` to the next people instead of `leaving` (on leave); `sides`: the ticket's
    sides (`_sides`) when Copilot People names who takes it, else None (the team's rule). Notes
    each move per person. Returns the first person given it, or None."""
    from helpdesk.consts import ALERT_TICKET_TYPE
    from helpdesk.copilot import people

    for user in leaving:
        remove_assignment("HD Ticket", ticket.name, user, ignore_permissions=True)
    kept = _open_assignees(ticket.name)
    given = {user: [] for user in leaving}
    if sides is None:
        # the team's assignment rule, which only picks people working today
        from frappe.automation.doctype.assignment_rule.assignment_rule import apply

        apply(frappe.get_doc("HD Ticket", ticket.name))
        given[leaving[0]] = [u for u in _open_assignees(ticket.name) if u not in kept][
            :1
        ]
    else:
        alert = ticket.get("ticket_type") == ALERT_TICKET_TYPE
        # someone a person assigned (moving only with everyone away) wants both sides back
        wants = {
            user: [sides[user]] if user in sides else ["owner", "developer"]
            for user in leaving
        }
        stand_in = {}
        if not alert and any("owner" in w for w in wants.values()):
            found = pick(ticket.customer)
            stand_in["owner"] = found["user"] if found else None
        if any("developer" in w for w in wants.values()):
            found = people.for_ticket(ticket.customer, ticket.name)
            stand_in["developer"] = None if found["no_developer"] else found["user"]
        taken = set(kept)
        for side, user in stand_in.items():
            if not user or user in taken:
                continue
            taken.add(user)
            first = next(u for u in leaving if side in wants[u])
            given[first].append(user)
            add_assignment(
                {
                    "assign_to": [user],
                    "doctype": "HD Ticket",
                    "name": ticket.name,
                    "assigned_by": automation_user(),
                },
                ignore_permissions=True,
            )
    _note_moves(ticket.name, given)
    for user in leaving:
        _say_moved(ticket, user, given[user], away.get(user))
    if sides is not None and people.waits_for_a_choice(
        frappe.get_doc("HD Ticket", ticket.name)
    ):
        # no owner or backup (or, for an alert, nobody in Infrastructure): the coordinators choose
        people.tell_coordinators(ticket.name)
    return next((u for user in leaving for u in given[user]), None)


def _say_moved(ticket, person: str, given: list[str], until):
    """The activity line, the chat line and the stand-ins' notice for one person's move."""
    why = _("{0} is on leave until {1}").format(
        get_fullname(person), formatdate(until, "EEE d MMM")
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
        return
    _log(ticket.name, _("unassigned: {0}, and nobody is free").format(why))
    holders = _open_assignees(ticket.name)
    if holders:
        chat_line(
            ticket.name,
            _(
                "Unassigned: {0}, and nobody is free to stand in; it stays with {1}."
            ).format(why, ", ".join(get_fullname(u) for u in holders)),
        )
    else:
        chat_line(
            ticket.name, _("Unassigned: {0}, and nobody else is free.").format(why)
        )


def _moves(row) -> list[dict]:
    """The ticket's moves still to undo: [{"from", "to": people given it instead, or None for
    a move noted before 30 Nov 2026 (everyone on it), "at"}]."""
    import json

    moves = json.loads(row.get("custom_away_moves") or "[]")
    if not moves and row.get("custom_away_assignee"):
        moves = [
            {
                "from": row.custom_away_assignee,
                "to": None,
                "at": str(row.custom_moved_on or ""),
            }
        ]
    return moves


def _note_moves(ticket: str, given: dict[str, list[str]]):
    """Note who moved off `ticket` and who was given it instead (`given`), for `give_back`."""
    row = frappe.db.get_value(
        "HD Ticket",
        ticket,
        ["custom_away_assignee", "custom_moved_on", "custom_away_moves"],
        as_dict=True,
    )
    at = str(now_datetime())
    moves = [m for m in _moves(row) if m["from"] not in given]
    for person, to in given.items():
        earlier = next((m for m in _moves(row) if m["from"] == person), None)
        if earlier and earlier["to"] is not None:
            to = list(dict.fromkeys(earlier["to"] + to))
        moves.append({"from": person, "to": to, "at": at})
    _set_moves(ticket, moves)


def _set_moves(ticket: str, moves: list[dict]):
    import json

    frappe.db.set_value(
        "HD Ticket",
        ticket,
        {
            # who moved off first, shown on the ticket
            "custom_away_assignee": moves[0]["from"] if moves else None,
            "custom_moved_on": (moves[0]["at"] or None) if moves else None,
            "custom_away_moves": json.dumps(moves) if moves else None,
        },
        update_modified=False,
    )


def give_back(day=None) -> list[str]:
    """Each person moved off a ticket while on leave gets it back once they work again, if the
    people it was given to in their place, still on it, didn't work on it meanwhile; only those
    stand-ins are taken off, the other side keeps it. Work by the other side, or by someone a
    person added since (who keeps it too), doesn't keep it from them. Otherwise it stays with
    the stand-ins. Returns the tickets given back."""
    back = []
    for row in frappe.get_all(
        "HD Ticket",
        filters={"custom_away_assignee": ["is", "set"]},
        fields=[
            "name",
            "status_category",
            "custom_away_assignee",
            "custom_moved_on",
            "custom_away_moves",
        ],
    ):
        moves = _moves(row)
        if row.status_category not in OPEN_CATEGORIES:
            _set_moves(row.name, [])
            continue
        working = working_today([m["from"] for m in moves], day)
        by_person = {m["from"]: m for m in moves}
        stood_in = {u for m in moves for u in (m["to"] or [])}
        ended, returned = set(), False
        # the people first moved off come before their stand-ins' own moves
        for move in sorted(moves, key=lambda m: m["from"] in stood_in):
            person = move["from"]
            if person in ended or person not in working:
                continue  # covered by a return already, or still away
            chain = _chain(move, by_person)
            ended.add(person)
            if _give_back_one(row.name, move, chain):
                returned = True
                # the stand-ins' own moves end with the person they stood in for back
                ended |= set(chain)
        _set_moves(row.name, [m for m in moves if m["from"] not in ended])
        if returned:
            back.append(row.name)
    return back


def _chain(move: dict, by_person: dict) -> list[str]:
    """Everyone standing in for `move`'s person, through every link: the people given it in their
    place, then the people given it in a stand-in's place while that stand-in was away, and so
    on (CodeRabbit on PR #380: A moved to B, B to C; A back must end C's cover too)."""
    chain, queue = [], list(move["to"] or [])
    while queue:
        user = queue.pop(0)
        if user == move["from"] or user in chain:
            continue
        chain.append(user)
        queue += (by_person.get(user) or {}).get("to") or []
    return chain


def _give_back_one(ticket: str, move: dict, chain: list[str]) -> bool:
    """Give `ticket` back to the person of `move`, unless its stand-ins still on it (`chain`:
    through every link) worked on it since the move (CodeRabbit on PR #380: the other side's
    later stand-in kept the owner away). Those stand-ins are taken off; the other side keeps it.
    Whether it went back."""
    person = move["from"]
    current = _open_assignees(ticket)
    if move["to"] is None:  # noted before 30 Nov 2026: it was everyone's
        since_on = None
        stand_ins = [u for u in current if u != person]
    else:
        stand_ins = [u for u in chain if u in current and u != person]
        since_on = stand_ins
    if worked_on_since(ticket, move["at"], by=since_on):
        return False
    for user in stand_ins:
        remove_assignment("HD Ticket", ticket, user, ignore_permissions=True)
    if person not in current:
        add_assignment(
            {
                "assign_to": [person],
                "doctype": "HD Ticket",
                "name": ticket,
                "assigned_by": automation_user(),
            },
            ignore_permissions=True,
        )
    _log(ticket, _("given back to {0}, who is back").format(get_fullname(person)))
    chat_line(
        ticket,
        _(
            "Back with {0}: they are working again and nobody worked on it meanwhile."
        ).format(get_fullname(person)),
    )
    return True


def worked_on_since(ticket: str, since, by: list[str] | None = None) -> bool:
    """Whether a person replied, commented or wrote in the ticket's chat since `since`; `by`:
    only those people (none: nobody did)."""
    if not since:
        return True
    if by is not None and not by:
        return False
    bot = automation_user()
    people_filter = ["in", by] if by is not None else ["!=", bot]
    # Copilot's own updates to the customer are sent as the automation user
    if frappe.db.exists(
        "Communication",
        {
            "reference_doctype": "HD Ticket",
            "reference_name": str(ticket),
            "sent_or_received": "Sent",
            "creation": [">", since],
            "owner": people_filter,
        },
    ):
        return True
    if frappe.db.exists(
        "HD Ticket Comment",
        {
            "reference_ticket": str(ticket),
            "creation": [">", since],
            "commented_by": people_filter,
        },
    ):
        return True
    chat = frappe.db.get_value("HDS Copilot Chat", {"ticket": str(ticket)})
    message = {"chat": chat, "direction": "In", "creation": [">", since]}
    if by is not None:
        message["user"] = ["in", by]
    return bool(chat and frappe.db.exists("HDS Copilot Chat Message", message))


def _log(ticket: str, action: str):
    from helpdesk.helpdesk.doctype.hd_ticket_activity.hd_ticket_activity import (
        log_ticket_activity,
    )

    activity = log_ticket_activity(ticket, action)
    activity.db_set("owner", automation_user(), update_modified=False)
