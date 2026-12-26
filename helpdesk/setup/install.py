from datetime import datetime

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.permissions import add_permission, update_permission_property

from helpdesk.amc import ensure_amc_defaults
from helpdesk.api.customization import (
    ensure_ticket_type as ensure_customization_ticket_type,
)
from helpdesk.consts import DEFAULT_ARTICLE_CATEGORY
from helpdesk.content_options import ensure_default_content_options
from helpdesk.content_team import ensure_role as ensure_content_team_role
from helpdesk.helpdesk.doctype.hd_content_occasion.hd_content_occasion import (
    ensure_default_occasions,
)
from helpdesk.helpdesk.doctype.hd_department.hd_department import (
    ensure_default_departments,
)
from helpdesk.helpdesk.doctype.hd_signoff_template.hd_signoff_template import (
    ensure_default_signoff_templates,
)
from helpdesk.intake import ensure_intake_defaults
from helpdesk.setup.default_views import add_default_views
from helpdesk.setup.form_scripts import install_form_scripts

from .default_template import create_default_template
from .file import create_helpdesk_folder
from .ticket_feedback import create_ticket_feedback_options
from .ticket_type import create_fallback_ticket_type, create_ootb_ticket_types
from .welcome_ticket import create_welcome_ticket

# Project User roles; helpdesk.tasky.api.CATEGORY_TO_ROLE maps task categories to them
PROJECT_ROLES = (
    "Project Manager",
    "Functional Consultant",
    "Developer",
    "DevOps Engineer",
    "Support Engineer",
    "Digital Marketing Specialist",
    "Social Media Executive",
    "Content Writer / Copywriter",
    "Graphic Designer",
    "Videographer cum Editor",
    "Motion Graphics Artist / Animator",
    "Project Coordinator",
)
PROJECT_ROLE_OPTIONS = "\n".join(PROJECT_ROLES)
# keep in step with HD Task Template Task.category and CATEGORIES in desk/src/pages/tasky/taskMeta.ts
TASK_CATEGORIES = (
    "Functional",
    "Development",
    "DevOps",
    "Support",
    "Digital Marketing",
    "Social Media",
    "Content Writing",
    "Graphic Design",
    "Video",
    "Motion Graphics",
    "Coordination",
    "Common",
)
TASK_CATEGORY_OPTIONS = "\n".join(TASK_CATEGORIES)


def after_install():
    create_custom_fields(get_custom_fields())
    add_default_status()
    add_default_agent_status()
    add_default_categories_and_articles()
    add_default_ticket_priorities()
    add_default_sla()
    add_default_agent_groups()
    update_agent_role_permissions()
    add_agent_manager_permissions()
    setup_customer_role()
    add_default_assignment_rule()
    create_default_template()
    create_fallback_ticket_type()
    create_helpdesk_folder()
    create_ootb_ticket_types()
    create_welcome_ticket()
    create_ticket_feedback_options()
    add_property_setters()
    add_website_settings_permission()
    add_default_views()
    install_form_scripts()
    ensure_content_team_role()
    ensure_default_occasions()
    ensure_default_departments()
    ensure_default_signoff_templates()
    ensure_default_content_options()
    ensure_customization_ticket_type()
    ensure_intake_defaults()
    ensure_copilot_roles_and_users()
    ensure_inbox_purposes()
    ensure_amc_defaults()
    # phase 36.2: the numbers of direct chats and messages (helpdesk/channels); a sequence is DDL,
    # which commits, so it comes last with the index
    ensure_chat_numbers()
    # Always keep this at last, because sql_ddl makes the db commit
    add_fts_index()


def ensure_chat_numbers():
    from helpdesk.channels import ensure_numbers

    ensure_numbers()


def ensure_inbox_purposes():
    """The starting set of purposes (phase 34, decision 2), each with its AI off; the owner edits
    them. A new site gets them here; an existing one from a patch."""
    from helpdesk.inbox_purposes import ensure_starting_set

    ensure_starting_set()


def ensure_copilot_roles_and_users():
    """The Copilot Worker role, the Teams bot user and the watcher's user (TBO Monitor), made at
    install as well as on migrate (helpdesk.setup.after_migrate): a new site, a test site among
    them, has them before its first migrate."""
    from helpdesk.api.copilot_worker import ensure_role as ensure_worker_role
    from helpdesk.copilot.teams import ensure_bot_user as ensure_teams_bot_user
    from helpdesk.monitor import ensure_user as ensure_monitor_user

    ensure_worker_role()
    ensure_teams_bot_user()
    ensure_monitor_user()


def add_default_categories_and_articles():
    category = frappe.db.exists("HD Article Category", DEFAULT_ARTICLE_CATEGORY)
    if not category:
        category = frappe.get_doc(
            {
                "doctype": "HD Article Category",
                "category_name": DEFAULT_ARTICLE_CATEGORY,
            }
        ).insert()
        category = category.name
    # TODO: create 4 articles sharing information about helpdesk
    frappe.get_doc(
        {
            "doctype": "HD Article",
            "title": "Introduction",
            "content": "Content for your Article",
            "category": category,
            "published": False,
        }
    ).insert()


