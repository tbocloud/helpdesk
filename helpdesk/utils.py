import functools
import json
import re

import frappe
import phonenumbers
from bs4 import BeautifulSoup
from frappe import _
from frappe.desk.form import assign_to
from frappe.model.document import Document
from frappe.query_builder import Order
from frappe.realtime import get_website_room
from frappe.utils import floor
from frappe.utils.safe_exec import get_safe_globals
from frappe.utils.telemetry import capture as _capture
from phonenumbers import NumberParseException
from phonenumbers import PhoneNumberFormat as PNF
from pypika.functions import Replace

from helpdesk.consts import CHAT_PLACEHOLDER_DOMAIN

# a space (or &nbsp;) left between a Malayalam letter and its vowel sign, virama or
# anusvara; PDFs copy "പോയി" as "പ ോയി". Valid Malayalam never has one there.
MALAYALAM_SPLIT_SIGN = re.compile(
    r"([\u0D00-\u0D7F])(?:\s|&nbsp;)+([\u0D02\u0D03\u0D3E-\u0D4D\u0D57\u0D62\u0D63])"
)


# the plural ending on an English word, "campaign-ുകൾ", copied as "campaign-ു കൾ"; a
# "-ു" standing alone means nothing, so this space is never meant either
MALAYALAM_SPLIT_PLURAL = re.compile(
    r"-\u0D41(?:\s|&nbsp;)+(\u0D15(?:\u0D7E|\u0D33\u0D4D))"
)


def join_malayalam_signs(text: str) -> str:
    """Joins the Malayalam vowel signs that a copy from a PDF splits off their letters
    (desk: content/constants.ts joinMalayalamSigns)."""
    text = MALAYALAM_SPLIT_SIGN.sub(r"\1\2", text)
    return MALAYALAM_SPLIT_PLURAL.sub("-\u0D41\\1", text)


def add_assignment(args: dict, ignore_permissions: bool = False):
    """Assign a document, skipping the caller's permission check when asked.

    Frappe v15 split assign_to.add into a whitelisted add and an internal _add; benches
    on an older v15 only have add, which takes the same arguments.
    """
    add = getattr(assign_to, "_add", assign_to.add)
    return add(args, ignore_permissions=ignore_permissions)


def remove_assignment(doctype: str, name: str, user: str, ignore_permissions=False):
    """Take `user` off a document's assignment; _remove or, on an older v15, remove."""
    remove = getattr(assign_to, "_remove", assign_to.remove)
    return remove(doctype, name, user, ignore_permissions=ignore_permissions)


def assigned_names_query(doctype: str, user: str, finished: bool = True):
    """The names of the `doctype` records assigned to `user`, as a query to use as a
    subquery: their ToDos, matched exactly. A LIKE (or JSON_SEARCH) on `_assign` reads
    `_` and `%` in a user ID as wildcards, and Frappe v15 filters can't escape them.

    A withdrawn assignment (Cancelled) never counts. A finished one (Closed) counts
    unless `finished` is False, which matches what `_assign` lists: tickets pass it,
    since a resolved ticket's ToDos close and a reopened one may go to someone else."""
    todo = frappe.qb.DocType("ToDo")
    statuses = ["Cancelled"] if finished else ["Cancelled", "Closed"]
    return (
        frappe.qb.from_(todo)
        .select(todo.reference_name)
        .distinct()
        .where(
            (todo.reference_type == doctype)
            & (todo.allocated_to == user)
            & todo.status.notin(statuses)
        )
    )


def assigned_to_filter(doctype: str, user: str, finished: bool = True) -> tuple:
    """`assigned_names_query` as a `frappe.get_list` filter on `name`, which can't take
    a subquery: one ToDo query, then an IN list."""
    names = assigned_names_query(doctype, user, finished).run(pluck=True)
    return ("in", names or [""])


def inactive_people(users) -> set[str]:
    """The `users` who left, in lower case: their account is disabled or their agent is
    deactivated. Someone with no account here, or who was never an agent, isn't one."""
    users = sorted({u for u in users if u})
    if not users:
        return set()
    disabled = frappe.get_all(
        "User", filters={"name": ("in", users), "enabled": 0}, pluck="name"
    )
    deactivated = frappe.get_all(
        "HD Agent", filters={"user": ("in", users), "is_active": 0}, pluck="user"
    )
    return {u.lower() for u in [*disabled, *deactivated]}


