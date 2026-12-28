"""Companies: the countries TeamBackOffice works in (India, KSA, UAE, ...), each a Company
on the one ERP site (Settings → CRM), with its own people and records (docs/companies.md).
The code keeps the name "division" (`HD Division`, `division` fields, the app's API):
a division is a company.

- Super Admins (System Managers and Agent Managers, the hub's existing full-access roles)
  see every division.
- Everyone else sees the divisions they are a member of (`HD Division Member`), with one
  role per division.
- A record with a division (a Project, and a Task through its project) is seen only by
  that division's members; a record with none stays as visible as it always was.
- ERP data (leads, customers, quotations, HR) is split by the ERP site's Company: each
  division names its `erp_company`, and its members get a User Permission for it there.
- Until the first division is made, nothing changes for anyone.
"""

import frappe
from frappe import _

from helpdesk.integrations.crm.client import CRMClient
from helpdesk.utils import brand_name

DIVISION = "HD Division"
MEMBER = "HD Division Member"
ACTIVE_DEFAULT = "hd_active_division"

GROUP_ADMIN = "Group Admin"
DIVISION_ADMIN = "Division Admin"
DIVISION_MANAGER = "Division Manager"
SALES_MANAGER = "Sales Manager"
SALES_EXECUTIVE = "Sales Executive"
DIVISION_SALES_USER = "Division Sales User"
PROJECT_MANAGER = "Project Manager"
EMPLOYEE = "Employee"
# highest first; the options of HD Division Member.role
ROLES = (
    GROUP_ADMIN,
    DIVISION_ADMIN,
    DIVISION_MANAGER,
    SALES_MANAGER,
    SALES_EXECUTIVE,
    DIVISION_SALES_USER,
    PROJECT_MANAGER,
    EMPLOYEE,
)
# may change the division's profile, members, teams and departments
MANAGE_ROLES = {GROUP_ADMIN, DIVISION_ADMIN}
# the role each is given on the ERP site, whose lead rules then apply: a Sales Manager sees
# every lead of their company there, a Sales User the leads they own, were given or created
ERP_SALES_ROLES = {DIVISION_ADMIN: "Sales Manager", DIVISION_SALES_USER: "Sales User"}
# may open the division's overview and reports
OVERVIEW_ROLES = {
    GROUP_ADMIN,
    DIVISION_ADMIN,
    DIVISION_MANAGER,
    SALES_MANAGER,
    PROJECT_MANAGER,
}

# see every project and task of the division (read only) and its people's work, as their
# team's managers; Sales Managers see their team's leads on the ERP site instead
TEAM_ROLES = {GROUP_ADMIN, DIVISION_ADMIN, DIVISION_MANAGER, PROJECT_MANAGER}


def divisions_on() -> bool:
    return bool(frappe.db.count(DIVISION))


def is_super_admin(user: str | None = None) -> bool:
    # imported here: tasky.permissions imports this module
    from helpdesk.tasky.permissions import is_tasky_admin

    return is_tasky_admin(user or frappe.session.user)


def memberships(user: str | None = None) -> dict[str, str]:
    """{division: role} of the user's active divisions, by division name."""
    user = user or frappe.session.user
    division = frappe.qb.DocType(DIVISION)
    member = frappe.qb.DocType(MEMBER)
    rows = (
        frappe.qb.from_(member)
        .join(division)
        .on(division.name == member.parent)
        .select(member.parent, member.role)
        .where(
            (member.user == user)
            & (member.parenttype == DIVISION)
            & (division.status == "Active")
        )
        .orderby(division.division_name)
        .run()
    )
    return dict(rows)


def active_divisions() -> list[dict]:
    return frappe.get_all(
        DIVISION,
        filters={"status": "Active"},
        fields=[
            "name",
            "division_name",
            "country",
            "currency",
            "erp_company",
            "exchange_rate",
        ],
        order_by="division_name asc",
    )


def user_divisions(user: str | None = None) -> list[str]:
    """The divisions whose records the user sees: every active one for a Super Admin."""
    if is_super_admin(user):
        return [d.name for d in active_divisions()]
    return list(memberships(user))


def can_see_division(division: str | None, user: str | None = None) -> bool:
    if not division or is_super_admin(user):
        return True
    return division in memberships(user)


def can_manage_division(division: str, user: str | None = None) -> bool:
    if is_super_admin(user):
        return True
    return memberships(user).get(division) in MANAGE_ROLES


def overview_divisions(user: str | None = None) -> list[str]:
    """The divisions whose overview and reports the user may open: every one for a Super
    Admin, else those where they hold an overview role."""
    user = user or frappe.session.user
    divisions = active_divisions()
    if is_super_admin(user):
        return [d.name for d in divisions]
    mine = memberships(user)
    return [d.name for d in divisions if mine.get(d.name) in OVERVIEW_ROLES]