def add_default_sla():
    add_default_ticket_priorities()
    add_default_holiday_list()
    if frappe.db.exists("HD Service Level Agreement", "Default"):
        return
    sla_doc = frappe.new_doc("HD Service Level Agreement")

    sla_doc.service_level = "Default"
    sla_doc.document_type = "HD Ticket"
    sla_doc.default_sla = 1
    sla_doc.enabled = 1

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

    sla_doc.append("priorities", low_priority)
    sla_doc.append("priorities", medium_priority)
    sla_doc.append("priorities", high_priority)
    sla_doc.append("priorities", urgent_priority)

    sla_doc.holiday_list = "Default"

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

    sla_doc.insert()


def add_default_holiday_list():
    if frappe.db.exists("HD Service Holiday List", "Default"):
        return
    frappe.get_doc(
        {
            "doctype": "HD Service Holiday List",
            "holiday_list_name": "Default",
            "from_date": datetime.strptime(f"Jan 1 {datetime.now().year}", "%b %d %Y"),
            "to_date": datetime.strptime(
                f"Jan 1 {datetime.now().year + 1}", "%b %d %Y"
            ),
        }
    ).insert()


def add_default_ticket_priorities():
    ticket_priorities = {
        "Urgent": 100,
        "High": 200,
        "Medium": 300,
        "Low": 400,
    }

    for priority in ticket_priorities:
        if frappe.db.exists("HD Ticket Priority", priority):
            continue

        doc = frappe.new_doc("HD Ticket Priority")
        doc.name = priority
        doc.integer_value = ticket_priorities[priority]
        doc.insert()


def add_default_agent_groups():
    agent_groups = ["Billing", "Product Experts"]

    for agent_group in agent_groups:
        if not frappe.db.exists("HD Team", agent_group):
            agent_group_doc = frappe.new_doc("HD Team")
            agent_group_doc.team_name = agent_group
            agent_group_doc.insert(ignore_mandatory=True)


def update_agent_role_permissions():
    if frappe.db.exists("Role", "Agent"):
        agent_role_doc = frappe.get_doc("Role", "Agent")
        agent_role_doc.search_bar = True
        agent_role_doc.notifications = True
        agent_role_doc.list_sidebar = True
        agent_role_doc.bulk_actions = True
        agent_role_doc.view_switcher = True
        agent_role_doc.form_sidebar = True
        agent_role_doc.form_sidebar = True
        agent_role_doc.timeline = True
        agent_role_doc.dashboard = True
        agent_role_doc.save()

        add_permission("File", "Agent", 0)
        add_permission("Contact", "Agent", 0)
        add_permission("Email Account", "Agent", 0)
        add_permission("Communication", "Agent", 0)


def add_agent_manager_permissions():
    if not frappe.db.exists("Role", "Agent Manager"):
        return
    doc_to_permissions = {
        "Email Account": ["create", "delete", "write"],
        "File": ["create", "delete", "write"],
        "Contact": ["create", "delete", "write", "select"],
        "Communication": ["create", "delete", "write"],
        "User Invitation": ["create", "write"],
        "Role": [],
        "Assignment Rule": ["create", "delete", "write"],
    }
    for dt in doc_to_permissions.keys():
        # this adds read permission to the role
        add_permission(dt, "Agent Manager")
        for p in doc_to_permissions[dt]:
            update_permission_property(dt, "Agent Manager", 0, p, 1)


def setup_customer_role(fresh_install=True):
    customer_roles = ["HD Customer", "HD Customer Manager"]
    for role_name in customer_roles:
        if frappe.db.exists("Role", role_name):
            role_doc = frappe.get_doc("Role", role_name)
        else:
            role_doc = frappe.new_doc("Role")
            role_doc.role_name = role_name
        role_doc.home_page = "/helpdesk"
        role_doc.desk_access = 0
        role_doc.save()

    if fresh_install:
        portal_settings = frappe.get_single("Portal Settings")
        portal_settings.default_role = "HD Customer"
        portal_settings.default_portal_home = "/helpdesk"
        portal_settings.save()


def add_website_settings_permission():
    doctype = "Website Settings"
    role = "System Manager"
    permissions = ["create", "write", "delete"]
    add_permission(doctype, role)
    for p in permissions:
        update_permission_property(doctype, role, 0, p, 1)


def add_default_assignment_rule():
    support_settings = frappe.get_doc("HD Settings")
    support_settings.create_base_support_rotation()


def add_property_setters():
    if not frappe.db.exists("Property Setter", {"name": "Contact-main-search_fields"}):
        doc = frappe.new_doc("Property Setter")
        doc.doctype_or_field = "DocType"
        doc.doc_type = "Contact"
        doc.property = "search_fields"
        doc.property_type = "Data"
        doc.value = "email_id"
        doc.insert()

    add_assignment_rule_property_setters()


