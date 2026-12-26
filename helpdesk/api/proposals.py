"""Proposals, the client documents after them, and the segment rate card on the Leads
page (docs/proposals.md). Thin proxies
to TBO Smart's hub proposals API (and the rate card in its hub leads API) on the CRM site,
as the signed-in person, the same way as helpdesk.api.leads. The CRM site decides who may
see, change and send what; the API key never leaves the hub."""

import base64
import re

import frappe
from frappe import _
from frappe.utils import cint, cstr, escape_html
from frappe.utils.html_utils import sanitize_html

from helpdesk.api.leads import MAX_PHOTO_BASE64, clear_cached_reads
from helpdesk.divisions import active_division
from helpdesk.integrations.crm.leads import call, call_if_deployed, require_leads

PROPOSALS = "tbo_smart.api.hub_proposals"


# the ERP site checks it too; refusing here spares sending a big file there
MAX_IMAGE_BYTES = 5 * 1024 * 1024
# a website as people type it: vasthubuilders.com, https://www.client.co.in/about
WEBSITE = re.compile(
    r"^(https?://)?([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}(/\S*)?$", re.I
)


def proposals(method: str, post: bool = False, **params):
    return call(method, post=post, api=PROPOSALS, **params)


def proposal(method: str, post: bool = False, **params) -> dict:
    """A call that answers with a proposal."""
    return clean_letter_head(proposals(method, post=post, **params) or {})


def clean_letter_head(data: dict) -> dict:
    """The letter head's HTML sanitised here too (the ERP site already did), since the
    preview renders it."""
    head = data.get("letter_head_preview") if isinstance(data, dict) else None
    for part in ("header", "footer"):
        if head and isinstance(head.get(part), dict) and head[part].get("html"):
            head[part]["html"] = sanitize_html(head[part]["html"], always_sanitize=True)
    return data


def as_json_value(value, kind=dict):
    value = frappe.parse_json(value) if isinstance(value, str) else value
    if not isinstance(value, kind):
        frappe.throw(_("Send the values as a set of fields."))
    return value


@frappe.whitelist()
def get_proposal_options() -> dict:
    """Whether proposals (and the AI draft) are on, the templates, packages, block types
    and themes."""
    require_leads()
    return proposals("get_proposal_options") or {"enabled": False}


@frappe.whitelist(methods=["POST"])
def create_proposal(
    lead: str,
    template: str | None = None,
    ai_draft: int | str = 0,
    scoping: dict | str | None = None,
    requirements: str | None = None,
    client_profile: dict | str | None = None,
    chat: list | str | None = None,
    taxes_and_charges: str | None = None,
) -> dict:
    """`taxes_and_charges`: the price's tax template, "" for no tax, none for the ERP
    site's default."""
    require_leads()
    result = (
        proposals(
            "create_proposal",
            post=True,
            lead=lead,
            template=template or None,
            ai_draft=1 if cint(ai_draft) else 0,
            scoping=as_json_value(scoping) if scoping else None,
            requirements=(requirements or "").strip() or None,
            client_profile=as_json_value(client_profile) if client_profile else None,
            chat=as_json_value(chat, list) if chat else None,
            taxes_and_charges=taxes_and_charges,
        )
        or {}
    )
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    clear_cached_reads()
    return result


# the documents made from an accepted one (TBO Smart's docs/client-documents.md)
DOCUMENT_TYPES = ("Quotation", "Work Order", "BRD", "SRS", "Implementation Plan")


@frappe.whitelist(methods=["POST"])
def create_document(
    source: str | None = None,
    document_type: str | None = None,
    lead: str | None = None,
) -> dict:
    """A step's client document, made on the ERP site from the accepted `source`
    before it (a project agreement from a proposal, or from a quotation while the
    proposal isn't the quotation; a BRD from a signed agreement …), or from the `lead`
    when no document before it is accepted (after skipped steps, or out of order)."""
    require_leads()
    if document_type not in DOCUMENT_TYPES:
        frappe.throw(
            _(
                "Pick a quotation, a project agreement, a BRD, an SRS or an implementation plan."
            )
        )
    source, lead = cstr(source).strip(), cstr(lead).strip()
    if not (source or lead):
        frappe.throw(_("Say which lead the document is for."))
    where = {"source": source} if source else {"lead": lead}
    result = (
        proposals("create_document", post=True, document_type=document_type, **where)
        or {}
    )
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    return result


