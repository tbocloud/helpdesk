import json
import uuid
from datetime import timedelta
from email.utils import parseaddr

import frappe
from bs4 import BeautifulSoup, Comment
from frappe import _
from frappe.core.page.permission_manager.permission_manager import remove
from frappe.desk.form.assign_to import add as assign
from frappe.desk.form.assign_to import clear as clear_all_assignments
from frappe.desk.form.assign_to import get as get_assignees
from frappe.model.document import Document
from frappe.permissions import add_permission, update_permission_property
from frappe.query_builder import DocType, Order
from frappe.utils import (
    add_to_date,
    cint,
    format_datetime,
    get_fullname,
    getdate,
    now_datetime,
    validate_email_address,
)
from pypika.functions import Count
from pypika.queries import Query
from pypika.terms import Criterion

from helpdesk import inbox_purposes
from helpdesk.automation import automation_user
from helpdesk.consts import ALERT_TICKET_TYPE
from helpdesk.content_team import sees_no_tickets
from helpdesk.divisions import can_see_division, company_or_own, record_company
from helpdesk.helpdesk.doctype.hd_customer.hd_customer import (
    add_customer_contact,
    can_set_ticket_owner,
    customer_for_email,
)
from helpdesk.helpdesk.doctype.hd_settings.helpers import (
    get_default_email_content,
    is_email_content_empty,
)
from helpdesk.helpdesk.doctype.hd_ticket_activity.hd_ticket_activity import (
    log_ticket_activity,
)
from helpdesk.helpdesk.utils.email import (
    default_outgoing_email_account,
    default_ticket_outgoing_email_account,
)
from helpdesk.utils import (
    add_assignment,
    capture_event,
    get_agents_team,
    get_customers,
    get_doc_room,
    is_admin,
    is_agent,
    is_chat_placeholder_email,
    publish_event,
    remove_assignment,
    strip_chat_placeholders,
)
from helpdesk.work_reminders import (
    SKIP,
    _agent_managers,
    _assignees,
    enabled_users,
    helpdesk_path,
    new_notification,
    notify_users,
)

from ..hd_notification.utils import clear as clear_notifications
from ..hd_service_level_agreement.utils import get_sla

LOW_RATING_STARS = 2


