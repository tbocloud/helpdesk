"""Company roles and their permissions (docs/companies.md, "Roles & permissions").

Each company has its own roles (`HD Company Role`). A role says, per hub feature (a page of
the menu, keyed by its menu id), whether its people may open it and, where the hub enforces
it, create, edit and delete, and whose records they see. The Company Super Admin role is
built in, has everything and can't be changed.

A role's checkboxes also decide the member's place in the company rules the rest of the hub
reads (`HD Division Member.role`, `derived_role`): managing the company, its overview,
reading every project, the sales-only screens; their sales role on the ERP site
(`erp_sales_role`), whose lead rules decide which leads they see; and their job roles
(`job_roles`): the hub's own roles, such as DM Coordinator or Sales Head, that the rest of
the code checks. A member's job roles are kept to what their company roles give
(`sync_job_roles`), so these are set here and nowhere else for anyone in a company.

A role can also name roles its people get on the ERP site besides the sales role
(`erp_roles`, such as the Accountant's Accounts Manager and Accounts User); never one that
runs the site (`NEVER_ERP_ROLES`).
"""

import frappe
from frappe import _

from helpdesk.content_team import (
    CONTENT_TEAM_ROLE,
    DM_COORDINATOR_ROLE,
    DM_EMPLOYEE_ROLE,
    DM_HEAD_ROLE,
    ERP_EMPLOYEE_ROLE,
    PRESALES_EXECUTIVE_ROLE,
    SALES_EMPLOYEE_ROLE,
    SALES_HEAD_ROLE,
)
from helpdesk.divisions import (
    DIVISION,
    DIVISION_ADMIN,
    DIVISION_MANAGER,
    DIVISION_SALES_USER,
    EMPLOYEE,
    ERP_SALES_ROLES,
    GROUP_ADMIN,
    MANAGE_ROLES,
    MEMBER,
    OVERVIEW_ROLES,
    PROJECT_MANAGER,
    SALES_EXECUTIVE,
    SALES_MANAGER,
    TEAM_ROLES,
    active_division,
    division_members,
    is_super_admin,
)

ROLE = "HD Company Role"
PERMISSION = "HD Company Role Permission"
SUPER_ADMIN_NAME = "Company Super Admin"
ACCOUNTANT = "Accountant"
# roles on the ERP site no company role gives: they run the site, or Frappe sets them itself
NEVER_ERP_ROLES = ("Administrator", "System Manager", "Guest", "All", "Desk User")
OWN, COMPANY = "own", "company"
ACTIONS = ("open", "create", "edit", "delete")

# a role's team: a department wall (docs/departments.md), the job role that keeps its people
# out of the other teams' work: (job role, label, what it keeps out)
TEAMS = (
    (
        "",
        "No team",
        "Works in any department.",
    ),
    (
        ERP_EMPLOYEE_ROLE,
        "ERP team",
        "Works on tickets. The Digital department's projects stay hidden, and new"
        " tickets can be assigned to them automatically.",
    ),
    (
        DM_EMPLOYEE_ROLE,
        "Digital team",
        "Works on content. The ERP department's projects stay hidden.",
    ),
    (
        SALES_EMPLOYEE_ROLE,
        "Sales team",
        "Works on leads. Tasks and tickets can be given to them only with Projects or"
        " Tickets ticked.",
    ),
)
TEAM_ROLES_GIVEN = tuple(role for role, _label, _help in TEAMS if role)
# every job role a company role can give; a member holds exactly those their company
# roles give (`sync_job_roles`)
JOB_ROLES = (
    *TEAM_ROLES_GIVEN,
    CONTENT_TEAM_ROLE,
    DM_COORDINATOR_ROLE,
    DM_HEAD_ROLE,
    SALES_HEAD_ROLE,
    PRESALES_EXECUTIVE_ROLE,
)