def get_custom_fields():
    """Helpdesk specific custom fields.

    Also applied on every migrate (helpdesk.setup.after_migrate calls
    create_custom_fields, which updates existing fields), so a changed option list
    such as a new Task category reaches existing sites without a patch.
    """
    return {
        # Connect with Microsoft 365 (phase 44, helpdesk/channels/mail_signin.py)
        "Email Account": [
            {
                "fieldname": "hd_mailbox_status",
                "fieldtype": "Small Text",
                "label": "Microsoft 365 Sign-in",
                "read_only": 1,
                "no_copy": 1,
                "insert_after": "connected_user",
                "depends_on": "eval:doc.hd_mailbox_status",
                "description": "How the last Connect with Microsoft 365 went.",
            },
            {
                "fieldname": "hd_connected_since",
                "fieldtype": "Datetime",
                "label": "Connected Since",
                "read_only": 1,
                "no_copy": 1,
                "insert_after": "hd_mailbox_status",
                "depends_on": "eval:doc.hd_connected_since",
                "description": "When the Microsoft 365 sign-in started this account reading mail. "
                "A new mail sent before it stays in the mailbox; replies to threads always come in.",
            },
        ],
        "File": [
            {
                "fieldname": "hd_s3_key",
                "fieldtype": "Data",
                "label": "S3 Key",
                "read_only": 1,
                "no_copy": 1,
                "insert_after": "file_url",
                "search_index": 1,
                "description": "Where this file is kept in the S3 bucket (HD File Storage Settings)",
            },
        ],
        "Assignment Rule": [
            {
                "description": "Autogenerated field by Helpdesk App",
                "fieldname": "assign_condition_json",
                "fieldtype": "Code",
                "label": "Assign Condition JSON",
                "insert_after": "assign_condition",
                "depends_on": "eval: doc.assign_condition_json",
            },
            {
                "description": "Autogenerated field by Helpdesk App",
                "fieldname": "unassign_condition_json",
                "fieldtype": "Code",
                "label": "Unassign Condition JSON",
                "insert_after": "unassign_condition",
                "depends_on": "eval: doc.unassign_condition_json",
            },
        ],
        "User Invitation": [
            {
                "fieldname": "contact",
                "label": "Contact",
                "fieldtype": "Link",
                "options": "Contact",
                "insert_after": "roles",
                "set_only_once": 1,
            },
            {
                "fieldname": "customer",
                "label": "Customer",
                "fieldtype": "Link",
                "options": "HD Customer",
                "insert_after": "contact",
                "set_only_once": 1,
            },
            # a division admin's invite: the person joins this division with this role
            # when they accept (docs/companies.md, "Agents of a division")
            {
                "fieldname": "division",
                "label": "Division",
                "fieldtype": "Link",
                "options": "HD Division",
                "insert_after": "customer",
                "set_only_once": 1,
            },
            {
                "fieldname": "division_role",
                "label": "Division role",
                "fieldtype": "Data",
                "insert_after": "division",
                "set_only_once": 1,
            },
            # an HR Manager's invite: the team wall the person gets when they accept
            # (docs/employee-onboarding.md)
            {
                "fieldname": "department_wall",
                "label": "Department wall",
                "fieldtype": "Link",
                "options": "Role",
                "insert_after": "division_role",
                "set_only_once": 1,
            },
        ],
        "User": [
            {
                # a chime with a new ticket's notice, set by the person in
                # Settings → Preferences (docs/ticket-owners.md#notification)
                "fieldname": "hd_new_ticket_sound",
                "fieldtype": "Check",
                "label": "Sound for New Tickets",
                "default": "0",
                "insert_after": "mute_sounds",
            },
        ],
        "Communication": [
            {
                # an agent sent this reply from an AI draft (it is still their reply);
                # existing sites get it from setup.after_migrate on the next migrate
                "fieldname": "custom_ai_drafted",
                "fieldtype": "Check",
                "label": "AI Drafted",
                "insert_after": "sent_or_received",
                "read_only": 1,
                "no_copy": 1,
            },
        ],
        "Task": [
            {
                # the description was written by the AI and nobody has edited it since
                "fieldname": "custom_ai_description",
                "fieldtype": "Check",
                "label": "AI Drafted Description",
                "insert_after": "description",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                # the watcher's follow-up key: one open task per slow-burning issue (helpdesk/monitor.py)
                "fieldname": "custom_monitor_key",
                "fieldtype": "Data",
                "label": "Monitor key",
                "insert_after": "custom_ai_description",
                "read_only": 1,
                "no_copy": 1,
                "search_index": 1,
            },
            {
                "fieldname": "custom_category",
                "fieldtype": "Select",
                "label": "Category",
                "options": TASK_CATEGORY_OPTIONS,
                "insert_after": "task_type",
                "in_list_view": 1,
                "in_standard_filter": 1,
            },
            {
                "fieldname": "custom_phase",
                "fieldtype": "Data",
                "label": "Phase",
                "insert_after": "custom_category",
                "in_list_view": 1,
            },
            {
                "fieldname": "custom_module",
                "fieldtype": "Data",
                "label": "Module",
                "insert_after": "custom_phase",
            },
            {
                "fieldname": "custom_estimated_hours",
                "fieldtype": "Float",
                "label": "Estimated Hours",
                "insert_after": "custom_module",
                "in_list_view": 1,
            },
            {
                "fieldname": "custom_actual_hours",
                "fieldtype": "Float",
                "label": "Actual Hours",
                "insert_after": "custom_estimated_hours",
            },
            {
                "fieldname": "custom_timer_start",
                "fieldtype": "Datetime",
                "label": "Timer Started",
                "insert_after": "custom_actual_hours",
                "read_only": 1,
            },
            {
                "fieldname": "custom_timer_elapsed",
                "fieldtype": "Float",
                "label": "Paused Timer (hrs)",
                "insert_after": "custom_timer_start",
                "read_only": 1,
            },
            {
                # whose timer is running, so a person has one at a time (time_sessions)
                "fieldname": "custom_timer_user",
                "fieldtype": "Link",
                "options": "User",
                "label": "Timer Of",
                "insert_after": "custom_timer_elapsed",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                # the schedule that created this task (docs/recurring-tasks.md)
                "fieldname": "custom_recurring_task",
                "fieldtype": "Link",
                "options": "HD Recurring Task",
                "label": "Recurring Task",
                "insert_after": "custom_timer_user",
                "read_only": 1,
                "no_copy": 1,
                "search_index": 1,
            },
            {
                # the date the schedule fell on: with the schedule, it keeps the daily
                # job from creating the same occurrence twice, even after the due date moves
                "fieldname": "custom_recurrence_date",
                "fieldtype": "Date",
                "label": "Recurrence Date",
                "insert_after": "custom_recurring_task",
                "read_only": 1,
                "no_copy": 1,
            },
        ],
        "HD Customer": [
            {
                "fieldname": "custom_copilot_section",
                "fieldtype": "Section Break",
                "label": "TBO Copilot",
                "insert_after": "country",
            },
            {
                "fieldname": "custom_copilot_enabled",
                "fieldtype": "Check",
                "label": "Copilot Enabled",
                "insert_after": "custom_copilot_section",
                "description": "A Copilot run starts for every new ticket of this customer",
            },
            {
                "fieldname": "custom_assigned_developer",
                "fieldtype": "Link",
                "options": "User",
                "label": "Assigned Developer (old)",
                "insert_after": "custom_copilot_enabled",
                "hidden": 1,
                "description": "Retired: Copilot uses the Ticket Owner (and the backup while the owner is away). Read only when a customer has no ticket owner",
            },
            {
                "fieldname": "custom_copilot_level",
                "fieldtype": "Select",
                "options": "\nDiagnose only\nExplain\nFix\nFix and data",
                "label": "Copilot Level",
                "insert_after": "custom_assigned_developer",
                "description": "How far Copilot may go on this customer's tickets: Diagnose only (the team sees the diagnosis), Explain (the customer sees stages and the explanations agents send), Fix (Copilot also writes fixes), Fix and data (a senior may also approve corrections to the customer's settings and data). Blank: the default in HDS Copilot Settings",
            },
            {
                "fieldname": "custom_copilot_watch",
                "fieldtype": "Check",
                "label": "Watch Errors",
                "default": "0",
                "insert_after": "custom_copilot_level",
                "description": "Copilot checks this customer's sites for new errors and opens a ticket for one before they report it (HDS Copilot Settings → Error Watch)",
            },
            # who Copilot goes to for this customer (helpdesk.copilot.people): set here, never in code
            {
                "fieldname": "custom_copilot_people_section",
                "fieldtype": "Section Break",
                "label": "Copilot People",
                "insert_after": "custom_copilot_watch",
                "description": "Who Copilot goes to for this customer. Empty places use HDS Copilot Settings → People",
            },
            {
                "fieldname": "custom_copilot_people",
                "fieldtype": "Table",
                "options": "HDS Copilot Role Person",
                "label": "Copilot People",
                "insert_after": "custom_copilot_people_section",
                "description": "Developer (empty: the Ticket Owner, then the Backup Ticket Owner), Fix Approver (empty: the developers) and Project Coordinator (empty: the common ones). Main first, then Fallback 1, 2 and 3; then the common people in HDS Copilot Settings → People. Senior, Leader, Infrastructure, Risk Alerts and Deploy Notices are set there, for every customer",
            },
            # Phase 22's fields, read by the Phase 23 patch into Copilot People, then kept hidden for one version
            {
                "fieldname": "custom_first_developer",
                "fieldtype": "Link",
                "options": "User",
                "label": "First Developer (before Phase 23)",
                "insert_after": "custom_copilot_people",
                "hidden": 1,
                "read_only": 1,
            },
            {
                "fieldname": "custom_second_developer",
                "fieldtype": "Link",
                "options": "User",
                "label": "Second Developer (before Phase 23)",
                "insert_after": "custom_first_developer",
                "hidden": 1,
                "read_only": 1,
            },
            {
                "fieldname": "custom_fix_approver",
                "fieldtype": "Link",
                "options": "User",
                "label": "Fix Approver (before Phase 23)",
                "insert_after": "custom_second_developer",
                "hidden": 1,
                "read_only": 1,
            },
            {
                "fieldname": "custom_copilot_column_people",
                "fieldtype": "Column Break",
                "insert_after": "custom_fix_approver",
                "hidden": 1,
            },
            {
                "fieldname": "custom_copilot_coordinators",
                "fieldtype": "Table",
                "options": "HDS Copilot Person",
                "label": "Project Coordinators (before Phase 23)",
                "insert_after": "custom_copilot_column_people",
                "hidden": 1,
                "read_only": 1,
            },
            # closes the Copilot sections, so the customer's own contact fields that follow are not
            # shown inside Copilot People
            {
                "fieldname": "custom_copilot_end_section",
                "fieldtype": "Section Break",
                "label": "Contact",
                "insert_after": "custom_copilot_coordinators",
            },
        ],
        "HD Ticket": [
            # the Messages section (phase 32, docs/messages.md): Meta's chats are tickets too, kept
            # apart from Support's; a known customer's ERP problem moves to Support
            {
                "fieldname": "custom_section",
                "fieldtype": "Select",
                "options": "Support\nMessages",
                "default": "Support",
                "label": "Section",
                "insert_after": "agent_group",
                "read_only": 1,
                "in_standard_filter": 1,
                "description": "Messages: a WhatsApp, Instagram, Facebook or website chat, handled in Messages. Support: everything else",
            },
            {
                "fieldname": "custom_came_in_by",
                "fieldtype": "Select",
                "options": "\nEmail\nPortal\nCustomer's ERP\nWhatsApp\nInstagram\nFacebook\nWebsite chat\nTelegram\nSMS\nOther chat",
                "label": "Came In By",
                "insert_after": "custom_section",
                "read_only": 1,
                "in_standard_filter": 1,
            },
            # phase 34 (docs/messages.md): what the chat or general-address email is about, where it
            # went and what came of it, for the Messages report
            {
                "fieldname": "custom_purpose",
                "fieldtype": "Link",
                "options": "HD Inbox Purpose",
                "label": "Purpose",
                "insert_after": "custom_came_in_by",
                "read_only": 1,
                "in_standard_filter": 1,
            },
            {
                "fieldname": "custom_ai_purpose",
                "fieldtype": "Link",
                "options": "HD Inbox Purpose",
                "label": "Purpose the AI Read",
                "insert_after": "custom_purpose",
                "read_only": 1,
            },
            {
                "fieldname": "custom_handover_reason",
                "fieldtype": "Data",
                "label": "AI Handed Over Because",
                "insert_after": "custom_ai_purpose",
                "read_only": 1,
            },
            {
                "fieldname": "custom_erp_lead",
                "fieldtype": "Data",
                "label": "ERP Lead",
                "insert_after": "custom_handover_reason",
                "read_only": 1,
            },
            {
                "fieldname": "custom_qcs_connection",
                "fieldtype": "Link",
                "options": "HDS Support Connection",
                "label": "HDS Connection",
                "insert_after": "description",
            },
            {
                "fieldname": "custom_client_ticket",
                "fieldtype": "Data",
                "label": "Client Ticket ID",
                "insert_after": "custom_qcs_connection",
                "in_list_view": 1,
            },
            {
                "fieldname": "custom_conv_state",
                "fieldtype": "Select",
                "options": "open\npaused\nclosed",
                "label": "Conversation State",
                "insert_after": "custom_client_ticket",
            },
            {
                # what the conversation sync already copied; the Select field
                # above is too short (140 chars) for it, and Frappe won't change
                # a Select field into a text field
                "fieldname": "custom_sync_state",
                "fieldtype": "Long Text",
                "label": "Conversation Sync State",
                "insert_after": "custom_conv_state",
                "hidden": 1,
                "read_only": 1,
                "no_copy": 1,
            },
            {
                # the status push remembers what the customer's ticket was last
                # told, so unchanged tickets are not rewritten every five minutes
                "fieldname": "custom_client_push_hash",
                "fieldtype": "Data",
                "label": "Client Push Hash",
                "insert_after": "custom_sync_state",
                "hidden": 1,
                "read_only": 1,
                "no_copy": 1,
            },
            # TBO Copilot: the ticket mirrors its latest run (helpdesk/copilot/runs.py)
            {
                "fieldname": "custom_copilot_run",
                "fieldtype": "Link",
                "options": "HDS Copilot Run",
                "label": "Copilot Run",
                "insert_after": "custom_client_push_hash",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                "fieldname": "custom_copilot_stage",
                "fieldtype": "Data",
                "label": "Copilot Stage",
                "insert_after": "custom_copilot_run",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                "fieldname": "custom_root_cause",
                "fieldtype": "Data",
                "label": "Root Cause",
                "insert_after": "custom_copilot_stage",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                "fieldname": "custom_customer_confirmation",
                "fieldtype": "Select",
                "options": "\nConfirmed\nReopened",
                "label": "Customer Confirmation",
                "insert_after": "custom_root_cause",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                "fieldname": "custom_copilot_source",
                "fieldtype": "Select",
                "options": "\nError watch",
                "label": "Raised By Copilot",
                "insert_after": "custom_customer_confirmation",
                "read_only": 1,
                "no_copy": 1,
                "description": "Error watch: Copilot opened it for a new error on the customer's site; the customer hears nothing from Copilot until a person replies",
            },
            {
                "fieldname": "custom_known_issue",
                "fieldtype": "Link",
                "options": "HDS Known Issue",
                "label": "Known Issue",
                "insert_after": "custom_copilot_source",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                "fieldname": "custom_away_assignee",
                "fieldtype": "Link",
                "options": "User",
                "label": "Moved From (On Leave)",
                "insert_after": "custom_known_issue",
                "read_only": 1,
                "no_copy": 1,
                "description": "Whose ticket this was before it moved while they were on leave; it goes back to them when they return if nobody worked on it meanwhile (helpdesk.ticket_assignment)",
            },
            # chosen by a project coordinator (helpdesk.copilot.people): Copilot's person for this ticket
            {
                "fieldname": "custom_copilot_person",
                "fieldtype": "Link",
                "options": "User",
                "label": "Copilot Person",
                "insert_after": "custom_away_assignee",
                "read_only": 1,
                "no_copy": 1,
                "description": "Chosen by a project coordinator: Copilot's approvals and news for this ticket go to them",
            },
            {
                "fieldname": "custom_copilot_person_note",
                "fieldtype": "Small Text",
                "label": "Why This Person",
                "insert_after": "custom_copilot_person",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                "fieldname": "custom_copilot_person_at",
                "fieldtype": "Datetime",
                "label": "Person Chosen At",
                "insert_after": "custom_copilot_person_note",
                "read_only": 1,
                "no_copy": 1,
                "hidden": 1,
            },
            {
                "fieldname": "custom_copilot_waiting",
                "fieldtype": "Check",
                "label": "Waits for a Coordinator",
                "insert_after": "custom_copilot_person_at",
                "read_only": 1,
                "no_copy": 1,
                "hidden": 1,
                "description": "Both developers were away and the coordinators were asked to choose; asked again each morning until one does",
            },
            {
                "fieldname": "custom_moved_on",
                "fieldtype": "Datetime",
                "label": "Moved On",
                "insert_after": "custom_away_assignee",
                "read_only": 1,
                "no_copy": 1,
            },
            # each person moved off while on leave and who was given it instead
            # (helpdesk.ticket_assignment.give_back takes off only those stand-ins)
            {
                "fieldname": "custom_away_moves",
                "fieldtype": "JSON",
                "label": "Moves While On Leave",
                "insert_after": "custom_moved_on",
                "read_only": 1,
                "no_copy": 1,
                "hidden": 1,
            },
            {
                "fieldname": "custom_triage_status",
                "fieldtype": "Select",
                # triage.py writes every one of these through db.set_value
                "options": "Pending\nIn Progress\nCompleted\nSkipped\nFailed",
                "label": "Triage Status",
                "insert_after": "custom_conv_state",
            },
            {
                "fieldname": "custom_triage_category",
                "fieldtype": "Data",
                "label": "Triage Category",
                "insert_after": "custom_triage_status",
            },
            {
                "fieldname": "custom_triage_priority",
                "fieldtype": "Data",
                "label": "Triage Priority",
                "insert_after": "custom_triage_category",
            },
            {
                "fieldname": "custom_triage_complexity",
                "fieldtype": "Data",
                "label": "Triage Complexity",
                "insert_after": "custom_triage_priority",
            },
            {
                "fieldname": "custom_triage_summary",
                "fieldtype": "Text Editor",
                "label": "Triage Summary",
                "insert_after": "custom_triage_complexity",
            },
            {
                "fieldname": "custom_triage_recommended_track",
                "fieldtype": "Data",
                "label": "Recommended Track",
                "insert_after": "custom_triage_summary",
            },
            {
                "fieldname": "custom_triage_timestamp",
                "fieldtype": "Datetime",
                "label": "Triage Timestamp",
                "insert_after": "custom_triage_recommended_track",
            },
            {
                "fieldname": "custom_triage_data",
                "fieldtype": "JSON",
                "label": "Triage Data",
                "insert_after": "custom_triage_timestamp",
            },
            # AI suggested reply: only ever inserted into the composer by an agent
            {
                "fieldname": "custom_ai_suggestion_status",
                "fieldtype": "Select",
                "options": "\nPending\nReady\nFailed",
                "label": "AI Suggestion Status",
                "insert_after": "custom_triage_data",
                "read_only": 1,
                "hidden": 1,
            },
            {
                "fieldname": "custom_ai_suggested_reply",
                "fieldtype": "Text Editor",
                "label": "AI Suggested Reply",
                "insert_after": "custom_ai_suggestion_status",
                "read_only": 1,
                "hidden": 1,
            },
            {
                "fieldname": "custom_ai_suggestion_note",
                "fieldtype": "Small Text",
                "label": "AI Suggestion Note",
                "insert_after": "custom_ai_suggested_reply",
                "read_only": 1,
                "hidden": 1,
            },
            {
                "fieldname": "custom_ai_suggestion_at",
                "fieldtype": "Datetime",
                "label": "AI Suggestion Time",
                "insert_after": "custom_ai_suggestion_note",
                "read_only": 1,
                "hidden": 1,
            },
            {
                "fieldname": "custom_ai_suggestion_sources",
                "fieldtype": "JSON",
                "label": "AI Suggestion Sources",
                "insert_after": "custom_ai_suggestion_at",
                "read_only": 1,
                "hidden": 1,
            },
            # customization estimates (helpdesk/api/customization.py)
            {
                "fieldname": "custom_estimate_hours",
                "fieldtype": "Float",
                "label": "Estimate (Hours)",
                "insert_after": "custom_ai_suggestion_sources",
                "read_only": 1,
            },
            {
                "fieldname": "custom_estimate_status",
                "fieldtype": "Select",
                "options": "\nEstimated\nSent\nApproved\nDeclined",
                "label": "Estimate Status",
                "insert_after": "custom_estimate_hours",
                "read_only": 1,
                "in_standard_filter": 1,
            },
            {
                "fieldname": "custom_agreed_delivery",
                "fieldtype": "Date",
                "label": "Delivery Date",
                "insert_after": "custom_estimate_status",
                "read_only": 1,
                "description": "Proposed with the estimate; agreed once the customer approves it.",
            },
            {
                "fieldname": "custom_estimate_note",
                "fieldtype": "Small Text",
                "label": "Estimate Note",
                "insert_after": "custom_agreed_delivery",
                "read_only": 1,
            },
            # the written scope the customer approves (Phase 8: Copilot builds to it)
            {
                "fieldname": "custom_estimate_scope",
                "fieldtype": "Long Text",
                "label": "What We Will Build",
                "insert_after": "custom_estimate_note",
                "read_only": 1,
            },
            {
                "fieldname": "custom_estimate_checks",
                "fieldtype": "Small Text",
                "label": "Done When",
                "insert_after": "custom_estimate_scope",
                "read_only": 1,
                "description": "One check per line.",
            },
            {
                "fieldname": "custom_estimate_scope_hash",
                "fieldtype": "Data",
                "label": "Approved Scope Hash",
                "insert_after": "custom_estimate_checks",
                "read_only": 1,
                "hidden": 1,
                "description": "The hours, scope and checks the customer approved; an edit afterwards no longer matches.",
            },
            {
                "fieldname": "custom_estimate_sent_on",
                "fieldtype": "Datetime",
                "label": "Estimate Sent On",
                "insert_after": "custom_estimate_scope_hash",
                "read_only": 1,
                "hidden": 1,
            },
            {
                "fieldname": "custom_estimate_decided_on",
                "fieldtype": "Datetime",
                "label": "Estimate Decided On",
                "insert_after": "custom_estimate_sent_on",
                "read_only": 1,
                "hidden": 1,
            },
            {
                "fieldname": "custom_estimate_decided_by",
                "fieldtype": "Link",
                "options": "User",
                "label": "Estimate Decided By",
                "insert_after": "custom_estimate_decided_on",
                "read_only": 1,
                "hidden": 1,
            },
            # follow-ups (docs/follow-ups.md): how far up the ladder the SLA has gone
            {
                "fieldname": "custom_escalation_level",
                "fieldtype": "Int",
                "label": "Escalation Level",
                "insert_after": "agreement_status",
                "read_only": 1,
                "no_copy": 1,
                "default": "0",
            },
            {
                "fieldname": "custom_escalated_on",
                "fieldtype": "Datetime",
                "label": "Escalated On",
                "insert_after": "custom_escalation_level",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                # the automatic follow-up email to a customer who hasn't replied,
                # so it goes once per wait
                "fieldname": "custom_customer_followed_up_on",
                "fieldtype": "Datetime",
                "label": "Customer Followed Up On",
                "insert_after": "custom_escalated_on",
                "read_only": 1,
                "hidden": 1,
                "no_copy": 1,
            },
        ],
        "Project": [
            {
                "fieldname": "custom_department",
                "fieldtype": "Link",
                "options": "HD Department",
                "label": "Department",
                "insert_after": "project_type",
                "in_standard_filter": 1,
            },
            {
                # set when every training sign-off of the project is signed (docs/project-signoff.md)
                "fieldname": "custom_signoff_letter",
                "fieldtype": "Link",
                "options": "File",
                "label": "Training Completion Letter",
                "insert_after": "custom_department",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                # the sales lead and the implementation plan on the ERP site it was made
                # from (TBO Smart's docs/client-documents.md §7)
                "fieldname": "custom_crm_lead",
                "fieldtype": "Data",
                "label": "Sales Lead",
                "insert_after": "custom_signoff_letter",
                "read_only": 1,
                "no_copy": 1,
            },
            {
                "fieldname": "custom_crm_plan",
                "fieldtype": "Data",
                "label": "Implementation Plan",
                "insert_after": "custom_crm_lead",
                "read_only": 1,
                "no_copy": 1,
                "search_index": 1,
            },
            {
                # the strategy proposal a Content / Digital Marketing project was made from
                "fieldname": "custom_crm_proposal",
                "fieldtype": "Data",
                "label": "Strategy Proposal",
                "insert_after": "custom_crm_plan",
                "read_only": 1,
                "no_copy": 1,
                "search_index": 1,
            },
            {
                # who made it from the plan: the hub asks the ERP site about the plan as them
                "fieldname": "custom_crm_acting_user",
                "fieldtype": "Link",
                "options": "User",
                "label": "Made From Plan By",
                "insert_after": "custom_crm_proposal",
                "read_only": 1,
                "no_copy": 1,
            },
        ],
        "Timesheet Detail": [
            {
                # only billable time uses up a customer's support hours
                # (docs/support-contracts.md); existing time logs count as billable
                "fieldname": "custom_billable",
                "fieldtype": "Check",
                "label": "Billable",
                "default": "1",
                "insert_after": "completed",
                "in_list_view": 1,
            },
            {
                # set when the time log goes on a draft Sales Invoice, so it is
                # never billed twice (docs/timesheet-invoicing.md)
                "fieldname": "custom_billed_invoice",
                "fieldtype": "Link",
                "options": "HD Customer Invoice",
                "label": "Billed On Invoice",
                "insert_after": "custom_billable",
                "read_only": 1,
                "no_copy": 1,
                "search_index": 1,
            },
            {
                "fieldname": "custom_billed_on",
                "fieldtype": "Date",
                "label": "Billed On",
                "insert_after": "custom_billed_invoice",
                "read_only": 1,
                "no_copy": 1,
            },
        ],
        "Project User": [
            {
                "fieldname": "custom_role",
                "fieldtype": "Select",
                "label": "Role",
                "options": PROJECT_ROLE_OPTIONS,
                "insert_after": "user",
                # a column, so each member's role is seen and set right in the table
                "in_list_view": 1,
                "columns": 2,
            },
        ],
    }