class HDTicket(Document):
    @property
    def default_open_status(self):
        return frappe.db.get_value(
            "HD Service Level Agreement",
            self.sla,
            "default_ticket_status",
        ) or frappe.db.get_single_value("HD Settings", "default_ticket_status")

    @property
    def ticket_reopen_status(self):
        return frappe.db.get_value(
            "HD Service Level Agreement",
            self.sla,
            "ticket_reopen_status",
        ) or frappe.db.get_single_value("HD Settings", "ticket_reopen_status")

    def publish_update(self):
        room = get_doc_room("HD Ticket", self.name)
        publish_event(
            "helpdesk:ticket-update", room=room, data={"ticket_id": self.name}
        )

    def autoname(self):
        return self.name

    def before_insert(self):
        self.apply_intake_rules()
        self.generate_key()
        self.set_company()

    def before_validate(self):
        self.check_update_perms()
        self.set_ticket_type()
        self.set_raised_by()
        self.set_priority()
        self.set_first_responded_on()
        self.set_feedback_values()
        self.set_default_status()
        self.set_status_category()
        self.set_sla()

        self.validate_portal_contact()
        self.set_contact()
        self.set_customer()
        self.set_customer_from_domain()

    def validate(self):
        self.validate_feedback()
        self.check_customer_closes()

    def set_company(self):
        """An agent's ticket takes their company; one a customer raises gets a company when
        it is assigned (divisions.follow_assignee)."""
        if not self.division:
            self.division = record_company(people=[frappe.session.user])

    def customer_confirms_on_their_site(self) -> bool:
        """A ticket the customer follows in their own ERP (raised there or in its chat): it is
        closed when they confirm the fix there (Phase 13), never by the team."""
        from helpdesk.copilot.conversation import for_ticket

        return bool(
            self.get("custom_qcs_connection")
            and (self.get("custom_client_ticket") or for_ticket(self.name))
        )

    def check_customer_closes(self):
        if (
            self.status != "Closed"
            or not self.has_value_changed("status")
            or self.is_merged
            or self.flags.closed_by_customer
            or self.get("custom_customer_confirmation") == "Confirmed"
            or not self.customer_confirms_on_their_site()
        ):
            return
        frappe.throw(
            _(
                "The customer closes this ticket when they confirm the fix on their site. Mark it Resolved instead."
            ),
            title=_("Only the customer closes this ticket"),
        )

    def before_save(self):
        self.apply_sla()
        if not self.is_new():
            self.handle_ticket_activity_update()

        self.handle_email_feedback()
        if self.is_new():
            self.raised_outside_working_hours = (
                self.is_currently_outside_working_hours()
            )

    def _get_rendered_template(
        self, content: str, default_content: str, args: dict[str, str] | None = None
    ):
        if args is None:
            args = dict()
        template_args = {
            "doc": self.as_dict(),
        }
        for key, value in args.items():
            template_args[key] = value
        return frappe.render_template(
            default_content if is_email_content_empty(content) else content,
            template_args,
        )

    def handle_email_feedback(self):
        if not self.should_request_feedback():
            return

        last_communication = self.get_last_communication()

        url = f"{frappe.utils.get_url()}/ticket-feedback/new?key={self.key}"
        feedback_email_content = frappe.db.get_single_value(
            "HD Settings", "feedback_email_content"
        )
        default_feedback_email_content = get_default_email_content("share_feedback")
        try:
            frappe.sendmail(
                recipients=[self.raised_by],
                subject=f"Re: {self.subject}",
                message=self._get_rendered_template(
                    feedback_email_content,
                    default_feedback_email_content,
                    {"url": url},
                ),
                reference_doctype="HD Ticket",
                reference_name=self.name,
                now=True,
                in_reply_to=last_communication.name if last_communication else None,
                reply_to=self.reply_to_address(),
                email_headers={"X-Auto-Generated": "hd-email-feedback"},
            )
            frappe.msgprint(_("Feedback email has been sent to the customer"))
        except Exception as e:
            frappe.throw(_("Could not send feedback email,due to: {0}").format(e))
        self.feedback_requested_on = now_datetime()

    def should_request_feedback(self) -> bool:
        """Once per ticket, to a customer's real address: on the feedback status of HD
        Settings, or, with Ask for Feedback on Close (Settings → Ticket intake), when the
        ticket is closed without ever reaching that status (docs/ticket-intake.md)."""
        if (
            self.is_new()
            or self.via_customer_portal
            or self.feedback_rating
            or self.feedback_requested_on
            or self.flags.skip_feedback
            or not self.has_value_changed("status")
            or not self.key
            or self.has_chat_only_contact()
            or not self.is_customer_sender()
        ):
            return False

        [is_email_feedback_enabled, email_feedback_status] = frappe.get_cached_value(
            "HD Settings",
            "HD Settings",
            ["enable_email_ticket_feedback", "send_email_feedback_on_status"],
        )
        if not cint(is_email_feedback_enabled):
            return False
        feedback_status = email_feedback_status or "Closed"
        if self.status == feedback_status:
            return True
        return (
            self.status == "Closed"
            and bool(
                frappe.db.get_single_value("HD Intake Settings", "feedback_on_close")
            )
            and not self.reached_status(feedback_status)
        )

    def is_customer_sender(self) -> bool:
        """A person outside the team: not an alert, an agent or an automated sender."""
        from helpdesk.email_filter import is_unwanted_sender

        email = parseaddr(self.raised_by or "")[1]
        return (
            not self.is_alert()
            and bool(validate_email_address(email))
            and not is_agent(email)
            and not is_unwanted_sender(email)
        )

    def reached_status(self, status: str) -> bool:
        return bool(
            frappe.db.exists(
                "HD Ticket Activity",
                {"ticket": str(self.name), "action": f"set status to {status}"},
            )
        )

    def after_insert(self):

        # Telemetry Event
        self.capture_ticket_created_telemetry_events()
        publish_event("helpdesk:new-ticket")

        if self.get("description"):
            self.create_communication_via_contact(self.description, new_ticket=True)
            self.handle_inline_media_new_ticket()

        send_ack_email = frappe.db.get_single_value(
            "HD Settings", "send_acknowledgement_email"
        )
        if (
            not self.via_customer_portal
            and not frappe.flags.initial_sync
            and not self.flags.skip_acknowledgement  # raised from a Copilot chat: a person writes first
            and send_ack_email
            and not self.has_chat_only_contact()
            and not self.is_alert()
        ):
            self.send_acknowledgement_email()

        self.link_sender_to_customer()
        self.assign_customer_owner()
        self.announce_alert()

    def capture_ticket_created_telemetry_events(self):
        if self.subject == "Welcome to Helpdesk":
            return

        capture_event("ticket_created")
        if not self.via_customer_portal:
            capture_event("ticket_created_via_email")
        if self.via_customer_portal and not is_agent():
            capture_event("ticket_created_via_customer")

        if self.ticket_split_from:
            log_ticket_activity(
                self.name,
                "split the ticket from #{0}".format(self.ticket_split_from),
            )
            capture_event("ticket_split")

    def on_update(self):
        self.notify_ticket_update()
        self.remove_assignment_if_not_in_team()
        self.assign_owner_of_customer_set_later()
        self.alert_low_rating()
        self.publish_update()
        self.capture_update_telemetry_events()

    def alert_low_rating(self):
        """A customer's rating of LOW_RATING_STARS or less reaches the assignees,
        Agent Managers and the team's chat channel, while it can still be put right."""
        rating = self.feedback_rating or 0
        if not rating or rating * 5 > LOW_RATING_STARS:
            return
        if not self.has_value_changed("feedback_rating"):
            return
        subject = _("Low rating ({0}/5) from {1}: Ticket #{2}: {3}").format(
            round(rating * 5),
            self.customer or self.raised_by,
            self.name,
            self.subject,
        )
        if self.feedback:
            subject += f" ({self.feedback})"
        notify_users(
            [*_assignees(self._assign), *_agent_managers()],
            "HD Ticket",
            self.name,
            subject,
            escalate=True,
        )

    def notify_ticket_update(self):
        """Resolved, closed, reopened or a customer's reply: one panel notice to each
        follower, never to whoever made the change (docs/ticket-owners.md). No chat
        message or email: these come often, and the follow-ups chase what is late."""
        message = self.ticket_update_message()
        # used once: a later save of this document is a change of its own
        reply = self.flags.pop("customer_reply", None)
        self.flags.pop("skip_update_notice", None)
        if not message:
            return
        for user in self.ticket_followers():
            new_notification(
                user,
                "HD Ticket",
                self.name,
                message,
                helpdesk_path("HD Ticket", self.name),
                notification_type="Ticket Update",
                user_from=frappe.session.user,
                dedupe_key=reply,
                deliver=False,
            )

    def ticket_update_message(self) -> str | None:
        """What changed, in one line, or None when nothing worth a notice did. A reply
        that reopens the ticket is told once, as the reply."""
        if self.flags.skip_update_notice:
            return None
        if self.flags.customer_reply:
            return _("{0} replied on #{1}: {2}").format(
                self.customer or self.contact or self.raised_by,
                self.name,
                self.subject,
            )
        previous = self.get_doc_before_save()
        if not previous or not self.has_value_changed("status"):
            return None
        actor = frappe.session.user
        by = None if actor in SKIP else get_fullname(actor)
        if self.status_category == "Open" and previous.status_category != "Open":
            if by:
                return _("{0} reopened #{1}: {2}").format(by, self.name, self.subject)
            return _("#{0} was reopened: {1}").format(self.name, self.subject)
        if self.status_category == "Resolved":
            if by:
                return _("{0} marked #{1} {2}: {3}").format(
                    by, self.name, self.status, self.subject
                )
            return _("#{0} was marked {1}: {2}").format(
                self.name, self.status, self.subject
            )
        return None

    def ticket_followers(self) -> list[str]:
        """The assignees and the customer's ticket owner, plus the backup while they
        cover for the owner; not the person making the change. A Sales Employee among
        them is skipped by new_notification. An infrastructure alert's updates never go to
        the customer's ticket owner (the owner, 28 Nov 2026)."""
        people = set(_assignees(self._assign))
        if self.customer and not self.is_alert():
            customer = frappe.get_doc("HD Customer", self.customer)
            people.add(customer.ticket_owner)
            pick = customer.ticket_owner_today()
            if pick and pick["backup"]:
                people.add(pick["user"])
        people.discard(frappe.session.user)
        return enabled_users(people)

    def mark_customer_reply(self, c):
        """Flag a customer's message for notify_ticket_update, keyed by the
        Communication. The message that opened the ticket isn't a reply, and a
        Communication saved again (an incoming email is saved twice) isn't a new one."""
        key = f"ticket-reply:{c.name}"
        earlier = frappe.db.exists(
            "Communication",
            {
                "reference_doctype": "HD Ticket",
                "reference_name": str(self.name),
                "sent_or_received": "Received",
                "name": ("!=", c.name),
                "creation": ("<", c.creation),
            },
        )
        if earlier and not frappe.db.exists("HD Notification", {"dedupe_key": key}):
            self.flags.customer_reply = key

    def notify_agent(self, agent, notification_type="Assignment"):
        frappe.get_doc(
            frappe._dict(
                doctype="HD Notification",
                user_from=frappe.session.user,
                reference_ticket=self.name,
                user_to=agent,
                notification_type=notification_type,
            )
        ).insert(ignore_permissions=True)

    def capture_update_telemetry_events(self):
        capture_event("ticket_updated")

        if self.has_value_changed("status"):
            capture_event("ticket_status_updated")
        if (
            self.has_value_changed("status_category")
            and self.status_category == "Resolved"
        ):
            capture_event("ticket_resolved")

    def set_ticket_type(self):
        if self.ticket_type:
            return
        self.ticket_type = (
            frappe.db.get_single_value("HD Settings", "default_ticket_type") or ""
        )

    def set_raised_by(self):
        if self.raised_by:
            return
        self.raised_by = frappe.session.user

    def validate_portal_contact(self) -> None:
        """Block non-agent users from attributing a ticket to another contact.

        Agents are unrestricted, and so are system channels like email intake,
        which run as Administrator.
        """
        if is_agent():
            return
        if not self.contact:
            return
        if not self.is_new() and not self.has_value_changed("contact"):
            return

        if self.contact != self.get_session_contact():
            frappe.throw(
                _("You can only raise tickets for your own contact."),
                frappe.PermissionError,
            )

    def get_session_contact(self) -> str | None:
        """Resolve the Contact owned by the current session user.

        Match strictly on the ``user`` link. Fall back to the email only when
        it is the session user's own verified email and the Contact is not
        already linked to a different user, so an unrelated record that merely
        shares the email can never satisfy the ownership check.
        """
        contact = frappe.db.get_value("Contact", {"user": frappe.session.user})
        if contact:
            return contact

        user_email = frappe.db.get_value("User", frappe.session.user, "email")
        if not user_email:
            return None
        return frappe.db.get_value(
            "Contact", {"email_id": user_email, "user": ("in", ("", None))}
        )

    def set_contact(self):
        email_id = parseaddr(self.raised_by)[1]
        # flake8: noqa
        if email_id:
            if not self.contact:
                contact = frappe.db.get_value("Contact", {"email_id": email_id})
                if contact:
                    self.contact = contact

    def set_customer(self):
        if not frappe.db.get_single_value(
            "HD Settings", "auto_set_customer_from_contact"
        ):
            return

        # For existing tickets, only validate if customer value has changed
        if not self.is_new() and not self.has_value_changed("customer"):
            return

        contact_customers = get_customers(contact=self.contact) if self.contact else []

        if self.customer:
            if self.customer not in contact_customers and not is_agent():
                frappe.throw(
                    _(
                        "The selected customer {0} is not linked to the contact {1}."
                        "Please select a valid customer or update the contact's linked customers."
                    ).format(self.customer, self.contact),
                    frappe.ValidationError,
                )
            return

        # Auto-set customer only for new tickets
        if self.is_new() and self.contact:
            if len(contact_customers) == 1:
                self.customer = contact_customers[0]
            elif (
                len(contact_customers) > 1
                and not is_agent()
                and self.via_customer_portal
            ):
                frappe.throw(
                    _(
                        "The contact {0} is linked to multiple customers. Please select the customer manually."
                    ).format(self.contact),
                    frappe.ValidationError,
                )

    def set_customer_from_domain(self):
        """A new ticket without a customer gets the one whose email domain is the
        sender's, never for public mail domains or an agent's own ticket
        (docs/ticket-intake.md)."""
        if not self.is_new() or self.customer or self.is_alert():
            return
        email = parseaddr(self.raised_by or "")[1]
        if is_agent(email) or not frappe.db.get_single_value(
            "HD Intake Settings", "match_customer_by_domain"
        ):
            return
        self.customer = customer_for_email(email)
        self.flags.customer_from_domain = bool(self.customer)

    def link_sender_to_customer(self):
        """The sender of a ticket matched to a customer by domain becomes one of its
        contacts, so their next ticket finds the customer through the contact."""
        if not self.flags.customer_from_domain:
            return
        email = parseaddr(self.raised_by or "")[1]
        if email and not is_chat_placeholder_email(email):
            add_customer_contact(self.customer, email.lower())

    def set_priority(self):
        if self.priority:
            return
        self.priority = frappe.get_cached_value(
            "HD Ticket Type", self.ticket_type, "priority"
        ) or frappe.get_cached_value("HD Settings", "HD Settings", "default_priority")

    def set_first_responded_on(self):
        if self.is_new():
            return
        if self.first_responded_on:
            return

        old_status_category = (
            self.get_doc_before_save().status_category
            if self.get_doc_before_save()
            else None
        )
        is_closed_or_resolved = (
            old_status_category == "Open" and self.status_category == "Resolved"
        )

        if self.status_category == "Paused" or is_closed_or_resolved:
            self.first_responded_on = frappe.utils.now_datetime()

    def set_feedback_values(self):
        if not self.feedback:
            return
        feedback_option = frappe.get_doc("HD Ticket Feedback Option", self.feedback)
        self.feedback_rating = feedback_option.rating

    @property
    def has_agent_replied(self):
        return frappe.db.exists(
            "Communication",
            {
                "reference_doctype": "HD Ticket",
                "reference_name": self.name,
                "sent_or_received": "Sent",
            },
        )

    def validate_feedback(self):
        is_feedback_mandatory = frappe.get_cached_value(
            "HD Settings", "HD Settings", "is_feedback_mandatory"
        )
        if (
            self.feedback_rating
            or self.status_category != "Resolved"
            or is_agent()
            or not self.has_agent_replied
            or not is_feedback_mandatory
        ):
            return

        frappe.throw(
            _("Ticket must be resolved with a feedback"), frappe.ValidationError
        )

    def check_update_perms(self):
        if self.is_new() or is_agent() or not self.via_customer_portal:
            return
        old_doc = self.get_doc_before_save()
        is_closed = old_doc.status == "Closed"
        is_rated = bool(old_doc.feedback)
        if is_closed or is_rated:
            text = _("Closed or rated tickets cannot be updated by non-agents")
            frappe.throw(text, frappe.PermissionError)

    def handle_ticket_activity_update(self):
        """
        Handles the ticket activity update.
        Should be called inside on_update
        """
        field_maps = {
            "status": "status",
            "priority": "priority",
            "agent_group": "team",
            "ticket_type": "type",
            "contact": "contact",
            "sla": "SLA",
        }
        for field in [
            "status",
            "priority",
            "agent_group",
            "contact",
            "ticket_type",
            "sla",
        ]:
            if self.has_value_changed(field):
                value = self.as_dict()[field]
                if not value:
                    msg = f"cleared {field_maps[field]}"
                else:
                    msg = f"set {field_maps[field]} to {value}"

                log_ticket_activity(self.name, msg)

    def generate_key(self):
        self.key = uuid.uuid4()

    def remove_assignment_if_not_in_team(self):
        """
        Removes the assignment if the agent is not in the team.
        Should be called inside on_update
        """
        # a new ticket has no team change; its customer's ticket owner may be outside
        # the team (docs/ticket-owners.md)
        # nor does routing after triage, which never takes an assignment away
        if self.is_new() or self.flags.in_insert or self.flags.keep_assignment:
            return
        # a customer's ticket or an alert follows its owners and Copilot People, never the
        # team's rule (overrides/assignment_rule.get_ticket_user): a team change keeps its
        # people (review of 30 Nov 2026)
        # (a Messages chat keeps its front desk's team rule)
        if self.get("custom_section") != "Messages" and (
            self.customer or self.ticket_type == ALERT_TICKET_TYPE
        ):
            return
        if not self.agent_group or (hasattr(self, "_assign") and not self._assign):
            return
        if self.has_value_changed("agent_group") and self.status_category == "Open":
            current_assigned_agent = self.get_assigned_agent()
            if not current_assigned_agent:
                return
            is_agent_in_assigned_team = self.agent_in_assigned_team(
                current_assigned_agent, self.agent_group
            )

            if (
                not is_agent_in_assigned_team
            ) and self.users_present_in_team_assignment_rule():
                clear_all_assignments("HD Ticket", self.name)

    def agent_in_assigned_team(self, agent, team):
        return frappe.db.exists(
            "HD Team Member",
            {
                "parent": team,
                "user": agent,
            },
        )

    def users_present_in_team_assignment_rule(self):
        if not self.agent_group:
            return False

        assignment_rule = frappe.db.get_value(
            "HD Team", self.agent_group, "assignment_rule"
        )
        if not assignment_rule:
            return False

        is_disabled = frappe.db.get_value(
            "Assignment Rule", assignment_rule, "disabled"
        )
        if is_disabled:
            return False

        users = frappe.get_all(
            "Assignment Rule User", filters={"parent": assignment_rule}
        )
        if not users:
            return False

        return True

    @frappe.whitelist()
    def assign_agent(self, agent: str):
        assign({"assign_to": [agent], "doctype": "HD Ticket", "name": self.name})

        if frappe.session.user != agent:
            self.notify_agent(agent, "Assignment")

    def assign_customer_owner(self, beside_people: bool = False):
        """Give a new ticket to its people (the owner, 28 Nov 2026; docs/ticket-owners.md).

        A customer's ticket: its ticket owner, else the backup while the owner is away
        (`ticket_assignment.pick`), and beside them the ticket's developer from Copilot People
        (`people.for_ticket`: the customer's own Developers, then the common Seniors, then the
        common Developers, taking turns). With neither owner nor backup working, the project
        coordinators choose (`people.tell_coordinators`); never the project team, "the least
        busy" or the team's rotation. An infrastructure alert: Infrastructure, then
        Infrastructure Senior (else the coordinators choose).

        Runs in after_insert, before Frappe's Assignment Rules (an on_update doc event), which
        skip a ticket that already has an open assignment, so the owner wins over the team
        round robin. A rule's assignment that got in first is withdrawn; a person's is kept,
        and then nobody is added, unless `beside_people` (Move to Support: the front desk's
        person keeps it and the customer's people join). Called again (06:45, a customer set
        later) it adds only who is missing.
        """
        # a Messages chat goes to its front-desk team; Move to Support calls this then
        if self.get("custom_section") == "Messages":
            return
        if not self.customer and not self.is_alert():
            return
        from helpdesk import ticket_assignment
        from helpdesk.copilot import people

        open_todos = self.open_assignments()
        ours = automation_user()
        if not beside_people and any(
            not todo.assignment_rule and todo.assigned_by != ours for todo in open_todos
        ):
            return
        # every rule ToDo goes, even one for the owner, so the assignment is the owner's
        for todo in open_todos:
            if todo.assignment_rule:
                remove_assignment(
                    "HD Ticket", self.name, todo.allocated_to, ignore_permissions=True
                )
        have = {todo.allocated_to for todo in open_todos if not todo.assignment_rule}
        if not self.is_alert():
            customer = frappe.get_doc("HD Customer", self.customer)
            pick = ticket_assignment.pick(customer)
            if pick and pick["user"] not in have:
                self.give_to(pick["user"])
                have.add(pick["user"])
                self.log_owner_assignment(pick, customer.name)
                self.notify_ticket_owner(pick)
                self.notify_backup_owner(pick, customer.backup_ticket_owner)
                ticket_assignment.tell_chat_about(self.name, pick, customer.name)
        found = people.for_ticket(self.customer, self.name)
        if found["no_developer"] or not found["user"] or found["user"] in have:
            return
        self.give_to(found["user"])
        name = get_fullname(found["user"])
        activity = log_ticket_activity(
            self.name, _("assigned {0}: {1}").format(name, found["why"])
        )
        # credited to the automation user, not whoever's session created the ticket
        activity.db_set("owner", automation_user(), update_modified=False)
        self.notify_assignee(found)
        ticket_assignment.chat_line(
            self.name, _("Assigned to {0}: {1}.").format(name, found["why"])
        )

    def give_to(self, user: str):
        """One more assignee, by TBO AI."""
        add_assignment(
            {
                "assign_to": [user],
                "doctype": "HD Ticket",
                "name": self.name,
                "assigned_by": automation_user(),
            },
            ignore_permissions=True,
        )
        # the ToDo wrote _assign to the database; keep this copy in step with it, so a
        # later save of this document in the same request doesn't write the old value back
        self.update({"_assign": frappe.db.get_value("HD Ticket", self.name, "_assign")})

    def assign_owner_of_customer_set_later(self):
        """A ticket that came in without a customer and is still unassigned gets the
        owner once, when its customer is first set; later changes never reassign. With no
        owner or backup working, its coordinators are asked to choose, as for a new ticket
        (review of 30 Nov 2026)."""
        from helpdesk.copilot import people

        if self.flags.in_insert:
            return
        previous = self.get_doc_before_save()
        if not previous or previous.customer or not self.customer:
            return
        if self.open_assignments():
            return
        self.assign_customer_owner()
        if people.waits_for_a_choice(self):
            frappe.enqueue(
                "helpdesk.copilot.people.tell_coordinators",
                queue="short",
                ticket=self.name,
                enqueue_after_commit=True,
                now=frappe.flags.in_test,
            )

    def open_assignments(self) -> list:
        return frappe.get_all(
            "ToDo",
            filters={
                "reference_type": "HD Ticket",
                "reference_name": str(self.name),
                "status": "Open",
            },
            fields=["allocated_to", "assignment_rule", "assigned_by"],
        )

    def notify_assignee(self, found: dict):
        """The assignee's notice: the helpdesk panel plus a Teams DM (or email) through
        notify_users. A plain assignment sends no chat message, so this is the only one.
        None when they raised the ticket themselves."""
        user = found["user"]
        if user in self.raisers():
            return
        if found.get("alert"):
            first = _("New alert #{0} assigned to you: {1}").format(
                self.name, self.subject
            )
        else:
            first = _("New ticket #{0} from {1} assigned to you: {2}").format(
                self.name, self.customer, self.subject
            )
        lines = [first]
        details = [_("Priority: {0}").format(self.priority)] if self.priority else []
        if self.response_by:
            details.append(
                _("First response due {0}").format(
                    format_datetime(self.response_by, "d MMM, HH:mm")
                )
            )
        if details:
            lines.append(" · ".join(details))
        lines.append(_("Why you: {0}.").format(found["why"]))
        notify_users(
            [user],
            "HD Ticket",
            self.name,
            "\n".join(lines),
            notification_type="New Ticket",
        )

    def log_owner_assignment(self, pick: dict, customer: str):
        """The activity line, credited to the automation user, not whoever's session
        created the ticket (a portal customer, an email, a job)."""
        from helpdesk.ticket_assignment import why_text

        name = get_fullname(pick["user"])
        why = why_text(pick)
        if pick.get("step") == "project":
            action = (
                _("assigned {0}, the least busy on {1}'s project team ({2})").format(
                    name, customer, why
                )
                if why
                else _("assigned {0}, the least busy on {1}'s project team").format(
                    name, customer
                )
            )
        elif not pick["backup"]:
            action = _("assigned {0}, ticket owner of {1}").format(name, customer)
        else:
            action = _("assigned {0}, backup ticket owner of {1} ({2})").format(
                name, customer, why
            )
        activity = log_ticket_activity(self.name, action)
        activity.db_set("owner", automation_user(), update_modified=False)

    def notify_ticket_owner(self, pick: dict):
        """The owner's notice: the helpdesk panel plus a Teams DM (or email) through
        notify_users. A plain assignment sends no chat message, so this is the only one.
        None when they raised the ticket themselves.
        """
        if pick["user"] in self.raisers():
            return
        lines = [
            _("New ticket #{0} from {1} assigned to you: {2}").format(
                self.name, self.customer, self.subject
            )
        ]
        details = [_("Priority: {0}").format(self.priority)] if self.priority else []
        if self.response_by:
            details.append(
                _("First response due {0}").format(
                    format_datetime(self.response_by, "d MMM, HH:mm")
                )
            )
        if details:
            lines.append(" · ".join(details))
        if pick.get("step") == "project":
            lines.append(
                _(
                    "You're on {0}'s project team and the least busy there today."
                ).format(self.customer)
            )
        elif pick["backup"]:
            lines.append(
                _("You're the backup owner while {0} is away.").format(
                    get_fullname(pick["away"])
                )
            )
        notify_users(
            [pick["user"]],
            "HD Ticket",
            self.name,
            "\n".join(lines),
            notification_type="New Ticket",
        )

    def notify_backup_owner(self, pick: dict, backup: str | None):
        """While the owner takes a new ticket, the backup sees it in the panel only (no
        Teams message, to keep it quiet), so they know the customer's work when they
        cover. When the backup takes it, the owner is on leave or inactive and hears
        nothing."""
        if pick["backup"] or not backup or backup in self.raisers():
            return
        if not enabled_users([backup]):
            return
        new_notification(
            backup,
            "HD Ticket",
            self.name,
            _("New ticket #{0} from {1} for {2} (you're the backup): {3}").format(
                self.name, self.customer, get_fullname(pick["user"]), self.subject
            ),
            helpdesk_path("HD Ticket", self.name),
            notification_type="New Ticket",
            deliver=False,
        )

    def raisers(self) -> set:
        """Who raised the ticket: nobody is told about a ticket they raised themselves."""
        return {self.owner, self.raised_by}

    def get_assigned_agents(self):
        assignees = get_assignees({"doctype": "HD Ticket", "name": self.name})
        if len(assignees) > 0:
            names = [assignee.owner for assignee in assignees]
            return frappe.get_all("HD Agent", filters={"name": ["in", names]})

    def get_assigned_agent(self):
        # TODO: deprecate this
        # for some reason _assign is not set, maybe a framework bug?
        if hasattr(self, "_assign") and self._assign:
            assignees = json.loads(self._assign)
            if len(assignees) > 0:
                # TODO: temporary fix, remove this when only agents can be assigned to ticket
                exists = frappe.db.exists("HD Agent", assignees[0])
                if exists:
                    return assignees[0]

        assignees = get_assignees({"doctype": "HD Ticket", "name": self.name})
        if len(assignees) > 0:
            # TODO: temporary fix, remove this when only agents can be assigned to ticket
            return frappe.db.exists("HD Agent", assignees[0].owner)

        return None

    def on_trash(self):
        activities = frappe.db.get_all("HD Ticket Activity", {"ticket": self.name})
        for activity in activities:
            frappe.db.delete("HD Ticket Activity", activity)

        comments = frappe.db.get_all(
            "HD Ticket Comment", {"reference_ticket": self.name}
        )
        for comment in comments:
            frappe.db.delete("HD Ticket Comment", comment)

    def has_chat_only_contact(self) -> bool:
        """A chat contact without an email: mail to its stand-in address would only bounce."""
        return is_chat_placeholder_email(self.raised_by)

    def skip_email_workflow(self):
        skip: str = frappe.get_value("HD Settings", None, "skip_email_workflow") or "0"

        return bool(int(skip))

    def _emails_reply(self, skip_email_workflow, recipients, sender_email) -> bool:
        """Whether an agent's reply also goes out by email. With no outgoing email account,
        a ticket the customer follows in a chat or on their own site still gets the reply
        there; any other ticket refuses the reply before anything is saved or sent."""
        if skip_email_workflow or not frappe.db.get_single_value(
            "HD Settings", "enable_reply_email_via_agent"
        ):
            return False
        if recipients and not strip_chat_placeholders(recipients):
            # a chat-only contact gets the reply in the chat (helpdesk.chatwoot_bridge)
            return False
        if sender_email:
            return True
        if not self.reaches_customer_without_email():
            frappe.throw(
                _("Unable to send email. Please setup default outgoing email account.")
            )
        return False

    def reaches_customer_without_email(self) -> bool:
        """A reply reaches the customer in the Copilot chat, in TBO Chat, or as a reply on
        their own site's ticket (the ticket sync), so email is not the only way."""
        from helpdesk import channels
        from helpdesk.chatwoot_bridge import CONVERSATION as TBO_CHAT
        from helpdesk.copilot.conversation import for_ticket

        # a mail thread in Messages (phase 44) is a chat row too, but its customer has only mail
        chats = frappe.get_all(
            TBO_CHAT, filters={"hd_ticket": str(self.name)}, pluck="connection"
        )
        return bool(
            (self.get("custom_qcs_connection") and self.get("custom_client_ticket"))
            or for_ticket(self.name)
            or any(connection != channels.EMAIL for connection in chats)
        )

    def _resolve_sender_email(self, email_account_name, from_email_id):
        if not email_account_name:
            sender_email = self.sender_email()
            return sender_email, (sender_email.name if sender_email else None)

        if not frappe.db.exists("Email Account", email_account_name):
            frappe.throw(_("No Email Account found for {0}").format(from_email_id))

        sender_email = frappe._dict(name=email_account_name, email_id=from_email_id)
        return sender_email, email_account_name

    def instantly_send_email(self):
        check: str = (
            frappe.get_value("HD Settings", None, "instantly_send_email") or "0"
        )

        return bool(int(check))

    @frappe.whitelist()
    def get_last_communication(self):
        filters = {
            "reference_doctype": "HD Ticket",
            "reference_name": ["=", str(self.name)],
        }

        try:
            communication = frappe.get_last_doc(
                "Communication",
                filters=filters,
            )

            return communication
        except Exception:
            return None

    def last_communication_email(self):
        if not (communication := self.get_last_communication()):
            return

        if not communication.email_account:
            return

        email_account = frappe.get_doc("Email Account", communication.email_account)

        if not email_account.enable_outgoing:
            return

        return email_account

    def sender_email(self):
        """
        Find an email to use as sender. Fall back through multiple choices

        :return: `Email Account`
        """
        if email_account := self.last_communication_email():
            return email_account

        if email_account := default_ticket_outgoing_email_account():
            return email_account

        if email_account := default_outgoing_email_account():
            return email_account

    def apply_intake_rules(self):
        """Notifications and newsletters in the support mailbox don't become tickets, and
        a monitoring alert becomes a ticket of type Alert (helpdesk/intake.py)."""
        from helpdesk import mail_sorting
        from helpdesk.email_filter import UnwantedTicketEmail
        from helpdesk.intake import IGNORE, decide, parse_alert

        # only tickets opened by an incoming email carry the account it came through
        if not self.email_account:
            return
        sorting = mail_sorting.current(self.email_account)
        if sorting and sorting.asked:
            # a person opened it from the intake log, whatever the rules say of its sender now
            return
        decision = decide(self.raised_by, self.subject)
        if not decision:
            return
        if decision.action == IGNORE:
            raise UnwantedTicketEmail
        self.ticket_type = ALERT_TICKET_TYPE
        self.alert_key = parse_alert(self.subject).key

    def is_alert(self) -> bool:
        return self.ticket_type == ALERT_TICKET_TYPE

    def announce_alert(self):
        if not self.is_alert():
            return
        from helpdesk.intake import announce

        announce(self.name, _("Alert opened: {0}").format(self.subject))
        # an alert mail: Copilot's alert card reaches the alert's people as the watcher's
        # alerts do (the owner, 28 Nov 2026); the watcher's own are told by helpdesk.monitor
        if not self.flags.get("alert_from_watcher"):
            frappe.enqueue(
                "helpdesk.copilot.infra.on_mail_alert",
                queue="short",
                ticket=self.name,
                enqueue_after_commit=True,
                now=frappe.flags.in_test,
            )

    def reply_to_address(self, sender_email=None) -> str | None:
        """Where the customer's reply should go: a mailbox we read.

        Mail may go out from a send-only account (a no-reply address on an email
        service); replies to that would never come back to the ticket, so point
        them at the account the ticket came in through, or the default incoming one.
        """
        sender_email = sender_email or frappe._dict()
        default_incoming = frappe.db.get_value(
            "Email Account", {"default_incoming": 1, "enable_incoming": 1}
        )
        for account in (sender_email.get("name"), self.email_account, default_incoming):
            if account and frappe.db.get_value(
                "Email Account", account, "enable_incoming"
            ):
                return frappe.db.get_value("Email Account", account, "email_id")
        return sender_email.get("email_id")

    @property
    def portal_uri(self):
        root_uri = frappe.utils.get_url()
        return f"{root_uri}/helpdesk/my-tickets/{self.name}"

    @frappe.whitelist()
    def new_comment(self, content: str, attachments: list[str] = []):
        if not is_agent():
            frappe.throw(
                _("You are not permitted to add a comment"), frappe.PermissionError
            )
        c = frappe.new_doc("HD Ticket Comment")
        c.commented_by = frappe.session.user
        c.content = content
        c.is_pinned = False
        c.reference_ticket = self.name
        c.save()
        for attachment in attachments:
            self.attach_file_with_doc(
                "HD Ticket Comment", c.name, attachment.get("file_url")
            )

    @frappe.whitelist(methods=["POST"])
    def reply_via_agent(
        self,
        message: str,
        from_email: dict | None = None,
        to: str | None = None,
        cc: str | None = None,
        bcc: str | None = None,
        attachments: list[str] = [],
        ai_drafted: bool | int | None = None,
    ):
        if not is_agent():
            frappe.throw(
                _("You are not permitted to reply as an agent"), frappe.PermissionError
            )
        skip_email_workflow = self.skip_email_workflow()
        medium = "" if skip_email_workflow else "Email"
        subject = f"Re: {self.subject}"
        from_email_id = from_email.get("email_id") if from_email else None
        email_account_name = from_email.get("email_account") if from_email else None
        sender = from_email_id or frappe.session.user
        # merge and estimate notices name no one: they go to whoever raised the ticket
        recipients = to or (None if cc or bcc else self.raised_by)

        sender_email = None
        if not skip_email_workflow:
            sender_email, email_account_name = self._resolve_sender_email(
                email_account_name, from_email_id
            )

        if recipients == "Administrator":
            recipients = frappe.get_value("User", "Administrator", "email")

        # decided before the reply is saved: its copy to the ticket's chat goes out on insert
        emailing = self._emails_reply(skip_email_workflow, recipients, sender_email)

        communication = frappe.get_doc(
            {
                "bcc": bcc,
                "cc": cc,
                "communication_medium": medium,
                "communication_type": "Communication",
                "content": message,
                "doctype": "Communication",
                "email_account": email_account_name,
                "email_status": "Open",
                "recipients": recipients,
                "reference_doctype": "HD Ticket",
                "reference_name": self.name,
                "sender": sender,
                "sent_or_received": "Sent",
                "status": "Linked",
                "subject": subject,
                # still the agent's reply; the tag says the AI wrote the first draft
                "custom_ai_drafted": cint(ai_drafted),
            }
        )

        last_communication = self.get_last_communication()
        if last_communication and last_communication.message_id:
            communication.in_reply_to = last_communication.name

        communication.insert(ignore_permissions=True)
        capture_event("agent_replied")

        _attachments = []

        for attachment in attachments:
            file_url = frappe.db.get_value("File", attachment, "file_url")
            self.attach_file_with_doc("Communication", communication.name, file_url)
            self.attach_file_with_doc("HD Ticket", self.name, file_url)
            _attachments.append({"file_url": file_url})

        if not emailing:
            return

        if recipients:
            recipients = strip_chat_placeholders(recipients)
        if not (recipients or cc or bcc):
            # nobody to email (e.g. an estimate sent without "to"): Frappe v15 sent nothing here,
            # and v16's sendmail refuses a communication without recipients
            return

        message = self.parse_content(message)

        reply_to_email = self.reply_to_address(sender_email)
        rendered_template: str | None = None
        if self.via_customer_portal:
            email_content = frappe.db.get_single_value(
                "HD Settings", "reply_via_agent_email_content"
            )
            default_email_content = get_default_email_content("reply_via_agent")
            try:
                rendered_template = self._get_rendered_template(
                    email_content,
                    default_email_content,
                    {"message": message, "ticket_url": self.portal_uri},
                )
            except Exception as e:
                frappe.throw(_("Could not an email due to: {0}").format(e))

        send_delayed = True
        send_now = False

        if self.instantly_send_email():
            send_delayed = False
            send_now = True

        try:
            frappe.sendmail(
                attachments=_attachments,
                bcc=bcc,
                cc=cc,
                communication=communication.name,
                delayed=send_delayed,
                expose_recipients="header",
                message=rendered_template if rendered_template is not None else message,
                as_markdown=True,
                now=send_now,
                recipients=recipients,
                reference_doctype="HD Ticket",
                reference_name=self.name,
                reply_to=reply_to_email,
                sender=sender_email.email_id,
                subject=subject,
                with_container=False,
                in_reply_to=last_communication.name if last_communication else None,
            )
        except Exception as e:
            frappe.throw(str(e))

    @frappe.whitelist()
    # flake8: noqa
    def create_communication_via_contact(
        self, message: str, attachments: list[dict] = [], new_ticket: bool = False
    ):
        if not new_ticket and frappe.db.get_single_value(
            "HD Settings", "enable_reply_email_to_agent"
        ):
            # send email to assigned agents
            self.send_reply_email_to_agent(message)

        # if self.status_category == "Paused" and not new_ticket:
        if not new_ticket:
            self.status = self.ticket_reopen_status
            # the Communication below tells the followers, as the customer's reply
            self.flags.skip_update_notice = True
            self.save(ignore_permissions=True)

        c = frappe.new_doc("Communication")
        c.communication_type = "Communication"
        c.communication_medium = "Email"
        c.sent_or_received = "Received"
        c.email_status = "Open"
        c.subject = f"Re: {self.subject}"
        c.sender = frappe.session.user
        c.content = message
        c.status = "Linked"
        c.reference_doctype = "HD Ticket"
        c.reference_name = self.name
        c.ignore_permissions = True
        c.ignore_mandatory = True
        c.save(ignore_permissions=True)

        _attachments = self.get("attachments") or attachments or []
        if not len(_attachments):
            return
        QBFile = frappe.qb.DocType("File")
        condition_name = [QBFile.name == i["name"] for i in _attachments]
        frappe.qb.update(QBFile).set(QBFile.attached_to_name, c.name).set(
            QBFile.attached_to_doctype, "Communication"
        ).where(Criterion.any(condition_name)).run()

        # attach files to ticket
        file_urls = frappe.get_all(
            "File", filters={"attached_to_name": c.name}, pluck="file_url"
        )
        for url in file_urls:
            self.attach_file_with_doc("HD Ticket", self.name, url)

    def handle_inline_media_new_ticket(self):
        soup = BeautifulSoup(self.description, "html.parser")
        files = []  # List of file URLs
        for tag in soup.find_all(["img", "video"]):
            if tag.has_attr("src"):
                src = tag["src"]
                files.append(src)
        for f in files:
            file = frappe.db.exists(
                "File",
                {
                    "file_url": f,
                    "attached_to_doctype": ["is", "Not Set"],
                    "owner": frappe.session.user,
                },
            )
            if file:
                doc = frappe.get_doc("File", file)
                doc.attached_to_doctype = "HD Ticket"
                doc.attached_to_name = self.name
                doc.save()

    def send_reply_email_to_agent(
        self, message: str = "Please check the latest update on the portal."
    ):
        assigned_agents = self.get_assigned_agents()
        if not assigned_agents:
            return

        recipients = [a.get("name") for a in self.get_assigned_agents()]

        email_content = frappe.db.get_single_value(
            "HD Settings", "reply_email_to_agent_content"
        )
        default_email_content = get_default_email_content("reply_to_agents")
        try:
            frappe.sendmail(
                recipients=recipients,
                subject=f"Re: {self.subject} - #{self.name}",
                message=self._get_rendered_template(
                    email_content,
                    default_email_content,
                    {
                        "ticket_url": frappe.utils.get_url(
                            "/helpdesk/tickets/" + str(self.name)
                        ),
                        "message": message,
                    },
                ),
                reference_doctype="HD Ticket",
                reference_name=self.name,
                now=True,
            )
        except Exception as e:
            frappe.throw(_(e))

    def send_acknowledgement_email(self):
        acknowledgement_email_content = frappe.db.get_single_value(
            "HD Settings", "acknowledgement_email_content"
        )
        default_acknowledgement_email_content = get_default_email_content(
            "acknowledgement"
        )

        try:
            frappe.sendmail(
                recipients=[self.raised_by],
                subject=_("Ticket #{0}: We've received your request").format(self.name),
                message=self._get_rendered_template(
                    acknowledgement_email_content,
                    default_acknowledgement_email_content,
                ),
                reference_doctype="HD Ticket",
                reference_name=self.name,
                now=True,
                expose_recipients="header",
                reply_to=self.reply_to_address(),
                email_headers={"X-Auto-Generated": "hd-acknowledgement"},
            )
        except Exception as e:
            frappe.throw(
                _("Could not send an acknowledgement email due to: {0}").format(e)
            )

    @frappe.whitelist()
    def mark_seen(self):
        self.add_viewed(
            unique_views=True, force=True
        )  # Document class method, no way to add unique_views via document settings, hence used force and unique_views=True
        self.add_seen()
        clear_notifications(ticket=self.name)

    def set_sla(self):
        """
        Find an SLA to apply to this ticket. A monitoring alert has none.
        """
        if self.is_alert():
            self.clear_sla()
            return
        if sla := get_sla(self):
            self.sla = sla.name

    def clear_sla(self):
        self.update(
            {
                "sla": None,
                "agreement_status": "",
                "response_by": None,
                "resolution_by": None,
            }
        )

    def apply_sla(self):
        """
        Apply SLA if set.
        """
        if not self.sla:
            return
        if sla := frappe.get_last_doc("HD Service Level Agreement", {"name": self.sla}):
            sla.apply(self)

    def get_sla(self):
        return frappe.get_doc("HD Service Level Agreement", {"name": self.sla})

    def is_currently_outside_working_hours(self):
        """Return True if current time is outside this SLA's working hours."""
        if not self.sla:
            return False

        sla = self.get_sla()
        current_date = getdate()
        now = now_datetime()

        current_td = timedelta(
            hours=now.hour,
            minutes=now.minute,
            seconds=now.second,
            microseconds=now.microsecond,
        )

        day_name = current_date.strftime("%A")
        Holiday = DocType("HD Holiday")

        # Check holidays for this SLA
        holidays = (
            frappe.qb.from_(Holiday)
            .select(Holiday.holiday_date)
            .where(Holiday.parent == sla.name)
            .run(pluck=True)
        )

        if current_date in holidays:
            return True

        working_hours = sla.get_working_hours()
        # No working hours today
        if day_name not in working_hours:
            return True

        start_time, end_time = working_hours[day_name]

        # Outside working hours
        if not (start_time <= current_td < end_time):
            return True
        return False

    def set_default_status(self):
        if self.is_new():
            self.status = self.default_open_status

    def set_status_category(self):
        self.status_category = self.status_category or frappe.get_value(
            "HD Ticket Status",
            self.status,
            "category",
        )

    def get_merge_target(self):
        # Follow the chain of merged tickets to the final, non-merged ticket. Return None
        # if the chain dead-ends on a missing ticket or loops back on itself (a corrupt
        # cycle), so a reply is never redirected onto another merged ticket.
        current_ticket_name = self.merged_with
        visited_ticket_names = {self.name}
        while current_ticket_name and current_ticket_name not in visited_ticket_names:
            ticket = frappe.db.get_value(
                "HD Ticket",
                current_ticket_name,
                ["is_merged", "merged_with"],
                as_dict=True,
            )
            if not ticket:
                return None
            visited_ticket_names.add(current_ticket_name)
            if not ticket.is_merged:
                return current_ticket_name
            if not ticket.merged_with:
                return None
            current_ticket_name = ticket.merged_with
        return None

    def redirect_communication_to_merge_target(self, communication):
        merge_target_name = self.get_merge_target()
        if not merge_target_name:
            return False
        communication.db_set("reference_name", merge_target_name)
        merge_target = frappe.get_doc("HD Ticket", merge_target_name)
        merge_target.on_communication_update(communication)
        return True

    # `on_communication_update` is a special method exposed from `Communication` doctype.
    # It is called when a communication is updated. Beware of changes as this effectively
    # is an external dependency. Refer `communication.py` of Frappe framework for more.
    # Since this is called from communication itself, `c` is the communication doc.
    def on_communication_update(self, c):
        # A reply to a merged ticket belongs to its merge target; redirect it there. If no
        # safe target resolves (cycle/dead-end), fall through and handle it here so the
        # reply isn't dropped.
        if c.sent_or_received == "Received" and self.is_merged and self.merged_with:
            if self.redirect_communication_to_merge_target(c):
                return

        # If communication is incoming, then it is a reply from customer, and ticket must
        # be reopened.
        # handle re opening tickets for email
        if c.sent_or_received == "Received":
            self.mark_customer_reply(c)
            # check if agent has replied

            if self.has_agent_replied:
                self.status = self.ticket_reopen_status
            else:
                self.status = self.default_open_status
            # if received that means customer has replied
            self.last_customer_response = frappe.utils.now_datetime()
        # If communication is outgoing, it must be a reply from agent
        if c.sent_or_received == "Sent":
            # Ignore system notifications
            if c.communication_type and c.communication_type == "Automated Message":
                return
            # Set first response date if not set already
            self.first_responded_on = (
                self.first_responded_on or frappe.utils.now_datetime()
            )
            self.last_agent_response = frappe.utils.now_datetime()

            # TODO: remove this feature once we add automation feature
            if frappe.db.get_single_value("HD Settings", "auto_update_status"):
                self.status = frappe.db.get_single_value(
                    "HD Settings", "update_status_to"
                )

        # Fetch description from communication if not set already. This might not be needed
        # anymore as a communication is created when a ticket is created.
        self.description = self.description or c.content
        # Save the ticket, allowing for hooks to run.
        self.save()

    def attach_file_with_doc(self, doctype, docname, file_url):
        if frappe.db.exists(
            "File",
            {
                "file_url": file_url,
                "attached_to_doctype": doctype,
                "attached_to_name": docname,
            },
        ):
            return
        file_doc = frappe.new_doc("File")
        file_doc.attached_to_doctype = doctype
        file_doc.attached_to_name = docname
        file_doc.file_url = file_url
        file_doc.save(ignore_permissions=True)

    @staticmethod
    def default_list_data(show_customer_portal_fields=False):
        # agents scan a row as: what, for whom, where it stands, how urgent, when it's due
        columns = [
            {
                "label": "ID",
                "type": "Int",
                "key": "name",
                "width": "auto",
            },
            {
                "label": "Subject",
                "type": "Data",
                "key": "subject",
                "width": "25rem",
            },
            {
                "label": "Customer",
                "type": "Link",
                "key": "customer",
                "options": "HD Customer",
                "width": "10rem",
            },
            {
                "label": "Status",
                "type": "Select",
                "key": "status",
                "width": "8rem",
            },
            {
                "label": "Priority",
                "type": "Link",
                "options": "HD Ticket Priority",
                "key": "priority",
                "width": "7rem",
            },
            {
                "label": "First response",
                "type": "Datetime",
                "key": "response_by",
                "width": "8rem",
            },
            {
                "label": "Resolution",
                "type": "Datetime",
                "key": "resolution_by",
                "width": "8rem",
            },
            {
                "label": "Assigned To",
                "type": "MultipleAvatar",
                "key": "_assign",
                "width": "8rem",
            },
            {
                "label": "Type",
                "type": "Link",
                "options": "HD Ticket Type",
                "key": "ticket_type",
                "width": "11rem",
            },
            {
                "label": "Team",
                "type": "Link",
                "options": "HD Team",
                "key": "agent_group",
                "width": "10rem",
            },
            {
                "label": "Contact",
                "type": "Link",
                "key": "contact",
                "options": "Contact",
                "width": "8rem",
            },
            {
                "label": "Rating",
                "type": "Rating",
                "key": "feedback_rating",
                "width": "10rem",
            },
            {
                "label": "Created",
                "type": "Datetime",
                "key": "creation",
                "options": "Contact",
                "width": "8rem",
            },
        ]
        customer_portal_columns = [
            {
                "label": "ID",
                "type": "Int",
                "key": "name",
                "width": "5rem",
            },
            {
                "label": "Subject",
                "type": "Data",
                "key": "subject",
                "width": "22rem",
            },
            {
                "label": "Status",
                "type": "Select",
                "key": "status",
                "width": "11rem",
            },
            # customers follow a ticket by when it last moved
            {
                "label": "Last updated",
                "type": "Datetime",
                "key": "modified",
                "width": "8rem",
            },
            {
                "label": "Priority",
                "type": "Link",
                "options": "HD Ticket Priority",
                "key": "priority",
                "width": "10rem",
            },
            {
                "label": "First response",
                "type": "Datetime",
                "key": "response_by",
                "width": "8rem",
            },
            {
                "label": "Resolution",
                "type": "Datetime",
                "key": "resolution_by",
                "width": "8rem",
            },
            {
                "label": "Team",
                "type": "Link",
                "options": "HD Team",
                "key": "agent_group",
                "width": "10rem",
            },
            {
                "label": "Created",
                "type": "Datetime",
                "key": "creation",
                "options": "Contact",
                "width": "8rem",
            },
        ]
        rows = [
            "name",
            "subject",
            "status",
            "priority",
            "ticket_type",
            "agent_group",
            "contact",
            "agreement_status",
            "custom_escalation_level",
            "response_by",
            "resolution_by",
            "customer",
            "first_responded_on",
            "modified",
            "creation",
            "_assign",
            "resolution_date",
        ]
        return {
            "columns": (
                customer_portal_columns if show_customer_portal_fields else columns
            ),
            "rows": rows,
        }

    def parse_content(self, content):
        """
        Finds 'src' attribute of img/video and replaces it  with 'embed' attribute
        embed tag is important because framework replaces it with <img src="cid:content_id">
        this in turn is displayed as an image in the mail sent to the customer
        """
        if not content:
            return ""

        soup = BeautifulSoup(content, "html.parser")

        # comments (e.g. Outlook MSO conditionals in quoted replies) get mangled
        # by the markdown conversion in sendmail and show up as visible text
        for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
            comment.extract()

        for tag in soup.find_all(["img", "video"]):
            if tag.name == "img":
                tag["embed"] = tag.get("src")
            elif tag.name == "video":
                tag["embed"] = tag.get("src")

        return str(soup)

    @staticmethod
    def filter_standard_fields(fields):
        for f in fields:
            if f["name"] in customer_not_allowed_fields:
                fields.remove(f)
        return fields