def team_divisions(user: str | None = None) -> list[str]:
    """The active divisions whose projects, tasks and people the user oversees as a
    manager (`TEAM_ROLES`). Super Admins see everything anyway and get none here."""
    return [d for d, role in memberships(user).items() if role in TEAM_ROLES]


def division_members(divisions: list[str] | set[str]) -> set[str]:
    """The users who are members of any of `divisions`."""
    if not divisions:
        return set()
    return set(
        frappe.get_all(
            MEMBER,
            filters={"parenttype": DIVISION, "parent": ("in", list(divisions))},
            pluck="user",
        )
    )


def company_people(rows: list[dict], keep=()) -> list[dict]:
    """`rows` (each with a `user`) cut to the people of the signed-in person's active
    company, plus anyone in `keep`; all of them on "All companies" or with no companies.
    The ERP site is one for every company, so its lists of people name everyone's."""
    company = active_division()
    if not company:
        return rows
    members = division_members([company])
    return [r for r in rows if r.get("user") in members or r.get("user") in keep]


def team_scope(user: str | None = None) -> set[str] | None:
    """Whose work the user's team views may hold, by division: None when divisions don't
    narrow them (no divisions, or a Super Admin on "All divisions"); else the members of
    the active division (a Super Admin, or a manager who switched), and for a manager
    without an active division, of the divisions they oversee. Always includes the user."""
    user = user or frappe.session.user
    if not divisions_on():
        return None
    active = active_division(user)
    if is_super_admin(user):
        return None if not active else division_members([active]) | {user}
    if active:
        return division_members([active]) | {user}
    return division_members(team_divisions(user)) | {user}


def mobile_divisions(user: str | None = None) -> dict:
    """The TBO Smart app's division payload (docs/tbo-smart-api.md, Divisions): every
    company the user is in (all for a Super Admin), each with the ERP site's URL (the app's
    HR and CRM site; one site for every company), its ERP company, currency, time zone and
    language; the active one; and whether they may switch. Never an ERP key or secret."""
    user = user or frappe.session.user
    super_admin = is_super_admin(user)
    mine = memberships(user)
    switchable = set(switchable_divisions(user))
    rows = frappe.get_all(
        DIVISION,
        filters={"status": "Active"},
        fields=[
            "name",
            "division_name",
            "country",
            "currency",
            "time_zone",
            "language",
            "erp_company",
        ],
        order_by="division_name asc",
    )
    url = erp_url()
    out = []
    for d in rows:
        if not (super_admin or d.name in mine):
            continue
        role = mine.get(d.name)
        out.append(
            {
                "code": d.name,
                "name": d.division_name,
                "country": d.country,
                "currency": d.currency,
                "time_zone": d.time_zone,
                "language": d.language,
                "erp_url": url,
                "erp_company": d.erp_company,
                "role": role,
                "can_switch": d.name in switchable,
                "manages": super_admin or role in OVERVIEW_ROLES,
            }
        )
    return {
        "divisions": out,
        "active": active_division(user),
        "can_switch": can_switch_division(user),
        "is_super_admin": super_admin,
    }


def erp_url() -> str | None:
    """The public URL of the ERP site (the CRM connection in Settings → CRM); None when
    there is none."""
    url = frappe.db.get_single_value("HD CRM Settings", "site_url")
    return (url or "").strip().rstrip("/") or None


def is_division_manager(user: str | None = None) -> bool:
    """A Super Admin, or someone holding a manager role in their active division (any of
    their divisions when none is active): the app's management view."""
    user = user or frappe.session.user
    if is_super_admin(user):
        return True
    mine = memberships(user)
    active = active_division(user)
    if active:
        return mine.get(active) in OVERVIEW_ROLES
    return any(role in OVERVIEW_ROLES for role in mine.values())


def division_condition(column: str, user: str | None = None) -> str | None:
    """SQL for a permission query: `column` is empty or one of the user's divisions.
    None when the user isn't narrowed (a Super Admin, or no divisions yet)."""
    user = user or frappe.session.user
    if is_super_admin(user) or not divisions_on():
        return None
    unassigned = f"ifnull({column}, '') = ''"
    mine = memberships(user)
    if not mine:
        return f"({unassigned})"
    allowed = ", ".join(frappe.db.escape(d) for d in mine)
    return f"({unassigned} or {column} in ({allowed}))"


# ---------- the active division ----------


