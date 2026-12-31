"""Meetings: Teams meetings scheduled from a ticket or a task (see helpdesk.teams_meetings),
and the team's own meetings on the Meetings page, with their minutes (docs/meetings.md)."""

import json
import re
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.query_builder import Case
from frappe.query_builder.functions import Count, IfNull
from frappe.utils import (
    add_days,
    add_to_date,
    cint,
    flt,
    format_date,
    format_datetime,
    get_datetime,
    getdate,
    now_datetime,
    nowdate,
)

from helpdesk import country_time, meeting_ai_minutes, teams_meetings
from helpdesk.company_roles import require_record
from helpdesk.divisions import can_see_division
from helpdesk.helpdesk.doctype.hd_meeting.hd_meeting import (
    ACCEPTED,
    APPROVED,
    ASSIGNED,
    CANCELLED,
    COMPLETED,
    IN_PROGRESS,
    MAX_DURATION,
    MEETING_GAP,
    MIN_DURATION,
    PENDING,
    REFERENCE_DOCTYPES,
    REJECTED,
    REQUESTED,
    SCHEDULED,
    START_EARLY,
    is_attending,
    is_unanswered,
    people_in_meetings,
    timing,
)
from helpdesk.utils import (
    agent_only,
    is_chat_placeholder_email,
    report_brand,
    send_report_pdf,
)
from helpdesk.work_reminders import _assignees

PAST_MEETINGS = 5
MAX_SUGGESTIONS = 10
MINUTES = "HD Meeting Minutes"
# the meetings read for the client names added by hand (Other clients)
OTHER_CLIENT_ROWS = 2000
MANAGER_ROLES = {"Agent Manager", "System Manager"}
# sees every meeting and its minutes, and does all the organizer does (docs/meetings.md)
MEETINGS_ADMIN_ROLE = "Meetings Admin"
# the Meetings page: its cards, and the list under them a page at a time
# previous: before today; no_mom: held (or due to be) with no minutes written yet;
# approvals: waiting for my approval (the sidebar's Approvals opens it)
BOARD_VIEWS = (
    "all",
    "today",
    "upcoming",
    "previous",
    "completed",
    "no_mom",
    "cancelled",
    "approvals",
)
BOARD_SORTS = ("date_asc", "date_desc", "client", "type")
BOARD_PAGE = 50
# how far behind now a new meeting may start: the form opens on the minute, and takes a
# moment to fill in
PAST_GRACE = 15
# the most minutes one "Download all MOMs" PDF holds
MAX_MINUTES_EXPORT = 200
MAX_CLIENTS = 200
MAX_PICKS = 8
# addresses that can never receive an invitation (RFC 2606 test names, chat stand-ins)
UNDELIVERABLE_DOMAINS = ("example.com", "example.org", "example.net", "localhost")
UNDELIVERABLE_SUFFIXES = (".test", ".invalid", ".localhost")


@frappe.whitelist()
@agent_only
def get_meetings(reference_doctype: str, reference_name: str | int) -> dict:
    """Upcoming meetings first, then the last few past or cancelled ones."""
    reference = _reference(reference_doctype, reference_name)
    rows = frappe.get_all(
        "HD Meeting",
        filters={
            "reference_doctype": reference.doctype,
            "reference_name": str(reference.name),
        },
        fields=[
            "name",
            "subject",
            "starts_on",
            "ends_on",
            "status",
            "join_url",
            "organizer",
            "scheduled_by",
        ],
        order_by="starts_on asc",
    )
    now = now_datetime()
    upcoming = [
        r
        for r in rows
        if r.status == IN_PROGRESS
        or (r.status == SCHEDULED and get_datetime(r.ends_on) >= now)
    ]
    earlier = [r for r in rows if r not in upcoming][-PAST_MEETINGS:][::-1]
    for row in upcoming + earlier:
        replies = frappe.get_all(
            "HD Meeting Attendee",
            filters={"parent": row.name, "parenttype": "HD Meeting"},
            pluck="response",
        )
        row["attendee_count"] = len(replies)
        row["accepted"] = replies.count("Accepted")
        row["declined"] = replies.count("Declined")
        row["can_cancel"] = can_cancel_meeting(row)
    return {
        "enabled": teams_meetings.is_enabled(),
        "upcoming": upcoming,
        "earlier": earlier,
    }


@frappe.whitelist()
@agent_only
def meetings_enabled() -> bool:
    """Whether to offer Schedule meeting (the ticket header asks before showing its button)."""
    return teams_meetings.is_enabled()