# Check if `user` has access to this specific ticket (`doc`). This implements extra
# permission checks which is not possible with standard permission system. This function
# is being called from hooks. `doc` is the ticket to check against
def has_permission(doc, user=None):
    user = user or frappe.session.user
    if is_admin(user):
        return True
    if doc.get("ticket_type") == ALERT_TICKET_TYPE and not _may_see_alert(doc, user):
        return False
    # everyone, content-only users included, opens the tickets they raised or own;
    # this matches _get_base_visibility, which their list query uses
    if user in (doc.contact, doc.raised_by, doc.owner):
        return True
    # a purpose only its team sees (a job chat and its CV, phase 34): that team and its person,
    # not the customer's managers either (the applicant, above, still opens their own)
    if not inbox_purposes.may_see_ticket(doc, user):
        return False
    if _is_customer_manager(doc.customer, user):
        return True
    if not is_agent(user) or sees_no_tickets(user):
        return False
    # another company's ticket only when it is given to them (docs/companies.md)
    if not can_see_division(doc.get("division"), user) and not _is_assigned(doc, user):
        return False
    return _agent_has_permission(doc, user)


def _is_assigned(doc, user: str) -> bool:
    try:
        return user in json.loads(doc.get("_assign") or "[]")
    except (ValueError, TypeError):
        return False


