"""HR brings new employees in (docs/employee-onboarding.md): invites them as agents, with
the team and division they start in, and adds people who already work here to a division.
For HR Managers (`can_onboard`), who can make agents and nothing more; admins have the
same through Settings → Agents, Invite Agents and Divisions."""

import frappe
from frappe import _

from helpdesk.api.departments import WALL_ROLES
from helpdesk.divisions import DIVISION, EMPLOYEE, log_activity, user_divisions
from helpdesk.overrides.user_invitation import AGENT_INVITE_ROLES
from helpdesk.tasky.permissions import can_onboard, is_project_manager

INVITATION = "User Invitation"
CUSTOMER_ROLES = {"HD Customer", "HD Customer Manager"}


def require_onboard():
    # frappe.only_for is skipped in tests, so the roles are checked here
    if not can_onboard():
        frappe.throw(
            _("Only HR Managers and admins can bring new employees in."),
            frappe.PermissionError,
        )


def require_division(division: str):
    """HR adds people only to the divisions they work in themselves."""
    if division not in user_divisions():
        frappe.throw(
            _("You can only add people to a division you are in yourself."),
            frappe.PermissionError,
        )


@frappe.whitelist()
def get_onboarding() -> dict:
    """The divisions the person may add people to, each with who is in it, and the
    agent invites not yet accepted."""
    require_onboard()
    members = {name: [] for name in user_divisions()}
    for row in frappe.get_all(
        "HD Division Member",
        filters={"parenttype": DIVISION, "parent": ("in", list(members) or [""])},
        fields=["parent", "user"],
    ):
        members[row.parent].append(row.user)
    return {"members": members, "invites": pending_invites()}


def pending_invites() -> list[dict]:
    """The invites that make an agent only, to no division or to one of the person's."""
    invites = frappe.get_all(
        INVITATION,
        filters={"status": "Pending", "app_name": "helpdesk"},
        fields=["name", "email", "division", "department_wall"],
        order_by="creation desc",
    )
    roles = {}
    for row in frappe.get_all(
        "User Role",
        filters={
            "parenttype": INVITATION,
            "parent": ("in", [i.name for i in invites] or [""]),
        },
        fields=["parent", "role"],
    ):
        roles.setdefault(row.parent, set()).add(row.role)
    mine = set(user_divisions())
    return [
        i
        for i in invites
        if roles.get(i.name) == AGENT_INVITE_ROLES
        and (not i.division or i.division in mine)
    ]


@frappe.whitelist(methods=["POST"])
def invite(emails: str, wall: str | None = None, division: str | None = None) -> dict:
    """Invite people as Agents; on accepting they get the team `wall` and join `division`
    as an Employee. {invited, already_invited, already_agent, needs_admin}."""
    require_onboard()
    if wall and wall not in WALL_ROLES:
        frappe.throw(_("Pick the ERP, Digital or Sales team, or no team."))
    if division:
        require_division(division)
    frappe.utils.validate_email_address(emails, throw=True)
    emails = [e.lower() for e in frappe.utils.split_emails(emails)]
    if not emails:
        frappe.throw(_("Add at least one email."))
    result = {
        k: [] for k in ("invited", "already_invited", "already_agent", "needs_admin")
    }
    for email in dict.fromkeys(emails):
        state = invite_state(email)
        if state == "invited":
            send_invite(email, wall, division)
        result[state].append(email)
    if result["invited"]:
        log_activity(
            _("Invited {0} as new employees").format(", ".join(result["invited"])),
            division,
        )
    return result


def invite_state(email: str) -> str:
    """What an invite to `email` comes to: a key of `invite`'s answer. An account that is
    disabled, a customer's, a manager's or was an agent before is for an admin to sort."""
    if frappe.db.exists(
        INVITATION, {"email": email, "status": "Pending", "app_name": "helpdesk"}
    ):
        return "already_invited"
    enabled = frappe.db.get_value("User", email, "enabled")
    if enabled is None:
        return "invited"
    active = frappe.db.get_value("HD Agent", email, "is_active")
    if enabled and active:
        return "already_agent"
    accepted = frappe.db.exists(
        INVITATION, {"email": email, "status": "Accepted", "app_name": "helpdesk"}
    )
    if (
        not enabled
        or active is not None
        or accepted
        or CUSTOMER_ROLES & set(frappe.get_roles(email))
        or is_project_manager(email)
    ):
        return "needs_admin"
    return "invited"


def send_invite(email: str, wall: str | None, division: str | None):
    invitation = frappe.get_doc(
        doctype=INVITATION,
        email=email,
        roles=[{"role": role} for role in AGENT_INVITE_ROLES],
        app_name="helpdesk",
        redirect_to_path="/helpdesk",
        department_wall=wall or None,
        division=division or None,
        division_role=EMPLOYEE if division else None,
    )
    invitation.flags.onboarding_invite = True
    invitation.insert(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def cancel_invite(name: str):
    require_onboard()
    if name not in {i["name"] for i in pending_invites()}:
        frappe.throw(_("This isn't an invite you can cancel."), frappe.PermissionError)
    invitation = frappe.get_doc(INVITATION, name)
    # HR holds no rights on invitations; checked above instead
    invitation.flags.ignore_permissions = True
    invitation.cancel_invite()


@frappe.whitelist(methods=["POST"])
def add_to_division(user: str, division: str):
    """Put an active agent in the division as an Employee; a role they have there stays."""
    require_onboard()
    require_division(division)
    if not frappe.db.get_value("HD Agent", user, "is_active"):
        frappe.throw(_("{0} is not an active agent.").format(user))
    doc = frappe.get_doc(DIVISION, division)
    if doc.add_member(user, EMPLOYEE):
        doc.save(ignore_permissions=True)
