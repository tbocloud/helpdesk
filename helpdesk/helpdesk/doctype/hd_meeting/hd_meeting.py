# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import contextlib
from collections.abc import Callable

import frappe
import requests
from frappe import _
from frappe.model.document import Document
from frappe.utils import (
    add_to_date,
    cint,
    escape_html,
    format_datetime,
    get_datetime,
    get_fullname,
    get_system_timezone,
    now_datetime,
    validate_email_address,
)
from frappe.utils.scheduler import get_scheduler_tick

from helpdesk import country_time, teams_meetings
from helpdesk.automation import acting_user, credit
from helpdesk.chat_notifications import helpdesk_url
from helpdesk.divisions import company_or_own, record_company
from helpdesk.work_reminders import helpdesk_path, notify_users

REFERENCE_DOCTYPES = ("HD Ticket", "Task")
SCHEDULED = "Scheduled"
IN_PROGRESS = "In Progress"
COMPLETED = "Completed"
CANCELLED = "Cancelled"
# assigned people are in the meeting; requested people are in once they accept
ASSIGNED = "Assigned"
REQUESTED = "Requested"
ACCEPTED = "Accepted"
DECLINED = "Declined"
NO_REPLY = "No reply"
# a meeting whose type (or branch) has an approver waits for them before it starts
PENDING = "Pending"
APPROVED = "Approved"
REJECTED = "Rejected"
# times as people read them here: 3:30 PM, not 15:30
# the approval request is the first mail the queue sends or tries again (default 1)
APPROVAL_MAIL_PRIORITY = 10
TIME = "h:mm a"
DATE_TIME = "EEE d MMM yyyy, h:mm a"
# how early the organizer may press Start
START_EARLY = 15
TEAMS = "Microsoft Teams"
MIN_DURATION = 5
MAX_DURATION = 8 * 60
# minutes a person needs between the end of one meeting and the start of the next
MEETING_GAP = 10
MAX_ATTENDEES = 50
MAX_SYNCED_MEETINGS = 300
OUTLOOK_EVENT_GONE = "ErrorItemNotFound"
# Outlook's attendee replies, as shown in the hub; the organizer has no reply
OUTLOOK_REPLIES = {
    "accepted": "Accepted",
    "tentativelyAccepted": "Tentative",
    "declined": "Declined",
    "notResponded": "No reply",
    "none": "No reply",
}


