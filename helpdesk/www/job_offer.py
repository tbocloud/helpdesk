import frappe
from frappe import _
from frappe.sessions import get_csrf_token

from helpdesk.api.config import get_config
from helpdesk.api.job_offer_portal import page_data
from helpdesk.utils import brand_name
from helpdesk.www.content_portal import to_script_json
from helpdesk.www.project_signoff import public_file

no_cache = 1


def get_context(context):
    """/job-offer?token=...: the applicant's page for their job offer."""
    context.no_cache = 1
    config = get_config()
    context.favicon = public_file(config.favicon)
    context.brand_logo = public_file(config.brand_logo)
    context.page_title = _("Job offer")
    token = frappe.form_dict.get("token") or ""
    data = page_data(token)
    context.brand_name = data.get("company") or brand_name()
    context.page_data = to_script_json(
        {
            # a signed-in desk user opening the page still needs CSRF on POSTs
            "csrf_token": get_csrf_token() if frappe.session.user != "Guest" else "",
            "token": token,
            **data,
        }
    )
    return context