def only_active(rows: list[dict], keep=(), key: str = "user") -> list[dict]:
    """`rows` (each with a person in `key`) as a picker or filter offers them: without the
    people who left (`inactive_people`), except anyone in `keep` (already picked). A report
    still counts the work of someone who left; the CEO report just doesn't name them."""
    gone = inactive_people(r.get(key) for r in rows)
    return [r for r in rows if (r.get(key) or "").lower() not in gone or r[key] in keep]


def check_permissions(doctype, parent, doc=None):
    user = frappe.session.user

    permissions = ("select", "read")
    has_select_permission, has_read_permission = [
        frappe.has_permission(doctype, perm, user=user, doc=doc, parent_doctype=parent)
        for perm in permissions
    ]

    if not has_select_permission and not has_read_permission:
        frappe.throw(
            _("Insufficient Permission for {0}").format(doctype), frappe.PermissionError
        )


def is_admin(user: str = None) -> bool:
    user = user or frappe.session.user
    return user == "Administrator"


def is_agent(user: str | None = None) -> bool:
    user = user or frappe.session.user
    return (
        is_admin(user)
        or "Agent Manager" in frappe.get_roles(user)
        or "Agent" in frappe.get_roles(user)
        or bool(frappe.db.exists("HD Agent", {"name": user}))
    )


def get_agent_name(user: str = None) -> str | None:
    user = user or frappe.session.user
    return user if frappe.db.exists("HD Agent", user) else None


def publish_event(
    event: str,
    room: str | None = None,
    data: dict | None = None,
    user: str | None = None,
):
    room = room or get_website_room()
    user = user or frappe.session.user
    frappe.publish_realtime(
        event, message=data, room=room, after_commit=True, user=user
    )


def get_doc_room(doctype: str, name: str) -> str:
    return f"open_doc:{doctype}/{name}"


def capture_event(event: str):
    return _capture(event, "helpdesk")


def get_customers(user: str = "", contact: str = "", get_roles=False):
    user = user or frappe.session.user
    if not contact:
        contact = frappe.db.get_value("Contact", {"user": user})

    HDCustomer = frappe.qb.DocType("HD Customer")
    HDCustomerMember = frappe.qb.DocType("HD Customer Member")

    query = (
        frappe.qb.from_(HDCustomerMember)
        .where(HDCustomerMember.contact_name == contact)
        .join(HDCustomer)
        .on(HDCustomer.name == HDCustomerMember.parent)
        .select(HDCustomer.name, HDCustomerMember.is_manager)
        .distinct()
    ).run(as_dict=True)
    customers = [d.get("name") for d in query]
    if get_roles:
        customers = [
            {"name": d.get("name"), "is_manager": d.get("is_manager")} for d in query
        ]

    return tuple(customers)


def extract_mentions(html):
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    mentions = []
    for d in soup.find_all("span", attrs={"data-type": "mention"}):
        mentions.append(
            frappe._dict(full_name=d.get("data-label"), email=d.get("data-id"))
        )
    return mentions


def alphanumeric_to_int(s: str) -> int | None:
    s = re.search(r"\d+", s)
    if not s:
        return
    return int(s.group(0))


def get_context(d: Document) -> dict:
    utils = get_safe_globals().get("frappe").get("utils")
    return {
        "doc": d.as_dict(),
        "frappe": frappe._dict(utils=utils),
    }


