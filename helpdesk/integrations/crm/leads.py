"""Sales leads, live from ERPNext on the CRM site (docs/leads.md).

The hub keeps no copy: every read and write goes to TBO Smart's hub leads API there
(`tbo_smart.api.hub_leads.<method>`) over the CRM connection in HD CRM Settings, the one ERP
site of every company (docs/companies.md), with `acting_user` set to the person signed in
here. The CRM site attributes writes to them and shows them only the leads they may see
(their companies' only, through its User Permissions on Company).
"""

from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate

from helpdesk.divisions import active_company, crm_client, leads_role
from helpdesk.integrations.crm.client import CRMError

API = "tbo_smart.api.hub_leads"
# TBO Smart's HR API (its docs/hub-leads-api.md §2.39)
HR_API = "tbo_smart.api.hub_hr"
# the TBO Smart APIs that take `erp_company` (with_company)
COMPANY_APIS = (API, "tbo_smart.api.hub_reports", HR_API)
# reads sent at once by call_many: the hub and the ERP site share a worker pool, so few
READS_AT_ONCE = 4
MANAGER_ROLES = {"System Manager", "Agent Manager"}
# what Frappe answers when a whitelisted method isn't there (an older TBO Smart)
NOT_DEPLOYED_HINTS = (
    "failed to get method",
    "is not whitelisted",
    "no module named",
    "has no attribute",
)
# what MariaDB answers when the site's code is newer than its database (no migrate yet)
NEEDS_MIGRATE_HINTS = ("unknown column", "(1146,")


class LeadsError(frappe.ValidationError):
    """A lead request that couldn't be done, with a message for the person."""


class LeadsUnavailableError(LeadsError):
    """The CRM site can't be used for leads right now (setup, reach or version)."""


class LeadsNotDeployedError(LeadsUnavailableError):
    """The CRM site's TBO Smart is older than the method asked for."""


class LeadsForbiddenError(LeadsError):
    """The ERP site refused a call that needs more than a sales account (a manager's or a
    head's): a page shows it as not for this person, with no retry."""


def leads_on() -> bool:
    return bool(
        frappe.db.get_single_value("HD CRM Settings", "enabled")
        and frappe.db.get_single_value("HD CRM Settings", "enable_leads")
    )


