"""The public careers site at /careers (docs/careers-site.md): the ERP site's published Job
Openings, and applying to one.

Visitors aren't signed in, so the hub reads and writes with its own ERP connection
(HD CRM Settings) instead of as a person. Only what `public_opening` returns ever leaves the
hub: an opening shows only while it is Open with "Publish on website" ticked, and its salary
only with "Publish salary range" ticked too. An application becomes a Job Applicant there."""

import base64
import io
import re
import zipfile
from textwrap import shorten

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import (
    cint,
    date_diff,
    flt,
    fmt_money,
    formatdate,
    getdate,
    sanitize_html,
    strip_html,
    today,
    validate_email_address,
    validate_phone_number,
)

from helpdesk.channels.website import safe_file_name
from helpdesk.divisions import crm_client
from helpdesk.integrations.crm.client import CRMError

CACHE_KEY = "hd_careers_openings"
CACHE_SECONDS = 5 * 60
# a failed read is remembered too, so visitors can't queue up on an ERP site that is down
FAILED_SECONDS = 30
FIELDS = [
    "name",
    "job_title",
    "company",
    "department",
    "employment_type",
    "location",
    "description",
    "posted_on",
    "closes_on",
    "currency",
    "lower_range",
    "upper_range",
    "salary_per",
    "publish_salary_range",
]
# the Job Applicant Source HRMS ships for people who apply on a website
SOURCE = "Website Listing"
# read by people in several countries, so the month is a word
DATE_FORMAT = "d MMM yyyy"
MAX_RESUME_BYTES = 5 * 1024 * 1024
MAX_NAME = 140
MAX_LETTER = 5000
MAX_SUMMARY = 160
# the icon beside a job, by a word in its title; any other job gets a briefcase
ICONS = {
    "write": r"writer|content|copy",
    "art": r"design|artist|video",
    "code": r"developer|software|programmer|engineer",
    "chat": r"sales|support|marketing",
}
CLOSES_SOON_DAYS = 7
# teambackoffice.com's career page reads the openings and sends applications from the browser
WEBSITE_ORIGINS = ("https://teambackoffice.com", "https://www.teambackoffice.com")
WEBSITE_METHODS = ("helpdesk.api.careers.openings", "helpdesk.api.careers.apply")


class CareersUnavailableError(frappe.ValidationError):
    """The ERP site couldn't be read just now."""


def published_openings() -> list[dict]:
    """The openings visitors may see, newest first, kept for a few minutes."""
    kept = frappe.cache.get_value(CACHE_KEY, expires=True)
    if kept is None:
        kept = read_openings()
        frappe.cache.set_value(
            CACHE_KEY,
            kept,
            expires_in_sec=FAILED_SECONDS if kept.get("failed") else CACHE_SECONDS,
        )
    if kept.get("failed"):
        raise CareersUnavailableError
    now = getdate()
    return [
        row
        for row in kept["openings"]
        if not row["closes_on"] or getdate(row["closes_on"]) >= now
    ]


def read_openings() -> dict:
    try:
        rows = crm_client().get_list(
            "Job Opening", FIELDS, [["status", "=", "Open"], ["publish", "=", 1]]
        )
    except CRMError as e:
        log(_("the job openings weren't read"), e)
        return {"failed": True}
    rows.sort(key=lambda row: str(row.get("posted_on") or ""), reverse=True)
    return {"openings": [public_opening(row) for row in rows]}


def forget_openings():
    """Read the openings again on the next visit, after HR changed one here."""
    frappe.cache.delete_value(CACHE_KEY)


def find_opening(name: str) -> dict | None:
    return next((o for o in published_openings() if o["name"] == name), None)


def public_opening(row: dict) -> dict:
    # an empty text editor still holds markup
    description = row.get("description") or ""
    has_text = bool(strip_html(description).strip())
    description = sanitize_html(description, always_sanitize=True) if has_text else ""
    return {
        "name": row["name"],
        "title": row.get("job_title") or row["name"],
        "company": row.get("company"),
        # ERPNext ends a department's name with its company's abbreviation
        "department": re.sub(r" - \w{1,10}$", "", row.get("department") or ""),
        "employment_type": row.get("employment_type"),
        "location": row.get("location"),
        "description": description,
        "summary": summary_text(description),
        "salary": salary_text(row),
        "posted_on": str(getdate(row["posted_on"])) if row.get("posted_on") else None,
        "posted": formatdate(row["posted_on"], DATE_FORMAT)
        if row.get("posted_on")
        else None,
        "closes_on": str(row["closes_on"]) if row.get("closes_on") else None,
        "closes": formatdate(row["closes_on"], DATE_FORMAT)
        if row.get("closes_on")
        else None,
    }


def summary_text(description: str) -> str:
    """The description's first real paragraph as plain text, cut short for the list."""
    soup = BeautifulSoup(description, "html.parser")
    for line_break in soup.find_all("br"):
        line_break.replace_with(" ")
    paragraphs = [p.get_text().strip() for p in soup.find_all("p")]
    # a short first paragraph is usually a heading, like "Job description"
    text = next((p for p in paragraphs if len(p) >= 40), None) or soup.get_text(" ")
    return shorten(text, MAX_SUMMARY, placeholder="…")


def salary_text(row: dict) -> str | None:
    """ "₹ 20,000 – ₹ 30,000 per month", only when HR chose to publish it."""
    if not cint(row.get("publish_salary_range")):
        return None
    ends = [flt(row.get("lower_range")), flt(row.get("upper_range"))]
    amounts = [
        fmt_money(end, precision=0, currency=row.get("currency")) for end in ends if end
    ]
    if not amounts:
        return None
    per = _("per year") if row.get("salary_per") == "Year" else _("per month")
    return f"{' – '.join(dict.fromkeys(amounts))} {per}"