def switchable_divisions(user: str | None = None) -> list[str]:
    """The divisions the user may switch to: every active one for a Super Admin; for
    anyone else, every one they are in (owner, 2026-12-22: an Employee in two companies
    switches too, so each company's leads and reports reach them)."""
    if is_super_admin(user):
        return user_divisions(user)
    return list(memberships(user))


def can_switch_division(user: str | None = None) -> bool:
    """A Super Admin (with divisions), or anyone in more than one division."""
    if is_super_admin(user):
        return divisions_on()
    return len(switchable_divisions(user)) > 1


def active_division(user: str | None = None) -> str | None:
    """The division the user is working in: the one they picked last (a Super Admin, or
    anyone among the divisions they are in), else (not a Super Admin) their first. None
    means every division (a Super Admin's default) or that there are no divisions."""
    user = user or frappe.session.user
    if user == "Guest" or not divisions_on():
        return None
    mine = user_divisions(user)
    picked = frappe.defaults.get_user_default(ACTIVE_DEFAULT, user)
    if is_super_admin(user):
        return picked if picked in mine else None
    if picked and picked in switchable_divisions(user):
        return picked
    return mine[0] if mine else None


def set_active_division(division: str | None, user: str | None = None):
    user = user or frappe.session.user
    super_admin = is_super_admin(user)
    if not super_admin and not can_switch_division(user):
        frappe.throw(
            _(
                "Only Super Admins and people in several companies switch; you work in your own. Ask a Super Admin to move you."
            ),
            frappe.PermissionError,
        )
    if not division and not super_admin:
        frappe.throw(
            _("Only Super Admins see all companies at once. Pick one of yours."),
            frappe.PermissionError,
        )
    if division and division not in switchable_divisions(user):
        frappe.throw(
            _("You can't switch to the {0} company.").format(division),
            frappe.PermissionError,
        )
    frappe.defaults.set_user_default(ACTIVE_DEFAULT, division or "", user)


# ---------- the division's company on the ERP site ----------


def division_company(division: str | None) -> str | None:
    """The ERP site's Company the division is, or None (no division: every company)."""
    return (division and frappe.db.get_value(DIVISION, division, "erp_company")) or None


def active_company(user: str | None = None) -> str | None:
    """The ERP Company of the user's active division; None on "All companies" or with no
    divisions."""
    return division_company(active_division(user))


def erp_time_zone(user: str | None = None) -> str:
    """The time zone the ERP site keeps its times in. Every company is on the one site, so
    it is one clock: the hub's own, as with the CRM connection before divisions."""
    return frappe.utils.get_system_timezone()


def leads_role(user: str | None = None) -> str | None:
    """The user's role in their active division when it is one of the two sales roles:
    they get the Leads page there and, like a Sales Employee, the sales screens only."""
    division = active_division(user)
    role = division and memberships(user).get(division)
    return role if role in ERP_SALES_ROLES else None


def is_division_sales_user(user: str | None = None) -> bool:
    """A Division Sales User of their active division (not a Super Admin): a salesperson who
    works their own and allocated leads and sees none of the team's figures."""
    user = user or frappe.session.user
    return leads_role(user) == DIVISION_SALES_USER and not is_super_admin(user)


def scoreboard_people(user: str | None = None) -> set[str] | None:
    """Whose numbers the user sees on the Scoreboard and the app's Compete boards: a
    Division Sales User only themselves; anyone else in a division, its members (the
    active one); None (the whole team) for a Super Admin on "All divisions" and for
    people in no division."""
    user = user or frappe.session.user
    role = leads_role(user)
    if role == DIVISION_SALES_USER and not is_super_admin(user):
        return {user}
    if not divisions_on():
        return None
    if not active_division(user):
        return None
    return set(
        frappe.get_all(
            MEMBER,
            filters={"parent": active_division(user), "parenttype": DIVISION},
            pluck="user",
        )
    )


def crm_client(user: str | None = None) -> CRMClient:
    """A client for the ERP site, where every company's leads, customers and quotations
    are. Calls act as the person, and the site's User Permissions on Company keep each
    company's records to its people."""
    return CRMClient.from_settings()


def division_client(division: str | None) -> CRMClient:
    """A client for `division`'s ERP site: the one CRM connection for every company."""
    return CRMClient.from_settings()


# ---------- checks used by the records' controllers ----------


def check_division_for(division: str | None, users: list[str]):
    """Everyone in `users` must be a member of `division` (or a Super Admin)."""
    if not division or not divisions_on():
        return
    outsiders = [
        u for u in dict.fromkeys(users) if u and not can_see_division(division, u)
    ]
    if outsiders:
        frappe.throw(
            _("{0} isn't a member of the {1} company. Add them to it first.").format(
                ", ".join(frappe.utils.get_fullname(u) for u in outsiders),
                frappe.db.get_value(DIVISION, division, "division_name") or division,
            )
        )


