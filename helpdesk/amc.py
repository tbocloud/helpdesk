"""AMC on projects: a project's AMC status, the reminders before its AMC contract expires,
the agreement texts and the settings they use. The contract itself is an HD Support
Contract of type AMC with the project set; its agreement is made by the contract
(HDSupportContract.make_agreement) from an HD AMC Agreement Template.
See docs/support-contracts.md (AMC on projects).
"""

import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import (
    add_days,
    cint,
    date_diff,
    escape_html,
    formatdate,
    get_fullname,
    get_url,
    getdate,
    nowdate,
    split_emails,
    validate_email_address,
)

from helpdesk.divisions import project_company_name
from helpdesk.support_contracts import ACTIVE
from helpdesk.work_reminders import notify_users

AMC = "AMC"
UNDER_AMC = "Under AMC"
AMC_EXPIRED = "AMC Expired"
AMC_STATUSES = (UNDER_AMC, AMC_EXPIRED)
CANCELLED = "Cancelled"

SETTINGS = "HD Work Settings"
AGREEMENT_TEMPLATE = "HD AMC Agreement Template"
STANDARD_AGREEMENT = "Standard AMC"
# the standard wording (TBO's AMC document), the default template's first text
STANDARD_AGREEMENT_TEXT = "templates/amc/default_agreement_text.html"

# filled from the contract with a regular expression, never run as Jinja: the text is
# written in Settings, like the sign-off mails (docs/project-signoff.md, Decisions)
PLACEHOLDER = re.compile(r"{{\s*([a-zA-Z_]+)\s*}}")
# what an agreement text may say; HDSupportContract.agreement_context fills them
AGREEMENT_PLACEHOLDERS = (
    "company_name",
    "customer_name",
    "project_name",
    "contract_name",
    "start_date",
    "end_date",
    "months",
    "contract_value",
    "tax_rate",
    "tax",
    "total",
    "date",
)
DEFAULT_SUBJECT = "AMC for {{ project_name }} ends {{ days_left }}"
DEFAULT_BODY = (
    "<p>Hello {{ project_head_name }},</p>"
    "<p>The annual maintenance contract <strong>{{ contract_name }}</strong> for "
    "{{ customer_name }} ({{ project_name }}) ends on <strong>{{ end_date }}</strong>, "
    "{{ days_left }}.</p>"
    "<p>Please talk to the customer about renewing it, so their support carries on "
    "without a break.</p>"
    '<p><a href="{{ contract_link }}">Open the project</a></p>'
    "<p>{{ company_name }}</p>"
)
DEFAULTS = {
    "amc_expiry_reminders": 1,
    "amc_reminder_days": "7, 1",
    "amc_reminder_account_manager": 1,
    "amc_reminder_cc": "",
    "amc_reminder_subject": DEFAULT_SUBJECT,
    "amc_reminder_body": DEFAULT_BODY,
}


# --- settings ---


def amc_settings() -> frappe._dict:
    """The AMC settings, with the standard ones where a field is empty."""
    stored = frappe.db.get_singles_dict(SETTINGS)
    return frappe._dict(
        {
            field: default if stored.get(field) in (None, "") else stored[field]
            for field, default in DEFAULTS.items()
        }
    )


def ensure_amc_defaults():
    """after_install and after_migrate: store the standard settings once, so Settings shows
    the reminder's words to edit, and the standard agreement text when there is no
    agreement template. What someone already saved is left alone."""
    stored = frappe.db.get_singles_dict(SETTINGS)
    for field, default in DEFAULTS.items():
        if field not in stored:
            frappe.db.set_single_value(SETTINGS, field, default)
    if not frappe.db.count(AGREEMENT_TEMPLATE):
        frappe.get_doc(
            {
                "doctype": AGREEMENT_TEMPLATE,
                "template_name": STANDARD_AGREEMENT,
                "is_default": 1,
                "body": standard_agreement_text(),
            }
        ).insert(ignore_permissions=True)


# --- agreement texts ---


def standard_agreement_text() -> str:
    with open(frappe.get_app_path("helpdesk", STANDARD_AGREEMENT_TEXT)) as f:
        return f.read()


def agreement_text(template: str | None) -> str:
    """The text of `template`, else of the default template, else the standard text."""
    body = (
        frappe.db.get_value(AGREEMENT_TEMPLATE, template, "body") if template else None
    )
    if not body:
        body = frappe.db.get_value(AGREEMENT_TEMPLATE, {"is_default": 1}, "body")
    return body or standard_agreement_text()


def unknown_placeholders(text: str | None) -> list[str]:
    return sorted(
        {n for n in PLACEHOLDER.findall(text or "") if n not in AGREEMENT_PLACEHOLDERS}
    )


def reminder_days(text: str | None) -> list[int]:
    """'7, 1' as [7, 1]: the days before the end date, most first, each once."""
    days = set()
    for part in re.split(r"[,;\s]+", text or ""):
        if not part:
            continue
        if not part.isdigit() or not 1 <= int(part) <= 365:
            frappe.throw(
                _("Days before expiry must be whole numbers from 1 to 365, e.g. 7, 1.")
            )
        days.add(int(part))
    return sorted(days, reverse=True)


def cc_addresses(text: str | None) -> list[str]:
    addresses = split_emails((text or "").replace(";", ","))
    for address in addresses:
        validate_email_address(address, throw=True)
    return addresses


# --- a project's AMC status ---


