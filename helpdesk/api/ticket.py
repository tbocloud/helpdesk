import frappe
from frappe import _
from frappe.utils import now_datetime

from helpdesk.company_roles import require_record
from helpdesk.utils import agent_only, is_admin

# a list page is 20 to 100 rows; "Load more" can pile up a few pages
MAX_SLA_TICKETS = 500


@frappe.whitelist()
@agent_only
def bulk_reply(ticket_ids: list, message: str, attachments: list | None = None):

    link_attachments_to_tickets(attachments, ticket_ids)

    if not ticket_ids:
        return

    ticket_ids = list(set(ticket_ids))  # Remove duplicates

    for ticket_id in ticket_ids:
        frappe.has_permission("HD Ticket", "write", doc=ticket_id, throw=True)
        doc = frappe.get_doc("HD Ticket", ticket_id)
        try:
            doc.reply_via_agent(
                message, to=doc.raised_by, attachments=attachments or []
            )
        except Exception as e:
            frappe.log_error(
                title=f"Bulk reply failed for ticket {ticket_id}",
                message=str(e),
            )


def link_attachments_to_tickets(attachments: list | None, ticket_ids: list):
    if not attachments:
        return
    if not ticket_ids:
        return

    # only one attachment is created, but does not refer to any doctype/docname until now. Link it to all the tickets in context.
    # Done because, FileUploader only handles for one file, and cant upload to multiple doctypes/docnames at the same time.
    for a in attachments:
        file_doc = frappe.get_doc("File", a)
        file_doc.attached_to_doctype = "HD Ticket"
        file_doc.attached_to_name = ticket_ids[0]
        file_doc.save()

    for ticket_id in ticket_ids[1:]:
        for a in attachments:
            file_doc = frappe.get_doc("File", a)
            new_file_doc = frappe.copy_doc(file_doc)
            new_file_doc.attached_to_name = ticket_id
            new_file_doc.save()


def assign_ticket_to_agent(ticket_id, agent_id=None):
    if not ticket_id:
        return

    ticket_doc = frappe.get_doc("HD Ticket", ticket_id)

    if not agent_id:
        # assign to self
        agent_id = frappe.session.user

    if not frappe.db.exists("HD Agent", agent_id):
        frappe.throw(_("Tickets can only be assigned to agents"))

    ticket_doc.assign_agent(agent_id)
    return ticket_doc


@frappe.whitelist()
def delete_ticket(name: str):
    if not is_admin():
        frappe.throw(
            msg=_("Only administrators can delete tickets."),
            title=_("Not Allowed"),
            exc=frappe.PermissionError,
        )
    require_record(frappe.get_doc("HD Ticket", name), "delete")
    frappe.delete_doc("HD Ticket", name, force=True, ignore_permissions=True)


@frappe.whitelist()
@agent_only
def get_sla_time_left(tickets: list[str]) -> dict[str, dict[str, int | None]]:
    """Working seconds left before each ticket's first response and resolution deadlines.

    Deadlines are set in working time (the SLA's working days and hours, holidays and hold
    time), so the time left is counted on the ticket's own SLA calendar too: a calendar
    countdown overstates it across nights, weekends and holidays. A value is None when that
    clock isn't running (no deadline, already met, or the ticket is paused) and 0 once the
    deadline has passed. Tickets the user can't read are left out.
    """
    if len(tickets) > MAX_SLA_TICKETS:
        frappe.throw(
            _("Ask for at most {0} tickets at a time.").format(MAX_SLA_TICKETS)
        )
    if not tickets:
        return {}

    rows = frappe.get_list(
        "HD Ticket",
        filters={"name": ("in", tickets)},
        fields=[
            "name",
            "sla",
            "status_category",
            "response_by",
            "first_responded_on",
            "resolution_by",
            "resolution_date",
        ],
        limit_page_length=len(tickets),
    )
    now = now_datetime()
    calendars = {}
    result = {}
    for row in rows:
        sla = _sla_calendar(row.sla, calendars)
        running = bool(sla) and row.status_category == "Open"
        result[str(row.name)] = {
            "response": _working_seconds_left(
                sla, row.response_by, running and not row.first_responded_on, now
            ),
            "resolution": _working_seconds_left(
                sla, row.resolution_by, running and not row.resolution_date, now
            ),
        }
    return result


def _sla_calendar(name: str | None, calendars: dict):
    """The SLA document, loaded once per request so its holiday list is read once."""
    if not name:
        return None
    if name not in calendars:
        exists = frappe.db.exists("HD Service Level Agreement", name)
        calendars[name] = (
            frappe.get_doc("HD Service Level Agreement", name) if exists else None
        )
    return calendars[name]


def _working_seconds_left(sla, deadline, running: bool, now) -> int | None:
    if not running or not deadline:
        return None
    return int(sla.calc_elapsed_time(now, deadline))
