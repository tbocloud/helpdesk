"""HR brings new employees in (docs/employee-onboarding.md): invites them as agents, with
the team and division they start in, and adds people who already work here to a division.
For HR Managers (`can_onboard`), who can make agents and nothing more; admins have the
same through Settings → Agents, Invite Agents and Divisions."""

import frappe
from frappe import _

from helpdesk import recruitment_emails
from helpdesk.api.departments import WALL_ROLES, give_wall
from helpdesk.api.hr_actions import get_hr_doc, get_m365_account, save_hr_doc
from helpdesk.company_roles import (
    ROLE,
    TEAMS,
    erp_sales_role,
    page_labels,
    role_erp_roles,
    role_permissions,
)
from helpdesk.content_team import SALES_EMPLOYEE_ROLE
from helpdesk.divisions import (
    DIVISION,
    DIVISION_SALES_USER,
    EMPLOYEE,
    ERP_SALES_ROLES,
    log_activity,
    memberships,
    user_divisions,
)
from helpdesk.helpdesk.hooks.user_invitation import create_agent, join_company
from helpdesk.integrations.crm.client import SALES_ROLES, CRMClient, CRMError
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
            _("You can only add people to a company you are in yourself."),
            frappe.PermissionError,
        )


@frappe.whitelist()
def get_onboarding() -> dict:
    """The divisions the person may add people to, each with who is in it and the roles
    an invite can give there (with the pages each opens and the roles it gives on the ERP
    site), and the agent invites not yet accepted."""
    require_onboard()
    members = {name: [] for name in user_divisions()}
    roles = {name: [] for name in members}
    for row in frappe.get_all(
        ROLE,
        filters={"division": ("in", list(members) or [""]), "is_super_admin": 0},
        fields=["name", "division", "role_name", "preset", "description", "team"],
        order_by="creation asc",
    ):
        permissions = role_permissions(row.name)
        # the sales role it also gives on the ERP site, and the others it names there
        row.erp_role = erp_sales_role(permissions)
        row.erp_roles = role_erp_roles(row.name)
        row.pages = page_labels(permissions)
        roles[row.division].append(row)
    for row in frappe.get_all(
        "HD Division Member",
        filters={"parenttype": DIVISION, "parent": ("in", list(members) or [""])},
        fields=["parent", "user"],
    ):
        members[row.parent].append(row.user)
    return {"members": members, "roles": roles, "invites": pending_invites()}