class HDMeeting(Document):
    def validate(self):
        self.validate_reference()
        self.validate_times()
        self.validate_parent()
        self.clean_attendees()
        self.set_customer()
        self.set_client()
        self.set_company()

    def validate_reference(self):
        """A meeting is about a ticket or a task, or is an internal one about neither."""
        if not self.reference_doctype and not self.reference_name:
            return
        if self.reference_doctype not in REFERENCE_DOCTYPES or not self.reference_name:
            frappe.throw(_("Meetings can be scheduled from tickets and tasks only."))

    def set_company(self):
        """The company of the ticket or task it is about, else of whoever scheduled it."""
        about = self.reference_name and frappe.db.get_value(
            self.reference_doctype, self.reference_name, "division"
        )
        self.division = about or record_company(
            people=[self.scheduled_by or self.owner or frappe.session.user]
        )

    def validate_times(self):
        if get_datetime(self.ends_on) <= get_datetime(self.starts_on):
            frappe.throw(_("The meeting must end after it starts."))

    def validate_parent(self):
        """A meeting can follow up an earlier one that was not cancelled. Checked only
        when it is picked: the earlier meeting cancelled since must not stop this one
        being started, stopped, moved or cancelled."""
        if not self.parent_meeting or not self.has_value_changed("parent_meeting"):
            return
        if self.parent_meeting == self.name:
            frappe.throw(_("A meeting can't follow itself."))
        status = frappe.db.get_value("HD Meeting", self.parent_meeting, "status")
        if not status or status == CANCELLED:
            frappe.throw(_("Pick a meeting that took place or is still to come."))

    def clean_attendees(self):
        """Lowercase, valid and unique emails; staff are marked for reminders."""
        seen = set()
        rows = []
        for row in self.attendees:
            email = (row.email or "").strip().lower()
            if not email or email in seen:
                continue
            if not validate_email_address(email):
                frappe.throw(_("{0} is not a valid email address.").format(row.email))
            seen.add(email)
            row.email = email
            row.is_internal = int(self.is_staff(email))
            row.role = row.role or ASSIGNED
            if row.role == REQUESTED and not row.response:
                row.response = NO_REPLY
            rows.append(row)
        if not rows:
            frappe.throw(_("Add at least one attendee."))
        if len(rows) > MAX_ATTENDEES:
            frappe.throw(
                _("A meeting can have at most {0} attendees.").format(MAX_ATTENDEES)
            )
        self.attendees = rows

    def set_customer(self):
        if self.reference_doctype == "HD Ticket":
            self.customer = frappe.db.get_value(
                "HD Ticket", self.reference_name, "customer"
            )
        elif self.reference_doctype == "Task":
            project = frappe.db.get_value("Task", self.reference_name, "project")
            customer = project and frappe.db.get_value("Project", project, "customer")
            self.customer = (
                customer
                if customer and frappe.db.exists("HD Customer", customer)
                else None
            )

    def set_client(self):
        """The client's name, to show and sort on: the customer's, else the lead's
        company (or the lead's name), else whatever was typed in."""
        if self.customer:
            self.client = self.customer
        elif self.lead:
            lead = frappe.db.get_value(
                "HD Lead Mirror", self.lead, ["company_name", "lead_name"], as_dict=True
            )
            if not lead:
                frappe.throw(_("Lead {0} was not found.").format(self.lead))
            self.client = lead.company_name or lead.lead_name
        self.client = (self.client or "").strip() or None

    # --- the meeting itself ---

    def start(self):
        """The organizer starts the meeting; the caller saves."""
        if self.status != SCHEDULED:
            frappe.throw(_("Only a scheduled meeting can be started."))
        waiting = self.unanswered_requests()
        if waiting:
            frappe.throw(
                _(
                    "Waiting for {0} to approve or reject the meeting. A Meetings Admin can answer for them."
                ).format(", ".join(a.full_name or a.email for a in waiting))
            )
        if self.approval_status == PENDING:
            frappe.throw(
                _(
                    "Waiting for {0} to approve the meeting. A Meetings Admin can answer for them."
                ).format(get_fullname(self.approver))
            )
        now = now_datetime()
        if now < add_to_date(get_datetime(self.starts_on), minutes=-START_EARLY):
            frappe.throw(
                _("The meeting can be started from {0} minutes before {1}.").format(
                    START_EARLY, format_datetime(self.starts_on, TIME)
                )
            )
        self.status = IN_PROGRESS
        self.started_at = now

    def complete(self):
        """The organizer stops the meeting: it is done, and everyone in it is free
        again; the caller saves."""
        if self.status != IN_PROGRESS:
            frappe.throw(_("Only a meeting that is in progress can be completed."))
        self.status = COMPLETED
        self.completed_at = now_datetime()

    def respond(self, email: str, response: str, by_admin: bool = False):
        """A requested person approves (Accepted) or rejects (Declined) the meeting, or
        a Meetings Admin does it for them (`by_admin`); the caller saves. Approving
        makes them busy then, so they must still be free."""
        if self.status != SCHEDULED:
            frappe.throw(_("This meeting is no longer waiting for replies."))
        if response not in (ACCEPTED, DECLINED):
            frappe.throw(_("Approve or reject the meeting."))
        row = next(
            (a for a in self.attendees if a.email == email and a.role == REQUESTED),
            None,
        )
        if not row:
            frappe.throw(
                _("{0} was not requested to attend this meeting.").format(email)
                if by_admin
                else _("You were not requested to attend this meeting.")
            )
        if response == ACCEPTED:
            other = people_in_meetings(self.starts_on, self.ends_on, self.name).get(
                email
            )
            if other:
                frappe.throw(
                    (
                        _(
                            "{0} is in another meeting then, or within {1} minutes of it: {2}"
                        ).format(row.full_name or email, MEETING_GAP, other.subject)
                    )
                    if by_admin
                    else _(
                        "You are in another meeting then, or within {0} minutes of it: {1}"
                    ).format(MEETING_GAP, other.subject)
                )
        row.response = response
        row.answered_by_admin = int(by_admin)

    def unanswered_requests(self) -> list:
        """The requested people who have neither approved nor rejected yet: the meeting
        can't start until they do, or a Meetings Admin does for them."""
        return [a for a in self.attendees if is_unanswered(a)]

    def attending(self) -> list:
        """The people in the meeting: everyone assigned, and the requested who accepted."""
        return [a for a in self.attendees if is_attending(a)]

    # --- Teams ---

    def schedule_in_teams(self):
        """Creates the Outlook event with its Teams link; the caller saves."""
        from helpdesk import meeting_ai_minutes

        created = teams_meetings.create_event(self)
        self.provider = TEAMS
        self.external_id = created["external_id"]
        self.join_url = created["join_url"]
        # records and transcribes on its own, for the AI MOM (docs/meeting-ai-minutes.md)
        meeting_ai_minutes.prepare_recording(self)

    def cancel_in_teams(self, reason: str = ""):
        """Cancels the Outlook event (attendees are told), withdraws the approver's
        request, and marks this meeting; the caller saves."""
        if self.status == CANCELLED:
            return
        if self.external_id:
            teams_meetings.cancel_event(self, reason)
        self.withdraw_approval_request(reason)
        self.status = CANCELLED
        self.cancel_reason = reason

    def sync_from_outlook(self) -> tuple[list[str], bool]:
        """Takes Outlook's version of the meeting (people move and cancel meetings there).

        Returns what changed, for a note on the ticket or task, and whether
        anything changed at all (replies included). The caller saves.
        """
        try:
            event = teams_meetings.get_event(self)
        except teams_meetings.GraphError as e:
            # a 404 for a missing or unlicensed mailbox doesn't mean the meeting is gone
            if e.code != OUTLOOK_EVENT_GONE:
                raise
            self.status = CANCELLED
            self.cancel_reason = _("Deleted in Outlook")
            return [_("deleted in Outlook")], True
        if event.get("isCancelled"):
            self.status = CANCELLED
            self.cancel_reason = _("Cancelled in Outlook")
            return [_("cancelled in Outlook")], True

        changes = []
        subject = (event.get("subject") or "").strip()
        if subject and subject != self.subject:
            self.subject = subject
            changes.append(_("renamed to {0}").format(subject))
        start = teams_meetings.system_time(event.get("start"))
        end = teams_meetings.system_time(event.get("end"))
        # Outlook keeps whole seconds; what is stored here may carry microseconds
        old_start = get_datetime(self.starts_on).replace(microsecond=0)
        old_end = get_datetime(self.ends_on).replace(microsecond=0)
        if start and end and (start != old_start or end != old_end):
            self.starts_on, self.ends_on = start, end
            if start != old_start:
                # a reminder already sent was for the old time
                self.reset_reminders()
                changes.append(_("moved to {0}").format(self.when_label()))
            else:
                changes.append(_("now ends at {0}").format(format_datetime(end, TIME)))
        replies_changed = self.take_replies(event.get("attendees") or [])
        return changes, bool(changes) or replies_changed

    def take_replies(self, attendees: list[dict]) -> bool:
        """Each attendee's Accepted/Tentative/Declined. People added in Outlook join
        the list and people removed there leave it (no more reminders for them)."""
        replies = {}
        for attendee in attendees:
            email = ((attendee.get("emailAddress") or {}).get("address") or "").lower()
            response = (attendee.get("status") or {}).get("response") or "none"
            if email and response != "organizer" and validate_email_address(email):
                replies[email] = OUTLOOK_REPLIES.get(response, "No reply")
        changed = False
        kept = []
        # attendee emails are stored lowercased (clean_attendees); the organizer may not be
        organizer = (self.organizer or "").lower()
        for row in self.attendees:
            # an empty list means Outlook sent none, not that everyone left
            if replies and row.email not in replies and row.email != organizer:
                changed = True
                continue
            reply = replies.pop(row.email, None)
            # Outlook's "none" never undoes an answer: one given in TBO Support (a
            # requested person accepting there) is not sent to Outlook
            if reply and reply != NO_REPLY and reply != row.response:
                row.response = reply
                # their own answer, given in Outlook
                row.answered_by_admin = 0
                changed = True
            kept.append(row)
        self.attendees = kept
        for email, reply in replies.items():
            if len(self.attendees) >= MAX_ATTENDEES:
                break
            self.append("attendees", {"email": email, "response": reply})
            changed = True
        return changed

    def invitation_body(self) -> str:
        """What attendees read in the invitation: the agenda and which ticket or task it is about."""
        parts = []
        if self.agenda:
            parts.append(escape_html(self.agenda).replace("\n", "<br>"))
        if self.reference_doctype:
            parts.append(escape_html(self.reference_label()))
        return "".join(f"<p>{part}</p>" for part in parts)

    def reference_label(self) -> str:
        if self.reference_doctype == "HD Ticket":
            subject = frappe.db.get_value("HD Ticket", self.reference_name, "subject")
            return _("TBO Support ticket #{0}: {1}").format(
                self.reference_name, subject
            )
        subject = frappe.db.get_value("Task", self.reference_name, "subject")
        return _("TBO Support task {0}: {1}").format(self.reference_name, subject)

    # --- approval by its type's (or branch's) approver ---

    def require_approval(self, approver: str | None) -> bool:
        """Whose approval the meeting needs (`approval_route` of its type): pending with
        them, approved at once when they scheduled it themselves, none without an
        approver. Returns whether they are to be asked (`ask_approval`, once saved).
        The caller saves."""
        self.approver = approver or None
        self.approval_by = None
        self.approval_on = None
        if not approver:
            self.approval_status = ""
            return False
        if approver == self.scheduled_by:
            self.approval_status = APPROVED
            self.approval_by = approver
            self.approval_on = now_datetime()
            return False
        self.approval_status = PENDING
        return True

    def ask_approval(self):
        """Asks the approver, with when the meeting is: a note in TBO Support (and on
        their phone) that opens the meeting, where they approve or reject it, and an
        Outlook meeting request for the meeting's time (`send_approval_request`), or,
        when Outlook isn't connected or refuses, an email. Asked before the people are
        invited: the meeting can't start without it, so its mail is the first of the
        request's mails to go out (`send_email`), and the first the queue tries again
        if the mail server refused it."""
        if not self.approver:
            return

        def message(zone):
            return _(
                "{0} asks you to approve a meeting on {1}: {2}. Approve or reject it in TBO Support."
            ).format(
                get_fullname(self.scheduled_by) if self.scheduled_by else _("Someone"),
                self.when_label(zone),
                self.subject,
            )

        self.notify([self.approver], message)
        if self.send_approval_request(message):
            return
        self.send_email(
            [frappe.db.get_value("User", self.approver, "email")],
            lambda zone: _("Approval needed: {0} on {1}").format(
                self.subject, self.when_label(zone)
            ),
            message,
            "Meeting approval request not emailed",
            priority=APPROVAL_MAIL_PRIORITY,
        )

    def send_approval_request(self, message: Callable[[str], str]) -> bool:
        """The approver's Outlook meeting request for the meeting's time ("Approval
        needed: …", `teams_meetings.create_approval_event`), in place of one sent
        before. False when Outlook isn't connected or refused it (logged), for the
        caller to email instead."""
        self.withdraw_approval_request(
            _("The meeting changed; this request is replaced by a new one.")
        )
        if not teams_meetings.is_enabled():
            return False
        [(zone, _approver)] = self.by_time_zone([self.approver])
        try:
            event_id = teams_meetings.create_approval_event(
                self,
                frappe.db.get_value("User", self.approver, "email") or self.approver,
                get_fullname(self.approver),
                self.email_body(message(zone), zone=zone),
            )
        except teams_meetings.GraphError:
            self.log_error("Meeting approval request not sent to Outlook")
            return False
        self.db_set("approval_event_id", event_id or None, update_modified=False)
        return True

    def withdraw_approval_request(self, comment: str = ""):
        """Takes the approver's Outlook request back (answered, moved to someone or
        some time else, cancelled, deleted); Outlook tells them and clears it from
        their calendar. A failure is logged and never stops the change."""
        event_id = self.get("approval_event_id")
        if not event_id:
            return
        self.db_set("approval_event_id", None, update_modified=False)
        try:
            teams_meetings.cancel_approval_event(self, event_id, comment)
        except teams_meetings.GraphError:
            self.log_error("Meeting approval request not withdrawn in Outlook")

    def answer_approval(self, approved: bool, reason: str = ""):
        """The approver (or a Meetings Admin for them) approves the meeting, or rejects
        it, which cancels it (in Outlook too) with the reason. Their Outlook request is
        withdrawn either way. The caller saves."""
        if self.status != SCHEDULED or self.approval_status != PENDING:
            frappe.throw(_("This meeting isn't waiting for approval."))
        me = frappe.session.user
        self.approval_status = APPROVED if approved else REJECTED
        self.approval_by = me
        self.approval_on = now_datetime()
        self.withdraw_approval_request(
            _("Approved by {0} in TBO Support.").format(get_fullname(me))
            if approved
            else _("Rejected by {0}: {1}").format(get_fullname(me), reason)
        )
        if not approved:
            self.cancel_in_teams(
                _("Rejected by {0}: {1}").format(get_fullname(me), reason)
            )

    # --- timesheets ---

    def log_timesheets(self) -> list[str]:
        """Once it is completed, a submitted Timesheet for each person in it (the TBO
        staff attending, and whoever scheduled it) from its start to its stop, so extra
        time is in. Once per person: someone already logged for it is skipped. One
        person's failing is logged and leaves the others' (and the meeting) alone."""
        if self.status != COMPLETED or not (self.started_at and self.completed_at):
            return []
        minutes = _minutes(self.started_at, self.completed_at)
        if not minutes:
            return []
        logged = set(self.timesheet_owners())
        names = []
        for user in self.staff_users(attending_only=True):
            if user in logged:
                continue
            frappe.db.savepoint("meeting_timesheet")
            try:
                names.append(self.log_timesheet(user, minutes))
            except Exception:
                frappe.db.rollback(save_point="meeting_timesheet")
                frappe.log_error(
                    title=f"Meeting timesheet not created for {user} ({self.name})",
                    message=frappe.get_traceback(),
                )
        return names

    def log_timesheet(self, user: str, minutes: int) -> str:
        """`user`'s Timesheet for the meeting: one time log of `minutes`, on the
        meeting's project (else that of the task it is about) and its task, not
        billable (a meeting doesn't use up a customer's support hours)."""
        task = self.reference_name if self.reference_doctype == "Task" else None
        sheet = frappe.get_doc(
            {
                "doctype": "Timesheet",
                # a Data field of 140
                "title": _("Meeting: {0}").format(self.subject)[:140],
                "employee": frappe.db.get_value("Employee", {"user_id": user}, "name"),
                "time_logs": [
                    {
                        "meeting": self.name,
                        "task": task,
                        "project": self.project
                        or (task and frappe.db.get_value("Task", task, "project")),
                        "from_time": self.started_at,
                        "hours": round(minutes / 60, 2),
                        "description": self.timesheet_description(),
                        "custom_billable": 0,
                    }
                ],
            }
        )
        # the meeting's own record of who was in it; their Timesheet role doesn't matter
        sheet.flags.ignore_permissions = True
        sheet.insert()
        # reports and permissions take a timesheet's owner as whose time it is
        sheet.db_set("owner", user, update_modified=False)
        frappe.db.savepoint("meeting_timesheet_submit")
        try:
            sheet.submit()
        except Exception:
            # the draft keeps the time; say why it wasn't submitted
            frappe.db.rollback(save_point="meeting_timesheet_submit")
            frappe.log_error(
                title=f"Timesheet submit failed for {sheet.name}",
                message=frappe.get_traceback(),
            )
        return sheet.name

    def timesheet_description(self) -> str:
        """ "Meeting, 3:00 PM – 3:45 PM: 45 min (planned 30 min, 15 min extra)"."""
        times = timing(self)
        held = _("Meeting, {0} – {1}: {2} min").format(
            format_datetime(self.started_at, TIME),
            format_datetime(self.completed_at, TIME),
            times["actual_minutes"],
        )
        if times["extra_minutes"]:
            return _("{0} (planned {1} min, {2} min extra)").format(
                held, times["planned_minutes"], times["extra_minutes"]
            )
        return held

    def timesheets(self) -> list[dict]:
        """The Timesheets not cancelled that log time for this meeting."""
        Log = frappe.qb.DocType("Timesheet Detail")
        Sheet = frappe.qb.DocType("Timesheet")
        return (
            frappe.qb.from_(Log)
            .join(Sheet)
            .on(Sheet.name == Log.parent)
            .select(Sheet.name, Sheet.owner, Sheet.docstatus)
            .distinct()
            .where(Log.parenttype == "Timesheet")
            .where(Log.meeting == self.name)
            .where(Sheet.docstatus < 2)
            .run(as_dict=True)
        )

    def timesheet_owners(self) -> list[str]:
        return [sheet.owner for sheet in self.timesheets()]

    def cancel_timesheets(self):
        """A deleted meeting's Timesheets go with it: submitted ones are cancelled,
        drafts deleted. Their logs then stop pointing at it (a link, even from a
        cancelled one, stops the delete); their title and description still name it."""
        for row in self.timesheets():
            sheet = frappe.get_doc("Timesheet", row.name)
            sheet.flags.ignore_permissions = True
            if sheet.docstatus == 1:
                sheet.cancel()
            else:
                sheet.delete(ignore_permissions=True)
        frappe.db.set_value(
            "Timesheet Detail",
            {"parenttype": "Timesheet", "meeting": self.name},
            "meeting",
            None,
            update_modified=False,
        )

    # --- notes and reminders ---

    def note_on_reference(self, text: str):
        """An internal note on the ticket or task, so the team sees the meeting there.

        The Outlook sync runs as a job; its notes are the hub's (helpdesk.automation).
        An internal meeting has nowhere to note it; its people are notified instead."""
        if not self.reference_doctype:
            return
        by = acting_user()
        if self.reference_doctype == "HD Ticket":
            frappe.get_doc(
                {
                    "doctype": "HD Ticket Comment",
                    "reference_ticket": self.reference_name,
                    "commented_by": by,
                    "content": f"<p>{escape_html(text)}</p>",
                }
            ).insert(ignore_permissions=True)
        else:
            credit(
                frappe.get_doc("Task", self.reference_name).add_comment(
                    "Comment", text
                ),
                by,
            )

    def when_label(self, zone: str | None = None) -> str:
        """Its date and time, start to end: "Wed 23 Dec 2026, 3:00 PM – 3:30 PM", as the
        clock reads in `zone` (the site's without one)."""
        return "{0} – {1}".format(
            format_datetime(country_time.in_zone(self.starts_on, zone), DATE_TIME),
            self.time_label(self.ends_on, zone),
        )

    def time_label(self, value, zone: str | None = None) -> str:
        """The time of `value` in `zone`: "3:30 PM", and whose time that is where people
        could take it for another ("3:30 PM (United Arab Emirates time)")."""
        at = format_datetime(country_time.in_zone(value, zone), TIME)
        if all(country_time.same_clock(z, None, value) for z in (zone, self.time_zone)):
            return at
        return _("{0} ({1} time)").format(
            at, country_time.label(zone or get_system_timezone())
        )

    def by_time_zone(self, people: list[str]) -> list[tuple[str, list[str]]]:
        """`people` (users or emails) by the time zone each is told the meeting in: the
        one picked for them, else their profile's, else the site's. Those whose clock
        reads as the site's stay together."""
        site = get_system_timezone()
        picked = {a.email: a.time_zone for a in self.attendees if a.time_zone}
        zones = {}
        for user in frappe.get_all(
            "User",
            or_filters={
                "name": ("in", people or [""]),
                "email": ("in", people or [""]),
            },
            fields=["name", "email", "time_zone"],
        ):
            email = (user.email or "").lower()
            zones[user.name] = zones[email] = picked.get(email) or user.time_zone
        groups: dict[str, list[str]] = {}
        for person in people:
            zone = (
                zones.get(person)
                or zones.get(person.lower())
                or picked.get(person.lower())
            )
            zone = country_time.listed(zone)
            if country_time.same_clock(zone, site, self.starts_on):
                zone = site
            groups.setdefault(zone, []).append(person)
        return list(groups.items())

    def notify(
        self,
        users: list[str],
        message: str | Callable[[str], str],
        about_reference: bool = False,
        **options,
    ):
        """A note in TBO Support (and on their phones) for `users`, each with the
        meeting's time in their own country: `message` is given the time zone. It opens
        the meeting, or its ticket or task with `about_reference`. `options` are
        `notify_users`' own."""
        about = about_reference and self.reference_doctype
        for zone, group in self.by_time_zone(users):
            notify_users(
                group,
                self.reference_doctype if about else self.doctype,
                self.reference_name if about else self.name,
                _said(message, zone),
                **{"chat_or_email": False, "once": False, **options},
            )

    def staff_users(self, attending_only: bool = False) -> list[str]:
        """The TBO staff invited, and whoever scheduled it; `attending_only` leaves out
        the requested people who haven't accepted."""
        rows = self.attending() if attending_only else self.attendees
        emails = [a.email for a in rows if a.is_internal]
        if self.scheduled_by:
            emails.append(self.scheduled_by)
        return sorted(
            set(frappe.get_all("User", filters={"email": ("in", emails)}, pluck="name"))
        )

    def reset_reminders(self):
        """A meeting moved to another time is reminded of again; a start already past
        doesn't need the reminders before it."""
        passed = int(get_datetime(self.starts_on) <= now_datetime())
        self.reminder_sent = passed
        self.organizer_reminder_sent = passed
        self.start_reminder_sent = passed
        self.overrun_reminder_sent = int(get_datetime(self.ends_on) <= now_datetime())

    def send_reminder(self):
        """Reminds the TBO staff in the meeting (the organizer has their own): a note in
        TBO Support and on their phones, and an email with the meeting's details and
        its Teams link, sent at once. The caller saves."""

        def message(zone):
            text = _("Meeting at {0}: {1}").format(
                self.time_label(self.starts_on, zone), self.subject
            )
            if self.join_url:
                text += " " + _("Join: {0}").format(self.join_url)
            return text

        users = [
            u for u in self.staff_users(attending_only=True) if u != self.scheduled_by
        ]
        self.notify(users, message, about_reference=True, once=True)
        self.send_email(
            frappe.get_all(
                "User",
                filters={"name": ("in", users or [""]), "enabled": 1},
                pluck="email",
            ),
            *self.starts_at_words(),
            "Meeting reminder not emailed",
        )
        self.reminder_sent = 1

    def starts_at_words(self) -> tuple[Callable[[str], str], Callable[[str], str]]:
        """The subject and first line of a reminder before it starts."""
        return (
            lambda zone: _("Reminder: {0} at {1}").format(
                self.subject, self.time_label(self.starts_on, zone)
            ),
            lambda zone: _("Your meeting starts at {0}.").format(
                self.time_label(self.starts_on, zone)
            ),
        )

    def remind_organizer_before(self):
        """The caller saves."""
        self.email_organizer(*self.starts_at_words())
        self.organizer_reminder_sent = 1

    def remind_organizer_at_start(self):
        """The caller saves."""
        self.email_organizer(
            _("Starting now: {0}").format(self.subject),
            _(
                "Your meeting is due to start now. Open it in TBO Support and press Start, "
                "so you can write the minutes."
            ),
        )
        self.start_reminder_sent = 1

    def remind_organizer_overrun(self):
        """The meeting passed its end without being stopped; the caller saves."""
        if self.status == IN_PROGRESS:
            subject = _("Still running: {0}").format(self.subject)
            intro = _(
                "Your meeting was due to end at {0} and hasn't been stopped. "
                "Press Stop in TBO Support once it is over."
            )
        else:
            subject = _("Not started: {0}").format(self.subject)
            intro = _(
                "Your meeting was due to end at {0} and was never started. "
                "Start it to write the minutes, or cancel it."
            )
        self.email_organizer(
            subject, lambda zone: intro.format(self.time_label(self.ends_on, zone))
        )
        self.overrun_reminder_sent = 1

    def email_organizer(
        self,
        subject: str | Callable[[str], str],
        intro: str | Callable[[str], str],
    ):
        """An email to whoever scheduled the meeting, with a note in their panel."""
        if not self.scheduled_by:
            return
        self.notify([self.scheduled_by], subject, once=True)
        self.send_email(
            [frappe.db.get_value("User", self.scheduled_by, "email")],
            subject,
            intro,
            "Meeting reminder not emailed",
        )

    def notify_staff(
        self,
        message: str | Callable[[str], str],
        skip_user: str | None = None,
        deliver: bool = True,
    ):
        """A notification for the TBO staff in the meeting (but `skip_user`), opening
        its ticket or task, or the Meetings calendar for an internal meeting.
        `deliver=False` keeps it to TBO Support and their phones: the meeting email
        tells them instead."""
        self.notify(
            [u for u in self.staff_users() if u != skip_user],
            message,
            about_reference=True,
            chat_or_email=deliver,
            once=True,
        )

    def email_attendees(
        self,
        subject: str | Callable[[str], str],
        intro: str | Callable[[str], str],
        skip_user: str | None = None,
        role: str | None = None,
        emails: list[str] | None = None,
    ):
        """Emails everyone invited (only those with `role`, or only `emails` (who may
        have just been removed), if given; never whoever scheduled the meeting nor
        `skip_user`) the meeting's details under `intro`. A Teams meeting is left to
        Outlook, which sends its own invitations, updates and cancellation."""
        if self.external_id:
            return
        skip = {
            (frappe.db.get_value("User", user, "email") or "").lower()
            for user in (self.scheduled_by, skip_user)
            if user
        }
        if emails is None:
            emails = [a.email for a in self.attendees if not role or a.role == role]
        self.send_email(
            [email for email in emails if email not in skip],
            subject,
            intro,
            "Meeting email not sent",
        )

    def send_email(
        self,
        recipients: list[str],
        subject: str | Callable[[str], str],
        intro: str | Callable[[str], str],
        error_title: str,
        extra_html: str = "",
        priority: int = 1,
    ):
        """The meeting's details under `intro` (and `extra_html`, already escaped),
        sent as soon as the change is saved (`now`), not when the email queue next
        runs: the scheduler on Frappe Cloud runs every few minutes, which is too late
        for an invitation or a reminder. Mails made in one request go out in the order
        they were made; one the mail server refuses (its per-second or daily limit) is
        tried again by the queue, highest `priority` first. Each reads the times in
        their own country (`subject` and `intro` are given the time zone)."""
        recipients = [email for email in recipients if email]
        try:
            for zone, group in self.by_time_zone(recipients):
                frappe.sendmail(
                    recipients=group,
                    subject=_said(subject, zone),
                    message=self.email_body(_said(intro, zone), extra_html, zone),
                    reference_doctype=self.doctype,
                    reference_name=self.name,
                    now=True,
                    send_priority=priority,
                )
        except frappe.OutgoingEmailError:
            # no outgoing email account yet; the in-app notification is still there
            self.log_error(error_title)

    def email_body(
        self, intro: str, extra_html: str = "", zone: str | None = None
    ) -> str:
        rows = [
            (_("When"), self.when_label(zone)),
            (_("Type"), self.meeting_type),
            (_("Branch"), self.branch),
            (_("Approver"), self.approver and get_fullname(self.approver)),
            (_("Client"), self.client),
            (_("People"), ", ".join(a.full_name or a.email for a in self.attendees)),
            (_("Agenda"), self.agenda),
            (_("Reason"), self.cancel_reason if self.status == CANCELLED else None),
        ]
        details = "".join(
            '<tr><td style="padding:4px 12px 4px 0;color:#6b7280;vertical-align:top">'
            f"{escape_html(label)}</td>"
            f'<td style="padding:4px 0">{escape_html(value).replace(chr(10), "<br>")}</td></tr>'
            for label, value in rows
            if value
        )
        join = (
            f'<p><a href="{escape_html(self.join_url)}">{escape_html(_("Join the meeting"))}</a></p>'
            if self.join_url and self.status in (SCHEDULED, IN_PROGRESS)
            else ""
        )
        link = helpdesk_url(
            helpdesk_path(
                self.reference_doctype or self.doctype,
                self.reference_name or self.name,
            )
        )
        return (
            f"<p>{escape_html(intro)}</p>{extra_html}"
            f"<table>{details}</table>{join}"
            f'<p><a href="{link}">{escape_html(_("Open in TBO Support"))}</a></p>'
        )

    @staticmethod
    def is_staff(email: str) -> bool:
        user = frappe.db.get_value("User", {"email": email}, "name")
        return bool(
            user and frappe.db.exists("HD Agent", {"user": user, "is_active": 1})
        )