def add_assignment_rule_property_setters():
    """Add a property setter to the Assignment Rule DocType for assign_condition and unassign_condition."""

    default_fields = {
        "doctype": "Property Setter",
        "doctype_or_field": "DocField",
        "doc_type": "Assignment Rule",
        "property_type": "Data",
        "is_system_generated": 1,
    }

    if not frappe.db.exists(
        "Property Setter", {"name": "Assignment Rule-assign_condition-depends_on"}
    ):
        frappe.get_doc(
            {
                **default_fields,
                "name": "Assignment Rule-assign_condition-depends_on",
                "field_name": "assign_condition",
                "property": "depends_on",
                "value": "eval: !doc.assign_condition_json",
            }
        ).insert()
    else:
        frappe.db.set_value(
            "Property Setter",
            {"name": "Assignment Rule-assign_condition-depends_on"},
            "value",
            "eval: !doc.assign_condition_json",
        )
    if not frappe.db.exists(
        "Property Setter", {"name": "Assignment Rule-unassign_condition-depends_on"}
    ):
        frappe.get_doc(
            {
                **default_fields,
                "name": "Assignment Rule-unassign_condition-depends_on",
                "field_name": "unassign_condition",
                "property": "depends_on",
                "value": "eval: !doc.unassign_condition_json",
            }
        ).insert()
    else:
        frappe.db.set_value(
            "Property Setter",
            {"name": "Assignment Rule-unassign_condition-depends_on"},
            "value",
            "eval: !doc.unassign_condition_json",
        )