def invoiced_by_owner(client, start, end) -> dict[str, float] | None:
    """{salesperson: what was invoiced on their leads from `start` to `end`}, for the whole
    ERP site, asked as the hub's own API user (TBO Smart hub-leads-api.md §2.8.1). The site
    lists only so many invoices, so a period with more is read in halves. None while its
    TBO Smart is older than the figure."""
    start, end = getdate(start), getdate(end)
    money = (
        client.call(
            f"{API}.get_proposal_money",
            period="custom",
            from_date=str(start),
            to_date=str(end),
        )
        or {}
    )
    rows = money.get("invoices")
    if rows is None:
        return None
    if cint(money.get("invoices_total")) > len(rows) and start < end:
        middle = add_days(start, date_diff(end, start) // 2)
        parts = [
            invoiced_by_owner(client, start, middle),
            invoiced_by_owner(client, add_days(middle, 1), end),
        ]
    else:
        parts = [{row.get("lead_owner"): 0.0 for row in rows}]
        for row in rows:
            parts[0][row.get("lead_owner")] += flt(row.get("amount"))
    out = {}
    for part in parts:
        for owner, amount in (part or {}).items():
            if owner:
                out[owner] = flt(out.get(owner, 0.0) + amount, 2)
    return out


def leads_teams() -> list[str]:
    raw = frappe.db.get_single_value("HD CRM Settings", "leads_teams") or ""
    return [line.strip() for line in raw.splitlines() if line.strip()]


def can_use_leads(user: str | None = None) -> bool:
    """Leads are on, and `user` is a System Manager or Agent Manager, or an active agent
    who is a Sales Employee or in one of the Leads teams (any active agent when no team
    is picked), or a Division Admin or Division Sales User of their active company. With a
    company role, its ticks decide: any page that reads the CRM (`LEADS_PAGES`). The
    Digital team (content and DM roles) never sees them, Agent Managers included, unless
    they're also a System Manager or a Sales Employee."""
    from helpdesk.company_roles import LEADS_PAGES, active_permissions, ticked
    from helpdesk.content_team import CONTENT_CALENDAR_ROLES, SALES_EMPLOYEE_ROLE
    from helpdesk.utils import is_agent

    user = user or frappe.session.user
    if user == "Guest" or not leads_on():
        return False
    if user == "Administrator":
        return True
    roles = set(frappe.get_roles(user))
    if "System Manager" in roles:
        return True
    # the active company's role decides when it has one (docs/companies.md)
    if active_permissions(user) is not None:
        return ticked(*LEADS_PAGES, user=user)
    if roles & set(CONTENT_CALENDAR_ROLES) and SALES_EMPLOYEE_ROLE not in roles:
        return False
    if MANAGER_ROLES & roles or leads_role(user):
        return True
    if not is_agent(user) or not frappe.db.get_value("HD Agent", user, "is_active"):
        return False
    teams = leads_teams()
    # a salesperson's screens are the sales ones, whatever team they are in
    if not teams or SALES_EMPLOYEE_ROLE in roles:
        return True
    team, member = frappe.qb.DocType("HD Team"), frappe.qb.DocType("HD Team Member")
    return bool(
        frappe.qb.from_(member)
        .join(team)
        .on(team.name == member.parent)
        .select(member.name)
        .where(member.user == user)
        .where(team.name.isin(teams))
        .where(team.disabled == 0)
        .limit(1)
        .run()
    )


def can_use_lead_bank(user: str | None = None) -> bool:
    """The Lead Bank (docs/lead-bank.md) is open to every active agent while Leads is on in
    Settings → CRM, whatever their team or role: designers, developers and coordinators
    collect leads too. It is a separate path from `can_use_leads`: it opens only the Add a lead
    and My leads screens, never the CRM, and the ERP site answers it for any enabled user."""
    from helpdesk.utils import is_agent

    user = user or frappe.session.user
    if user == "Guest" or not leads_on():
        return False
    if user == "Administrator":
        return True
    if MANAGER_ROLES & set(frappe.get_roles(user)):
        return True
    return is_agent(user) and bool(frappe.db.get_value("HD Agent", user, "is_active"))


def require_lead_bank():
    if not can_use_lead_bank():
        frappe.throw(
            _(
                "The Lead Bank isn't turned on for you. Ask an admin to switch on Leads in Settings → CRM."
            ),
            frappe.PermissionError,
        )


def require_leads():
    if not can_use_leads():
        frappe.throw(
            _(
                "Leads aren't turned on for you. Ask an admin to add your team in Settings → CRM."
            ),
            frappe.PermissionError,
        )


def call(
    method: str,
    post: bool = False,
    api: str = API,
    acting_user: str | None = None,
    permission_message: str | None = None,
    **params,
):
    """`<api>.<method>` on the CRM site (TBO Smart's hub leads API by default, or its hub
    proposals API) as the signed-in person (or `acting_user`, for a call the hub makes on
    someone's behalf); any failure becomes a LeadsError the person can act on.
    `permission_message` is what a 403 means for a call that needs more than a sales
    account (e.g. managing departments), instead of "no sales account". Every company is on
    the one site, the CRM connection's (docs/companies.md); the person's active company goes
    along (`with_company`)."""
    try:
        client = crm_client()
    except CRMError:
        fail(LeadsUnavailableError(not_connected_message()))
    user = acting_user or frappe.session.user
    try:
        return client.call(
            f"{api}.{method}",
            post=post,
            acting_user=user,
            **with_company(api, user, params),
        )
    except CRMError as e:
        fail(friendly_error(e, client, acting_user, permission_message, api))


def call_if_deployed(method: str, **params):
    """`call`, or None when the CRM site's TBO Smart is older than `method`: for parts of
    a page that show once the ERP site has them, and stay hidden quietly until then."""
    try:
        return call(method, **params)
    except LeadsNotDeployedError:
        # frappe.throw queued the message for a toast; nothing is wrong for the person
        frappe.clear_last_message()
        return None


def call_many(method: str, reads: list[dict], api: str = API) -> list:
    """`<api>.<method>` once per params in `reads`, `READS_AT_ONCE` at a time: the answers in
    their order, None for one that failed. A read's `acting_user` is the signed-in person
    unless it names one. For reports that ask the same thing about many people or leads; to
    say why one failed, ask it again with `call`."""
    if not reads:
        return []
    try:
        client = crm_client()
    except CRMError:
        return [None] * len(reads)
    # everything that needs the request (user, company) is worked out here: a thread has none
    asked = []
    for read in reads:
        user = read.get("acting_user") or frappe.session.user
        params = {key: value for key, value in read.items() if key != "acting_user"}
        asked.append({"acting_user": user, **with_company(api, user, params)})

    def ask(params: dict):
        try:
            return client.call(f"{api}.{method}", **params)
        except Exception:
            # CRMError's own message needs the request's language, so it can fail here too
            return None

    with ThreadPoolExecutor(max_workers=READS_AT_ONCE) as pool:
        return list(pool.map(ask, asked))


def download(
    method: str, api: str = API, acting_user: str | None = None, **params
) -> tuple[bytes, str]:
    """A file from `<api>.<method>` on the CRM site as the signed-in person (or `acting_user`):
    (bytes, content type); failures as `call`'s."""
    try:
        client = crm_client()
    except CRMError:
        fail(LeadsUnavailableError(not_connected_message()))
    user = acting_user or frappe.session.user
    try:
        return client.download(
            f"{api}.{method}",
            acting_user=user,
            **with_company(api, user, params),
        )
    except CRMError as e:
        fail(friendly_error(e, client, acting_user, api=api))


def with_company(api: str, user: str, params: dict) -> dict:
    """`params` plus `erp_company`, the ERP Company of `user`'s active company, for TBO
    Smart's lead, report and HR APIs: they then answer for that company only (docs/companies.md).
    Nothing is added on "All companies". A caller that names `erp_company` itself keeps it
    (None: no company, whatever is active). An older TBO Smart drops the argument (Frappe
    passes a method only what it takes)."""
    if "erp_company" in params:
        company = params.pop("erp_company")
        return {**params, "erp_company": company} if company else params
    if api not in COMPANY_APIS:
        return params
    company = active_company(user)
    return {**params, "erp_company": company} if company else params


def not_connected_message() -> str:
    """Why no client could be made: the CRM connection lacks its key or secret (one this
    site can't decrypt reads as missing)."""
    return _("Leads aren't connected yet. Ask an admin to set up Settings → CRM.")


def fail(error: LeadsError):
    # through frappe.throw, so the message reaches the page; a bare raise shows people only
    # "Internal Server Error"
    frappe.throw(str(error), exc=type(error))


def no_sales_account(detail: str) -> bool:
    """The ERP site refused the person, not the lead (its `hub_user_problem`)."""
    detail = detail.casefold()
    return "has no sales role" in detail or "is not an enabled user" in detail


def friendly_error(
    error: CRMError,
    client,
    acting_user: str | None = None,
    permission_message: str | None = None,
    api: str = API,
) -> LeadsError:
    """A message the person can act on; it names the user the ERP site checked (`acting_user`
    for a call made on someone's behalf). `api` is the TBO Smart API that was asked."""
    user = acting_user or frappe.session.user
    site_url = client.base
    site = urlparse(site_url).netloc or site_url
    detail = error.detail or ""
    if error.status is None:
        return LeadsUnavailableError(
            _("Couldn't reach the ERP site ({0}). Try again in a minute.").format(site)
        )
    if error.status == 503 and "sessionstopped" in detail.casefold():
        # Frappe Cloud puts the site in maintenance mode while it updates or migrates it
        return LeadsUnavailableError(
            _(
                "The CRM ({0}) is being updated right now. It's usually back in a few minutes; try again then. Nothing you saved is lost."
            ).format(site)
        )
    if error.status == 401:
        return LeadsUnavailableError(
            _(
                "The ERP site refused the hub's API key. Ask an admin to check Settings → CRM."
            )
        )
    if error.status in (403, 404, 417) and not_deployed(detail):
        return LeadsNotDeployedError(
            _("Leads need the latest TBO Smart on the ERP site ({0}).").format(site)
        )
    if error.status == 403 and "an integration user, not a person" in detail.casefold():
        # the person signed in here holds the ERP site's integration role themselves
        if user == "Administrator":
            # Frappe gives Administrator every role, so the role can't be taken away
            return LeadsError(
                _(
                    "Administrator can't work on leads on {0}: the ERP site acts as the person signed in here, and Administrator holds every role there. Sign in with your own account."
                ).format(site)
            )
        return LeadsError(
            _(
                "Your user {0} on {1} has the Hub Integration role, which is only for the hub's API user. Ask an admin to remove it from your user there (keep Sales User or Sales Manager)."
            ).format(user, site)
        )
    if error.status == 403 and "integration user" in detail.casefold():
        return LeadsUnavailableError(
            _(
                "The hub's API user{0} on {1} isn't the site's integration user: it needs the role in TBO Smart Settings → Hub integration role there (blank: Hub Integration). Ask an admin to add the role that field names to that user."
            ).format(api_user(client), site)
        )
    if error.status == 403 and permission_message:
        return LeadsForbiddenError(error.user_message or permission_message)
    if error.status == 403 and error.user_message and not no_sales_account(detail):
        # a refusal of this lead (e.g. "No permission for Lead …"), not of the person
        return LeadsError(error.user_message)
    if error.status == 403 and api == HR_API:
        return LeadsError(
            _(
                "You don't have an HR account on the ERP site yet. Ask an admin to give {0} the HR User role on {1}."
            ).format(user, site)
        )
    if error.status == 403:
        return LeadsError(
            _(
                "You don't have a sales account on the ERP site yet. Ask an admin to give {0} the Sales User role on {1}."
            ).format(user, site)
        )
    if error.status == 404 and api == HR_API:
        return LeadsError(
            _("That record isn't on the ERP site any more, or you can't see it.")
        )
    if error.status == 404:
        return LeadsError(
            _("That lead isn't on the ERP site any more, or you can't see it.")
        )
    if error.status < 500 and error.user_message:
        # the ERP site's own reason, e.g. a missing field or a stage it doesn't allow;
        # never its exception text
        return LeadsError(error.user_message)
    if error.status >= 500 and needs_migrate(detail):
        return LeadsUnavailableError(
            _(
                "The ERP site ({0}) hasn't finished its last update: its database is missing a change. Ask an admin to run its migrate, then try again."
            ).format(site)
        )
    return LeadsUnavailableError(
        _(
            "The ERP site ran into a problem ({0}). Try again; if it keeps happening, tell an admin."
        ).format(error.status)
    )


def needs_migrate(detail: str) -> bool:
    text = detail.casefold()
    return any(hint in text for hint in NEEDS_MIGRATE_HINTS)


def not_deployed(detail: str) -> bool:
    text = detail.casefold()
    return any(hint.casefold() in text for hint in NOT_DEPLOYED_HINTS)


def api_user(client) -> str:
    """The user the hub's API key belongs to, as " (email)": which user an admin has to
    give the integration role to. Empty when the site can't say."""
    try:
        email = client.logged_user()
    except CRMError:
        return ""
    return f" ({email})" if email else ""
