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
    is_super_admin,
)

ROLE = "HD Company Role"
PERMISSION = "HD Company Role Permission"
SUPER_ADMIN_NAME = "Company Super Admin"
OWN, COMPANY = "own", "company"
ACTIONS = ("open", "create", "edit", "delete")

# a role's team: a department wall (docs/departments.md), the job role that keeps its people
# out of the other teams' work: (job role, label, what it keeps out)
TEAMS = (
    ("", "No team", "Works in any department."),
    (
        ERP_EMPLOYEE_ROLE,
        "ERP team",
        "Works on tickets. Never sees the Digital department's projects or the content.",
    ),
    (
        DM_EMPLOYEE_ROLE,
        "Digital team",
        "Gets the content calendar. Tickets, customers, contacts, templates, the"
        " knowledge base and the support reports stay hidden, and so do the ERP"
        " department's projects.",
    ),
    (
        SALES_EMPLOYEE_ROLE,
        "Sales team",
        "Sees only the sales screens: no tasks, projects, tickets or content.",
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

# the menu's pages by section: (key = the menu item's id, label, what can be set). "o" open,
# "c" create, "e" edit, "d" delete: only where the server enforces them; "s" whose records.
SECTIONS = (
    (
        "Home",
        (
            ("home", "Home", "o"),
            ("standup", "Stand-up", "o"),
            ("scoreboard", "Scoreboard", "o"),
        ),
    ),
    (
        "Work",
        (
            ("my-work", "My work, board and calendar", "o"),
            ("in-progress", "In progress", "o"),
            ("timesheets", "Timesheets", "o"),
            ("projects", "Projects and tasks", "ocdes"),
            ("project-status", "Project status", "o"),
            ("templates", "Project templates", "o"),
            ("overview", "Team overview", "o"),
            ("team", "Team workload", "o"),
            ("adoption", "Adoption", "o"),
            ("handover", "Handover", "o"),
        ),
    ),
    (
        "Meetings",
        (
            ("all-meetings", "Meetings", "o"),
            ("meeting-types", "Meeting types", "o"),
        ),
    ),
    (
        "Support",
        (
            ("messages", "Messages", "o"),
            ("tickets", "Tickets", "o"),
            ("customer-chats", "Customer chats", "o"),
            ("copilot-board", "Copilot board", "o"),
            ("ai-models", "AI models", "o"),
            ("knowledge-base", "Knowledge base", "o"),
            ("company-knowledge", "Company knowledge", "o"),
        ),
    ),
    (
        "Sales",
        (
            ("sales-dashboard", "Sales dashboard", "o"),
            ("my-targets", "My sales targets", "o"),
            ("todays-calls", "Today's calls", "o"),
            ("leads", "Leads", "oces"),
            ("lead-bank", "Add a lead and My leads", "o"),
            ("lead-checklists", "Checklists", "o"),
            ("lead-commission", "Commission", "o"),
            ("weekly-lead-report", "Lead report", "o"),
            ("sales-employee-report", "Sales report", "o"),
            ("sales-head-report", "Sales Head report", "o"),
            ("expenses", "Expenses", "o"),
            ("sales-team-dashboard", "Team dashboard", "o"),
            ("leads-overview", "Sales overview", "o"),
            ("leads-business", "Business", "o"),
            ("sales-targets", "Assign sales targets and team targets", "o"),
            ("sales-team", "Sales team", "o"),
            ("assign-leads", "Assign leads", "o"),
        ),
    ),
    (
        "Content",
        (
            ("content-calendar", "Content", "oce"),
            ("content-approval", "Approve posts", "o"),
            ("performance", "Performance", "o"),
        ),
    ),
    (
        "People and HR",
        (
            ("customers", "Customers", "o"),
            ("contacts", "Contacts", "o"),
            ("hr-dashboard", "HR dashboard", "o"),
            ("hr-steps", "Hire, work, grow, pay and exit", "o"),
            ("hr-report", "HR report", "o"),
            ("hr-recruitment-report", "Recruitment report", "o"),
        ),
    ),
    (
        "Reports",
        (
            ("divisions", "Companies", "o"),
            ("business-overview", "Business overview", "o"),
            ("lead-status", "Lead status", "o"),
            ("division-reports", "Company reports", "o"),
            ("dm-report", "Digital Marketing report", "o"),
            ("finance-report", "Finance report", "o"),
            ("project-report", "Project report", "o"),
            ("summaries", "Summaries", "o"),
            ("customer-report", "Customer report", "o"),
            ("support-hours", "Support hours", "o"),
        ),
    ),
    (
        "Settings",
        (("company-settings", "Company profile, people and teams", "oe"),),
    ),
)
FEATURES = {
    key: kinds for _section, features in SECTIONS for key, _label, kinds in features
}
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
# first ones are made from a company rule, the others from a job role.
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
        "Digital team",
        "The content calendar and their projects; no support or ERP work.",
    ),
    (DM_COORDINATOR_ROLE, "DM Coordinator", "Adds and changes content entries."),
    (
        DM_HEAD_ROLE,
        "Digital Marketing Head",
        "Approves posts and follows the content team.",
    ),
    (CONTENT_TEAM_ROLE, "Content writer", "Content and their own projects only."),
    (
        ERP_EMPLOYEE_ROLE,
        "ERP team",
        "Tickets and ERP work; no Digital projects or content.",
    ),
    (SALES_EMPLOYEE_ROLE, "Sales Employee", "The sales screens only."),
    (SALES_HEAD_ROLE, "Sales Head", "Sets sales targets and runs the Sales team."),
    (
        PRESALES_EXECUTIVE_ROLE,
        "Presales Executive",
        "Is given sales targets; no Today's calls.",
    ),
)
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
            "features": [
                {
                    "key": key,
                    "label": _(label),
                    "actions": [a for a in ACTIONS if a[0] in kinds],
                    "scoped": "s" in kinds,
                }
                for key, label, kinds in features
            ],
        }
        for section, features in SECTIONS
    ]


