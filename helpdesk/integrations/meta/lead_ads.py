"""Meta lead ads into TBO Smart (docs/meta-lead-ads.md).

Meta posts each new form fill on a connected Page to `helpdesk.api.meta.lead_webhook`: only
the lead's id and Page, signed with the app secret. The id is kept as an HD Meta Lead and a
job reads the answers with the Page's token and makes the lead on the ERP site, as the
person in HD Meta Settings > Create Leads As. A number or email another lead already has
gets a note on that lead instead (the ERP site keeps one lead per number)."""

import hashlib
import hmac
import json

import frappe
from frappe import _
from frappe.utils import add_to_date, get_url, now_datetime

from helpdesk.divisions import division_company
from helpdesk.helpdesk.doctype.hd_meta_lead.hd_meta_lead import (
    CREATED,
    DUPLICATE,
    FAILED,
    IGNORED,
    QUEUED,
)
from helpdesk.integrations.crm import leads
from helpdesk.integrations.meta import connect, signing
from helpdesk.integrations.meta.graph import GraphClient, MetaError
from helpdesk.integrations.meta.insights import meta_datetime

LEAD = "HD Meta Lead"
SIGNATURE_HEADER = "X-Hub-Signature-256"
WEBHOOK_PATH = "/api/method/helpdesk.api.meta.lead_webhook"
# Meta's webhooks are small; a body larger than this isn't one
MAX_BODY_BYTES = 1024 * 1024
# a Failed lead is tried again every hour this many times, then left for a person's Retry
MAX_ATTEMPTS = 5
LEAD_FIELDS = (
    "created_time,field_data,form_id,ad_id,ad_name,adset_name,campaign_name,platform"
)
# the questions Meta pre-fills, by the name it gives their answers
NAME_KEYS = ("full_name",)
FIRST_NAME_KEYS = ("first_name",)
LAST_NAME_KEYS = ("last_name",)
EMAIL_KEYS = ("email", "work_email")
PHONE_KEYS = ("phone_number", "work_phone_number", "mobile_number")
COMPANY_KEYS = ("company_name",)
# what the ERP site's refusal of a second lead for a number or email starts with
DUPLICATE_HINTS = ("possible duplicate of", "belongs to one lead")


def webhook_url() -> str:
    return get_url(WEBHOOK_PATH)


def verify_token() -> str:
    """What Meta's webhook check sends back as hub.verify_token: made from the site's
    encryption key, so it is never stored and the settings page can show it."""
    return signing.signature("lead-webhook", "verify")[:32]


def subscription_answer(query) -> str | None:
    """Meta's check of the address: its challenge back when the token is ours, else None.
    Only digits are sent back, so the answer can't carry markup."""
    challenge = str(query.get("hub.challenge") or "")
    if (
        query.get("hub.mode") == "subscribe"
        and hmac.compare_digest(
            str(query.get("hub.verify_token") or ""), verify_token()
        )
        and challenge.isdigit()
    ):
        return challenge
    return None


def signed_by_meta(raw: bytes, header: str | None) -> bool:
    """The body was signed with the Meta app's secret (X-Hub-Signature-256)."""
    secret = frappe.get_cached_doc(connect.SETTINGS).get_password(
        "app_secret", raise_exception=False
    )
    if not (secret and header):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.strip())


def leadgen_changes(payload: dict) -> list[dict]:
    """The `leadgen` changes in a Page webhook: each {leadgen_id, page_id, form_id, ...}."""
    if payload.get("object") != "page":
        return []
    return [
        change.get("value") or {}
        for entry in payload.get("entry") or []
        for change in entry.get("changes") or []
        if change.get("field") == "leadgen"
        and (change.get("value") or {}).get("leadgen_id")
    ]


def receive(raw: bytes) -> int:
    """Keep each new lead and queue its job; Meta resends a lead it got no 200 for, and
    a lead already kept is left alone. Returns how many were new."""
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        return 0
    if not isinstance(payload, dict) or not connect.leads_enabled():
        return 0
    new = 0
    for change in leadgen_changes(payload):
        leadgen_id = str(change["leadgen_id"])
        if frappe.db.exists(LEAD, leadgen_id):
            continue
        frappe.get_doc(
            {
                "doctype": LEAD,
                "leadgen_id": leadgen_id,
                "status": QUEUED,
                "page_id": str(change.get("page_id") or ""),
                "form_id": str(change.get("form_id") or ""),
                "ad_id": str(change.get("ad_id") or ""),
            }
        ).insert(ignore_permissions=True)
        queue(leadgen_id)
        new += 1
    return new