def add_default_status():
    statuses = [
        {
            "label_agent": "Open",
            "color": "Red",
            "enabled": 1,
            "category": "Open",
            "order": 1,
        },
        {
            "label_agent": "Replied",
            "color": "Blue",
            "enabled": 1,
            "category": "Paused",
            "different_view": 1,
            "label_customer": "Awaiting Response",
            "order": 2,
        },
        {
            "label_agent": "Resolved",
            "color": "Green",
            "enabled": 1,
            "category": "Resolved",
            "order": 3,
        },
        {
            "label_agent": "Waiting on Task",
            "color": "Orange",
            "enabled": 1,
            "category": "Paused",
            "different_view": 1,
            "label_customer": "In progress",
            "order": 5,
        },
        {
            "label_agent": "Closed",
            "color": "Gray",
            "enabled": 1,
            "category": "Resolved",
            "order": 4,
        },
    ]
    for status in statuses:
        if not frappe.db.exists("HD Ticket Status", status["label_agent"]):
            frappe.get_doc({"doctype": "HD Ticket Status", **status}).insert()

    frappe.db.set_single_value("HD Settings", "default_ticket_status", "Open")
    frappe.db.set_single_value("HD Settings", "ticket_reopen_status", "Open")


def add_default_agent_status():
    statuses = [
        {
            "agent_status": "Active",
            "category": "Active",
            "color": "Green",
            "status_order": 10,
        },
        {
            "agent_status": "Away",
            "category": "Away",
            "color": "Amber",
            "status_order": 20,
        },
        {
            "agent_status": "Unavailable",
            "category": "Unavailable",
            "color": "Red",
            "status_order": 30,
        },
    ]
    for status in statuses:
        if not frappe.db.exists("HD Agent Status", status["agent_status"]):
            frappe.get_doc(
                {"doctype": "HD Agent Status", "enable": 1, **status}
            ).insert()


def add_fts_index():
    indexes = [
        {"table": "tabHD Ticket", "column": "subject", "index_name": "ft_subject"},
        {
            "table": "tabHD Ticket",
            "column": "description",
            "index_name": "ft_description",
        },
    ]

    for i in indexes:
        add_index_if_not_exists(i["table"], i["column"], i["index_name"])


def add_index_if_not_exists(table, column, index_name):
    index_exists = frappe.db.sql(
        """
        SHOW INDEX FROM `{table}`
            WHERE Column_name = '{column}'
            AND Index_type = 'FULLTEXT'
        """.format(
            table=table, column=column
        ),
        as_dict=True,
    )
    print("\n\n", index_exists, "\n\n")
    if index_exists:
        frappe.db.sql_ddl(
            "DROP INDEX `{index_name}` ON `{table}`".format(
                index_name=index_exists[0].Key_name, table=table
            )
        )

    frappe.db.sql_ddl(
        "ALTER TABLE `{table}` ADD FULLTEXT INDEX `{index_name}` (`{column}`)".format(
            table=table, index_name=index_name, column=column
        )
    )