def _is_customer_manager(customer: str, user: str) -> bool:
    return any(
        c.get("name") == customer and c.get("is_manager")
        for c in get_customers(user, get_roles=True)
    )


def _only_own_tickets(user: str) -> bool:
    """HD Settings "People see only their own tickets": an agent then sees the tickets they
    raised, the ones given to them and, as a customer's own project coordinator, that
    customer's. Whoever runs the support work or gives tickets out still sees them all."""
    if not frappe.db.get_single_value("HD Settings", "only_own_tickets"):
        return False
    from helpdesk.copilot import people

    return not (
        can_set_ticket_owner(user)
        or user == automation_user()
        or user in people.leaders()
        or any(
            user in group["users"]
            for group in people.groups(people.COORDINATOR, "common")
        )
    )


def _agent_has_permission(doc, user: str) -> bool:
    if _only_own_tickets(user):
        from helpdesk.copilot import people

        return _is_assigned(doc, user) or user in people.own_coordinators(
            doc.get("customer")
        )
    if not frappe.db.get_single_value("HD Settings", "restrict_tickets_by_agent_group"):
        return True
    show_tickets_without_team = frappe.db.get_single_value(
        "HD Settings", "do_not_restrict_tickets_without_an_agent_group"
    )
    if show_tickets_without_team and not doc.get("agent_group"):
        return True
    # a customer's ticket owner and backup see its tickets: they follow them, though they no
    # longer take them (the owner, 28 Nov 2026)
    if doc.get("customer") and user in (
        frappe.db.get_value(
            "HD Customer", doc.customer, ["ticket_owner", "backup_ticket_owner"]
        )
        or ()
    ):
        return True

    if doc.get("_assign"):
        try:
            if user in json.loads(doc._assign):
                return True
        except (ValueError, TypeError):
            return False

    teams = get_agents_team()
    if any(team.get("ignore_restrictions") for team in teams):
        return True

    team_names = [t.team_name for t in teams]
    is_team_member = frappe.db.exists(
        "HD Team Member", {"parent": ["in", team_names], "user": frappe.session.user}
    )
    return bool(is_team_member) and doc.get("agent_group") in team_names