# the menu's pages by section: (key = the menu item's id, label). Each can be opened,
# created in, edited and deleted in, with whose records (their own / the whole company).
SECTIONS = (
    (
        "Home",
        (
            ("home", "Home"),
            ("standup", "Stand-up"),
            ("scoreboard", "Scoreboard"),
        ),
    ),
    (
        "Work",
        (
            ("my-work", "My work, board and calendar"),
            ("in-progress", "In progress"),
            ("timesheets", "Timesheets"),
            ("projects", "Projects and tasks"),
            ("project-status", "Project status"),
            ("templates", "Project templates"),
            ("overview", "Team overview"),
            ("team", "Team workload"),
            ("adoption", "Adoption"),
            ("handover", "Handover"),
        ),
    ),
    (
        "Meetings",
        (
            ("all-meetings", "Meetings"),
            ("meeting-types", "Meeting types"),
        ),
    ),
    (
        "Support",
        (
            ("messages", "Messages"),
            ("tickets", "Tickets"),
            ("customer-chats", "Customer chats"),
            ("copilot-board", "Copilot board"),
            ("knowledge-base", "Knowledge base"),
            ("company-knowledge", "Company knowledge"),
        ),
    ),
    (
        "Sales",
        (
            ("sales-dashboard", "Sales dashboard"),
            ("my-targets", "My sales targets"),
            ("todays-calls", "Today's calls"),
            ("leads", "Leads"),
            ("lead-bank", "Add a lead and My leads"),
            ("lead-checklists", "Checklists"),
            ("lead-commission", "Commission"),
            ("weekly-lead-report", "Lead report"),
            ("sales-employee-report", "Sales report"),
            ("sales-head-report", "Sales Head report"),
            ("expenses", "Expenses"),
            ("sales-team-dashboard", "Team dashboard"),
            ("leads-overview", "Sales overview"),
            ("leads-business", "Business"),
            ("sales-targets", "Assign sales targets and team targets"),
            ("sales-team", "Sales team"),
            ("assign-leads", "Assign leads"),
        ),
    ),
    (
        "Content",
        (
            ("content-calendar", "Content"),
            ("content-approval", "Approve posts"),
            ("performance", "Performance"),
        ),
    ),
    (
        "People and HR",
        (
            ("customers", "Customers"),
            ("contacts", "Contacts"),
            ("hr-dashboard", "HR dashboard"),
            ("hr-steps", "Hire, work, grow, pay and exit"),
            ("hr-report", "HR report"),
            ("hr-recruitment-report", "Recruitment report"),
        ),
    ),
    (
        "Reports",
        (
            ("ceo-report", "CEO report"),
            ("divisions", "Companies"),
            ("business-overview", "Business overview"),
            ("lead-status", "Lead status"),
            ("division-reports", "Company reports"),
            ("dm-report", "Digital Marketing report"),
            ("finance-report", "Finance report"),
            ("project-report", "Project report"),
            ("summaries", "Summaries"),
            ("customer-report", "Customer report"),
            ("support-hours", "Support hours"),
        ),
    ),
    (
        "Settings",
        (("company-settings", "Company profile, people and teams"),),
    ),
)
FEATURES = {key for _section, features in SECTIONS for key, _label in features}
FEATURE_LABELS = {
    key: label for _section, features in SECTIONS for key, label in features
}
# the Sales pages that read the CRM, so any of them opens the Leads connection
# (`integrations.crm.leads.can_use_leads`); the others have their own data on the hub
LEADS_PAGES = {
    key
    for section, features in SECTIONS
    if section == "Sales"
    for key, _label in features
} - {"my-targets", "lead-bank", "sales-targets", "sales-team"}
# those the ERP site answers only for someone with a sales role there (`erp_sales_role`);
# Expenses alone, which anyone may be given, doesn't make a salesperson
ERP_SALES_PAGES = LEADS_PAGES - {"expenses"}
# the features a ready-made role limited before every page had every action (`all_of`)
LIMITED_BEFORE = {"leads", "projects"}
WORK = {"my-work", "in-progress", "timesheets", "projects", "project-status"}
OVERVIEW = {"divisions", "business-overview", "lead-status", "division-reports"}
SALES = {
    "sales-dashboard",
    "my-targets",
    "todays-calls",
    "leads",
    "lead-bank",
    "lead-checklists",
    "lead-commission",
    "weekly-lead-report",
    "sales-employee-report",
}
SALES_TEAM = {
    "sales-head-report",
    "sales-team-dashboard",
    "leads-overview",
    "leads-business",
    "sales-targets",
    "sales-team",
    "assign-leads",
}

# the ready-made roles every company starts with: (made from, name, what it is for). The
# first ones are made from a company rule, the others from a job role, whose name they have.
PRESETS = (
    (GROUP_ADMIN, SUPER_ADMIN_NAME, "Everything in the company, these roles included."),
    (DIVISION_ADMIN, "Company Admin", "Runs the company's sales, people and settings."),
    (DIVISION_MANAGER, "Company Manager", "The company's overview, reports and work."),
    (SALES_MANAGER, "Sales Manager", "Every lead of the company and its reports."),
    (SALES_EXECUTIVE, "Sales Executive", "Their own work in the company."),
    (DIVISION_SALES_USER, "Sales User", "Their own and given leads."),
    (PROJECT_MANAGER, "Project Manager", "Every project of the company."),
    (EMPLOYEE, "Employee", "Their own work only."),
    (
        DM_EMPLOYEE_ROLE,
        "DM Employee",
        "The content calendar and their projects; no support or ERP work.",
    ),
    (DM_COORDINATOR_ROLE, "DM Coordinator", "Adds and changes content entries."),
    (
        DM_HEAD_ROLE,
        "Digital Marketing Head",
        "Approves posts and follows the content team.",
    ),
    (CONTENT_TEAM_ROLE, "Content Team", "Content and their own projects only."),
    (
        ERP_EMPLOYEE_ROLE,
        "ERP Employee",
        "Tickets and ERP work; no Digital projects or content.",
    ),
    (SALES_EMPLOYEE_ROLE, "Sales Employee", "The sales screens only."),
    (SALES_HEAD_ROLE, "Sales Head", "Sets sales targets and runs the Sales team."),
    (
        PRESALES_EXECUTIVE_ROLE,
        "Presales Executive",
        "Is given sales targets; no Today's calls.",
    ),
    (
        ACCOUNTANT,
        "Accountant",
        "Books, invoices, payments and the finance report.",
    ),
)
# the roles a ready-made role gives on the ERP site besides the sales role: the Accountant's
# full accounting there, without System Manager (owner, 2027-01-01)
PRESET_ERP_ROLES = {ACCOUNTANT: ("Accounts Manager", "Accounts User")}
# the company rules a ready-made role can be made from (HD Division Member.role)
RULE_PRESETS = {
    GROUP_ADMIN,
    DIVISION_ADMIN,
    DIVISION_MANAGER,
    SALES_MANAGER,
    SALES_EXECUTIVE,
    DIVISION_SALES_USER,
    PROJECT_MANAGER,
    EMPLOYEE,
}
# the features that give a job role (`job_roles`): the ready-made roles made from a company
# rule leave them out, so they give none
JOB_FEATURES = {"content-calendar", "content-approval", "sales-team"}