def preset_permissions(preset: str) -> dict[str, dict]:
    """{feature: {open, create, edit, delete, scope}} of a ready-made role, matching what
    that company role allowed before roles could be set."""
    everything = {key: all_of(key, COMPANY) for key in FEATURES}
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
            "company-settings": {"open": 1, "scope": ""}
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
    content_view = {"content-calendar": {"open": 1, "scope": ""}}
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


def preset_team(preset: str) -> str:
    return preset if preset in TEAM_ROLES_GIVEN else ""


def all_of(key: str, scope: str, delete: bool = True) -> dict:
    kinds = FEATURES[key]
    return {
        "open": 1,
        "create": int("c" in kinds),
        "edit": int("e" in kinds),
        "delete": int("d" in kinds and delete),
        "scope": scope if "s" in kinds else "",
    }


def clean(permissions: dict) -> dict[str, dict]:
    """`permissions` as a role may hold them: known features only, an action only where
    the feature has it, nothing without open, a scope only where it applies."""
    out = {}
    for key, value in (permissions or {}).items():
        kinds = FEATURES.get(key)
        if not kinds or not value or not frappe.utils.cint(value.get("open")):
            continue
        out[key] = {"open": 1, "scope": ""}
        for action in ACTIONS[1:]:
            out[key][action] = int(
                action[0] in kinds and bool(frappe.utils.cint(value.get(action)))
            )
        if "s" in kinds:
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
    """The sales role on the ERP site a role's lead checkboxes call for: a Sales Manager
    sees every lead of the company there, a Sales User their own and given ones."""
    leads = (permissions or {}).get("leads") or {}
    if not leads.get("open"):
        return None
    return "Sales Manager" if leads.get("scope") == COMPANY else "Sales User"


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


def team_problem(permissions: dict, team: str) -> str | None:
    """Why `team` can't go with these checkboxes: a wall that would keep its people out of
    the content they are ticked for."""
    content = permissions.get("content-calendar") or {}
    if not content.get("open"):
        return None
    if team == SALES_EMPLOYEE_ROLE:
        return _(
            "The Sales team never sees content: untick Content or pick another team."
        )
    if team == ERP_EMPLOYEE_ROLE and not (content.get("create") or content.get("edit")):
        return _(
            "The ERP team sees content only to change it: tick Create or Edit on Content,"
            " untick it, or pick another team."
        )
    return None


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


def require(feature: str, action: str = "open", user: str | None = None):
    if not can(feature, action, user):
        frappe.throw(
            _("Your role in this company doesn't allow that."), frappe.PermissionError
        )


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