# --- a flexible chain: skip a step, bring one back ------------------------------

STEP_STATUSES = ("Skipped", "Not used")
MAX_SKIP_REASON = 500
# marked sent outside the system with their file: the proposal, and the quotation a
# department shows as its proposal
SENT_OUTSIDE_TYPES = ("Proposal", "Quotation")


@frappe.whitelist(methods=["POST"])
def skip_steps(
    lead: str, document_types: list | str, reason: str, status: str = "Skipped"
) -> dict:
    """Mark the lead's steps Skipped (this client doesn't need them) or Not used (the
    chain started after them), with a short reason. The ERP site checks who may (the
    lead's owner, a head of its department or a manager) and what may be skipped.
    Returns the chain."""
    require_leads()
    try:
        picked = as_json_value(document_types, list)
    except ValueError:
        frappe.throw(_("Send the steps as a list."))
    steps = [cstr(step).strip() for step in picked]
    steps = [step for step in steps if step]
    reason = cstr(reason).strip()
    if not steps:
        frappe.throw(_("Pick a step to skip."))
    if not reason:
        frappe.throw(_("Say why in a few words."))
    if len(reason) > MAX_SKIP_REASON:
        frappe.throw(_("Keep the reason under {0} characters.").format(MAX_SKIP_REASON))
    if status not in STEP_STATUSES:
        frappe.throw(_("A step is skipped or not used."))
    chain = proposals(
        "skip_steps",
        post=True,
        lead=lead,
        document_types=frappe.as_json(steps, indent=None),
        reason=reason,
        status=status,
    )
    clear_cached_reads()
    return chain


@frappe.whitelist(methods=["POST"])
def mark_sent_outside(
    lead: str,
    filename: str,
    content: str,
    note: str | None = None,
    document_type: str = "Proposal",
) -> dict:
    """The proposal went to the client outside the system (made in Word, sent by email):
    the file that went (`content` base64) is required. The ERP site attaches it to the
    lead, shows the Proposal step Sent outside, moves the lead to Proposal Sent and decides
    who may (as for a skip). `document_type` "Quotation": a department's proposal that is
    a quotation (TBO Smart client-documents v1.10). Returns the chain."""
    require_leads()
    if document_type not in SENT_OUTSIDE_TYPES:
        frappe.throw(_("Only a proposal or a quotation can be marked as sent outside."))
    note = cstr(note).strip()
    if not content:
        frappe.throw(_("Attach the proposal that was sent."))
    # the ERP site checks it too; refusing here spares sending a big file there
    if len(content) > MAX_PHOTO_BASE64:
        frappe.throw(_("Choose a file of at most 10 MB."))
    if len(note) > MAX_SKIP_REASON:
        frappe.throw(_("Keep the note under {0} characters.").format(MAX_SKIP_REASON))
    chain = proposals(
        "mark_sent_outside",
        post=True,
        lead=lead,
        filename=cstr(filename).strip()[:140],
        content=content,
        note=note or None,
        # only when not the proposal: an older TBO Smart knows no document_type
        **({} if document_type == "Proposal" else {"document_type": document_type}),
    )
    clear_cached_reads()
    return chain


@frappe.whitelist(methods=["POST"])
def mark_accepted(lead: str, note: str) -> dict:
    """The client accepted the proposal outside its page (by email, on a call, a signed
    copy): how, in a few words, is required. The ERP site marks the proposal Accepted (sent
    from here) or the step Accepted outside (sent outside), moves the lead on as an
    acceptance does, and decides who may (as for a skip). Returns the chain."""
    require_leads()
    note = cstr(note).strip()
    if not note:
        frappe.throw(_("Say how the client accepted, in a few words."))
    if len(note) > MAX_SKIP_REASON:
        frappe.throw(_("Keep the note under {0} characters.").format(MAX_SKIP_REASON))
    chain = proposals("mark_accepted", post=True, lead=lead, note=note)
    clear_cached_reads()
    return chain