def teams() -> list[dict]:
    return [{"value": r, "label": _(label), "help": _(h)} for r, label, h in TEAMS]


def sections() -> list[dict]:
    """The features as the Roles & permissions page lists them."""
    return [
        {
            "label": _(section),
            "features": [{"key": key, "label": _(label)} for key, label in features],
        }
        for section, features in SECTIONS
    ]


def preset_permissions(preset: str) -> dict[str, dict]:
    """{feature: {open, create, edit, delete, scope}} of a ready-made role, matching what
    that company role allowed before roles could be set."""
    everything = {key: all_of(key, COMPANY) for key in FEATURES}
    if preset == ACCOUNTANT:
        return accountant_permissions()
    if preset not in RULE_PRESETS:
        return job_preset_permissions(preset)
    if preset == GROUP_ADMIN:
        return everything
    return {
        k: v
        for k, v in rule_preset_permissions(preset, everything).items()
        if k not in JOB_FEATURES
    }


def rule_preset_permissions(preset: str, everything: dict) -> dict[str, dict]:
    if preset in (GROUP_ADMIN, DIVISION_ADMIN):
        if preset == DIVISION_ADMIN:
            # the sales screens, as before (docs/companies.md, "Their screens")
            return {
                k: v
                for k, v in everything.items()
                if k in SALES | SALES_TEAM | OVERVIEW | {"home", "scoreboard"}
                or k == "company-settings"
            }
        return everything
    base = {"home", "standup", "scoreboard", "my-work", "in-progress", "timesheets"}
    if preset == DIVISION_SALES_USER:
        return {
            k: all_of(k, OWN)
            for k in (SALES | {"home", "scoreboard"}) - {"lead-checklists"}
        }
    if preset == DIVISION_MANAGER:
        keys = base | WORK | OVERVIEW | {"overview", "team", "all-meetings"}
        return {k: all_of(k, COMPANY, delete=False) for k in keys} | {
            "company-settings": {"open": 1, "scope": COMPANY}
        }
    if preset == SALES_MANAGER:
        keys = base | WORK | OVERVIEW | SALES | SALES_TEAM | {"all-meetings"}
        perms = {k: all_of(k, COMPANY, delete=False) for k in keys}
        perms["projects"] = all_of("projects", OWN, delete=False)
        return perms
    if preset == PROJECT_MANAGER:
        keys = (
            base | WORK | OVERVIEW | {"overview", "team", "templates", "all-meetings"}
        )
        return {k: all_of(k, COMPANY) for k in keys}
    return {k: all_of(k, OWN, delete=False) for k in base | WORK | {"all-meetings"}}


def job_preset_permissions(job_role: str) -> dict[str, dict]:
    """A ready-made role made from a job role: an Employee's own work plus what the job
    role is for, so its ticks give that job role and nothing more (`job_roles`)."""
    employee = rule_preset_permissions(EMPLOYEE, {})
    if job_role == SALES_EMPLOYEE_ROLE:
        keys = {"home", "scoreboard", "sales-dashboard", "my-targets", "todays-calls"}
        keys |= {"lead-bank", "sales-employee-report", "expenses", "all-meetings"}
        return {k: all_of(k, OWN) for k in keys}
    perms = dict(employee)
    content = {"content-calendar": all_of("content-calendar", OWN)}
    content_view = {"content-calendar": {"open": 1, "scope": COMPANY}}
    extra = {
        DM_EMPLOYEE_ROLE: content_view | {"performance": all_of("performance", OWN)},
        CONTENT_TEAM_ROLE: content_view | {"performance": all_of("performance", OWN)},
        DM_COORDINATOR_ROLE: content | {"performance": all_of("performance", OWN)},
        DM_HEAD_ROLE: content_view
        | {
            k: all_of(k, OWN)
            for k in ("content-approval", "performance", "dm-report", "team")
        },
        ERP_EMPLOYEE_ROLE: {
            k: all_of(k, OWN)
            for k in ("tickets", "knowledge-base", "customers", "contacts")
        },
        SALES_HEAD_ROLE: {
            k: all_of(k, OWN)
            for k in (
                "sales-team",
                "sales-targets",
                "sales-head-report",
                "sales-team-dashboard",
            )
        },
        PRESALES_EXECUTIVE_ROLE: {
            k: all_of(k, OWN) for k in ("my-targets", "sales-dashboard", "lead-bank")
        },
    }
    perms.update(extra.get(job_role, {}))
    return perms