# Custom perms for list query. Only the `WHERE` part
# https://frappeframework.com/docs/user/en/python-api/hooks#modify-list-query
def permission_query(user: str | None = None):
    user = user or frappe.session.user
    if is_admin(user):
        return
    if sees_no_tickets(user):
        # content and department staff don't work tickets; tickets they raised stay theirs
        query = _get_base_visibility(user)
    elif not is_agent(user):
        query = _customer_query(user)
    else:
        # without the tickets of a purpose only another team sees (phase 34)
        query = inbox_purposes.ticket_condition(
            user, _in_company(user, _agent_query(user))
        )
    return _without_others_alerts(user, query)


def _in_company(user: str, query: str | None) -> str | None:
    """An agent's tickets narrowed to their companies' and those with none; the tickets
    given to them, and those they own or raised, stay (docs/companies.md)."""
    company = company_or_own(
        "`tabHD Ticket`.`division`",
        f"{inbox_purposes.assigned_sql(user, '`tabHD Ticket`.`name`')} "
        f"or {inbox_purposes.own_sql(user)}",
        user,
    )
    if not company:
        return query
    return f"({query}) and {company}" if query else company


def _sees_every_alert(user: str) -> bool:
    """Infrastructure alerts are seen only by their people (the owner, 28 Nov 2026): the
    Infrastructure people, Infrastructure Seniors, Leaders and the Project Coordinators for
    every customer (`people.sees_alerts`), and the System Managers who run the site."""
    from helpdesk.copilot import people

    return "System Manager" in frappe.get_roles(user) or people.sees_alerts(user)