@frappe.whitelist(methods=["POST"])
def bring_back_step(lead: str, document_type: str) -> dict:
    """A skipped, not-used or sent-outside step wanted again (an accepted one isn't).
    Returns the chain."""
    require_leads()
    chain = proposals(
        "bring_back_step", post=True, lead=lead, document_type=document_type
    )
    clear_cached_reads()
    return chain


# --- a BRD's questionnaire for the client --------------------------------------


@frappe.whitelist(methods=["POST"])
def save_questions(name: str, questions: list | str) -> dict:
    """A draft BRD's questions for the client; the answered ones stay on the ERP site."""
    require_leads()
    return proposal(
        "save_questions", post=True, name=name, questions=as_json_value(questions, list)
    )


@frappe.whitelist(methods=["POST"])
def share_questionnaire(name: str) -> dict:
    """The client's questionnaire link (only the questions, never the draft)."""
    require_leads()
    result = proposals("share_questionnaire", post=True, name=name) or {}
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    return result


@frappe.whitelist(methods=["POST"])
def send_questionnaire(
    name: str, recipients: str | None = None, message: str | None = None
) -> dict:
    """Email the client the questionnaire link from the ERP site."""
    require_leads()
    result = (
        proposals(
            "send_questionnaire",
            post=True,
            name=name,
            recipients=(recipients or "").strip() or None,
            message=(message or "").strip() or None,
        )
        or {}
    )
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    return result


@frappe.whitelist(methods=["POST"])
def apply_answers(name: str) -> dict:
    """The client's new answers into the BRD (only the sections they touch)."""
    require_leads()
    result = proposals("apply_answers", post=True, name=name) or {}
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    return result


# --- the project made from an approved implementation plan -------------------------

# the project type a solution maps to (Project.project_type)
PROJECT_TYPES = (
    ("mobile", "Mobile App"),
    ("erpnext", "ERP Implementation"),
    ("website", "Website"),
)


@frappe.whitelist(methods=["POST"])
def create_project_from_plan(plan: str) -> dict:
    """The hub project from an approved plan on the ERP site, once: the project with the
    plan's dates and the client, a task for each phase's deliverable and a milestone at
    each phase's end (the phase on every task). The plan is told its project, and the
    lead's chain moves on. A second call finds the project already made."""
    require_leads()
    data = proposals("get_project_plan", name=plan) or {}
    project, created = ensure_project(
        data.get("hub_project")
        or frappe.db.get_value(
            "Project",
            {"custom_crm_plan": data.get("plan") or plan, **this_division()},
            "name",
        ),
        {"custom_crm_lead": data.get("lead"), "custom_crm_plan": data.get("plan")},
        project_name=data["project_name"],
        expected_start_date=data.get("start"),
        expected_end_date=data.get("end"),
        customer=frappe.db.exists("HD Customer", data.get("client") or "") or None,
        project_type=project_type_for(data.get("solution_type")),
    )
    if created:
        add_plan_tasks(project, data.get("phases") or [])
    chain = proposals(
        "link_project",
        post=True,
        lead=data.get("lead"),
        plan=data.get("plan") or plan,
        project=project,
        url=project_url(project),
    )
    return {"project": project, "chain": chain}


# What the ERP site answers for an accepted strategy proposal (TBO Smart, docs/leads.md):
# proposal, lead, customer, tbo_lead_type, tbo_department, start, end, project_name,
# deliverables, hub_project. This is the only place that reads it.
ACCEPTED_PROPOSAL = "get_accepted_proposal"
# the hub department a strategy proposal's project belongs to, by its name
DIGITAL_DEPARTMENT = "Digital"


def accepted_proposal(proposal: str) -> dict:
    """The accepted strategy proposal's data from the ERP site, or a message when that
    site doesn't have it yet."""
    data = call_if_deployed(ACCEPTED_PROPOSAL, api=PROPOSALS, name=proposal)
    if not data:
        frappe.throw(
            _(
                "The ERP site can't give this proposal's details yet. It needs the latest TBO Smart."
            )
        )
    return data