def accountant_permissions() -> dict[str, dict]:
    """An Employee's own work plus the company's expenses, its finance and customer figures,
    and its customers. No overview page: that would make them a manager of the company
    (`derived_role`)."""
    perms = rule_preset_permissions(EMPLOYEE, {})
    perms["expenses"] = all_of("expenses", COMPANY)
    for key in ("finance-report", "customer-report", "customers", "contacts"):
        perms[key] = {"open": 1, "scope": COMPANY}
    return perms


def preset_team(preset: str) -> str:
    return preset if preset in TEAM_ROLES_GIVEN else ""


def all_of(key: str, scope: str, delete: bool = True) -> dict:
    """Every action on `key`. Before every page had every action only Projects' delete and
    Leads' and Projects' records were limited, so a ready-made role limits only those and
    keeps working as it did: elsewhere the hub's other rules alone decide."""
    return {
        "open": 1,
        "create": 1,
        "edit": 1,
        "delete": int(delete or key != "projects"),
        "scope": scope if key in LIMITED_BEFORE else COMPANY,
    }


def clean(permissions: dict) -> dict[str, dict]:
    """`permissions` as a role may hold them: known features only, nothing without open,
    their own records unless the whole company's."""
    out = {}
    for key, value in (permissions or {}).items():
        if key not in FEATURES or not value or not frappe.utils.cint(value.get("open")):
            continue
        out[key] = {"open": 1}
        for action in ACTIONS[1:]:
            out[key][action] = int(bool(frappe.utils.cint(value.get(action))))
        out[key]["scope"] = COMPANY if value.get("scope") == COMPANY else OWN
    return out


def derived_role(permissions: dict, is_super: bool = False, preset: str = "") -> str:
    """The company rule a role's checkboxes amount to (HD Division Member.role)."""
    if is_super:
        return GROUP_ADMIN
    opened = {k for k, v in permissions.items() if v.get("open")}
    manage = bool(permissions.get("company-settings", {}).get("edit"))
    overview = bool(opened & OVERVIEW)
    team = permissions.get("projects", {}).get("scope") == COMPANY
    sales_only = "leads" in opened and not opened & WORK
    if manage:
        role = DIVISION_ADMIN if sales_only else GROUP_ADMIN
    elif overview:
        role = DIVISION_MANAGER if team else SALES_MANAGER
    elif team:
        role = PROJECT_MANAGER
    elif sales_only:
        role = DIVISION_SALES_USER
    else:
        role = EMPLOYEE
    # a ready-made role that still works like the one it was made from keeps its name
    keep = preset in RULE_PRESETS and behaviour(preset) == behaviour(role)
    return preset if keep else role


def behaviour(role: str) -> tuple:
    """What the hub's company rules give `role`, for comparing two roles."""
    return (
        role in MANAGE_ROLES,
        role in OVERVIEW_ROLES,
        role in TEAM_ROLES,
        role in ERP_SALES_ROLES,
        role == DIVISION_SALES_USER,
    )


def erp_sales_role(permissions: dict | None) -> str | None:
    """The sales role on the ERP site a role's sales checkboxes call for: a Sales Manager
    sees every lead of the company there, a Sales User their own and given ones. Without
    Leads, any other page that reads the CRM (Sales Employee's Today's calls) still needs a
    Sales User there, or the ERP site refuses the person."""
    permissions = permissions or {}
    if opens_leads(permissions):
        whole = permissions["leads"].get("scope") == COMPANY
        return "Sales Manager" if whole else "Sales User"
    if any((permissions.get(page) or {}).get("open") for page in ERP_SALES_PAGES):
        return "Sales User"
    return None


def opens_leads(permissions: dict | None) -> bool:
    return bool(((permissions or {}).get("leads") or {}).get("open"))