def _may_see_alert(doc, user: str) -> bool:
    return may_see_alert(user, doc.get("customer"))


def may_see_alert(user: str, customer: str | None) -> bool:
    """`_sees_every_alert`, or one of the alert customer's own Project Coordinators: the only
    people an alert is shown to or may be given to (the owner, 28 Nov 2026)."""
    from helpdesk.copilot import people

    return _sees_every_alert(user) or user in people.own_coordinators(customer)


def refuse_alert_to_outsider(doc, method=None):
    """ToDo validate: an infrastructure alert is never given to someone who may not see it.
    Frappe would share the ticket with them, which would outlast the assignment (review of
    30 Nov 2026); refusing here rolls the share back too. Checked whenever an Open ToDo is
    made: a new one, another person, a closed one opened again, or one moved to an alert."""
    if doc.reference_type != "HD Ticket" or not doc.allocated_to:
        return
    if doc.status != "Open":
        return
    if not doc.is_new() and not any(
        doc.has_value_changed(field)
        for field in ("allocated_to", "status", "reference_type", "reference_name")
    ):
        return
    ticket = frappe.db.get_value(
        "HD Ticket", doc.reference_name, ["ticket_type", "customer"], as_dict=True
    )
    if not ticket or ticket.ticket_type != ALERT_TICKET_TYPE:
        return
    if not may_see_alert(doc.allocated_to, ticket.customer):
        frappe.throw(
            _(
                "{0} may not take an infrastructure alert: only the Infrastructure people, Infrastructure Seniors, Leaders and Project Coordinators do."
            ).format(get_fullname(doc.allocated_to) or doc.allocated_to)
        )