def queue(name: str):
    frappe.enqueue(
        "helpdesk.integrations.meta.lead_ads.process",
        name=name,
        queue="short",
        enqueue_after_commit=True,
    )


def process(name: str):
    """Read the lead from Meta and make it on the ERP site; whatever happens is kept on
    the HD Meta Lead (status, error), never raised, so the queue doesn't retry it."""
    doc = frappe.get_doc(LEAD, name)
    if doc.status in (CREATED, DUPLICATE):
        return
    doc.attempts = (doc.attempts or 0) + 1
    connection = page_connection(doc.page_id)
    if not connection:
        doc.update(
            {
                "status": IGNORED,
                "error": _(
                    "This Page isn't connected on any project with lead ads allowed, so the hub can't read the lead."
                ),
            }
        )
        doc.save(ignore_permissions=True)
        return
    doc.update(
        {
            "project": connection.project,
            "page_name": connection.facebook_page_name,
        }
    )
    try:
        answers = fill_from_meta(doc, read_lead(connection, doc.leadgen_id))
        make_erp_lead(doc, connection, first(answers, COMPANY_KEYS))
    except MetaError as e:
        failed(doc, e.user_message)
    except frappe.ValidationError as e:
        # the ERP site's refusal (LeadsError), or Meta switched off in the settings
        frappe.clear_last_message()
        failed(doc, str(e))
    doc.save(ignore_permissions=True)


def failed(doc, message: str):
    doc.update({"status": FAILED, "error": message})


def page_connection(page_id: str | None):
    """The connected project of this Page, when its client allowed lead ads."""
    name = page_id and frappe.db.get_value(
        connect.CONNECTION,
        {"facebook_page_id": page_id, "status": "Connected", "leads_allowed": 1},
    )
    return frappe.get_doc(connect.CONNECTION, name) if name else None


def read_lead(connection, leadgen_id: str) -> dict:
    _app_id, secret = connect.app()
    return GraphClient(connection.page_token(), secret).get(
        leadgen_id, fields=LEAD_FIELDS
    )


def fill_from_meta(doc, lead: dict) -> dict[str, str]:
    """The person, their answers and the ad, as Meta gives them; returns the answers."""
    answers = answers_of(lead)
    name = first(answers, NAME_KEYS) or " ".join(
        filter(None, (first(answers, FIRST_NAME_KEYS), first(answers, LAST_NAME_KEYS)))
    )
    doc.update(
        {
            "person_name": name,
            "email": first(answers, EMAIL_KEYS),
            "phone": first(answers, PHONE_KEYS),
            "answers": "\n".join(f"{q}: {a}" for q, a in answers.items()),
            "form_id": lead.get("form_id") or doc.form_id,
            "ad_id": lead.get("ad_id") or doc.ad_id,
            "ad_name": lead.get("ad_name"),
            "campaign_name": lead.get("campaign_name"),
            "submitted_on": lead.get("created_time")
            and meta_datetime(lead["created_time"]),
        }
    )
    return answers


def answers_of(lead: dict) -> dict[str, str]:
    """{question name: answer}; a question with several answers has them joined."""
    return {
        str(item.get("name")): ", ".join(str(v) for v in item.get("values") or [])
        for item in lead.get("field_data") or []
        if item.get("name")
    }


def first(answers: dict, keys: tuple) -> str:
    return next(
        (answers[k].strip() for k in keys if (answers.get(k) or "").strip()), ""
    )