def agent_only(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not is_agent():
            frappe.throw(
                msg=_("You are not permitted to access this resource."),
                title=_("Not Allowed"),
                exc=frappe.PermissionError,
            )
        return fn(*args, **kwargs)

    return wrapper


def agent_manager_only(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        roles = set(frappe.get_roles())
        access_roles = {"Administrator", "System Manager", "Agent Manager"}
        if not roles.intersection(access_roles):
            frappe.throw(
                msg=_("You are not permitted to access this resource."),
                title=_("Not Allowed"),
                exc=frappe.PermissionError,
            )
        return fn(*args, **kwargs)

    return wrapper


def get_agents_team():
    Team = frappe.qb.DocType("HD Team")
    TeamMember = frappe.qb.DocType("HD Team Member")

    teams = (
        frappe.qb.from_(TeamMember)
        .join(Team)
        .on(Team.name == TeamMember.parent)
        .where(TeamMember.user == frappe.session.user)
        .where(Team.disabled == 0)
        .select(Team.team_name, Team.ignore_restrictions)
        .run(as_dict=True)
    )
    return teams


contact_default_columns = [
    {"label": "Name", "type": "Data", "key": "full_name", "width": "17rem"},
    {"label": "Email", "type": "Data", "key": "email_id", "width": "17rem"},
    {"label": "Mobile", "type": "Data", "key": "mobile_no", "width": "12rem"},
    {"label": "Created On", "type": "Datetime", "key": "creation", "width": "8rem"},
]

contact_default_rows = ["name", "email_id", "mobile_no", "image", "creation"]

call_log_default_columns = [
    {"label": "Name", "type": "Data", "key": "name", "width": "9rem"},
    {
        "label": "Caller",
        "type": "Link",
        "key": "caller",
        "options": "User",
        "width": "12rem",
    },
    {
        "label": "Receiver",
        "type": "Link",
        "key": "receiver",
        "options": "User",
        "width": "12rem",
    },
    {"label": "Type", "type": "Select", "key": "type", "width": "9rem"},
    {"label": "Medium", "type": "Select", "key": "telephony_medium", "width": "9rem"},
    {"label": "Status", "type": "Select", "key": "status", "width": "9rem"},
    {"label": "Duration", "type": "Duration", "key": "duration", "width": "6rem"},
    {"label": "From (number)", "type": "Data", "key": "from", "width": "9rem"},
    {"label": "To (number)", "type": "Data", "key": "to", "width": "9rem"},
    {"label": "Created On", "type": "Datetime", "key": "creation", "width": "8rem"},
]


def seconds_to_duration(seconds):
    if not seconds:
        return "0s"
    hours = floor(seconds // 3600)
    minutes = floor((seconds % 3600) // 60)
    seconds = floor((seconds % 3600) % 60)
    if hours and minutes and seconds:
        return f"{hours}h {minutes}m {seconds}s"
    elif hours and minutes:
        return f"{hours}h {minutes}m"
    elif hours and seconds:
        return f"{hours}h {seconds}s"
    elif minutes and seconds:
        return f"{minutes}m {seconds}s"
    elif hours:
        return f"{hours}h"
    elif minutes:
        return f"{minutes}m"
    elif seconds:
        return f"{seconds}s"
    else:
        return "0s"


def parse_phone_number(phone_number, default_country="IN"):
    try:
        number = phonenumbers.parse(phone_number, default_country)
        result = {
            "is_valid": phonenumbers.is_valid_number(number),
            "country_code": number.country_code,
            "national_number": str(number.national_number),
            "formats": {
                "international": phonenumbers.format_number(number, PNF.INTERNATIONAL),
                "national": phonenumbers.format_number(number, PNF.NATIONAL),
                "E164": phonenumbers.format_number(number, PNF.E164),
                "RFC3966": phonenumbers.format_number(number, PNF.RFC3966),
            },
            "type": phonenumbers.number_type(number),
            "country": phonenumbers.region_code_for_number(number),
            "is_possible": phonenumbers.is_possible_number(number),
        }
        return {"success": True, **result}
    except NumberParseException as e:
        return {"success": False, "error": str(e)}


def get_contact(phone_number):
    if not phone_number:
        return {"mobile_no": phone_number}
    cleaned_number = (
        phone_number.strip()
        .replace(" ", "")
        .replace("-", "")
        .replace("(", "")
        .replace(")", "")
        .replace("+", "")
    )
    Contact = frappe.qb.DocType("Contact")
    normalized_phone = Replace(
        Replace(
            Replace(Replace(Replace(Contact.phone, " ", ""), "-", ""), "(", ""), ")", ""
        ),
        "+",
        "",
    )
    query = (
        frappe.qb.from_(Contact)
        .select(Contact.name, Contact.full_name, Contact.image, Contact.phone)
        .where(normalized_phone.like(f"%{cleaned_number}%"))
        .orderby("modified", order=Order.desc)
    )
    contacts = query.run(as_dict=True)
    return contacts[0] if contacts else {"mobile_no": phone_number}


def get_contact_by_phone_number(phone_number):
    number = parse_phone_number(phone_number)
    if number.get("is_valid"):
        return get_contact(number.get("national_number"))
    else:
        return get_contact(phone_number)


def parse_call_log(call):
    call["show_recording"] = False
    call["_duration"] = seconds_to_duration(call.get("duration"))
    if call.get("type") == "Incoming":
        call["activity_type"] = "incoming_call"
        contact = get_contact_by_phone_number(call.get("from"))
        receiver = (
            frappe.db.get_values(
                "User", call.get("receiver"), ["full_name", "user_image"]
            )[0]
            if call.get("receiver")
            else [None, None]
        )
        call["_caller"] = {
            "label": contact.get("full_name", "Unknown"),
            "image": contact.get("image"),
        }
        call["_receiver"] = {
            "label": receiver[0] or "Unknown",
            "image": receiver[1] or "",
        }
    elif call.get("type") == "Outgoing":
        call["activity_type"] = "outgoing_call"
        contact = get_contact_by_phone_number(call.get("to"))
        caller = (
            frappe.db.get_values(
                "User", call.get("caller"), ["full_name", "user_image"]
            )[0]
            if call.get("caller")
            else [None, None]
        )
        call["_caller"] = {
            "label": caller[0] or "Unknown",
            "image": caller[1] or "",
        }
        call["_receiver"] = {
            "label": contact.get("full_name", "Unknown"),
            "image": contact.get("image"),
        }
    return call


def parse_call_logs(calls):
    return [parse_call_log(call) for call in calls] if calls else []


def is_json_valid(json_string):
    try:
        json.loads(json_string)
        return True
    except json.JSONDecodeError:
        return False


def is_frappe_version(version: str, above: bool = False, below: bool = False):
    from frappe.pulse.utils import get_frappe_version

    current_version = get_frappe_version()
    major_version = int(current_version.split(".")[0])
    target_version = int(version.split(".")[0])
    if above:
        return major_version >= target_version
    if below:
        return major_version < target_version
    return major_version == target_version


def aggregate(function: str, field: str, alias: str):
    """An aggregate for a `fields` list, e.g. aggregate("count", "name", "count").

    Frappe v16 accepts only {"COUNT": "name", "as": "count"} and rejects SQL functions
    written as strings; v15 accepts only "count(name) as count".
    """
    if is_frappe_version("16", above=True):
        return {function.upper(): field, "as": alias}
    return f"{function}({field}) as {alias}"


def format_time_difference(dt, context="ago"):
    if not dt:
        return ""
    now = frappe.utils.now_datetime()
    if isinstance(dt, str):
        dt = frappe.utils.get_datetime(dt)
    if context == "until":
        diff = dt - now
        past_label = "overdue"
    else:
        diff = now - dt
        past_label = "0m"
    total_seconds = diff.total_seconds()
    if total_seconds < 0:
        return past_label
    if total_seconds < 3600:
        return f"{int(total_seconds // 60)}m"
    elif total_seconds < 86400:
        return f"{int(total_seconds // 3600)}h"
    else:
        return f"{int(total_seconds // 86400)}d"


def get_country_from_timezone(time_zone: str):
    country = frappe.db.get_value(
        "Country", {"time_zones": ["like", f"%{time_zone}%"]}, "name"
    )
    return country or None


# === Support hub helpers ===


def normalize_site_url(raw: str | None) -> str | None:
    if not raw:
        return raw
    value = raw.strip().rstrip("/")
    if not value:
        return value
    if "://" in value:
        return value
    host = value.split("/")[0]
    scheme = "http" if "localhost" in host.lower() else "https"
    return f"{scheme}://{value}"


# === Chat contacts ===


def is_chat_placeholder_email(email: str | None) -> bool:
    """Whether `email` is the stand-in address of a chat contact who never gave one."""
    address = (email or "").strip().strip(">").lower()
    return address.endswith("@" + CHAT_PLACEHOLDER_DOMAIN)


def strip_chat_placeholders(addresses: str | None) -> str:
    """The comma-separated `addresses` without chat stand-ins, which would only bounce."""
    kept = [
        address.strip()
        for address in (addresses or "").split(",")
        if address.strip() and not is_chat_placeholder_email(address)
    ]
    return ", ".join(kept)


CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value):
    """A CSV cell that a spreadsheet won't run as a formula: text starting with
    =, +, -, @, a tab or a carriage return gets a leading quote. Numbers stay as they are."""
    if isinstance(value, str) and value.startswith(CSV_FORMULA_PREFIXES):
        return f"'{value}"
    return value


# === Report downloads ===


def brand_name() -> str:
    """The hub's own name (Settings → General): what stands for the company where a record
    has none."""
    from helpdesk.api.config import get_config

    return get_config().brand_name or "TBO"


def report_brand(company: str | None = None) -> dict:
    """Who a printed report or document is from: `company`'s name, else the brand's; the
    brand's logo inline, and the site's default Letter Head (header and footer html) when
    one is set."""
    from helpdesk.api.config import get_config

    config = get_config()
    head = frappe.db.get_value(
        "Letter Head",
        {"is_default": 1, "disabled": 0},
        ["content", "footer"],
        as_dict=True,
    )
    return {
        "name": company or brand_name(),
        "logo": file_data_uri(config.brand_logo),
        "letter_head": inline_images(head.content) if head else None,
        "letter_head_footer": inline_images(head.footer) if head else None,
    }


def document_file(html: str, title: str) -> tuple[str, bytes]:
    """(file name, content) of a printed document: a PDF, or a print-ready HTML page where
    wkhtmltopdf isn't installed."""
    import shutil

    safe_title = re.sub(r'[\\/:*?"<>|]+', "-", title).strip()
    if shutil.which("wkhtmltopdf"):
        from frappe.utils.pdf import get_pdf

        return f"{safe_title}.pdf", get_pdf(html, {"page-size": "A4"})
    return f"{safe_title}.html", html.encode()


def inline_images(html: str | None) -> str | None:
    """`html` with its site images (/files/…) inline, so wkhtmltopdf draws them in the page
    and in the footer without fetching them over the network."""
    if not html:
        return html
    return re.sub(
        r'src="(/(?:private/)?files/[^"]+)"',
        lambda m: f'src="{file_data_uri(m.group(1)) or m.group(1)}"',
        html,
    )


def file_data_uri(file_url: str | None) -> str | None:
    """An image file inline, so the PDF renderer never has to fetch it over the network."""
    import base64

    if not file_url:
        return None
    name = frappe.db.get_value("File", {"file_url": file_url}, "name")
    if not name:
        return None
    try:
        content = frappe.get_doc("File", name).get_content()
    except Exception:
        return None
    if isinstance(content, str):
        content = content.encode()
    ext = file_url.rsplit(".", 1)[-1].lower()
    mime = {"svg": "image/svg+xml", "jpg": "image/jpeg", "jpeg": "image/jpeg"}.get(
        ext, f"image/{ext}"
    )
    return f"data:{mime};base64,{base64.b64encode(content).decode()}"


def send_report_pdf(
    template: str,
    context: dict,
    filename: str,
    orientation: str = "Landscape",
    inline: bool = False,
    pdf_options: dict | None = None,
):
    """Answers the request with `template` as an A4 PDF named `filename`, landscape
    unless `orientation` says otherwise; `inline` shows it in the browser instead of
    downloading it. `pdf_options` go to wkhtmltopdf (e.g. margins for a footer).

    Frappe renders PDFs with wkhtmltopdf. Where it is not installed, the same page is
    returned ready to print (the template's `auto_print` opens the print dialog), and the
    browser saves it as a PDF. Adds `generated_on`, `generated_by`, `auto_print` and,
    unless the caller gave one, `brand` (report_brand: the company letterhead) to the
    context."""
    import shutil

    from frappe.utils import format_datetime, now_datetime

    can_render_pdf = bool(shutil.which("wkhtmltopdf"))
    html = frappe.render_template(  # the app's own fixed templates, not user input - nosemgrep
        template,
        {
            "brand": context.get("brand") or report_brand(),
            **context,
            "generated_on": format_datetime(now_datetime()),
            "generated_by": frappe.utils.get_fullname(frappe.session.user),
            "auto_print": not can_render_pdf,
        },
    )
    if can_render_pdf:
        from frappe.utils.pdf import get_pdf

        frappe.response.filename = f"{filename}.pdf"
        frappe.response.filecontent = get_pdf(
            html,
            {"orientation": orientation, "page-size": "A4", **(pdf_options or {})},
        )
        if inline:
            frappe.response.type = "download"
            frappe.response.content_type = "application/pdf"
            frappe.response.display_content_as = "inline"
        else:
            frappe.response.type = "pdf"
        return
    frappe.response.filename = f"{filename}.html"
    frappe.response.filecontent = html
    frappe.response.type = "download"
    frappe.response.display_content_as = "inline"
