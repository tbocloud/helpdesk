import frappe
from frappe import _
from frappe.core.doctype.user.user import user_query

from helpdesk.utils import agent_only, get_agent_name, inactive_people, publish_event


@frappe.whitelist()
@agent_only
def sent_invites(emails: list[str], send_welcome_mail_to_user: bool = True):
    for email in emails:
        if frappe.db.exists("User", email):
            user = frappe.get_doc("User", email)
        else:
            user = frappe.get_doc(
                {"doctype": "User", "email": email, "first_name": email.split("@")[0]}
            ).insert()

            if send_welcome_mail_to_user:
                user.send_welcome_mail_to_user()

        frappe.get_doc(
            {
                "doctype": "HD Agent",
                "ID": email,
                "user": user.name,
                "agent_name": user.full_name,
                "user_image": user.user_image,
            }
        ).insert()
    return


@frappe.whitelist()
@agent_only
def set_my_availability(availability: str) -> dict:
    if not frappe.db.exists("HD Agent Status", {"name": availability, "enable": 1}):
        frappe.throw(_("Invalid availability"), frappe.ValidationError)

    name = get_agent_name()
    if not name:
        frappe.throw(_("No HD Agent record for current user"), frappe.ValidationError)

    changed_on = frappe.utils.now()
    frappe.db.set_value(
        "HD Agent",
        name,
        {"availability": availability, "availability_changed_on": changed_on},
    )
    publish_event(
        "agent_availability_updated",
        data={
            "agent": name,
            "availability": availability,
            "availability_changed_on": changed_on,
        },
    )
    return {"availability": availability}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_users(
    doctype: str,
    txt: str,
    searchfield: str,
    start: int,
    page_len: int,
    filters: dict | list | None,
):
    """The desk's User pickers and filters (Link.vue, filter.ts): Frappe's own search, which
    leaves out disabled accounts, without the deactivated agents too."""
    # asks for as many more as could be dropped, so a page stays full
    spare = frappe.db.count("HD Agent", {"is_active": 0})
    rows = user_query(doctype, txt, searchfield, start, page_len + spare, filters)
    gone = inactive_people(r[0] for r in rows)
    return [r for r in rows if r[0].lower() not in gone][:page_len]


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_agents(
    doctype: str,
    txt: str,
    searchfield: str,
    start: int,
    page_len: int,
    filters: dict | list | None,
):
    """The desk's HD Agent pickers and filters: active agents with an enabled account."""
    rows = frappe.get_list(
        "HD Agent",
        filters={**(filters or {}), "is_active": 1},
        or_filters={
            "name": ("like", f"%{txt}%"),
            "agent_name": ("like", f"%{txt}%"),
        },
        fields=["name", "agent_name"],
        order_by="agent_name asc",
        limit_page_length=0,
        as_list=True,
    )
    gone = inactive_people(r[0] for r in rows)
    return [r for r in rows if r[0].lower() not in gone][start : start + page_len]
