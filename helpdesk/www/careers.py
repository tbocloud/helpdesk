import frappe
from frappe import _
from frappe.sessions import get_csrf_token
from frappe.utils import get_url

from helpdesk.api.careers import (
    MAX_RESUME_BYTES,
    CareersUnavailableError,
    published_openings,
    shown,
)
from helpdesk.api.config import get_config
from helpdesk.www.content_portal import to_script_json
from helpdesk.www.project_signoff import public_file

no_cache = 1


def get_context(context):
    """/careers lists the published openings; /careers/<opening> is one, with its form."""
    context.no_cache = 1
    config = get_config()
    context.favicon = public_file(config.favicon)
    context.brand_name = config.brand_name or "TBO"
    wanted = frappe.form_dict.get("opening")
    context.opening = None
    context.openings = []
    try:
        context.openings = [shown(opening) for opening in published_openings()]
        context.state = "list"
    except CareersUnavailableError:
        context.state = "unavailable"
    if wanted and context.state == "list":
        context.opening = next(
            (o for o in context.openings if o["name"] == wanted), None
        )
        context.state = "opening" if context.opening else "closed"
    context.all_full_time = all(
        o["employment_type"] == "Full-time" for o in context.openings
    )
    context.page_title = context.opening["title"] if context.opening else _("Careers")
    # only the list and open jobs belong in search results
    context.robots = (
        "index, follow" if context.state in ("list", "opening") else "noindex, nofollow"
    )
    if context.opening:
        context.job_posting = to_script_json(job_posting(context.opening))
        context.page_data = to_script_json(
            {
                # a signed-in desk user opening the page still needs CSRF on POSTs
                "csrf_token": (
                    get_csrf_token() if frappe.session.user != "Guest" else ""
                ),
                "opening": context.opening["name"],
                "max_bytes": MAX_RESUME_BYTES,
            }
        )
    return context


def job_posting(opening: dict) -> dict:
    """schema.org's JobPosting, which lists the job in Google's job search."""
    posting = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": opening["title"],
        "description": opening["description"] or opening["title"],
        "datePosted": opening["posted_on"],
        "validThrough": opening["closes_on"],
        "url": get_url(f"/careers/{opening['name']}"),
        "hiringOrganization": {"@type": "Organization", "name": opening["company"]},
    }
    if opening["location"]:
        posting["jobLocation"] = {
            "@type": "Place",
            "address": {
                "@type": "PostalAddress",
                "addressLocality": opening["location"],
            },
        }
    return {key: value for key, value in posting.items() if value}