def job_roles(permissions: dict | None, team: str = "", is_super: bool = False) -> set:
    """The hub's job roles a role's team and checkboxes call for. Content with create or
    edit makes a DM Coordinator, who changes entries; content to open only a Content Team
    writer, who attaches files (the Digital team sees content without it); Approve posts a
    Digital Marketing Head; Sales team a Sales Head; My sales targets without Today's
    calls a Presales Executive. The Company Super Admin role gives none: these reach every
    company, so they are given with a role of their own."""
    if is_super:
        return set()
    permissions = permissions or {}

    def opened(key):
        return bool((permissions.get(key) or {}).get("open"))

    roles = {team} if team in TEAM_ROLES_GIVEN else set()
    content = permissions.get("content-calendar") or {}
    if opened("content-approval"):
        roles.add(DM_HEAD_ROLE)
    if content.get("open") and (content.get("create") or content.get("edit")):
        roles.add(DM_COORDINATOR_ROLE)
    elif content.get("open") and not roles & {DM_EMPLOYEE_ROLE, DM_HEAD_ROLE}:
        roles.add(CONTENT_TEAM_ROLE)
    if opened("sales-team"):
        roles.add(SALES_HEAD_ROLE)
    if opened("my-targets") and not opened("todays-calls"):
        roles.add(PRESALES_EXECUTIVE_ROLE)
    return roles


def role_gives(
    permissions: dict, team: str = "", is_super: bool = False, erp_roles=()
) -> dict:
    """The User roles a company role with these checkboxes sets for its people: {hub: the
    job roles, erp: the sales role on the ERP site or None, erp_roles: the others it names
    there}."""
    return {
        "hub": sorted(job_roles(permissions, team, is_super)),
        "erp": erp_sales_role(permissions),
        "erp_roles": [] if is_super else clean_erp_roles(erp_roles),
    }


def clean_erp_roles(roles) -> list[str]:
    """`roles` as a company role may give them on the ERP site: named once, in order, never
    one of `NEVER_ERP_ROLES`."""
    out = []
    for role in roles or ():
        role = (role or "").strip()
        if role and role not in NEVER_ERP_ROLES and role not in out:
            out.append(role)
    return out


# ---------- reading roles ----------


def role_permissions(role: str | None) -> dict[str, dict] | None:
    """{feature: {open, create, edit, delete, scope}} of a company role; None for none."""
    if not role:
        return None
    return role_permissions_of(frappe.get_cached_doc(ROLE, role))


def role_permissions_of(doc) -> dict[str, dict]:
    """`role_permissions` of a role document, saved or not."""
    if doc.is_super_admin:
        return {key: all_of(key, COMPANY) for key in FEATURES}
    return {
        row.feature: {
            "open": row.can_open,
            "create": row.can_create,
            "edit": row.can_edit,
            "delete": row.can_delete,
            "scope": row.scope or "",
        }
        for row in doc.permissions
        if row.can_open and row.feature in FEATURES
    }


def role_erp_roles(role: str | None) -> list[str]:
    """The roles a company role gives on the ERP site besides the sales role."""
    if not role:
        return []
    doc = frappe.get_cached_doc(ROLE, role)
    if doc.is_super_admin:
        return []
    return clean_erp_roles(row.erp_role for row in doc.erp_roles)


def page_labels(permissions: dict | None) -> list[str]:
    """The menu's names of the pages a role opens, in the menu's order."""
    permissions = permissions or {}
    return [
        _(label)
        for _section, features in SECTIONS
        for key, label in features
        if (permissions.get(key) or {}).get("open")
    ]


def role_job_roles(role: str | None) -> set:
    """The job roles a company role gives."""
    if not role:
        return set()
    doc = frappe.get_cached_doc(ROLE, role)
    return job_roles(role_permissions(role), doc.team or "", doc.is_super_admin)


def member_role(user: str, division: str | None) -> str | None:
    """The company role `user` has in `division`, if any."""
    if not division:
        return None
    return frappe.db.get_value(
        MEMBER,
        {"parent": division, "parenttype": DIVISION, "user": user},
        "company_role",
    )


def active_permissions(user: str | None = None) -> dict[str, dict] | None:
    """What `user` may do in their active company, by feature; None when no company role
    limits them (a Super Admin, "All companies", or no role there): the hub's other rules
    alone decide then."""
    user = user or frappe.session.user
    if is_super_admin(user):
        return None
    return role_permissions(member_role(user, active_division(user)))


def can(feature: str, action: str = "open", user: str | None = None) -> bool:
    """Whether the active company role lets `user` do `action` with `feature`; True when
    no company role limits them."""
    permissions = active_permissions(user)
    if permissions is None:
        return True
    value = permissions.get(feature) or {}
    return bool(value.get("open") and value.get(action))


def ticked(*features: str, user: str | None = None) -> bool:
    """Whether the active company role opens any of `features`: a page's gate is its own rule
    or this, so a ticked page always opens. False when no company role limits `user`: the
    page's own rule alone decides then."""
    permissions = active_permissions(user)
    return any((permissions.get(f) or {}).get("open") for f in features if permissions)