@frappe.whitelist()
@agent_only
def get_meeting_defaults(reference_doctype: str, reference_name: str | int) -> dict:
    """Subject, attendees and length to start the Schedule meeting dialog with."""
    reference = _reference(reference_doctype, reference_name)
    settings = teams_meetings.get_settings()
    attendees = _default_attendees(reference)
    invited = {a["email"] for a in attendees}
    return {
        "subject": _default_subject(reference),
        "attendees": attendees,
        "suggestions": [
            s for s in _suggestions(reference) if s["email"] not in invited
        ][:MAX_SUGGESTIONS],
        "duration": cint(settings.default_duration) or 30,
        "organizer": teams_meetings.organizer_mailbox(),
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def schedule_meeting(
    reference_doctype: str,
    reference_name: str | int,
    subject: str,
    starts_on: str,
    duration: int | str,
    attendees: str | list,
    agenda: str | None = None,
    time_zone: str | None = None,
) -> dict:
    """Creates the Teams meeting in Outlook (invitations go out) and records it.
    `starts_on` is the site's time; `time_zone` whose time it was picked in."""
    start = get_datetime(starts_on)
    _not_in_the_past(start)
    return _create_meeting(
        reference_doctype,
        reference_name,
        subject,
        start,
        duration,
        attendees,
        agenda,
        time_zone,
    )


@frappe.whitelist(methods=["POST"])
@agent_only
def start_meeting_now(
    reference_doctype: str,
    reference_name: str | int,
    attendees: str | list,
    duration: int | str = 30,
    subject: str | None = None,
) -> dict:
    """Meet now: a Teams meeting from this minute, so the link can go to the customer straight away."""
    start = now_datetime().replace(second=0, microsecond=0)
    return _create_meeting(
        reference_doctype,
        reference_name,
        subject or "",
        start,
        duration,
        attendees,
        None,
    )


def _create_meeting(
    reference_doctype,
    reference_name,
    subject,
    start,
    duration,
    attendees,
    agenda,
    time_zone=None,
) -> dict:
    if not teams_meetings.is_enabled():
        frappe.throw(
            _(
                "Teams meetings are not set up. Ask an admin to fill in HD Meeting Settings."
            )
        )
    reference = _reference(reference_doctype, reference_name)
    minutes = cint(duration)
    if not MIN_DURATION <= minutes <= MAX_DURATION:
        frappe.throw(
            _("A meeting is {0} to {1} minutes long.").format(
                MIN_DURATION, MAX_DURATION
            )
        )

    meeting = frappe.get_doc(
        {
            "doctype": "HD Meeting",
            "subject": (subject or "").strip() or _default_subject(reference),
            "starts_on": start,
            "ends_on": add_to_date(start, minutes=minutes),
            "time_zone": country_time.checked(time_zone),
            "reference_doctype": reference.doctype,
            "reference_name": str(reference.name),
            # a task's meeting is for the task's project; a ticket has none
            "project": reference.get("project")
            if reference.doctype == "Task"
            else None,
            "organizer": teams_meetings.organizer_mailbox(),
            "scheduled_by": frappe.session.user,
            "agenda": (agenda or "").strip(),
            "attendees": [
                {"email": a.get("email"), "full_name": a.get("full_name")}
                for a in _parse_attendees(attendees)
            ],
        }
    )
    meeting.insert(ignore_permissions=True)
    try:
        meeting.schedule_in_teams()
    except teams_meetings.GraphError as e:
        frappe.throw(str(e), title=_("Meeting not created"))
    meeting.save(ignore_permissions=True)
    meeting.note_on_reference(
        _("Teams meeting scheduled for {0}: {1}. Join: {2}").format(
            meeting.when_label(), meeting.subject, meeting.join_url
        )
    )
    return {"name": meeting.name, "join_url": meeting.join_url}


@frappe.whitelist(methods=["POST"])
@agent_only
def cancel_meeting(meeting: str, reason: str | None = None) -> dict:
    """Cancels in Outlook (attendees are told) and marks the meeting cancelled, before
    it starts or while it runs; a completed one stays. The reason is required:
    everyone invited reads it."""
    doc = frappe.get_doc("HD Meeting", meeting)
    if doc.reference_doctype:
        _reference(doc.reference_doctype, doc.reference_name)
    if not can_change_meeting(doc):
        frappe.throw(
            _(
                "Only the person who scheduled it, an Agent Manager or a Meetings Admin can cancel this meeting."
            ),
            frappe.PermissionError,
        )
    require_record(doc, "edit")
    if doc.status not in (SCHEDULED, IN_PROGRESS):
        frappe.throw(_("A completed or cancelled meeting can't be cancelled."))
    reason = (reason or "").strip()
    if not reason:
        frappe.throw(_("Write why the meeting is cancelled."))
    try:
        doc.cancel_in_teams(reason)
    except teams_meetings.GraphError as e:
        frappe.throw(str(e), title=_("Meeting not cancelled"))
    doc.save(ignore_permissions=True)
    because = f" ({reason})" if reason else ""
    if doc.reference_doctype:
        doc.note_on_reference(
            _("Teams meeting on {0} cancelled: {1}").format(
                doc.when_label(), doc.subject
            )
            + because
        )
    else:
        me = frappe.session.user
        doc.notify_staff(
            lambda zone: _("Meeting on {0} cancelled: {1}").format(
                doc.when_label(zone), doc.subject
            )
            + because,
            skip_user=me,
            deliver=False,
        )
        doc.email_attendees(
            lambda zone: _("Meeting cancelled: {0} on {1}").format(
                doc.subject, doc.when_label(zone)
            ),
            _("{0} cancelled this meeting.").format(frappe.utils.get_fullname(me)),
            skip_user=me,
        )
    return {"name": doc.name, "status": CANCELLED}


@frappe.whitelist(methods=["POST"])
@agent_only
def delete_meeting(meeting: str) -> dict:
    """Whoever scheduled it deletes a meeting that hasn't started; a Meetings Admin
    deletes any meeting, its minutes with it (`can_delete_meeting`). A meeting still to
    happen or under way is cancelled in Outlook first if it is a Teams one (attendees
    are told there) and its people are emailed; a completed or cancelled one is removed
    quietly. Tasks given from its action items stay. Follow-ups of it no longer follow
    anything."""
    doc = frappe.get_doc("HD Meeting", meeting)
    if doc.reference_doctype:
        _reference(doc.reference_doctype, doc.reference_name)
    if not _may_delete(doc):
        frappe.throw(
            _(
                "Only the person who scheduled it or a Meetings Admin can delete this meeting."
            ),
            frappe.PermissionError,
        )
    require_record(doc, "delete")
    if not can_delete_meeting(doc):
        frappe.throw(
            _(
                "A meeting that has started can't be deleted: cancel it instead, or ask a Meetings Admin."
            )
        )
    me = frappe.session.user
    # its people still expect it: tell them it is gone
    live = doc.status in (SCHEDULED, IN_PROGRESS)
    if live and doc.external_id:
        try:
            teams_meetings.cancel_event(doc, _("The meeting was deleted."))
        except teams_meetings.GraphError as e:
            frappe.throw(str(e), title=_("Meeting not deleted"))
    doc.withdraw_approval_request(_("The meeting was deleted."))

    def message(zone=None):
        return _("Meeting on {0} deleted: {1}").format(
            doc.when_label(zone), doc.subject
        )

    if doc.reference_doctype:
        doc.note_on_reference(message())
        if live:
            # the note opens the ticket or task; an internal meeting's would open nothing
            doc.notify_staff(message, skip_user=me, deliver=False)
    if live:
        doc.email_attendees(
            lambda zone: _("Meeting deleted: {0} on {1}").format(
                doc.subject, doc.when_label(zone)
            ),
            _("{0} deleted this meeting.").format(frappe.utils.get_fullname(me)),
            skip_user=me,
        )
    frappe.db.set_value(
        "HD Meeting",
        {"parent_meeting": doc.name},
        "parent_meeting",
        None,
        update_modified=False,
    )
    # the notes about it (invited, reminders) would open a meeting that is gone
    frappe.db.delete(
        "HD Notification",
        {"reference_doctype": doc.doctype, "reference_name": doc.name},
    )
    # its minutes go with it; the tasks given from their action items stay
    for minutes in frappe.get_all(MINUTES, filters={"meeting": doc.name}, pluck="name"):
        frappe.delete_doc(MINUTES, minutes, ignore_permissions=True, force=True)
    # its timesheets would keep hours for a meeting that is gone (and block the delete)
    doc.cancel_timesheets()
    frappe.delete_doc("HD Meeting", doc.name, ignore_permissions=True)
    return {"name": doc.name, "deleted": True, "told": live}


@frappe.whitelist()
@agent_only
def get_meeting_people(
    starts_on: str, ends_on: str, meeting: str | None = None
) -> list[dict]:
    """The active employees to invite to a meeting at this time; `busy` is the meeting
    one is already in then (they can't be added). `meeting` is one being changed.
    `time_zone` is their profile's (else the site's), whose time they are told it in."""
    start, end = _meeting_times(starts_on, ends_on)
    busy = people_in_meetings(start, end, exclude=meeting)
    return [
        {
            **person,
            "time_zone": country_time.listed(person.time_zone),
            "busy": busy.get((person.email or "").lower()),
        }
        for person in _active_employees()
    ]


@frappe.whitelist(methods=["POST"])
@agent_only
def schedule_team_meeting(
    subject: str,
    starts_on: str,
    ends_on: str,
    attendees: str | list,
    meeting_type: str | None = None,
    agenda: str | None = None,
    teams_link: int | str = 0,
    requested: str | list | None = None,
    client: str | None = None,
    customer: str | None = None,
    lead: str | None = None,
    parent_meeting: str | None = None,
    meeting_link: str | None = None,
    branch: str | None = None,
    project: str | None = None,
    time_zone: str | None = None,
    attendee_time_zones: str | dict | None = None,
) -> dict:
    """An internal meeting, about no ticket or task, with active employees who are
    free then: `attendees` are assigned to it, `requested` are asked and accept or
    decline. Each is told which. With `teams_link` Outlook also sends the
    invitations with a Teams link; otherwise `meeting_link` (a Google Meet or Zoom
    link, say) is the link the emails, reminders and the meeting give to join.

    The client is a `customer`, a `lead`, or a `client` name typed in. A meeting that
    follows up `parent_meeting` takes that meeting's action items as its agenda when
    none is written; any other needs an agenda. A type with branches needs the
    `branch`; the type's (or branch's) approver is asked to approve it, and it can't
    start until they do. Every team meeting is for a `project`, which its timesheets
    and the tasks from its minutes take.

    `starts_on` and `ends_on` are the site's time, `time_zone` whose time they were
    picked in. Everyone is told the time in their own country: their profile's time
    zone, or the one in `attendee_time_zones` ({user: time zone})."""
    values, people, asked = _team_meeting_values(
        subject,
        starts_on,
        ends_on,
        attendees,
        requested,
        meeting_type,
        agenda,
        client,
        customer,
        lead,
        parent_meeting,
        project,
    )
    _not_in_the_past(values["starts_on"])
    branch, approver = _approval_route(meeting_type, branch)
    values["branch"] = branch
    _set_time_zones(values, people, time_zone, attendee_time_zones)
    teams = bool(cint(teams_link))
    link = None if teams else _meeting_link(meeting_link)
    if teams and not teams_meetings.is_enabled():
        frappe.throw(
            _(
                "Teams meetings are not set up. Ask an admin to fill in HD Meeting Settings."
            )
        )

    me = frappe.session.user
    meeting = frappe.get_doc(
        {
            "doctype": "HD Meeting",
            **values,
            "organizer": teams_meetings.organizer_mailbox()
            if teams
            else frappe.db.get_value("User", me, "email"),
            "scheduled_by": me,
            "join_url": link,
        }
    )
    ask = meeting.require_approval(approver)
    meeting.insert(ignore_permissions=True)
    if teams:
        try:
            meeting.schedule_in_teams()
        except teams_meetings.GraphError as e:
            frappe.throw(str(e), title=_("Meeting not created"))
        meeting.save(ignore_permissions=True)
    # the approver first: their mail goes out before the invitations
    if ask:
        meeting.ask_approval()
    _tell_invited(meeting, people, asked)
    return {"name": meeting.name, "join_url": meeting.join_url}


@frappe.whitelist(methods=["POST"])
@agent_only
def update_team_meeting(
    meeting: str,
    subject: str,
    starts_on: str,
    ends_on: str,
    attendees: str | list,
    meeting_type: str | None = None,
    agenda: str | None = None,
    requested: str | list | None = None,
    client: str | None = None,
    customer: str | None = None,
    lead: str | None = None,
    parent_meeting: str | None = None,
    meeting_link: str | None = None,
    branch: str | None = None,
    project: str | None = None,
    time_zone: str | None = None,
    attendee_time_zones: str | dict | None = None,
) -> dict:
    """The organizer changes a team meeting that hasn't started, as it was scheduled
    (schedule_team_meeting). People added are invited, people removed are told, and
    the others hear of a new time or new details; a Teams meeting is changed in
    Outlook, which sends the attendees the update, and keeps its Teams link. A new
    time, type or branch asks the approver again (the new one, if it changed). Without
    a `project` it keeps its own; one scheduled before projects were asked for must
    pick one. Without the time zones it keeps those too."""
    doc = _changeable(meeting)
    require_record(doc, "edit")
    if doc.status != SCHEDULED:
        frappe.throw(_("Only a meeting that hasn't started can be changed."))
    if doc.reference_doctype:
        frappe.throw(_("A meeting about a ticket or task is changed from it."))
    values, people, asked = _team_meeting_values(
        subject,
        starts_on,
        ends_on,
        attendees,
        requested,
        meeting_type,
        agenda,
        client,
        customer,
        lead,
        parent_meeting,
        project or doc.project,
        exclude=doc.name,
        own_project=doc.project,
    )
    branch, approver = _approval_route(meeting_type, branch)
    values["branch"] = branch
    _set_time_zones(
        values, people, time_zone or doc.time_zone, attendee_time_zones or {}
    )
    if not doc.external_id:
        values["join_url"] = _meeting_link(meeting_link)
    before = {a.email: a for a in doc.attendees}
    moved = get_datetime(values["starts_on"]) != get_datetime(doc.starts_on) or (
        get_datetime(values["ends_on"]) != get_datetime(doc.ends_on)
    )
    # a meeting late to start keeps its start when only its details (or end) change
    if get_datetime(values["starts_on"]) != get_datetime(doc.starts_on):
        _not_in_the_past(values["starts_on"])
    details_changed = moved or any(
        (values[key] or None) != (doc.get(key) or None)
        for key in (
            "subject",
            "meeting_type",
            "agenda",
            "client",
            "customer",
            "lead",
            "join_url",
            "branch",
            "project",
        )
        if key in values
    )
    # the approver approved this time, type and branch: another asks them again
    reroute = (
        moved
        or (approver or None) != (doc.approver or None)
        or any(
            (values[key] or None) != (doc.get(key) or None)
            for key in ("meeting_type", "branch")
        )
    )
    for row in values["attendees"]:
        kept = before.get(row["email"])
        # whoever stays keeps the minutes the organizer let them view
        if kept:
            row["can_view_minutes"] = kept.can_view_minutes
            if attendee_time_zones is None:
                row["time_zone"] = kept.time_zone
        # a requested person keeps their answer while they stay requested
        if kept and kept.role == row["role"]:
            row["response"] = kept.response
    doc.update({k: v for k, v in values.items() if k != "attendees"})
    doc.set("attendees", values["attendees"])
    ask = doc.require_approval(approver) if reroute else False
    if reroute and not ask:
        # no approval needed any more (or the approver scheduled it): their request goes
        doc.withdraw_approval_request(_("This meeting no longer needs your approval."))
    if moved:
        doc.reset_reminders()
    if doc.external_id:
        try:
            teams_meetings.update_event(doc)
        except teams_meetings.GraphError as e:
            frappe.throw(str(e), title=_("Meeting not changed"))
    doc.save(ignore_permissions=True)
    # the approver first: their mail goes out before the people's
    if ask:
        doc.ask_approval()

    now = {a.email: a.role for a in doc.attendees}
    new_people = [
        p
        for p in people
        if (email := (p.email or "").lower()) not in before
        or before[email].role != now[email]
    ]
    _tell_invited(
        doc, new_people, [u for u in asked if u in {p.user for p in new_people}]
    )
    who = frappe.utils.get_fullname(frappe.session.user)
    removed = [email for email in before if email not in now]
    if removed:

        def removed_text(zone):
            return _("{0} removed you from the meeting on {1}: {2}").format(
                who, doc.when_label(zone), doc.subject
            )

        _notify_emails(doc, removed, removed_text)
        doc.email_attendees(
            _("Removed from meeting: {0}").format(doc.subject),
            removed_text,
            emails=removed,
        )
    told = {(p.email or "").lower() for p in new_people}
    stayed = [email for email in now if email not in told and email in before]
    if stayed and details_changed:

        def changed_text(zone):
            return (
                _("{0} moved the meeting to {1}: {2}")
                if moved
                else _("{0} changed the meeting on {1}: {2}")
            ).format(who, doc.when_label(zone), doc.subject)

        _notify_emails(doc, stayed, changed_text)
        doc.email_attendees(
            lambda zone: _("Meeting changed: {0} on {1}").format(
                doc.subject, doc.when_label(zone)
            ),
            changed_text,
            emails=stayed,
        )
    return _meeting_detail(doc)


def _team_meeting_values(
    subject,
    starts_on,
    ends_on,
    attendees,
    requested,
    meeting_type,
    agenda,
    client,
    customer,
    lead,
    parent_meeting,
    project,
    exclude: str | None = None,
    own_project: str | None = None,
) -> tuple[dict, list[dict], list[str]]:
    """A team meeting's fields, checked: (values, the people invited, the users only
    requested). `exclude` is the meeting being changed, which keeps no one busy, and
    `own_project` its project, kept even once that project has closed."""
    # any time, a past one too (a meeting already held, to record with its minutes)
    start, end = _meeting_times(starts_on, ends_on)
    subject = (subject or "").strip()
    if not subject:
        frappe.throw(_("Write what the meeting is for."))
    if not meeting_type:
        frappe.throw(_("Pick the meeting type."))
    if frappe.db.get_value("HD Meeting Type", meeting_type, "disabled") in (None, 1):
        frappe.throw(_("Pick a meeting type that is in use."))
    parent = _viewable(parent_meeting) if parent_meeting else None
    agenda = (agenda or "").strip() or (
        parent_agenda(parent.name) if parent and can_see_minutes(parent) else ""
    )
    if not agenda:
        frappe.throw(_("Write the agenda: what the meeting will go through."))
    if customer and not frappe.db.exists("HD Customer", customer):
        frappe.throw(_("Customer {0} was not found.").format(customer))
    if lead and not customer and not _can_see_lead(lead):
        frappe.throw(_("Lead {0} was not found.").format(lead))
    _check_meeting_project(project, own_project)
    assigned = _user_list(attendees)
    asked = [u for u in _user_list(requested) if u not in assigned]
    people = _invited_employees(assigned + asked, start, end, exclude)
    values = {
        "subject": subject,
        "meeting_type": meeting_type,
        "starts_on": start,
        "ends_on": end,
        "agenda": agenda,
        "customer": customer or None,
        "lead": None if customer else lead or None,
        "client": None if customer or lead else (client or "").strip() or None,
        "parent_meeting": parent_meeting or None,
        "project": project,
        "attendees": [
            {
                "email": (p.email or "").lower(),
                "full_name": p.full_name,
                "role": REQUESTED if p.user in asked else ASSIGNED,
            }
            for p in people
        ],
    }
    return values, people, asked


def _set_time_zones(values: dict, people: list[dict], time_zone, attendee_time_zones):
    """Whose time a team meeting was picked in, and the time zone picked for each person
    ({user: time zone}) where it isn't their profile's."""
    values["time_zone"] = country_time.checked(time_zone)
    picked = frappe.parse_json(attendee_time_zones or {})
    for person, row in zip(people, values["attendees"]):
        row["time_zone"] = country_time.checked(picked.get(person.user))


def _check_meeting_project(project: str | None, own_project: str | None = None):
    """A team meeting is for a project the organizer can see, and an open one, so its
    timesheets and the tasks from its minutes have a project (none reads as "No
    project"). A meeting being changed keeps its own project even once it closed."""
    if not project:
        frappe.throw(
            _("Pick the project the meeting is for: its timesheets and tasks go there.")
        )
    if not may_use_project(project):
        frappe.throw(_("Project {0} was not found.").format(project))
    if project != own_project and frappe.db.get_value(
        "Project", project, "status"
    ) not in (None, "", "Open"):
        frappe.throw(_("Pick an open project: {0} is closed.").format(project))


def may_use_project(project: str, user: str | None = None) -> bool:
    """A meeting (and its action items) can be for a project the user can see, or one
    they are a member of: someone whose role leaves Projects out still meets about
    the projects they work on."""
    user = user or frappe.session.user
    if not frappe.db.exists("Project", project):
        return False
    return frappe.has_permission("Project", "read", doc=project, user=user) or bool(
        frappe.db.exists(
            "Project User", {"parenttype": "Project", "parent": project, "user": user}
        )
    )


@frappe.whitelist()
@agent_only
def get_meeting_projects() -> list[dict]:
    """The projects a meeting and its action items can be for (`may_use_project`):
    those the user can see and those they are a member of, by name."""
    fields = ["name", "project_name", "customer", "status"]
    rows = frappe.get_list("Project", fields=fields, limit_page_length=0)
    seen = {row.name for row in rows}
    member_of = frappe.get_all(
        "Project User",
        filters={"parenttype": "Project", "user": frappe.session.user},
        pluck="parent",
    )
    extra = [name for name in member_of if name not in seen]
    if extra:
        rows += frappe.get_all(
            "Project", filters={"name": ("in", extra)}, fields=fields
        )
    return sorted(rows, key=lambda row: (row.project_name or row.name).lower())


def _approval_route(meeting_type: str, branch: str | None):
    """(branch, approver) of a team meeting of `meeting_type` (HD Meeting Type's
    `approval_route`), after `_team_meeting_values` has checked the type."""
    return frappe.get_doc("HD Meeting Type", meeting_type).approval_route(branch)


def _meeting_link(link: str | None) -> str | None:
    """The link typed in to join the meeting (Google Meet, Zoom...), checked."""
    link = (link or "").strip()
    if not link:
        return None
    url = urlparse(link)
    if url.scheme not in ("http", "https") or "." not in url.netloc or " " in link:
        frappe.throw(_("The meeting link must be a web address starting with https://"))
    return link


def _tell_invited(meeting, people: list[dict], asked: list[str]):
    """Tells each of `people` they were assigned to the meeting, or asked to attend."""
    me = frappe.session.user
    who = frappe.utils.get_fullname(me)
    for role, users, message, subject_line in (
        (
            ASSIGNED,
            [p.user for p in people if p.user not in asked],
            lambda zone: _("{0} assigned you to a meeting on {1}: {2}").format(
                who, meeting.when_label(zone), meeting.subject
            ),
            lambda zone: _("Meeting assigned: {0} on {1}").format(
                meeting.subject, meeting.when_label(zone)
            ),
        ),
        (
            REQUESTED,
            [p.user for p in people if p.user in asked],
            lambda zone: _(
                "{0} requested you to attend a meeting on {1}: {2}. Approve or reject it in TBO Support."
            ).format(who, meeting.when_label(zone), meeting.subject),
            lambda zone: _("Meeting request: {0} on {1}").format(
                meeting.subject, meeting.when_label(zone)
            ),
        ),
    ):
        if not users:
            continue
        meeting.notify([u for u in users if u != me], message)
        emails = {(p.email or "").lower() for p in people if p.user in users}
        meeting.email_attendees(
            subject_line,
            message,
            emails=[a.email for a in meeting.attendees if a.email in emails],
        )


def _notify_emails(meeting, emails: list[str], message):
    """A note in the panel for the staff among `emails`, but me."""
    users = frappe.get_all("User", filters={"email": ("in", emails)}, pluck="name")
    meeting.notify([u for u in users if u != frappe.session.user], message)


def _user_list(value) -> list[str]:
    users = value if isinstance(value, list) else json.loads(value or "[]")
    return list(dict.fromkeys(u for u in users if u))


def _not_in_the_past(start):
    """A meeting is scheduled from now on, never on a past date or an hour already gone;
    `PAST_GRACE` minutes behind is let through, as the form opens on the minute it is
    opened and takes a moment to fill in."""
    if get_datetime(start) < add_to_date(now_datetime(), minutes=-PAST_GRACE):
        frappe.throw(
            _(
                "A meeting can't be scheduled in the past. Pick a time from now on, today or a later date."
            ),
            title=_("Time already gone"),
        )


def _meeting_times(starts_on: str, ends_on: str):
    start, end = get_datetime(starts_on), get_datetime(ends_on)
    if not start or not end:
        frappe.throw(_("Pick when the meeting starts and ends."))
    minutes = (end - start).total_seconds() / 60
    if minutes <= 0:
        frappe.throw(_("The meeting must end after it starts."))
    if not MIN_DURATION <= minutes <= MAX_DURATION:
        frappe.throw(
            _("A meeting is {0} to {1} minutes long.").format(
                MIN_DURATION, MAX_DURATION
            )
        )
    return start, end


def _active_employees(users: list[str] | None = None) -> list[dict]:
    """Employees who can be invited: an active HD Agent with an enabled account."""
    agent = frappe.qb.DocType("HD Agent")
    account = frappe.qb.DocType("User")
    query = (
        frappe.qb.from_(agent)
        .join(account)
        .on(account.name == agent.user)
        .select(
            agent.user,
            agent.agent_name.as_("full_name"),
            account.email,
            account.user_image.as_("image"),
            account.time_zone,
        )
        .where((agent.is_active == 1) & (account.enabled == 1))
        .orderby(agent.agent_name)
    )
    if users is not None:
        query = query.where(agent.user.isin(users or [""]))
    return query.run(as_dict=True)


def _invited_employees(
    users: list[str], start, end, exclude: str | None = None
) -> list[dict]:
    """The people to invite: each an active employee who is free at that time,
    with MEETING_GAP minutes clear of their other meetings (not `exclude`, the
    meeting being changed)."""
    if not users:
        frappe.throw(_("Add at least one person."))
    people = _active_employees(users)
    missing = set(users) - {p.user for p in people}
    if missing:
        frappe.throw(
            _("Only active employees can be invited: {0}").format(
                ", ".join(sorted(missing))
            )
        )
    busy = people_in_meetings(start, end, exclude=exclude)
    clashing = [p for p in people if (p.email or "").lower() in busy]
    if clashing:
        frappe.throw(
            _(
                "In another meeting at that time, or within {0} minutes of it: {1}"
            ).format(
                MEETING_GAP,
                ", ".join(
                    f"{p.full_name} ({busy[p.email.lower()].subject})" for p in clashing
                ),
            ),
            title=_("Someone is busy"),
        )
    return people


@frappe.whitelist()
@agent_only
def get_meeting_types() -> dict:
    """The meeting types with their approver and branches (each with its approver), for
    the Meeting types page and the scheduling form; for whoever may edit types, the
    people who can approve (active employees)."""
    types = frappe.get_all(
        "HD Meeting Type",
        fields=["name", "default_duration", "description", "disabled", "approver"],
        order_by="disabled asc, name asc",
        limit=500,
    )
    branches = frappe.get_all(
        "HD Meeting Type Branch",
        filters={"parenttype": "HD Meeting Type"},
        fields=["parent", "branch", "approver"],
        order_by="idx asc",
        limit=5000,
    )
    names = _full_names(
        {t.approver for t in types if t.approver} | {b.approver for b in branches}
    )
    by_type: dict[str, list[dict]] = {}
    for b in branches:
        by_type.setdefault(b.parent, []).append(
            {
                "branch": b.branch,
                "approver": b.approver,
                "approver_name": names.get(b.approver) or b.approver,
            }
        )
    can_edit = frappe.has_permission("HD Meeting Type", "write")
    return {
        "types": [
            {
                **t,
                "approver_name": t.approver and (names.get(t.approver) or t.approver),
                "branches": by_type.get(t.name, []),
            }
            for t in types
        ],
        "can_edit": can_edit,
        "people": [
            {"user": p.user, "full_name": p.full_name} for p in _active_employees()
        ]
        if can_edit
        else [],
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def save_meeting_type(values: str | dict, name: str | None = None) -> dict:
    """Adds a meeting type, or changes `name`: its length, description, whether it is
    off, its approver and its branches. Role permissions decide who may (Agent
    Managers and System Managers)."""
    values = frappe.parse_json(values) or {}
    if name:
        doc = frappe.get_doc("HD Meeting Type", name)
    else:
        doc = frappe.new_doc("HD Meeting Type")
        doc.meeting_type = (values.get("meeting_type") or "").strip()
    doc.default_duration = cint(values.get("default_duration"))
    doc.description = (values.get("description") or "").strip()
    doc.disabled = cint(values.get("disabled"))
    doc.approver = values.get("approver") or None
    doc.set(
        "branches",
        [
            {"branch": b.get("branch"), "approver": b.get("approver")}
            for b in values.get("branches") or []
        ],
    )
    if name:
        doc.save()
    else:
        doc.insert()
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def test_connection() -> dict:
    """HD Meeting Settings button: proves the app can reach the organizer's calendar."""
    # only_for is skipped in tests, so check the role directly
    if "System Manager" not in frappe.get_roles():
        frappe.throw(
            _("Only System Managers can test the connection."), frappe.PermissionError
        )
    settings = teams_meetings.get_settings()
    if not settings.connected_app:
        frappe.throw(_("Choose the Microsoft App first and save."))
    # a test right after granting a permission must not reuse the old sign-in
    teams_meetings.forget_token()
    try:
        result = teams_meetings.check_connection(teams_meetings.organizer_mailbox())
        # recording and the AI MOM need two more permissions (docs/meeting-ai-minutes.md)
        if settings.get("ai_minutes"):
            result["missing_ai_permissions"] = teams_meetings.missing_ai_minutes_roles()
        return result
    except teams_meetings.GraphError as e:
        frappe.throw(str(e), title=_("Connection failed"))


def _reference(doctype: str, name):
    if doctype not in REFERENCE_DOCTYPES:
        frappe.throw(_("Meetings can be scheduled from tickets and tasks only."))
    doc = frappe.get_doc(doctype, str(name))
    doc.check_permission("read")
    return doc


def can_change_meeting(meeting) -> bool:
    """The organizer, a manager or a Meetings Admin: who may cancel, start and stop it."""
    user = frappe.session.user
    return meeting.scheduled_by == user or bool(
        ({*MANAGER_ROLES, MEETINGS_ADMIN_ROLE}) & set(frappe.get_roles(user))
    )


def is_meetings_admin(user: str | None = None) -> bool:
    return MEETINGS_ADMIN_ROLE in frappe.get_roles(user or frappe.session.user)


def can_cancel_meeting(meeting) -> bool:
    """Before it starts or while it runs, by whoever may change it; never once completed."""
    return meeting.status in (SCHEDULED, IN_PROGRESS) and can_change_meeting(meeting)


def _may_delete(meeting) -> bool:
    """Whoever scheduled it, and Meetings Admins (not other managers)."""
    user = frappe.session.user
    return (
        bool(meeting.scheduled_by) and meeting.scheduled_by == user
    ) or is_meetings_admin(user)


def can_delete_meeting(meeting) -> bool:
    """A Meetings Admin deletes any meeting, started, completed or cancelled too; whoever
    scheduled it only before it starts (once started they cancel it instead)."""
    if is_meetings_admin():
        return True
    return meeting.status == SCHEDULED and _may_delete(meeting)


def can_write_minutes(meeting) -> bool:
    """Whoever scheduled the meeting, and Meetings Admins: they write the minutes and
    say who else may view them (not the people in it, nor managers)."""
    user = frappe.session.user
    return (
        bool(meeting.scheduled_by) and meeting.scheduled_by == user
    ) or is_meetings_admin(user)


def can_see_minutes(meeting, people: list[dict] | None = None) -> bool:
    """Those who write them, everyone in the meeting (assigned, or requested and
    approved), and anyone else invited the organizer let view them
    (`can_view_minutes`). `people`: the meeting's people as `_people_of` gives them,
    for a board row, which has no attendees of its own."""
    if can_write_minutes(meeting):
        return True
    me = _my_email()
    rows = meeting.attendees if people is None else people
    return bool(me) and any(
        row.get("email") == me and (is_attending(row) or row.get("can_view_minutes"))
        for row in rows
    )


def _with_minutes_access(name: str, write: bool = False):
    doc = _viewable(name)
    if write and not can_write_minutes(doc):
        frappe.throw(
            _(
                "Only the person who scheduled this meeting or a Meetings Admin can write its minutes."
            ),
            frappe.PermissionError,
        )
    if not can_see_minutes(doc):
        frappe.throw(
            _("The person who scheduled this meeting hasn't let you view its minutes."),
            frappe.PermissionError,
        )
    return doc


def _default_subject(reference) -> str:
    if reference.doctype == "HD Ticket":
        return _("Ticket #{0}: {1}").format(reference.name, reference.subject)
    return reference.subject


def _default_attendees(reference) -> list[dict]:
    """The customer who raised the ticket (and its contact's email), the people
    assigned to it, and me; addresses that can't receive an invitation are left out."""
    emails = []
    if reference.doctype == "HD Ticket":
        emails.append(reference.raised_by)
        if reference.get("contact"):
            emails.append(frappe.db.get_value("Contact", reference.contact, "email_id"))
    emails += _assignees(reference.get("_assign"))
    emails.append(frappe.session.user)
    attendees, seen = [], set()
    for value in emails:
        email = (frappe.db.get_value("User", value, "email") or value or "").lower()
        if not email or email in seen or not is_deliverable(email):
            continue
        seen.add(email)
        attendees.append(
            {
                "email": email,
                "full_name": frappe.db.get_value("User", {"email": email}, "full_name")
                or "",
            }
        )
    return attendees


def _suggestions(reference) -> list[dict]:
    """People to add with one click: a task's project team first (internal calls),
    then the customer's contacts."""
    people = _project_team(reference) if reference.doctype == "Task" else []
    seen = {p["email"] for p in people}
    return people + [c for c in _customer_contacts(reference) if c["email"] not in seen]


def _project_team(task) -> list[dict]:
    """The project lead and members of the task's project, as active users."""
    if not task.get("project"):
        return []
    users = [frappe.db.get_value("Project", task.project, "project_lead")]
    users += frappe.get_all(
        "Project User",
        filters={"parenttype": "Project", "parent": task.project},
        pluck="user",
    )
    rows = frappe.get_all(
        "User",
        filters={"name": ("in", [u for u in users if u]), "enabled": 1},
        fields=["email", "full_name"],
    )
    team, seen = [], set()
    for row in sorted(rows, key=lambda r: (r.full_name or r.email or "").lower()):
        email = (row.email or "").lower()
        if (
            email
            and email not in seen
            and email != _my_email()
            and is_deliverable(email)
        ):
            seen.add(email)
            team.append({"email": email, "full_name": row.full_name or ""})
    return team


def _my_email() -> str:
    return _email_of(frappe.session.user)


def _email_of(user: str) -> str:
    return (frappe.db.get_value("User", user, "email") or "").lower()


def _customer_contacts(reference) -> list[dict]:
    """The customer's contacts with a usable email, primary first, to add with one click."""
    customer = reference.get("customer")
    if reference.doctype == "Task" and reference.get("project"):
        customer = frappe.db.get_value("Project", reference.project, "customer")
    if not customer or not frappe.db.exists("HD Customer", customer):
        return []
    doc = frappe.get_doc("HD Customer", customer)
    names = [row.contact_name for row in doc.contacts if row.contact_name]
    rows = (
        frappe.get_all(
            "Contact",
            filters={"name": ("in", names), "email_id": ("is", "set")},
            fields=["name", "full_name", "email_id"],
        )
        if names
        else []
    )
    rows.sort(
        key=lambda r: (r.name != doc.primary_contact, (r.full_name or "").lower())
    )
    contacts, seen = [], set()
    for row in rows:
        email = (row.email_id or "").strip().lower()
        if email and email not in seen and is_deliverable(email):
            seen.add(email)
            contacts.append({"email": email, "full_name": row.full_name or ""})
    return contacts


def is_deliverable(email: str) -> bool:
    """False for chat stand-ins and reserved test domains: an invitation there only bounces."""
    local, at, domain = (email or "").strip().rpartition("@")
    domain = domain.lower()
    if not (local and at and domain) or is_chat_placeholder_email(email):
        return False
    return domain not in UNDELIVERABLE_DOMAINS and not domain.endswith(
        UNDELIVERABLE_SUFFIXES
    )


def _parse_attendees(attendees) -> list[dict]:
    if isinstance(attendees, str):
        try:
            attendees = json.loads(attendees)
        except ValueError:
            attendees = [{"email": e} for e in attendees.replace(";", ",").split(",")]
    rows = []
    for item in attendees or []:
        if isinstance(item, str):
            item = {"email": item}
        if isinstance(item, dict) and (item.get("email") or "").strip():
            rows.append(item)
    return rows


# --- the Meetings page (docs/meetings.md) ---


def visible_meetings(Meeting, user: str):
    """The criterion for the meetings that are `user`'s own: those they scheduled, are
    invited to, or approve."""
    Attendee = frappe.qb.DocType("HD Meeting Attendee")
    email = (frappe.db.get_value("User", user, "email") or user).lower()
    invited = (
        frappe.qb.from_(Attendee)
        .select(Attendee.parent)
        .where(Attendee.parenttype == "HD Meeting")
        .where(Attendee.email == email)
    )
    return (
        (Meeting.scheduled_by == user)
        | (Meeting.approver == user)
        | Meeting.name.isin(invited)
    )


def _team_scope(team) -> bool:
    """Everyone's meetings instead of my own: for project leads, managers and Meetings
    Admins."""
    if not cint(team):
        return False
    if not sees_every_meeting(frappe.session.user):
        frappe.throw(
            _(
                "Only project leads, managers and Meetings Admins can see the team's meetings."
            ),
            frappe.PermissionError,
        )
    return True


@frappe.whitelist()
@agent_only
def get_meeting_board(
    view: str = "today",
    sort: str = "date_asc",
    client: str | None = None,
    meeting_type: str | None = None,
    search: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    team: int | str = 0,
    start: int | str = 0,
) -> dict:
    """The Meetings page: a count for each card, and a page of the meetings in `view`
    (today: today's, but the cancelled; upcoming: scheduled from tomorrow; completed;
    cancelled; approvals: waiting for my approval; all), filtered and in `sort`
    order (the page asks for the latest first). `type_counts`: the meetings of each
    type in `view` with the other filters, for the small type cards (every type in
    use, and a turned-off one that still has meetings)."""
    Meeting, mine, criteria, by_type, views = _board_criteria(
        view, sort, client, meeting_type, search, from_date, to_date, team
    )

    def where(query, extra=None, base=None):
        for criterion in [*(criteria if base is None else base), extra]:
            if criterion is not None:
                query = query.where(criterion)
        return query

    counts = {
        key: where(
            frappe.qb.from_(Meeting).select(Count(Meeting.name)), criterion
        ).run()[0][0]
        for key, criterion in views.items()
    }
    query = where(
        frappe.qb.from_(Meeting).select(
            Meeting.name,
            Meeting.subject,
            Meeting.meeting_type,
            Meeting.starts_on,
            Meeting.ends_on,
            Meeting.status,
            Meeting.client,
            Meeting.scheduled_by,
            Meeting.join_url,
            Meeting.reference_doctype,
            Meeting.reference_name,
            Meeting.ai_minutes_status,
            Meeting.branch,
            Meeting.approver,
            Meeting.approval_status,
            Meeting.started_at,
            Meeting.completed_at,
        ),
        views[view],
    )
    query = _board_order(query, Meeting, sort)
    offset = max(cint(start), 0)
    rows = query.limit(BOARD_PAGE + 1).offset(offset).run(as_dict=True)
    per_type = dict(
        where(
            frappe.qb.from_(Meeting)
            .select(Meeting.meeting_type, Count(Meeting.name))
            .where(Meeting.meeting_type.isnotnull())
            .groupby(Meeting.meeting_type),
            views[view],
            base=by_type,
        ).run()
    )
    types = frappe.get_all(
        "HD Meeting Type", fields=["name", "disabled"], order_by="name asc"
    )
    type_counts = [
        {"type": t.name, "count": per_type.get(t.name, 0)}
        for t in types
        if not t.disabled or per_type.get(t.name)
    ]
    clients = frappe.qb.from_(Meeting).select(Meeting.client).distinct()
    if mine is not None:
        clients = clients.where(mine)
    return {
        "meetings": _board_rows(rows[:BOARD_PAGE]),
        "has_more": len(rows) > BOARD_PAGE,
        "counts": counts,
        "type_counts": type_counts,
        "clients": clients.where(Meeting.client.isnotnull())
        .orderby(Meeting.client)
        .limit(MAX_CLIENTS)
        .run(pluck=True),
        "can_see_team": sees_every_meeting(frappe.session.user),
    }


def _board_criteria(view, sort, client, meeting_type, search, from_date, to_date, team):
    """The board's filters as query criteria: (HD Meeting, my own meetings' criterion
    or None for the team's, every filter, every filter but the type (for the type
    cards), and each view's own criterion)."""
    if view not in BOARD_VIEWS:
        frappe.throw(_("Unknown view: {0}").format(view))
    if sort not in BOARD_SORTS:
        frappe.throw(_("Unknown order: {0}").format(sort))
    team = _team_scope(team)
    Meeting = frappe.qb.DocType("HD Meeting")
    mine = None if team else visible_meetings(Meeting, frappe.session.user)
    criteria = [c for c in (mine,) if c is not None]
    if client:
        criteria.append(Meeting.client == client)
    term = (search or "").strip()
    if term:
        criteria.append(
            Meeting.subject.like(f"%{term}%") | Meeting.client.like(f"%{term}%")
        )
    if from_date:
        criteria.append(Meeting.starts_on >= getdate(from_date))
    if to_date:
        criteria.append(Meeting.starts_on < add_days(getdate(to_date), 1))
    today = getdate(nowdate())
    tomorrow = add_days(today, 1)
    views = {
        "all": None,
        "today": (Meeting.status != CANCELLED)
        & (Meeting.starts_on >= today)
        & (Meeting.starts_on < tomorrow),
        "upcoming": (Meeting.status == SCHEDULED) & (Meeting.starts_on >= tomorrow),
        "previous": (Meeting.status != CANCELLED) & (Meeting.starts_on < today),
        "completed": Meeting.status == COMPLETED,
        "no_mom": _without_minutes(Meeting),
        "cancelled": Meeting.status == CANCELLED,
        "approvals": _waiting_for_approval(Meeting, frappe.session.user),
    }

    # the type cards count across types, so every filter but the type
    by_type = list(criteria)
    if meeting_type:
        criteria.append(Meeting.meeting_type == meeting_type)
    return Meeting, mine, criteria, by_type, views


def _board_order(query, Meeting, sort: str):
    if sort in ("client", "type"):
        column = Meeting.client if sort == "client" else Meeting.meeting_type
        # meetings without one go last
        query = query.orderby(column.isnull()).orderby(column)
    return query.orderby(
        Meeting.starts_on,
        order=frappe.qb.desc if sort == "date_desc" else frappe.qb.asc,
    )


def _waiting_for_approval(Meeting, user: str):
    """Meetings that wait for `user` to approve them: they are its approver, it is
    still to happen, and they haven't answered."""
    return (
        (Meeting.approver == user)
        & (Meeting.approval_status == PENDING)
        & (Meeting.status == SCHEDULED)
    )


def approvals_waiting(user: str) -> int:
    """How many meetings wait for `user`'s approval: the sidebar's Approvals badge."""
    Meeting = frappe.qb.DocType("HD Meeting")
    return (
        frappe.qb.from_(Meeting)
        .select(Count(Meeting.name))
        .where(_waiting_for_approval(Meeting, user))
        .run()[0][0]
    )


def is_meeting_approver(user: str) -> bool:
    """Whether `user` approves meetings: the approver of a meeting type in use (or of one
    of its branches), or of a meeting still waiting for them. The sidebar keeps their
    Approvals in place, even with nothing waiting."""
    Type = frappe.qb.DocType("HD Meeting Type")
    Branch = frappe.qb.DocType("HD Meeting Type Branch")
    in_use = Type.disabled == 0
    return bool(
        frappe.qb.from_(Type)
        .select(Type.name)
        .where(in_use & (Type.approver == user))
        .limit(1)
        .run()
        or frappe.qb.from_(Branch)
        .join(Type)
        .on(Type.name == Branch.parent)
        .select(Branch.name)
        .where(
            in_use
            & (Branch.parenttype == "HD Meeting Type")
            & (Branch.approver == user)
        )
        .limit(1)
        .run()
        or approvals_waiting(user)
    )


def _without_minutes(Meeting):
    """Meetings held, running, or past their start, that have no minutes yet."""
    Minutes = frappe.qb.DocType(MINUTES)
    return (
        (Meeting.status != CANCELLED)
        & (
            Meeting.status.isin([IN_PROGRESS, COMPLETED])
            | (Meeting.starts_on <= now_datetime())
        )
        & Meeting.name.notin(frappe.qb.from_(Minutes).select(Minutes.meeting))
    )


def needs_minutes(meeting, has_minutes: bool) -> bool:
    """The same as `_without_minutes`, for one meeting: shown in red until written."""
    return (
        not has_minutes
        and meeting.status != CANCELLED
        and (
            meeting.status in (IN_PROGRESS, COMPLETED)
            or get_datetime(meeting.starts_on) <= now_datetime()
        )
    )


def _waiting_for(meeting, people: list[dict]) -> list[str]:
    """The requested people a scheduled meeting still waits on, by name."""
    if meeting.status != SCHEDULED:
        return []
    return [p["full_name"] or p["email"] for p in people if is_unanswered(p)]


def _approval_state(meeting, approver_name: str | None) -> dict:
    """Its approval for the board and the details: whose it is, where it stands, and
    whether I approve or reject it now (its approver, or a Meetings Admin for them)."""
    pending = meeting.status == SCHEDULED and meeting.approval_status == PENDING
    mine = meeting.approver == frappe.session.user
    return {
        "branch": meeting.branch,
        "approver": meeting.approver,
        "approver_name": approver_name or meeting.approver,
        "approval_status": meeting.approval_status or None,
        "needs_my_approval": pending and mine,
        "can_approve": pending and (mine or is_meetings_admin()),
    }


def _board_rows(rows: list[dict]) -> list[dict]:
    names = [row.name for row in rows]
    people = _people_of(names)
    with_minutes = (
        set(
            frappe.get_all(MINUTES, filters={"meeting": ("in", names)}, pluck="meeting")
        )
        if names
        else set()
    )
    organizers = _full_names(
        {u for row in rows for u in (row.scheduled_by, row.approver) if u}
    )
    me = _my_email()
    out = []
    for row in rows:
        attendees = people.get(row.name, [])
        mine = next((a for a in attendees if a["email"] == me), None)
        has_minutes = row.name in with_minutes
        out.append(
            {
                **row,
                "starts_on": str(get_datetime(row.starts_on)),
                "ends_on": str(get_datetime(row.ends_on)),
                "started_at": row.started_at and str(get_datetime(row.started_at)),
                "completed_at": row.completed_at
                and str(get_datetime(row.completed_at)),
                **timing(row),
                **_approval_state(row, organizers.get(row.approver)),
                "organizer_name": organizers.get(row.scheduled_by) or row.scheduled_by,
                "attendees": attendees,
                "has_minutes": has_minutes,
                "needs_minutes": needs_minutes(row, has_minutes),
                "ai_minutes_ready": not has_minutes
                and row.ai_minutes_status == meeting_ai_minutes.READY,
                "waiting_for": _waiting_for(row, attendees),
                "can_see_minutes": can_see_minutes(row, attendees),
                "can_write_minutes": can_write_minutes(row),
                "my_role": mine and mine["role"],
                "my_response": mine and mine["response"],
                "can_manage": can_change_meeting(row),
                "can_cancel": can_cancel_meeting(row),
                "can_delete": can_delete_meeting(row),
                "can_start": _can_start(row, attendees),
            }
        )
    return out


def _people_of(meetings: list[str]) -> dict[str, list[dict]]:
    """{meeting: [{email, full_name, role, response, answered_by_admin, image,
    can_view_minutes, time_zone, country}]}, in the order invited."""
    if not meetings:
        return {}
    rows = frappe.get_all(
        "HD Meeting Attendee",
        filters={"parenttype": "HD Meeting", "parent": ("in", meetings)},
        fields=[
            "parent",
            "email",
            "full_name",
            "role",
            "response",
            "answered_by_admin",
            "can_view_minutes",
            "time_zone",
        ],
        order_by="idx asc",
    )
    accounts = {
        user.email.lower(): user
        for user in frappe.get_all(
            "User",
            filters={"email": ("in", list({r.email for r in rows}) or [""])},
            fields=["email", "user_image", "time_zone"],
        )
    }
    zones = {
        zone: {
            "time_zone": country_time.listed(zone),
            "country": country_time.label(zone),
        }
        for zone in {r.time_zone or None for r in rows}
        | {user.time_zone or None for user in accounts.values()}
        | {None}
    }
    people: dict[str, list[dict]] = {}
    for row in rows:
        account = accounts.get(row.email) or frappe._dict()
        people.setdefault(row.parent, []).append(
            {
                "email": row.email,
                "full_name": row.full_name or row.email,
                "role": row.role or ASSIGNED,
                "response": row.response or None,
                "answered_by_admin": bool(row.answered_by_admin),
                "image": account.user_image,
                "can_view_minutes": bool(row.can_view_minutes),
                **zones[row.time_zone or account.time_zone or None],
            }
        )
    return people


def _full_names(users: set[str]) -> dict[str, str]:
    if not users:
        return {}
    return dict(
        frappe.get_all(
            "User",
            filters={"name": ("in", list(users))},
            fields=["name", "full_name"],
            as_list=True,
        )
    )


def _can_start(meeting, people: list[dict]) -> bool:
    """Whoever may change it, from a little before its time, once every request is
    approved or rejected (by the person, or a Meetings Admin for them) and its approver
    has approved it."""
    return (
        meeting.status == SCHEDULED
        and meeting.get("approval_status") != PENDING
        and can_change_meeting(meeting)
        and not any(is_unanswered(p) for p in people)
        and now_datetime()
        >= add_to_date(get_datetime(meeting.starts_on), minutes=-START_EARLY)
    )


def can_view_meeting(meeting, user: str | None = None) -> bool:
    """Its organizer, its approver, the people invited, whoever may read its ticket or
    task, and project leads and managers (who see the team's meetings). The same rule
    guards the meeting itself (HD Meeting's permission hooks)."""
    user = user or frappe.session.user
    if user in (meeting.scheduled_by, meeting.get("approver")) or _email_of(user) in {
        a.email for a in meeting.attendees
    }:
        return True
    # another company's meeting only for the people in it (docs/companies.md)
    if not can_see_division(meeting.get("division"), user):
        return False
    if sees_every_meeting(user):
        return True
    return bool(
        meeting.reference_doctype
        and meeting.reference_name
        and frappe.has_permission(
            meeting.reference_doctype, doc=meeting.reference_name, user=user
        )
    )


def sees_every_meeting(user: str) -> bool:
    """Managers, Meetings Admins, and project leads (who see the team's meetings)."""
    from helpdesk.api.work import can_see_overview

    roles = set(frappe.get_roles(user))
    return bool(({*MANAGER_ROLES, MEETINGS_ADMIN_ROLE}) & roles) or can_see_overview(
        user
    )


def _viewable(name: str):
    doc = frappe.get_doc("HD Meeting", name)
    if not can_view_meeting(doc):
        frappe.throw(_("You can't open this meeting."), frappe.PermissionError)
    return doc


def _changeable(name: str):
    doc = _viewable(name)
    if not can_change_meeting(doc):
        frappe.throw(
            _(
                "Only the person who scheduled this meeting or an Agent Manager can do this."
            ),
            frappe.PermissionError,
        )
    return doc


@frappe.whitelist()
@agent_only
def get_meeting(meeting: str) -> dict:
    """Everything about one meeting, for its details on the Meetings page."""
    return _meeting_detail(_viewable(meeting))


def _meeting_detail(doc) -> dict:
    parent = (
        frappe.db.get_value(
            "HD Meeting",
            doc.parent_meeting,
            ["name", "subject", "starts_on", "status"],
            as_dict=True,
        )
        if doc.parent_meeting
        else None
    )
    follow_ups = frappe.get_all(
        "HD Meeting",
        filters={"parent_meeting": doc.name, "status": ("!=", CANCELLED)},
        fields=["name", "subject", "starts_on", "status"],
        order_by="starts_on asc",
    )
    attendees = _people_of([doc.name]).get(doc.name, [])
    me = _my_email()
    mine = next((a for a in attendees if a["email"] == me), None)
    has_minutes = bool(frappe.db.exists(MINUTES, doc.name))
    return {
        "name": doc.name,
        "subject": doc.subject,
        "meeting_type": doc.meeting_type,
        "starts_on": str(get_datetime(doc.starts_on)),
        "ends_on": str(get_datetime(doc.ends_on)),
        # whose time it was picked in
        "time_zone": country_time.listed(doc.time_zone),
        "country": country_time.label(doc.time_zone),
        "status": doc.status,
        "client": doc.client,
        "customer": doc.customer,
        "project": doc.project,
        "project_name": doc.project
        and frappe.db.get_value("Project", doc.project, "project_name"),
        "lead": doc.lead,
        # starting a meeting with a lead opens its discovery checklist while something is
        # left, as that meeting's round (docs/lead-checklists.md)
        **_lead_checklist_state(doc),
        "agenda": doc.agenda,
        "join_url": doc.join_url,
        "is_teams": bool(doc.external_id),
        "started_at": doc.started_at and str(get_datetime(doc.started_at)),
        "completed_at": doc.completed_at and str(get_datetime(doc.completed_at)),
        **timing(doc),
        **_approval_state(
            doc, doc.approver and frappe.utils.get_fullname(doc.approver)
        ),
        "approval_by_name": doc.approval_by
        and frappe.utils.get_fullname(doc.approval_by),
        "approval_on": doc.approval_on and str(get_datetime(doc.approval_on)),
        "cancel_reason": doc.cancel_reason,
        "reference_doctype": doc.reference_doctype,
        "reference_name": doc.reference_name,
        "scheduled_by": doc.scheduled_by,
        "organizer_name": frappe.utils.get_fullname(doc.scheduled_by)
        if doc.scheduled_by
        else None,
        "parent": parent
        and {**parent, "starts_on": str(get_datetime(parent.starts_on))},
        "follow_ups": [
            {**row, "starts_on": str(get_datetime(row.starts_on))} for row in follow_ups
        ],
        "attendees": attendees,
        "has_minutes": has_minutes,
        "needs_minutes": needs_minutes(doc, has_minutes),
        # the AI's MOM, drafted from the Teams transcript, waits for its writer
        "ai_minutes_ready": not has_minutes
        and doc.ai_minutes_status == meeting_ai_minutes.READY,
        "ai_minutes_note": doc.ai_minutes_note if can_write_minutes(doc) else None,
        "waiting_for": _waiting_for(doc, attendees),
        # a Meetings Admin approves or rejects for whoever hasn't answered
        "can_answer_for_others": doc.status == SCHEDULED and is_meetings_admin(),
        "can_see_minutes": can_see_minutes(doc),
        "can_write_minutes": can_write_minutes(doc),
        "my_role": mine and mine["role"],
        "my_response": mine and mine["response"],
        "can_manage": can_change_meeting(doc),
        "can_cancel": can_cancel_meeting(doc),
        "can_delete": can_delete_meeting(doc),
        "can_start": _can_start(doc, attendees),
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def start_meeting(meeting: str) -> dict:
    """The organizer starts the meeting, which lets them write its minutes."""
    doc = _changeable(meeting)
    doc.start()
    doc.save(ignore_permissions=True)
    return _meeting_detail(doc)


@frappe.whitelist(methods=["POST"])
@agent_only
def stop_meeting(meeting: str) -> dict:
    """The organizer stops the meeting: it is completed and everyone in it is free."""
    doc = _changeable(meeting)
    doc.complete()
    doc.save(ignore_permissions=True)
    doc.log_timesheets()
    return _meeting_detail(doc)


@frappe.whitelist(methods=["POST"])
@agent_only
def respond_to_meeting(meeting: str, response: str) -> dict:
    """A requested person approves (Accepted) or rejects (Declined); the organizer is
    told."""
    doc = _viewable(meeting)
    doc.respond(_my_email(), response)
    doc.save(ignore_permissions=True)
    if doc.scheduled_by:
        who = frappe.utils.get_fullname(frappe.session.user)
        text = (
            _("{0} approved your meeting on {1}: {2}")
            if response == ACCEPTED
            else _("{0} rejected your meeting on {1}: {2}")
        )
        doc.notify(
            [doc.scheduled_by],
            lambda zone: text.format(who, doc.when_label(zone), doc.subject),
        )
    return _meeting_detail(doc)


@frappe.whitelist(methods=["POST"])
@agent_only
def respond_as_admin(meeting: str, email: str, response: str) -> dict:
    """A Meetings Admin approves or rejects for a requested person who hasn't answered,
    so the meeting can start; the person and the organizer are told, and the person's
    answer reads "as admin"."""
    if not is_meetings_admin():
        frappe.throw(
            _("Only a Meetings Admin can answer for someone else."),
            frappe.PermissionError,
        )
    doc = _viewable(meeting)
    email = (email or "").strip().lower()
    row = next((a for a in doc.attendees if a.email == email), None)
    if row and row.role == REQUESTED and not is_unanswered(row):
        frappe.throw(_("{0} has already answered.").format(row.full_name or email))
    doc.respond(email, response, by_admin=True)
    doc.save(ignore_permissions=True)
    who = frappe.utils.get_fullname(frappe.session.user)
    name = row.full_name or email
    approved = response == ACCEPTED
    _notify_emails(
        doc,
        [email],
        lambda zone: (
            _("{0} approved the meeting on {1} for you as Meetings Admin: {2}")
            if approved
            else _("{0} rejected the meeting on {1} for you as Meetings Admin: {2}")
        ).format(who, doc.when_label(zone), doc.subject),
    )
    if doc.scheduled_by and doc.scheduled_by != frappe.session.user:
        doc.notify(
            [doc.scheduled_by],
            lambda zone: (
                _("{0} approved your meeting on {1} for {2} as Meetings Admin: {3}")
                if approved
                else _(
                    "{0} rejected your meeting on {1} for {2} as Meetings Admin: {3}"
                )
            ).format(who, doc.when_label(zone), name, doc.subject),
        )
    return _meeting_detail(doc)


@frappe.whitelist(methods=["POST"])
@agent_only
def answer_approval(meeting: str, response: str, reason: str | None = None) -> dict:
    """The meeting's approver (or a Meetings Admin for them) approves it, so it can
    start, or rejects it with a reason, which cancels it. Whoever scheduled it gets a
    note and an email; on a rejection the people in it are told too."""
    doc = _viewable(meeting)
    me = frappe.session.user
    by_admin = me != doc.approver
    if by_admin and not is_meetings_admin():
        frappe.throw(
            _("Only the meeting's approver or a Meetings Admin can approve it."),
            frappe.PermissionError,
        )
    if response not in (APPROVED, REJECTED):
        frappe.throw(_("Approve or reject the meeting."))
    approved = response == APPROVED
    reason = (reason or "").strip()
    if not approved and not reason:
        frappe.throw(_("Write why the meeting is rejected."))
    try:
        doc.answer_approval(approved, reason)
    except teams_meetings.GraphError as e:
        frappe.throw(str(e), title=_("Meeting not rejected"))
    doc.save(ignore_permissions=True)

    who = frappe.utils.get_fullname(me)

    def text(zone):
        when = doc.when_label(zone)
        if approved:
            return (
                _("{0} approved your meeting on {1} as Meetings Admin: {2}")
                if by_admin
                else _("{0} approved your meeting on {1}: {2}")
            ).format(who, when, doc.subject)
        return (
            _("{0} rejected your meeting on {1} as Meetings Admin: {2}. Reason: {3}")
            if by_admin
            else _("{0} rejected your meeting on {1}: {2}. Reason: {3}")
        ).format(who, when, doc.subject, reason)

    if doc.scheduled_by and doc.scheduled_by != me:
        doc.email_organizer(
            lambda zone: (
                _("Meeting approved: {0} on {1}")
                if approved
                else _("Meeting rejected: {0} on {1}")
            ).format(doc.subject, doc.when_label(zone)),
            text,
        )
    if by_admin and doc.approver:
        _notify_emails(
            doc,
            [frappe.db.get_value("User", doc.approver, "email")],
            lambda zone: (
                _("{0} approved the meeting on {1} for you as Meetings Admin: {2}")
                if approved
                else _("{0} rejected the meeting on {1} for you as Meetings Admin: {2}")
            ).format(who, doc.when_label(zone), doc.subject),
        )
    if not approved:
        # it is cancelled: everyone invited hears why (the organizer has heard)
        doc.notify(
            [u for u in doc.staff_users() if u not in (me, doc.scheduled_by)], text
        )
        doc.email_attendees(
            lambda zone: _("Meeting rejected: {0} on {1}").format(
                doc.subject, doc.when_label(zone)
            ),
            text,
            skip_user=me,
        )
    return _meeting_detail(doc)


# --- minutes of meeting ---


@frappe.whitelist()
@agent_only
def get_minutes(meeting: str) -> dict:
    """The meeting's minutes, for whoever may see them (`can_see_minutes`); before they
    are written, a draft from the meeting (its agenda and the people in it) for whoever
    writes them."""
    from helpdesk.meeting_tasks import task_project

    doc = _with_minutes_access(meeting)
    can_edit = can_write_minutes(doc) and doc.status in (IN_PROGRESS, COMPLETED)
    # a new action item starts in the project of the task the meeting is about
    default_project = task_project(doc)
    # what the AI was given, for whoever writes the minutes to check them against
    heard = meeting_ai_minutes.heard(doc.name) if can_write_minutes(doc) else None
    if frappe.db.exists(MINUTES, doc.name):
        return {
            "exists": True,
            "can_edit": can_edit,
            "default_project": default_project,
            "minutes": _minutes_dict(frappe.get_doc(MINUTES, doc.name)),
            "heard": heard,
        }
    if not can_edit:
        frappe.throw(_("This meeting has no minutes yet."))
    minutes = _draft_minutes(doc)
    # a Teams meeting's MOM drafted by AI from its transcript (docs/meeting-ai-minutes.md):
    # its own agenda, points, actions and next meeting, with the meeting's attendees
    ai_draft = meeting_ai_minutes.draft_for(doc)
    if ai_draft:
        minutes.update(
            {
                "agenda": ai_draft.get("agenda") or minutes["agenda"],
                "next_meeting": ai_draft.get("next_meeting") or "",
                "discussion_points": ai_draft.get("discussion_points") or [],
                # the organizer picks each item's project
                "action_items": [
                    {**item, "project": None, "estimated_hours": 0}
                    for item in ai_draft.get("action_items") or []
                ],
            }
        )
    return {
        "exists": False,
        "can_edit": True,
        "default_project": default_project,
        "ai_draft": bool(ai_draft),
        "minutes": minutes,
        "heard": heard,
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def set_minutes_access(meeting: str, emails: str | list) -> dict:
    """Whoever writes the minutes (`can_write_minutes`) says which of the meeting's
    people may view them, before or after the meeting, and changes it at any time:
    `emails` are the people who may, everyone else in it may not. Those newly let in
    get a note. Written on the people's rows only: the meeting is not saved, so its
    own checks and emails don't run."""
    doc = _viewable(meeting)
    if not can_write_minutes(doc):
        frappe.throw(
            _(
                "Only the person who scheduled this meeting or a Meetings Admin can say who views its minutes."
            ),
            frappe.PermissionError,
        )
    chosen = {e.strip().lower() for e in _user_list(emails) if isinstance(e, str)}
    unknown = chosen - {a.email for a in doc.attendees}
    if unknown:
        frappe.throw(
            _("{0} is not in this meeting.").format(", ".join(sorted(unknown)))
        )
    added = []
    for row in doc.attendees:
        allowed = int(row.email in chosen)
        if allowed != cint(row.can_view_minutes):
            frappe.db.set_value(
                row.doctype,
                row.name,
                "can_view_minutes",
                allowed,
                update_modified=False,
            )
            row.can_view_minutes = allowed
            if allowed:
                added.append(row.email)
    if added:
        _notify_emails(
            doc,
            added,
            lambda zone: _(
                "{0} let you view the minutes of the meeting on {1}: {2}"
            ).format(
                frappe.utils.get_fullname(frappe.session.user),
                doc.when_label(zone),
                doc.subject,
            ),
        )
    return _meeting_detail(doc)


def ensure_role():
    """Meetings Admin, created on migrate so it can be given from the user's Roles."""
    if frappe.db.exists("Role", MEETINGS_ADMIN_ROLE):
        return
    frappe.get_doc(
        {"doctype": "Role", "role_name": MEETINGS_ADMIN_ROLE, "desk_access": 1}
    ).insert(ignore_permissions=True)


def _minutes_dict(minutes) -> dict:
    project_names = _project_names([r.project for r in minutes.action_items])
    return {
        "agenda": minutes.agenda,
        "next_meeting": minutes.next_meeting,
        "attendees": [
            {
                "full_name": r.full_name,
                "designation": r.designation,
                "organisation": r.organisation,
            }
            for r in minutes.attendees
        ],
        "discussion_points": [
            {"discussion": r.discussion, "outcome": r.outcome}
            for r in minutes.discussion_points
        ],
        "action_items": [
            {
                "action": r.action,
                "responsible": r.responsible,
                "deadline": str(r.deadline) if r.deadline else None,
                "project": r.project,
                "project_name": project_names.get(r.project),
                "estimated_hours": flt(r.estimated_hours),
                "task": r.task,
            }
            for r in minutes.action_items
        ],
    }


def _draft_minutes(doc) -> dict:
    """The organizer, then everyone in the meeting, from this organisation; each with
    the designation they had in the last minutes that listed them."""
    organisation = report_brand()["name"]
    names = []
    if doc.scheduled_by:
        names.append(frappe.utils.get_fullname(doc.scheduled_by))
    names += [a.full_name or a.email for a in doc.attending()]
    names = list(dict.fromkeys(names))
    designations = _last_designations(names, organisation)
    return {
        "agenda": doc.agenda or "",
        "next_meeting": "",
        "attendees": [
            {
                "full_name": name,
                "designation": designations.get(name, ""),
                "organisation": organisation,
            }
            for name in names
        ],
        "discussion_points": [],
        "action_items": [],
    }


def _last_designations(names: list[str], organisation: str) -> dict[str, str]:
    if not names:
        return {}
    rows = frappe.get_all(
        "HD Meeting Minutes Attendee",
        filters={
            "parenttype": MINUTES,
            "full_name": ("in", names),
            "organisation": organisation,
            "designation": ("is", "set"),
        },
        fields=["full_name", "designation"],
        order_by="creation desc",
    )
    found: dict[str, str] = {}
    for row in rows:
        found.setdefault(row.full_name, row.designation)
    return found


@frappe.whitelist(methods=["POST"])
@agent_only
def save_minutes(meeting: str, minutes: str | dict) -> dict:
    """The organizer (or a Meetings Admin) writes or corrects the minutes of a meeting
    that has started. Each action item naming TBO staff becomes a task for them
    (meeting_tasks)."""
    from helpdesk import meeting_tasks

    doc = _with_minutes_access(meeting, write=True)
    data = minutes if isinstance(minutes, dict) else json.loads(minutes or "{}")
    if frappe.db.exists(MINUTES, doc.name):
        record = frappe.get_doc(MINUTES, doc.name)
    else:
        record = frappe.new_doc(MINUTES)
        record.meeting = doc.name
    earlier = [
        {
            "action": r.action or "",
            "responsible_user": r.responsible_user,
            "task": r.task,
        }
        for r in record.get("action_items") or []
    ]
    record.agenda = _text(data.get("agenda"))
    record.next_meeting = _text(data.get("next_meeting"))
    record.set(
        "attendees",
        _rows(data.get("attendees"), ("full_name", "designation", "organisation")),
    )
    record.set(
        "discussion_points",
        _rows(data.get("discussion_points"), ("discussion", "outcome")),
    )
    # blank rows (the form starts with one) are dropped here, before each row takes
    # its own deadline: dropped later, they would shift the deadlines up a row
    actions = [
        r
        for r in data.get("action_items") or []
        if isinstance(r, dict) and _text(r.get("action"))
    ]
    record.set(
        "action_items",
        [
            {
                **row,
                "deadline": getdate(r["deadline"]) if r.get("deadline") else None,
                "estimated_hours": flt(r.get("estimated_hours")),
            }
            for row, r in zip(
                _rows(actions, ("action", "responsible", "project")), actions
            )
        ],
    )
    _check_action_projects(record.action_items)
    meeting_tasks.link_tasks(doc, record, earlier)
    record.save(ignore_permissions=True)
    # saved, the minutes are the MOM: an AI draft of them goes
    if doc.get("ai_minutes_draft"):
        meeting_ai_minutes.forget_draft(doc.name)
    given, refused = meeting_tasks.give_tasks(doc, record)
    return {
        "name": record.name,
        "tasks": [
            {"task": item.task, "user": user, "action": item.action}
            for user, items in given.items()
            for item in items
            if item.task
        ],
        # saved in the minutes, but no task: ERPNext refused it (see give_tasks)
        "not_given": refused,
    }


def _check_action_projects(items):
    """Each action item is in a project (its task goes there) the writer can see; its
    estimate, when given, is hours, not less than none."""
    for i, item in enumerate(items, start=1):
        if not item.project:
            frappe.throw(_("Pick the project of action item {0}.").format(i))
        if not may_use_project(item.project):
            frappe.throw(
                _("Action item {0}: project {1} was not found.").format(i, item.project)
            )
        if flt(item.estimated_hours) < 0:
            frappe.throw(
                _("Action item {0}: the estimate can't be less than 0.").format(i)
            )


def _project_names(projects: list[str | None]) -> dict[str, str]:
    names = [p for p in projects if p]
    if not names:
        return {}
    return dict(
        frappe.get_all(
            "Project",
            filters={"name": ("in", names)},
            fields=["name", "project_name"],
            as_list=True,
        )
    )


def _text(value) -> str:
    return (value or "").strip() if isinstance(value, str) else ""


def _rows(rows, fields: tuple[str, ...]) -> list[dict]:
    """The form's rows with their text fields trimmed; empty rows are dropped by the
    minutes themselves."""
    return [
        {field: _text(row.get(field)) for field in fields}
        for row in rows or []
        if isinstance(row, dict)
    ]


@frappe.whitelist()
@agent_only
def download_minutes(meeting: str, view: int | str = 0):
    """The minutes as an A4 PDF on the organisation's letterhead, for whoever may see
    them (`can_see_minutes`)."""
    doc = _with_minutes_access(meeting)
    if not frappe.db.exists(MINUTES, doc.name):
        frappe.throw(_("This meeting has no minutes yet."))
    page = _minutes_page(doc)
    _send_minutes(
        [page],
        doc.subject,
        page["date"],
        "MOM_{0}_{1}".format(
            re.sub(r"[^\w-]+", "_", doc.client or doc.subject).strip("_"),
            format_datetime(doc.starts_on, "dd-MMM-yyyy"),
        ),
        inline=bool(cint(view)),
    )


@frappe.whitelist()
@agent_only
def download_all_minutes(
    view: str = "all",
    sort: str = "date_asc",
    client: str | None = None,
    meeting_type: str | None = None,
    search: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    team: int | str = 0,
):
    """For a Meetings Admin: the minutes of every meeting the Meetings page lists with
    these filters (`get_meeting_board`), in one PDF, a meeting to a page, each with
    its scheduled and actual time and any extra time taken."""
    if not is_meetings_admin():
        frappe.throw(
            _("Only a Meetings Admin can download every meeting's minutes."),
            frappe.PermissionError,
        )
    Meeting, _mine, criteria, _by_type, views = _board_criteria(
        view, sort, client, meeting_type, search, from_date, to_date, team
    )
    Minutes = frappe.qb.DocType(MINUTES)
    query = (
        frappe.qb.from_(Meeting)
        .select(Meeting.name)
        .where(Meeting.name.isin(frappe.qb.from_(Minutes).select(Minutes.meeting)))
    )
    for criterion in [*criteria, views[view]]:
        if criterion is not None:
            query = query.where(criterion)
    names = (
        _board_order(query, Meeting, sort).limit(MAX_MINUTES_EXPORT + 1).run(pluck=True)
    )
    if not names:
        frappe.throw(_("None of these meetings has minutes yet."))
    if len(names) > MAX_MINUTES_EXPORT:
        frappe.throw(
            _(
                "More than {0} meetings have minutes here. Narrow the filters (dates, type or client) and download again."
            ).format(MAX_MINUTES_EXPORT)
        )
    docs = [frappe.get_doc("HD Meeting", name) for name in names]
    pages = [_minutes_page(doc) for doc in docs]
    # the footer's dates run from the earliest meeting to the latest, whatever the order
    first, last = (
        format_datetime(day, "d MMMM yyyy")
        for day in (
            min(get_datetime(d.starts_on) for d in docs),
            max(get_datetime(d.starts_on) for d in docs),
        )
    )
    span = first if first == last else "{0} – {1}".format(first, last)
    _send_minutes(
        pages,
        _("{0} meetings").format(len(pages)),
        span,
        "MOM_{0}_meetings_{1}".format(
            len(pages), format_datetime(now_datetime(), "dd-MMM-yyyy")
        ),
    )


def _minutes_page(doc) -> dict:
    """One meeting's minutes, as the PDF prints them: when it was scheduled, when it
    was held and how long it took, with the extra time beyond its planned length."""
    minutes = frappe.get_doc(MINUTES, doc.name)
    took = timing(doc)
    held = None
    if doc.started_at:
        held = "{0} – {1}".format(
            format_datetime(doc.started_at, "h:mm a"),
            format_datetime(doc.completed_at, "h:mm a")
            if doc.completed_at
            else _("still running"),
        )
    return {
        "subject": doc.subject,
        "client": doc.client,
        "meeting_type": doc.meeting_type,
        "branch": doc.branch,
        "date": format_datetime(doc.starts_on, "d MMMM yyyy"),
        "time": "{0} – {1}".format(
            format_datetime(doc.starts_on, "h:mm a"),
            format_datetime(doc.ends_on, "h:mm a"),
        ),
        "held": held,
        "took": took["actual_minutes"] is not None
        and duration_label(took["actual_minutes"]),
        "extra": took["extra_minutes"] and duration_label(took["extra_minutes"]),
        "agenda": minutes.agenda,
        "attendees": minutes.attendees,
        "discussion_points": minutes.discussion_points,
        "action_groups": action_groups(minutes.action_items),
        "next_meeting": minutes.next_meeting,
    }


def duration_label(minutes: int) -> str:
    """45 -> "45 min"; 80 -> "1 h 20 min"."""
    hours, rest = divmod(max(cint(minutes), 0), 60)
    if not hours:
        return _("{0} min").format(rest)
    return _("{0} h {1} min").format(hours, rest) if rest else _("{0} h").format(hours)


def _send_minutes(
    pages: list[dict], subject: str, date: str, filename: str, inline: bool = False
):
    brand = report_brand()
    send_report_pdf(
        "helpdesk/templates/meeting_minutes_pdf.html",
        {
            "brand": brand,
            "title": _("Minutes of meeting"),
            "subject": subject,
            "date": date,
            "organised_by": brand["name"],
            "meetings": pages,
        },
        filename,
        orientation="Portrait",
        inline=inline,
        # the letterhead runs nearly edge to edge, as on TBO's own minutes; the footer
        # image and the page number under it need the room at the foot
        pdf_options={
            "margin-top": "10mm",
            "margin-left": "9mm",
            "margin-right": "9mm",
            "margin-bottom": "44mm" if brand["letter_head_footer"] else "22mm",
        },
    )


def _lead_checklist_state(doc) -> dict:
    """Which meeting with its lead this is (1 for the first, cancelled ones not counted) and
    whether the lead's checklists are complete."""
    if not doc.lead:
        return {"lead_meeting_no": None, "lead_checklist_complete": False}
    from helpdesk.api.lead_checklists import is_complete, site_filters

    meeting = frappe.qb.DocType("HD Meeting")
    number = (
        frappe.qb.from_(meeting)
        .select(Count("*"))
        .where(
            (meeting.lead == doc.lead)
            & (meeting.status != CANCELLED)
            & (meeting.starts_on <= doc.starts_on)
        )
        .run()[0][0]
    )
    rows = frappe.get_all(
        "HD Lead Checklist",
        filters=site_filters(doc.lead),
        fields=["checklist", "lead_type", "ticked", "total"],
    )
    return {
        "lead_meeting_no": max(number, 1),
        "lead_checklist_complete": is_complete(rows),
    }


def action_groups(items) -> list[dict]:
    """Action items next to each other with the same person and deadline print as one
    row with a bullet for each action, as the minutes are usually written."""
    groups: list[dict] = []
    for item in items:
        deadline = format_date(item.deadline, "d MMM yyyy") if item.deadline else ""
        last = groups[-1] if groups else None
        if last and (last["responsible"], last["deadline"]) == (
            item.responsible,
            deadline,
        ):
            last["actions"].append(item.action)
        else:
            groups.append(
                {
                    "actions": [item.action],
                    "responsible": item.responsible,
                    "deadline": deadline,
                }
            )
    return groups


# --- following up an earlier meeting, and the client ---


def parent_agenda(meeting: str) -> str:
    """A follow-up meeting's agenda: the earlier meeting's action items, one a line."""
    items = frappe.get_all(
        "HD Meeting Action Item",
        filters={"parenttype": MINUTES, "parent": meeting},
        fields=["action", "responsible", "deadline"],
        order_by="idx asc",
    )
    lines = []
    for item in items:
        who = ", ".join(
            part
            for part in (
                item.responsible,
                _("by {0}").format(format_date(item.deadline, "d MMM yyyy"))
                if item.deadline
                else "",
            )
            if part
        )
        lines.append(f"• {item.action.strip()}" + (f" ({who})" if who else ""))
    return "\n".join(lines)


@frappe.whitelist()
@agent_only
def get_parent_agenda(meeting: str) -> str:
    """The agenda a follow-up of `meeting` starts with: its action items, for its
    organizer alone (the minutes are theirs); anyone else starts with none."""
    doc = _viewable(meeting)
    return parent_agenda(meeting) if can_see_minutes(doc) else ""


@frappe.whitelist()
@agent_only
def search_meetings(txt: str | None = None) -> list[dict]:
    """Earlier meetings a new one can follow up: mine (everyone's for project leads,
    managers and Meetings Admins), not cancelled, the latest first."""
    Meeting = frappe.qb.DocType("HD Meeting")
    query = (
        frappe.qb.from_(Meeting)
        .select(Meeting.name, Meeting.subject, Meeting.client, Meeting.starts_on)
        .where(Meeting.status != CANCELLED)
        .orderby(Meeting.starts_on, order=frappe.qb.desc)
        .limit(20)
    )
    if not sees_every_meeting(frappe.session.user):
        query = query.where(visible_meetings(Meeting, frappe.session.user))
    term = (txt or "").strip()
    if term:
        query = query.where(
            Meeting.subject.like(f"%{term}%") | Meeting.client.like(f"%{term}%")
        )
    rows = query.run(as_dict=True)
    with_minutes = set(
        frappe.get_all(
            MINUTES,
            filters={"meeting": ("in", [r.name for r in rows] or [""])},
            pluck="meeting",
        )
    )
    return [
        {
            **row,
            "starts_on": str(get_datetime(row.starts_on)),
            "has_minutes": row.name in with_minutes,
        }
        for row in rows
    ]


@frappe.whitelist()
@agent_only
def search_clients(txt: str | None = None) -> dict:
    """Customers, the leads I can see in the hub's copy of the ERP's leads (no call
    to the ERP), and the other clients added before (`others`), for a meeting's client;
    a new one is added by name (Add new client)."""
    term = (txt or "").strip()
    customers = frappe.get_list(
        "HD Customer",
        filters={"name": ("like", f"%{term}%")} if term else None,
        pluck="name",
        order_by="name asc",
        limit_page_length=MAX_PICKS,
    )
    from helpdesk.helpdesk.doctype.hd_lead_mirror.hd_lead_mirror import (
        DOCTYPE as MIRROR,
    )

    Copy = frappe.qb.DocType(MIRROR)
    # many leads have a person's name and no company
    label = IfNull(Copy.company_name, Copy.lead_name)
    query = _visible_leads()
    if term:
        query = query.where(
            Copy.company_name.like(f"%{term}%") | Copy.lead_name.like(f"%{term}%")
        ).orderby(Case().when(label.like(f"{term}%"), 0).else_(1))
    leads = [
        {
            "name": row.name,
            "label": (row.company_name or row.lead_name or row.name).strip(),
            "contact": (row.lead_name or "").strip() if row.company_name else None,
        }
        for row in query.orderby(label).limit(MAX_PICKS).run(as_dict=True)
    ]
    return {"customers": customers, "leads": leads, "others": _other_clients(term)}


def _other_clients(term: str) -> list[str]:
    """The client names added in Schedule a meeting (neither a customer nor a lead),
    from every meeting, so one added once is picked again; a name a customer now has
    is left to the customer."""
    Meeting = frappe.qb.DocType("HD Meeting")
    query = (
        frappe.qb.from_(Meeting)
        .select(Meeting.client)
        .where(Meeting.client.isnotnull() & (Meeting.client != ""))
        .where(Meeting.customer.isnull() & Meeting.lead.isnull())
        # the spelling first used wins
        .orderby(Meeting.creation)
        .limit(OTHER_CLIENT_ROWS)
    )
    if term:
        query = query.where(Meeting.client.like(f"%{term}%"))
    names: dict[str, str] = {}
    for name in query.run(pluck=True):
        name = (name or "").strip()
        if name:
            names.setdefault(name.casefold(), name)
    customers = (
        {
            c.casefold()
            for c in frappe.get_all(
                "HD Customer",
                filters={"name": ("in", list(names.values()))},
                pluck="name",
            )
        }
        if names
        else set()
    )
    return sorted(
        (n for key, n in names.items() if key not in customers), key=str.casefold
    )[:MAX_PICKS]


def _can_see_lead(lead: str) -> bool:
    from helpdesk.helpdesk.doctype.hd_lead_mirror.hd_lead_mirror import (
        DOCTYPE as MIRROR,
    )

    Copy = frappe.qb.DocType(MIRROR)
    return bool(_visible_leads().where(Copy.name == lead).run())


def _visible_leads():
    """A query over the leads I may see in the hub's copy of the ERP's leads
    (docs/lead-mirror.md), read whether or not the copy still syncs: managers see
    every lead; others the leads of their ERP scope once a sync has given it, else
    the leads they own or are assigned to."""
    from helpdesk import lead_mirror_read
    from helpdesk.helpdesk.doctype.hd_lead_mirror.hd_lead_mirror import (
        DOCTYPE as MIRROR,
    )

    Copy = frappe.qb.DocType(MIRROR)
    query = frappe.qb.from_(Copy).select(Copy.name, Copy.company_name, Copy.lead_name)
    user = frappe.session.user
    if MANAGER_ROLES & set(frappe.get_roles(user)):
        return query
    scope = lead_mirror_read.scope_of(user) if lead_mirror_read.ready() else None
    if scope is None:
        scope = {"all": False, "team": [user], "departments": []}
    criterion = lead_mirror_read.visible(Copy, scope)
    return query if criterion is None else query.where(criterion)