def shown(opening: dict) -> dict:
    """The opening with what a page adds: its icon and how soon it closes."""
    title = opening["title"].lower()
    icon = next((i for i, words in ICONS.items() if re.search(words, title)), "work")
    return {**opening, "icon": icon, "closes_soon": closes_soon(opening["closes_on"])}


def closes_soon(closes_on: str | None) -> str | None:
    if not closes_on:
        return None
    days = date_diff(closes_on, today())
    if days > CLOSES_SOON_DAYS:
        return None
    if days < 1:
        return _("Closes today")
    return _("Closes tomorrow") if days == 1 else _("Closes in {0} days").format(days)


def allow_website(response, request) -> None:
    """after_request hook: the company website may read the answers of these two calls, errors
    and preflights included. Frappe Cloud's proxy keeps this header when it is set."""
    origin = request.headers.get("Origin")
    if origin in WEBSITE_ORIGINS and request.path.endswith(WEBSITE_METHODS):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers.add("Vary", "Origin")


@frappe.whitelist(  # what the public careers page shows: published openings, public fields - nosemgrep
    allow_guest=True, methods=["GET"]
)
def openings() -> dict:
    """The published openings for the website's career page. {"openings", "unavailable"}."""
    try:
        return {"openings": [shown(o) for o in published_openings()]}
    except CareersUnavailableError:
        return {"openings": [], "unavailable": True}


@frappe.whitelist(  # the public application form: published openings only, honeypot, limited per IP - nosemgrep
    allow_guest=True, methods=["POST"]
)
@rate_limit(limit=10, seconds=60 * 60)
def apply(
    opening: str,
    applicant_name: str,
    email: str,
    resume_name: str,
    resume_base64: str,
    phone: str | None = None,
    cover_letter: str | None = None,
    website: str | None = None,
) -> dict:
    """An application: a Job Applicant on the ERP site with the CV attached privately.
    `website` is the honeypot, which only bots fill in. {"ok", "resume_saved"}."""
    if (website or "").strip():
        return {"ok": True, "resume_saved": True}
    applicant_name = strip_html(applicant_name or "").strip()[:MAX_NAME]
    email = (email or "").strip()
    phone = (phone or "").strip()
    if not applicant_name:
        frappe.throw(_("Enter your name."))
    if not validate_email_address(email):
        frappe.throw(_("Enter a valid email address."))
    if not validate_phone_number(phone):
        frappe.throw(_("Enter a valid phone number."))
    file_name, content = check_resume(resume_name, resume_base64)
    try:
        found = find_opening(opening)
    except CareersUnavailableError:
        frappe.throw(try_later())
    if not found:
        frappe.throw(_("This job is no longer open for applications."))

    client = crm_client()
    try:
        applicant = client.call(
            "frappe.client.insert",
            post=True,
            doc={
                "doctype": "Job Applicant",
                "applicant_name": applicant_name,
                "email_id": email,
                "phone_number": phone,
                "cover_letter": strip_html(cover_letter or "").strip()[:MAX_LETTER],
                "job_title": found["name"],
                "status": "Open",
                "source": website_source(client),
            },
        )
    except CRMError as e:
        log(_("an application wasn't saved"), e)
        # a refusal (closed meanwhile, or HR allows one application each) won't pass on a retry
        if e.status == 417:
            frappe.throw(
                _(
                    "We couldn't accept this application. If you have already applied for this job, we have your application."
                )
            )
        frappe.throw(try_later())
    return {
        "ok": True,
        "resume_saved": attach_resume(client, applicant["name"], file_name, content),
    }


def log(what: str, error: CRMError):
    """Only the ERP site's words: a traceback could hold the applicant's details or CV.
    Deferred, so the rollback after a refusal doesn't take it away."""
    frappe.log_error(_("Careers site: {0}").format(what), str(error), defer_insert=True)


def try_later() -> str:
    return _("We couldn't send your application just now. Try again in a few minutes.")


def website_source(client) -> str | None:
    """The source to record, when the ERP site still has it (a missing link is refused)."""
    return SOURCE if client.get_doc("Job Applicant Source", SOURCE) else None


def check_resume(name: str, content_base64: str) -> tuple[str, str]:
    """(a safe file name, the content as base64) of a PDF or Word CV, told by its content."""
    too_big = _("Your CV can be at most {0} MB.").format(MAX_RESUME_BYTES // 1024**2)
    if len(content_base64 or "") > MAX_RESUME_BYTES * 4 // 3 + 4:
        frappe.throw(too_big)
    try:
        content = base64.b64decode(content_base64 or "", validate=True)
    except ValueError:
        content = b""
    if not content:
        frappe.throw(_("Attach your CV."))
    if len(content) > MAX_RESUME_BYTES:
        frappe.throw(too_big)
    extension = resume_extension(content)
    if not extension:
        frappe.throw(_("Your CV must be a PDF or Word file."))
    return safe_file_name(name, extension), content_base64


def resume_extension(content: bytes) -> str | None:
    if content.startswith(b"%PDF-"):
        return ".pdf"
    if content.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return ".doc"
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            return ".docx" if "word/document.xml" in archive.namelist() else None
    except zipfile.BadZipFile:
        return None


def attach_resume(client, applicant: str, file_name: str, content: str) -> bool:
    """False when the CV didn't reach the ERP site: the application itself is in, so the
    visitor is told instead of asked to apply again."""
    try:
        client.call(
            "frappe.client.attach_file",
            post=True,
            filename=file_name,
            filedata=content,
            doctype="Job Applicant",
            docname=applicant,
            decode_base64=1,
            is_private=1,
            docfield="resume_attachment",
        )
    except CRMError as e:
        log(_("an applicant's CV wasn't attached"), e)
        return False
    return True