def ticked_company(*features: str, user: str | None = None) -> str | None:
    """The company a page that only the tick opens shows whole: the active one; None when
    it isn't ticked, or the role says their own records."""
    if not ticked(*features, user=user) or own_only(features, user):
        return None
    return active_division(user)


def ticked_people(*features: str, user: str | None = None) -> set[str]:
    """Whose work a page that only the tick opens shows: the active company's people, or just
    `user` where the role says their own records; nobody when it isn't ticked."""
    user = user or frappe.session.user
    if not ticked(*features, user=user):
        return set()
    company = ticked_company(*features, user=user)
    return (division_members([company]) if company else set()) | {user}


def users_ticked(feature: str) -> list[str]:
    """Everyone with a company role that opens `feature`, whichever company they work in now
    (`ticked` tells that)."""
    member, permission = frappe.qb.DocType(MEMBER), frappe.qb.DocType(PERMISSION)
    role = frappe.qb.DocType(ROLE)
    return (
        frappe.qb.from_(member)
        .join(role)
        .on(role.name == member.company_role)
        .left_join(permission)
        .on((permission.parent == role.name) & (permission.feature == feature))
        .select(member.user)
        .distinct()
        .where(member.parenttype == DIVISION)
        .where((role.is_super_admin == 1) | (permission.can_open == 1))
        .run(pluck=True)
    )


def require(feature: str, action: str = "open", user: str | None = None):
    if not can(feature, action, user):
        refuse(feature, action, user)


# ---------- records ----------

# the hub's records each feature works on: doctype: (the features whose ticks decide,
# the fields naming whose it is besides its owner, the actions checked)
# Projects and their tasks have their own (`tasky.permissions`: `company_allows_projects`)
RECORDS = {
    "Task": (("home", "my-work", "in-progress"), ("_assign",)),
    "HD Standup": (("standup",), ("user",)),
    "Timesheet": (("timesheets",), ("employee",)),
    "HD Project Status Update": (("project-status",), ("written_by",)),
    "HD Task Template": (("templates",), ()),
    "HD Employee Handover": (("handover",), ("employee", "default_owner")),
    # anyone schedules a meeting: a role's Create box doesn't hold it back
    "HD Meeting": (("all-meetings",), ("scheduled_by",), ("edit", "delete")),
    "HD Meeting Type": (("meeting-types",), ()),
    "HD Chat Conversation": (("messages",), ("lead_owner", "_assign")),
    "HD Chat Message": (("messages",), ()),
    "HD Ticket": (("tickets",), ("_assign", "raised_by")),
    "HDS Copilot Change Set": (("copilot-board",), ("applied_by",)),
    "HD Article": (("knowledge-base",), ("author",)),
    "HD Article Category": (("knowledge-base",), ()),
    "HD Company Knowledge": (("company-knowledge",), ()),
    "HD Sales Target": (("my-targets", "sales-targets"), ("employee",)),
    "HD Lead Checklist": (("lead-checklists",), ()),
    # Content's create and edit make a DM Coordinator (`job_roles`), whose rules decide
    # them; writers change their own entries without either
    "HD Content Post": (
        ("content-calendar", "content-approval"),
        ("writer", "designer", "marketer", "video_editor"),
        ("delete",),
    ),
    "HD Content Campaign": (("content-calendar",), (), ("delete",)),
    "HD Customer": (("customers",), ("ticket_owner", "backup_ticket_owner")),
    "Contact": (("contacts",), ()),
    "HD Work Summary": (("summaries",), ()),
}
PTYPE_ACTIONS = {"create": "create", "write": "edit", "delete": "delete"}
# what the "*" has_permission hook answers when the company role doesn't object. Frappe 15
# takes the first hook that answers True or False (this "*" one is asked first) and skips
# the rest, so it must be None there, leaving the doctype's own hook to decide; Frappe 16
# asks every hook and refuses on any falsy answer, so None would refuse everything there.
NO_OBJECTION = True if int(frappe.__version__.split(".")[0]) >= 16 else None
# a record with this field set is another page's: a task in a project follows the
# Projects ticks (`tasky.permissions`), so My work's ticks only decide loose tasks
HANDED_OVER = {"Task": "project"}


def is_handed_over(doc) -> bool:
    field = HANDED_OVER.get(doc.doctype)
    return bool(field and doc.get(field))


def opened_ticks(features, user: str | None = None) -> list[dict] | None:
    """The active company role's ticks for those of `features` it opens; None when no
    company role limits `user` or it opens none of them: a page the role doesn't open
    leaves its records to the hub's other rules, as before (a customer's ticket, a task
    made from a stand-up)."""
    permissions = active_permissions(user)
    if permissions is None:
        return None
    ticks = [permissions[f] for f in features if (permissions.get(f) or {}).get("open")]
    return ticks or None


def allows(features, action: str, user: str | None = None) -> bool:
    """Whether the company role lets `user` do `action` with the records of `features`."""
    ticks = opened_ticks(features, user)
    return ticks is None or any(t.get(action) for t in ticks)


