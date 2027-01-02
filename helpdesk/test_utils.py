import gzip
import io
import json
import time
from datetime import datetime, timedelta
from unittest.mock import patch

import frappe
from frappe.core.doctype.communication.test_communication import create_email_account
from frappe.utils import add_to_date, get_datetime, getdate, now_datetime, nowdate

from helpdesk.api.settings.field_dependency import create_update_field_dependency
from helpdesk.channels.direct import DirectSender
from helpdesk.integrations.erpnext.utils import create_customer_field
from helpdesk.utils import get_customers, is_frappe_version

if is_frappe_version("16", above=True):
    from frappe.tests.utils import make_test_objects
else:
    from frappe.test_runner import make_test_objects


SLA_PRIORITY_NAME = "SLA Priority"
TEST_HOLIDAY_LIST_NAME = "Test Holiday List"


def before_tests():
    frappe.db.set_single_value("HD Settings", "skip_email_workflow", 0)  # nosemgrep
    frappe.db.set_single_value(
        "HD Settings", "enable_email_ticket_feedback", 0
    )  # nosemgrep
    frappe.db.set_single_value("HD Settings", "default_priority", None)
    # frappe.flags.mute_emails = True
    make_holiday_list()
    make_new_sla()
    make_test_objects("Email Domain", reset=True)
    create_email_account()
    create_customer_field()
    complete_erpnext_setup()
    frappe.db.commit()  # nosemgrep


def make_new_sla():
    condition = "doc.priority in ['High', 'Urgent', 'Low']"
    sla_doc = make_sla(SLA_PRIORITY_NAME, condition)
    sla_doc = sla_doc.reload()
    sla_doc.holiday_list = TEST_HOLIDAY_LIST_NAME

    sla_doc.support_and_resolution = []
    for day in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]:
        service_day = frappe.get_doc(
            {
                "doctype": "HD Service Day",
                "workday": day,
                "start_time": "10:00:00",
                "end_time": "18:00:00",
            }
        )
        sla_doc.append("support_and_resolution", service_day)

    low_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 0,
            "priority": "Low",
            "response_time": 60 * 60 * 24,
            "resolution_time": 60 * 60 * 72,
        }
    )

    medium_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 1,
            "priority": "Medium",
            "response_time": 60 * 60 * 8,
            "resolution_time": 60 * 60 * 24,
        }
    )

    high_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 0,
            "priority": "High",
            "response_time": 60 * 60 * 1,
            "resolution_time": 60 * 60 * 4,
        }
    )

    urgent_priority = frappe.get_doc(
        {
            "doctype": "HD Service Level Priority",
            "default_priority": 0,
            "priority": "Urgent",
            "response_time": 60 * 30,
            "resolution_time": 60 * 60 * 2,
        }
    )
    sla_doc.priorities = []
    sla_doc.append("priorities", low_priority)
    sla_doc.append("priorities", medium_priority)
    sla_doc.append("priorities", high_priority)
    sla_doc.append("priorities", urgent_priority)

    sla_doc.save()


def make_holiday_list():
    if not frappe.db.exists("HD Service Holiday List", TEST_HOLIDAY_LIST_NAME):
        # from last year on: in the first days of January this week's Monday is still in it
        from_date = datetime(datetime.today().year - 1, 1, 1).date()
        to_date = datetime(datetime.today().year + 1, 1, 15).date()
        frappe.get_doc(
            {
                "doctype": "HD Service Holiday List",
                "holiday_list_name": TEST_HOLIDAY_LIST_NAME,
                "from_date": from_date,
                "to_date": to_date,
            }
        ).insert()


def make_sla(sla_name: str = "Test SLA", condition: str = ""):
    def_sla = frappe.get_doc("HD Service Level Agreement", "Default")
    sla_doc = frappe.copy_doc(def_sla)
    sla_doc.service_level = sla_name
    sla_doc.condition = condition
    sla_doc.default_sla = 0
    sla_doc.insert(ignore_if_duplicate=True, ignore_permissions=True)
    return sla_doc


def make_ticket(
    subject: str = "Test Ticket",
    description: str = "This is a test ticket.",
    save: bool = True,
    **args,
):
    """
    Creates a test HD Ticket with the given subject, description, priority, and ticket type.
    """
    ticket = frappe.get_doc(
        {"doctype": "HD Ticket", "subject": subject, "description": description, **args}
    )
    if save:
        ticket.insert(ignore_if_duplicate=True, ignore_permissions=True)
    return ticket


def make_assigned_ticket(subject: str, user: str, **values) -> str:
    """Creates a ticket assigned to `user` only and returns its name as a string.

    Whatever an assignment rule gave out is withdrawn first, so the ticket's ToDos (which
    the work lists match) and `_assign` name `user` alone; other `values` (e.g. status,
    status_category) are written straight to the ticket, after insert.
    """
    name = make_ticket(subject=subject, customer=values.pop("customer", None)).name
    frappe.db.set_value(
        "ToDo",
        {"reference_type": "HD Ticket", "reference_name": name},
        "status",
        "Cancelled",
    )
    make_assignment("HD Ticket", name, user)
    frappe.db.set_value("HD Ticket", name, {"_assign": json.dumps([user]), **values})
    return str(name)


def make_customer_ticket(customer: str, subject: str, **values) -> str:
    """Creates a ticket for `customer` and returns its name as a string.

    `values` (e.g. creation, status_category, agreement_status, feedback_rating)
    are written directly after insert, so SLA and status hooks can't change them.
    """
    name = make_ticket(subject=subject, customer=customer).name
    if values:
        frappe.db.set_value("HD Ticket", name, values, update_modified=False)
    return str(name)


def make_owned_customer(name: str, owner: str | None = None, backup: str | None = None):
    """Creates (or updates) an HD Customer whose new tickets go to `owner`, and to
    `backup` while the owner is away. Saved as the session user (Administrator in
    tests, who may set ticket owners)."""
    if frappe.db.exists("HD Customer", name):
        doc = frappe.get_doc("HD Customer", name)
    else:
        doc = frappe.get_doc({"doctype": "HD Customer", "customer_name": name})
    doc.ticket_owner = owner
    doc.backup_ticket_owner = backup
    doc.save(ignore_permissions=True)
    return doc


def get_open_assignees(ticket) -> list[str]:
    """The users a ticket is assigned to now (its open ToDos), sorted."""
    return sorted(
        frappe.get_all(
            "ToDo",
            filters={
                "reference_type": "HD Ticket",
                "reference_name": str(ticket),
                "status": "Open",
            },
            pluck="allocated_to",
        )
    )


def get_ticket_owner_activity(ticket) -> list[str]:
    """The ticket's activity lines that record a ticket owner (or backup) assignment."""
    return frappe.get_all(
        "HD Ticket Activity",
        filters={"ticket": str(ticket), "action": ("like", "%ticket owner of%")},
        pluck="action",
    )


def get_auto_assignment_activity(ticket) -> list[str]:
    """The ticket's activity lines in which TBO AI gave it to someone (Copilot People's
    choice, HDTicket.assign_customer_owner), oldest first."""
    from helpdesk.automation import automation_user

    return frappe.get_all(
        "HD Ticket Activity",
        filters={
            "ticket": str(ticket),
            "action": ("like", "assigned %: %"),
            "owner": automation_user(),
        },
        order_by="creation asc",
        pluck="action",
    )


def get_ticket_chat_notes(ticket) -> list[str]:
    """The note lines in a ticket's Copilot chat (who it was assigned to and why, moves while
    someone is on leave), oldest first."""
    chat = frappe.db.get_value("HDS Copilot Chat", {"ticket": str(ticket)})
    if not chat:
        return []
    lines = []
    for card in frappe.get_all(
        "HDS Copilot Chat Message",
        filters={"chat": chat, "direction": "Out"},
        pluck="card",
        order_by="creation asc, name asc",
    ):
        card = frappe.parse_json(card or "{}") or {}
        if card.get("tone") == "note":
            lines += card.get("lines") or []
    return lines


def get_ticket_notices(ticket, notification_type: str) -> list[tuple[str, str]]:
    """The (user_to, message) pairs of a ticket's HD Notifications of one type
    (e.g. New Ticket, Ticket Update), sorted."""
    return sorted(
        (n.user_to, n.message)
        for n in frappe.get_all(
            "HD Notification",
            filters={
                "reference_ticket": str(ticket),
                "notification_type": notification_type,
            },
            fields=["user_to", "message"],
        )
    )


def create_agent(
    email: str, first_name: str | None = None, last_name: str | None = None
):
    """
    Creates a test agent user with the Agent role.
    """
    if not frappe.db.exists("User", email):
        user = frappe.get_doc(
            {
                "doctype": "User",
                "email": email,
                "first_name": first_name or email.split("@")[0],
                "last_name": last_name or "Agent",
                "send_welcome_email": 0,
            }
        )
        user.insert(ignore_permissions=True)
    else:
        user = frappe.get_doc("User", email)

    if "Agent" not in frappe.get_roles(email):
        user.add_roles("Agent")

    agent_name = f"{user.first_name} {user.last_name or ''}".strip()
    existing_agent = frappe.db.exists("HD Agent", {"user": email})
    if not existing_agent:
        frappe.get_doc(
            {
                "doctype": "HD Agent",
                "user": email,
                "agent_name": agent_name or email,
                "is_active": 1,
            }
        ).insert(ignore_permissions=True)

    return user


def get_current_week_monday(hours: int = 11):
    """
    Returns the current week's Monday date
    """

    current_date = getdate()
    # Get the current week's Monday
    monday = add_to_date(current_date, days=-current_date.weekday(), hours=hours)
    return monday


def get_priority_response_resolution_time(
    sla: str, priority: str, date=None, add_to_time: bool = True
):
    """
    Returns the expected response or resolution time for a given priority.
    """
    sla = frappe.get_doc("HD Service Level Agreement", sla)
    priorities = sla.get_priorities()
    high_priority = priorities[priority]
    first_response = high_priority.response_time
    resolution_time = high_priority.resolution_time
    if not add_to_time:
        return first_response, resolution_time

    date = date or get_current_week_monday()
    expected_response_by = add_to_date(date, seconds=first_response)

    expected_resolution_by = add_to_date(date, seconds=resolution_time)
    return expected_response_by, expected_resolution_by


def add_holiday(holiday_date, description="_Test Holiday"):
    """
    Adds a holiday to the system.
    """

    holiday_list_doc = frappe.get_doc("HD Service Holiday List", "Test Holiday List")
    holiday_list_doc.append(
        "holidays",
        {
            "holiday_date": holiday_date,
            "description": description,
        },
    )
    holiday_list_doc.save()


def remove_holidays():
    """
    Removes a holiday from the system.
    """
    holiday_list = frappe.get_doc("HD Service Holiday List", TEST_HOLIDAY_LIST_NAME)
    holiday_list.holidays = []
    holiday_list.save()


def make_sla_calendar(
    sla_name: str,
    workdays: list[str],
    holidays: list = (),
    start_time: str = "10:00:00",
    end_time: str = "18:00:00",
):
    """An SLA whose clock runs on `workdays` from `start_time` to `end_time`, skipping
    `holidays` (kept in its own holiday list). It has no condition, so no ticket picks it up
    by itself: point a ticket at it by setting `sla`."""
    dates = [getdate(day) for day in holidays] or [getdate()]
    holiday_list = frappe.get_doc(
        {
            "doctype": "HD Service Holiday List",
            "holiday_list_name": f"{sla_name} Holidays",
            "from_date": min(dates),
            "to_date": max(dates),
            "holidays": [
                {"holiday_date": day, "description": "Test holiday"} for day in holidays
            ],
        }
    ).insert(ignore_permissions=True)
    sla = make_sla(sla_name).reload()
    sla.holiday_list = holiday_list.name
    sla.support_and_resolution = []
    for day in workdays:
        sla.append(
            "support_and_resolution",
            {"workday": day, "start_time": start_time, "end_time": end_time},
        )
    sla.save(ignore_permissions=True)
    return sla


def create_field_dependency():
    parent_field = "ticket_type"
    child_field = "priority"
    mapping = '{"Unspecified":["Urgent","High"],"Question":["Medium","High"],"Bug":["Medium"],"Incident":["Urgent","High","Medium","Low"]}'
    enabled = 1
    fields_criteria = '{"display":{"enabled":true,"value":[{"label":"Any","value":"Any"}]},"mandatory":{"enabled":true,"value":[{"label":"Question","value":"Question"},{"label":"Bug","value":"Bug"}]}}'

    create_update_field_dependency(
        parent_field, child_field, mapping, enabled, fields_criteria
    )


def make_status(name: str = "Test Status", category: str = "Open"):
    if frappe.db.exists("HD Ticket Status", name):
        return frappe.get_doc("HD Ticket Status", name)

    doc = frappe.get_doc(
        {
            "doctype": "HD Ticket Status",
            "label_agent": name,
            "category": category,
            "is_default": 0,
        }
    )
    return doc.insert(ignore_if_duplicate=True)


def make_agent_status(agent_status: str, category="Away", enable=1, status_order=None):
    return frappe.get_doc(
        {
            "doctype": "HD Agent Status",
            "agent_status": agent_status,
            "category": category,
            "enable": enable,
            "status_order": status_order,
        }
    ).insert()


def make_agent(email: str, first_name: str = "Test Agent"):
    """
    Creates a test user and HD Agent if they don't exist.
    Returns the user email.
    """
    if not frappe.db.exists("User", email):
        frappe.get_doc(
            {"doctype": "User", "first_name": first_name, "email": email}
        ).insert(ignore_permissions=True)

    if not frappe.db.exists("HD Agent", {"user": email}):
        frappe.get_doc(
            {"doctype": "HD Agent", "user": email, "agent_name": first_name}
        ).insert(ignore_permissions=True)

    return email


def get_latest_ticket_communication(ticket_name: str):
    """
    Returns the latest Communication doc linked to the given HD Ticket.
    """
    name = frappe.get_all(
        "Communication",
        filters={
            "reference_doctype": "HD Ticket",
            "reference_name": ticket_name,
        },
        pluck="name",
        limit=1,
    )
    if not name:
        return None
    return frappe.get_doc("Communication", name[0])


def add_comment(
    ticket: str,
    content: str = "This is a test comment.",
    comment_by: str | None = None,
    save: bool = True,
):
    """
    Creates a test HD Ticket Comment for a given ticket.
    """
    comment = frappe.get_doc(
        {
            "doctype": "HD Ticket Comment",
            "reference_ticket": ticket,
            "content": content,
            "comment_by": comment_by,
        }
    )
    if save:
        return comment.insert()
    return comment


def set_ticket_status_and_communication_date(ticket_name, status, communication_date):
    """Force a ticket's status and the date of all its communications directly in the
    database, bypassing controller side effects. Useful for testing scheduled jobs that
    key off communication_date (auto close, SLA escalation, reminders)."""
    frappe.db.set_value(
        "HD Ticket", ticket_name, "status", status, update_modified=False
    )
    for comm_name in frappe.get_all(
        "Communication",
        filters={"reference_doctype": "HD Ticket", "reference_name": ticket_name},
        pluck="name",
    ):
        frappe.db.set_value(
            "Communication",
            comm_name,
            "communication_date",
            communication_date,
            update_modified=False,
        )


def create_contact(name, email, user=True, role="HD Customer"):
    result = {}

    # Delete any existing contacts with this email so we always start clean
    existing = frappe.db.get_all("Contact", filters={"email_id": email}, pluck="name")
    for c in existing:
        frappe.delete_doc("Contact", c, force=True)

    contact = frappe.get_doc(
        {
            "doctype": "Contact",
            "first_name": name,
            # top-level email_id is what set_contact() queries via
            # frappe.db.get_value("Contact", {"email_id": email_id})
            "email_id": email,
        }
    )
    contact.append("email_ids", {"email_id": email, "is_primary": 1})
    contact.insert()

    result["contact"] = contact.name
    if not user:
        return result

    if frappe.db.exists("User", email):
        # User may have linked docs (tickets) — just strip roles and reuse
        _user = frappe.get_doc("User", email)
        _user.roles = []
        _user.save(ignore_permissions=True)
    else:
        _user = frappe.get_doc({"doctype": "User", "first_name": name, "email": email})
        _user.insert(ignore_permissions=True)

    _user.add_roles(role)

    # link the user to the contact so get_customers(user=email) resolves correctly
    frappe.db.set_value("Contact", contact.name, "user", _user.name)

    result["user"] = _user.name
    return result


def create_customer(name, contacts=[]):
    if frappe.db.exists("HD Customer", name):
        frappe.delete_doc("HD Customer", name, force=True)

    customer = frappe.get_doc({"doctype": "HD Customer", "customer_name": name})

    for c in contacts:
        customer.append("contacts", c)
    return customer.insert()


def create_user(email: str):
    """Create (or fetch) a plain User with no helpdesk roles."""
    if frappe.db.exists("User", email):
        return frappe.get_doc("User", email)
    return frappe.get_doc(
        doctype="User",
        email=email,
        first_name=email.split("@")[0],
        send_welcome_email=0,
    ).insert(ignore_permissions=True)


def get_invitation(email: str):
    """Return the helpdesk User Invitation raised for an email, if any."""
    return frappe.db.get_value(
        "User Invitation",
        {"email": email, "app_name": "helpdesk"},
        ["name", "customer", "contact"],
        as_dict=True,
    )


def update_role_in_customer(customer, contact, role="HD Customer", is_primary=False):
    frappe.set_user("Administrator")
    is_manager = True if role == "HD Customer Manager" else False

    for c in customer.get("contacts", []):
        if c.get("contact_name") != contact:
            continue
        c.is_manager = is_manager

    if is_primary:
        customer.primary_contact = contact

    customer.save()


def add_contact_in_customer(customer, contact, is_manager=False, is_primary=False):
    frappe.set_user("Administrator")
    customer.append(
        "contacts",
        {"contact_name": contact, "is_manager": is_manager},
    )
    if is_primary:
        customer.primary_contact = contact

    customer.save()


def cleanup_contact_users(contacts, customers=[]):
    frappe.set_user("Administrator")
    for contact in contacts:
        contact_name = contact.get("contact")
        user_email = contact.get("user")

        # remove from any customer
        linked_customers = get_customers(contact=contact_name)
        for customer in linked_customers:
            customer_doc = frappe.get_doc("HD Customer", customer)
            customer_doc.contacts = [
                c
                for c in customer_doc.contacts
                if c.get("contact_name") != contact_name
            ]
            customer_doc.save()

        if user_email and frappe.db.exists("User", user_email):
            frappe.delete_doc("User", user_email, force=True)

        existing = (
            frappe.db.get_all("Contact", filters={"email_id": user_email}, pluck="name")
            if user_email
            else []
        )
        for c in existing:
            frappe.delete_doc("Contact", c, force=True)

    for c in customers:
        if frappe.db.exists("HD Customer", c):
            frappe.delete_doc("HD Customer", c, force=True)
        if frappe.db.exists("HD Customer", c):
            frappe.delete_doc("HD Customer", c, force=True)
            frappe.delete_doc("HD Customer", c, force=True)
            frappe.delete_doc("HD Customer", c, force=True)
            frappe.delete_doc("HD Customer", c, force=True)
            frappe.delete_doc("HD Customer", c, force=True)


def make_team(team_name, members=[], disabled=False):
    """Create an HD Team with optional members. A default agent is created if no members are provided."""
    if not members:
        members = [make_agent("default_team_agent@example.com")]

    if frappe.db.exists("HD Team", team_name):
        team = frappe.get_doc("HD Team", team_name)
        team.disabled = disabled
        team.users = []
        for member in members:
            team.append("users", {"user": member})
        team.save(ignore_permissions=True)
        return team

    # Create new team - this will trigger after_insert which creates assignment rule
    team = frappe.get_doc(
        {
            "doctype": "HD Team",
            "team_name": team_name,
        }
    )
    for member in members:
        team.append("users", {"user": member})
    team.disabled = disabled
    team.insert(ignore_permissions=True)
    return team


def complete_erpnext_setup():
    """
    Run the ERPNext setup wizard once, so fixtures like Warehouse Type
    exist before test records (e.g. Company) are created.
    """
    if "erpnext" not in frappe.get_installed_apps():
        return
    if frappe.get_all("Company", limit=1):
        return

    from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

    year = datetime.today().year
    setup_complete(
        {
            "currency": "INR",
            "full_name": "Test User",
            "company_name": "_Test Company",
            "timezone": "Asia/Kolkata",
            "company_abbr": "_TC",
            "industry": "Manufacturing",
            "country": "India",
            "fy_start_date": f"{year}-01-01",
            "fy_end_date": f"{year}-12-31",
            "language": "english",
            "company_tagline": "Testing",
            "email": "test@erpnext.com",
            "password": "test",
            "chart_of_accounts": "Standard",
        }
    )


def upload_test_file(file_name: str) -> str:
    """Upload an image from desk/src/assets/images/ as a standalone private File, returning its name."""
    file_path = frappe.get_app_path(
        "helpdesk", "..", "desk", "src", "assets", "images", file_name
    )
    with open(file_path, "rb") as f:
        content = f.read()
    file_doc = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "is_private": 1,
            "content": content,
        }
    ).insert(ignore_permissions=True)
    return file_doc.name


def make_tasky_user(email: str, full_name: str, roles: tuple[str, ...] = ()):
    """Creates an agent user for tasky tests, plus any extra roles (e.g. "Project Manager")."""
    first_name, _, last_name = full_name.partition(" ")
    create_agent(email, first_name, last_name or None)
    missing = [r for r in roles if r not in frappe.get_roles(email)]
    if missing:
        frappe.get_doc("User", email).add_roles(*missing)
    return email


def make_dm_head(email: str, full_name: str, *roles: str):
    """Creates an agent with the Digital Marketing Head role, who approves boosts and
    leads the content team, plus any other `roles` (e.g. "DM Coordinator")."""
    from helpdesk.content_team import DM_HEAD_ROLE, ensure_role

    ensure_role()
    return make_tasky_user(email, full_name, roles=(DM_HEAD_ROLE, *roles))


def make_content_user(email: str, full_name: str, role: str):
    """Creates an agent with a content role, e.g. "DM Coordinator" (edits entries) or
    "DM Employee" (only attaches files)."""
    from helpdesk.content_team import ensure_role

    ensure_role()
    return make_tasky_user(email, full_name, roles=(role,))


def make_sales_employee(email: str, full_name: str, *roles: str):
    """Creates an agent with the Sales Employee role (sees Leads and the Scoreboard, no
    tasks, projects, tickets or content), plus any other `roles`."""
    from helpdesk.content_team import SALES_EMPLOYEE_ROLE, ensure_role

    ensure_role()
    return make_tasky_user(email, full_name, roles=(SALES_EMPLOYEE_ROLE, *roles))


def make_sales_head(email: str, full_name: str):
    """Creates an agent with the Sales Head role, who assigns monthly sales targets."""
    from helpdesk.content_team import SALES_HEAD_ROLE, ensure_role

    ensure_role()
    return make_tasky_user(email, full_name, roles=(SALES_HEAD_ROLE,))


def make_sales_overview(pipeline: dict, totals: dict | None = None, by_owner=()):
    """The ERP site's `get_overview` answer (TBO Smart hub-leads-api.md §2.4) for the sales
    reports: `pipeline` is {stage: (type, colour, count)} in pipeline order, `by_owner`
    each person's row as the site sends it."""
    return {
        "currency": "INR",
        "stale_days": 21,
        "people": [{"user": r["user"], "full_name": r["full_name"]} for r in by_owner],
        "pipeline": [
            {"stage": stage, "type": kind, "color": colour, "count": count}
            for stage, (kind, colour, count) in pipeline.items()
        ],
        "totals": totals or {},
        "lost_reasons": [],
        "by_owner": list(by_owner),
    }


def make_lead_row(name: str, company: str, stage: str, **values) -> dict:
    """A row of the ERP site's `list_leads` (hub-leads-api.md §2.1)."""
    return {
        "name": name,
        "company_name": company,
        "lead_name": values.pop("contact", company),
        "mobile_no": values.pop("mobile", ""),
        "tbo_stage": stage,
        "lead_owner": values.pop("owner", None),
        "owner_name": values.pop("owner_name", ""),
        "latest_quotation": None,
        "latest_proposal": None,
        **values,
    }


def make_presales_executive(email: str, full_name: str):
    """Creates an agent with the Presales Executive role, who is given sales targets."""
    from helpdesk.content_team import PRESALES_EXECUTIVE_ROLE, ensure_role

    ensure_role()
    return make_tasky_user(email, full_name, roles=(PRESALES_EXECUTIVE_ROLE,))


def make_sales_target(employee: str, month: str, criteria: list[dict]):
    """Assigns `criteria` ({criterion, value_type, target, measure?}) to `employee` for
    `month` ("2026-11") the way the Assign page does, as the current user (a Sales Head)."""
    from helpdesk.api.sales_targets import assign_targets

    return assign_targets(month, [employee], criteria)


def attach_file(doctype: str, name: str, file_name: str = "draft.png"):
    """Attaches a small private file to a document as the current user, the way the
    upload button does (it needs write permission on the document)."""
    return frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "attached_to_doctype": doctype,
            "attached_to_name": name,
            "is_private": 1,
            "content": b"x",
        }
    ).insert()


def make_project(
    project_name: str,
    members: list[tuple[str, str]] | None = None,
    owner: str | None = None,
):
    """Creates a Project directly, bypassing the tasky API.

    `members` is a list of (user, project role) pairs; `owner` defaults to the session user.
    """
    doc = frappe.get_doc(
        {
            "doctype": "Project",
            "project_name": project_name,
            "status": "Open",
            "users": [{"user": u, "custom_role": role} for u, role in members or []],
        }
    )
    doc.insert(ignore_permissions=True)
    if owner:
        # insert always records the session user as owner
        doc.db_set("owner", owner, update_modified=False)
    return doc


def make_customer_project(
    customer: str, project_name: str, members: list[tuple[str, str]] | None = None
) -> str:
    """Creates an open Project for `customer` (see make_project) and returns its name."""
    project = make_project(project_name, members=members).name
    frappe.db.set_value("Project", project, "customer", customer)
    return project


def make_project_file(
    project: str,
    file_name: str = "master-prompt.md",
    content: bytes = b"# Master prompt\n\nBe concise.",
    for_users: list[str] | None = None,
    user: str | None = None,
    folder: str | None = None,
) -> str:
    """Adds a file to a project (in `folder` when given) through the project files
    API, as `user` (default: the session user), and returns the File's name."""
    from helpdesk.api.project_files import add_project_file

    def add():
        return add_project_file(project, file_name, content, for_users, folder)["name"]

    return run_as_user(user, add) if user else add()


def make_pdf(pages: list[str]) -> bytes:
    """A small, real PDF with one line of text per page ('' for a page without text: a scan)."""
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [{}] /Count {} >>".format(
            " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages))), len(pages)
        ),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET" if text else ""
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * i} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return out


def make_image_bytes(fmt: str, colour: str = "teal") -> bytes:
    """A real 4×4 image in `fmt` (PNG, JPEG, WEBP, GIF), for upload tests."""
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (4, 4), colour).save(out, format=fmt)
    return out.getvalue()


def make_task_attachment(
    task: str,
    file_name: str = "screenshot.png",
    content: bytes = b"\x89PNG\r\n\x1a\n" + b"\0" * 64,
    user: str | None = None,
) -> str:
    """Attaches an image or video to a task through the task attachments API, as
    `user` (default: the session user), and returns the File's name. The default
    content starts with PNG's magic number, which is all the type check reads."""
    from helpdesk.api.task_attachments import add_task_attachment

    def add():
        return add_task_attachment(task, file_name, content)["name"]

    return run_as_user(user, add) if user else add()


def make_project_folder(
    project: str,
    folder_name: str = "Prompts",
    for_users: list[str] | None = None,
    user: str | None = None,
    parent_folder: str | None = None,
) -> str:
    """Creates a folder of project files (inside `parent_folder` when given) through
    the API, as `user` (default: the session user), and returns its name."""
    from helpdesk.api.project_files import create_project_folder

    def create():
        return create_project_folder(
            project, folder_name, for_users=for_users, parent_folder=parent_folder
        )["name"]

    return run_as_user(user, create) if user else create()


def call_project_files(user: str, method: str, **kwargs):
    """Calls helpdesk.api.project_files.<method> as `user` through frappe.call, so
    arguments the method doesn't take are dropped as they are for a request."""
    return run_as_user(
        user, lambda: frappe.call(f"helpdesk.api.project_files.{method}", **kwargs)
    )


def mark_project_item(
    user: str,
    project: str,
    kind: str,
    item: str,
    status: str = "Superseded",
    superseded_by: str | None = None,
    note: str | None = None,
) -> dict:
    """Sets a project file's or folder's status (Superseded by default) as `user`.
    `kind` is "file" (item = the File) or "folder"."""
    return call_project_files(
        user,
        "set_project_item_status",
        project=project,
        kind=kind,
        item=item,
        status=status,
        superseded_by=superseded_by,
        note=note,
    )


def make_project_item_comment(
    user: str,
    project: str,
    kind: str,
    item: str,
    content: str = "Is this the latest version?",
    mentions: list[str] | None = None,
) -> str:
    """Comments on a project file or folder as `user` and returns the Comment's name."""
    return call_project_files(
        user,
        "add_item_comment",
        project=project,
        kind=kind,
        item=item,
        content=content,
        mentions=mentions,
    )["name"]


def make_department(name: str, **kwargs):
    """Creates an active HD Department at the end of the list, or returns the existing one."""
    if frappe.db.exists("HD Department", name):
        return frappe.get_doc("HD Department", name)
    return frappe.get_doc(
        {"doctype": "HD Department", "department_name": name, **kwargs}
    ).insert(ignore_permissions=True)


def make_task_template(template_name: str, tasks: list[dict]):
    """Creates an HD Task Template; each of `tasks` is a template task row (task_name, category, ...)."""
    return frappe.get_doc(
        {
            "doctype": "HD Task Template",
            "template_name": template_name,
            "tasks": [{"sort_order": i, **task} for i, task in enumerate(tasks)],
        }
    ).insert(ignore_permissions=True)