def make_erp_lead(doc, connection, company: str = ""):
    """A new lead on the ERP site with the answers as its first note, or, when its number
    or email is already on a lead, the answers as a note on that lead."""
    settings = frappe.get_cached_doc(connect.SETTINGS)
    if not settings.lead_user:
        failed(doc, _("Set Create Leads As in Settings → Lead ads, then retry."))
        return
    site = erp_site(connection.project)
    data = {
        "lead_name": doc.person_name or doc.email or doc.phone or _("Meta lead"),
        "email_id": doc.email,
        "mobile_no": doc.phone,
        "company_name": company,
        "source": settings.lead_source,
        "tbo_department": connection.lead_department or settings.lead_department,
    }
    data = {k: v for k, v in data.items() if v}
    try:
        created = (
            leads.call(
                "create_lead",
                post=True,
                data=data,
                erp_company=project_company(connection.project),
                **site,
            )
            or {}
        )
    except leads.LeadsError as e:
        if not is_duplicate(str(e)):
            raise
        frappe.clear_last_message()
        note_on_duplicate(doc, site, str(e))
        return
    doc.update({"status": CREATED, "erp_lead": created.get("name"), "error": None})
    if created.get("name"):
        leads.call("add_note", post=True, name=created["name"], note=note(doc), **site)


def erp_site(project: str) -> dict:
    """Who `leads.call` acts as for a project's leads: the person in Create Leads As, on the
    ERP site (every company's)."""
    return {"acting_user": frappe.db.get_single_value(connect.SETTINGS, "lead_user")}


def project_company(project: str) -> str | None:
    """The ERP Company a project's leads go to: its hub company's. None (a project without
    one) leaves it to the ERP site: the Create Leads As person's default company there."""
    return division_company(frappe.db.get_value("Project", project, "division"))


def lead_departments(project: str) -> list[dict]:
    """The active lead departments on the project's ERP site: [{value, label}]."""
    site = erp_site(project)
    if not site["acting_user"]:
        frappe.throw(_("Set Create Leads As in Settings → Lead ads first."))
    return [
        {"value": d["name"], "label": d.get("department_name") or d["name"]}
        for d in leads.call("get_lead_departments", **site) or []
        if d.get("is_active", 1)
    ]


def set_lead_department(project: str, department: str | None):
    """The department this project's Page's leads go to; blank for the settings' one."""
    department = (department or "").strip()
    if department and department not in {d["value"] for d in lead_departments(project)}:
        frappe.throw(_("That isn't an active lead department on the ERP site."))
    frappe.db.set_value(
        connect.CONNECTION, project, "lead_department", department or None
    )


def is_duplicate(message: str) -> bool:
    return any(hint in message.casefold() for hint in DUPLICATE_HINTS)


def note_on_duplicate(doc, site: dict, refusal: str):
    """The answers go on the lead that has the number (or email). When the person the
    leads are made as can't see it, the ERP site's refusal (which names it) is kept."""
    matches = (
        leads.call(
            "find_duplicate_leads",
            email=doc.email or None,
            phone=doc.phone or None,
            **site,
        )
        or []
    )
    match = next(
        (m for m in matches if "phone" in (m.get("matched_on") or [])), None
    ) or next(iter(matches), None)
    if not match:
        doc.update({"status": DUPLICATE, "error": refusal})
        return
    leads.call("add_note", post=True, name=match["name"], note=note(doc), **site)
    doc.update({"status": DUPLICATE, "erp_lead": match["name"], "error": None})


def note(doc) -> str:
    """What the lead's note says: where the lead came from, then every answer."""
    where = [
        _("Meta lead ad on {0}").format(doc.page_name or doc.page_id),
        doc.campaign_name and _("campaign {0}").format(doc.campaign_name),
        doc.ad_name and _("ad {0}").format(doc.ad_name),
    ]
    return "\n".join(
        [", ".join(filter(None, where)) + "."] + (doc.answers or "").splitlines()
    )


def retry(name: str):
    """A person's Retry: run the job again now."""
    doc = frappe.get_doc(LEAD, name)
    if doc.status not in (FAILED, IGNORED):
        frappe.throw(_("Only a lead that failed or was ignored can be tried again."))
    doc.db_set({"status": QUEUED, "error": None})
    queue(name)


def retry_failed():
    """Hourly: try the Failed leads again (the ERP site or Meta may have been down), at
    most MAX_ATTEMPTS times each, and only within Meta's 90 days of keeping a lead."""
    if not connect.leads_enabled():
        return
    for name in frappe.get_all(
        LEAD,
        filters={
            "status": FAILED,
            "attempts": ["<", MAX_ATTEMPTS],
            "creation": [">", add_to_date(now_datetime(), days=-89)],
        },
        pluck="name",
    ):
        queue(name)