@frappe.whitelist(methods=["POST"])
def create_project_from_proposal(proposal: str) -> dict:
    """The hub project from an accepted strategy proposal (Content / Digital Marketing
    leads), once: in the Digital department when it exists, with the proposal's dates and
    the client. The proposal is told its project, and the lead's chain moves on. A second
    call finds the project already made."""
    from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
        CONTENT_PROJECT_TYPE,
    )

    require_leads()
    data = accepted_proposal(proposal)
    code = data.get("proposal") or proposal
    project, _created = ensure_project(
        data.get("hub_project")
        or frappe.db.get_value(
            "Project", {"custom_crm_proposal": code, **this_division()}, "name"
        ),
        {
            "custom_crm_lead": data.get("lead"),
            "custom_crm_proposal": code,
            "notes": escape_html(cstr(data.get("deliverables"))) or None,
        },
        project_name=data.get("project_name")
        or f"{data.get('customer') or code} - Digital Marketing",
        expected_start_date=data.get("start"),
        expected_end_date=data.get("end"),
        customer=frappe.db.exists("HD Customer", data.get("customer") or "") or None,
        project_type=CONTENT_PROJECT_TYPE,
        department=frappe.db.get_value(
            "HD Department", {"name": DIGITAL_DEPARTMENT, "is_active": 1}, "name"
        ),
    )
    chain = proposals(
        "link_project",
        post=True,
        lead=data.get("lead"),
        project=project,
        proposal=code,
        url=project_url(project),
    )
    return {"project": project, "chain": chain}


@frappe.whitelist(methods=["POST"])
def create_project_from_lead(lead: str) -> dict:
    """The hub project straight from the lead, once: when no plan (or strategy proposal)
    makes it (the steps before it skipped, or a repeat client starting at the project).
    Named "<client> - <lead type>", with the client when an HD Customer has its name. The
    ERP site keeps it on the lead's Project step, after checking the person may make it
    now, and the chain moves on. A second call finds the project already made."""
    from helpdesk.api.leads import get_lead

    require_leads()
    data = get_lead(lead) or {}
    info = data.get("lead") or {}
    client = info.get("company_name") or info.get("lead_name") or lead
    existing = frappe.db.get_value(
        "Project",
        {
            "custom_crm_lead": lead,
            "custom_crm_plan": ("is", "not set"),
            "custom_crm_proposal": ("is", "not set"),
            **this_division(),
        },
        "name",
    )
    project, created = ensure_project(
        existing,
        {"custom_crm_lead": lead},
        project_name=f"{client} - {info.get('tbo_lead_type') or _('Project')}",
        customer=frappe.db.exists("HD Customer", client) or None,
    )
    try:
        chain = proposals(
            "link_project",
            post=True,
            lead=lead,
            project=project,
            url=project_url(project),
        )
    except Exception:
        if created:
            # the ERP site refused it (not the person's to make, or not now): no stray project
            frappe.delete_doc("Project", project, ignore_permissions=True, force=True)
        raise
    return {"project": project, "chain": chain}


def this_division() -> dict:
    """The filter for projects of the company being worked in: another company's project
    with the same CRM link is not this one's. A new project takes the same company."""
    return {"division": active_division() or ("is", "not set")}


def project_url(project: str) -> str:
    return frappe.utils.get_url(f"/helpdesk/projects/{project}")


def ensure_project(
    existing: str | None, values: dict, **create_args
) -> tuple[str, bool]:
    """The project made from an ERP document: `existing` if it is still there, else a new
    one from `create_args` (its name made unique) with `values` (the CRM link, kept only
    by this code) written on it. Returns (project, whether it was just made)."""
    from helpdesk.tasky.api import create_project

    if existing and frappe.db.exists("Project", existing):
        if not frappe.db.get_value("Project", existing, "custom_crm_acting_user"):
            # a project made before this was kept: the person who links it now read it
            frappe.db.set_value(
                "Project", existing, "custom_crm_acting_user", frappe.session.user
            )
        return existing, False
    create_args["project_name"] = unique_project_name(create_args["project_name"])
    project = create_project(**create_args)["name"]
    frappe.db.set_value(
        "Project",
        project,
        {
            **values,
            # the ERP site let this person read it: the hub asks it as them later
            "custom_crm_acting_user": frappe.session.user,
        },
    )
    return project, True