def _without_others_alerts(user: str, query: str | None) -> str | None:
    """`query` without the alerts `user` may not see (`_may_see_alert`)."""
    from helpdesk.copilot import people

    if _sees_every_alert(user):
        return query
    clause = "ifnull(`tabHD Ticket`.ticket_type, '') != " + frappe.db.escape(
        ALERT_TICKET_TYPE
    )
    own = people.coordinated_customers(user)
    if own:
        clause = f"({clause} OR {_build_in_clause('customer', own)})"
    return f"({query}) AND {clause}" if query else clause


def _customer_query(user: str) -> str:
    """Non-agents see their own tickets, plus all tickets of customers they manage."""
    query = _get_base_visibility(user)
    managed_customers = _get_managed_customers(user)
    if managed_customers:
        # without the tickets of a purpose only its team sees (phase 34); their own stay above
        managed = inbox_purposes.ticket_condition(
            user, _build_in_clause("customer", managed_customers)
        )
        query += f" OR ({managed})"
    return query


def _agent_query(user: str) -> str | None:
    query = _get_base_visibility(user)

    if _only_own_tickets(user):
        from helpdesk.copilot import people

        query += (
            f" OR {inbox_purposes.assigned_sql(user, '`tabHD Ticket`.`name`')}"
        )
        if customers := people.coordinated_customers(user):
            query += f" OR {_build_in_clause('customer', customers)}"
        return query

    if not frappe.db.get_single_value("HD Settings", "restrict_tickets_by_agent_group"):
        return  # Restrictions disabled, return all tickets

    show_tickets_without_team = frappe.db.get_single_value(
        "HD Settings", "do_not_restrict_tickets_without_an_agent_group"
    )
    if show_tickets_without_team:
        query += " OR (`tabHD Ticket`.agent_group is null OR `tabHD Ticket`.agent_group = '')"

    # An agent on a team with `ignore_restrictions` set can see every team's tickets.
    teams = get_agents_team()
    if any(team.get("ignore_restrictions") for team in teams):
        all_teams = frappe.get_all("HD Team", pluck="name")
        if not all_teams:
            return query
        query += " OR (" + _build_in_clause("agent_group", all_teams) + ")"
        if not show_tickets_without_team:
            query += " OR (`tabHD Ticket`.agent_group is null)"
        return query

    # a customer's ticket owner and backup see its tickets (the owner, 28 Nov 2026)
    u = frappe.db.escape(user)
    query += (
        " OR (`tabHD Ticket`.customer in (select `name` from `tabHD Customer` "
        f"where `ticket_owner` = {u} or `backup_ticket_owner` = {u}))"
    )
    # tickets assigned to the user, matched exactly through their open ToDos
    # (JSON_SEARCH on `_assign` reads `_` and `%` in a user ID as wildcards)
    query += (
        " OR (`tabHD Ticket`.`name` in (select `reference_name` from `tabToDo` "
        "where `reference_type` = 'HD Ticket' and `status` not in ('Cancelled', 'Closed') "
        f"and `allocated_to` = {frappe.db.escape(user)}))"
    )
    team_names = [t.get("team_name") for t in teams]
    if team_names:
        query += " OR (" + _build_in_clause("agent_group", team_names) + ")"
    return query