def pending_invites() -> list[dict]:
    """The invites that make an agent only, to no division or to one of the person's."""
    invites = frappe.get_all(
        INVITATION,
        filters={"status": "Pending", "app_name": "helpdesk"},
        fields=["name", "email", "division", "division_role", "department_wall"],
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
def invite(
    emails: str,
    wall: str | None = None,
    division: str | None = None,
    company_role: str | None = None,
) -> dict:
    """Invite people as Agents; on accepting they join `division` with `company_role` (an
    Employee without one), whose team is their wall, or, in no company, get the team
    `wall`. {invited, already_invited, already_agent, needs_admin}."""
    require_onboard()
    wall = checked_wall(wall, division, company_role)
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
            send_invite(email, wall, division, company_role)
        result[state].append(email)
    if result["invited"]:
        log_activity(
            _("Invited {0} as new employees").format(", ".join(result["invited"])),
            division,
        )
    return result


def checked_wall(
    wall: str | None, division: str | None, company_role: str | None
) -> str | None:
    """Where a new employee starts, checked: the team `wall` (None in a company, whose
    company role's team is their wall), or `company_role` of one of the person's own
    divisions."""
    if wall and wall not in WALL_ROLES:
        frappe.throw(_("Pick the ERP, Digital or Sales team, or no team."))
    if division:
        require_division(division)
        check_invite_role(division, company_role)
        return None
    if company_role:
        frappe.throw(_("Pick the company the role belongs to."))
    return wall or None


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


def check_invite_role(division: str, company_role: str | None):
    """An invite gives one of the company's own roles, never its Company Super Admin."""
    if not company_role:
        return
    role = frappe.db.get_value(
        ROLE, company_role, ["division", "is_super_admin"], as_dict=True
    )
    if not role or role.division != division:
        frappe.throw(_("Pick one of the company's roles."))
    if role.is_super_admin:
        frappe.throw(
            _("Give the Company Super Admin role in Settings → Companies → People.")
        )


def send_invite(
    email: str,
    wall: str | None,
    division: str | None,
    company_role: str | None = None,
):
    invitation = frappe.get_doc(
        doctype=INVITATION,
        email=email,
        roles=[{"role": role} for role in AGENT_INVITE_ROLES],
        app_name="helpdesk",
        redirect_to_path="/helpdesk",
        department_wall=wall or None,
        division=division or None,
        division_role=(company_role or EMPLOYEE) if division else None,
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


# --- from an Employee's record (docs/employee-onboarding.md, "From the Employee record") --


@frappe.whitelist()
def get_hub_account(email: str) -> dict | None:
    """Whether the employee's Microsoft 365 email signs in to the hub: {state}, `invite`'s
    states (invited: no account yet, so one can be made). None for someone who can't bring
    people in: their page shows nothing."""
    if not can_onboard():
        return None
    return {"state": invite_state(email.strip().lower())}


@frappe.whitelist(methods=["POST"])
def create_hub_account(
    employee: str,
    first_name: str,
    last_name: str | None = None,
    mobile: str | None = None,
    wall: str | None = None,
    division: str | None = None,
    company_role: str | None = None,
) -> dict:
    """Make the employee's hub account now, as an Agent who starts in `division` with
        `company_role`, or with the team `wall`, and their ERP site user with it
        (`link_erp_user`): {user, erp_problems}, the second what the ERP site couldn't do,
        which never stops the hub account. Its email is
        their Microsoft 365 account's, read from the ERP site, never typed; that account's
        license must be assigned, so its mailbox gets the email to set the password: the
    Welcome onboard email (Settings → Recruitment emails) or, with that off, Frappe's own."""
    require_onboard()
    wall = checked_wall(wall, division, company_role)
    first_name = (first_name or "").strip()
    if not first_name:
        frappe.throw(_("Add their first name."))
    email = microsoft_email(employee)
    state = invite_state(email)
    if state != "invited":
        frappe.throw(not_creatable_message(state, email))
    settings = frappe.get_cached_doc(recruitment_emails.SETTINGS)
    welcomed = recruitment_emails.welcomes(settings)
    user = frappe.get_doc(
        doctype="User",
        email=email,
        first_name=first_name,
        last_name=(last_name or "").strip() or None,
        mobile_no=(mobile or "").strip() or None,
        user_type="System User",
        # the Welcome onboard email carries the link to set a password instead
        send_welcome_email=0 if welcomed else 1,
        roles=[{"role": role} for role in AGENT_INVITE_ROLES],
    )
    # HR holds no right to make users; require_onboard checked them, as for an invite
    user.insert(ignore_permissions=True)
    create_agent(user)
    # before the company, whose sales role and User Permission go on the ERP user
    erp_problems = link_erp_user(employee, user)
    if division:
        erp_problems += join_company(email, division, company_role or EMPLOYEE)
    elif wall:
        give_wall(email, wall)
        # only once linked: the record's User Permission keeps them to its company
        if wall == SALES_EMPLOYEE_ROLE and not erp_problems:
            erp_problems = give_erp_sales_role(email)
    company, designation = employment_of(employee)
    job = designation or job_of(division, company_role, wall)
    where = division and frappe.db.get_value(DIVISION, division, "division_name")
    if welcomed:
        recruitment_emails.welcome_new_employee(
            settings, user, job, company, where or ""
        )
    recruitment_emails.keep_celebration(settings, email, job, company, where or "")
    log_activity(_("Made the hub account of {0}").format(email), division)
    return {"user": email, "erp_problems": erp_problems}


@frappe.whitelist(methods=["POST"])
def create_erp_user(employee: str) -> dict:
    """The ERP site user of an employee who has a hub account but none there (an account made
    before Create user made both, or one the ERP site refused then), with what their
    companies give there: {user, erp_problems}."""
    require_onboard()
    email = microsoft_email(employee)
    if invite_state(email) != "already_agent":
        frappe.throw(_("Create their hub account first."))
    problems = link_erp_user(employee, frappe.get_doc("User", email))
    if not problems:
        companies = memberships(email)
        for division in companies:
            problems += frappe.get_doc(DIVISION, division).apply_erp_roles([email])
        if not companies and SALES_EMPLOYEE_ROLE in frappe.get_roles(email):
            problems += give_erp_sales_role(email)
        log_activity(_("Made the ERP site user of {0}").format(email))
    return {"user": email, "erp_problems": problems}


def link_erp_user(employee: str, user) -> list[str]:
    """Make `user`'s account on the ERP site, or take the one already there, and put it in
    the employee's User ID, which gives it the Employee role there. The hub's own connection
    makes the account, as the agent sync does (integrations/crm/users.py); the employee is
    saved as the person signed in, so the ERP site decides whether they may. Returns what
    couldn't be done."""
    queued = len(frappe.local.message_log)
    try:
        linked = get_hr_doc("Employee", employee)["doc"].get("user_id")
        if linked == user.name:
            return []
        if linked:
            return [
                _("Their employee record already has the ERP user {0}.").format(linked)
            ]
        client = CRMClient.from_settings()
        erp_user = client.get_user(user.name)
        if not erp_user:
            client.create_user(
                user.name,
                user.full_name,
                frappe.db.get_single_value("HD CRM Settings", "send_welcome_email"),
            )
        elif not erp_user.get("enabled"):
            return [
                _("{0} is disabled on the ERP site. Ask an admin to enable it.").format(
                    user.name
                )
            ]
        saved = save_hr_doc(
            {"doctype": "Employee", "name": employee, "user_id": user.name}
        )
        # a field the person may not write is left out there without an error
        if saved["doc"].get("user_id") != user.name:
            return [
                _(
                    "Your ERP account can't change User ID. Ask an admin to set it to {0}."
                ).format(user.name)
            ]
    except CRMError as e:
        return [e.user_message or str(e)]
    except (frappe.ValidationError, frappe.PermissionError) as e:
        # told on the page instead of as a toast
        del frappe.local.message_log[queued:]
        return [str(e)]
    return []


def give_erp_sales_role(user: str) -> list[str]:
    """Make a Sales team person in no company a Sales User on the ERP site, as a company
    role does for its people (`HDDivision.apply_erp_roles`). Returns what couldn't be done."""
    try:
        client = CRMClient.from_settings()
        erp_user = client.get_user(user) or {}
        have = {row.get("role") for row in erp_user.get("roles") or []}
        if not have & set(SALES_ROLES):
            client.add_role(user, ERP_SALES_ROLES[DIVISION_SALES_USER])
    except CRMError as e:
        return [e.user_message or str(e)]
    return []


def employment_of(employee: str) -> tuple[str, str]:
    """(company, designation) of the employee's record on the ERP site, "" for what it
    hasn't. The account is made by now, so a record that can't be read is no error: the
    welcome then names the hub's brand and `job_of`."""
    queued = len(frappe.local.message_log)
    try:
        doc = get_hr_doc("Employee", employee)["doc"]
    except (CRMError, frappe.ValidationError, frappe.PermissionError):
        del frappe.local.message_log[queued:]
        return "", ""
    return doc.get("company") or "", doc.get("designation") or ""


def job_of(division: str | None, company_role: str | None, wall: str | None) -> str:
    """What a new employee without a designation is told they join as: their company role, or in no company their
    team (an Employee without one)."""
    if division:
        return (
            company_role and frappe.db.get_value(ROLE, company_role, "role_name")
        ) or _("Employee")
    team = {role: label for role, label, _help in TEAMS}.get(wall or "")
    return _(team) if wall and team else _("Employee")


@frappe.whitelist()
def get_welcome() -> dict | None:
    """The celebration the person signed in sees once, after HR made their account:
    {first_name, job, company, division}, or None."""
    saved = frappe.defaults.get_user_default(recruitment_emails.CELEBRATION_KEY)
    if not saved:
        return None
    return {
        **frappe.parse_json(saved),
        "first_name": frappe.db.get_value("User", frappe.session.user, "first_name"),
    }


@frappe.whitelist(methods=["POST"])
def dismiss_welcome():
    frappe.defaults.clear_user_default(recruitment_emails.CELEBRATION_KEY)


def microsoft_email(employee: str) -> str:
    """The employee's Microsoft 365 email, once its license is assigned."""
    account = get_m365_account(employee)
    if not (account and account.get("user_id") and account.get("email")):
        frappe.throw(
            _(
                "Create their Microsoft 365 account first: the hub account uses its email."
            )
        )
    if account.get("status") != "Active":
        frappe.throw(
            _(
                "Their Microsoft 365 license isn't assigned yet, so the mailbox can't get the email to set a password. Refresh its status once IT assigns it."
            )
        )
    return account["email"].strip().lower()


def not_creatable_message(state: str, email: str) -> str:
    if state == "already_agent":
        return _("{0} already has a hub account.").format(email)
    if state == "already_invited":
        return _(
            "An invite to {0} is waiting. Cancel it in Settings → Invite employees to make the account here."
        ).format(email)
    return _("{0} already has an account. Ask an admin to set it up.").format(email)