def _said(text: str | Callable[[str], str], zone: str) -> str:
    """A message as people in `zone` read it."""
    return text(zone) if callable(text) else text


def is_unanswered(row) -> bool:
    """A requested person who has neither approved (Accepted) nor rejected (Declined)
    yet; `row` is an attendee row or a dict of one."""
    return row.get("role") == REQUESTED and row.get("response") not in (
        ACCEPTED,
        DECLINED,
    )


def is_attending(row) -> bool:
    """In the meeting: assigned to it, or requested and approved."""
    return (row.get("role") or ASSIGNED) != REQUESTED or row.get("response") == ACCEPTED


def timing(meeting) -> dict:
    """How long a meeting was planned for, how long it has run (to now while it is in
    progress; None before it starts or once cancelled), and the extra minutes beyond
    its planned length, shown in red. A meeting started late but held for its length
    took no extra time."""
    planned = _minutes(meeting.starts_on, meeting.ends_on)
    ran = None
    if meeting.started_at and meeting.status == IN_PROGRESS:
        ran = _minutes(meeting.started_at, now_datetime())
    elif meeting.started_at and meeting.completed_at and meeting.status == COMPLETED:
        ran = _minutes(meeting.started_at, meeting.completed_at)
    return {
        "planned_minutes": planned,
        "actual_minutes": ran,
        "extra_minutes": max(ran - planned, 0) if ran is not None else 0,
    }