def require_action(feature: str, action: str, user: str | None = None):
    """For the pages whose records live on the ERP site, checked where the hub calls it."""
    if not allows((feature,), action, user):
        refuse(feature, action, user)


def own_only(features, user: str | None = None) -> bool:
    """Whether the company role shows `user` only their own records of `features`."""
    ticks = opened_ticks(features, user)
    return bool(ticks) and all(t.get("scope") == OWN for t in ticks)


def is_theirs(doc, fields, user: str) -> bool:
    if doc.owner == user:
        return True
    for field in fields:
        value = doc.get(field)
        if field == "_assign":
            if user in (frappe.parse_json(value) or []):
                return True
        elif value and value in (user, employee_of(user)):
            return True
    return False


def employee_of(user: str) -> str | None:
    return frappe.db.get_value("Employee", {"user_id": user}, "name", cache=True)


def record_problem(doc, action: str, user: str) -> bool:
    """Whether the company role refuses `user` `action` on `doc`, a record of RECORDS."""
    features, fields, *checked = RECORDS[doc.doctype]
    if action in (checked[0] if checked else ACTIONS[1:]) and not allows(
        features, action, user
    ):
        return True
    return (
        action != "create"
        and own_only(features, user)
        and not is_theirs(doc, fields, user)
    )


def require_record(doc, action: str | None = None, user: str | None = None):
    """A page's own endpoint, before it creates, edits or deletes one of its records
    (`doc`, or its doctype for a create): most save with ignore_permissions, which skips
    has_permission. Only there: a record another page saves on the way (the timesheet a
    finished task logs, a ticket's new contact) never trips this page's ticks."""
    if isinstance(doc, str):
        doc, action = frappe._dict(doctype=doc), action or "create"
    if doc.doctype not in RECORDS or is_handed_over(doc):
        return
    if action is None:
        action = "create" if doc.is_new() else "edit"
    if record_problem(doc, action, user or frappe.session.user):
        refuse(RECORDS[doc.doctype][0][0], action, user)


ACTION_WORDS = {
    "create": "adding",
    "edit": "editing",
    "delete": "deleting",
    "open": "opening",
}


def refused(reason: str) -> bool:
    """A has_permission hook's "no", with why: Frappe shows the reason above its own
    "Not allowed via controller permission check", which names no rule."""
    from frappe.permissions import push_perm_check_log

    push_perm_check_log(reason)
    return False


def not_allowed_by_role(feature: str, action: str, user: str | None = None) -> str:
    """Why the company role refuses, in the words of its row on Roles & permissions: the
    company whose role it is, and the page and box not ticked."""
    company = active_division(user or frappe.session.user)
    return _("Your role in {0} doesn't allow {1} on the {2} page.").format(
        frappe.bold(company) if company else _("this company"),
        _(ACTION_WORDS.get(action, action)),
        frappe.bold(_(FEATURE_LABELS.get(feature, feature))),
    )


def refuse(feature: str, action: str, user: str | None = None):
    frappe.throw(not_allowed_by_role(feature, action, user), frappe.PermissionError)


def record_has_permission(doc, ptype=None, user=None):
    """has_permission ("*"): refuses what the company role doesn't allow, else leaves it
    to the doctype's own rules (`NO_OBJECTION`)."""
    if isinstance(doc, str) or doc.doctype not in RECORDS or is_handed_over(doc):
        return NO_OBJECTION
    action = PTYPE_ACTIONS.get(ptype or "read", "open")
    user = user or frappe.session.user
    features, fields, *_rest = RECORDS[doc.doctype]
    if action == "open":
        if own_only(features, user) and not is_theirs(doc, fields, user):
            return refused(
                _("Your role shows you only your own records on the {0} page.").format(
                    frappe.bold(_(FEATURE_LABELS[features[0]]))
                )
            )
        return NO_OBJECTION
    if record_problem(doc, action, user):
        return refused(not_allowed_by_role(features[0], action, user))
    return NO_OBJECTION


def record_query(user=None, doctype=None) -> str | None:
    """permission_query_conditions ("*"): only their own records where the role says so."""
    if doctype not in RECORDS:
        return None
    user = user or frappe.session.user
    features, fields, *_rest = RECORDS[doctype]
    if not own_only(features, user):
        return None
    table = f"`tab{doctype}`"
    u = frappe.db.escape(user)
    mine = [f"{table}.`owner` = {u}"]
    if doctype in HANDED_OVER:
        mine.append(f"ifnull({table}.`{HANDED_OVER[doctype]}`, '') != ''")
    employee = employee_of(user)
    for field in fields:
        if field == "_assign":
            mine.append(
                f"{table}.`_assign` like {frappe.db.escape(f'%{frappe.as_json(user)}%')}"
            )
        else:
            names = [u] + ([frappe.db.escape(employee)] if employee else [])
            mine.append(f"{table}.`{field}` in ({', '.join(names)})")
    return "(" + " or ".join(mine) + ")"