def unique_project_name(name: str) -> str:
    """The plan's project name, numbered when another project has it."""
    candidate, number = name[:140], 2
    while frappe.db.exists("Project", {"project_name": candidate}):
        candidate = f"{name[:130]} ({number})"
        number += 1
    return candidate


def project_type_for(solution: str | None) -> str | None:
    text = (solution or "").casefold()
    return next((kind for word, kind in PROJECT_TYPES if word in text), None)


def add_plan_tasks(project: str, phases: list) -> int:
    """The plan's tasks on the project, each in its phase with the phase's dates; each
    phase's milestone a milestone task. Returns how many."""
    made = 0
    for phase in phases:
        for task in phase.get("tasks") or []:
            frappe.get_doc(
                {
                    "doctype": "Task",
                    "subject": str(task.get("subject") or "")[:140],
                    "project": project,
                    "custom_phase": phase.get("phase") or "",
                    "is_milestone": 1 if task.get("milestone") else 0,
                    "priority": "Medium",
                    "status": "Open",
                    "exp_start_date": task.get("start") or None,
                    "exp_end_date": task.get("end") or None,
                }
            ).insert()
            made += 1
    return made


@frappe.whitelist()
def get_document_chain(lead: str) -> dict:
    """The lead's documents in order (Proposal → Quotation → Project Agreement), each
    with its status, and the one next action."""
    require_leads()
    return proposals("get_document_chain", lead=lead) or {"steps": [], "next": None}


@frappe.whitelist()
def get_proposal(name: str) -> dict:
    require_leads()
    return proposal("get_proposal", name=name)


@frappe.whitelist(methods=["POST"])
def save_proposal(name: str, data: dict | str) -> dict:
    require_leads()
    return proposal("save_proposal", post=True, name=name, data=as_json_value(data))


@frappe.whitelist(methods=["POST"])
def delete_proposal(name: str) -> dict:
    """A draft deleted for good on the ERP site, with its draft quotation; one that went out is
    refused there."""
    require_leads()
    return proposals("delete_proposal", post=True, name=name) or {}


@frappe.whitelist()
def get_client_profile(lead: str) -> dict:
    """What the lead says about the client, and the website summary read earlier."""
    require_leads()
    return proposals("get_client_profile", lead=lead) or {}


@frappe.whitelist(methods=["POST"])
def read_client_website(
    lead: str, url: str | None = None, refresh: int | str = 0
) -> dict:
    """The client's website read and summarised on the ERP site (guarded there), kept on
    the lead."""
    require_leads()
    url = (url or "").strip()
    if url and not WEBSITE.match(url):
        frappe.throw(
            _(
                "That doesn't look like a website. Type it like vasthubuilders.com, or go on without one."
            )
        )
    return (
        proposals(
            "read_client_website",
            post=True,
            lead=lead,
            url=url or None,
            refresh=1 if cint(refresh) else 0,
        )
        or {}
    )


@frappe.whitelist()
def get_requirements_from_lead(lead: str) -> dict:
    """The lead's notes and minutes as one text, to start the requirements box (no AI)."""
    require_leads()
    return proposals("get_requirements_from_lead", lead=lead) or {}


@frappe.whitelist(methods=["POST"])
def extract_requirements(lead: str, text: str) -> dict:
    """The requirements box read into the scoping form by one small AI call; nothing saved."""
    require_leads()
    text = (text or "").strip()
    if not text:
        frappe.throw(_("Write or paste the client's requirements first."))
    return proposals("extract_requirements", post=True, lead=lead, text=text) or {}


@frappe.whitelist(methods=["POST"])
def read_chat_answer(lead: str, question: str, text: str) -> dict:
    """A start-chat answer that doesn't fit its question (an intent, Malayalam or mixed) read
    on the ERP site by one small AI call into English and the fields it gives; nothing saved.
    """
    require_leads()
    text = (text or "").strip()
    if not text:
        frappe.throw(_("Type or say the answer first."))
    return (
        proposals(
            "read_chat_answer",
            post=True,
            lead=lead,
            question=(question or "")[:300],
            text=text[:3000],
        )
        or {}
    )