def project_amc_status(project: str) -> str | None:
    """Under AMC while one of the project's AMC contracts is Active and hasn't ended (or
    is still to start), AMC Expired once they have all ended. None when it has no AMC
    contract that isn't cancelled: the status is then the one set by hand."""
    contracts = frappe.get_all(
        "HD Support Contract",
        filters={
            "project": project,
            "contract_type": AMC,
            "status": ("!=", CANCELLED),
        },
        fields=["status", "end_date"],
    )
    if not contracts:
        return None
    today = getdate(nowdate())
    running = any(
        c.status == ACTIVE and getdate(c.end_date) >= today for c in contracts
    )
    return UNDER_AMC if running else AMC_EXPIRED


def refresh_project_amc_status(projects):
    """Bring each project's AMC status in step with its AMC contracts."""
    for project in {p for p in projects if p}:
        status = project_amc_status(project)
        if status and frappe.db.get_value("Project", project, "amc_status") != status:
            frappe.db.set_value("Project", project, "amc_status", status)


# --- expiry reminders (daily job) ---


def send_amc_expiry_reminders():
    """Scheduler (daily): remind about each Active AMC contract the set days before it
    ends: its project head (and the account manager, and the copied addresses, as set)."""
    settings = amc_settings()
    if not cint(settings.amc_expiry_reminders):
        return
    days = reminder_days(settings.amc_reminder_days)
    if not days:
        return
    today = getdate(nowdate())
    contracts = frappe.get_all(
        "HD Support Contract",
        filters={
            "contract_type": AMC,
            "status": ACTIVE,
            "end_date": ("between", [today, add_days(today, days[0])]),
        },
        fields=[
            "name",
            "contract_name",
            "customer",
            "project",
            "account_manager",
            "start_date",
            "end_date",
            "expiry_reminders_sent",
        ],
    )
    for contract in contracts:
        try:
            remind_contract(contract, today, days, settings)
        except Exception:  # noqa: BLE001 - one contract must not stop the others
            frappe.log_error(
                title=f"AMC expiry reminder failed for {contract.name}",
                message=frappe.get_traceback(),
            )


def due_reminders(days_left: int, days: list[int], sent: set[int]) -> list[int]:
    """The reminders whose day has come and that haven't gone out. Several at once (a
    contract entered late, or a missed run) make one mail, not one each."""
    return [d for d in days if days_left <= d and d not in sent]


def sent_reminders(text: str | None) -> set[int]:
    return {int(d) for d in (text or "").split(",") if d.strip().isdigit()}


def remind_contract(contract, today, days: list[int], settings):
    days_left = date_diff(contract.end_date, today)
    sent = sent_reminders(contract.expiry_reminders_sent)
    due = due_reminders(days_left, days, sent)
    if not due:
        return
    head = (
        frappe.db.get_value("Project", contract.project, "project_lead")
        if contract.project
        else None
    )
    users = [head]
    if cint(settings.amc_reminder_account_manager):
        users.append(contract.account_manager)
    users = [u for u in dict.fromkeys(users) if u]
    emails = user_emails(users)
    cc = [a for a in cc_addresses(settings.amc_reminder_cc) if a not in emails]
    if not emails and not cc:
        return
    values = reminder_values(contract, days_left, head)
    subject = " ".join(
        fill_placeholders(settings.amc_reminder_subject, values, html=False).split()
    )
    frappe.sendmail(
        recipients=emails or cc,
        cc=cc if emails else None,
        subject=subject,
        message=fill_placeholders(settings.amc_reminder_body, values, html=True),
        reference_doctype="HD Support Contract",
        reference_name=contract.name,
    )
    # the panel and their phones too; the email above is the one they get
    notify_users(
        users,
        "HD Support Contract",
        contract.name,
        subject,
        link=contract_path(contract),
        chat_or_email=False,
    )
    frappe.db.set_value(
        "HD Support Contract",
        contract.name,
        "expiry_reminders_sent",
        ",".join(str(d) for d in sorted(sent | set(due), reverse=True)),
        update_modified=False,
    )


def user_emails(users: list[str]) -> list[str]:
    """The enabled people's addresses; one without a valid address (Administrator) is left
    out, since one bad address makes Frappe drop the whole mail."""
    if not users:
        return []
    found = frappe.get_all(
        "User",
        filters={"name": ("in", users), "enabled": 1},
        fields=["name", "email"],
    )
    by_user = {u.name: u.email for u in found}
    return [
        by_user[u]
        for u in users
        if by_user.get(u) and validate_email_address(by_user[u])
    ]


def contract_path(contract) -> str:
    """Inside /helpdesk: the project, else the customer's support hours."""
    if contract.project:
        return f"/projects/{quote(contract.project)}"
    return f"/customers/{quote(contract.customer)}#support-hours"


def days_left_text(days_left: int) -> str:
    if days_left <= 0:
        return _("today")
    if days_left == 1:
        return _("tomorrow")
    return _("in {0} days").format(days_left)


def reminder_values(contract, days_left: int, head: str | None) -> dict:
    project_name = (
        frappe.db.get_value("Project", contract.project, "project_name")
        if contract.project
        else None
    )
    return {
        "project_name": project_name or contract.contract_name,
        "project_head_name": get_fullname(head) if head else _("team"),
        "customer_name": contract.customer,
        "contract_name": contract.contract_name,
        "start_date": formatdate(contract.start_date, "d MMM yyyy"),
        "end_date": formatdate(contract.end_date, "d MMM yyyy"),
        "days_left": days_left_text(days_left),
        "contract_link": get_url("/helpdesk" + contract_path(contract)),
        "company_name": project_company_name(contract.project),
    }


def fill_placeholders(text: str | None, values: dict, html: bool) -> str:
    """{{ name }} replaced by its value (escaped in HTML); an unknown name stays as written."""

    def fill(match):
        name = match.group(1)
        if name not in values:
            return match.group(0)
        value = str(values[name] or "")
        return escape_html(value) if html else value

    return PLACEHOLDER.sub(fill, text or "")