def scope(feature: str, user: str | None = None) -> str | None:
    """Whose records of `feature` the active company role shows: "own", "company", or
    None when no company role limits them."""
    permissions = active_permissions(user)
    if permissions is None:
        return None
    return (permissions.get(feature) or {}).get("scope") or OWN


def managed_companies(user: str | None = None) -> list[str]:
    """The companies whose roles `user` may change: every one for a Super Admin, else those
    where they are a Company Super Admin."""
    user = user or frappe.session.user
    if is_super_admin(user):
        return frappe.get_all(DIVISION, pluck="name", order_by="division_name asc")
    role = frappe.qb.DocType(ROLE)
    member = frappe.qb.DocType(MEMBER)
    return (
        frappe.qb.from_(member)
        .join(role)
        .on(role.name == member.company_role)
        .select(member.parent)
        .where(
            (member.user == user)
            & (member.parenttype == DIVISION)
            & (role.is_super_admin == 1)
        )
    ).run(pluck=True)


def can_manage_roles(user: str | None = None, division: str | None = None) -> bool:
    companies = managed_companies(user)
    return division in companies if division else bool(companies)


# ---------- ready-made roles ----------


def make_presets(division: str) -> dict[str, str]:
    """Create the ready-made roles a company lacks; {made from: role name} of all of them."""
    have = {
        r.preset: r.name
        for r in frappe.get_all(ROLE, {"division": division}, ["name", "preset"])
        if r.preset
    }
    taken = set(frappe.get_all(ROLE, {"division": division}, pluck="role_name"))
    for preset, name, description in PRESETS:
        # a role the company made with that name stays as it is
        if preset in have or name in taken:
            continue
        doc = frappe.get_doc(
            {
                "doctype": ROLE,
                "division": division,
                "role_name": name,
                "description": description,
                "preset": preset,
                "is_super_admin": int(preset == GROUP_ADMIN),
                "team": preset_team(preset),
                "permissions": rows(preset_permissions(preset)),
                "erp_roles": [
                    {"erp_role": r} for r in PRESET_ERP_ROLES.get(preset, ())
                ],
            }
        )
        doc.insert(ignore_permissions=True)
        have[preset] = doc.name
    return have


def rows(permissions: dict[str, dict]) -> list[dict]:
    return [
        {
            "feature": key,
            "can_open": 1,
            "can_create": v.get("create", 0),
            "can_edit": v.get("edit", 0),
            "can_delete": v.get("delete", 0),
            "scope": v.get("scope") or "",
        }
        for key, v in clean(permissions).items()
    ]


# ---------- job roles ----------


def sync_job_roles(users) -> None:
    """Give each of `users` the job roles their company roles give, and take back the ones
    they no longer give (someone who leaves every company loses them all). Super Admins
    and System Managers keep theirs: the hub's other rules give them everything anyway."""
    for user in set(users or ()):
        if user in ("Administrator", "Guest") or is_super_admin(user):
            continue
        if not frappe.db.exists("User", user):
            continue
        doc = frappe.get_doc("User", user)
        have = {row.role for row in doc.roles}
        if "System Manager" in have:
            continue
        want = set()
        for role in user_company_roles(user):
            want |= role_job_roles(role)
        want &= set(existing_roles())
        drop = (have & set(JOB_ROLES)) - want
        add = want - have
        if not (add or drop):
            continue
        doc.set("roles", [row for row in doc.roles if row.role not in drop])
        for role in sorted(add):
            doc.append("roles", {"role": role})
        doc.flags.ignore_permissions = True
        doc.save()


def tell_access_changed(users) -> None:
    """The open hub tabs of `users` read their access again, so a changed role shows in
    their menu without a reload (App.vue)."""
    for user in set(users or ()):
        frappe.publish_realtime(
            "helpdesk:access-changed", {}, user=user, after_commit=True
        )


def user_company_roles(user: str) -> list[str]:
    return frappe.get_all(
        MEMBER,
        {"user": user, "parenttype": DIVISION, "company_role": ("is", "set")},
        pluck="company_role",
    )


def existing_roles() -> list[str]:
    return frappe.get_all("Role", {"name": ("in", JOB_ROLES)}, pluck="name")


def in_a_company(user: str) -> str | None:
    """The name of a company `user` is a member of, if any: their job roles come from
    their role there."""
    division = frappe.db.get_value(
        MEMBER, {"user": user, "parenttype": DIVISION}, "parent"
    )
    return division and frappe.db.get_value(DIVISION, division, "division_name")


def refuse_for_member(user: str) -> None:
    """Job roles of a company member are set by their company role, never by hand."""
    company = in_a_company(user)
    if company:
        frappe.throw(
            _(
                "{0}'s job comes from their role in {1}: change it in Settings →"
                " Companies → People, or in Roles & permissions."
            ).format(user, company)
        )