def make_content_campaign(campaign_name: str, customer: str, **kwargs):
    """Creates an HD Content Campaign for `customer`."""
    return frappe.get_doc(
        {
            "doctype": "HD Content Campaign",
            "campaign_name": campaign_name,
            "customer": customer,
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def make_content_option(doctype: str, name: str, **kwargs):
    """Creates an HD Content Platform or HD Content Post Type named `name`, as the team would."""
    field = "platform_name" if doctype == "HD Content Platform" else "post_type_name"
    return frappe.get_doc({"doctype": doctype, field: name, **kwargs}).insert(
        ignore_permissions=True
    )


def hold_commits(test_case):
    """Rolls back everything a test wrote, even where Frappe commits mid-test.

    Assigning a task sends the assignee an email, and in tests that email is sent
    at once and commits; without this a post's tasks would leak into other tests.
    """
    test_case.addCleanup(frappe.db.rollback)
    commit = patch.object(frappe.db, "commit")
    commit.start()
    test_case.addCleanup(commit.stop)


def mark_missed_posts_alerted():
    """Marks every post already on the site as alerted, so the hourly missed-post alert
    finds only the posts a test makes (a shared test site keeps old overdue posts). Use
    with `hold_commits`, which rolls it back."""
    Post = frappe.qb.DocType("HD Content Post")
    frappe.qb.update(Post).set(Post.missed_alert_sent, 1).run()


def make_content_project(customer: str) -> str:
    """Returns the project the customer's post tasks go to, creating an open Content
    Calendar project for them if they have no open project.

    A post can't create tasks without one (HDContentPost.require_content_project)."""
    from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
        CONTENT_PROJECT_TYPE,
        content_project_for,
    )

    if project := content_project_for(customer):
        return project
    project = make_customer_project(customer, f"{customer} - Content calendar")
    frappe.db.set_value("Project", project, "project_type", CONTENT_PROJECT_TYPE)
    return project


def make_customer_branch(
    customer: str,
    branch_name: str,
    project: str | None = None,
    approvers: list[str] | None = None,
    **kwargs,
):
    """Creates an HD Customer Branch ("<customer> - <branch_name>"), optionally with its
    own project and the emails that approve its posts."""
    return frappe.get_doc(
        {
            "doctype": "HD Customer Branch",
            "customer": customer,
            "branch_name": branch_name,
            "project": project,
            "approvers": [{"email": email} for email in approvers or []],
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def make_content_post(
    title: str, customer: str | None = None, with_project: bool = True, **kwargs
):
    """Creates an HD Content Post: an Instagram Idea a week out unless overridden.

    Every post needs a posting date; pass `publish_on` to choose it. The customer gets a
    project (make_content_project) unless `with_project` is False.
    """
    from frappe.utils import add_to_date, now_datetime

    if customer and with_project:
        make_content_project(customer)
    return frappe.get_doc(
        {
            "doctype": "HD Content Post",
            "title": title,
            "customer": customer,
            "channel": "Instagram",
            "status": "Idea",
            "publish_on": add_to_date(now_datetime(), days=7),
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def make_content_post_due(title: str, customer: str, days: int, **kwargs):
    """Creates a Drafting HD Content Post due at 10:00, `days` from today (negative: past)."""
    from frappe.utils import add_days, nowdate

    return make_content_post(
        title,
        customer,
        status="Drafting",
        publish_on=f"{add_days(nowdate(), days)} 10:00:00",
        **kwargs,
    )


def make_support_connection(
    customer: str, site_url: str = "https://erp.example.com", **kwargs
):
    """Creates a Connected HDS Support Connection for `customer` (no real credentials)."""
    return frappe.get_doc(
        {
            "doctype": "HDS Support Connection",
            "customer_name": customer,
            "site_url": site_url,
            "connection_status": "Connected",
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def run_client_pull(connection: str, error: str | None = None) -> int:
    """Runs one ticket pull of `connection` with the customer site mocked: the call fails
    with `error`, or the site answers with no pending tickets. Returns tickets made."""
    from helpdesk import ticket_puller

    client = (
        patch.object(ticket_puller, "MCPClient", side_effect=RuntimeError(error))
        if error
        else patch.object(ticket_puller, "MCPClient")
    )
    with client, patch.object(ticket_puller, "_pending_tickets", return_value=[]):
        return ticket_puller.pull_connection(connection)


def get_outage_logs(connection: str) -> list[str]:
    """Titles of the Error Logs written about `connection` being unreachable."""
    return frappe.get_all(
        "Error Log",
        filters={
            "reference_doctype": "HDS Support Connection",
            "reference_name": connection,
        },
        pluck="method",
    )


def get_task_todos(task: str) -> list[tuple[str, str]]:
    """The task's ToDos as (allocated_to, status) pairs, oldest first."""
    return [
        (t.allocated_to, t.status)
        for t in frappe.get_all(
            "ToDo",
            filters={"reference_type": "Task", "reference_name": task},
            fields=["allocated_to", "status"],
            order_by="creation asc",
        )
    ]


def make_ticket_communication(
    ticket: str,
    content: str,
    sender: str = "customer@example.com",
    sent_or_received: str = "Received",
):
    """Creates an email Communication on an HD Ticket, as if received from (or sent to) the customer."""
    return frappe.get_doc(
        {
            "doctype": "Communication",
            "communication_type": "Communication",
            "communication_medium": "Email",
            "sent_or_received": sent_or_received,
            "subject": f"Re: {ticket}",
            "sender": sender,
            "content": content,
            "reference_doctype": "HD Ticket",
            "reference_name": ticket,
        }
    ).insert(ignore_permissions=True)


def make_ai_support_session(ticket: str, connection: str | None = None, **kwargs):
    """Creates an HDS AI Support Session for `ticket` (no investigation is run)."""
    return frappe.get_doc(
        {
            "doctype": "HDS AI Support Session",
            "ticket": ticket,
            "connection": connection,
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def make_assignment(doctype: str, name: str, user: str):
    """Assigns a document to `user` the normal way (ToDo), which is what sets `_assign`."""
    from helpdesk.utils import add_assignment

    add_assignment(
        {"doctype": doctype, "name": str(name), "assign_to": [user]},
        ignore_permissions=True,
    )


def make_task(project: str, subject: str, exp_end_date=None, **kwargs):
    """Creates an open Task in `project` directly, bypassing the tasky API."""
    return frappe.get_doc(
        {
            "doctype": "Task",
            "subject": subject,
            "project": project,
            "status": "Open",
            "exp_end_date": exp_end_date,
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def make_task_in_status(project: str, subject: str, status: str, **values) -> str:
    """Creates a Task in `project` and sets its status and any other `values`
    (e.g. slip_count) straight in the database, skipping the hold, review and
    slip hooks; returns its name. For tests that need a project in every state."""
    task = make_task(project, subject).name
    frappe.db.set_value("Task", task, {"status": status, **values})
    return task


def start_task_timer(task: str, hours_ago: float, estimated_hours: float = 0):
    """Puts `task` in Working with its timer started `hours_ago`, as if the assignee began
    it then, and sets its estimated hours."""
    frappe.db.set_value(
        "Task",
        task,
        {
            "status": "Working",
            "custom_timer_start": add_to_date(now_datetime(), hours=-hours_ago),
            "custom_timer_elapsed": 0,
            "custom_estimated_hours": estimated_hours,
        },
    )


def make_assigned_task(
    project: str, subject: str, assignee: str, assigned_by: str, **kwargs
) -> str:
    """Creates an open Task in `project`, due in five days (the next working day when that is a
    day off, so no "due date moved" note joins its activity), that `assigned_by` creates and
    gives to `assignee` (so the ToDo names them as the assigner); returns its name."""
    from frappe.utils import add_days, nowdate

    kwargs.setdefault("description", f"{subject}: agreed with the customer.")

    def create():
        due = saved_due(add_days(nowdate(), 5))
        task = make_task(project, subject, due, **kwargs).name
        make_assignment("Task", task, assignee)
        return task

    return run_as_user(assigned_by, create)


def make_planned_task(
    project: str, subject: str, assignee: str, hours: float, due, **kwargs
) -> str:
    """Creates an open Task in `project` estimated at `hours` and due on `due`, assigned
    to `assignee`; returns its name. For capacity planning tests."""
    task = make_task(project, subject, due, custom_estimated_hours=hours, **kwargs).name
    make_assignment("Task", task, assignee)
    return task


def make_done_task(
    project: str, subject: str, assignee: str, completed_on, due=None, **kwargs
) -> str:
    """Creates a Task in `project` assigned to `assignee`, due on `due`, and marks it
    Completed on `completed_on`; returns its name. For team dashboard tests."""
    task = make_task(project, subject, due, **kwargs).name
    make_assignment("Task", task, assignee)
    frappe.db.set_value(
        "Task", task, {"status": "Completed", "completed_on": completed_on}
    )
    return task


def make_self_made_done_task(
    project: str, subject: str, user: str, completed_on, due=None, **kwargs
) -> str:
    """Creates a Task that `user` makes and takes themselves (they create it and
    assign it to themselves), due on `due` and Completed on `completed_on`;
    returns its name. The Scoreboard weighs such tasks half."""
    task = make_assigned_task(project, subject, user, user, **kwargs)
    frappe.db.set_value(
        "Task",
        task,
        {"status": "Completed", "completed_on": completed_on, "exp_end_date": due},
    )
    return task


def score_stats(**values) -> dict:
    """A person's Scoreboard numbers (team_dashboard.blank) with `values` set.
    Unless given, the quality-weighted values equal the weights (unrated work)."""
    from helpdesk.team_dashboard import blank

    values.setdefault("value", values.get("weight", 0.0))
    values.setdefault("value_on_time", values.get("weight_on_time", 0.0))
    return {**blank(), **values}


def rate_task_as(user: str, task: str, rating: str | None):
    """`user` gives a completed task its quality rating through the API."""
    return call_as_user(user, "helpdesk.tasky.api.rate_task", task=task, rating=rating)


def make_done_ticket_task(project: str, subject: str, assignee: str, completed_on):
    """Creates a resolved HD Ticket and a completed Task made from it (hd_ticket),
    assigned to `assignee`; returns (ticket name, task name)."""
    ticket = make_ticket(subject=subject).name
    frappe.db.set_value(
        "HD Ticket", ticket, {"status": "Resolved", "status_category": "Resolved"}
    )
    task = make_done_task(project, subject, assignee, completed_on, hd_ticket=ticket)
    return ticket, task


def make_team_champion(
    period_type: str, start, end, user: str, score: float, department=None, **kwargs
):
    """Stores an HD Team Champion as if `close_period` had kept it, with a
    one-line breakdown; for reading closed periods back."""
    breakdown = [{"key": "tasks", "points": score, "detail": "Tasks done: 2"}]
    return frappe.get_doc(
        {
            "doctype": "HD Team Champion",
            "period_type": period_type,
            "period_start": start,
            "period_end": end,
            "department": department,
            "user": user,
            "score": score,
            "breakdown": json.dumps(breakdown),
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def make_member_day(project: str, member: str, lead: str, teammate: str) -> dict:
    """A project member's open work like the day that showed a false "All clear" on
    Home: eight tasks `lead` gave `member` (one overdue, one due today, a key task
    in progress, one in progress with its timer paused, two on hold waiting on the
    customer, one without a due date, one due in three days), one `member` gave
    `teammate` that is overdue, and one of `teammate`'s own that `member` must not
    see. Returns the task names by those keys."""
    from frappe.utils import add_days, nowdate

    today = nowdate()

    def task(subject: str, assignee: str, by: str, **values) -> str:
        name = make_assigned_task(project, subject, assignee, by)
        frappe.db.set_value("Task", name, values)
        return name

    def held(subject: str, days: int) -> str:
        return task(
            subject,
            member,
            lead,
            status="On Hold",
            hold_reason="Waiting on customer",
            hold_note="Asked for the bank statement",
            hold_since=add_days(today, -days),
            hold_by=member,
        )

    tasks = {
        "overdue": task(
            "Fix the GST return", member, lead, exp_end_date=working_day_ago(2)
        ),
        "due_today": task("Post the Onam reel", member, lead, exp_end_date=today),
        "key_working": task(
            "Migrate the item master",
            member,
            lead,
            exp_end_date=add_days(today, 10),
            is_key=1,
        ),
        "paused": task(
            "Draft the user manual",
            member,
            lead,
            status="Working",
            exp_end_date=add_days(today, 20),
            custom_timer_elapsed=1.5,
        ),
        "held_long": held("Reconcile the bank feed", 3),
        "held_short": held("Map the cost centres", 1),
        "no_date": task("Clean up old leads", member, lead, exp_end_date=None),
        "coming_up": task(
            "Train the sales team", member, lead, exp_end_date=add_days(today, 3)
        ),
        "given_out": task(
            "Design the invoice print",
            teammate,
            member,
            exp_end_date=working_day_ago(1),
        ),
        "teammate_own": task(
            "Fix the payroll script", teammate, lead, exp_end_date=working_day_ago(4)
        ),
    }
    start_task_timer(tasks["key_working"], hours_ago=1)
    return tasks


def log_hours(
    user: str, project: str, hours: float, day, at: str = "10:00:00", **log
) -> str:
    """Creates a draft Timesheet of `hours` on `project` on `day` at `at`, logged by
    `user` (its owner); returns its name. `log` passes `task` or `notes` on."""
    sheet = make_timesheet(project, hours, f"{day} {at}", **log).name
    frappe.db.set_value("Timesheet", sheet, "owner", user, update_modified=False)
    return sheet


def call_team_dashboard(user: str, today, method: str = "get_team_dashboard", **kwargs):
    """Calls a helpdesk.api.team_dashboard endpoint as `user` with today fixed, so
    only the test's records fall in the period, and nothing cached carries over."""
    from helpdesk.team_dashboard import clear_cache

    clear_cache()
    with patch("helpdesk.api.team_dashboard.nowdate", return_value=str(today)):
        return run_as_user(
            user,
            lambda: frappe.call(f"helpdesk.api.team_dashboard.{method}", **kwargs),
        )


def call_repeat_issues(
    user: str,
    today,
    method: str = "helpdesk.api.repeat_issues.get_repeat_issues",
    **kwargs,
):
    """Calls a repeat issues endpoint (the web's, or the app's with `method`) as `user`
    with today fixed, so only the test's records fall in the window, and no detected
    clusters cached by an earlier call carry over."""
    from helpdesk.repeat_issues import CACHE_PREFIX

    frappe.cache.delete_keys(f"{CACHE_PREFIX}:")
    with patch("helpdesk.api.repeat_issues.nowdate", return_value=str(today)):
        return run_as_user(user, lambda: frappe.call(method, **kwargs))


def use_support_department(name: str | None):
    """Patches Settings → Follow-ups so tickets belong to the department `name`
    (None for no support department); use it as a context manager."""
    return patch(
        "helpdesk.follow_ups.get_settings",
        return_value=frappe._dict(ticket_department=name),
    )


def capture_list_updates(fn, doctype: str = "Task") -> list[str]:
    """Runs `fn()` and returns the names of the `doctype` records it announced
    through the `list_update` realtime event (Frappe's own on save, or ours)."""
    sent = []
    publish = frappe.publish_realtime

    def record(event=None, message=None, *args, **kwargs):
        if event == "list_update" and (message or {}).get("doctype") == doctype:
            sent.append(message["name"])
        return publish(event, message, *args, **kwargs)

    with patch("frappe.publish_realtime", side_effect=record):
        fn()
    return sent


def make_task_created_on(project: str, subject: str, day, **values) -> str:
    """Creates an open Task in `project` that reads as created on `day` (creation is
    written straight to the database), plus any other `values`; returns its name."""
    task = make_task(project, subject).name
    frappe.db.set_value(
        "Task", task, {"creation": f"{day} 10:00:00", **values}, update_modified=False
    )
    return task


def record_versions(test_case):
    """Turns version history on for every save in the test, including saves inside the
    APIs. Tests skip it unless a save asks, and a task's activity is read from it."""
    from frappe.model.document import Document

    save = Document._save

    def save_with_version(self, ignore_permissions=None, ignore_version=None):
        keep = False if ignore_version is None else ignore_version
        return save(self, ignore_permissions, keep)

    recording = patch.object(Document, "_save", save_with_version)
    recording.start()
    test_case.addCleanup(recording.stop)


def save_task_as(user: str, task: str, **values):
    """Sets `values` on the Task and saves it as `user`, the way the task form does."""

    def save():
        doc = frappe.get_doc("Task", task)
        doc.update(values)
        doc.save()

    run_as_user(user, save)


def use_date_format(test_case, date_format: str):
    """Sets the site's date format (e.g. "dd-mm-yyyy") for the test and restores it after.
    Version history stores dates in this format."""
    previous = frappe.db.get_default("date_format")

    def apply(value):
        frappe.db.set_default("date_format", value)
        frappe.local.user_date_format = None

    apply(date_format)
    test_case.addCleanup(apply, previous)


def get_task_activity_as(user: str, task: str, kind: str | None = None) -> list[dict]:
    """The task's activity items as `user` sees them, newest first; only `kind` if given."""
    items = call_as_user(user, "helpdesk.tasky.api.get_task_activity", task=task)[
        "items"
    ]
    return [i for i in items if not kind or i["kind"] == kind]


def make_employee(user: str, employee_name: str | None = None):
    """Creates an active Employee linked to `user` (the hub doesn't need one per agent)."""
    return frappe.get_doc(
        {
            "doctype": "Employee",
            "employee_name": employee_name or user,
            "user_id": user,
            "status": "Active",
        }
    ).insert(ignore_permissions=True)


def get_meeting_timesheets(meeting: str) -> list[dict]:
    """The Timesheets with a time log for `meeting` (owner, employee, docstatus, and
    that log's hours, from_time, description, task, project, custom_billable), by owner."""
    return frappe.db.sql(
        """select ts.name, ts.owner, ts.employee, ts.docstatus, log.hours,
            log.from_time, log.description, log.task, log.project, log.custom_billable
        from `tabTimesheet Detail` log join `tabTimesheet` ts on ts.name = log.parent
        where log.parenttype = 'Timesheet' and log.meeting = %s
        order by ts.owner""",
        meeting,
        as_dict=True,
    )


def get_task_timesheets(task: str) -> list[str]:
    """Names of the Timesheets that have a time log for `task`."""
    return frappe.get_all(
        "Timesheet Detail",
        filters={"parenttype": "Timesheet", "task": task},
        pluck="parent",
        distinct=True,
    )


def make_work_summary(customer: str, **kwargs):
    """Creates an HD Work Summary for `customer` for the last 7 days, without stats or AI."""
    from frappe.utils import add_days, nowdate

    return frappe.get_doc(
        {
            "doctype": "HD Work Summary",
            "customer": customer,
            "period_start": add_days(nowdate(), -6),
            "period_end": nowdate(),
            "summary": "<p>Test summary</p>",
            "stats": "{}",
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def run_as_user(user: str, fn):
    """Calls `fn()` as `user`, then switches back to Administrator."""
    frappe.set_user(user)
    try:
        return fn()
    finally:
        frappe.set_user("Administrator")


def call_as_user(as_user: str, method: str, **kwargs):
    """Calls the whitelisted `method` (a dotted path) through `frappe.call` as `as_user`,
    then switches back to Administrator. `as_user` leaves `user` free for the method."""
    return run_as_user(as_user, lambda: frappe.call(method, **kwargs))


def hand_over_task_as(
    user: str, task: str, teammate: str, reason: str = "Moving to the Galom go-live"
):
    """`user` hands `task` over to `teammate` through the whitelisted hand_over_task."""
    return call_as_user(
        user,
        "helpdesk.tasky.api.hand_over_task",
        task=task,
        teammate=teammate,
        reason=reason,
    )


def reassign_task_as(user: str, task: str, assignee: str):
    """`user` gives `task` to `assignee` through the whitelisted update_task (Edit task)."""
    return call_as_user(
        user, "helpdesk.tasky.api.update_task", task=task, assigned_to=assignee
    )


def get_content_task(post: str, role: str) -> str | None:
    """The Task a content post made for one role ("Writer", "Designer", …)."""
    return frappe.db.get_value(
        "Task", {"content_post": post, "content_role": role}, "name"
    )


def get_content_tasks_as(user: str, start, end, **filters) -> dict:
    """The content calendar's Tasks view (helpdesk.api.content_tasks.get_content_tasks)
    for `user`: the role tasks of the posts going live between `start` and `end`."""
    return call_as_user(
        user,
        "helpdesk.api.content_tasks.get_content_tasks",
        start=str(start),
        end=str(end),
        **filters,
    )


def get_department_walls_as(as_user: str, user: str) -> list[str]:
    """`user`'s department wall roles, as Settings → Agents asks for them as `as_user`."""
    return call_as_user(
        as_user, "helpdesk.api.departments.get_department_walls", users=[user]
    )[user]


def set_department_wall_as(as_user: str, user: str, role: str):
    """`as_user` sets `user`'s department wall ("" for none) from Settings → Agents."""
    return call_as_user(
        as_user,
        "helpdesk.api.departments.set_department_wall",
        user=user,
        role=role,
    )


def set_department_heads_as(as_user: str, department: str, heads: list[str]):
    """`as_user` sets who heads `department` from Settings → Departments."""
    return call_as_user(
        as_user,
        "helpdesk.api.departments.set_department_heads",
        department=department,
        heads=heads,
    )


def get_visible_tasks(user: str, project: str | None = None) -> set[str]:
    """Names of the Tasks `user` may list (through `frappe.get_list`, so `task_query`
    and the department walls apply), in `project` when given."""
    filters = {"project": project} if project else {}
    return set(
        run_as_user(
            user,
            lambda: frappe.get_list(
                "Task", filters=filters, pluck="name", limit_page_length=0
            ),
        )
    )


def get_session_user_as(user: str) -> dict:
    """What the app boots with for `user` (`helpdesk.api.auth.get_user`): their flags."""
    return call_as_user(user, "helpdesk.api.auth.get_user")


def get_content_team_as(as_user: str, users: list[str]) -> list[str]:
    """Which of `users` are in the content team, as Settings → Agents asks as `as_user`."""
    return call_as_user(
        as_user, "helpdesk.api.departments.get_content_team", users=users
    )


def get_visible_content_posts(user: str) -> set[str]:
    """Names of the HD Content Posts `user` may list (through `frappe.get_list`, so the
    post's permission query and the content team rule apply)."""
    return set(
        run_as_user(
            user,
            lambda: frappe.get_list(
                "HD Content Post", pluck="name", limit_page_length=0
            ),
        )
    )


def get_task_completed_notices(task: str) -> list:
    """The Task Completed HD Notifications sent about `task` (user_to, user_from, message)."""
    return frappe.get_all(
        "HD Notification",
        filters={"reference_name": task, "notification_type": "Task Completed"},
        fields=["user_to", "user_from", "message"],
    )


def get_reminder_messages(user: str, reference_name) -> list[str]:
    """Messages of the Reminder HD Notifications sent to `user` about a document."""
    return frappe.get_all(
        "HD Notification",
        filters={
            "user_to": user,
            "notification_type": "Reminder",
            "reference_name": str(reference_name),
        },
        pluck="message",
    )


def get_assignment_notices(user: str, reference_name) -> list[str]:
    """Messages of the Assignment HD Notifications sent to `user` about a document, oldest first."""
    return frappe.get_all(
        "HD Notification",
        filters={
            "user_to": user,
            "notification_type": "Assignment",
            "reference_name": str(reference_name),
        },
        order_by="creation asc",
        pluck="message",
    )


def get_assignment_state(user: str, task: str, source: str = "my_work") -> str | None:
    """The New / Reassigned mark `user` sees on `task` in My Work (`source` "my_work")
    or My Tasks ("my_tasks"); None when the task is unmarked or not in the list."""
    if source == "my_work":
        rows = call_as_user(user, "helpdesk.api.work.get_my_work")["items"]
    else:
        rows = call_as_user(user, "helpdesk.tasky.api.get_my_tasks")
    return next((r.get("assignment_state") for r in rows if r["name"] == task), None)


def send_task_reminder(task: str, escalate: bool = False) -> str:
    """Reminds `task`'s assignees through notify_users (the panel plus chat or email),
    as any reminder reaches people; returns the message sent."""
    from helpdesk.work_reminders import notify_users

    doc = frappe.get_doc("Task", task)
    message = f"Due tomorrow: {doc.subject}"
    notify_users(doc.assignees(), "Task", task, message, escalate=escalate)
    return message


FOLLOW_UP_MONDAY = datetime(2026, 10, 12, 11, 0)


def follow_up_context(now=None, holidays=(), **settings):
    """A follow-ups Context at `now` (default: Monday 12 Oct 2026, 11:00, in working
    hours) on a Monday-to-Saturday calendar with Sundays and `holidays` off, with
    HD Follow Up Settings' defaults plus `settings`."""
    from helpdesk import follow_ups

    doc = frappe.get_doc(follow_ups.SETTINGS)
    doc.update(settings)
    holidays = {getdate(day) for day in holidays}
    with patch.object(
        follow_ups,
        "working_day_checker",
        return_value=lambda day: day.weekday() != 6 and day not in holidays,
    ):
        calendar = follow_ups.WorkCalendar(getdate(now or FOLLOW_UP_MONDAY))
    calendar.sla = None
    return follow_ups.Context(doc, now or FOLLOW_UP_MONDAY, calendar)


def make_follow_up_handoff(user: str, doctype: str, name, handed_on):
    """Records that a follow-up on `doctype` `name` went to `user`'s delegate on
    `handed_on` (helpdesk.follow_ups.record_handoffs writes these)."""
    return frappe.get_doc(
        {
            "doctype": "HD Follow Up Handoff",
            "user": user,
            "reference_doctype": doctype,
            "reference_name": str(name),
            "handed_on": handed_on,
        }
    ).insert(ignore_permissions=True)


def get_follow_up_notices(user: str, reference_name) -> list[dict]:
    """The follow-up HD Notifications `user` has about a document: message, key, read."""
    return frappe.get_all(
        "HD Notification",
        filters={
            "user_to": user,
            "reference_name": str(reference_name),
            "dedupe_key": ("like", "follow-up:%"),
        },
        fields=["name", "message", "dedupe_key", "read"],
    )


def set_follow_up_settings(**values):
    """Saves HD Follow Up Settings with `values`."""
    doc = frappe.get_doc("HD Follow Up Settings")
    doc.update(values)
    doc.save(ignore_permissions=True)
    return doc


TEST_BOT_SERVICE_URL = "https://smba.trafficmanager.net/emea/"


def enable_chat_notifications(platform: str = "Microsoft Teams", **settings):
    """Turns on HD Chat Settings for `platform` with a dummy Slack token and no Teams channel
    picked, plus any overrides. On Teams, messages need the TBO Copilot bot (enable_teams_bot)."""
    doc = frappe.get_doc("HD Chat Settings")
    doc.update(
        {
            "enabled": 1,
            "platform": platform,
            "email_when_unreachable": 1,
            "slack_bot_token": "xoxb-test-token",
            "slack_escalation_channel": "",
            "teams_bot_channel": None,
            "teams_infra_channel": None,
            **settings,
        }
    )
    doc.save(ignore_permissions=True)
    frappe.clear_document_cache("HD Chat Settings", "HD Chat Settings")
    frappe.cache.delete_keys("helpdesk:slack_user:")
    return doc


def make_teams_channel(
    channel_name: str | None = "Delivery",
    team_name: str = "Bot Test Team",
    channel_id: str | None = None,
    active: int = 1,
):
    """An HDS Teams Channel the TBO Copilot bot knows, as if it had been added to the team."""
    channel_id = channel_id or f"19:{frappe.generate_hash(length=12)}@thread.tacv2"
    return frappe.get_doc(
        {
            "doctype": "HDS Teams Channel",
            "team_id": "19:bot-test-team@thread.tacv2",
            "team_name": team_name,
            "channel_id": channel_id,
            "channel_name": channel_name,
            "service_url": TEST_BOT_SERVICE_URL,
            "tenant_id": "tenant-1",
            "active": active,
        }
    ).insert(ignore_permissions=True)


def enable_teams_bot(test_case):
    """The TBO Copilot bot set up (HDS Copilot Settings → Teams bot), its Bot Framework calls
    recorded in `test_case.bot_calls` (method, service URL, path, body) and never sent."""
    from helpdesk.copilot import teams

    make_copilot_settings(
        enabled=1,
        teams_bot_enabled=1,
        teams_bot_app_id="bot-app-id",
        teams_bot_secret="s3cret",
        teams_tenant_id="tenant-1",
    )
    test_case.bot_calls = []

    def fake_call(method, service_url, path, body=None):
        test_case.bot_calls.append((method, service_url, path, body))
        return {"id": f"act-{len(test_case.bot_calls)}"}

    patcher = patch.object(teams, "call", side_effect=fake_call)
    patcher.start()
    test_case.addCleanup(patcher.stop)


def give_teams_chat(user: str, conversation_id: str | None = None) -> str:
    """`user` has a personal chat with the TBO Copilot bot (an HDS Teams User row), so the bot
    can message them. Returns the chat's conversation id."""
    conversation_id = conversation_id or f"a:personal-{user}"
    frappe.get_doc(
        {
            "doctype": "HDS Teams User",
            "aad_object_id": f"aad-{user}",
            "user": user,
            "email": user,
            "service_url": TEST_BOT_SERVICE_URL,
            "conversation_id": conversation_id,
        }
    ).insert(ignore_permissions=True)
    return conversation_id


def bot_cards(test_case, conversation: str) -> list[dict]:
    """What the faked TBO Copilot bot (enable_teams_bot) posted in one conversation, a person's
    chat or a channel: each message's text and its links."""
    cards = []
    for method, _url, path, body in test_case.bot_calls:
        if method != "POST" or path != f"/v3/conversations/{conversation}/activities":
            continue
        if body.get("text"):
            cards.append({"text": body["text"], "links": []})
            continue
        content = body["attachments"][0]["content"]
        cards.append(
            {
                # each paragraph and point is its own TextBlock (teams.text_blocks):
                # read back as one text, a line each
                "text": "\n".join(
                    block["text"]
                    for block in content["body"]
                    if block.get("type") == "TextBlock"
                ),
                "links": [
                    a["url"]
                    for a in content.get("actions") or []
                    if a["type"] == "Action.OpenUrl"
                ],
            }
        )
    return cards


def get_chat_secret(fieldname: str) -> str | None:
    """The stored (decrypted) value of a Password field in HD Chat Settings, or None."""
    return frappe.get_doc("HD Chat Settings").get_password(
        fieldname, raise_exception=False
    )


def make_error_log(title: str, at=None, test_case=None):
    """Creates an Error Log entry titled `title`, logged at `at` (default: now).

    Error Log is a MyISAM table: a rollback never removes its rows. With `test_case`, the row
    is deleted when the test ends, so a run leaves the site's Error Log as it was."""
    doc = frappe.get_doc(
        {"doctype": "Error Log", "method": title, "error": "Traceback (test)"}
    ).insert(ignore_permissions=True)
    if test_case:
        test_case.addCleanup(frappe.db.delete, "Error Log", {"name": doc.name})
    if at:
        frappe.db.set_value(
            "Error Log", doc.name, "creation", at, update_modified=False
        )
    return doc


def make_meeting_type(
    name: str,
    approver: str | None = None,
    branches: list[tuple[str, str]] | None = None,
    duration: int = 30,
) -> str:
    """An HD Meeting Type (replaced if it exists) with its `approver` and `branches`,
    each (branch, approver)."""
    if frappe.db.exists("HD Meeting Type", name):
        frappe.db.delete("HD Meeting Type Branch", {"parent": name})
        frappe.db.delete("HD Meeting Type", name)
    return (
        frappe.get_doc(
            {
                "doctype": "HD Meeting Type",
                "meeting_type": name,
                "default_duration": duration,
                "approver": approver,
                "branches": [
                    {"branch": branch, "approver": user}
                    for branch, user in branches or []
                ],
            }
        )
        .insert(ignore_permissions=True)
        .name
    )


def enable_teams_meetings(**values):
    """Turns on HD Meeting Settings with a dummy Microsoft Connected App (no real Graph call)."""
    app_name = "Test Microsoft Graph"
    if not frappe.db.exists("Connected App", {"provider_name": app_name}):
        frappe.get_doc(
            {
                "doctype": "Connected App",
                "provider_name": app_name,
                "client_id": "test-client-id",
                "client_secret": "test-client-secret",
                "token_uri": "https://login.example/tenant/oauth2/v2.0/token",
            }
        ).insert(ignore_permissions=True)
    app = frappe.db.get_value("Connected App", {"provider_name": app_name}, "name")
    doc = frappe.get_doc("HD Meeting Settings")
    doc.update(
        {
            "enabled": 1,
            "connected_app": app,
            "organizer": "The calendar of the person scheduling",
            "default_duration": 30,
            "reminder_minutes": 10,
            **values,
        }
    )
    doc.save(ignore_permissions=True)
    frappe.clear_document_cache("HD Meeting Settings", "HD Meeting Settings")
    frappe.cache.delete_value(f"helpdesk:graph_token:{app}")
    return doc


def make_lead_copy(
    erp_name: str, company_name: str = "", lead_name: str = "", **values
):
    """A lead in the hub's copy of the ERP's leads (HD Lead Mirror), as a sync leaves it;
    `values` sets other fields, e.g. lead_owner."""
    return frappe.get_doc(
        {
            "doctype": "HD Lead Mirror",
            "erp_name": erp_name,
            "company_name": company_name,
            "lead_name": lead_name,
            **values,
        }
    ).insert(ignore_permissions=True)


def make_meeting(
    reference_doctype: str,
    reference_name: str,
    starts_on,
    attendees: list[str],
    scheduled_by: str = "Administrator",
    **values,
):
    """Creates a scheduled HD Meeting as if Teams had already made it (no Graph call)."""
    return frappe.get_doc(
        {
            "doctype": "HD Meeting",
            "subject": values.pop("subject", "Test meeting"),
            "starts_on": starts_on,
            "ends_on": frappe.utils.add_to_date(starts_on, minutes=30),
            "reference_doctype": reference_doctype,
            "reference_name": str(reference_name),
            "organizer": values.pop("organizer", "organizer@meetings.example"),
            "scheduled_by": scheduled_by,
            "external_id": values.pop("external_id", "AAMk-test"),
            "join_url": values.pop(
                "join_url", "https://teams.microsoft.com/l/meetup-join/x"
            ),
            "attendees": [{"email": email} for email in attendees],
            **values,
        }
    ).insert(ignore_permissions=True)


def fake_graph_token(roles: list[str] | None = None) -> str:
    """An unsigned JWT shaped like a Microsoft access token, carrying `roles`."""
    import base64

    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    return f"{part({'alg': 'none'})}.{part({'roles': roles or []})}.signature"


def graph_response(payload: dict | None = None, status: int = 200):
    """A fake requests response (Microsoft Graph and its token endpoint, the Expo push
    service) whose json() is `payload`."""
    from unittest.mock import MagicMock

    response = MagicMock(status_code=status)
    response.json.return_value = payload or {}
    return response


def enable_mobile_push():
    frappe.db.set_single_value("HD Settings", "enable_mobile_push", 1)


def disable_mobile_push():
    frappe.db.set_single_value("HD Settings", "enable_mobile_push", 0)


TEST_MS_TENANT = "6f1c2b9e-0d4a-4c1e-9a57-3b2f8e4d1a10"
TEST_MS_CLIENT = "0b7e4c2a-91d3-4f6b-8e15-c2a9d7f3e604"


def make_oauth_client(app_name: str = "TBO Smart Test"):
    """Creates (or fetches) an OAuth Client set up like TBO Smart's: public app, scopes
    `all openid`, Agent and Agent Manager allowed."""
    name = frappe.db.get_value("OAuth Client", {"app_name": app_name})
    if name:
        return frappe.get_doc("OAuth Client", name)
    return frappe.get_doc(
        {
            "doctype": "OAuth Client",
            "app_name": app_name,
            "skip_authorization": 1,
            "scopes": "all openid",
            "redirect_uris": "tbosmart://oauth/callback",
            "default_redirect_uri": "tbosmart://oauth/callback",
            "grant_type": "Authorization Code",
            "response_type": "Code",
            "allowed_roles": [{"role": "Agent"}, {"role": "Agent Manager"}],
        }
    ).insert(ignore_permissions=True)


def enable_microsoft_sso(oauth_client: str):
    """Turns on TBO Smart's Microsoft single sign-in for the test tenant and app."""
    frappe.db.set_single_value(
        "HD Settings",
        {
            "enable_microsoft_sso": 1,
            "microsoft_tenant_id": TEST_MS_TENANT,
            "microsoft_client_id": TEST_MS_CLIENT,
            "mobile_oauth_client": oauth_client,
        },
    )


def disable_microsoft_sso():
    frappe.db.set_single_value("HD Settings", "enable_microsoft_sso", 0)


def issue_sso_token(user: str, client) -> dict:
    """An OAuth Bearer Token for `user` from `client`, as a Microsoft sign-in to TBO
    Smart issues it (no ID token needed)."""
    from helpdesk.api.mobile_auth import issue_tokens

    return issue_tokens(user, client)


def bearer_token_works(access_token: str) -> bool:
    """Whether Frappe's OAuth server accepts `access_token` on an API call, as it does
    for an `Authorization: Bearer` header."""
    from urllib.parse import urlencode

    from frappe.integrations.oauth2 import get_oauth_server

    uri = "https://hub.example/api/method/helpdesk.api.mobile.get_me?" + urlencode(
        {"access_token": access_token}
    )
    valid, _request = get_oauth_server().verify_request(
        uri, "GET", None, {}, ["all", "openid"]
    )
    return valid


def enable_offboarding(domains: str = "offboarding.example", **values):
    """Switches on offboarding from Microsoft for `domains`, out of dry run and with a
    limit of 5, reading the directory with enable_teams_meetings' app; `values`
    override HD Settings fields."""
    enable_teams_meetings()
    frappe.db.set_single_value(
        "HD Settings",
        {
            "offboard_removed_microsoft_users": 1,
            "offboarding_domains": domains,
            "offboarding_dry_run": 0,
            "offboarding_max_disables": 5,
            **values,
        },
    )


def microsoft_account(email: str, enabled: bool = True, **values) -> dict:
    """One account as Microsoft Graph's /users lists it."""
    return {
        "id": frappe.generate_hash(length=12),
        "accountEnabled": enabled,
        "mail": email,
        "userPrincipalName": email,
        "otherMails": [],
        "proxyAddresses": [f"SMTP:{email}"],
        **values,
    }


def mock_microsoft_directory(test_case, *pages: list, status: int = 200):
    """Microsoft Graph for the rest of the test: a fake app sign-in, then every read of
    /users answered with `pages` of accounts (chained by @odata.nextLink), or refused
    with `status`. Returns the mock of the Graph calls."""
    from helpdesk.teams_meetings import GRAPH

    pages = pages or ([],)
    marker = "$skiptoken=page"

    def answer(method, url, **kwargs):
        if status >= 300:
            error = {"code": "Authorization_RequestDenied", "message": "Denied"}
            return graph_response({"error": error}, status)
        number = int(url.rpartition(marker)[2]) if marker in url else 0
        body = {"value": pages[number]}
        if number + 1 < len(pages):
            body["@odata.nextLink"] = f"{GRAPH}/users?{marker}{number + 1}"
        return graph_response(body)

    token = patch(
        "helpdesk.teams_meetings.requests.post",
        return_value=graph_response(
            {"access_token": fake_graph_token(["User.Read.All"]), "expires_in": 3600}
        ),
    )
    calls = patch("helpdesk.teams_meetings.requests.request", side_effect=answer)
    token.start()
    test_case.addCleanup(token.stop)
    mocked = calls.start()
    test_case.addCleanup(calls.stop)
    return mocked


def make_rsa_key():
    """A fresh RSA private key, standing in for one of Microsoft's signing keys."""
    from cryptography.hazmat.primitives.asymmetric import rsa

    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def mock_microsoft_keys(test_case, key, kid: str = "test-key"):
    """Serves `key`'s public half as the tenant's JWKS (Entra's signing keys) for the
    rest of the test, and forgets keys cached by earlier tests."""
    from jwt import PyJWKClient
    from jwt.algorithms import RSAAlgorithm

    from helpdesk.api.mobile_auth import jwks_client

    jwk = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
    jwks_client.cache_clear()
    test_case.addCleanup(jwks_client.cache_clear)
    fetch = patch.object(PyJWKClient, "fetch_data", return_value={"keys": [jwk]})
    fetch.start()
    test_case.addCleanup(fetch.stop)


def refresh_oauth_token(client_id: str, refresh_token: str) -> dict:
    """POSTs grant_type=refresh_token to Frappe's own get_token, the way the app
    refreshes, and returns its JSON answer (new tokens, or `error`). Frappe raises for
    a refresh token it has never issued (a 404 over HTTP); that is an `error` too."""
    from frappe.integrations.oauth2 import get_token
    from werkzeug.test import EnvironBuilder
    from werkzeug.wrappers import Request

    builder = EnvironBuilder(
        path="/api/method/frappe.integrations.oauth2.get_token",
        method="POST",
        base_url="https://hub.example",
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
        },
    )
    previous = getattr(frappe.local, "request", None), frappe.local.response
    frappe.local.request = Request(builder.get_environ())
    try:
        get_token()
        return dict(frappe.local.response)
    except frappe.DoesNotExistError:
        return {"error": "unknown_refresh_token"}
    finally:
        frappe.local.request, frappe.local.response = previous


def microsoft_id_token(key, email: str, kid: str = "test-key", **claims) -> str:
    """A Microsoft-shaped ID token for `email`, signed RS256 with `key`: valid for the
    test tenant and app unless `claims` override (or, with None, remove) a claim."""
    import time

    import jwt

    now = int(time.time())
    payload = {
        "iss": f"https://login.microsoftonline.com/{TEST_MS_TENANT}/v2.0",
        "aud": TEST_MS_CLIENT,
        "tid": TEST_MS_TENANT,
        "sub": "test-subject",
        "oid": "test-object-id",
        "iat": now,
        "nbf": now,
        "exp": now + 3600,
        "uti": frappe.generate_hash(length=22),
        "email": email,
        "preferred_username": email,
        "name": email,
    }
    payload.update(claims)
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, key, algorithm="RS256", headers={"kid": kid})


def call_mobile_as(as_user: str, method: str, **kwargs):
    """Calls helpdesk.api.mobile.<method> through `frappe.call` as `as_user`, the way
    the TBO Smart app does; returns the whole {"v", "data", …} answer. `as_user` leaves
    `user` free for the method."""
    return call_as_user(as_user, f"helpdesk.api.mobile.{method}", **kwargs)


def call_mobile_on(as_user: str, today, method: str, **kwargs):
    """call_mobile_as with today fixed and the Scoreboard's cached numbers dropped,
    so only the test's records fall in the period (as call_team_dashboard does)."""
    from helpdesk.team_dashboard import clear_cache

    clear_cache()
    with patch("helpdesk.api.mobile.nowdate", return_value=str(today)):
        return call_mobile_as(as_user, method, **kwargs)


def make_follow_up(
    doctype: str, name, user: str, level: int = 0, severity: str = "overdue"
):
    """A follow-up on a task or ticket for `user` (its owner and its only recipient) at
    `level`, shaped as the engine finds them; a "breach" is an SLA one."""
    from helpdesk.follow_ups import FollowUp

    return FollowUp(
        doctype=doctype,
        name=str(name),
        title=str(name),
        rule="sla" if severity == "breach" else "overdue",
        stage=f"L{level}",
        severity=severity,
        text=f"Follow up on {name}",
        recipients=[user],
        owners=[user],
        level=level,
    )


def register_device_as(user: str, token: str, platform: str = "ios") -> dict:
    """Registers a phone's push token for `user` through the mobile API; returns the
    device the API sends back."""
    return call_mobile_as(
        user, "register_device", token=token, platform=platform, app_version="1.0.0"
    )["data"]


def get_pushed_messages(post_mock, notification: str) -> list[dict]:
    """The Expo messages a mocked requests.post sent for one HD Notification."""
    return [
        message
        for call in post_mock.call_args_list
        for message in call.kwargs.get("json") or []
        if message["data"]["notification"] == notification
    ]


def set_work_settings(**values):
    """Saves HD Work Settings (AI estimates, weekly off, Saturdays off) with `values`."""
    doc = frappe.get_doc("HD Work Settings")
    doc.update(values)
    doc.save(ignore_permissions=True)
    frappe.clear_document_cache("HD Work Settings", "HD Work Settings")
    return doc


def freeze_work_day(test, hour: int = 11, minute: int = 0) -> datetime:
    """Stops the clock for `test` at `hour`:`minute` on the latest day that is a working day
    and follows one (so "yesterday" can hold hours too), undone when the test ends.
    Timer tests need it: what counts depends on the time of day the suite happens to run.
    Returns the moment."""
    from datetime import time

    from frappe.utils import add_days

    from helpdesk.work_hours import work_windows

    # a day with work hours, not just off the holiday list: a Saturday can be a working day
    # on the calendar yet have no hours on the default SLA
    day = getdate()
    while not (work_windows(day) and work_windows(add_days(day, -1))):
        day = add_days(day, -1)
    moment = datetime.combine(day, time(hour, minute))
    # it keeps ticking: saving a document twice in one frozen second fails
    frozen = test.freeze_time(moment, tick=True)
    frozen.__enter__()
    test.addCleanup(frozen.__exit__, None, None, None)
    return moment


def make_time_session(
    task: str, user: str, start, end, logged: int = 0, hours: float | None = None
):
    """Inserts an HD Task Time Session straight (no clipping), as older timers saved them:
    `hours` defaults to the time between `start` and `end`."""
    from frappe.utils import get_datetime

    start, end = get_datetime(start), get_datetime(end)
    return frappe.get_doc(
        {
            "doctype": "HD Task Time Session",
            "task": task,
            "user": user,
            "started_at": start,
            "ended_at": end,
            "hours": (
                hours
                if hours is not None
                else round((end - start).total_seconds() / 3600, 2)
            ),
            "logged": logged,
        }
    ).insert(ignore_permissions=True)


def get_task_sessions(task: str, logged: int | None = None) -> list:
    """The task's HD Task Time Sessions (started_at, ended_at, hours, user, logged, timesheet),
    earliest first; only the `logged` (1) or not yet logged (0) ones when given."""
    filters = {"task": task}
    if logged is not None:
        filters["logged"] = logged
    return frappe.get_all(
        "HD Task Time Session",
        filters=filters,
        fields=["started_at", "ended_at", "hours", "user", "logged", "timesheet"],
        order_by="started_at asc",
    )


REPLAY_START_MS = 1_790_000_000_000
REPLAY_ERROR_MESSAGE = "Posting Date cannot be before the Invoice Date"


def make_replay_events(
    start_ms: int = REPLAY_START_MS, filler_clicks: int = 0
) -> list[dict]:
    """rrweb events for a short synthetic session on a customer's ERPNext.

    The customer opens a new Sales Invoice, types a posting date, clicks Save,
    hits a server ValidationError (with a msgprint and a console error), closes
    the dialog and raises the ticket 20s after the first event. `filler_clicks`
    adds that many alternating Save/Close clicks before the ticket is raised,
    for testing the line cap.
    """

    def at(seconds, event_type, data):
        return {
            "type": event_type,
            "timestamp": start_ms + seconds * 1000,
            "data": data,
        }

    def element(node_id, tag, attributes=None, children=None):
        return {
            "id": node_id,
            "type": 2,
            "tagName": tag,
            "attributes": attributes or {},
            "childNodes": children or [],
        }

    def text(node_id, content):
        return {"id": node_id, "type": 3, "textContent": content}

    def click(seconds, node_id):
        return at(seconds, 3, {"source": 2, "type": 2, "id": node_id, "x": 10, "y": 10})

    snapshot = {
        "id": 1,
        "type": 0,
        "childNodes": [
            element(
                2,
                "html",
                children=[
                    element(
                        3,
                        "body",
                        children=[
                            element(
                                4,
                                "div",
                                {
                                    "class": "frappe-control",
                                    "data-fieldname": "posting_date",
                                },
                                [
                                    element(
                                        5,
                                        "label",
                                        {"class": "control-label"},
                                        [text(6, "Posting Date")],
                                    ),
                                    element(
                                        7,
                                        "input",
                                        {
                                            "type": "text",
                                            "data-fieldname": "posting_date",
                                        },
                                    ),
                                ],
                            ),
                            element(
                                8,
                                "button",
                                {"class": "btn btn-primary primary-action"},
                                [element(9, "span", children=[text(10, "Save")])],
                            ),
                        ],
                    )
                ],
            )
        ],
    }
    events = [
        at(
            0,
            4,
            {
                "href": "https://erp.example.com/app/sales-invoice/new",
                "width": 1440,
                "height": 900,
            },
        ),
        at(0, 2, {"node": snapshot, "initialOffset": {"top": 0, "left": 0}}),
        at(
            1,
            5,
            {
                "tag": "frappe-route",
                "payload": {
                    "route": ["Form", "Sales Invoice", "new"],
                    "url": "/app/sales-invoice/new",
                },
            },
        ),
        at(5, 3, {"source": 5, "id": 7, "text": "••-••-••••", "isChecked": False}),
        at(6, 3, {"source": 5, "id": 7, "text": "••-••-••••", "isChecked": False}),
        at(
            8,
            3,
            {
                "source": 0,
                "adds": [
                    {
                        "parentId": 3,
                        "nextId": None,
                        "node": element(
                            20,
                            "button",
                            {"aria-label": "Close", "class": "btn-modal-close"},
                        ),
                    }
                ],
                "removes": [],
                "texts": [],
                "attributes": [],
            },
        ),
        click(12, 10),
        at(
            13,
            5,
            {
                "tag": "frappe-call-error",
                "payload": {
                    "method": "frappe.desk.form.save.savedocs",
                    "status": 417,
                    "exc_type": "ValidationError",
                    "message": REPLAY_ERROR_MESSAGE,
                },
            },
        ),
        at(
            13,
            5,
            {
                "tag": "frappe-msgprint",
                "payload": {
                    "title": "Message",
                    "message": f"<p>{REPLAY_ERROR_MESSAGE}</p>",
                },
            },
        ),
        at(
            14,
            6,
            {
                "plugin": "rrweb/console@1",
                "payload": {
                    "level": "error",
                    "payload": ['"Uncaught TypeError: frm.doc is undefined"'],
                    "trace": [],
                },
            },
        ),
        click(15, 20),
    ]
    events += [
        click(15 + (i + 1) * 0.01, 10 if i % 2 == 0 else 20)
        for i in range(filler_clicks)
    ]
    events.append(at(20, 5, {"tag": "raise-ticket", "payload": {}}))
    return events


def make_replay(events: list[dict] | None = None) -> dict:
    """A session-replay.json.gz payload (before gzip) wrapping `events`."""
    events = events if events is not None else make_replay_events()
    return {
        "version": 1,
        "minutes": 5,
        "privacy": "mask-numbers",
        "started_at": events[0]["timestamp"] if events else REPLAY_START_MS,
        "ended_at": events[-1]["timestamp"] if events else REPLAY_START_MS,
        "events": events,
    }


def make_diagnostics(**overrides) -> dict:
    """A session-diagnostics.json payload as the helpdesk_client recorder writes it."""
    return {
        "version": 1,
        "captured_at": REPLAY_START_MS + 20_000,
        "url": "https://erp.example.com/app/sales-invoice/new",
        "route": ["Form", "Sales Invoice", "new"],
        "title": "New Sales Invoice",
        "user_agent": "Mozilla/5.0",
        "browser": "Chrome 128",
        "os": "macOS 14",
        "viewport": {"w": 1440, "h": 900},
        "screen": {"w": 1920, "h": 1080},
        "timezone": "Asia/Dubai",
        "language": "en",
        "versions": {"frappe": "15.40.0", "erpnext": "15.35.1", "hrms": "15.20.0"},
        "site": "erp.example.com",
        "recent_errors": [
            {
                "time": REPLAY_START_MS + 13_000,
                "kind": "call",
                "message": REPLAY_ERROR_MESSAGE,
                "method": "frappe.desk.form.save.savedocs",
                "status": 417,
                "exc_type": "ValidationError",
            }
        ],
        **overrides,
    }


def make_session_files(
    ticket: str,
    replay: dict | None = None,
    diagnostics: dict | None = None,
    with_replay: bool = True,
) -> dict:
    """Attaches a gzipped session replay and a diagnostics JSON to an HD Ticket as
    private Files, the way the ticket puller stores them. `with_replay=False` mimics
    a client that skipped a too-large replay. Returns {"replay", "diagnostics"} File docs."""
    files = {}
    for key, file_name, content in (
        (
            "replay",
            "session-replay.json.gz",
            gzip.compress(json.dumps(replay or make_replay()).encode()),
        ),
        (
            "diagnostics",
            "session-diagnostics.json",
            json.dumps(diagnostics or make_diagnostics()).encode(),
        ),
    ):
        if key == "replay" and not with_replay:
            continue
        files[key] = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": file_name,
                "attached_to_doctype": "HD Ticket",
                "attached_to_name": str(ticket),
                "is_private": 1,
                "content": content,
            }
        ).insert(ignore_permissions=True)
    return files


def make_download_response(content: bytes):
    """A stand-in for the streamed `requests.get` response the ticket puller reads files from."""
    from unittest.mock import MagicMock

    response = MagicMock()
    response.raw.read.side_effect = lambda amount, decode_content=True: content[:amount]
    return response


def make_puller_mcp(site_url: str = "https://erp.example.com"):
    """An MCPClient stand-in carrying the connection details `_attach_recording` downloads with."""
    from unittest.mock import MagicMock

    mcp = MagicMock()
    mcp.site_url = site_url
    mcp.api_key = "key"
    mcp.api_secret = "secret"
    return mcp


INTAKE_INBOX = "intake-inbox@example.com"


def set_intake_settings(rules: list[dict] | None = None, **values):
    """Overwrite HD Intake Settings for a test: `rules` (dicts of HD Intake Rule fields,
    enabled unless they say otherwise) replace the rule list when given; other values
    (apply_triage, default_team, routes, public_email_domains...) are set as they are.
    Callers roll back afterwards."""
    doc = frappe.get_single("HD Intake Settings")
    if rules is not None:
        doc.set("rules", [{"enabled": 1, **rule} for rule in rules])
    doc.update(values)
    doc.save(ignore_permissions=True)
    frappe.clear_document_cache("HD Intake Settings", "HD Intake Settings")


def make_mail_ticket(subject: str, sender: str, **values):
    """Creates an HD Ticket the way an incoming email opens one: through the intake
    inbox (an incoming Email Account), so the intake rules and the mail filter apply."""
    inbox = make_email_account(
        INTAKE_INBOX, enable_outgoing=0, enable_incoming=1, append_to="HD Ticket"
    )
    return make_ticket(
        subject=subject, raised_by=sender, email_account=inbox.name, **values
    )


def make_intake_mail(subject: str, sender: str, body: str = "Alert details") -> bytes:
    """A raw incoming email, as the mailbox hands it to Frappe's InboundMail."""
    return (
        f"From: {sender}\r\nTo: {INTAKE_INBOX}\r\nSubject: {subject}\r\n"
        f"Message-ID: <{frappe.generate_hash(length=12)}@mail.example>\r\n"
        f"Content-Type: text/plain; charset=utf-8\r\n\r\n{body}\r\n"
    ).encode()


def get_intake_logs(sender: str) -> list[dict]:
    """HD Intake Log rows for `sender`, oldest first: action, rule and ticket."""
    return frappe.get_all(
        "HD Intake Log",
        filters={"sender": sender},
        fields=["action", "rule", "ticket"],
        order_by="creation asc",
    )


def get_ticket_comments(ticket) -> list[str]:
    """The contents of a ticket's HD Ticket Comments, oldest first."""
    return frappe.get_all(
        "HD Ticket Comment",
        filters={"reference_ticket": str(ticket)},
        pluck="content",
        order_by="creation asc",
    )


def make_domain_customer(name: str, domain: str = "", email_domains: str = ""):
    """Creates (or updates) an HD Customer with a Domain and Other Email Domains."""
    doc = (
        frappe.get_doc("HD Customer", name)
        if frappe.db.exists("HD Customer", name)
        else frappe.get_doc({"doctype": "HD Customer", "customer_name": name})
    )
    doc.domain = domain
    doc.email_domains = email_domains
    doc.save(ignore_permissions=True)
    return doc


def make_ticket_type(name: str):
    """Creates an HD Ticket Type if the site doesn't have it yet."""
    if not frappe.db.exists("HD Ticket Type", name):
        frappe.get_doc({"doctype": "HD Ticket Type", "name": name}).insert(
            ignore_permissions=True
        )
    return name


def set_ticket_status(ticket, status: str):
    """Saves `status` on the ticket through the document, so its save hooks run."""
    doc = frappe.get_doc("HD Ticket", str(ticket))
    doc.status = status
    doc.save(ignore_permissions=True)
    return doc


def get_feedback_mails(sendmail_mock) -> list:
    """The feedback-request mails among the calls a patched frappe.sendmail received."""
    return [
        c
        for c in sendmail_mock.call_args_list
        if c.kwargs.get("email_headers", {}).get("X-Auto-Generated")
        == "hd-email-feedback"
    ]


def log_activity_as(user: str, ticket, action: str):
    """Records a ticket activity line (e.g. "set priority to Low") as made by `user`."""
    from helpdesk.helpdesk.doctype.hd_ticket_activity.hd_ticket_activity import (
        log_ticket_activity,
    )

    activity = log_ticket_activity(str(ticket), action)
    activity.db_set("owner", user, update_modified=False)
    return activity


def set_content_settings(**values):
    """Overwrite HD Content Settings fields for a test (callers roll back afterwards)."""
    frappe.db.set_single_value("HD Content Settings", values)


def make_content_package(customer: str, items: list[tuple[str, str, int]], **kwargs):
    """Creates a monthly HD Content Package; `items` are (channel, format, posts per month)."""
    return frappe.get_doc(
        {
            "doctype": "HD Content Package",
            "customer": customer,
            "items": [
                {"channel": channel, "format": fmt, "posts_per_month": count}
                for channel, fmt, count in items
            ],
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def content_plan_values(customer: str, **overrides) -> dict:
    """What the Monthly plans page sends to save a plan: 6 Instagram posts and
    2 LinkedIn articles a month, weekdays at 18:30, planning automatically."""
    return {
        "customer": customer,
        "items": [
            {"channel": "Instagram", "format": "Post", "posts_per_month": 6},
            {"channel": "LinkedIn", "format": "Article", "posts_per_month": 2},
        ],
        "posting_days": "Monday to Friday",
        "publish_time": "18:30",
        "enabled": 1,
        **overrides,
    }


def make_content_occasion(
    name: str, date: str, region: str = "Everywhere", repeats_yearly: int = 0, **kwargs
):
    """Creates an HD Content Occasion on `date` (a one-off unless `repeats_yearly`)."""
    return frappe.get_doc(
        {
            "doctype": "HD Content Occasion",
            "occasion_name": name,
            "occasion_date": date,
            "region": region,
            "repeats_yearly": repeats_yearly,
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def make_portal_contact(customer: str, email: str):
    """Adds a user-less Contact with `email` to `customer`, so that email can sign in to the content portal."""
    contact = create_contact(email.split("@")[0], email, user=False)["contact"]
    add_contact_in_customer(frappe.get_doc("HD Customer", customer), contact)
    return contact


def make_article(
    title: str, content: str, status: str = "Published", category: str | None = None
):
    """Creates an HD Article with `title` and HTML `content` (Published unless `status` says otherwise), optionally in `category`."""
    return frappe.get_doc(
        {
            "doctype": "HD Article",
            "title": title,
            "content": content,
            "status": status,
            "category": category,
        }
    ).insert(ignore_permissions=True)


def make_article_category(category_name: str):
    """Creates an HD Article Category named `category_name`."""
    return frappe.get_doc(
        {"doctype": "HD Article Category", "category_name": category_name}
    ).insert(ignore_permissions=True)


GITHUB_TEST_SECRET = "test-github-webhook-secret"
GITHUB_TEST_REPO = "tbocloud/helpdesk"


def enable_github_sync(**values):
    """Turns on HD GitHub Settings with the test webhook secret, tbocloud/* allowed, plus any overrides."""
    doc = frappe.get_doc("HD GitHub Settings")
    doc.update(
        {
            "enabled": 1,
            "webhook_secret": GITHUB_TEST_SECRET,
            "allowed_repos": "tbocloud/*",
            "complete_on_merge": 1,
            "unlinked_pr_project": None,
            "github_token": None,
            **values,
        }
    )
    doc.save(ignore_permissions=True)
    return doc


def enable_merge_bot_trigger(**values):
    """Turns on the GitHub sync with the merge bot trigger and a GitHub token (plus any
    overrides), and forgets the last dispatch so the debounce starts fresh."""
    clear_merge_bot_debounce()
    return enable_github_sync(
        **{
            "trigger_merge_bot": 1,
            "github_token": "ghp_sync_token",
            "merge_bot_token": None,
            **values,
        }
    )


def clear_merge_bot_debounce():
    from helpdesk.merge_bot import DEBOUNCE_KEY

    frappe.cache.delete_value(DEBOUNCE_KEY)


def get_github_secret(fieldname: str) -> str | None:
    """The stored (decrypted) value of a Password field in HD GitHub Settings, or None."""
    return frappe.get_doc("HD GitHub Settings").get_password(
        fieldname, raise_exception=False
    )


def make_github_delivery(event: str = "pull_request", **values):
    """Records an HD GitHub Delivery (as receive_webhook does) without processing it."""
    return frappe.get_doc(
        {
            "doctype": "HD GitHub Delivery",
            "delivery_id": frappe.generate_hash(length=20),
            "event": event,
            "action": "opened",
            "repo": GITHUB_TEST_REPO,
            "status": "Processed",
            **values,
        }
    ).insert(ignore_permissions=True)


def make_github_payload(event: str, action: str = "", **overrides) -> dict:
    """A minimal GitHub webhook payload shaped like the real one for `event`.

    Overrides: repo, number, title, body, branch, draft, merged, closed, login,
    comments, labels (names), review_state, review_body, reviewer, conclusion, sha, workflow,
    pull_requests (workflow_run / check_suite: PR numbers the run belongs to).
    """
    repo = overrides.get("repo", GITHUB_TEST_REPO)
    number = overrides.get("number", 7)
    login = overrides.get("login", "dev-octocat")
    sha = overrides.get("sha", "a1b2c3d")
    branch = overrides.get("branch", "feature/invoice-print")
    merged = overrides.get("merged", False)
    closed = overrides.get("closed", merged)
    payload = {
        "action": action,
        "repository": {"full_name": repo, "name": repo.split("/")[-1]},
        "sender": {"login": login},
    }
    if event in ("workflow_run", "check_suite"):
        payload[event] = {
            "name": overrides.get("workflow", "Server Tests"),
            "head_branch": branch,
            "head_sha": sha,
            "status": "completed",
            "conclusion": overrides.get("conclusion", "success"),
            "pull_requests": [
                {"number": n, "head": {"ref": branch, "sha": sha}}
                for n in overrides.get("pull_requests", [number])
            ],
        }
        return payload

    payload["number"] = number
    payload["pull_request"] = {
        "number": number,
        "title": overrides.get("title", "Invoice print format"),
        "body": overrides.get("body", ""),
        "html_url": f"https://github.com/{repo}/pull/{number}",
        "state": "closed" if closed else "open",
        "draft": overrides.get("draft", False),
        "merged": merged,
        "merged_at": "2026-09-30T10:00:00Z" if merged else None,
        "closed_at": "2026-09-30T10:00:00Z" if closed else None,
        "merged_by": {"login": "lead-octocat"} if merged else None,
        "comments": overrides.get("comments", 0),
        "labels": [{"name": label} for label in overrides.get("labels", ())],
        "user": {"login": login},
        "head": {"ref": branch, "sha": sha},
        "base": {"ref": "main"},
    }
    if event == "pull_request_review":
        payload["review"] = {
            "state": overrides.get("review_state", "approved"),
            "body": overrides.get("review_body", ""),
            "user": {"login": overrides.get("reviewer", "lead-octocat")},
        }
    return payload


def github_signature(body: bytes, secret: str = GITHUB_TEST_SECRET) -> str:
    """The X-Hub-Signature-256 header GitHub would send for `body`."""
    import hashlib
    import hmac

    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def send_github_webhook(
    event: str,
    payload: dict | None = None,
    delivery: str | None = None,
    signature: str | None = "sign",
    body: bytes | None = None,
):
    """Calls helpdesk.api.github.webhook with a fake request carrying GitHub's headers.

    `signature="sign"` signs the body with the test secret; None leaves the header out.
    """
    from werkzeug.test import EnvironBuilder
    from werkzeug.wrappers import Request

    from helpdesk.api.github import webhook

    body = body if body is not None else json.dumps(payload or {}).encode()
    headers = {
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": delivery or frappe.generate_hash(length=20),
    }
    if signature == "sign":
        headers["X-Hub-Signature-256"] = github_signature(body)
    elif signature:
        headers["X-Hub-Signature-256"] = signature
    builder = EnvironBuilder(
        path="/api/method/helpdesk.api.github.webhook",
        method="POST",
        base_url="http://localhost",
        headers=headers,
        data=body,
        content_type="application/json",
    )
    previous = getattr(frappe.local, "request", None)
    frappe.local.request = Request(builder.get_environ())
    try:
        return webhook()
    finally:
        frappe.local.request = previous


def get_task_comments(task: str, like: str = "%") -> list[str]:
    """Contents of the Info comments on `task` matching the SQL LIKE pattern `like`."""
    return frappe.get_all(
        "Comment",
        filters={
            "reference_doctype": "Task",
            "reference_name": task,
            "comment_type": "Info",
            "content": ("like", like),
        },
        pluck="content",
    )


def enable_chatwoot_bridge(**values):
    """Turns on HD Chatwoot Settings (the chats' settings; the name is from Chatwoot's time) with
    the AI answering first, plus any overrides."""
    doc = frappe.get_doc("HD Chatwoot Settings")
    doc.update(
        {
            "enabled": 1,
            "ai_first_reply": 1,
            "max_ai_replies": 6,
            "default_customer": None,
            **values,
        }
    )
    doc.save(ignore_permissions=True)
    return doc


def make_chatwoot_payload(event: str, **overrides) -> dict:
    """A delivery in the shape (helpdesk/channels/shape.py: Chatwoot's webhook payload, which every
    part of Messages reads) for `event`.

    Overrides: conversation_id, message_id, content, message_type, private,
    sender_type, attachments, status, name, email, phone, contact_id,
    channel, inbox_id, hmac_verified, updated_at.
    """
    import time

    contact = {
        "id": overrides.get("contact_id", 77),
        "name": overrides.get("name", "Anita Rao"),
        "email": overrides.get("email", ""),
        "phone_number": overrides.get("phone", ""),
        "type": "contact",
    }
    conversation = {
        "id": overrides.get("conversation_id", 4242),
        "inbox_id": overrides.get("inbox_id", 3),
        "status": overrides.get("status", "pending"),
        "channel": overrides.get("channel", "Channel::WebWidget"),
        "meta": {
            "sender": contact,
            "assignee": None,
            "hmac_verified": overrides.get("hmac_verified", False),
        },
        "updated_at": overrides.get("updated_at", time.time()),
        "timestamp": int(time.time()),
    }
    if event.startswith("message_"):
        sender_type = overrides.get("sender_type", "contact")
        sender = (
            contact
            if sender_type == "contact"
            else {"id": 5, "name": "TBO AI", "type": sender_type}
        )
        return {
            "event": event,
            "id": overrides.get("message_id", 1001),
            "content": overrides.get("content", "Hello, I need help."),
            "message_type": overrides.get("message_type", "incoming"),
            "content_type": "text",
            "private": overrides.get("private", False),
            "attachments": overrides.get("attachments", []),
            # the channel always says when (epoch seconds); a test that needs it missing pops it
            "created_at": overrides.get("created_at", int(time.time())),
            "inbox": {"id": conversation["inbox_id"], "name": "Website"},
            "sender": sender,
            "conversation": conversation,
        }
    return {"event": event, "changed_attributes": [], **conversation}


# --- the test channel (phase 36.6b) ---
# Chatwoot is switched off. A test chat comes in through a test-only channel whose deliveries are
# already in the shape (`make_chatwoot_payload`), and goes through the pipeline every channel uses:
# chatwoot_bridge.receive → HD Chatwoot Event → process_event → ChatwootEvent. Its chats are direct
# rows (the connection of their channel) without an HD Messaging Account, and what TBO Support sends
# on them is recorded by a ChatRecorder (`use_test_channel`).

# a test chat's connection, by its channel
TEST_CHANNEL_CONNECTIONS = {
    "Channel::WebWidget": "Website",
    "Channel::Whatsapp": "WhatsApp",
    "Channel::FacebookPage": "Messenger",
    "Channel::Instagram": "Instagram",
}
# HD Chatwoot Event's source for a test delivery: any of its options; the delivery itself says it
# is the test channel's
TEST_CHANNEL_SOURCE = "website"
SHAPED = "test-channel"


class ChatRecorder:
    """What TBO Support sends on the test channel's chats, in order: each call is {"kind": text,
    files, template, note or status, "conversation", "text", "as_ai", "files", "template",
    "status"}. `fail = True`: the channel takes nothing, and each send answers None with `error`
    as the sender's last_error."""

    def __init__(self):
        self.calls = []
        self.fail = False
        self.error = "The test channel refused it."

    def posted(self, private: bool | None = None) -> list[str]:
        """The texts sent, in order: messages to the customer (False), notes (True), or both."""
        return [
            c["text"]
            for c in self.calls
            if c["kind"] != "status"
            and (private is None or (c["kind"] == "note") == private)
        ]

    def messages(self) -> list[dict]:
        """Every message sent or noted, in order (no status changes)."""
        return [c for c in self.calls if c["kind"] != "status"]

    def statuses(self) -> list[str]:
        """The statuses the bridge set its chats to, in order."""
        return [c["status"] for c in self.calls if c["kind"] == "status"]

    def sent(self, kind: str | None = None) -> list[dict]:
        return [c for c in self.calls if kind is None or c["kind"] == kind]


class RecordingSender(DirectSender):
    """The test channel's sender: each call recorded on the test's ChatRecorder, each message
    answered as a direct channel answers (our number, the channel's id)."""

    recorder: ChatRecorder = ChatRecorder()

    def __init__(self, connection: str = ""):
        super().__init__(None)
        self.connection = connection

    def record(self, chat, kind: str, **values):
        RecordingSender.recorder.calls.append(
            {"kind": kind, "conversation": chat.row.get("name"), **values}
        )

    def deliver(self, chat, text, files=None, template=None):
        recorder = RecordingSender.recorder
        if recorder.fail:
            self.last_error = recorder.error
            return None
        return {"channel_message_id": f"test.{frappe.generate_hash(length=16)}"}

    def send_text(self, chat, text: str, as_ai: bool = False):
        self.record(chat, "text", text=text, as_ai=as_ai)
        return super().send_text(chat, text, as_ai=as_ai)

    def send_files(self, chat, text: str, files):
        self.record(chat, "files", text=text, files=[f[0] for f in files])
        return super().send_files(chat, text, files)

    def send_template(self, chat, content: str, template: dict):
        self.record(chat, "template", text=content, template=template)
        return super().send_template(chat, content, template)

    def note(self, chat, text: str, files=None):
        self.record(chat, "note", text=text, files=[f[0] for f in files or []])
        return super().note(chat, text, files)

    def set_status(self, chat, status: str, as_ai: bool = False):
        self.record(chat, "status", status=status, as_ai=as_ai)
        return super().set_status(chat, status, as_ai=as_ai)


def is_test_chat(row) -> bool:
    return bool(row) and (
        row.get("connection") in TEST_CHANNEL_CONNECTIONS.values()
        and not row.get("messaging_account")
    )


class ShapeAdapter:
    """The test channel's webhook: one delivery in the shape is one event. Its chat's row is made
    first, as a direct channel's adapter makes it (`direct.open_conversation`). A logged delivery
    that isn't the test channel's goes to the real adapter of its source (`fallback`)."""

    source = TEST_CHANNEL_SOURCE

    def __init__(self, fallback=None):
        self.fallback = fallback

    def verify(self, raw, headers, token=None):
        pass

    def deliveries(self, raw: bytes) -> list[dict]:
        payload = json.loads(raw)
        event = str(payload.get("event") or "")
        return [
            frappe._dict(
                event=event,
                key=shape_event_key(event, payload),
                conversation_id=shape_conversation_number(event, payload),
                payload={SHAPED: payload},
            )
        ]

    def to_shape(self, event: str, payload: dict) -> list:
        if SHAPED not in payload:
            return self.fallback().to_shape(event, payload)
        shaped = payload[SHAPED]
        make_shaped_chat(event, shaped)
        return [(event, shaped)]


def shape_conversation_number(event: str, payload: dict) -> int:
    details = payload.get("conversation") if event.startswith("message_") else payload
    return int((details or {}).get("id") or 0)


def shape_event_key(event: str, payload: dict) -> str:
    """The same delivery twice has the same key, as a channel's retry has."""
    if event == "message_created":
        return f"test:message:{payload.get('id')}"
    if event == "message_updated":
        return f"test:message_status:{payload.get('id')}:{payload.get('status')}"
    stamp = payload.get("updated_at") or payload.get("timestamp")
    return f"test:{event}:{shape_conversation_number(event, payload)}:{stamp}"


def make_shaped_chat(event: str, payload: dict):
    """The chat's row, when it has none yet: a direct row of its channel's connection."""
    from helpdesk.chatwoot_bridge import STATUSES

    number = shape_conversation_number(event, payload)
    if not number or frappe.db.exists(
        "HD Chat Conversation", {"conversation_id": number}
    ):
        return
    details = payload.get("conversation") if event.startswith("message_") else payload
    details = details or {}
    channel = details.get("channel") or "Channel::WebWidget"
    frappe.get_doc(
        {
            "doctype": "HD Chat Conversation",
            "conversation_id": number,
            "connection": TEST_CHANNEL_CONNECTIONS.get(channel, "Website"),
            "channel": channel,
            "inbox_id": int(details.get("inbox_id") or 0) or None,
            "status": STATUSES.get(str(details.get("status") or ""), "Pending"),
        }
    ).insert(ignore_permissions=True)


def use_test_channel(test_case) -> ChatRecorder:
    """The test channel for this test: its deliveries are read by ShapeAdapter, and its
    chats send through RecordingSender. Returns the test's ChatRecorder."""
    from helpdesk import channels

    real_adapter, real_sender = channels.adapter_for, channels.sender_for

    def adapter_for(source):
        return ShapeAdapter(fallback=lambda: real_adapter(source))

    def sender_for(chat):
        if is_test_chat(chat.row):
            return RecordingSender(chat.row.get("connection"))
        return real_sender(chat)

    for name, value in (("adapter_for", adapter_for), ("sender_for", sender_for)):
        patcher = patch.object(channels, name, value)
        patcher.start()
        test_case.addCleanup(patcher.stop)
    RecordingSender.recorder = ChatRecorder()
    return RecordingSender.recorder


def send_chat_event(payload: dict) -> dict:
    """One delivery of the test channel (`use_test_channel`), in the shape."""
    from helpdesk import chatwoot_bridge

    return chatwoot_bridge.receive(ShapeAdapter(), json.dumps(payload).encode(), {})


def make_chat_conversation(conversation_id: int, **values):
    """Creates an HD Chat Conversation row for `conversation_id` (Open, website chat, on the test
    channel) with any overrides."""
    channel = values.get("channel", "Channel::WebWidget")
    return frappe.get_doc(
        {
            "doctype": "HD Chat Conversation",
            "conversation_id": conversation_id,
            "status": "Open",
            "channel": channel,
            "connection": TEST_CHANNEL_CONNECTIONS.get(channel, "Website"),
            "contact_name": "Anita Rao",
            **values,
        }
    ).insert(ignore_permissions=True)


def get_chat_conversation(conversation_id: int):
    """The HD Chat Conversation row of `conversation_id`, or None."""
    name = frappe.db.get_value(
        "HD Chat Conversation", {"conversation_id": conversation_id}
    )
    return frappe.get_doc("HD Chat Conversation", name) if name else None


# --- a directly connected channel, for tests (phase 36.2, docs/meta-direct-design.md) ---
# It stands in for WhatsApp, the first channel to move (36.3): registered under its source and
# connection with patch.dict(channels.ADAPTERS / channels.SENDERS) by `connect_fake_channel`.

FAKE_CHANNEL_SOURCE = "whatsapp"
FAKE_CHANNEL_CONNECTION = "WhatsApp"


class FakeChannelSender(DirectSender):
    """A direct channel's sender: records what would go to the channel (`outbox`, shared by every
    instance; `connect_fake_channel` empties it) and answers with the channel's own id."""

    outbox: list = []

    def deliver(self, chat, text, files=None, template=None):
        channel_id = f"fake.{frappe.generate_hash(length=16)}"
        FakeChannelSender.outbox.append(
            {
                "conversation": chat.row.name,
                "text": text,
                "files": [name for name, *_rest in files or []],
                "template": (template or {}).get("name"),
                "channel_message_id": channel_id,
            }
        )
        return {"channel_message_id": channel_id}


class FakeChannelAdapter:
    """A direct channel's webhook: {"account": HD Messaging Account, "customer": {id, name,
    phone}, "messages": [{id, text, timestamp}], "statuses": [{id, status, error}]}, one event
    each."""

    source = FAKE_CHANNEL_SOURCE

    def verify(self, raw, headers, token=None):
        pass

    def deliveries(self, raw: bytes) -> list[dict]:
        body = json.loads(raw)
        found = [
            frappe._dict(
                event="message_created",
                key=f"fake:{message['id']}",
                payload={
                    "account": body["account"],
                    "customer": body["customer"],
                    "message": message,
                },
            )
            for message in body.get("messages") or []
        ]
        found += [
            frappe._dict(
                event="message_updated",
                key=f"fake-status:{status['id']}:{status['status']}",
                payload={"status": status},
            )
            for status in body.get("statuses") or []
        ]
        return found

    def to_shape(self, event: str, payload: dict) -> list:
        from helpdesk.channels import direct

        if event == "message_updated":
            status = payload["status"]
            return direct.receipt(status["id"], status["status"], status.get("error"))
        account = frappe.get_doc("HD Messaging Account", payload["account"])
        message = payload["message"]
        return direct.customer_message(
            account,
            payload["customer"],
            {
                "channel_message_id": message["id"],
                "content": message.get("text") or "",
                "created_at": message.get("timestamp"),
            },
        )


def connect_fake_channel(test_case, name: str, **values):
    """An HD Messaging Account for the fake channel, in Messages with the AI answering, and the
    fake adapter and sender registered for the test."""
    from helpdesk import channels

    for registry, key, path in (
        (
            channels.ADAPTERS,
            FAKE_CHANNEL_SOURCE,
            "helpdesk.test_utils.FakeChannelAdapter",
        ),
        (
            channels.SENDERS,
            FAKE_CHANNEL_CONNECTION,
            "helpdesk.test_utils.FakeChannelSender",
        ),
    ):
        patcher = patch.dict(registry, {key: path})
        patcher.start()
        test_case.addCleanup(patcher.stop)
    FakeChannelSender.outbox = []
    account = frappe.get_doc(
        {
            "doctype": "HD Messaging Account",
            "account_name": name,
            "connection": FAKE_CHANNEL_CONNECTION,
            # a WhatsApp account is switched on only with Meta's ids and its secrets (36.3)
            "channel_account": values.pop(
                "channel_account", str(int(frappe.generate_hash(length=10), 16))
            ),
            "waba_id": "100200300",
            "access_token": "fake-whatsapp-token",
            "app_secret": "fake-app-secret",
            "verify_token": "fake-verify-token",
            "enabled": 1,
            **values,
        }
    ).insert(ignore_permissions=True)
    settings = frappe.get_single("HD Chatwoot Settings")
    for row in settings.inboxes:
        if row.messaging_account == account.name:
            row.in_messages, row.ai_replies = 1, 1
    settings.save(ignore_permissions=True)
    return account


def send_fake_channel(account: str, customer: dict, messages=(), statuses=()) -> dict:
    """One delivery of the fake channel's webhook, through the bridge as any connection's."""
    from helpdesk import chatwoot_bridge

    body = {
        "account": account,
        "customer": customer,
        "messages": list(messages),
        "statuses": list(statuses),
    }
    return chatwoot_bridge.receive(FakeChannelAdapter(), json.dumps(body).encode(), {})


# --- WhatsApp straight from Meta (phase 36.3, docs/messages.md) ---
# Deliveries shaped like Meta's documented examples (WhatsApp Cloud API, "Webhooks: messages"),
# with made-up numbers and ids; a fake Graph API and a fake media download.

WA_TEST_SECRET = "test-whatsapp-app-secret"
WA_TEST_VERIFY = "test-whatsapp-verify-token"
WA_TEST_TOKEN = "test-whatsapp-permanent-token"
WA_GRAPH_REQUEST = "helpdesk.integrations.meta.graph.requests.request"
WA_GRAPH_SLEEP = "helpdesk.integrations.meta.graph.time.sleep"
WA_DOWNLOAD = "helpdesk.chat_messages.requests.get"
WA_MEDIA_URL = (
    "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1&ext=2&hash=x"
)


def connect_whatsapp(name: str, ai_replies: int = 1, **values):
    """A WhatsApp HD Messaging Account, switched on with test secrets, its Channels row in
    Messages (and with the AI answering unless `ai_replies=0`)."""
    account = frappe.get_doc(
        {
            "doctype": "HD Messaging Account",
            "account_name": name,
            "connection": "WhatsApp",
            "channel_account": values.pop(
                "channel_account", str(int(frappe.generate_hash(length=10), 16))
            ),
            "waba_id": "102290129340398",
            "display_number": "+1 555 000 1111",
            "access_token": WA_TEST_TOKEN,
            "app_secret": WA_TEST_SECRET,
            "verify_token": WA_TEST_VERIFY,
            "enabled": 1,
            **values,
        }
    ).insert(ignore_permissions=True)
    settings = frappe.get_single("HD Chatwoot Settings")
    for row in settings.inboxes:
        if row.messaging_account == account.name:
            row.in_messages, row.ai_replies = 1, ai_replies
    settings.save(ignore_permissions=True)
    return account


def wa_message(
    wa_id: str, kind: str = "text", wamid: str | None = None, **fields
) -> dict:
    """One of Meta's `messages[]`: from `wa_id`, of type `kind`; `fields` add its body
    (text={"body": ...}, image={...}, context=..., referral=...) or a `timestamp`."""
    message = {
        "from": wa_id,
        "id": wamid or f"wamid.TEST{frappe.generate_hash(length=24).upper()}",
        "timestamp": str(
            int(fields.pop("timestamp", None) or datetime.now().timestamp())
        ),
        "type": kind,
    }
    message.update(fields)
    return message


def wa_status(wamid: str, status: str, wa_id: str = "16505551234", **fields) -> dict:
    """One of Meta's `statuses[]`."""
    return {
        "id": wamid,
        "status": status,
        "timestamp": str(int(datetime.now().timestamp())),
        "recipient_id": wa_id,
        **fields,
    }


def wa_delivery(
    phone_number_id: str,
    messages=(),
    statuses=(),
    name: str = "Anita Rao",
    wa_id: str | None = None,
    field: str = "messages",
    contacts: list[dict] | None = None,
) -> dict:
    """A webhook delivery of the WhatsApp Business Account: the number's messages (with the
    sender's profile name, or the given `contacts`) and statuses."""
    value = {
        "messaging_product": "whatsapp",
        "metadata": {
            "display_phone_number": "15550001111",
            "phone_number_id": phone_number_id,
        },
    }
    messages, statuses = list(messages), list(statuses)
    if messages:
        value["contacts"] = contacts or [
            {"profile": {"name": name}, "wa_id": wa_id or messages[0]["from"]}
        ]
        value["messages"] = messages
    if statuses:
        value["statuses"] = statuses
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {"id": "102290129340398", "changes": [{"value": value, "field": field}]}
        ],
    }


def wa_signature(body: bytes, secret: str = WA_TEST_SECRET) -> str:
    """The X-Hub-Signature-256 header Meta sends: HMAC-SHA256 of the raw body with the app
    secret."""
    import hashlib
    import hmac

    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def call_whatsapp_webhook(
    payload: dict | None = None,
    signature: str | None = "sign",
    secret: str = WA_TEST_SECRET,
    body: bytes | None = None,
    method: str = "POST",
    args: dict | None = None,
):
    """Calls helpdesk.api.meta_messages.whatsapp with a fake request as Meta makes it.
    `signature="sign"` signs the body with `secret`; None leaves the header out."""
    from werkzeug.test import EnvironBuilder
    from werkzeug.wrappers import Request

    from helpdesk.api.meta_messages import whatsapp

    body = body if body is not None else json.dumps(payload or {}).encode()
    headers = {}
    if signature == "sign":
        headers["X-Hub-Signature-256"] = wa_signature(body, secret)
    elif signature:
        headers["X-Hub-Signature-256"] = signature
    builder = EnvironBuilder(
        path="/api/method/helpdesk.api.meta_messages.whatsapp",
        method=method,
        base_url="http://localhost",
        headers=headers,
        data=body if method == "POST" else None,
        content_type="application/json" if method == "POST" else None,
        query_string=args,
    )
    previous = getattr(frappe.local, "request", None)
    frappe.local.request = Request(builder.get_environ())
    try:
        return whatsapp()
    finally:
        frappe.local.request = previous


class FakeWhatsAppGraph:
    """Stands in for `requests.request` in the Graph client (WhatsApp's calls, `GraphClient.call`).

    `routes` maps "METHOD path-suffix" (for example "POST /messages" or "GET 1234") to a dict, a
    list of answers (one per call, the last repeats), an exception to raise, or a dict with
    `_status` and `error` for Meta's refusal. Every call is kept in `calls`: method, path,
    params, json, data, the files' names and whether the token went in the header. Without a
    route: a message gets a new wamid, an upload a new media id, a media id its address."""

    def __init__(self, routes: dict | None = None):
        self.routes = routes or {}
        self.calls: list[dict] = []
        self.count = 0

    def __call__(
        self,
        method,
        url,
        params=None,
        json=None,
        data=None,
        files=None,
        headers=None,
        timeout=None,
    ):
        path = url.split("graph.facebook.com/", 1)[-1].split("/", 1)[-1]
        self.calls.append(
            {
                "method": method,
                "path": path,
                "params": {
                    k: v for k, v in (params or {}).items() if k != "appsecret_proof"
                },
                "json": json,
                "data": data,
                "files": {k: v[0] for k, v in (files or {}).items()},
                "bearer": (headers or {}).get("Authorization")
                == f"Bearer {WA_TEST_TOKEN}",
            }
        )
        self.count += 1
        route = next(
            (
                v
                for k, v in self.routes.items()
                if k.split(" ", 1)[0] == method and path.endswith(k.split(" ", 1)[1])
            ),
            None,
        )
        if isinstance(route, list):
            route = route.pop(0) if len(route) > 1 else route[0]
        if isinstance(route, Exception):
            raise route
        if route is None:
            route = self.default(method, path)
        return FakeGraphResponse(
            {k: v for k, v in route.items() if k != "_status"},
            route.get("_status", 200),
        )

    def default(self, method: str, path: str) -> dict:
        if method == "POST" and path.endswith("/messages"):
            return {
                "messaging_product": "whatsapp",
                "contacts": [{"input": "16505551234", "wa_id": "16505551234"}],
                "messages": [{"id": f"wamid.OUT{self.count}"}],
            }
        if method == "POST" and path.endswith("/media"):
            return {"id": f"media-{self.count}"}
        return {
            "url": WA_MEDIA_URL,
            "mime_type": "image/jpeg",
            "sha256": "abc",
            "file_size": "11",
            "id": path,
            "messaging_product": "whatsapp",
        }

    def sent(self) -> list[dict]:
        """The messages sent (their JSON bodies), in order."""
        return [
            c["json"]
            for c in self.calls
            if c["method"] == "POST" and c["path"].endswith("/messages")
        ]


def meta_refusal(code: int, message: str = "", status: int = 400) -> dict:
    """Meta's answer when it refuses a call."""
    return {
        "_status": status,
        "error": {
            "message": message or f"(#{code}) refused",
            "type": "OAuthException",
            "code": code,
            "fbtrace_id": "TEST",
        },
    }


class FakeMediaDownload:
    """Stands in for requests.get(stream=True) in chat_messages.download: records each address
    and its headers. `final_url`: the first address answers with a redirect to it, as a server
    would; chat_messages.download follows redirects itself, after checking where they go."""

    def __init__(self, data: bytes = b"\xff\xd8 a jpeg", final_url: str | None = None):
        self.data = data
        self.final_url = final_url
        # other content for some addresses
        self.by_url: dict[str, bytes] = {}
        self.calls = []

    def __call__(
        self, url, stream=True, timeout=None, headers=None, allow_redirects=True
    ):
        from unittest.mock import MagicMock

        self.calls.append({"url": url, "headers": headers or {}})
        response = MagicMock()
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        response.url = url
        if self.final_url and url != self.final_url:
            response.is_redirect = True
            response.headers = {"Location": self.final_url}
            return response
        data = self.by_url.get(url, self.data)
        response.is_redirect = False
        response.headers = {"Content-Length": str(len(data))}
        response.iter_content.return_value = [data]
        response.raise_for_status.return_value = None
        return response


def make_phone_contact(first_name: str, phone: str):
    """Creates a Contact whose only detail is the mobile number `phone`, stored as typed."""
    contact = frappe.get_doc({"doctype": "Contact", "first_name": first_name})
    contact.append("phone_nos", {"phone": phone, "is_primary_mobile_no": 1})
    return contact.insert(ignore_permissions=True)


def ai_chat_answer(reply: str, action: str = "answer", **fields) -> dict:
    """What call_haiku returns to the customer chat's engine (Copilot Phase 5) for a TBO Chat reply:
    `reply` as its next message; `action` "answer" (a reply that is no knowledge base answer: a
    question), "ticket" (a summary whose fields are ticket_subject and ticket_summary) or "human"."""
    step = {"answer": "question", "ticket": "summary", "human": "handover"}.get(
        action, action
    )
    gathered = {
        "title": fields.get("ticket_subject"),
        "actual": fields.get("ticket_summary"),
    }
    return {
        "response": {
            "fields": {k: v for k, v in gathered.items() if v},
            "next": step,
            "text": reply,
            "sources": fields.get("sources", []),
            "language": "en",
        },
        "usage": {},
        "cost": 0,
    }


def ai_description_answer(description: str) -> dict:
    """What call_haiku returns for a task description draft."""
    return {"response": {"description": description}, "usage": {}, "cost": 0}


# test-only keys: never real ones
OPENAI_TEST_KEY = "sk-proj-not-a-real-key"
ANTHROPIC_TEST_KEY = "sk-not-a-real-kimi-key"


def make_ai_provider(slot: str = "OpenAI", **values):
    """An ai_engine.AIProvider for one settings section (OpenAI or
    Anthropic-compatible) with test keys, without touching HDS Hub Settings."""
    from helpdesk.ai_engine import AIProvider

    defaults = {
        "OpenAI": {
            "kind": "OpenAI",
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-test-model",
            "api_key": OPENAI_TEST_KEY,
        },
        "Anthropic-compatible": {
            "kind": "Anthropic Compatible",
            "base_url": "https://api.moonshot.ai/anthropic",
            "model": "kimi-k2.6",
            "api_key": ANTHROPIC_TEST_KEY,
        },
    }[slot]
    return AIProvider(slot=slot, **{**defaults, **values})


def set_ai_providers(**values):
    """Sets the AI part of HDS Hub Settings: OpenAI primary with failover, both
    sections set up with test keys, plus any overrides (None clears a field).
    Forgets every pause and failure so each test starts clean."""
    from helpdesk.ai_engine import reset_provider_state

    doc = frappe.get_doc("HDS Hub Settings")
    doc.update(
        {
            "primary_ai_provider": "OpenAI",
            "ai_failover": 1,
            "openai_base_url": "https://api.openai.com/v1",
            "openai_model": "gpt-test-model",
            "openai_api_key": OPENAI_TEST_KEY,
            "ai_provider": "Anthropic Compatible",
            "ai_base_url": "https://api.moonshot.ai/anthropic",
            "default_triage_model": "kimi-k2.6",
            "anthropic_api_key": ANTHROPIC_TEST_KEY,
            **values,
        }
    )
    doc.save(ignore_permissions=True)
    reset_provider_state()
    clear_ai_alerts()
    return doc


def clear_ai_alerts():
    """Forgets which providers were alerted about and the outage mark."""
    from helpdesk.ai_engine import ALERT_KEY, OUTAGE_KEY, SLOTS

    frappe.cache.delete_value([OUTAGE_KEY, *(ALERT_KEY.format(slot) for slot in SLOTS)])


def openai_http_response(status: int = 200, body: dict | None = None, text=""):
    """A requests.Response stand-in for the OpenAI API: `body` as its JSON, or
    an answer with `text` and token counts when no body is given."""
    from unittest.mock import MagicMock

    if body is None:
        body = {
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 78, "completion_tokens": 40},
        }
    return MagicMock(
        ok=status < 400,
        status_code=status,
        reason="Error" if status >= 400 else "OK",
        json=MagicMock(return_value=body),
    )


def anthropic_status_error(status: int, body: dict | None = None):
    """The Anthropic SDK's APIStatusError for an HTTP `status` with an error
    `body`, built without an HTTP response (the SDK's HTTP client varies by version)."""
    import anthropic

    error = anthropic.APIStatusError.__new__(anthropic.APIStatusError)
    Exception.__init__(error, f"Error code: {status}")
    error.status_code = status
    error.body = body
    error.message = f"Error code: {status}"
    return error


def patch_anthropic_sdk(test_case, *answers):
    """Patches the Anthropic SDK client in helpdesk.ai_engine for `test_case`;
    each Messages call returns (or raises) the next of `answers`. Returns the
    patched client class."""
    from helpdesk import ai_engine

    sdk = patch.object(ai_engine.anthropic, "Anthropic")
    client_cls = sdk.start()
    test_case.addCleanup(sdk.stop)
    client_cls.return_value.messages.create.side_effect = list(answers)
    return client_cls


def anthropic_answer(text: str, stop_reason: str = "end_turn"):
    """A Messages API response with one text block and token counts."""
    from unittest.mock import MagicMock

    response = MagicMock(stop_reason=stop_reason)
    response.content = [MagicMock(type="text", text=text)]
    response.usage = MagicMock(
        input_tokens=10,
        output_tokens=5,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
    )
    return response


def make_email_account(email_id: str, **kwargs):
    """Creates an Email Account for `email_id` on a fake server: send-only unless kwargs enable incoming."""
    name = kwargs.pop("email_account_name", email_id)
    if frappe.db.exists("Email Account", name):
        return frappe.get_doc("Email Account", name)
    return frappe.get_doc(
        {
            "doctype": "Email Account",
            "email_account_name": name,
            "email_id": email_id,
            "enable_outgoing": 1,
            "smtp_server": "smtp.example.com",
            "password": "password",
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def make_email_template(name: str, subject: str, response: str):
    """Creates an Email Template the Leads page's Send mail can start from."""
    if frappe.db.exists("Email Template", name):
        frappe.delete_doc("Email Template", name, ignore_permissions=True, force=True)
    return frappe.get_doc(
        {
            "doctype": "Email Template",
            "name": name,
            "subject": subject,
            "response": response,
        }
    ).insert(ignore_permissions=True)


def lead_mail_recipient(lead: str, email: str = "", **values) -> dict:
    """One row of the Leads page's Send mail recipients, as the dialog posts it."""
    return {"lead": lead, "email": email, "lead_name": "", "company_name": "", **values}


def give_email_account(user: str, account: str):
    """Lets `user` send from the Email Account `account` (a row in their User Emails)."""
    doc = frappe.get_doc("User", user)
    if not any(row.email_account == account for row in doc.user_emails):
        doc.append("user_emails", {"email_account": account})
        doc.save(ignore_permissions=True)
    return doc


def make_pull_request(task: str, number: int, state: str = "Open", **kwargs):
    """Creates an HD Pull Request linking a GitHub PR (no real GitHub call) to `task`."""
    return frappe.get_doc(
        {
            "doctype": "HD Pull Request",
            "repo": "tbocloud/helpdesk",
            "number": number,
            "title": f"PR {number}",
            "url": f"https://github.com/tbocloud/helpdesk/pull/{number}",
            "task": task,
            "link_kind": "Refs",
            "state": state,
            "last_event_at": frappe.utils.now_datetime(),
            **kwargs,
        }
    ).insert(ignore_permissions=True)


def make_timesheet(
    project: str | None,
    hours: float,
    from_time,
    task: str | None = None,
    billable: int = 1,
    notes: str | None = None,
):
    """Creates a draft Timesheet with one time log of `hours` on `project` (and `task`).

    `billable=0` logs internal time that doesn't use up a customer's support hours;
    `notes` is the log's work note.
    """
    return frappe.get_doc(
        {
            "doctype": "Timesheet",
            "time_logs": [
                {
                    "project": project,
                    "task": task,
                    "hours": hours,
                    "from_time": from_time,
                    "custom_billable": billable,
                    "description": notes,
                }
            ],
        }
    ).insert(ignore_permissions=True)


def make_amc_agreement_template(name: str, body: str, is_default: int = 0):
    """Creates an HD AMC Agreement Template: an AMC agreement's wording, with
    placeholders such as {{ customer_name }}."""
    return frappe.get_doc(
        {
            "doctype": "HD AMC Agreement Template",
            "template_name": name,
            "body": body,
            "is_default": is_default,
        }
    ).insert(ignore_permissions=True)


def make_support_contract(customer: str, start_date, end_date, **kwargs):
    """Creates an Active HD Support Contract for `customer`: 10 hours a month,
    alert at 80%, no roll-over, unless overridden."""
    return frappe.get_doc(
        {
            "doctype": "HD Support Contract",
            "contract_name": f"{customer} AMC",
            "customer": customer,
            "contract_type": "AMC",
            "status": "Active",
            "start_date": start_date,
            "end_date": end_date,
            "billing_period": "Monthly",
            "hours_per_period": 10,
            "alert_threshold": 80,
            **kwargs,
        }
    ).insert(ignore_permissions=True)


class FakeCRM:
    """In-memory stand-in for the TBO CRM site's REST API (helpdesk.integrations.crm.client)."""

    def __init__(
        self,
        users: list[dict] | None = None,
        failing: tuple = (),
        organizations: list[str] | None = None,
        erp_customers: list[str] | None = None,
    ):
        self.users = {u["name"]: {"roles": [], "enabled": 1, **u} for u in users or []}
        self.failing = set(failing)
        # (email, role) for each sales role given on the CRM site
        self.role_calls: list[tuple[str, str]] = []
        # (email, ERP company) for each User Permission on Company given on the site
        self.company_calls: list[tuple[str, str]] = []
        # False: Frappe CRM is gone from the CRM site, so there's no CRM Organization
        self.has_crm_organizations = True
        # an Exception reading ERPNext Customers raises, as the CRM site would
        self.customers_error: Exception | None = None
        self.orgs = [{"name": o, "organization_name": o} for o in organizations or []]
        self.erp = list(erp_customers or [])
        # (ERPNext Customer name, its Account Manager), for filling empty ticket owners
        self.account_managers: list[tuple[str, str]] = []
        # ERPNext on the CRM site, for invoicing: one company and its records
        self.company_rows = [{"name": FAKE_COMPANY, "default_currency": "INR"}]
        self.item_rows = [{"name": FAKE_ITEM, "item_name": "Support hours"}]
        self.company_records = {
            "taxes_templates": [{"name": FAKE_TAXES, "title": "GST 18%"}],
            "income_accounts": [{"name": "Service Income - TBO"}],
            "cost_centers": [{"name": "Main - TBO"}],
        }
        self.invoices: dict[str, dict] = {}
        self.fail_invoices = False
        # ERPNext on the CRM site, for holidays and leave
        self.company_rows[0]["default_holiday_list"] = FAKE_HOLIDAY_LIST
        self.holiday_rows: dict[str, list[dict]] = {FAKE_HOLIDAY_LIST: []}
        self.leave_rows: list[dict] = []
        self.employee_rows: list[dict] = []
        # an Exception the holiday or leave reads raise, as the CRM site would
        self.holidays_error: Exception | None = None
        self.leave_error: Exception | None = None
        # TBO Smart's hub leads API: what each method answers (an Exception: that
        # method raises it), the calls made as (method, post, params), and an
        # Exception every call raises
        self.base = "https://erp.example"
        self.lead_answers: dict[str, object] = {}
        self.lead_calls: list[tuple[str, bool, dict]] = []
        # the full method path of each call, e.g. tbo_smart.api.hub_proposals.get_proposal
        self.lead_paths: list[str] = []
        self.lead_error: Exception | None = None
        # HRMS on the ERP site, read through TBO Smart's hub_hr.get_hr_rows
        # (helpdesk.api.hr_dashboard): each doctype's rows (a doctype not listed isn't
        # installed) and an Exception every HRMS read raises
        self.hr_rows: dict[str, list[dict]] = {}
        self.hr_error: Exception | None = None
        self.hr_reads: list[str] = []

    def logged_user(self):
        return "api@crm.example"

    def hr_answer(self, doctype, fields, filters=None, acting_user=None):
        """TBO Smart's get_hr_rows (hub_hr): an HRMS doctype's rows with the asked fields
        its rows have, filters left to the reader (it checks them again); {missing} when
        `hr_rows` hasn't the doctype."""
        import json as _json

        if self.hr_error:
            raise self.hr_error
        if doctype not in self.hr_rows:
            return {"missing": True}
        self.hr_reads.append(doctype)
        rows = self.hr_rows[doctype]
        known = {"name"} | {k for row in rows for k in row}
        wanted = [f for f in _json.loads(fields) if f in known]
        return {"rows": [{f: row.get(f) for f in wanted} for row in rows]}

    def get_list(self, doctype, fields, filters=None):
        """The rows of a doctype for the leave sync: Employee reads `employee_rows`."""
        rows = self.hr_rows.get(doctype)
        if rows is None and doctype == "Employee":
            rows = self.employee_rows
        return [{f: row.get(f) for f in fields} for row in rows or []]

    def get_user(self, email):
        from helpdesk.integrations.crm.client import CRMError

        if email in self.failing:
            raise CRMError("CRM said no")
        return self.users.get(email)

    def create_user(self, email, full_name, send_welcome_email):
        self.users[email] = {
            "name": email,
            "full_name": full_name,
            "enabled": 1,
            "roles": [],
            "welcome_email": send_welcome_email,
        }
        return self.users[email]

    def enable_user(self, email):
        self.users[email]["enabled"] = 1

    def disable_user(self, email):
        self.users[email]["enabled"] = 0

    def crm_users(self):
        return [
            {"email": u["name"], "full_name": u.get("full_name") or ""}
            for u in self.users.values()
            if u.get("enabled")
            and {r.get("role") for r in u.get("roles") or []}
            & {"Sales User", "Sales Manager"}
        ]

    def organizations(self):
        return list(self.orgs)

    def erp_customers(self, strict=False):
        if self.customers_error:
            if strict:
                raise self.customers_error
            return []
        return [{"name": c, "organization_name": c} for c in self.erp]

    def create_organization(self, name, website=None):
        self.orgs.append({"name": name, "organization_name": name, "website": website})
        return self.orgs[-1]

    def add_role(self, email, role):
        self.role_calls.append((email, role))
        self.users[email]["roles"].append({"role": role})

    def add_company_permission(self, email, company):
        if (email, company) not in self.company_calls:
            self.company_calls.append((email, company))

    def remove_company_permission(self, email, company):
        self.company_calls.append((email, f"-{company}"))

    def remove_role(self, email, user, role):
        # like the CRM site: the roles sent (those read into `user`, minus `role`) replace them
        self.role_calls.append((email, f"-{role}"))
        self.users[email]["roles"] = [
            r for r in user.get("roles") or [] if r.get("role") != role
        ]

    def has_doctype(self, doctype):
        return doctype != "CRM Organization" or self.has_crm_organizations

    def call(self, method, post=False, **params):
        name = method.rsplit(".", 1)[-1]
        self.lead_calls.append((name, post, params))
        self.lead_paths.append(method)
        if self.lead_error:
            raise self.lead_error
        answer = self.lead_answers.get(name)
        if answer is None and name == "get_hr_rows":
            answer = self.hr_answer
        if callable(answer):
            # an answer that depends on what was asked (a list by stage or metric)
            answer = answer(**params)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def download(self, method, **params):
        """A file method (a call's recording): `lead_answers[name]` is its
        (bytes, content type); recorded as a GET call."""
        name = method.rsplit(".", 1)[-1]
        self.lead_calls.append((name, False, params))
        self.lead_paths.append(method)
        if self.lead_error:
            raise self.lead_error
        return self.lead_answers.get(name) or (b"", "")

    def customers(self):
        return [{"name": c, "customer_name": c} for c in self.erp]

    def customer_account_managers(self):
        return [
            {"name": c, "customer_name": c, "account_manager": manager}
            for c, manager in self.account_managers
        ]

    def companies(self):
        return list(self.company_rows)

    def service_items(self):
        return list(self.item_rows)

    def taxes_templates(self, company):
        return (
            self.company_records["taxes_templates"] if company == FAKE_COMPANY else []
        )

    def income_accounts(self, company):
        return (
            self.company_records["income_accounts"] if company == FAKE_COMPANY else []
        )

    def cost_centers(self, company):
        return self.company_records["cost_centers"] if company == FAKE_COMPANY else []

    def template_taxes(self, template):
        return [
            {"charge_type": "On Net Total", "account_head": "GST - TBO", "rate": 18}
        ]

    def create_sales_invoice(self, invoice):
        from helpdesk.integrations.crm.client import CRMError

        if self.fail_invoices:
            raise CRMError("CRM said no")
        name = f"ACC-SINV-2026-{len(self.invoices) + 1:05d}"
        self.invoices[name] = {**invoice, "name": name, "docstatus": 0}
        return dict(self.invoices[name])

    def delete_sales_invoice(self, name):
        self.invoices.pop(name, None)

    def get_doc(self, doctype, name):
        return self.invoices.get(name) if doctype == "Sales Invoice" else None

    def sales_invoices(self, names):
        return [
            {"status": "Draft", **self.invoices[n]} for n in names if n in self.invoices
        ]

    def holiday_lists(self):
        return [{"name": name} for name in self.holiday_rows]

    def company_holiday_lists(self):
        return [
            {"name": c["name"], "default_holiday_list": c.get("default_holiday_list")}
            for c in self.company_rows
        ]

    def holidays(self, holiday_list):
        from helpdesk.integrations.crm.client import CRMError

        if self.holidays_error:
            raise self.holidays_error
        if holiday_list not in self.holiday_rows:
            raise CRMError(f"No holiday list {holiday_list}")
        return [dict(row) for row in self.holiday_rows[holiday_list]]

    def approved_leave(self, start, end):
        if self.leave_error:
            raise self.leave_error
        return [
            dict(row)
            for row in self.leave_rows
            if str(row["to_date"]) >= str(start) and str(row["from_date"]) <= str(end)
        ]

    def employees(self, names):
        if self.leave_error:
            raise self.leave_error
        return [dict(e) for e in self.employee_rows if e["name"] in names]

    def employee_statuses(self):
        if self.leave_error:
            raise self.leave_error
        return [dict(e) for e in self.employee_rows]


FAKE_COMPANY = "TBO India Pvt Ltd"
FAKE_ITEM = "Support Hours"
FAKE_TAXES = "GST 18% - TBO"
FAKE_HOLIDAY_LIST = "TBO India 2026"


def erp_holiday(day, description: str, weekly_off: int = 0) -> dict:
    """A row of an ERPNext Holiday List as the CRM site returns it (for FakeCRM.holiday_rows)."""
    return {
        "holiday_date": str(day),
        "description": description,
        "weekly_off": weekly_off,
    }


def erp_leave_application(
    name: str, employee: str, from_date: str, to_date: str, **values
) -> dict:
    """An approved ERPNext Leave Application as the CRM site returns it (for
    FakeCRM.leave_rows)."""
    return {
        "name": name,
        "employee": employee,
        "employee_name": employee,
        "from_date": from_date,
        "to_date": to_date,
        "leave_type": "Casual Leave",
        "half_day": 0,
        **values,
    }


def get_doc_refusing_agents(get_doc):
    """Wraps frappe.get_doc so building an HD Agent fails like a validation error would
    (for patching the CRM user sync); every other document is built as usual."""

    def wrapped(*args, **kwargs):
        if args and isinstance(args[0], dict) and args[0].get("doctype") == "HD Agent":
            raise frappe.ValidationError("agent refused")
        return get_doc(*args, **kwargs)

    return wrapped


def enable_leads(teams: tuple[str, ...] = ()):
    """Turns on the CRM connection and the Leads page, for `teams` (every agent when
    none). The connection itself is faked with FakeCRM in the tests. Clears the Leads
    page's cached reads (Redis outlives a test) so each test asks the fake CRM afresh."""
    frappe.db.set_single_value(
        "HD CRM Settings",
        {"enabled": 1, "enable_leads": 1, "leads_teams": "\n".join(teams)},
    )
    frappe.cache.delete_keys("hd_leads:")


def disable_leads():
    """Turns the CRM connection off in Settings → CRM, so nothing may ask the ERP site."""
    frappe.db.set_single_value("HD CRM Settings", "enabled", 0)
    frappe.cache.delete_keys("hd_leads:")


def lead_product(name: str, intro_line: str = "", is_active: int = 1) -> dict:
    """A product / brand of a lead department, as the ERP site lists it."""
    return {
        "product_name": name,
        "is_active": is_active,
        "intro_line": intro_line,
        "website": "",
    }


def lead_department(
    name: str = "GrowthX",
    lead_type: str = "Content / Digital Marketing",
    heads: tuple[str, ...] = (),
    members: tuple[str, ...] = (),
    is_active: int = 1,
    assignment: str = "Manual",
    stale_after_days: int = 3,
    products: tuple[dict, ...] = (),
) -> dict:
    """A lead department as the ERP site's get_lead_departments and save_lead_department
    answer it (`products`: see lead_product)."""
    return {
        "name": name,
        "department_name": name,
        "lead_type": lead_type,
        "is_active": is_active,
        "assignment": assignment,
        "stale_after_days": stale_after_days,
        "heads": [{"user": u, "full_name": u} for u in heads],
        "members": [{"user": u, "full_name": u} for u in members],
        "products": list(products),
    }


def lead_category_options() -> dict:
    """The category part of the ERP site's get_options: industries, organisation sizes,
    states, Kerala's districts and the districts used on leads, by state."""
    return {
        "industries": ["Resorts", "Builders & Developers"],
        "org_sizes": ["1-10", "11-50", "51-200"],
        "states": ["Kerala", "Tamil Nadu", "Dubai"],
        "kerala_districts": ["Kozhikode", "Ernakulam"],
        "districts_by_state": {"Kerala": ["Kozhikode"], "": ["Chennai"]},
    }


def bd_options(
    member_of: tuple[str, ...] = ("GrowthX",), head_of: tuple[str, ...] = ()
) -> dict:
    """The ERP site's get_options for a salesperson: a department each for `member_of` (calls
    handed out in batches) and `head_of` (is_head)."""
    return {
        "stages": [],
        "departments": [
            {
                "name": name,
                "is_member": 1,
                "is_head": 0,
                "call_batches_enabled": 1,
                "products": [],
            }
            for name in member_of
        ]
        + [
            {
                "name": name,
                "is_member": 0,
                "is_head": 1,
                "call_batches_enabled": 1,
                "products": [],
            }
            for name in head_of
        ],
    }


def clear_pending_calls() -> None:
    """Forgets every person's calls without a result (the cache outlives a test)."""
    frappe.cache.delete_keys("hd_pending_calls:")


def stale_lead(name: str, idle_days: int, **fields) -> dict:
    """A row of the ERP site's get_stale_leads: a lead of GrowthX owned by Asha with no
    activity for `idle_days`, unless `fields` say otherwise."""
    return {
        "name": name,
        "lead_name": f"Lead {name}",
        "company_name": "Bright Co",
        "lead_owner": "asha.sales@leads.example",
        "tbo_department": "GrowthX",
        "tbo_stage": "Contacted",
        "last_activity_on": "2026-10-01 10:00:00",
        "idle_days": idle_days,
        **fields,
    }


def make_sales_manager(email: str, first_name: str = "Manager") -> str:
    """An agent with the Sales Manager role (created when the hub doesn't have it yet),
    who may use Leads and gets the 6 pm Daily Sales Report."""
    create_agent(email, first_name, "Sales")
    if not frappe.db.exists("Role", "Sales Manager"):
        frappe.get_doc({"doctype": "Role", "role_name": "Sales Manager"}).insert(
            ignore_permissions=True
        )
    frappe.get_doc("User", email).add_roles("Sales Manager")
    return email


def daily_report_person(user: str, full_name: str, **fields) -> dict:
    """One salesperson's row as TBO Smart's get_daily_report answers it: every count 0
    and every list empty unless given."""
    return {
        "user": user,
        "full_name": full_name,
        "calls_total": 0,
        "calls_connected": 0,
        "fresh_leads": 0,
        "follow_up_leads": 0,
        "positive_leads": [],
        "new_quotations": {"count": 0, "value": 0, "items": []},
        "meetings_held": 0,
        "follow_ups_done": 0,
        "follow_ups_overdue": 0,
        "new_leads": [],
        "week_to_date": {"leads": 0, "meetings": 0, "proposals": 0, "follow_ups": 0},
        **fields,
    }


def daily_report(people: list[dict], date: str = "2026-10-26") -> dict:
    """A get_daily_report answer for `people` (daily_report_person rows) on `date`."""
    return {
        "date": date,
        "week_from": "2026-10-26",
        "currency": "INR",
        "people": people,
    }


def lead_intake(people: list[dict], by_owner: list[dict]) -> dict:
    """A get_lead_intake answer: today's `by_owner` rows ({user, full_name, count}) with
    yesterday empty, and the scope's `people` ({user, full_name})."""
    total = sum(row["count"] for row in by_owner)
    return {
        "days": [
            {"date": "2026-10-26", "total": total, "by_owner": by_owner},
            {"date": "2026-10-25", "total": 0, "by_owner": []},
        ],
        "people": people,
    }


def sales_person(user: str, **counts) -> dict:
    """One salesperson's row as TBO Smart's get_sales_activity answers it: every
    count 0 unless given (contacted, moms_submitted, quotations_sent, won, …)."""
    row = {
        field: 0
        for field in (
            "contacted",
            "meetings_held",
            "moms_submitted",
            "mom_pending",
            "quotations_sent",
            "follow_ups_done",
            "follow_ups_on_time",
            "follow_ups_overdue",
            "new",
            "won",
            "won_value",
            "calls",
        )
    }
    return {"user": user, "full_name": user, **row, **counts}


def make_hd_leave(
    user: str, from_date, to_date, half_day: int = 0, leave_application=None
):
    """An approved leave of `user` in HD Leave, as the CRM holiday sync stores it."""
    return frappe.get_doc(
        {
            "doctype": "HD Leave",
            "leave_application": leave_application or f"HR-LAP-TEST-{user}-{from_date}",
            "user": user,
            "from_date": from_date,
            "to_date": to_date,
            "half_day": half_day,
        }
    ).insert(ignore_permissions=True)


def set_standup_settings(**values):
    """Saves HD Standup Settings (the async stand-up) with `values`, on by default."""
    doc = frappe.get_doc("HD Standup Settings")
    doc.update({"enabled": 1, **values})
    doc.save(ignore_permissions=True)
    frappe.clear_document_cache("HD Standup Settings", "HD Standup Settings")
    return doc


def standup_calendar(today, holidays=()):
    """A follow-ups WorkCalendar at `today` on a Monday-to-Saturday week with Sundays
    and `holidays` off and no SLA hours: what the stand-up counts working days with."""
    from helpdesk import follow_ups

    holidays = {getdate(day) for day in holidays}
    with patch.object(
        follow_ups,
        "working_day_checker",
        return_value=lambda day: day.weekday() != 6 and day not in holidays,
    ):
        calendar = follow_ups.WorkCalendar(getdate(today))
    calendar.sla = None
    return calendar


def make_standup(user: str, day, department: str | None = None, **values):
    """Creates `user`'s HD Standup for `day` directly, a Draft unless `values` says
    otherwise; `values` may hold the yesterday, today and blockers rows (dicts with
    kind and title, and reference_doctype, reference_name and project for linked work)."""
    return frappe.get_doc(
        {
            "doctype": "HD Standup",
            "user": user,
            "date": getdate(day),
            "department": department,
            "status": "Draft",
            **values,
        }
    ).insert(ignore_permissions=True)


def get_standup_notices(user: str, standup: str) -> list[str]:
    """The messages of the HD Notifications `user` got about a stand-up, oldest first."""
    return frappe.get_all(
        "HD Notification",
        filters={
            "user_to": user,
            "reference_doctype": "HD Standup",
            "reference_name": standup,
        },
        order_by="creation asc",
        pluck="message",
    )


def make_content_post_at(
    title: str, customer: str, publish_on, team: dict | None = None, **values
) -> str:
    """Creates a Drafting HD Content Post going live at `publish_on` with `team` (e.g.
    {"writer": user, "designer": user}), so its role tasks are made and given out, then
    sets `values` (a later status such as Client Review or Changes Requested,
    client_review_since, manager_feedback …) straight in the database, past the post's
    approval guards. Returns the post's name."""
    post = make_content_post(
        title,
        customer,
        status="Drafting",
        publish_on=str(publish_on),
        **(team or {}),
    ).name
    if values:
        frappe.db.set_value("HD Content Post", post, values, update_modified=False)
    return post


def log_post_move(post: str, user: str, day, old: str, new: str) -> str:
    """Records in the post's history (a Version) that `user` changed its status from
    `old` to `new` on `day` at 11:00, as the stand-up's "moved yesterday" reads it."""
    version = frappe.get_doc(
        {
            "doctype": "Version",
            "ref_doctype": "HD Content Post",
            "docname": post,
            "data": json.dumps({"changed": [["status", old, new]]}),
        }
    ).insert(ignore_permissions=True)
    frappe.db.set_value(
        "Version",
        version.name,
        {"owner": user, "creation": f"{getdate(day)} 11:00:00"},
        update_modified=False,
    )
    return version.name


def complete_task_on(task: str, day) -> None:
    """Marks a Task Completed on `day` straight in the database, as if its assignee
    finished it that day (its ToDos stay as they are)."""
    frappe.db.set_value("Task", task, {"status": "Completed", "completed_on": day})


def enable_invoicing(**values):
    """Turns invoicing on in HD CRM Settings with FakeCRM's company and item and a
    default rate of 1000 INR an hour, without checking them (pair with a patched FakeCRM).
    Adds the INR Currency when the test site has none."""
    if not frappe.db.exists("Currency", "INR"):
        frappe.get_doc(
            {"doctype": "Currency", "currency_name": "INR", "enabled": 1, "symbol": "₹"}
        ).insert(ignore_permissions=True)
    frappe.db.set_single_value(
        "HD CRM Settings",
        {
            "site_url": "https://crm.example",
            "api_key": "test-key",
            "invoice_company": FAKE_COMPANY,
            "invoice_item": FAKE_ITEM,
            "invoice_taxes_template": None,
            "invoice_income_account": None,
            "invoice_cost_center": None,
            "invoice_hourly_rate": 1000,
            "invoice_currency": "INR",
            **values,
        },
    )
    frappe.clear_document_cache("HD CRM Settings", "HD CRM Settings")


def get_billed_invoices(names: list[str]) -> dict[str, str | None]:
    """{time log: the HD Customer Invoice it is billed on} for Timesheet Detail names."""
    return dict(
        frappe.get_all(
            "Timesheet Detail",
            filters={"name": ("in", names)},
            fields=["name", "custom_billed_invoice"],
            as_list=True,
            limit_page_length=0,
        )
    )


class FakeS3:
    """In-memory stand-in for a boto3 S3 client, so storage tests never reach a real bucket."""

    def __init__(self, fail_uploads: bool = False):
        self.objects: dict[str, bytes] = {}
        self.fail_uploads = fail_uploads

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        if self.fail_uploads:
            raise ConnectionError("bucket unreachable")
        with open(path, "rb") as f:
            self.objects[key] = f.read()

    def put_object(self, Bucket, Key, Body):
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        import io

        return {"Body": io.BytesIO(self.objects[Key])}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

    def generate_presigned_url(self, op, Params, ExpiresIn):
        return f"https://bucket.example/{Params['Key']}?expires={ExpiresIn}"


def enable_file_storage(doctypes=("HD Content Post",), keep_local_copy=0):
    """Turns S3 file storage on for attachments of `doctypes` (pair with a patched FakeS3 client)."""
    settings = frappe.get_single("HD File Storage Settings")
    settings.update(
        {
            "enabled": 1,
            "bucket": "test-bucket",
            "region": "ap-south-1",
            "access_key_id": "AKIATEST",
            "secret_access_key": "test-secret",
            "key_prefix": "test-site",
            "link_expiry_seconds": 600,
            "delete_from_bucket": 1,
            "keep_local_copy": keep_local_copy,
        }
    )
    settings.set("document_types", [{"document_type": d} for d in doctypes])
    settings.save(ignore_permissions=True)
    frappe.clear_document_cache("HD File Storage Settings", "HD File Storage Settings")
    # lets storage run in tests; callers must patch s3.get_client with FakeS3
    frappe.flags.hd_fake_s3 = True
    return settings


def make_attachment(doctype: str, name: str, file_name: str, content: bytes, private=1):
    """A File with `content` attached to the given document."""
    return frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "attached_to_doctype": doctype,
            "attached_to_name": name,
            "is_private": private,
            "content": content,
        }
    ).insert(ignore_permissions=True)


def make_unattached_file(file_name: str, content: bytes = b"brochure", private=1):
    """A File uploaded by the current user and not attached to anything yet, as the lead
    checklist's brochure is before the checklist is saved."""
    return frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "is_private": private,
            "content": content,
        }
    ).insert(ignore_permissions=True)


def make_signoff_template(template_name: str, questions: list[tuple[str, str]]):
    """An active HD Signoff Template; `questions` is a list of (section, question)."""
    if frappe.db.exists("HD Signoff Template", template_name):
        frappe.delete_doc("HD Signoff Template", template_name, force=True)
    return frappe.get_doc(
        {
            "doctype": "HD Signoff Template",
            "template_name": template_name,
            "module": template_name,
            "is_active": 1,
            "items": [{"section": s, "question": q} for s, q in questions],
        }
    ).insert(ignore_permissions=True)


def make_signoff(
    project: str, contact: str, trainer: str, template: str | None = None, **values
):
    """A Draft HD Project Signoff for `project`, signed by the customer contact `contact`.

    Without a template, pass the questions as `items`.
    """
    return frappe.get_doc(
        {
            "doctype": "HD Project Signoff",
            "project": project,
            "template": template,
            "module_title": values.pop("module_title", template or "Accounts"),
            "trainer": trainer,
            "signatory_contact": contact,
            **values,
        }
    ).insert(ignore_permissions=True)


def open_signoff_link(signoff) -> str:
    """Issues and saves a customer link for the sign-off; returns the raw token the email would carry."""
    token = signoff.issue_link()
    signoff.save(ignore_permissions=True)
    return token


def signoff_session(signoff, email: str | None = None):
    """Patches the sign-off page so its calls run in a verified session for `signoff`.

    The session's email is the signatory's unless `email` says otherwise.
    """
    from helpdesk.api import signoff_portal

    session = {
        "signoff": signoff.name,
        "token_hash": signoff.link_token_hash,
        "email": email or signoff.signatory_email,
    }
    return patch.object(signoff_portal, "get_session", return_value=session)


def fake_request(test_case, cookies: dict | None = None):
    """Gives frappe.local a request carrying `cookies`, put back after the test."""
    from types import SimpleNamespace

    previous = getattr(frappe.local, "request", None)
    frappe.local.request = SimpleNamespace(cookies=cookies or {}, headers={})
    test_case.addCleanup(setattr, frappe.local, "request", previous)


def blank_pdf() -> bytes:
    """A one-page PDF that parses: File opens uploaded PDFs, so a fake one must be real."""
    import io

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    pdf = io.BytesIO()
    writer.write(pdf)
    return pdf.getvalue()


def fake_pdf_renderer():
    """Patches PDF rendering so signing works without wkhtmltopdf; use it as a context manager."""
    from contextlib import ExitStack

    stack = ExitStack()
    stack.enter_context(
        # helpdesk.utils.document_file looks it up when it runs
        patch("shutil.which", return_value="/usr/bin/wkhtmltopdf")
    )
    stack.enter_context(patch("frappe.utils.pdf.get_pdf", return_value=blank_pdf()))
    return stack


def make_customer_address(customer: str, title: str, is_primary: bool = True):
    """An Address linked to the HD Customer `customer` (the sign-off's customer address); a
    site with no default Address Template gets one, since the address can't be shown without."""
    if not frappe.db.exists("Address Template", {"is_default": 1}):
        frappe.get_doc(
            {
                "doctype": "Address Template",
                "country": frappe.db.get_value("Country", {}, "name") or "India",
                "is_default": 1,
                "template": "{{ address_line1 }}<br>{{ city }}<br>{{ country }}",
            }
        ).insert(ignore_permissions=True)
    return frappe.get_doc(
        {
            "doctype": "Address",
            "address_title": title,
            "address_type": "Billing",
            "address_line1": "12 Spice Market Road",
            "city": "Kochi",
            "country": frappe.db.get_value("Country", {}, "name") or "India",
            "is_primary_address": 1 if is_primary else 0,
            "links": [{"link_doctype": "HD Customer", "link_name": customer}],
        }
    ).insert(ignore_permissions=True)


def receive_signoff_reply(signoff, sender: str, subject: str = "Re: sign-off"):
    """The customer's reply landing in a sign-off's mail thread, as an incoming email
    account files it: a received Communication referencing the sign-off."""
    return frappe.get_doc(
        {
            "doctype": "Communication",
            "communication_medium": "Email",
            "communication_type": "Communication",
            "sent_or_received": "Received",
            "subject": subject,
            "content": "<p>We accept. Please go ahead.</p>",
            "sender": sender,
            "sender_full_name": sender.split("@")[0],
            "reference_doctype": signoff.doctype,
            "reference_name": signoff.name,
        }
    ).insert(ignore_permissions=True)


def forget_signoff_lead_access():
    """Clears what the sign-off API cached of who may see which lead (ten minutes in
    helpdesk.api.project_signoff._lead_access), so a test's fake ERP answers are read."""
    frappe.cache.delete_keys("signoff_lead_access:")


class EveryDayWorkCalendar:
    """Stands in for helpdesk.follow_ups.WorkCalendar with every day a working day, so a
    test counts working days without the site's weekly off and holidays."""

    def __init__(self, today):
        self.today = getdate(today)

    def is_working_day(self, day) -> bool:
        return True

    def working_days_since(self, day) -> int:
        return max((self.today - getdate(day)).days, 0)


def crm_lead_detail(lead: str, project: str | None, owner: str) -> dict:
    """The ERP site's get_lead answer for `lead`, owned by `owner`, whose document chain's
    Project step is the hub's `project` (none yet: None)."""
    return {
        "lead": {"name": lead, "lead_owner": owner, "created_by": owner},
        "documents": {
            "steps": [
                {"document_type": "Project", "name": project},
                {"document_type": "UAT", "name": project},
            ],
            "next": None,
        },
    }


def recurrence_rule(**values):
    """A recurring-task rule as plain values, for the date math in helpdesk.recurrence:
    monthly on the start date's day from 1 Jan 2026, never ending, no lead time and
    no moving off non-working days unless overridden."""
    return frappe._dict(
        {
            "frequency": "Monthly",
            "interval": 1,
            "weekdays": None,
            "month_day": None,
            "last_day_of_month": 0,
            "start_date": "2026-01-01",
            "ends": "Never",
            "end_date": None,
            "max_occurrences": None,
            "lead_days": 0,
            "due_time": None,
            "skip_non_working_days": 0,
            **values,
        }
    )


def make_recurring_task(project: str, subject: str, **values):
    """Creates an active HD Recurring Task in `project`: monthly on the 1st from today,
    unassigned, unless overridden."""
    from frappe.utils import nowdate

    doc = frappe.new_doc("HD Recurring Task")
    doc.update(
        {
            "project": project,
            "subject": subject,
            "frequency": "Monthly",
            "month_day": 1,
            "start_date": nowdate(),
            # new_doc would fill the Time field with the current time
            "due_time": None,
            **values,
        }
    )
    return doc.insert(ignore_permissions=True)


def add_company_holiday(holiday_date, description: str = "Company holiday (test)"):
    """Adds a holiday to the default SLA's holiday list, the hub calendar recurring
    tasks move their due dates off (widening the list's dates to fit it)."""
    holiday_list = frappe.db.get_value(
        "HD Service Level Agreement",
        {"default_sla": 1, "enabled": 1},
        "holiday_list",
    )
    doc = frappe.get_doc("HD Service Holiday List", holiday_list)
    day = getdate(holiday_date)
    doc.from_date = min(getdate(doc.from_date), day)
    doc.to_date = max(getdate(doc.to_date), day)
    doc.append("holidays", {"holiday_date": day, "description": description})
    doc.save(ignore_permissions=True)


def saved_due(day, content: bool = False):
    """The due date a task saved with `day` gets: a day off moves to the next working day,
    or for a content task to the working day before (work_calendar.due_on_working_day).
    Tests whose dates count from today use it, so they pass on any day of the week."""
    from helpdesk.work_calendar import due_on_working_day

    moved = due_on_working_day(day, content=content)
    return moved["due"] if moved else getdate(day)


def working_day_ago(days: int):
    """The working day closest to `days` days before today, never later than that. A task
    due on a day off counts as due the next working day, so tests that need an overdue task
    take this date, not `add_days(nowdate(), -days)`, to pass on any day of the week."""
    from frappe.utils import add_days, nowdate

    from helpdesk.work_calendar import previous_working_day

    return previous_working_day(add_days(nowdate(), -days))


def get_day_off_activity(task: str) -> list[str]:
    """The lines a task's activity got when its due date moved off a day off, oldest first."""
    return frappe.get_all(
        "Comment",
        filters={
            "reference_doctype": "Task",
            "reference_name": task,
            "comment_type": "Info",
            "content": ("like", "Due date moved off%"),
        },
        order_by="creation asc",
        pluck="content",
    )


def forget_request_cache():
    """Clears what was read once for the request (frappe.local.request_cache), so the work
    calendar's holidays and overdue cutoff are read again after a test changes them."""
    if hasattr(frappe.local, "request_cache"):
        frappe.local.request_cache.clear()


def get_recurring_tasks_created(recurring_task: str) -> list[dict]:
    """The Tasks a recurring task created, oldest occurrence first."""
    return frappe.get_all(
        "Task",
        filters={"custom_recurring_task": recurring_task},
        fields=["name", "subject", "exp_end_date", "custom_recurrence_date", "_assign"],
        order_by="custom_recurrence_date asc",
    )


# the Phase 22 tables a test may still pass to make_copilot_settings, and the People roles each
# one stands for
OLD_PEOPLE = {
    "approvers": ("Senior", "Fix Approver"),
    "project_coordinators": ("Project Coordinator",),
    "risk_alert_people": ("Risk Alerts",),
    "deploy_notice_people": ("Deploy Notices",),
    "infrastructure_people": ("Infrastructure", "Infrastructure Senior"),
}


def set_customer_people(
    customer: str,
    developers=(),
    fix_approvers=(),
    coordinators=(),
    rows=(),
):
    """A customer's Copilot People: `developers` in order (Main, then Fallback 1, 2, 3), the same
    for `fix_approvers`, `coordinators` all Main, plus any `rows` as given."""
    from helpdesk.copilot import people

    doc = frappe.get_doc("HD Customer", customer)
    doc.set(people.CUSTOMER_TABLE, [])
    for role, users, ordered in (
        (people.DEVELOPER, developers, True),
        (people.FIX_APPROVER, fix_approvers, True),
        (people.COORDINATOR, coordinators, False),
    ):
        for i, user in enumerate(users):
            doc.append(
                people.CUSTOMER_TABLE,
                {
                    "role": role,
                    "person": user,
                    "level": people.LEVELS[min(i, 3)] if ordered else people.LEVELS[0],
                },
            )
    for row in rows:
        doc.append(people.CUSTOMER_TABLE, {"level": people.LEVELS[0], **row})
    doc.flags.ignore_links = True
    doc.save(ignore_permissions=True)
    return doc


def clear_common_people():
    """Empties the common Copilot People (HDS Copilot Settings → People) for this test, so a
    customer's ticket gets only what the test sets up, whatever the site has set. Nothing else in
    the settings changes; the test's rollback brings the rows back."""
    from helpdesk.copilot import people

    settings = frappe.get_single("HDS Copilot Settings")
    if not settings.get(people.TABLE):
        return
    settings.set(people.TABLE, [])
    settings.save(ignore_permissions=True)
    frappe.db.after_rollback.add(
        lambda: frappe.clear_document_cache(
            "HDS Copilot Settings", "HDS Copilot Settings"
        )
    )


def make_copilot_settings(templates: dict[str, str] | None = None, **values):
    """Saves HDS Copilot Settings with `values`; `templates` maps a stage to its message text.

    Shadow mode is off and customers default to the Fix and data level unless asked for, so a
    test sees what a live customer would.
    """
    from helpdesk.copilot import people

    values.setdefault("shadow_mode", 0)
    values.setdefault("default_copilot_level", "Fix and data")
    # before Phase 11 a person asked for every fix and pressed every deploy; tests of that flow keep it
    values.setdefault("ask_before_every_fix", 1)
    values.setdefault("deploy_needs_a_press", 1)
    # tests written before Phase 41 read Copilot's own sentences; the Phase 41 tests switch the
    # AI's written reply on
    values.setdefault("assistant_writes_replies", 0)
    # tests written before Phase 23 set the Phase 22 tables; they become rows of People, the one
    # table the code reads (a test may also pass `copilot_people` rows itself)
    old = {field: values.pop(field) for field in OLD_PEOPLE if field in values}
    settings = frappe.get_single("HDS Copilot Settings")
    if old:
        replaced = {role for field in old for role in OLD_PEOPLE[field]}
        settings.set(
            people.TABLE,
            [
                row.as_dict()
                for row in settings.get(people.TABLE) or []
                if row.role not in replaced
            ],
        )
        for row in people.rows_from_old_settings(
            {field: [frappe._dict(r) for r in rows] for field, rows in old.items()}
        ):
            settings.append(people.TABLE, row)
    settings.update(values)
    for stage, message in (templates or {}).items():
        row = next((r for r in settings.message_templates if r.stage == stage), None)
        if row:
            row.message = message
        else:
            settings.append("message_templates", {"stage": stage, "message": message})
    settings.save(ignore_permissions=True)
    # the cached settings outlive the test's rollback and would steer the site afterwards
    frappe.db.after_rollback.add(
        lambda: frappe.clear_document_cache(
            "HDS Copilot Settings", "HDS Copilot Settings"
        )
    )
    # Copilot's build slot and line live in Redis (Phase 46): a deploy of another test, rolled
    # back, would otherwise still hold them, under a name the next test's request may reuse
    from helpdesk.copilot import build_line

    build_line.forget_all()
    frappe.db.after_rollback.add(build_line.forget_all)
    return settings


def make_site_registry(
    customer: str | None,
    connection: str | None = None,
    environment: str = "Production",
    apps: list[dict] | None = None,
    ignore_mandatory: bool = False,
    **kwargs,
):
    """Creates an HDS Site Registry row for `customer`; `apps` rows are `{app, repository, branch, deployed_commit}`.
    With `ignore_mandatory`, a bare site card (e.g. only `site_url` and `press_site`) for tests that need no customer."""
    return frappe.get_doc(
        {
            "doctype": "HDS Site Registry",
            "customer_name": customer,
            "connection": connection,
            "environment": environment,
            "apps": apps or [],
            **kwargs,
        }
    ).insert(ignore_permissions=True, ignore_mandatory=ignore_mandatory)


def press_filters_keep(row: dict, filters: dict, skip: tuple = ()) -> bool:
    """Whether a fake Press keeps `row` for a get_list's `filters` (fields in `skip` are not
    compared): a plain value is equality; ["is", "set"|"not set"], ["!=", x], [">", x] and
    [">=", x] and ["in", [...]] as Frappe reads them, times compared as text. A row without the field passes ">=",
    as the tests' builds without a time do."""
    for key, value in filters.items():
        if key in skip:
            continue
        have = row.get(key)
        if not isinstance(value, list):
            if have != value:
                return False
            continue
        op, want = value
        if op == "in":
            ok = have in want
        elif op == "is":
            ok = bool(have) == (want == "set")
        elif op == "!=":
            ok = have != want
        elif op == ">":
            ok = bool(have) and str(have) > want
        elif op == ">=":
            ok = str(have or want) >= want
        else:
            raise AssertionError(f"filter {op} not faked")
        if not ok:
            return False
    return True


def make_copilot_run(ticket: str, state: str = "Queued", **values):
    """Creates an HDS Copilot Run for `ticket` directly in `state` (no events, no stage push)."""
    return frappe.get_doc(
        {
            "doctype": "HDS Copilot Run",
            "ticket": ticket,
            "customer": frappe.db.get_value("HD Ticket", ticket, "customer"),
            "kind": "investigate",
            "state": state,
            "queued_at": frappe.utils.now_datetime(),
            **values,
        }
    ).insert(ignore_permissions=True)


# what the fake worker reports for each root cause (demo text, not AI)
FAKE_INVESTIGATIONS = {
    "question": {
        "summary": "A how-to question about printing a Delivery Note in two languages.",
        "customer_message": 'You can print the Delivery Note in Arabic and English: open it, choose Print, and pick the format "Delivery Note (AR/EN)". If it is not in the list, tell us and we will enable it for you.',
        "proposal": {"type": "answer"},
    },
    "not_allowed_request": {
        "summary": "The customer asks to delete a submitted invoice; ERPNext keeps submitted accounting documents.",
        "customer_message": "A submitted invoice cannot be deleted, because the books must keep every posted entry. The right way is Cancel, then Amend: the cancelled invoice stays in the history and the amended copy carries the corrections.",
        "proposal": {"type": "answer"},
    },
    "customer_mistake": {
        "summary": "The total is right: a 10% discount was typed on the item row (Version history shows the user's change).",
        "customer_message": "The total is correct for what was entered: the item row has a 10% discount, added on the day the invoice was made. If the discount was not meant, cancel and amend the invoice and remove it. We can add a warning when a discount is entered, if you like.",
        "proposal": {"type": "answer"},
    },
    "wrong_setting": {
        "summary": "The notification's email account is disabled, so invoice emails are never queued.",
        "customer_message": "",
        "proposal": {
            "type": "config",
            "text": "Enable outgoing on the email account used by the Sales Invoice notification",
        },
    },
    "bug": {
        "summary": "The custom app's Sales Invoice validate hook reads tax_id[0] and fails when the customer has no tax ID.",
        "customer_message": "",
        "proposal": {
            "type": "code",
            "text": "Guard the tax_id read in sales_invoice.py and add a regression test",
        },
    },
    "data_damaged_by_bug": {
        "summary": "Stock for HT-PUMP-200 is wrong since the update: the repost after the custom valuation hook was skipped.",
        "customer_message": "",
        "proposal": {
            "type": "code+data",
            "text": "Fix the hook, then repost the item's ledger entries since the update",
        },
    },
    "core_issue": {
        "summary": "The Accounts Receivable report times out on a large party ledger: a known ERPNext limit, not the custom app.",
        "customer_message": "",
        "proposal": {
            "type": "handover",
            "text": "A person decides between a report workaround and an upstream fix",
        },
    },
    "customization_request": {
        "summary": "A new column for the salesperson's region on the Sales Register: nothing is broken, it is a change.",
        "customer_message": "The Sales Register shows what it was built to show; adding the salesperson's region is a new column in the report.",
        "proposal": {"type": "customization", "estimate_hours": 4},
    },
    "unclear": {
        "summary": "Not enough to go on: no page, time or record is named.",
        "customer_message": "To find the cause we need a little more: which page is slow, at what time of day, and does it happen for one user or everyone?",
        "proposal": {"type": "question"},
        "questions": [
            "Which page is slow?",
            "At what time of day?",
            "One user or everyone?",
        ],
    },
}


def fake_investigation(
    category: str = "question", confidence: float = 0.9, **extra
) -> dict:
    """A worker result for `category`, as `submit_result` expects it."""
    canned = FAKE_INVESTIGATIONS[category]
    result = {
        "kind": "investigation",
        "root_cause_category": category,
        "confidence": confidence,
        "summary": canned["summary"],
        "evidence": [
            {
                "type": "error_log",
                "ref": "Error Log/abc123",
                "note": "IndexError in sales_invoice.py",
            }
        ],
        "proposal": canned.get("proposal", {}),
        "customer_message": canned.get("customer_message", ""),
        "questions": canned.get("questions", []),
        "cost": {"tokens": 1200, "usd": 0.01},
    }
    result.update(extra)
    return result


class FakeWorker:
    """Plays the Copilot worker against the worker API, as the current user (who holds the role)."""

    def __init__(self, worker_id: str = "fake-worker"):
        self.worker_id = worker_id
        self.run = None
        self.token = None
        self.context = None

    def claim(self) -> dict:
        from helpdesk.api.copilot_worker import claim_job

        job = claim_job(self.worker_id)
        if job:
            self.run, self.token, self.context = (
                job["run"],
                job["lease_token"],
                job["context"],
            )
        return job

    def heartbeat(self, stage: str = "") -> dict:
        from helpdesk.api.copilot_worker import heartbeat

        return heartbeat(self.run, self.token, stage)

    def events(self, events: list[dict]) -> dict:
        from helpdesk.api.copilot_worker import post_events

        return post_events(self.run, self.token, events)

    def report(
        self, category: str = "question", confidence: float = 0.9, **extra
    ) -> dict:
        from helpdesk.api.copilot_worker import submit_result

        return submit_result(
            self.run, self.token, fake_investigation(category, confidence, **extra)
        )

    def fail(self, reason: str = "the sandbox did not start") -> dict:
        from helpdesk.api.copilot_worker import submit_result

        return submit_result(
            self.run, self.token, {"kind": "failure", "reason": reason}
        )


def run_fake_worker(
    category: str = "question",
    abandon: bool = False,
    ticket: str | None = None,
    change_set: dict | str | None = None,
) -> dict:
    """`bench execute` demo: claims the oldest queued run (or starts one for `ticket`) and reports `category`.

    With `abandon` it claims and stops, so the lease expiry can be watched. With
    `change_set` (an object, or its JSON) it reports that correction too, as the
    worker would for a wrong setting or damaged data, e.g.
    `{'summary': ..., 'customer_note': ..., 'changes': [{'doctype': 'Selling Settings',
    'name': 'Selling Settings', 'values': {'selling_price_list': 'Standard Selling'}}]}`.
    """
    from helpdesk.copilot.runs import AGENT, start_run

    if ticket:
        start_run(str(ticket), actor=AGENT)
    worker = FakeWorker()
    if not worker.claim():
        return {"claimed": None}
    if abandon:
        return {"claimed": worker.run, "abandoned": True}
    worker.events(
        [
            {
                "seq": 1,
                "type": "tool_call",
                "payload": {"tool": "get_error_log", "ms": 120},
            }
        ]
    )
    extra = {"change_set": frappe.parse_json(change_set)} if change_set else {}
    return {"claimed": worker.run, **worker.report(category, **extra)}


def mcp_message(
    method: str, params: dict | None = None, req_id: int | None = 1
) -> dict:
    """A JSON-RPC 2.0 message for the hub's MCP server; `req_id=None` makes it a notification."""
    message = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        message["params"] = params
    if req_id is not None:
        message["id"] = req_id
    return message


def mcp_tool_result(result: dict):
    """The JSON a tools/call result carries in its text block (or the text itself when it isn't JSON)."""
    text = result["content"][0]["text"]
    try:
        return json.loads(text)
    except ValueError:
        return text


def fake_http_request(
    test_case,
    method: str = "POST",
    body: bytes | str = b"",
    headers: dict | None = None,
):
    """Gives frappe.local a request with `method`, `body` and `headers`, put back after the test."""
    from types import SimpleNamespace

    data = body.encode() if isinstance(body, str) else body
    previous = getattr(frappe.local, "request", None)
    frappe.local.request = SimpleNamespace(
        method=method, headers=headers or {}, cookies={}, get_data=lambda *a, **k: data
    )
    test_case.addCleanup(setattr, frappe.local, "request", previous)


def restrict_tickets_to_teams(test_case):
    """Turns on "agents see only their team's tickets" (tickets without a team hidden too) for one test.

    Switched back off on cleanup: the setting is cached, so a rollback alone
    would leave later tests restricted.
    """
    values = {
        "restrict_tickets_by_agent_group": 1,
        "do_not_restrict_tickets_without_an_agent_group": 0,
    }
    frappe.db.set_single_value("HD Settings", values)
    test_case.addCleanup(
        frappe.db.set_single_value,
        "HD Settings",
        {
            "restrict_tickets_by_agent_group": 0,
            "do_not_restrict_tickets_without_an_agent_group": 1,
        },
    )


# --- Copilot fixes (Phase 1d) ---


def github_pull(
    repo: str,
    number: int,
    head_sha: str,
    body: str = "",
    title: str = "Fix the margin rate",
    draft: bool = False,
    state: str = "open",
    merged: bool = False,
    mergeable_state: str = "clean",
    author: str = "dev-login",
    base: str = "main",
) -> dict:
    """A GitHub pull request as the REST API and webhooks give it."""
    return {
        "number": number,
        "title": title,
        "body": body,
        "draft": draft,
        "state": state,
        "merged": merged,
        "merged_at": "2026-10-12T10:00:00Z" if merged else None,
        "closed_at": "2026-10-12T10:00:00Z" if state == "closed" else None,
        "html_url": f"https://github.com/{repo}/pull/{number}",
        "user": {"login": author},
        "head": {"sha": head_sha, "ref": f"fix-{number}"},
        "base": {"ref": base, "repo": {"full_name": repo}},
        "labels": [],
        "mergeable_state": mergeable_state,
        "merge_commit_sha": None,
        "node_id": f"PR_{repo}_{number}",
    }


class FakeGitHub:
    """GitHub's REST API for Copilot fixes, in memory: pull requests, their files and
    checks, labels, comments, search and the merge (which refuses a moved head, 409).

    `install(test_case)` routes helpdesk.copilot.github.request here for one test.
    """

    def __init__(self):
        self.pulls: dict = {}
        self.files: dict = {}
        self.check_runs: dict = {}
        self.statuses: dict = {}
        self.repo_settings: dict = {}
        self.comments: list = []
        self.calls: list = []
        self.search_items: list = []
        self.merge_refusal: tuple | None = None
        self.merged_with: dict | None = None
        self.reverted: list = []
        # a fine-grained personal token may not read check runs: GitHub says 403
        self.check_runs_refused = False
        # releases (Phase 7): each branch's tip, each repository's commits in order, a commit's pull requests
        self.branches: dict = {}
        self.history: dict = {}
        self.commit_pulls_of: dict = {}

    def commit(
        self,
        repo: str,
        sha: str,
        branch: str = "main",
        message: str = "Change",
        author: str = "dev-login",
        pull: int | None = None,
    ):
        """A commit on `branch`, which becomes its tip; `pull`: the merged pull request it came with."""
        self.history.setdefault(repo, []).append(
            {
                "sha": sha,
                "commit": {
                    "message": message,
                    "author": {"email": f"{author}@example.com"},
                },
                "author": {"login": author},
            }
        )
        self.branches[(repo, branch)] = sha
        if pull:
            self.commit_pulls_of.setdefault((repo, sha), []).append(pull)

    def install(self, test_case):
        patcher = patch("helpdesk.copilot.github.request", side_effect=self.request)
        patcher.start()
        test_case.addCleanup(patcher.stop)
        return self

    def add_pull(
        self, repo: str, number: int, head_sha: str, files: list | None = None, **kwargs
    ) -> dict:
        pull = github_pull(repo, number, head_sha, **kwargs)
        self.pulls[(repo, number)] = pull
        self.files[(repo, number)] = (
            files
            if files is not None
            else [
                {
                    "filename": "demo_app/margin.py",
                    "status": "modified",
                    "additions": 3,
                    "deletions": 1,
                    "patch": "+rate = 0",
                },
                {
                    "filename": "tests/test_margin.py",
                    "status": "modified",
                    "additions": 5,
                    "deletions": 0,
                    "patch": "+check",
                },
            ]
        )
        self.set_checks(head_sha, {"tests": "success"})
        return pull

    def push(self, repo: str, number: int, head_sha: str):
        self.pulls[(repo, number)]["head"]["sha"] = head_sha
        self.set_checks(head_sha, {"tests": "success"})

    def set_checks(self, sha: str, conclusions: dict, status: dict | None = None):
        """`{name: conclusion}`; a conclusion of None means still running."""
        self.check_runs[sha] = [
            {
                "name": name,
                "status": "completed" if result else "in_progress",
                "conclusion": result,
            }
            for name, result in conclusions.items()
        ]
        self.statuses[sha] = status or {"state": "pending", "total_count": 0}

    def workflow_runs(self, sha: str) -> list[dict]:
        """The check runs again, as the GitHub Actions workflow runs of `sha`."""
        return [
            dict(run, workflow_id=i, event="pull_request", created_at="2026-10-12")
            for i, run in enumerate(self.check_runs.get(sha, []))
        ]

    def labels(self, repo: str, number: int) -> list[str]:
        return [label["name"] for label in self.pulls[(repo, number)]["labels"]]

    def request(self, method, path, body=None, params=None, owner=None):
        import copy

        from helpdesk.copilot.github import GitHubError

        self.calls.append((method, path, body))
        parts = path.strip("/").split("/")
        if parts[0] == "search":
            return {"items": self.search_items}
        if parts[0] == "graphql":
            # GitHub's revert of a merged pull request: a new pull request that undoes it
            variables = body["variables"]
            original = next(
                (key, pull)
                for key, pull in self.pulls.items()
                if pull.get("node_id") == variables["id"]
            )
            repo, number = original[0][0], 100 + len(self.pulls)
            self.add_pull(
                repo, number, "r" * 40, body=variables["body"], title=variables["title"]
            )
            self.reverted.append(original[0])
            return {
                "data": {
                    "revertPullRequest": {
                        "revertPullRequest": {
                            "number": number,
                            "url": f"https://github.com/{repo}/pull/{number}",
                        }
                    }
                }
            }
        repo, rest = f"{parts[1]}/{parts[2]}", parts[3:]
        if not rest:
            return self.repo_settings.get(
                repo,
                {
                    "allow_merge_commit": True,
                    "allow_squash_merge": True,
                    "allow_rebase_merge": True,
                },
            )
        if rest[0] == "actions":
            return {"workflow_runs": self.workflow_runs((params or {})["head_sha"])}
        if rest[0] == "branches":
            sha = self.branches.get((repo, rest[1]))
            if not sha:
                raise GitHubError(404, "Branch not found")
            return {"name": rest[1], "commit": {"sha": sha}}
        if rest[0] == "compare":
            base, head = rest[1].split("...")
            shas = [c["sha"] for c in self.history.get(repo, [])]
            if base not in shas or head not in shas:
                raise GitHubError(404, "No common ancestor")
            start, end = shas.index(base), shas.index(head)
            commits = self.history[repo][start + 1 : end + 1]
            status = (
                "identical" if start == end else "ahead" if end > start else "behind"
            )
            # the files of the pull requests the commits came with; a push changes push.py
            files = []
            for commit in commits:
                numbers = self.commit_pulls_of.get((repo, commit["sha"]))
                for number in numbers or []:
                    files += self.files.get((repo, number), [])
                if not numbers:
                    files.append(
                        {"filename": "demo_app/push.py", "additions": 1, "deletions": 0}
                    )
            return {
                "status": status,
                "commits": copy.deepcopy(commits),
                "files": copy.deepcopy(files),
            }
        if rest[0] == "commits" and rest[2] == "pulls":
            return [
                copy.deepcopy(self.pulls[(repo, number)])
                for number in self.commit_pulls_of.get((repo, rest[1]), [])
            ]
        if rest[0] == "commits":
            sha = rest[1]
            if rest[2] == "check-runs":
                if self.check_runs_refused:
                    raise GitHubError(
                        403, "Resource not accessible by personal access token"
                    )
                return {"check_runs": self.check_runs.get(sha, [])}
            return self.statuses.get(sha, {"state": "pending", "total_count": 0})
        number = int(rest[1])
        pull = self.pulls.get((repo, number))
        if not pull:
            raise GitHubError(404, "Not Found")
        if rest[0] == "pulls" and len(rest) == 2:
            return copy.deepcopy(pull)
        if rest[0] == "pulls" and rest[2] == "files":
            return (
                self.files[(repo, number)]
                if int((params or {}).get("page", 1)) == 1
                else []
            )
        if rest[0] == "pulls" and rest[2] == "merge":
            if self.merge_refusal:
                raise GitHubError(*self.merge_refusal)
            if body.get("sha") != pull["head"]["sha"]:
                raise GitHubError(
                    409, "Head branch was modified. Review and try the merge again."
                )
            pull.update(
                state="closed",
                merged=True,
                merged_at="2026-10-12T10:00:00Z",
                merge_commit_sha="m" + body["sha"],
            )
            self.merged_with = body
            return {"sha": pull["merge_commit_sha"], "merged": True}
        if rest[0] == "issues" and rest[2] == "labels":
            if method == "POST":
                pull["labels"] += [{"name": name} for name in body["labels"]]
                return []
            name = rest[3]
            if name not in self.labels(repo, number):
                raise GitHubError(404, "Label does not exist")
            pull["labels"] = [
                label for label in pull["labels"] if label["name"] != name
            ]
            return {}
        if rest[0] == "issues" and rest[2] == "comments":
            self.comments.append((repo, number, body["body"]))
            return {"id": len(self.comments)}
        raise GitHubError(404, f"no fake route for {method} {path}")


def make_hd_pull_request(
    task: str,
    repo: str,
    number: int,
    head_sha: str,
    state: str = "Open",
    link_kind: str = "Closes",
):
    """An HD Pull Request row as the GitHub sync makes it, linked to `task`."""
    return frappe.get_doc(
        {
            "doctype": "HD Pull Request",
            "repo": repo,
            "number": number,
            "task": task,
            "link_kind": link_kind,
            "state": state,
            "title": "Fix the margin rate",
            "url": f"https://github.com/{repo}/pull/{number}",
            "head_sha": head_sha,
            "base_branch": "main",
        }
    ).insert(ignore_permissions=True)


def make_started_task(
    project: str,
    subject: str,
    assignee: str,
    status: str = "Working",
    due=None,
    **values,
) -> str:
    """Creates a Task in `project` assigned to `assignee`, due on `due`, and puts it in
    `status` (Working, Pending Review, On Hold…) with any other `values` (e.g.
    escalation_level) straight in the database; returns its name. For In progress tests."""
    task = make_task(project, subject, due).name
    make_assignment("Task", task, assignee)
    frappe.db.set_value("Task", task, {"status": status, **values})
    return task


def record_status_change(task: str, old: str, new: str, at) -> None:
    """Writes a Version row saying `task` moved from `old` to `new` at `at`, as the
    task form's history would, so a task's status age can be read from it."""
    version = frappe.get_doc(
        {
            "doctype": "Version",
            "ref_doctype": "Task",
            "docname": task,
            "data": frappe.as_json({"changed": [["status", old, new]]}),
        }
    ).insert(ignore_permissions=True)
    frappe.db.set_value("Version", version.name, "creation", at, update_modified=False)


def get_in_progress_as(user: str, **filters) -> dict:
    """The In progress page's answer (helpdesk.api.in_progress.get_in_progress) for `user`."""
    return call_as_user(user, "helpdesk.api.in_progress.get_in_progress", **filters)


# --- Copilot deploys through Press (Phase 2) ---


class FakePress:
    """TBO's Press for Copilot deploys, in memory: one bench with its apps and sites,
    the deploys asked for and the site updates they make. `finish(status)` ends them.

    `install(test_case)` routes helpdesk.copilot.press.call here for one test.
    """

    def __init__(
        self,
        group: str = "bench-1",
        sites: tuple = ("site1.example.com",),
        app: str = "demo_app",
        current: str = "o" * 40,
        next_hash: str | None = None,
    ):
        self.group = group
        self.apps = [
            {
                "app": app,
                "source": "SRC-1",
                "release": "REL-1",
                "hash": current,
                "next_release": "REL-2",
                "next_hash": next_hash or current,
                "branch": "main",
            }
        ]
        self.sites = [
            {"name": site, "server": "f1.example.com", "bench": f"{group}-old"}
            for site in sites
        ]
        self.deploy_in_progress = False
        self.deploys: list = []
        self.fetched: list = []
        self.site_updates: list = []
        self.builds: list = []
        self.on_fetch = None
        # a PressError deploy_and_update raises instead of deploying (Press's one-deployment guard)
        self.refusal = None

    @staticmethod
    def _as_press(app: dict) -> dict:
        """An app as TBO's Press shows it in deploy_information (release_group.get_app_updates):
        the running commit as `current_hash`, a newer one only as a release."""
        current, following = app.get("hash"), app.get("next_hash") or app.get("hash")
        update = bool(following) and following != current
        return {
            "app": app["app"],
            "name": app["app"],
            "source": app.get("source"),
            "repository_url": app.get("repository_url"),
            "branch": app.get("branch"),
            "current_branch": app.get("branch"),
            "current_hash": current,
            "current_release": app.get("release"),
            "next_release": app.get("next_release") if update else app.get("release"),
            "releases": [
                {"name": app.get("next_release"), "hash": following, "is_yanked": False}
            ]
            if update
            else [],
            "update_available": update,
        }

    def install(self, test_case):
        patcher = patch("helpdesk.copilot.press.call", side_effect=self.call)
        patcher.start()
        test_case.addCleanup(patcher.stop)
        return self

    def fail_build(self):
        """The bench's newest build fails: Press then updates no site."""
        self.builds[0]["status"] = "Failure"
        self.site_updates.clear()

    def finish(self, status: str = "Success"):
        for build in self.builds:
            build["status"] = "Success"
        for update in self.site_updates:
            update["status"] = status
        if status == "Success":
            self.apps[0]["hash"] = self.apps[0]["next_hash"]

    def call(self, method, **args):
        import copy

        from helpdesk.copilot.press import PressError

        name = method.rsplit(".", 1)[-1]
        if name == "deploy_information":
            return {
                "apps": [self._as_press(app) for app in self.apps],
                "sites": copy.deepcopy(self.sites),
                "deploy_in_progress": self.deploy_in_progress,
                "has_running_release_pipeline": False,
            }
        if name == "fetch_latest_app_update":
            self.fetched.append(args["app"])
            if self.on_fetch:
                self.on_fetch()
            return None
        if name == "deploy_and_update":
            if self.refusal:
                raise self.refusal
            self.deploys.append(copy.deepcopy(args))
            self.builds.insert(
                0,
                {
                    "name": f"DCB-{len(self.deploys)}",
                    "group": self.group,
                    "status": "Running",
                    "creation": str(now_datetime()),
                },
            )
            for site in args["sites"]:
                self.site_updates.insert(
                    0,
                    {
                        "name": f"SU-{len(self.site_updates) + 1}",
                        "site": site["name"],
                        "status": "Running",
                        "creation": str(now_datetime()),
                        "site_backup": f"BKP-{len(self.site_updates) + 1}",
                    },
                )
            return f"DC-{len(self.deploys)}"
        if name == "get_list" and args.get("doctype") == "Site Update":
            # by name, by site, or what is still at work on the team (build_line.press_busy);
            # the tests' clock is not Press's, so times are not compared
            return [
                dict(update)
                for update in self.site_updates
                if press_filters_keep(update, args["filters"], skip=("creation",))
            ]
        if name == "get_list" and args.get("doctype") == "Deploy Candidate Build":
            return [
                dict(build)
                for build in self.builds
                if press_filters_keep(build, args["filters"], skip=("creation",))
            ]
        raise PressError(404, f"no fake route for {method}")


def site_tool_replies(replies: dict):
    """A patched MCPClient whose call_tool answers each customer-site tool with `replies[tool]` (JSON), or an error.

    A reply may be a function of the call's arguments; raising LookupError refuses that call.
    """
    import json as _json

    def refused(text):
        return {"content": [{"type": "text", "text": text}], "isError": True}

    def call_tool(tool, arguments=None, session_id=None):
        if tool not in replies:
            return refused(f"{tool} refused")
        value = replies[tool]
        if callable(value):
            try:
                value = value(arguments or {})
            except LookupError as e:
                return refused(str(e))
        return {"content": [{"type": "text", "text": _json.dumps(value)}]}

    return call_tool


class FakeErrorSite:
    """A customer site's Error Log as Copilot's error watch reads it through the connector:
    `get_deploy_status` (the top signatures by count since a time) and `get_error_log` (samples,
    newest first, filtered by method). Other tools are refused.

    `install(test_case)` routes helpdesk.mcp_client.MCPClient here for one test.
    """

    def __init__(self):
        self.errors: list[dict] = []
        self.calls: list = []
        self.down = False  # the site does not answer

    def install(self, test_case):
        patcher = patch("helpdesk.mcp_client.MCPClient")
        mocked = patcher.start()
        test_case.addCleanup(patcher.stop)
        mocked.return_value.call_tool.side_effect = self.call_tool
        return self

    def error(
        self,
        method: str,
        last_line: str,
        app: str = "alpha_trading",
        times: int = 1,
        owner: str = "ali@alpha.example.com",
        document: str = "",
        at=None,
    ):
        """`times` error logs ending in `last_line`, raised in `app` by `method`."""
        doctype, _sep, name = document.partition("/")
        for _n in range(times):
            self.errors.append(
                {
                    "name": frappe.generate_hash(length=10),
                    "method": method,
                    "error": "Traceback (most recent call last):\n"
                    f'  File "apps/{app}/{app}/module.py", line 10, in run\n{last_line}',
                    "app": app,
                    "top_frames": [f'{app}/{app}/module.py", line 10, in run'],
                    "creation": str(at or now_datetime()),
                    "owner": owner,
                    "reference_doctype": doctype or None,
                    "reference_name": name or None,
                }
            )

    def call_tool(self, tool, arguments=None, session_id=None):
        from frappe.utils import get_datetime

        from helpdesk.copilot.verify import signature

        args = arguments or {}
        self.calls.append((tool, args))
        if self.down:
            return {"content": [{"type": "text", "text": "site down"}], "isError": True}
        since = get_datetime(args["since"]) if args.get("since") else None
        rows = [
            e for e in self.errors if not since or get_datetime(e["creation"]) >= since
        ]
        if tool == "get_deploy_status":
            counts: dict = {}
            for row in rows:
                counts[signature(row)] = counts.get(signature(row), 0) + 1
            value = {
                "since": args.get("since"),
                "errors": {
                    "count": len(rows),
                    "top": [
                        {"signature": key, "count": count}
                        for key, count in sorted(counts.items(), key=lambda kv: -kv[1])[
                            :10
                        ]
                    ],
                },
            }
        elif tool == "get_error_log":
            if args.get("method"):
                rows = [e for e in rows if args["method"] in e["method"]]
            value = list(reversed(rows))[: int(args.get("limit") or 20)]
        else:
            return {
                "content": [{"type": "text", "text": f"{tool} refused"}],
                "isError": True,
            }
        return {"content": [{"type": "text", "text": json.dumps(value, default=str)}]}


class FakeCustomerSite:
    """The customer's site as Copilot's corrections reach it, in memory: its records,
    `check_change` and `apply_change`, and its guard on the hub's signed approval
    (the connection's approval key, the record, its exact values).

    `install(test_case)` routes helpdesk.mcp_client.MCPClient here for one test.
    """

    def __init__(self, key: str = "site-approval-key", environment: str = "Production"):
        self.key = key
        self.environment = environment
        self.records: dict = {}
        self.problems: dict = {}  # (doctype, name) -> what the site's check says
        self.refusals: dict = {}  # (doctype, name) -> why the site refuses to apply
        self.created: list = []
        self.approvals: list = []
        self.calls: list = []
        # other tools the site answers (the deploy's check): {tool: reply or function of the arguments}
        self.replies: dict = {}

    def install(self, test_case):
        patcher = patch("helpdesk.mcp_client.MCPClient")
        mocked = patcher.start()
        test_case.addCleanup(patcher.stop)
        mocked.return_value.call_tool.side_effect = self.call_tool
        return self

    def add(self, doctype: str, name: str, values: dict, docstatus: int = 0, rows=None):
        self.records[(doctype, name)] = {
            "values": dict(values),
            "rows": {row: dict(v) for row, v in (rows or {}).items()},
            "docstatus": docstatus,
        }

    def value(self, doctype: str, name: str, field: str):
        return self.records[(doctype, name)]["values"].get(field)

    def call_tool(self, tool, arguments=None, ticket_id=None, session_id=None):
        import json as _json

        self.calls.append((tool, arguments))
        if tool in self.replies:
            reply = self.replies[tool]
            reply = reply(arguments or {}) if callable(reply) else reply
            return {
                "content": [{"type": "text", "text": _json.dumps(reply, default=str)}]
            }
        try:
            result = getattr(self, tool)(**(arguments or {}))
        except LookupError as e:
            return {
                "content": [{"type": "text", "text": f"Error executing {tool}: {e}"}],
                "isError": True,
            }
        return {"content": [{"type": "text", "text": _json.dumps(result, default=str)}]}

    def _current(self, change: dict) -> dict:
        record = self.records[(change["doctype"], change.get("name") or "")]
        return {
            "values": {f: record["values"].get(f) for f in change.get("values") or {}},
            "rows": {
                row["name"]: {
                    f: record["rows"].get(row["name"], {}).get(f)
                    for f in row.get("values") or {}
                }
                for row in change.get("rows") or []
            },
        }

    def check_change(self, change: dict):
        key = (change["doctype"], change.get("name") or "")
        if (change.get("action") or "update") == "create":
            return {
                "ok": True,
                "problems": [],
                "current": {},
                "docstatus": 0,
                "environment": self.environment,
            }
        if key not in self.records:
            raise LookupError(f"{key[0]} {key[1]} not found")
        problems = [self.problems[key]] if key in self.problems else []
        return {
            "ok": not problems,
            "problems": problems,
            "current": self._current(change),
            "docstatus": self.records[key]["docstatus"],
            "environment": self.environment,
        }

    def _guard(self, change: dict, expect, token):
        import base64
        import hashlib
        import hmac
        import json as _json
        import time

        from helpdesk.copilot.approval_key import change_digest

        if not token:
            if self.environment == "Production":
                raise LookupError(
                    "On a Production site every write from TBO Support needs its signed approval."
                )
            return {}
        body, _sep, signature = token.partition(".")
        expected = (
            base64.urlsafe_b64encode(
                hmac.new(self.key.encode(), body.encode(), hashlib.sha256).digest()
            )
            .decode()
            .rstrip("=")
        )
        if signature != expected:
            raise LookupError("The approval's signature is not valid.")
        payload = _json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if payload["exp"] < time.time():
            raise LookupError("The approval has expired.")
        wanted = (
            change.get("item"),
            change["doctype"],
            change.get("name") or "",
            change.get("action") or "update",
            change_digest(change, expect),
        )
        if not any(
            (
                r.get("item"),
                r["doctype"],
                r.get("name") or "",
                r["action"],
                r.get("digest"),
            )
            == wanted
            for r in payload["records"]
        ):
            raise LookupError("The approval does not cover this record and its values.")
        self.approvals.append(payload)
        return payload

    def apply_change(self, change: dict, expect=None, approval=None):
        self._guard(change, expect, approval)
        key = (change["doctype"], change.get("name") or "")
        if key in self.refusals:
            raise LookupError(self.refusals[key])
        if (change.get("action") or "update") == "create":
            name = f"{change['doctype']}-NEW-{len(self.created) + 1}"
            self.created.append((change["doctype"], name, change.get("values")))
            return {
                "status": "applied",
                "doctype": change["doctype"],
                "name": name,
                "old": {},
                "new": {"values": change.get("values")},
            }
        before = self._current(change)
        if before != {
            "values": (expect or {}).get("values") or {},
            "rows": (expect or {}).get("rows") or {},
        }:
            raise LookupError(
                f"{key[0]} {key[1]} changed since it was checked; it was left as it is."
            )
        record = self.records[key]
        record["values"].update(change.get("values") or {})
        for row in change.get("rows") or []:
            record["rows"].setdefault(row["name"], {}).update(row.get("values") or {})
        return {
            "status": "applied",
            "doctype": key[0],
            "name": key[1],
            "old": before,
            "new": self._current(change),
        }


def make_credentials(
    project: str,
    platform: str = "Facebook",
    username: str = "brand@client.example",
    password: str = "s3cret-Pass!",
    user: str = "Administrator",
) -> dict:
    """Records one login the client handed over on `project`, through the credentials
    API as `user`, and returns the saved handover (without passwords)."""
    from helpdesk.api.client_credentials import save_handover

    return run_as_user(
        user,
        lambda: save_handover(
            project,
            handed_over_by="Client Owner",
            items=[{"platform": platform, "username": username, "password": password}],
        ),
    )


def make_access_entry(
    project: str,
    label: str = "Backend repository",
    kind: str = "Git repository",
    password: str | None = None,
    user: str = "Administrator",
    **values,
) -> dict:
    """Adds one access entry (repository, URL, login...) to `project` through the
    project access API as `user`, and returns it as the page sees it (no password)."""
    from helpdesk.api.project_access import save_access_entry

    entry = {"label": label, "kind": kind, "password": password, **values}
    return run_as_user(user, lambda: save_access_entry(project, entry))


def make_accepted_proposal(**values) -> dict:
    """What the ERP site's accepted strategy proposal endpoint answers (the contract
    helpdesk.api.proposals.accepted_proposal reads), with `values` overriding."""
    return {
        "proposal": "PROP-2026-00042",
        "lead": "CRM-LEAD-42",
        "customer": "Malabar Spices",
        "tbo_lead_type": "Digital Marketing",
        "tbo_department": "Digital",
        "start": "2026-11-02",
        "end": "2027-04-30",
        "project_name": "Malabar Spices - Digital Marketing",
        "deliverables": "12 posts a month, 4 reels",
        "hub_project": None,
        **values,
    }


def enable_meta(app_id: str = "123456", app_secret: str = "app-secret"):
    """Turns on Meta publishing with a fake app (HD Meta Settings), for tests that mock Graph."""
    settings = frappe.get_doc("HD Meta Settings")
    settings.update({"enabled": 1, "app_id": app_id, "app_secret": app_secret})
    settings.save(ignore_permissions=True)
    frappe.clear_cache(doctype="HD Meta Settings")


def make_meta_connection(project: str, instagram: bool = True, **values):
    """Creates a Connected HD Meta Connection for `project` with a Page (and, unless
    `instagram` is False, an Instagram account) and fake tokens."""
    return frappe.get_doc(
        {
            "doctype": "HD Meta Connection",
            "project": project,
            "status": "Connected",
            "facebook_page_id": "page-1",
            "facebook_page_name": "Client Page",
            "page_access_token": "page-token",
            "instagram_user_id": "ig-1" if instagram else None,
            "instagram_username": "client_ig" if instagram else None,
            **values,
        }
    ).insert(ignore_permissions=True)


def make_approved_post(title: str, customer: str, status: str = "Approved", **values):
    """Creates an HD Content Post in a status the client has approved, due in two hours,
    with a caption and hashtags (the customer gets a content project)."""
    from frappe.utils import add_to_date

    return make_content_post(
        title,
        customer,
        status=status,
        publish_on=add_to_date(now_datetime(), hours=2),
        caption="<p>Fresh <b>Monday</b> offer</p>",
        hashtags="#sale, summer",
        **values,
    )


def enable_meta_ads():
    """Switches on Enable Ads in HD Meta Settings (after enable_meta)."""
    frappe.db.set_single_value("HD Meta Settings", "ads_enabled", 1)
    frappe.clear_cache(doctype="HD Meta Settings")


def make_ads_connection(project: str, **values):
    """A Connected HD Meta Connection that may run ads: an Active INR ad account, a user
    token, and a monthly cap of 10,000 unless `monthly_ad_cap` is given."""
    return make_meta_connection(
        project,
        ads_allowed=1,
        user_access_token="user-token",
        ad_account_id="act_100",
        ad_account_name="Client Ads",
        ad_account_currency="INR",
        ad_account_status="Active",
        monthly_ad_cap=10000,
        **values,
    )


def enable_meta_insights():
    """Switches on Enable Reach Reports in HD Meta Settings (after enable_meta)."""
    frappe.db.set_single_value("HD Meta Settings", "insights_enabled", 1)
    frappe.clear_cache(doctype="HD Meta Settings")


def enable_meta_messages():
    """Switches on Enable Message Counts in HD Meta Settings (after enable_meta_insights)."""
    frappe.db.set_single_value("HD Meta Settings", "messages_enabled", 1)
    frappe.clear_cache(doctype="HD Meta Settings")


def make_insights_connection(project: str, **values):
    """A Connected HD Meta Connection whose client allowed the insights permissions."""
    return make_meta_connection(project, insights_allowed=1, **values)


def make_daily_insight(project: str, platform: str, day, **values):
    """One day of reach numbers (HD Meta Daily Insight) for `project` on `platform`."""
    return frappe.get_doc(
        {
            "doctype": "HD Meta Daily Insight",
            "project": project,
            "platform": platform,
            "day": day,
            **values,
        }
    ).insert(ignore_permissions=True)


def make_post_insight(project: str, platform: str, media_id: str, posted_on, **values):
    """One post and its numbers (HD Meta Post Insight) for `project` on `platform`."""
    return frappe.get_doc(
        {
            "doctype": "HD Meta Post Insight",
            "project": project,
            "platform": platform,
            "media_id": media_id,
            "posted_on": posted_on,
            **values,
        }
    ).insert(ignore_permissions=True)


def insights_graph_routes(day, **overrides) -> dict:
    """FakeGraph routes for one insights sync of a Page ("page-1") and its Instagram
    account ("ig-1") whose only day is `day`: daily numbers, one Facebook photo post
    ("page-1_555"), one Instagram Reel ("ig-media-9") and follower totals."""
    from frappe.utils import add_days

    end = f"{add_days(day, 1)}T08:00:00+0000"

    def series(name, value):
        return {
            "name": name,
            "period": "day",
            "values": [{"value": value, "end_time": end}],
        }

    def lifetime(name, value):
        return {"name": name, "period": "lifetime", "values": [{"value": value}]}

    def total(name, value):
        return {"name": name, "period": "day", "total_value": {"value": value}}

    return {
        "GET page-1/insights": {
            "data": [
                series("page_total_media_view_unique", 1200),
                series("page_media_view", 3000),
                series("page_post_engagements", 150),
                series("page_daily_follows_unique", 12),
                series("page_daily_unfollows_unique", 2),
                series("page_views_total", 90),
                series("page_total_actions", 7),
            ]
        },
        "GET page-1/published_posts": {
            "data": [
                {
                    "id": "page-1_555",
                    "message": "Monday offer",
                    "created_time": f"{day}T04:30:00+0000",
                    "permalink_url": "https://facebook.com/post/555",
                    "full_picture": "https://cdn.example/555.jpg",
                    "attachments": {"data": [{"media_type": "photo"}]},
                    "shares": {"count": 4},
                    "comments": {"summary": {"total_count": 6}},
                }
            ]
        },
        "GET page-1_555/insights": {
            "data": [
                lifetime("post_total_media_view_unique", 800),
                lifetime("post_media_view", 1100),
                lifetime("post_clicks", 30),
                lifetime("post_reactions_by_type_total", {"like": 40, "love": 10}),
            ]
        },
        "GET ig-1/insights": {
            "data": [
                total("reach", 2500),
                total("views", 6000),
                total("accounts_engaged", 300),
                total("total_interactions", 420),
                total("profile_views", 75),
                total("website_clicks", 18),
                {
                    "name": "follows_and_unfollows",
                    "total_value": {
                        "breakdowns": [
                            {
                                "dimension_keys": ["follow_type"],
                                "results": [
                                    {"dimension_values": ["FOLLOWER"], "value": 25},
                                    {"dimension_values": ["NON_FOLLOWER"], "value": 5},
                                ],
                            }
                        ]
                    },
                },
            ]
        },
        "GET ig-1/media": {
            "data": [
                {
                    "id": "ig-media-9",
                    "caption": "Reel of the week",
                    "media_type": "VIDEO",
                    "media_product_type": "REELS",
                    "permalink": "https://instagram.com/reel/9",
                    "timestamp": f"{day}T06:00:00+0000",
                    "thumbnail_url": "https://cdn.example/9.jpg",
                }
            ]
        },
        "GET ig-media-9/insights": {
            "data": [
                lifetime("reach", 1900),
                lifetime("views", 4200),
                lifetime("likes", 210),
                lifetime("comments", 14),
                lifetime("shares", 9),
                lifetime("saved", 21),
                lifetime("total_interactions", 254),
            ]
        },
        "GET ig-1/stories": {"data": []},
        "GET page-1": {"id": "page-1", "followers_count": 5400},
        "GET ig-1": {"id": "ig-1", "followers_count": 8100},
        **overrides,
    }


def publish_post_on_meta(post: str, *targets: str, link: str | None = None):
    """Marks a content post Published on these targets (default Facebook), the way the
    publisher leaves it: a Published row per target with its Meta post id."""
    ids = {"Facebook": "page-1_555", "Instagram": "ig-media-9"}
    doc = frappe.get_doc("HD Content Post", post)
    for target in targets or ("Facebook",):
        doc.append(
            "meta_publishes",
            {
                "target": target,
                "status": "Published",
                "publish_kind": "Image",
                "meta_post_id": ids[target],
                "permalink": f"https://example.com/{target.lower()}",
                "link": link,
            },
        )
    doc.status = "Published"
    doc.published_url = "https://example.com/facebook"
    doc.save(ignore_permissions=True)
    return doc


def boost_values(**overrides) -> dict:
    """What the Boost dialog sends: Facebook, more reach, 500 a day for 5 days from today,
    Kerala's region and ages 18 to 55."""
    from frappe.utils import add_days, today

    return {
        "target": "Facebook",
        "goal": "More reach",
        "budget_type": "Per day",
        "budget_amount": 500,
        "start_date": today(),
        "end_date": add_days(today(), 4),
        "audience": {
            "locations": [{"type": "region", "key": "1234", "name": "Kerala"}],
            "age_min": 18,
            "age_max": 55,
            "interests": [],
            "advantage_audience": True,
        },
        **overrides,
    }


def make_spent_boost(project: str, post: str, start, end, spend: float, **values):
    """An HD Meta Boost of `post` that ran from `start` to `end` and spent `spend`
    (Completed, INR unless `values` say otherwise). A boost can't be made with past
    dates, so it is made for today and its dates and numbers are set after."""
    from frappe.utils import today

    boost = frappe.get_doc(
        {
            "doctype": "HD Meta Boost",
            "project": project,
            "customer": frappe.db.get_value("Project", project, "customer"),
            "post": post,
            "target": "Facebook",
            "goal": "More reach",
            "budget_type": "Total",
            "budget_amount": spend,
            "start_date": today(),
            "end_date": today(),
        }
    ).insert(ignore_permissions=True)
    boost.db_set(
        {
            "start_date": start,
            "end_date": end,
            "spend": spend,
            "status": "Completed",
            "currency": "INR",
            **values,
        }
    )
    return boost


def ads_graph_routes(**overrides) -> dict:
    """FakeGraph routes for a boost that Meta accepts and that then shows its numbers."""
    return {
        "POST act_100/campaigns": {"id": "c-100"},
        "POST act_100/adsets": {"id": "s-200"},
        "POST act_100/ads": {"id": "a-300"},
        "POST c-100": {"success": True},
        "POST s-200": {"success": True},
        "POST a-300": {"success": True},
        "GET a-300": {"effective_status": "ACTIVE"},
        "GET a-300/insights": {
            "data": [
                {
                    "spend": "120.50",
                    "reach": "4000",
                    "impressions": "5200",
                    "clicks": "80",
                    "actions": [{"action_type": "post_engagement", "value": "60"}],
                }
            ]
        },
        **overrides,
    }


class FakeGraph:
    """Stands in for Meta's Graph API: patch `requests` in the graph client with `patch()`.

    `routes` maps "METHOD path-suffix" (for example "POST ig-1/media") to a dict, a list of
    dicts (one per call, the last repeats), a function of the call's params that returns
    one, or an exception to raise. Every call is kept in
    `calls` as (method, path, params), without the access token."""

    def __init__(self, routes: dict | None = None):
        self.routes = routes or {}
        self.calls: list[tuple[str, str, dict]] = []

    def handle(self, method: str, url: str, params: dict):
        # drop the host and the version: ".../v25.0/ig-1/media" -> "ig-1/media"
        path = url.split("graph.facebook.com/", 1)[-1].split("/", 1)[-1]
        params = {
            k: v
            for k, v in params.items()
            if k not in ("access_token", "appsecret_proof")
        }
        self.calls.append((method, path, params))
        route = next(
            (
                v
                for k, v in self.routes.items()
                if k.split(" ", 1)[0] == method and path.endswith(k.split(" ", 1)[1])
            ),
            {},
        )
        if isinstance(route, list):
            route = route.pop(0) if len(route) > 1 else route[0]
        if callable(route):
            route = route(params)
        if isinstance(route, Exception):
            raise route
        status = route.get("_status", 200)
        return FakeGraphResponse(route, status)

    def patch(self):
        return patch.multiple(
            "helpdesk.integrations.meta.graph.requests",
            get=lambda url, params=None, timeout=None: self.handle(
                "GET", url, params or {}
            ),
            post=lambda url, data=None, timeout=None: self.handle(
                "POST", url, data or {}
            ),
        )

    def paths(self, method: str | None = None) -> list[str]:
        return [p for m, p, _ in self.calls if method in (None, m)]


class FakeGraphResponse:
    """The bit of a requests response the Graph client reads."""

    def __init__(self, body: dict, status: int = 200):
        self.body = body
        self.status_code = status
        self.ok = status < 400

    def json(self):
        return self.body


def enable_postiz(api_key: str = "postiz-key"):
    """Turns on Postiz publishing with a fake key (HD Postiz Settings), for tests that
    mock Postiz with FakePostiz."""
    settings = frappe.get_doc("HD Postiz Settings")
    settings.update(
        {
            "enabled": 1,
            "base_url": "https://postiz.example/api/public/v1",
            "api_key": api_key,
        }
    )
    settings.save(ignore_permissions=True)
    frappe.clear_cache(doctype="HD Postiz Settings")


def make_postiz_channel(
    project: str,
    platform: str = "LinkedIn Page",
    integration_id: str = "int-1",
    **values,
):
    """Creates a Connected HD Postiz Channel of `project` for one Postiz channel id."""
    return frappe.get_doc(
        {
            "doctype": "HD Postiz Channel",
            "project": project,
            "platform": platform,
            "postiz_integration_id": integration_id,
            "display_name": f"Client {platform}",
            "profile": "client-co",
            "status": "Connected",
            **values,
        }
    ).insert(ignore_permissions=True)


class FakePostiz:
    """Stands in for Postiz's public API: patch `requests` in the Postiz client with
    `patch()`.

    `routes` maps "METHOD path-prefix" (for example "POST posts", "GET media/") to the
    answer: a dict or list, a function of the call's keyword arguments that returns one,
    an exception to raise, or `FakePostiz.each(a, b, ...)` for one answer per call (the
    last repeats). A dict may carry `_status`. The longest matching prefix wins. Every call
    is kept in `calls` as (method, path, kwargs); `headers` keeps the headers sent."""

    class each:
        def __init__(self, *answers):
            self.answers = list(answers)

        def next(self):
            return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def __init__(self, routes: dict | None = None):
        self.routes = {
            "GET media/": {"status": "ready"},
            "POST upload": {
                "id": "m1",
                "path": "https://postiz.example/uploads/m1.jpg",
            },
            "POST posts": [{"postId": "pz-1", "integration": "int-1"}],
            "GET posts": {"posts": []},
            **(routes or {}),
        }
        self.calls: list[tuple[str, str, dict]] = []
        self.headers: list[dict] = []

    def handle(self, method: str, url: str, headers=None, timeout=None, **kwargs):
        path = url.split("/api/public/v1/", 1)[-1]
        self.calls.append((method, path, kwargs))
        self.headers.append(headers or {})
        route = next(
            (
                v
                for k, v in sorted(self.routes.items(), key=lambda kv: -len(kv[0]))
                if k.split(" ", 1)[0] == method and path.startswith(k.split(" ", 1)[1])
            ),
            {},
        )
        if isinstance(route, FakePostiz.each):
            route = route.next()
        if callable(route):
            route = route(kwargs)
        if isinstance(route, Exception):
            raise route
        status = route.get("_status", 200) if isinstance(route, dict) else 200
        return FakePostizResponse(route, status)

    def patch(self):
        return patch(
            "helpdesk.integrations.postiz.client.requests.request",
            side_effect=self.handle,
        )

    def paths(self, method: str | None = None) -> list[str]:
        return [p for m, p, _ in self.calls if method in (None, m)]

    def sent(self, method: str, path: str) -> list[dict]:
        """The JSON bodies sent to this method and path."""
        return [k.get("json") for m, p, k in self.calls if m == method and p == path]


class FakePostizResponse:
    """The bit of a requests response the Postiz client reads."""

    def __init__(self, body, status: int = 200):
        self.body = body
        self.status_code = status
        self.ok = status < 400
        self.content = b"{}"

    def json(self):
        return self.body


def attach_media(post: str, file_name: str):
    """Attaches a real small image (by the file name's extension) or, for .mp4 and .mov,
    a few placeholder bytes to a content post as a private file."""
    ext = file_name.rsplit(".", 1)[-1].lower()
    content = (
        make_image_bytes({"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG"}.get(ext, "WEBP"))
        if ext in ("jpg", "jpeg", "png", "webp")
        else b"video-bytes"
    )
    return frappe.get_doc(
        {
            "doctype": "File",
            "file_name": file_name,
            "attached_to_doctype": "HD Content Post",
            "attached_to_name": post,
            "is_private": 1,
            "content": content,
        }
    ).insert(ignore_permissions=True)


def queue_call(item: str, lead: str = "LEAD-1", **fields) -> dict:
    """One call of TBO Smart's get_my_calls queue (pending, scheduled or overdue)."""
    return {
        "item": item,
        "batch": "CB-261030-0001",
        "slot": "Morning",
        "lead": lead,
        "priority": 3,
        "reason": "Never called",
        "is_repeat": 0,
        "retry_at": None,
        "attempts": 0,
        "batch_ends_at": "2026-10-30 13:00:00",
        "summary": {
            "name": lead,
            "lead_name": f"Lead {lead}",
            "company_name": "Bright Co",
            "industry": "Retail",
            "district": "Kozhikode",
            "phone": "9847012345",
            "stage": "New Lead",
            "temperature": None,
            "last_note": None,
            "next_step": None,
            "wrong_number": 0,
        },
        **fields,
    }


def lead_number(number: str, **fields) -> dict:
    """One contact number of a lead, as TBO Smart's get_lead and add_lead_number list it
    (an Active Mobile unless `fields` say otherwise)."""
    return {
        "id": f"n-{number}",
        "number": number,
        "e164": None,
        "label": "Mobile",
        "person": "",
        "designation": "",
        "is_primary": 0,
        "status": "Active",
        "note": "",
        "source": "Manual",
        **fields,
    }


def my_calls(
    pending: tuple[dict, ...] = (),
    overdue: tuple[dict, ...] = (),
    called: int = 0,
    enabled: bool = True,
    batch_fields: dict | None = None,
    **fields,
) -> dict:
    """A get_my_calls answer: a Morning batch of `called` + the pending calls, with
    `overdue` after it and the next batch refused until the pending ones are done
    (`batch_fields` add to the batch, e.g. campaign_product)."""
    size = called + len(pending)
    return {
        "enabled": enabled,
        "date": "2026-10-30",
        "batch": {
            "name": "CB-261030-0001",
            "slot": "Morning",
            "department": "GrowthX",
            "starts_at": "2026-10-30 10:00:00",
            "ends_at": "2026-10-30 13:00:00",
            "seconds_left": 5400,
            "batches": ["CB-261030-0001"],
            **(batch_fields or {}),
        },
        "counts": {
            "size": size,
            "called": called,
            "connected": 0,
            "pending": len(pending),
            "scheduled": 0,
            "overdue": len(overdue),
        },
        "today": {"size": size, "called": called, "connected": 0},
        "pending": list(pending),
        "scheduled": [],
        "overdue": list(overdue),
        "can_call": False,
        "next_batch": {
            "allowed": False,
            "reason": "Finish the calls still waiting first.",
        },
        "next_slot": None,
        **fields,
    }


def call_batches_report(people: list[dict]) -> dict:
    """A get_call_batches_report answer for `people` ({user, user_name, size, called,
    connected, overdue}) with the totals."""
    keys = ("size", "called", "connected", "overdue")
    return {
        "date": "2026-10-26",
        "people": [{"department": "GrowthX", "batches": [], **p} for p in people],
        "totals": {key: sum(p[key] for p in people) for key in keys},
    }


def call_plans(**department) -> dict:
    """A get_call_plans answer: GrowthX with Morning and Afternoon slots of 50, the products
    PhoebiX and BillaX, and Shahana planned for PhoebiX (50 + 50), plus any `department`
    keys."""
    return {
        "date": "2026-11-05",
        "departments": [
            {
                "department": "GrowthX",
                "slots": [
                    {
                        "label": "Morning",
                        "start_time": "10:00",
                        "end_time": "13:00",
                        "size": 50,
                    },
                    {
                        "label": "Afternoon",
                        "start_time": "14:00",
                        "end_time": "18:00",
                        "size": 50,
                    },
                ],
                "products": [
                    {"product_name": "PhoebiX", "intro_line": "Solar ERP"},
                    {"product_name": "BillaX", "intro_line": "Billing"},
                ],
                "campaign_product": None,
                "pull_unassigned": 1,
                "unassigned": {"PhoebiX": 140, "": 12},
                "members": [
                    {
                        "user": "shahana@tbo.example",
                        "full_name": "Shahana V K",
                        "product": "PhoebiX",
                        "sizes": {"Morning": 50, "Afternoon": 50},
                        "total": 100,
                        "has_plan": True,
                        "today": {"size": 50, "called": 12},
                    }
                ],
                **department,
            }
        ],
    }


def department_lead_answers(leads: list[tuple]) -> dict:
    """The ERP site's get_options, list_leads and get_department_leads answers for a
    department's `leads` ((name, stage, owner or None), the last changed first)."""

    def list_leads(stage=None, owner=None, start=0, page_length=20, **_params):
        rows = [
            {"name": n, "tbo_stage": s, "lead_owner": o, "owner_name": o and o.title()}
            for n, s, o in leads
            if s == stage and (not owner or o == owner)
        ]
        return {"rows": rows[start : start + page_length], "total": len(rows)}

    def get_department_leads(start=0, page_length=50, **_params):
        rows = [{"name": n, "stage": s} for n, s, o in leads if not o]
        return {"rows": rows[start : start + page_length], "total": len(rows)}

    return {
        "get_options": {
            "stages": [
                {"name": "New Lead", "type": "Open"},
                {"name": "Contacted", "type": "Ongoing"},
                {"name": "On Hold", "type": "On Hold"},
                {"name": "Closed – Lost", "type": "Lost"},
            ]
        },
        "list_leads": list_leads,
        "get_department_leads": get_department_leads,
    }


def prospect_run(name: str = "PR-0001", **fields) -> dict:
    """A TBO Prospect Run as the ERP site's prospect methods answer it: Resorts in Idukki
    through OpenStreetMap, Estimated, nothing found yet."""
    return {
        "name": name,
        "industry": "Resorts",
        "state": "Kerala",
        "districts": ["Idukki"],
        "provider": "OpenStreetMap",
        "department": "GrowthX",
        "max_results": 50,
        "require_phone": 1,
        "status": "Estimated",
        "estimated_cost": 0,
        "expected_count": 37,
        "estimate_note": "37 on the map with a phone number.",
        "actual_cost": 0,
        "count_found": 0,
        "count_duplicates": 0,
        "count_skipped": 0,
        "count_created": 0,
        "started_at": None,
        "finished_at": None,
        "creation": "2026-10-30 10:00:00",
        "owner": "manager@leads.example",
        "owner_name": "Mia Manager",
        **fields,
    }


WHATSAPP_LEAD_PHONE = "+919847012345"


def whatsapp_template_row(**fields) -> dict:
    """An approved WhatsApp template as the settings table holds it: tbo_intro, with the lead's
    first name in {{1}} and the Why call line in {{2}}."""
    return {
        "template_name": "tbo_intro",
        "language": "en",
        "enabled": 1,
        "is_default": 1,
        "body": "Hi {{1}}, this is TBO. {{2}}. Can we talk?",
        "variables": "name,why_call",
        **fields,
    }


def enable_whatsapp_outreach(
    whatsapp_inbox_id: int, templates: list[dict] | None = None, **values
):
    """TBO Chat on with outreach from the WhatsApp account whose inbox is `whatsapp_inbox_id`,
    automatic sending on, country code 91 and the given templates (default: tbo_intro); `values`
    override any settings field."""
    return enable_chatwoot_bridge(
        **{
            "whatsapp_inbox_id": whatsapp_inbox_id,
            "whatsapp_country_code": "91",
            "whatsapp_auto_send": 1,
            "whatsapp_templates": [whatsapp_template_row()]
            if templates is None
            else templates,
            **values,
        }
    )


def whatsapp_queue_row(name: str = "OUT-00001", **fields) -> dict:
    """A queued message as the ERP site's get_whatsapp_queue hands it out: a first message
    to Palm Resort outside the 24-hour window."""
    return {
        "name": name,
        "lead": "CRM-LEAD-1",
        "to": WHATSAPP_LEAD_PHONE,
        "body": "Hi, we help resorts take bookings online.",
        "lead_name": "Palm Resort",
        "first_name": "Palm",
        "company_name": "Palm Resort",
        "why_call": "You take bookings by phone only",
        "contact_id": None,
        "conversation_id": None,
        "window_open": False,
        **fields,
    }


def outreach_message(name: str = "OUT-00001", **fields) -> dict:
    """A TBO Outreach Message as the ERP site's outbox lists it: a drafted first email to
    Palm Resort, not sent."""
    return {
        "name": name,
        "lead": "CRM-LEAD-1",
        "lead_name": "Palm Resort",
        "company_name": "Palm Resort",
        "lead_stage": "New Lead",
        "unsubscribed": 0,
        "last_reply_class": None,
        "department": "GrowthX",
        "channel": "Email",
        "status": "Draft",
        "subject": "Online bookings for Palm Resort",
        "body": "Hi, I saw you take bookings by phone only. Could we talk? Sam",
        "recipient": "info@palm.test",
        "drafted_by": "AI",
        "owner": "bde@leads.example",
        "owner_name": "Bina",
        "approved_by": None,
        "approved_on": None,
        "sent_on": None,
        "error": None,
        "communication": None,
        "prospect_run": "PR-0001",
        "batch": "abc123",
        "url": None,
        "queued": False,
        "creation": "2026-10-30 10:00:00",
        "modified": "2026-10-30 10:00:00",
        **fields,
    }


def outbox(rows: list[dict] | None = None, **fields) -> dict:
    """The ERP site's get_outbox answer with Outreach on, an outgoing email account and 30
    emails a day."""
    return {
        "enabled": True,
        "email_ready": True,
        "rows": rows or [],
        "counts": {"Draft": len(rows or [])},
        "cap": {"limit": 30, "used": 0, "left": 30, "queued": 0},
        "window": {
            "start": "09:30",
            "end": "18:00",
            "open": True,
            "next": "2026-10-30 10:00:00",
        },
        "drafting": None,
        "opt_out": "If you would rather not hear from us, reply unsubscribe.",
        **fields,
    }


def commission_person(user: str = "bde@x.example", **fields) -> dict:
    """One person's month as the ERP site's get_commission lists it: 3,00,000 collected on one
    project against a 2,00,000 target, on slab 3 at the above-target rate, ₹11,000 as a Draft."""
    return {
        "user": user,
        "full_name": "Bina",
        "plans": ["Default"],
        "collected": 300000.0,
        "target": 200000.0,
        "achievement": 150.0,
        "reached": {"slab_no": 3, "rate": 6.0, "above_target": 1},
        "commission": 11000.0,
        "statement": None,
        "status": None,
        "frozen": 0,
        "approved_by": None,
        "approved_on": None,
        "paid_on": None,
        "projects": [
            {
                "project": "PROJ-0001",
                "plan": "Default",
                "collected": 300000.0,
                "share_percent": 100.0,
                "credited": 300000.0,
                "target": 200000.0,
                "commission": 11000.0,
            }
        ],
        "breakdown": [],
        "payments": [],
        **fields,
    }


def commission_month(rows: list[dict] | None = None, **fields) -> dict:
    """The ERP site's get_commission answer for a manager: `rows`, their totals and no
    unattributed money unless `unattributed` is given."""
    rows = [commission_person()] if rows is None else rows
    return {
        "month": "2026-10-01",
        "currency": "INR",
        "scope": "all",
        "can_manage": True,
        "rows": rows,
        "totals": {
            "collected": sum(r["collected"] for r in rows),
            "commission": sum(r["commission"] for r in rows),
        },
        "unattributed": None,
        **fields,
    }


def make_status_update(project: str, days_ago: int = 0, **values):
    """Writes an HD Project Status Update for `project` (stage Development, waiting on
    nothing unless `values` say otherwise) and dates it `days_ago` days back, as the
    Friday report and the stale reminder read its age from its creation."""
    doc = frappe.get_doc(
        {
            "doctype": "HD Project Status Update",
            "project": project,
            "stage": "Development",
            "waiting_on": "Nothing",
            **values,
        }
    ).insert(ignore_permissions=True)
    if days_ago:
        doc.db_set("creation", add_to_date(now_datetime(), days=-days_ago))
    return doc


def make_held_task(project: str, subject: str, reason: str, days_ago: int = 0):
    """An On Hold task in `project` held for `reason` since `days_ago` days back."""
    return make_task_in_status(
        project,
        subject,
        "On Hold",
        hold_reason=reason,
        hold_since=add_to_date(getdate(), days=-days_ago),
    )


def age_project(project: str, days: int):
    """Makes `project` look `days` days old, for the stale reminder that counts from
    the day a project started when it never had an update."""
    frappe.db.set_value(
        "Project",
        project,
        "creation",
        add_to_date(now_datetime(), days=-days),
        update_modified=False,
    )


def status_split_answer(*updates: dict) -> dict:
    """What call_haiku returns when the AI splits a weekly update into `updates`."""
    return {"response": {"updates": list(updates)}, "usage": {}, "cost": 0}


def set_status_report_recipients(*users: str):
    """Names who gets the Friday project status report in HD Work Settings."""
    return set_work_settings(
        status_report_recipients=[{"user": user} for user in users]
    )


def adoption_finding(report: dict, key: str) -> dict | None:
    """The finding of the Adoption report with id `key`, or None."""
    return next((f for f in report["findings"] if f["id"] == key), None)


def adoption_person(report: dict, user: str) -> dict:
    """`user`'s row in the Adoption report's people table."""
    return next(p for p in report["people"] if p["user"] == user)


def age_content_post(post: str, days: int):
    """Makes the content post `post` look untouched for `days` days."""
    frappe.db.set_value(
        "HD Content Post",
        post,
        "modified",
        add_to_date(now_datetime(), days=-days),
        update_modified=False,
    )


def make_content_edits(post: str, user: str, count: int):
    """Records `count` edits of the content post `post` by `user`, as the Version log keeps
    them for the content calendar."""
    for _i in range(count):
        version = frappe.get_doc(
            {
                "doctype": "Version",
                "ref_doctype": "HD Content Post",
                "docname": post,
                "data": "{}",
            }
        ).insert(ignore_permissions=True)
        frappe.db.set_value("Version", version.name, "owner", user)


def age_ticket(ticket: str, hours: int = 0, minutes: int = 0, **values):
    """Makes the ticket `ticket` look `hours` hours (or `minutes` minutes) old, with any other
    `values` (for example agreement_status) set straight in the database.

    One helper for both: two branches each added an age_ticket, one by minutes and one by hours,
    and the later definition hid the earlier one."""
    frappe.db.set_value(
        "HD Ticket",
        str(ticket),
        {
            "creation": add_to_date(now_datetime(), hours=-hours, minutes=-minutes),
            **values,
        },
        update_modified=False,
    )


BUSINESS_HEALTH_CHECK_LINK = "https://example.com/results/#id=1&k=" + "a" * 24


def make_business_health_check(**values):
    """Inserts a Business Health Check like the TBO website sends one: a report link
    (BUSINESS_HEALTH_CHECK_LINK unless given) plus any of business_name, contact_name,
    phone and email."""
    return frappe.get_doc(
        {
            "doctype": "Business Health Check",
            "report_link": BUSINESS_HEALTH_CHECK_LINK,
            **values,
        }
    ).insert()


# ---------- Lead Bank (docs/lead-bank.md) ----------


def make_jpeg_photo(filename: str = "board.jpg") -> dict:
    """A small real JPEG as the Lead Bank takes a photo: {filename, content (base64)}."""
    import base64

    from PIL import Image

    image = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(image, format="JPEG")
    return {
        "filename": filename,
        "content": base64.b64encode(image.getvalue()).decode(),
    }


def ai_reading(**fields) -> dict:
    """What ai_engine.call_haiku answers when it reads a photo of a shop: a shop board's
    details unless `fields` change them."""
    return {
        "response": {
            "company_name": "Sree Krishna Jewellers",
            "contact_name": "Ravi Kumar",
            "phones": ["+91 98470 12345", "0481 234 5678"],
            "email": "Sales@SreeKrishna.example",
            "website": "www.sreekrishna.example",
            "business_type": "Jewellery shop",
            "address": "MG Road, Kottayam",
            "state": "Kerala",
            **fields,
        },
        "usage": {"input_tokens": 100, "output_tokens": 50},
        "cost": 0,
    }


def clear_lead_bank_scan_limit(user: str) -> None:
    """Forget how many photo readings `user` has made this hour."""
    frappe.cache.delete(frappe.cache.make_key(f"lead_bank_scans:{user}"))


class FakeLeadERP:
    """In-memory stand-in for TBO Smart's lead mirror methods on the ERP (hub_lead_mirror):
    the change feed, the index of every lead, the bulk read and the scopes. Its own clock moves
    one second with every change, so changes have a strict order. Use it as the CRM client."""

    base = "https://erp.example"

    def __init__(self):
        self.leads: dict[str, dict] = {}
        self.changes: list[tuple[datetime, str]] = []
        self.clock = datetime(2031, 3, 4, 5, 6, 7)
        self.scopes = {"ann@erp.example": {"all": True, "team": [], "departments": []}}
        # (method, params) of every call
        self.calls: list[tuple[str, dict]] = []
        # lead -> why the bulk read can't give it; an Exception the bulk read raises
        self.unreadable: dict[str, str] = {}
        self.bulk_error: Exception | None = None

    def tick(self) -> datetime:
        self.clock += timedelta(seconds=1)
        return self.clock

    def put(self, name: str, **fields) -> None:
        """Make or change a lead (its `modified` moves) and log the change."""
        now = self.tick()
        lead = self.leads.setdefault(
            name,
            {
                "lead_name": name,
                "lead_owner": "ann@erp.example",
                "tbo_department": None,
                "assignees": [],
                "score": 0,
                "creation": str(now),
            },
        )
        lead.update(fields, modified=str(now))
        self.changes.append((now, name))

    def note(self, name: str) -> None:
        """Something on the lead changed that leaves its `modified` alone (a note)."""
        self.changes.append((self.tick(), name))

    def drop(self, name: str, log: bool = True) -> None:
        """Delete a lead; `log` False: the change feed misses it, as after an outage."""
        del self.leads[name]
        if log:
            self.changes.append((self.tick(), name))

    def get_calls(self, method: str) -> list[dict]:
        return [params for called, params in self.calls if called == method]

    def call(self, method, post=False, **params):
        name = method.rsplit(".", 1)[-1]
        self.calls.append((name, params))
        return getattr(self, name)(**params)

    def get_lead_changes(self, since=None, limit=500):
        latest: dict[str, datetime] = {}
        for at, lead in self.changes:
            if not since or at > get_datetime(since):
                latest[lead] = at
        rows = sorted(latest.items(), key=lambda item: item[1])
        page = rows[:limit]
        return {
            "changes": [
                {"lead": lead, "at": str(at), "deleted": lead not in self.leads}
                for lead, at in page
            ],
            "next_since": str(page[-1][1]) if page else since,
            "more": len(rows) > limit,
            "now": str(self.clock),
        }

    def get_lead_index(self, after=None, limit=1000):
        names = sorted(name for name in self.leads if not after or name > after)
        page = names[:limit]
        return {
            "leads": [{"name": n, "modified": self.leads[n]["modified"]} for n in page],
            "next_after": page[-1] if page else after,
            "more": len(names) > limit,
            "total": len(self.leads) if not after else None,
            "now": str(self.clock),
        }

    def get_leads_bulk(self, names):
        if self.bulk_error:
            raise self.bulk_error
        found, errors = [], {}
        for name in names:
            if name not in self.leads:
                continue
            if name in self.unreadable:
                errors[name] = self.unreadable[name]
                continue
            lead = self.leads[name]
            row = {
                key: lead.get(key)
                for key in ("lead_name", "lead_owner", "tbo_department", "score")
            }
            found.append(
                {
                    "name": name,
                    "row": {"name": name, **row, "tbo_stage": lead.get("tbo_stage")},
                    "payload": {
                        "lead": {
                            "name": name,
                            "status": "Open",
                            "creation": lead["creation"],
                        },
                        "timeline": [],
                    },
                    "owner": lead["lead_owner"],
                    "assignees": lead["assignees"],
                    "department": lead["tbo_department"],
                    "modified": lead["modified"],
                }
            )
        return {
            "leads": found,
            "missing": [name for name in names if name not in self.leads],
            "errors": errors,
        }

    def get_mirror_scopes(self):
        return {"scopes": self.scopes, "now": str(self.clock)}


class FakeCRMSite:
    """In-memory stand-in for the ERP site the lead reporting setup (HD CRM Source) reads
    (CRMClient's get_page, doctype_fields, logged_user and call). Leads keep the fields
    they are given; each change moves the site's clock a second, so `modified` orders
    them."""

    LEAD_FIELDS = (
        ("company", "Link"),
        ("branch", "Link"),
        ("department", "Link"),
        ("team", "Data"),
        ("lead_owner", "Link"),
        ("status", "Select"),
        ("source", "Link"),
        ("expected", "Currency"),
        ("won", "Currency"),
        ("closed_on", "Date"),
        ("lead_name", "Data"),
        ("annual_revenue", "Currency"),
    )

    def __init__(self):
        self.leads: dict[str, dict] = {}
        self.clock = datetime(2031, 3, 4, 5, 6, 7)
        self.down = False
        self.pages: list[dict] = []

    def tick(self) -> str:
        self.clock += timedelta(seconds=1)
        return str(self.clock)

    def put(self, name: str, **values) -> dict:
        """Adds or changes a lead; `creation` defaults to the site's clock."""
        lead = self.leads.setdefault(name, {"name": name, "creation": str(self.clock)})
        lead.update(values)
        lead["modified"] = self.tick()
        return lead

    def remove(self, name: str):
        self.leads.pop(name, None)

    def check(self):
        if self.down:
            from helpdesk.integrations.crm.client import CRMError

            raise CRMError("Couldn't reach the CRM site: down")

    def get_page(
        self, doctype, fields, filters=None, order_by="", start=0, page_length=500
    ):
        self.check()
        if doctype != "Lead":
            from helpdesk.integrations.crm.client import CRMError

            # as the real client does for a 404
            raise CRMError(f"The CRM site has no {doctype}.", 404)
        self.pages.append({"doctype": doctype, "filters": filters, "start": start})
        rows = sorted(
            self.leads.values(), key=lambda lead: (lead["modified"], lead["name"])
        )
        for field, op, value in filters or []:
            if field == "modified" and op == ">=":
                rows = [lead for lead in rows if lead["modified"] >= value]
        page = rows[start : start + page_length]
        return [{f: lead.get(f) for f in fields} for lead in page]

    def doctype_fields(self, doctype):
        self.check()
        if doctype != "Lead":
            return []
        return [
            {"fieldname": name, "label": name.title(), "fieldtype": fieldtype}
            for name, fieldtype in self.LEAD_FIELDS
        ]

    def logged_user(self):
        self.check()
        return "api@source.example"

    def call(self, method, post=False, **params):
        self.check()
        if method == "frappe.client.get_count":
            return len(self.leads)
        raise AssertionError(f"FakeCRMSite has no method {method}")


def set_crm_connection():
    """Points Settings → CRM at a fake ERP site (a URL and key; nothing is called), when
    it has none: the lead reporting setup reads that connection. Read from the table, as a
    cached value can outlive a test's rollback."""
    stored = dict(
        frappe.db.sql(
            "select field, value from tabSingles where doctype = 'HD CRM Settings'"
            " and field in ('site_url', 'api_key')"
        )
    )
    if not stored.get("site_url"):
        frappe.db.set_single_value("HD CRM Settings", "site_url", "https://erp.example")
    if not stored.get("api_key"):
        frappe.db.set_single_value("HD CRM Settings", "api_key", "key")
    frappe.clear_document_cache("HD CRM Settings", "HD CRM Settings")


def make_crm_source(name: str = "Test Source", **values):
    """Creates the lead reporting setup (the one HD CRM Source, on the CRM connection, which
    `set_crm_connection` fills when empty), mapped to FakeCRMSite's lead fields, statuses
    New → Open, Won, Lost and Converted mapped. `values` override any field."""
    set_crm_connection()
    doc = frappe.get_doc(
        {
            "doctype": "HD CRM Source",
            "source_name": name,
            "company_field": "company",
            "branch_field": "branch",
            "department_field": "department",
            "owner_field": "lead_owner",
            "status_field": "status",
            "source_field": "source",
            "expected_revenue_field": "expected",
            "won_value_field": "won",
            "created_field": "creation",
            "closing_date_field": "closed_on",
            "status_map": [
                {"status": "New", "category": "Open"},
                {"status": "Won", "category": "Won"},
                {"status": "Lost", "category": "Lost"},
                {"status": "Converted", "category": "Converted"},
            ],
            **values,
        }
    )
    doc.insert(ignore_permissions=True)
    return doc


def fill_crm_site(site: FakeCRMSite, today):
    """Puts five leads on a FakeCRMSite, all created 40 days before `today`: one per
    category (New, Won, Lost, Converted) and one whose status no mapping covers.
    Acme has branches North and South; Beta has none; the fifth has no company."""

    def day(days_ago: int) -> str:
        return f"{add_to_date(today, days=-days_ago)} 10:00:00"

    def date(days_ago: int) -> str:
        return str(add_to_date(today, days=-days_ago))

    site.put(
        "L1",
        company="Acme",
        branch="North",
        department="Sales North",
        lead_owner="ann.crmdash@example.com",
        status="New",
        source="Web",
        expected=1000,
        creation=day(40),
    )
    site.put(
        "L2",
        company="Acme",
        branch="North",
        lead_owner="ann.crmdash@example.com",
        status="Won",
        source="Web",
        expected=600,
        won=500,
        creation=day(40),
        closed_on=date(30),
    )
    site.put(
        "L3",
        company="Acme",
        branch="South",
        lead_owner="bob.crmdash@example.com",
        status="Lost",
        source="Referral",
        expected=200,
        creation=day(40),
        closed_on=date(10),
    )
    site.put(
        "L4",
        company="Beta",
        lead_owner="bob.crmdash@example.com",
        status="Converted",
        source="Referral",
        won=300,
        creation=day(40),
        closed_on=date(20),
    )
    site.put(
        "L5",
        lead_owner="cat.crmdash@example.com",
        status="Demo Demanded",
        creation=day(40),
    )


def delete_companies():
    """Deletes every company (HD Division) with its members and roles."""
    for table in (
        "HD Division",
        "HD Division Member",
        "HD Company Role",
        "HD Company Role Permission",
    ):
        frappe.db.delete(table)


def company_role_named(division: str, role_name: str) -> str | None:
    """The HD Company Role of `division` called `role_name`, e.g. "Employee"."""
    return frappe.db.get_value(
        "HD Company Role", {"division": division, "role_name": role_name}
    )


def give_company_role(division: str, user: str, role_name: str):
    """Gives `user`, a member of `division`, its company role called `role_name` (e.g.
    "Presales Executive") and saves the company, so their job roles follow."""
    doc = frappe.get_doc("HD Division", division)
    row = next(m for m in doc.members if m.user == user)
    row.company_role = company_role_named(division, role_name)
    doc.save(ignore_permissions=True)


def company_member(division: str, user: str):
    """`user`'s row in `division`: its company rule (`role`) and `company_role`."""
    return frappe.db.get_value(
        "HD Division Member",
        {"parent": division, "user": user},
        ["role", "company_role"],
        as_dict=True,
    )


def make_division(
    code: str,
    name: str | None = None,
    members: list[tuple[str, str]] | None = None,
    **values,
):
    """Creates an active company (an HD Division, docs/companies.md) with `members` as
    (user, role) pairs, e.g. ("ann@example.com", "Division Admin"); its ERP company is
    "ERP <code>" unless `values` say otherwise. `values` override any field."""
    doc = frappe.get_doc(
        {
            "doctype": "HD Division",
            "division_code": code,
            "division_name": name or code,
            "country": "India",
            "currency": "INR",
            "erp_company": f"ERP {code}",
            "members": [{"user": u, "role": r} for u, r in members or []],
            **values,
        }
    )
    doc.insert(ignore_permissions=True)
    return doc


def put_project_in_company(project: str, erp_company: str, code: str = "COY"):
    """Makes an active company (`make_division`) that is `erp_company` on the ERP site and
    moves `project` to it."""
    delete_companies()
    make_division(code, erp_company=erp_company)
    frappe.db.set_value("Project", project, "division", code)


def make_old_crm_source(
    name: str,
    site_url: str = "",
    use_crm_connection: int = 0,
    enabled: int = 1,
    leads: int = 0,
):
    """Writes an HD CRM Source as one was before companies were on one ERP site (its own
    `site_url`, or `use_crm_connection`, in the columns the table keeps), skipping the
    validation that now allows one, with a status mapping row and `leads` copied leads: for
    the companies_on_one_erp_site patch."""
    frappe.get_doc(
        {
            "doctype": "HD CRM Source",
            "name": name,
            "source_name": name,
            "enabled": enabled,
            "lead_doctype": "Lead",
            "status_field": "status",
            "created_field": "creation",
            "sync_cursor": "2026-12-01 00:00:00",
        }
    ).db_insert()
    frappe.get_doc(
        {
            "doctype": "HD CRM Status Map",
            "parent": name,
            "parenttype": "HD CRM Source",
            "parentfield": "status_map",
            "status": "Won",
            "category": "Won",
        }
    ).db_insert()
    frappe.db.sql(
        "update `tabHD CRM Source` set site_url = %s, use_crm_connection = %s"
        " where name = %s",
        (site_url, use_crm_connection, name),
    )
    for i in range(leads):
        make_report_lead(name, f"CRM-LEAD-{i:04}", "Won", "Won")


def make_report_lead(
    source: str,
    lead: str,
    status: str,
    category: str = "Open",
    created_on=None,
    **values,
):
    """Writes one lead of the reporting copy (`HD CRM Report Lead`) as `source`'s sync
    would, without a site: `values` set the other columns (company, which names the hub
    company it counts for by its ERP company; employee, lead_source, expected_revenue,
    won_value, ...)."""
    created_on = getdate(created_on or nowdate())
    doc = frappe.get_doc(
        {
            "doctype": "HD CRM Report Lead",
            "name": f"{source}::{lead}",
            "source": source,
            "remote_name": lead,
            "status": status,
            "category": category,
            "created_on": created_on,
            "created_month": created_on.strftime("%Y-%m"),
            **values,
        }
    )
    doc.db_insert()
    return doc


class FakeERPSales:
    """In-memory stand-in for the ERP site as the company overview reads it: the count of
    each company's enabled Customers, its Quotations and Sales Invoices (CRMClient's call and
    get_page), and TBO Smart's hub leads methods from `lead_answers` ({method: answer, or a
    function of what was asked}).
    `customers` is {ERP company: count}. `down` makes every read fail as an unreachable
    site would."""

    def __init__(self, customers: dict[str, int] | None = None):
        self.customers = customers or {}
        self.quotations: list[dict] = []
        self.invoices: list[dict] = []
        self.lead_answers: dict[str, object] = {}
        self.down = False

    def add_quotation(self, status: str, value: float, transaction_date, company: str):
        self.quotations.append(
            {
                "name": f"QTN-{len(self.quotations) + 1}",
                "status": status,
                "base_grand_total": value,
                "transaction_date": str(transaction_date),
                "company": company,
            }
        )

    def add_invoice(self, value: float, posting_date, company: str):
        self.invoices.append(
            {
                "name": f"SINV-{len(self.invoices) + 1}",
                "base_grand_total": value,
                "posting_date": str(posting_date),
                "company": company,
            }
        )

    def check(self):
        from helpdesk.integrations.crm.client import CRMError

        if self.down:
            raise CRMError("Couldn't reach the CRM site: down")

    def call(self, method, post=False, **params):
        self.check()
        if method == "frappe.client.get_count" and params.get("doctype") == "Customer":
            from helpdesk.division_overview import CUSTOMER_COMPANY_FIELD

            filters = json.loads(params["filters"])
            return self.customers.get(filters[CUSTOMER_COMPANY_FIELD], 0)
        name = method.rsplit(".", 1)[-1]
        if name in self.lead_answers:
            answer = self.lead_answers[name]
            return answer(**params) if callable(answer) else answer
        raise AssertionError(f"FakeERPSales has no method {method}")

    def get_page(
        self, doctype, fields, filters=None, order_by=None, start=0, page_length=500
    ):
        self.check()
        source, day = {
            "Quotation": (self.quotations, "transaction_date"),
            "Sales Invoice": (self.invoices, "posting_date"),
        }[doctype]
        bounds = {(f[0], f[1]): f[2] for f in filters or []}
        rows = [
            q
            for q in source
            if bounds.get((day, ">="), "") <= q[day] <= bounds.get((day, "<="), "9999")
            and q["company"] == bounds.get(("company", "="))
        ]
        return rows[start : start + page_length]


class FakeWeeklyLeadERP:
    """The KSA ERP site for the weekly lead report (docs/weekly-lead-report.md): its Leads
    (with `lead_owner` and `modified`) and Quotations. `visible` is {user: leads} the site
    shows each salesperson: `get_lead` refuses any other with a 403, as TBO Smart does. Set
    `error` (a CRMError) to fail every REST read and write."""

    def __init__(
        self,
        leads: list[dict],
        quotations: list[dict] | None = None,
        visible: dict[str, set] | None = None,
    ):
        self.base = "https://ksa.example"
        self.leads = {lead["name"]: lead for lead in leads}
        self.quotations = list(quotations or [])
        self.visible = visible or {}
        self.error = None

    def call(self, method, post=False, acting_user=None, **params):
        from helpdesk.integrations.crm.client import CRMError

        name = params.get("name")
        if name not in self.visible.get(acting_user, set()):
            raise CRMError(
                "403",
                status=403,
                detail="No permission for Lead",
                user_message=f"No permission for Lead {name}",
            )
        return {"lead": self.leads[name]}

    def request(self, method, path, **kwargs):
        from urllib.parse import unquote

        if self.error:
            raise self.error
        assert method == "PUT"
        self.leads[unquote(path.rsplit("/", 1)[-1])].update(kwargs["json"])
        return {"data": {}}

    def get_list(self, doctype, fields, filters=None):
        if self.error:
            raise self.error
        if doctype == "Lead":
            return [
                {f: lead.get(f) for f in fields}
                for lead in self.leads.values()
                if all(self.matches(lead, f) for f in filters or [])
            ]
        names = next(f[2] for f in filters if f[0] == "party_name")
        return [q for q in self.quotations if q["party_name"] in names]

    @staticmethod
    def matches(row: dict, condition: list) -> bool:
        field, operator, value = condition
        have = row.get(field)
        if operator == "in":
            return have in value
        have = str(have or "")
        return {">=": have >= value, "<": have < value, "=": have == value}[operator]


def weekly_report_lead(
    name: str, company: str, erp_company: str = "ERP KSA", **fields
) -> dict:
    """A Lead on FakeWeeklyLeadERP of `company` (its company name), on the ERP site's
    `erp_company` (`make_division`'s for KSA by default), with the template's fields empty
    unless given."""
    return {
        "name": name,
        "company": erp_company,
        "company_name": company,
        "lead_owner": None,
        "modified": "2026-11-24 10:00:00",
        "lead_name": "",
        "job_title": "",
        "mobile_no": "",
        "phone": "",
        "email_id": "",
        "industry": "",
        **fields,
    }


def checklist_lead(name: str, lead_type: str | None = None, **fields) -> dict:
    """What `leads.get_lead` answers for a lead the person may open, for the discovery
    checklist tests (docs/lead-checklists.md): patch it to return this."""
    return {
        "lead": {
            "name": name,
            "lead_name": fields.pop("lead_name", f"{name} Contact"),
            "tbo_lead_type": lead_type,
            **fields,
        },
        "timeline": [],
    }


def make_lead_meeting(lead: str, starts_on, status: str = "Scheduled") -> str:
    """A bare HD Meeting with `lead`, inserted without its scheduling checks: enough for the
    checklist's meeting count (docs/lead-checklists.md)."""
    doc = frappe.get_doc(
        {
            "doctype": "HD Meeting",
            "subject": f"Meeting with {lead}",
            "starts_on": starts_on,
            "ends_on": add_to_date(starts_on, minutes=30),
            "organizer": "organizer@meetings.example",
            "lead": lead,
            "status": status,
        }
    )
    doc.set_new_name()
    doc.db_insert()
    return doc.name


def request_press_approval(target: str, user: str | None = None):
    """A bench restart asked for (`helpdesk.copilot.actions.request`, a normal Press action),
    with its card and the reminders not sent: the approval as Copilot People routed it."""
    from helpdesk.copilot import actions

    with patch.object(actions, "send_card"), patch(
        "helpdesk.work_reminders.notify_users"
    ):
        return actions.request(
            "Press",
            f"Restart {target}",
            "",
            {"action": "restart_bench", "target": target},
            **({"user": user} if user else {}),
        )


def enable_meta_lead_ads(lead_user: str, **values):
    """Turns on Enable Lead Ads in HD Meta Settings (after enable_meta), making the leads
    as `lead_user` (a System User is created when missing)."""
    if not frappe.db.exists("User", lead_user):
        frappe.get_doc(
            {
                "doctype": "User",
                "email": lead_user,
                "first_name": "Lead Ads",
                "send_welcome_email": 0,
            }
        ).insert(ignore_permissions=True)
    settings = frappe.get_doc("HD Meta Settings")
    settings.update(
        {"leads_enabled": 1, "lead_user": lead_user, "lead_source": "Meta Lead Ads"}
    )
    settings.update(values)
    settings.save(ignore_permissions=True)
    frappe.clear_cache(doctype="HD Meta Settings")


def leadgen_payload(leadgen_id: str, page_id: str = "page-1") -> dict:
    """The body of Meta's Page webhook for one new lead ads lead."""
    return {
        "object": "page",
        "entry": [
            {
                "id": page_id,
                "time": 1765440000,
                "changes": [
                    {
                        "field": "leadgen",
                        "value": {
                            "leadgen_id": leadgen_id,
                            "page_id": page_id,
                            "form_id": "form-1",
                            "ad_id": "ad-1",
                            "created_time": 1765440000,
                        },
                    }
                ],
            }
        ],
    }


def call_lead_webhook(
    payload: dict | None = None,
    signature: str | None = "sign",
    secret: str = "app-secret",
    method: str = "POST",
    args: dict | None = None,
):
    """Calls helpdesk.api.meta.lead_webhook as Meta does; `signature="sign"` signs the body
    with `secret` (enable_meta's app secret by default)."""
    from werkzeug.test import EnvironBuilder
    from werkzeug.wrappers import Request

    from helpdesk.api import meta

    body = json.dumps(payload or {}).encode()
    headers = {}
    if signature == "sign":
        headers["X-Hub-Signature-256"] = wa_signature(body, secret)
    elif signature:
        headers["X-Hub-Signature-256"] = signature
    builder = EnvironBuilder(
        path="/api/method/helpdesk.api.meta.lead_webhook",
        method=method,
        base_url="http://localhost",
        headers=headers,
        data=body if method == "POST" else None,
        content_type="application/json" if method == "POST" else None,
        query_string=args,
    )
    previous = getattr(frappe.local, "request", None)
    frappe.local.request = Request(builder.get_environ())
    try:
        return meta.lead_webhook()
    finally:
        frappe.local.request = previous


def render_deck(deck, title: str = "Report") -> str:
    """A report's slide deck (helpdesk.report_slides.Deck) as the HTML its PDF is made
    from, without the letterhead."""
    from helpdesk import report_slides

    return frappe.render_template(
        "helpdesk/templates/slides/deck.html",
        {
            **report_slides.deck_context(deck, title),
            "brand": {"letter_head": None},
            "generated_by": "Ada",
            "generated_on": "today",
        },
    )


def pages_of(export, *sections: str) -> str:
    """The `pages` of a report's download that keep to `sections`, from the outline that
    `export` (its endpoint, called with `outline=1`) answers with."""
    return ",".join(p["id"] for p in export(outline=1) if p["section"] in sections)


def render_finance_deck(context: dict) -> str:
    """The Finance report's slides (helpdesk.finance_director_deck) as the HTML its PDF is
    made from, without the letterhead."""
    from helpdesk import finance_director_deck

    return frappe.render_template(
        finance_director_deck.TEMPLATE,
        {
            **context,
            "brand": {"letter_head": None},
            "generated_by": "Ada",
            "generated_on": "today",
        },
    )


def render_ceo_deck(deck: dict) -> str:
    """The CEO report's slides (helpdesk.ceo_report_deck) as the HTML its PDF is made from,
    without the letterhead."""
    from helpdesk import ceo_report_deck

    return frappe.render_template(
        ceo_report_deck.TEMPLATE,
        {
            **deck,
            "brand": {"letter_head": None},
            "generated_by": "Ada",
            "generated_on": "today",
        },
    )


def render_project_deck(report: dict, *sections: str) -> str:
    """The Project Head report's slides (helpdesk.project_report_deck) as the HTML its PDF
    is made from, without the letterhead; only the `sections` when given."""
    from helpdesk import project_report_deck
    from helpdesk.api.project_report import report_title

    deck = project_report_deck.deck_context(report, report_title(report))
    if sections:
        deck["slides"] = [s for s in deck["slides"] if s["section"] in sections]
    return frappe.render_template(
        project_report_deck.TEMPLATE,
        {
            **deck,
            "brand": {"letter_head": None},
            "generated_by": "Ada",
            "generated_on": "today",
        },
    )


def make_finance_report(**summary) -> dict:
    """What TBO Smart's hub_reports.get_finance_report answers for one month: one client
    owing 1,000 (400 of it 90+ days overdue), one paid and one overdue invoice, one Ordered
    and one Lost quotation, a 900 budget for 1,000 of Travel and one supplier bill.
    `summary` overrides the month's totals."""
    return {
        "currency": "INR",
        "company": "TBO Test Co",
        "access": {"salaries": False},
        "summary": {
            "quotation_value": 3000,
            "quotations": 2,
            "invoiced": 2000,
            "invoices": 2,
            "advances": 100,
            "collected": 1000,
            "outstanding": 1000,
            "expected_collections": 600,
            "expenses": 1000,
            "payroll": 5000,
            "payables": 250,
            "opening_balance": 10000,
            "closing_balance": 9500,
            "net_cash_flow": -500,
            **summary,
        },
        "receivables": [
            {
                "customer": "Acme",
                "invoiced": 2000,
                "collected": 1000,
                "outstanding": 1000,
                "buckets": {"not_due": 600, "90_plus": 400},
                "oldest_due": "2026-07-01",
            }
        ],
        "forecast": [
            {
                "customer": "Acme",
                "invoice": "ACC-SINV-1",
                "due_date": "2026-11-20",
                "amount": 600,
            }
        ],
        "quotations": [
            {
                "name": "QTN-1",
                "customer": "Acme",
                "date": "2026-11-02",
                "grand_total": 2000,
                "status": "Ordered",
            },
            {
                "name": "QTN-2",
                "customer": "Beta",
                "date": "2026-11-03",
                "grand_total": 1000,
                "status": "Lost",
            },
        ],
        "invoices": [
            {
                "name": "ACC-SINV-1",
                "customer": "Acme",
                "posting_date": "2026-11-05",
                "due_date": "2026-11-20",
                "grand_total": 1000,
                "outstanding_amount": 0,
                "status": "Paid",
            },
            {
                "name": "ACC-SINV-2",
                "customer": "Acme",
                "posting_date": "2026-11-06",
                "due_date": "2026-11-10",
                "grand_total": 1000,
                "outstanding_amount": 1000,
                "status": "Overdue",
            },
        ],
        "payroll": {
            "by_department": [
                {"department": "Digital", "employees": 2, "gross": 5000, "net": 4500}
            ],
            "rows": None,
        },
        "expenses": {
            "by_category": [{"category": "Travel", "amount": 1000, "budget": 900}],
            "claims": 1000,
            "purchase_invoices": 0,
        },
        "payables": [
            {
                "supplier": "Paper Co",
                "invoice": "ACC-PINV-1",
                "due_date": "2026-12-05",
                "outstanding": 250,
            }
        ],
        "cash_flow": {
            "inflow": 1100,
            "outflow": 1600,
            "net": -500,
            "opening": 10000,
            "closing": 9500,
            "by_account": [
                {"account": "Bank - TBO", "opening": 10000, "closing": 9500}
            ],
        },
    }


def make_finance_director_rows(month: str = "2027-01", series: bool = True) -> dict:
    """What TBO Smart's hub_reports.get_finance_director_report answers for `month` (the
    year from 1 April with `series`): cost centers "ERP - TC", "Digital Marketing - TC"
    and "Main - TC"; accounts Sales, Salary, Office Rent and Hetzner Cloud; each month
    10,000 of ERP and 4,000 of Digital Marketing revenue, 5,000 of ERP salary and 2,000
    of common rent. In `month`: an ERP quotation of 50,000 that became an order (its lead
    an ERP one) and a Digital Marketing quotation of 20,000 still open; an ERP invoice of
    11,800 (10,000 before tax) half paid and overdue since the 10th; two expense entries;
    clients owing 5,900 on that invoice and 3,000 on one due since 1 October; a supplier
    with two bills (1,000 due on the 20th, 2,500 due since 1 November) and another with
    one of 400 not due yet; cash from 50,000 to 52,000 with 9,000 in and 7,000 out."""
    from frappe.utils import add_months, get_last_day, getdate

    first = getdate(f"{month}-01")
    last = get_last_day(first)
    year_start = getdate(f"{first.year if first.month >= 4 else first.year - 1}-04-01")
    ledger = []
    at = year_start
    while at <= first:
        key = str(at)[:7]
        ledger += [
            {
                "month": key,
                "account": "Sales - TC",
                "cost_center": "ERP - TC",
                "root_type": "Income",
                "amount": 10000,
            },
            {
                "month": key,
                "account": "Sales - TC",
                "cost_center": "Digital Marketing - TC",
                "root_type": "Income",
                "amount": 4000,
            },
            {
                "month": key,
                "account": "Salary - TC",
                "cost_center": "ERP - TC",
                "root_type": "Expense",
                "amount": 5000,
            },
            {
                "month": key,
                "account": "Office Rent - TC",
                "cost_center": "Main - TC",
                "root_type": "Expense",
                "amount": 2000,
            },
        ]
        at = getdate(add_months(at, 1))
    period_ledger = [
        {k: v for k, v in row.items() if k != "month"}
        for row in ledger
        if row["month"] == month
    ]
    day = lambda n: f"{month}-{n:02d}"  # noqa: E731
    return {
        "currency": "INR",
        "company": "TBO Test Co",
        "year_start": str(year_start),
        "access": {"salaries": False},
        "ledger": ledger if series else [],
        "period_ledger": period_ledger,
        "accounts": [
            {
                "name": "Sales - TC",
                "account_name": "Sales",
                "parent_account": "Direct Income - TC",
                "root_type": "Income",
            },
            {
                "name": "Salary - TC",
                "account_name": "Salary",
                "parent_account": "Indirect Expenses - TC",
                "root_type": "Expense",
            },
            {
                "name": "Office Rent - TC",
                "account_name": "Office Rent",
                "parent_account": "Indirect Expenses - TC",
                "root_type": "Expense",
            },
            {
                "name": "Hetzner Cloud - TC",
                "account_name": "Hetzner Cloud",
                "parent_account": "Indirect Expenses - TC",
                "root_type": "Expense",
            },
        ],
        "cost_centers": [
            {
                "name": "TBO Test Co - TC",
                "cost_center_name": "TBO Test Co",
                "parent_cost_center": "",
                "is_group": 1,
            },
            {
                "name": "ERP - TC",
                "cost_center_name": "ERP",
                "parent_cost_center": "TBO Test Co - TC",
                "is_group": 0,
            },
            {
                "name": "Digital Marketing - TC",
                "cost_center_name": "Digital Marketing",
                "parent_cost_center": "TBO Test Co - TC",
                "is_group": 0,
            },
            {
                "name": "Main - TC",
                "cost_center_name": "Main",
                "parent_cost_center": "TBO Test Co - TC",
                "is_group": 0,
            },
        ],
        "quotations": [
            {
                "name": "QTN-1",
                "customer": "C001",
                "customer_name": "Acme",
                "date": day(3),
                "amount": 50000,
                "status": "Ordered",
                "lead_department": None,
                "lead_type": "ERP / Software",
            },
            {
                "name": "QTN-2",
                "customer": "C002",
                "customer_name": "Beta",
                "date": day(5),
                "amount": 20000,
                "status": "Open",
                "lead_department": "Digital Marketing",
                "lead_type": None,
            },
        ],
        "invoices": [
            {
                "name": "ACC-SINV-1",
                "customer": "C001",
                "customer_name": "Acme",
                "posting_date": day(4),
                "due_date": day(10),
                "net": 10000,
                "total": 11800,
                "outstanding": 5900,
                "status": "Overdue",
                "cost_center": None,
            },
        ],
        "collected": 5900,
        "expense_entries": [
            {
                "date": day(5),
                "voucher_type": "Payroll Entry",
                "voucher_no": "HR-PRUN-1",
                "account": "Salary - TC",
                "cost_center": "ERP - TC",
                "party": None,
                "party_name": None,
                "remarks": "ERP team salary",
                "amount": 5000,
                "payment": "Paid",
            },
            {
                "date": day(1),
                "voucher_type": "Purchase Invoice",
                "voucher_no": "ACC-PINV-1",
                "account": "Office Rent - TC",
                "cost_center": "Main - TC",
                "party": "S001",
                "party_name": "Landlord",
                "remarks": "office rent",
                "amount": 2000,
                "payment": "Unpaid",
            },
        ],
        "receivables": [
            {
                "invoice": "ACC-SINV-1",
                "customer": "C001",
                "customer_name": "Acme",
                "due_date": day(10),
                "outstanding": 5900,
            },
            {
                "invoice": "ACC-SINV-0",
                "customer": "C003",
                "customer_name": "Gamma",
                "due_date": f"{year_start.year}-10-01",
                "outstanding": 3000,
            },
        ],
        "payables": [
            {
                "supplier": "S001",
                "supplier_name": "Landlord",
                "invoice": "ACC-PINV-1",
                "bill_no": "R-1",
                "posting_date": day(1),
                "due_date": day(20),
                "outstanding": 1000,
            },
            {
                "supplier": "S001",
                "supplier_name": "Landlord",
                "invoice": "ACC-PINV-0",
                "bill_no": "R-0",
                "posting_date": f"{year_start.year}-10-15",
                "due_date": f"{year_start.year}-11-01",
                "outstanding": 2500,
            },
            {
                "supplier": "S002",
                "supplier_name": "Hetzner",
                "invoice": "ACC-PINV-2",
                "bill_no": "H-2",
                "posting_date": day(2),
                "due_date": str(getdate(add_months(last, 1))),
                "outstanding": 400,
            },
        ],
        "cash_flow": {
            "inflow": 9000,
            "outflow": 7000,
            "net": 2000,
            "opening": 50000,
            "closing": 52000,
            "by_account": [
                {"account": "Axis Bank - TC", "opening": 45000, "closing": 48000},
                {"account": "Cash - TC", "opening": 5000, "closing": 4000},
            ],
        },
    }


def make_hr_data(user: str, hub_project: str, salary: float, amount: float) -> dict:
    """What TBO Smart's hub_reports.get_hr_data answers for one month: `user` is an
    Employee of Delivery earning `salary` a month, with one day of Casual Leave (reason
    "Fever", 7 days left) and 20 days present; `hub_project` is a Monthly project worth
    `amount`. The viewer may see reasons and salaries."""
    return {
        "currency": "INR",
        "access": {"leave_reasons": True, "salaries": True},
        "working_days": 22,
        "employees": [
            {
                "user": user,
                "employee": "HR-EMP-TEST",
                "employee_name": user,
                "department": "Delivery",
                "designation": "Analyst",
                "date_of_joining": "2025-01-01",
            }
        ],
        "leaves": [
            {
                "user": user,
                "employee": "HR-EMP-TEST",
                "leave_type": "Casual Leave",
                "from_date": "2026-01-05",
                "to_date": "2026-01-05",
                "days": 1,
                "half_day": 0,
                "reason": "Fever",
            }
        ],
        "leave_balances": {"HR-EMP-TEST": {"Casual Leave": 7}},
        "attendance": {
            "HR-EMP-TEST": {
                "present": 20,
                "absent": 0,
                "half_day": 0,
                "on_leave": 1,
                "work_from_home": 0,
            }
        },
        "salaries": {user: salary},
        "projects": {
            hub_project: {
                "amount": amount,
                "currency": "INR",
                "billing_type": "Monthly",
                "proposal": "PROP-TEST",
                "quotation": "QTN-TEST",
                "customer": None,
            }
        },
    }


def make_hrms_rows(today) -> dict[str, list[dict]]:
    """HRMS on the ERP site, around `today`, for FakeCRM.hr_rows: an open Developer
    vacancy (2 posts) with two applicants (one Open, one Accepted) and a closed one with
    one; Asha's interview in two days and one held five days ago; an offer waiting; last
    month's and this month's salary slips (two people, one in Delivery, a draft among
    them); an appraisal cycle in progress with two appraisals scored 4 and 3; and one
    leave application waiting for approval."""
    from frappe.utils import add_days, add_months, get_first_day, getdate

    today = getdate(today)
    this_month = get_first_day(today)
    last_month = get_first_day(add_months(today, -1))

    def slip(name, employee, department, start, gross, net, docstatus=1):
        return {
            "name": name,
            "employee": employee,
            "employee_name": employee.title(),
            "department": department,
            "start_date": start,
            "end_date": add_days(add_months(start, 1), -1),
            "gross_pay": gross,
            "total_deduction": gross - net,
            "net_pay": net,
            "status": "Submitted" if docstatus else "Draft",
            "docstatus": docstatus,
            "currency": "INR",
        }

    return {
        "Job Opening": [
            {
                "name": "HR-OPN-DEV",
                "job_title": "Developer",
                "designation": "Developer",
                "department": "Delivery",
                "status": "Open",
                "planned_vacancies": 2,
                "posted_on": add_days(today, -10),
                "closes_on": add_days(today, 20),
            },
            {"name": "HR-OPN-OLD", "job_title": "Old role", "status": "Closed"},
        ],
        "Job Applicant": [
            {
                "name": "HR-APP-ASHA",
                "applicant_name": "Asha",
                "job_title": "HR-OPN-DEV",
                "status": "Open",
            },
            {
                "name": "HR-APP-BEN",
                "applicant_name": "Ben",
                "job_title": "HR-OPN-DEV",
                "status": "Accepted",
            },
            {
                "name": "HR-APP-CY",
                "applicant_name": "Cy",
                "job_title": "HR-OPN-OLD",
                "status": "Open",
            },
        ],
        "Interview": [
            {
                "name": "HR-INT-1",
                "job_applicant": "HR-APP-ASHA",
                "job_opening": "HR-OPN-DEV",
                "interview_round": "Technical",
                "scheduled_on": add_days(today, 2),
                "from_time": "9:30:00",
                "to_time": "10:15:00",
                "status": "Pending",
            },
            {
                "name": "HR-INT-0",
                "job_applicant": "HR-APP-BEN",
                "job_opening": "HR-OPN-DEV",
                "interview_round": "HR",
                "scheduled_on": add_days(today, -5),
                "status": "Cleared",
            },
        ],
        "Job Offer": [
            {
                "name": "HR-OFF-1",
                "job_applicant": "HR-APP-BEN",
                "applicant_name": "Ben",
                "designation": "Developer",
                "status": "Awaiting Response",
                "offer_date": add_days(today, -1),
            }
        ],
        "Salary Slip": [
            slip("SAL-OLD-A", "anu", "Delivery", last_month, 50000, 45000),
            slip("SAL-OLD-B", "bala", "Sales", last_month, 40000, 36000),
            slip("SAL-NEW-A", "anu", "Delivery", this_month, 52000, 47000),
            slip("SAL-NEW-B", "bala", "Sales", this_month, 40000, 36000, docstatus=0),
        ],
        "Appraisal Cycle": [
            {
                "name": "CYCLE-OLD",
                "cycle_name": "2025",
                "start_date": add_months(today, -14),
                "status": "Completed",
            },
            {
                "name": "CYCLE-NOW",
                "cycle_name": "2026",
                "start_date": add_months(today, -2),
                "status": "In Progress",
            },
        ],
        "Appraisal": [
            {
                "name": "APR-1",
                "employee": "anu",
                "employee_name": "Anu",
                "department": "Delivery",
                "appraisal_cycle": "CYCLE-NOW",
                "status": "Completed",
                "final_score": 4,
                "docstatus": 1,
            },
            {
                "name": "APR-2",
                "employee": "bala",
                "employee_name": "Bala",
                "department": "Sales",
                "appraisal_cycle": "CYCLE-NOW",
                "status": "Submitted",
                "final_score": 3,
                "docstatus": 1,
            },
            {
                "name": "APR-OLD",
                "employee": "anu",
                "employee_name": "Anu",
                "department": "Delivery",
                "appraisal_cycle": "CYCLE-OLD",
                "status": "Completed",
                "final_score": 5,
                "docstatus": 1,
            },
        ],
        "Leave Application": [
            {
                "name": "LA-WAITING",
                "employee": "anu",
                "employee_name": "Anu",
                "department": "Delivery",
                "leave_type": "Casual Leave",
                "from_date": add_days(today, 5),
                "to_date": add_days(today, 6),
                "total_leave_days": 2,
                "half_day": 0,
                "status": "Open",
                "posting_date": add_days(today, -1),
                "docstatus": 0,
                "description": "Family function",
            },
            {
                "name": "LA-DONE",
                "employee": "bala",
                "employee_name": "Bala",
                "leave_type": "Sick Leave",
                "from_date": today,
                "to_date": today,
                "status": "Approved",
                "docstatus": 1,
            },
        ],
    }


def make_hrms_journey_rows(today) -> dict[str, list[dict]]:
    """HRMS on the ERP site for the employee journey's steps (helpdesk.api.hr_steps), around
    `today`, for FakeCRM.hr_rows (no Travel Request doctype):
    - Employees: Anu (Delivery) active, three years in five days' time, a birthday in
      three days; Bala (Sales) joining today with probation ending in ten days, onboarding
      with one task overdue; Cy (Sales) leaving today, with a separation under way and an
      unpaid full and final statement.
    - Today's attendance: Anu present and late, Bala absent; one shift request waiting.
    - Grievances: one open (its subject is private), one resolved today, one invalid.
    - Expense claims today: one draft, one approved, one rejected; an advance paid out and
      not settled; an employee loan disbursed.
    - A goal past its end date, one performance feedback in draft, and an additional
      salary this month (another cancelled)."""
    from frappe.utils import add_days, add_months, add_years, getdate

    today = getdate(today)

    def employee(name, employee_name, department, status, joined, **more):
        return {
            "name": name,
            "employee_name": employee_name,
            "department": department,
            "designation": "Executive",
            "status": status,
            "date_of_joining": joined,
            "date_of_birth": None,
            "relieving_date": None,
            "final_confirmation_date": None,
            **more,
        }

    return {
        "Employee": [
            employee(
                "EMP-ANU",
                "Anu",
                "Delivery",
                "Active",
                add_years(add_days(today, 5), -3),
                date_of_birth=add_years(add_days(today, 3), -30),
            ),
            employee(
                "EMP-BALA",
                "Bala",
                "Sales",
                "Active",
                today,
                final_confirmation_date=add_days(today, 10),
            ),
            employee(
                "EMP-CY",
                "Cy",
                "Sales",
                "Left",
                add_years(today, -5),
                relieving_date=today,
            ),
        ],
        "Employee Onboarding": [
            {
                "name": "ONB-BALA",
                "employee": "EMP-BALA",
                "employee_name": "Bala",
                "department": "Sales",
                "date_of_joining": today,
                "boarding_status": "Pending",
                "project": "PROJ-ONB",
                "docstatus": 0,
            },
            {
                "name": "ONB-DONE",
                "employee_name": "Anu",
                "boarding_status": "Completed",
                "project": "PROJ-DONE",
                "docstatus": 1,
            },
        ],
        "Task": [
            {
                "name": "T-LATE",
                "project": "PROJ-ONB",
                "status": "Open",
                "exp_end_date": add_days(today, -1),
            },
            {
                "name": "T-DONE",
                "project": "PROJ-ONB",
                "status": "Completed",
                "exp_end_date": add_days(today, -1),
            },
        ],
        "Attendance": [
            {
                "name": "ATT-ANU",
                "employee": "EMP-ANU",
                "employee_name": "Anu",
                "attendance_date": today,
                "status": "Present",
                "late_entry": 1,
                "docstatus": 1,
            },
            {
                "name": "ATT-BALA",
                "employee": "EMP-BALA",
                "employee_name": "Bala",
                "attendance_date": today,
                "status": "Absent",
                "docstatus": 1,
            },
            {
                "name": "ATT-OLD",
                "employee": "EMP-BALA",
                "employee_name": "Bala",
                "attendance_date": add_days(today, -1),
                "status": "Present",
                "docstatus": 1,
            },
        ],
        "Shift Request": [
            {"name": "SR-WAIT", "employee_name": "Anu", "docstatus": 0},
            {"name": "SR-DONE", "employee_name": "Anu", "docstatus": 1},
        ],
        "Employee Grievance": [
            {
                "name": "GRV-OPEN",
                "raised_by": "EMP-ANU",
                "employee_name": "Anu",
                "subject": "A private matter",
                "date": add_days(today, -2),
                "status": "Open",
                "docstatus": 0,
            },
            {
                "name": "GRV-DONE",
                "raised_by": "EMP-BALA",
                "employee_name": "Bala",
                "status": "Resolved",
                "resolution_date": today,
                "docstatus": 1,
            },
            {"name": "GRV-NO", "status": "Invalid", "docstatus": 1},
        ],
        "Expense Claim": [
            {
                "name": "EXP-DRAFT",
                "employee_name": "Anu",
                "posting_date": today,
                "total_claimed_amount": 1200,
                "approval_status": "Draft",
                "docstatus": 0,
            },
            {
                "name": "EXP-OK",
                "employee_name": "Anu",
                "posting_date": today,
                "approval_status": "Approved",
                "docstatus": 1,
            },
            {
                "name": "EXP-NO",
                "employee_name": "Bala",
                "posting_date": today,
                "approval_status": "Rejected",
                "docstatus": 0,
            },
        ],
        "Employee Advance": [
            {
                "name": "ADV-OPEN",
                "employee_name": "Anu",
                "posting_date": today,
                "advance_amount": 5000,
                "pending_amount": 5000,
                "status": "Paid",
                "docstatus": 1,
            },
            {"name": "ADV-DONE", "status": "Claimed", "docstatus": 1},
        ],
        "Loan": [
            {
                "name": "LOAN-1",
                "applicant_type": "Employee",
                "applicant_name": "Anu",
                "status": "Disbursed",
                "docstatus": 1,
            }
        ],
        "Employee Separation": [
            {
                "name": "SEP-CY",
                "employee": "EMP-CY",
                "employee_name": "Cy",
                "boarding_status": "In Process",
                "resignation_letter_date": add_days(today, -30),
                "docstatus": 0,
            }
        ],
        "Full and Final Statement": [
            {
                "name": "FNF-CY",
                "employee_name": "Cy",
                "status": "Unpaid",
                "docstatus": 0,
            },
            {"name": "FNF-OLD", "status": "Paid", "docstatus": 1},
        ],
        "Goal": [
            {
                "name": "GOAL-LATE",
                "status": "In Progress",
                "end_date": add_days(today, -2),
                "is_group": 0,
            },
            {
                "name": "GOAL-DONE",
                "status": "Completed",
                "end_date": add_days(today, -2),
                "is_group": 0,
            },
        ],
        "Employee Performance Feedback": [{"name": "EPF-1", "docstatus": 0}],
        "Additional Salary": [
            {"name": "ADS-1", "payroll_date": today, "docstatus": 1},
            {"name": "ADS-OFF", "payroll_date": today, "docstatus": 2},
        ],
    }


def make_hrms_recruitment_rows(
    first, recruiter: str, other: str
) -> dict[str, list[dict]]:
    """HRMS recruitment on the ERP site for the month starting `first` and the one before,
    for FakeCRM.hr_rows:
    - Vacancies: Developer (2 posts, open since before last month), QA (1 post, posted
      this month) and Support (closed last month).
    - This month: Asha (Developer, a Referral, recorded by `recruiter`) interviewed and
      cleared 10:00–10:30; Ben (QA, from the Website, recorded by `other`) with an
      interview pending; Chen offered (accepted) and joined.
    - Last month: Chen (Developer, recorded by `recruiter`) applied and cleared an
      interview."""
    from frappe.utils import add_days, getdate

    first = getdate(first)
    earlier = add_days(first, -5)

    def applicant(name, who, opening, source, status, on, owner):
        return {
            "name": name,
            "applicant_name": who,
            "job_title": opening,
            "designation": None,
            "status": status,
            "source": source,
            "creation": f"{on} 11:00:00",
            "owner": owner,
        }

    def interview(name, applicant, on, status, owner, times=(None, None)):
        return {
            "name": name,
            "job_applicant": applicant,
            "job_opening": None,
            "interview_round": "Technical",
            "scheduled_on": on,
            "from_time": times[0],
            "to_time": times[1],
            "status": status,
            "owner": owner,
        }

    return {
        "Job Opening": [
            {
                "name": "REC-DEV",
                "job_title": "Developer",
                "department": "Delivery",
                "status": "Open",
                "planned_vacancies": 2,
                "posted_on": add_days(first, -40),
            },
            {
                "name": "REC-QA",
                "job_title": "QA",
                "department": "Delivery",
                "status": "Open",
                "planned_vacancies": 1,
                "posted_on": first,
            },
            {
                "name": "REC-SUP",
                "job_title": "Support",
                "department": "Support",
                "status": "Closed",
                "planned_vacancies": 1,
                "posted_on": add_days(first, -60),
                "closed_on": earlier,
            },
        ],
        "Job Applicant": [
            applicant(
                "APP-ASHA", "Asha", "REC-DEV", "Referral", "Open", first, recruiter
            ),
            applicant("APP-BEN", "Ben", "REC-QA", "Website", "Open", first, other),
            applicant(
                "APP-CHEN",
                "Chen",
                "REC-DEV",
                "Referral",
                "Accepted",
                earlier,
                recruiter,
            ),
        ],
        "Interview": [
            interview(
                "INT-ASHA",
                "APP-ASHA",
                first,
                "Cleared",
                recruiter,
                ("10:00:00", "10:30:00"),
            ),
            interview("INT-BEN", "APP-BEN", first, "Pending", other),
            interview("INT-CHEN", "APP-CHEN", earlier, "Cleared", recruiter),
        ],
        "Job Offer": [
            {
                "name": "OFF-CHEN",
                "job_applicant": "APP-CHEN",
                "applicant_name": "Chen",
                "designation": "Developer",
                "status": "Accepted",
                "offer_date": first,
                "owner": recruiter,
            }
        ],
        "Employee": [
            {
                "name": "EMP-CHEN",
                "employee_name": "Chen",
                "designation": "Developer",
                "department": "Delivery",
                "date_of_joining": first,
                "job_applicant": "APP-CHEN",
            }
        ],
    }


def make_project_finance(
    hub_project: str, amount: float, paid: float, due, terms: list[tuple] = ()
) -> dict:
    """What TBO Smart's hub_reports.get_project_finance answers: `hub_project` is a Fixed
    project worth `amount` with one invoice for all of it, `paid` of it received and the
    rest due on `due` (an overdue invoice when `due` is past); `terms` are its quotation's
    payment terms, (name, % of the amount)."""
    from frappe.utils import getdate, nowdate

    owed = amount - paid
    overdue = owed if owed and getdate(due) < getdate(nowdate()) else 0
    return {
        "currency": "INR",
        "projects": {
            hub_project: {
                "amount": amount,
                "currency": "INR",
                "billing_type": "Fixed",
                "quotation": "QTN-PROJECT-1",
                "customer": "Acme",
                "invoiced": amount,
                "received": paid,
                "outstanding": owed,
                "overdue": overdue,
                "next_due": str(due) if owed else None,
                "terms": [
                    {"term": term, "portion": share, "amount": amount * share / 100}
                    for term, share in terms
                ],
                "invoices": [
                    {
                        "name": "ACC-SINV-PROJECT-1",
                        "posting_date": str(due),
                        "due_date": str(due),
                        "grand_total": amount,
                        "outstanding_amount": owed,
                        "status": "Overdue" if overdue else "Unpaid",
                    }
                ],
            }
        },
    }


def frappe_16_controller_check(doc, ptype, user=None, debug=False) -> bool:
    """Frappe 16's `has_controller_permissions`, for tests on Frappe 15: every has_permission
    hook of the doctype and of "*" is asked, and any falsy answer (None too) refuses."""
    hooks = frappe.get_hooks("has_permission")
    methods = hooks.get(doc.doctype, []) + hooks.get("*", [])
    return all(
        frappe.call(method, doc=doc, ptype=ptype, user=user)
        for method in reversed(methods)
    )


def make_careers_crm():
    """An ERP site with one published Job Opening for the careers site (helpdesk.api.careers):
    `get_list` and `call` are mocks that record their calls, and a method in
    `failing_methods` raises CRMError."""
    from unittest.mock import MagicMock

    from helpdesk.integrations.crm.client import CRMError

    crm = FakeCRM()
    crm.hr_rows["Job Opening"] = [
        {
            "name": "HR-OPN-CAREERS",
            "job_title": "Graphic designer",
            "company": "TBO India",
            "department": "DIGITAL MARKETING - IND",
            "employment_type": "Full-time",
            "location": "Kozhikode",
            "description": "<p>Design posters</p><script>alert(1)</script>",
            "posted_on": "2026-12-19 10:34:09",
            "closes_on": None,
            "currency": "INR",
            "lower_range": 20000,
            "upper_range": 30000,
            "salary_per": "Month",
            "publish_salary_range": 0,
        }
    ]
    crm.failing_methods = set()

    def answer(method, post=False, **params):
        if method in crm.failing_methods:
            raise CRMError("refused")
        return {"name": "applicant"}

    crm.get_list = MagicMock(side_effect=crm.get_list)
    crm.get_doc = MagicMock(return_value={"name": "Website Listing"})
    crm.call = MagicMock(side_effect=answer)
    return crm


def render_careers(opening: str | None = None) -> str:
    """The careers site's HTML as a visitor gets it: its list, or one opening's page."""
    from helpdesk.www.careers import get_context

    def visit():
        # set here: switching the user empties form_dict
        frappe.local.form_dict = frappe._dict(opening=opening)
        return frappe.render_template(
            "helpdesk/www/careers.html", get_context(frappe._dict())
        )

    return run_as_user("Guest", visit)


class FakeRecruitmentERP:
    """An ERP site's Job Applicants, Job Openings and Interviews for the recruitment emails
    (helpdesk.recruitment_emails), with the filters they use. `error` is raised by every
    read."""

    def __init__(self):
        self.rows = {
            "Job Opening": [
                {
                    "name": "HR-OPN-1",
                    "job_title": "Graphic designer",
                    "company": "TBO India",
                }
            ],
            "Job Applicant": [],
            "Interview": [],
            "Interview Type": [{"name": "HR round"}, {"name": "Technical"}],
        }
        self.error: Exception | None = None
        self.base = "https://erp.example"
        self.clock = 0

    def add(self, doctype: str, name: str, **values) -> dict:
        """A new record, each created a minute after the one before."""
        self.clock += 1
        row = {
            "name": name,
            "docstatus": 0,
            "creation": f"2026-12-26 10:{self.clock:02}:00.000000",
            **values,
        }
        self.rows[doctype].append(row)
        return row

    def add_applicant(self, name: str = "asha@example.com", **values) -> dict:
        return self.add(
            "Job Applicant",
            name,
            **{
                "applicant_name": "Asha Rao",
                "email_id": "asha@example.com",
                "job_title": "HR-OPN-1",
                "source": "Website Listing",
                **values,
            },
        )

    def add_interview(self, name: str, starts, **values) -> dict:
        """An interview of asha@example.com's at `starts`, HRMS 16's fields."""
        return self.add(
            "Interview",
            name,
            **{
                "job_applicant": "asha@example.com",
                "job_opening": "HR-OPN-1",
                "interview_type": "HR round",
                "status": "Pending",
                "scheduled_on": str(starts.date()),
                "from_time": str(starts.time()),
                "modified": "1",
                "interview_details": [],
                **values,
            },
        )

    def get_page(
        self, doctype, fields, filters=None, order_by="", start=0, page_length=500
    ):
        if self.error:
            raise self.error
        tests = {
            "=": lambda a, b: a == b,
            "!=": lambda a, b: a != b,
            ">": lambda a, b: str(a) > str(b),
            ">=": lambda a, b: str(a) >= str(b),
            "<": lambda a, b: str(a) < str(b),
        }
        rows = [
            r
            for r in self.rows[doctype]
            if all(tests[op](r.get(field), value) for field, op, value in filters or [])
        ]
        if order_by == "creation desc":
            rows = rows[::-1]
        # a list never holds a table's rows
        return [
            {k: v for k, v in r.items() if k != "interview_details"}
            for r in rows[start : start + page_length]
        ]

    def get_list(self, doctype, fields, filters=None):
        if self.error:
            raise self.error
        return self.rows.get(doctype, [])

    def get_doc(self, doctype, name):
        if self.error:
            raise self.error
        return next((r for r in self.rows[doctype] if r["name"] == name), None)

    def call(self, method, post=False, **params):
        if self.error:
            raise self.error
        return {"time_zone": "Asia/Kolkata"}


def fake_erp_offer(crm, name: str, **values) -> dict:
    """A Job Offer on the FakeCRM `crm`, sent and awaiting the answer unless `values` say
    otherwise: TBO Smart's hub_hr reads and saves the returned dict."""
    offer = {
        "doctype": "Job Offer",
        "name": name,
        "creation": "2026-12-26 10:00:00",
        "docstatus": 1,
        "status": "Awaiting Response",
        "applicant_name": "Asha Rao",
        "applicant_email": "asha@example.com",
        "designation": "Sales Executive",
        "company": "TBO India",
        **values,
    }

    def answer(**_asked):
        return {"doc": dict(offer), "permissions": {"save": not offer["docstatus"]}}

    def save(doc, action, **_asked):
        offer.update(doc)
        if action == "Submit":
            offer.update(docstatus=1, status="Ready to Send")
        return answer()

    crm.lead_answers.update(
        get_hr_doc=answer,
        save_hr_doc=save,
        attach_hr_file={"file_url": "/private/files/offer.pdf"},
        get_hr_rows={"rows": []},
    )
    return offer
