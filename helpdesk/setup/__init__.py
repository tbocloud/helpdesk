"""Post-install setup for the support hub features within Helpdesk."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from helpdesk.amc import ensure_amc_settings
from helpdesk.api.copilot_worker import ensure_role as ensure_worker_role
from helpdesk.api.hr_dashboard import ensure_roles as ensure_hr_roles
from helpdesk.api.meetings import ensure_role as ensure_meetings_admin_role
from helpdesk.channels import ensure_numbers as ensure_chat_numbers
from helpdesk.content_team import ensure_role as ensure_content_team_role
from helpdesk.copilot.teams import ensure_bot_user as ensure_teams_bot_user
from helpdesk.monitor import ensure_user as ensure_monitor_user
from helpdesk.setup.form_scripts import install_form_scripts
from helpdesk.setup.install import get_custom_fields


def after_migrate():
    """Update the HD Form Scripts and ensure custom fields and roles exist."""
    create_custom_fields(get_custom_fields())
    install_form_scripts()
    ensure_content_team_role()
    ensure_worker_role()
    ensure_hr_roles()
    ensure_meetings_admin_role()
    ensure_teams_bot_user()
    ensure_monitor_user()
    ensure_amc_settings()
    # phase 36.2: the numbers of direct chats and messages (helpdesk/channels)
    ensure_chat_numbers()