def _minutes(start, end) -> int:
    return max(int((get_datetime(end) - get_datetime(start)).total_seconds() // 60), 0)


def people_in_meetings(starts_on, ends_on, exclude: str | None = None) -> dict:
    """{email: meeting} for everyone already in a meeting that overlaps
    `starts_on`–`ends_on` or comes within MEETING_GAP minutes of it: its attendees
    (the requested ones once they accept) and whoever scheduled it. People get a
    break between meetings, so one ending exactly MEETING_GAP minutes before the
    other starts is the closest that is no clash. A meeting in progress keeps its
    people busy past its end until it is stopped; a completed or cancelled one
    frees them. `exclude` is a meeting being changed."""
    Meeting = frappe.qb.DocType("HD Meeting")
    Attendee = frappe.qb.DocType("HD Meeting Attendee")
    User = frappe.qb.DocType("User")
    after_start = add_to_date(get_datetime(starts_on), minutes=-MEETING_GAP)
    until_end = Meeting.ends_on > after_start
    running = Meeting.status == IN_PROGRESS
    if after_start >= now_datetime():
        # it may still run over, but not up to a time that hasn't come yet
        running &= until_end
    overlapping = (
        Meeting.starts_on < add_to_date(get_datetime(ends_on), minutes=MEETING_GAP)
    ) & (((Meeting.status == SCHEDULED) & until_end) | running)
    if exclude:
        overlapping &= Meeting.name != exclude
    meeting_fields = (Meeting.name, Meeting.subject, Meeting.starts_on, Meeting.ends_on)
    attendees = (
        frappe.qb.from_(Attendee)
        .join(Meeting)
        .on((Attendee.parent == Meeting.name) & (Attendee.parenttype == "HD Meeting"))
        .select(Attendee.email, *meeting_fields)
        .where(overlapping)
        .where(
            Attendee.role.isnull()
            | (Attendee.role != REQUESTED)
            | (Attendee.response == ACCEPTED)
        )
    )
    schedulers = (
        frappe.qb.from_(Meeting)
        .join(User)
        .on(User.name == Meeting.scheduled_by)
        .select(User.email, *meeting_fields)
        .where(overlapping)
    )
    busy = {}
    rows = attendees.run(as_dict=True) + schedulers.run(as_dict=True)
    for row in sorted(rows, key=lambda r: r.starts_on):
        busy.setdefault((row.pop("email") or "").lower(), row)
    busy.pop("", None)
    return busy


def send_reminders():
    """Every minute: the people in a meeting and its organizer are reminded before it
    starts (HD Meeting Settings), the organizer again when it is due to start, and
    once more if it passes its end without being stopped."""
    now = now_datetime()
    minutes = cint(
        frappe.db.get_single_value("HD Meeting Settings", "reminder_minutes")
    )
    if minutes:
        # the scheduler runs every few minutes (4 on Frappe Cloud), so a meeting is
        # reminded of on the last run before it is `minutes` away: never later
        ahead = add_to_date(now, minutes=minutes, seconds=get_scheduler_tick())
        _remind(
            {"status": SCHEDULED, "starts_on": ("between", [now, ahead])},
            {
                "reminder_sent": "send_reminder",
                "organizer_reminder_sent": "remind_organizer_before",
            },
        )
    _remind(
        {"status": SCHEDULED, "starts_on": ("<=", now), "ends_on": (">", now)},
        {"start_reminder_sent": "remind_organizer_at_start"},
    )
    _remind(
        {
            "status": ("in", [SCHEDULED, IN_PROGRESS]),
            # a day back at most: an old meeting nobody closed is not worth an email now
            "ends_on": ("between", [add_to_date(now, days=-1), now]),
        },
        {"overrun_reminder_sent": "remind_organizer_overrun"},
    )


def _remind(filters: dict, reminders: dict[str, str]):
    """Sends the `reminders` ({flag: method}) whose flag is still unset to the
    meetings matching `filters`.

    Each flag is written before its reminder goes out, straight to the database: the
    meeting isn't saved, so its checks (an earlier meeting it follows that has since
    been cancelled, a client since deleted) can't stop a reminder. Each reminder is
    sent on its own: one that fails is logged and not tried again, so nobody gets
    the same email every run, and the other meetings are still reminded.
    """
    names = frappe.get_all(
        "HD Meeting",
        filters=filters,
        or_filters=dict.fromkeys(reminders, 0),
        pluck="name",
    )
    for name in names:
        meeting = frappe.get_doc("HD Meeting", name)
        for flag, method in reminders.items():
            if meeting.get(flag):
                continue
            frappe.db.set_value("HD Meeting", name, flag, 1, update_modified=False)
            savepoint = f"meeting_reminder_{frappe.generate_hash(length=8)}"
            frappe.db.savepoint(savepoint)
            try:
                getattr(meeting, method)()
            except Exception:  # noqa: BLE001 - one meeting must not block the others
                # an email sent at once (`now`) has committed, and with it dropped the
                # savepoint: there is nothing left to undo then
                with contextlib.suppress(Exception):
                    frappe.db.rollback(save_point=savepoint)
                meeting.log_error("Meeting reminder failed")


def sync_with_outlook():
    """Every 15 minutes: upcoming meetings take the changes made in Outlook.

    Each meeting is saved on its own, so one that can't be saved (its ticket was
    deleted, Outlook sent something the hub refuses) is logged and skipped
    without undoing the others. Only a failure every call would hit stops the run.
    """
    if not teams_meetings.is_enabled():
        return
    names = frappe.get_all(
        "HD Meeting",
        filters={
            "status": SCHEDULED,
            "external_id": ("is", "set"),
            # every upcoming meeting: one far away may have been moved closer in Outlook
            "ends_on": (">=", add_to_date(now_datetime(), days=-1)),
        },
        order_by="starts_on asc",
        limit=MAX_SYNCED_MEETINGS,
        pluck="name",
    )
    for name in names:
        savepoint = f"meeting_sync_{frappe.generate_hash(length=8)}"
        frappe.db.savepoint(savepoint)
        try:
            sync_meeting(name)
        except teams_meetings.GraphError as e:
            frappe.db.rollback(save_point=savepoint)
            frappe.log_error(title="Teams meeting sync failed")
            if e.is_global:
                return
        except requests.RequestException:
            frappe.db.rollback(save_point=savepoint)
            frappe.log_error(title="Teams meeting sync failed")
            return
        except Exception:  # noqa: BLE001 - one meeting must not block the others
            frappe.db.rollback(save_point=savepoint)
            frappe.log_error(title=f"Teams meeting {name} not synced")
        else:
            frappe.db.commit()  # nosemgrep - each meeting stands on its own, see docstring


def sync_meeting(name: str):
    meeting = frappe.get_doc("HD Meeting", name)
    changes, changed = meeting.sync_from_outlook()
    if not changed:
        return
    meeting.save(ignore_permissions=True)
    if changes:
        meeting.note_on_reference(
            _("Teams meeting {0} changed in Outlook: {1}").format(
                meeting.subject, ", ".join(changes)
            )
        )


# who reads a meeting outside the Meetings page (the REST API, reports, Link fields)
READ_PERMISSIONS = ("read", "print", "email", "report", "export")


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
    """Reading a meeting follows the Meetings page (`can_view_meeting`): its
    organizer, the people in it, whoever may read its ticket or task, managers and
    project leads. Anything else is left to role permissions (True defers to them: on
    Frappe v16 None refuses)."""
    from helpdesk.api.meetings import can_view_meeting

    if ptype and ptype not in READ_PERMISSIONS:
        return True
    return can_view_meeting(doc, user or frappe.session.user)


def permission_query(user: str | None = None) -> str | None:
    """The meetings `has_permission` lets `user` read, for lists and reports. A ticket
    or task only shared with them (not visible by its own rules) doesn't count here."""
    from helpdesk.api.meetings import sees_every_meeting
    from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import (
        permission_query as ticket_query,
    )
    from helpdesk.tasky.permissions import task_query

    user = user or frappe.session.user
    email = (frappe.db.get_value("User", user, "email") or "").lower()
    meeting = "`tabHD Meeting`"
    theirs = [
        f"{meeting}.`scheduled_by` = {frappe.db.escape(user)}",
        f"{meeting}.`approver` = {frappe.db.escape(user)}",
        f"{meeting}.`name` in (select `parent` from `tabHD Meeting Attendee` "
        f"where `parenttype` = 'HD Meeting' and `email` = {frappe.db.escape(email)})",
    ]
    # another company's meetings only for the people in them (docs/companies.md)
    company = company_or_own(f"{meeting}.`division`", " or ".join(theirs), user)
    if sees_every_meeting(user):
        return company
    conditions = list(theirs)
    for doctype, readable in (
        ("HD Ticket", ticket_query(user)),
        ("Task", task_query(user)),
    ):
        where = f" where {readable}" if readable else ""
        conditions.append(
            f"({meeting}.`reference_doctype` = {frappe.db.escape(doctype)} "
            f"and {meeting}.`reference_name` in (select `name` from `tab{doctype}`{where}))"
        )
    visible = "(" + " or ".join(conditions) + ")"
    return f"{visible} and {company}" if company else visible