@frappe.whitelist(methods=["POST"])
def regenerate_section(name: str, index: int | str, force: int | str = 0) -> dict:
    require_leads()
    result = (
        proposals(
            "regenerate_section",
            post=True,
            name=name,
            index=cint(index),
            force=1 if cint(force) else 0,
        )
        or {}
    )
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    return result


@frappe.whitelist(methods=["POST"])
def regenerate_proposal(name: str, force: int | str = 0) -> dict:
    require_leads()
    result = (
        proposals(
            "regenerate_proposal", post=True, name=name, force=1 if cint(force) else 0
        )
        or {}
    )
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    return result


@frappe.whitelist(methods=["POST"])
def change_template(
    name: str, template: str, scoping: dict | str | None = None
) -> dict:
    """A draft proposal moved to another template on the ERP site, with the scoping it brings."""
    require_leads()
    template = (template or "").strip()
    if not template:
        frappe.throw(_("Pick the template to change to."))
    result = (
        proposals(
            "change_template",
            post=True,
            name=name,
            template=template,
            scoping=as_json_value(scoping) if scoping else None,
        )
        or {}
    )
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    return result


@frappe.whitelist(methods=["POST"])
def chat_edit(name: str, message: str) -> dict:
    """The assistant: a change in words, read on the ERP site into structured changes."""
    require_leads()
    message = (message or "").strip()
    if not message:
        frappe.throw(_("Say what to change."))
    result = proposals("chat_edit", post=True, name=name, message=message[:1000]) or {}
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    return result


@frappe.whitelist(methods=["POST"])
def finalise_proposal(name: str, ready: int | str = 1) -> dict:
    """Mark the draft ready to send (its content and numbers fixed), or reopen it."""
    require_leads()
    return proposal(
        "finalise_proposal", post=True, name=name, ready=1 if cint(ready) else 0
    )


@frappe.whitelist(methods=["POST"])
def share_proposal(name: str) -> dict:
    """The client's link without an email (a draft goes out as Send does)."""
    require_leads()
    result = proposals("share_proposal", post=True, name=name) or {}
    if result.get("proposal"):
        clean_letter_head(result["proposal"])
    return result


@frappe.whitelist(methods=["POST"])
def use_library_image(name: str, image: str) -> dict:
    require_leads()
    return proposals("use_library_image", post=True, name=name, image=image) or {}


# ---------- the libraries (editors change them; checked on the ERP site) ----------


@frappe.whitelist()
def get_proposal_library() -> dict:
    require_leads()
    return proposals("get_proposal_library") or {}


@frappe.whitelist(methods=["POST"])
def save_library_record(kind: str, data: dict | str) -> dict:
    require_leads()
    return (
        proposals("save_library_record", post=True, kind=kind, data=as_json_value(data))
        or {}
    )


@frappe.whitelist(methods=["POST"])
def delete_library_record(kind: str, name: str) -> dict:
    require_leads()
    return proposals("delete_library_record", post=True, kind=kind, name=name) or {}


@frappe.whitelist(methods=["POST"])
def draft_library_module(module: str) -> dict:
    """The AI's draft of a catalogue module's text, for an editor to review (library upkeep)."""
    require_leads()
    return proposals("draft_library_module", post=True, module=module) or {}


@frappe.whitelist(methods=["POST"])
def upload_library_image(filename: str, content: str, data: dict | str) -> dict:
    require_leads()
    check_image_size(content)
    return (
        proposals(
            "upload_library_image",
            post=True,
            filename=(filename or "image")[:140],
            content=content,
            data=as_json_value(data),
        )
        or {}
    )


@frappe.whitelist()
def get_exchange_rate(currency: str) -> dict:
    """What one unit of `currency` is worth in the ERP company's currency today, to show the
    prices in it before Save (the ERP site fixes the rate itself when it saves)."""
    require_leads()
    return proposals("get_exchange_rate", currency=currency) or {}


@frappe.whitelist()
def get_pricing_form(name: str) -> dict:
    require_leads()
    return proposals("get_pricing_form", name=name) or {}