def check_assignment_division(project: str | None, user: str):
    """A task of a division's project goes only to that division's members."""
    if project:
        check_division_for(frappe.db.get_value("Project", project, "division"), [user])


# ---------- a record's company (owner, 2026-12-22) ----------

# the records that take the company of the person they are given to, when no project gives one
FOLLOW_ASSIGNEE = ("Task", "HD Ticket")


def person_company(person: str | None, maker: str | None = None) -> str | None:
    """The company a record given to `person` takes: the maker's active company when
    `person` is in it too, else `person`'s first; None when they are in no company."""
    mine = list(memberships(person)) if person else []
    if not mine:
        return None
    active = active_division(maker or frappe.session.user)
    return active if active in mine else mine[0]


def project_company(*projects: str | None) -> str | None:
    """The company of the first of `projects` that has one."""
    for project in projects:
        company = project and frappe.db.get_value("Project", project, "division")
        if company:
            return company
    return None


def project_company_name(project: str | None) -> str:
    """The company a project's emails and documents are from: the ERP Company of its
    company, else the hub's brand (docs/companies.md, "The company's name")."""
    return division_company(project_company(project)) or brand_name()


def record_company(projects=(), people=(), maker: str | None = None) -> str | None:
    """A record's company: its project's when that has one, else that of the first of
    `people` (the person it is given to, then its maker) who is in a company."""
    if not divisions_on():
        return None
    company = project_company(*projects)
    if company:
        return company
    for person in people:
        company = person_company(person, maker)
        if company:
            return company
    return None


def company_or_own(column: str, own: str, user: str | None = None) -> str | None:
    """SQL for a permission query: the record has no company or one of the user's, or it
    is their own (`own`, SQL); None when the user isn't narrowed."""
    company = division_condition(column, user)
    return f"({company} or {own})" if company else None


def follow_assignee(todo, method=None):
    """ToDo after insert: a task or ticket no project gives a company to takes the company
    of the person it is given to, unless they are in its company already."""
    if (
        todo.reference_type not in FOLLOW_ASSIGNEE
        or todo.status != "Open"
        or not todo.allocated_to
        or not divisions_on()
    ):
        return
    fields = ["division", "project"] if todo.reference_type == "Task" else ["division"]
    row = frappe.db.get_value(
        todo.reference_type, todo.reference_name, fields, as_dict=True
    )
    if not row or project_company(row.get("project")):
        return
    if row.division and can_see_division(row.division, todo.allocated_to):
        return
    company = person_company(todo.allocated_to)
    if company and company != row.division:
        frappe.db.set_value(
            todo.reference_type,
            todo.reference_name,
            "division",
            company,
            update_modified=False,
        )


def log_activity(subject: str, division: str | None = None):
    """An audit entry (Settings → Audit log) for something done to or with a division's
    data that leaves no Version behind: switching company, exporting a report."""
    frappe.get_doc(
        {
            "doctype": "Activity Log",
            "subject": subject[:140],
            "status": "Success",
            # always the doctype, so the audit log finds "All divisions" entries too
            "reference_doctype": DIVISION,
            "reference_name": division,
            "user": frappe.session.user,
            "full_name": frappe.utils.get_fullname(frappe.session.user),
        }
    ).insert(ignore_permissions=True)
    # a report export is a GET download, and Frappe commits a GET only when asked
    frappe.local.flags.commit = True


def division_info(user: str | None = None) -> dict:
    """What the app shell needs: the divisions the user may switch to (with their role in
    each), the active one, and whether they run any division or may see an overview."""
    user = user or frappe.session.user
    super_admin = is_super_admin(user)
    mine = memberships(user)
    switchable = set(switchable_divisions(user))
    active = active_division(user)
    overview = overview_divisions(user)
    return {
        "divisions": [
            {
                "name": d.name,
                "division_name": d.division_name,
                "country": d.country,
                "currency": d.currency,
                "erp_company": d.erp_company,
                "role": mine.get(d.name),
                "can_switch": d.name in switchable,
            }
            for d in active_divisions()
            if super_admin or d.name in mine
        ],
        "active_division": active,
        # the overview and reports open on the active division when the person may see
        # its figures; else on every division they may see
        "overview_division": active if active in overview else None,
        "is_super_admin": super_admin,
        "can_switch_division": can_switch_division(user),
        "can_manage_divisions": super_admin
        or any(role in MANAGE_ROLES for role in mine.values()),
        "can_view_division_overview": bool(overview),
    }