def _get_base_visibility(user: str) -> str:
    """WHERE fragment for tickets a user is directly tied to: owner, contact, or raiser."""

    return "(`tabHD Ticket`.owner = {u} OR `tabHD Ticket`.contact = {u} OR `tabHD Ticket`.raised_by = {u})".format(
        u=frappe.db.escape(user)
    )


def _get_managed_customers(user: str) -> list[str]:
    return [
        str(c.get("name"))
        for c in get_customers(user, get_roles=True)
        if c.get("is_manager")
    ]


def _build_in_clause(field: str, values: list[str]) -> str:
    _values = ", ".join(frappe.db.escape(v) for v in values)
    return f"`tabHD Ticket`.{field} in ({_values})"


def set_guest_ticket_creation_permission():
    doctype = "HD Ticket"
    add_permission(doctype, "Guest", 0)

    role = "Guest"
    permlevel = 0
    ptype = ["read", "write", "create", "if_owner"]

    for p in ptype:
        # update permissions
        update_permission_property(doctype, role, permlevel, p, 1)


def remove_guest_ticket_creation_permission():
    doctype = "HD Ticket"
    role = "Guest"
    permlevel = 0
    remove(doctype, role, permlevel, 1)


customer_not_allowed_fields = ["customer"]


def close_tickets_after_n_days():
    if frappe.db.get_single_value("HD Settings", "auto_close_tickets") == 0:
        return

    status, days_threshold = frappe.db.get_value(
        "HD Settings", "HD Settings", ["auto_close_status", "auto_close_after_days"]
    )
    days_threshold = cint(days_threshold)

    # Compute the cutoff in the system timezone to match how communication_date is
    # stored. Using the database's NOW() instead would select the wrong tickets when
    # the DB server runs in a different timezone (e.g. UTC) than the Frappe system.
    inactivity_cutoff = add_to_date(now_datetime(), days=-days_threshold)

    tickets_to_close = (
        frappe.db.sql(
            """
                SELECT t.name
                FROM `tabHD Ticket` t
                INNER JOIN (
                    SELECT reference_name, MAX(communication_date) as last_communication_date
                    FROM `tabCommunication`
                    WHERE reference_doctype = 'HD Ticket'
                    GROUP BY reference_name
                ) latest_comm ON t.name = latest_comm.reference_name
                WHERE t.status = %(status)s
                AND latest_comm.last_communication_date < %(inactivity_cutoff)s
            """,
            {"inactivity_cutoff": inactivity_cutoff, "status": status},
            pluck="name",
        )
        or []
    )
    tickets_to_close = list(set(tickets_to_close))

    # cant do set_value because SLA will not be applied as setting directly to db and doc is not running.
    for ticket in tickets_to_close:
        doc = frappe.get_doc("HD Ticket", ticket)
        if doc.customer_confirms_on_their_site():
            continue  # it waits for the customer's confirmation, however long
        doc.status = "Closed"
        doc.flags.ignore_validate = True
        try:
            doc.save(ignore_permissions=True)
            # activity log for auto closing the ticket
            log_ticket_activity(
                doc.name,
                f"automatically closed the ticket after {days_threshold} day{'s' if days_threshold > 1 else ''} of inactivity",
            )
        except Exception as e:
            frappe.log_error(
                message=f"Failed to auto close ticket {doc.name} after {days_threshold} days. Error: {e}",
                title="Auto Close Ticket Failed",
            )
            continue

        frappe.db.commit()  # nosemgrep


def update_sla_status_in_ticket():
    stale_tickets = frappe.get_all(
        "HD Ticket",
        filters={
            "status_category": ["=", "Open"],
            "sla": ["is", "set"],
        },
        pluck="name",
    )
    for ticket in stale_tickets:
        doc = frappe.get_doc("HD Ticket", ticket)
        sla = frappe.get_doc("HD Service Level Agreement", doc.sla)
        sla.handle_agreement_status(doc)
        try:
            frappe.db.set_value(
                "HD Ticket",
                doc.name,
                "agreement_status",
                doc.agreement_status,
                update_modified=False,
            )

        except Exception as e:
            frappe.log_error(
                message=f"Failed to update agreement status for ticket {doc.name}. Error: {e}",
                title="Update SLA Status Failed",
            )
            continue
        frappe.db.commit()  # nosemgrep