@frappe.whitelist(methods=["POST"])
def save_pricing(name: str, values: dict | str) -> dict:
    require_leads()
    return proposal("save_pricing", post=True, name=name, values=as_json_value(values))


@frappe.whitelist(methods=["POST"])
def request_approval(name: str, reason: str) -> dict:
    require_leads()
    reason = (reason or "").strip()
    if not reason:
        frappe.throw(_("Say why the pricing needs it."))
    return proposal("request_approval", post=True, name=name, reason=reason)


@frappe.whitelist(methods=["POST"])
def send_proposal(
    name: str,
    recipients: str | None = None,
    message: str | None = None,
    attach_pdf: int | str = 0,
    cc: str | None = None,
    subject: str | None = None,
) -> dict:
    """`cc`: comma-separated addresses copied on the email; `subject`: blank for the ERP
    site's own. A TBO Smart before either ignores it (Frappe drops what a method doesn't
    take)."""
    require_leads()
    sent = proposal(
        "send_proposal",
        post=True,
        name=name,
        recipients=(recipients or "").strip() or None,
        message=(message or "").strip() or None,
        attach_pdf=1 if cint(attach_pdf) else 0,
        cc=(cc or "").strip() or None,
        subject=(subject or "").strip() or None,
    )
    clear_cached_reads()
    return sent


@frappe.whitelist(methods=["POST"])
def create_revision(name: str) -> dict:
    require_leads()
    return proposal("create_revision", post=True, name=name)


@frappe.whitelist(methods=["POST"])
def upload_proposal_image(name: str, filename: str, content: str) -> dict:
    """A private image on a draft, sent on to the ERP site (`content` base64). Returns
    {file, url}; the builder puts `file` in a block and saves."""
    require_leads()
    check_image_size(content)
    return (
        proposals(
            "upload_proposal_image",
            post=True,
            name=name,
            filename=(filename or "image")[:140],
            content=content,
        )
        or {}
    )


def check_image_size(content: str) -> None:
    """Refused here (before anything is sent on) when it isn't base64 or is over 5 MB."""
    try:
        size = len(base64.b64decode(content or "", validate=True))
    except ValueError:  # binascii.Error is a ValueError
        frappe.throw(_("Send the image as base64."))
    if not size:
        frappe.throw(_("Choose an image to upload."))
    if size > MAX_IMAGE_BYTES:
        frappe.throw(_("The image is larger than 5 MB. Make it smaller and try again."))


@frappe.whitelist(methods=["POST"])
def set_default_letter_head(letter_head: str | None = None) -> dict:
    """The letter head every proposal uses unless it picks another (editors only, checked
    on the ERP site). Returns the proposal options."""
    require_leads()
    return (
        proposals("set_default_letter_head", post=True, letter_head=letter_head or None)
        or {}
    )


@frappe.whitelist(methods=["POST"])
def save_email_template(subject: str | None = None, message: str | None = None) -> dict:
    """The team's subject and message a proposal's Send starts with, placeholders unfilled
    (anyone who edits leads, checked on the ERP site). Returns the proposal options."""
    require_leads()
    return (
        proposals(
            "save_email_template",
            post=True,
            subject=subject or None,
            message=message or None,
        )
        or {}
    )


@frappe.whitelist(methods=["POST"])
def save_template(data: dict | str) -> dict:
    require_leads()
    return proposals("save_template", post=True, data=as_json_value(data)) or {}


# ---------- the segment rate card (TBO Smart's hub leads API) ----------


@frappe.whitelist()
def get_rate_card() -> dict:
    require_leads()
    return call("get_rate_card") or {}


@frappe.whitelist(methods=["POST"])
def save_rate_card(rows: list | str) -> dict:
    require_leads()
    return call("save_rate_card", post=True, rows=as_json_value(rows, list)) or {}


@frappe.whitelist(methods=["POST"])
def set_segment_rate(
    item_code: str, rate: float | str, segment: str | None = None
) -> dict:
    require_leads()
    return (
        call(
            "set_segment_rate",
            post=True,
            item_code=item_code,
            rate=rate,
            segment=segment or None,
        )
        or {}
    )
