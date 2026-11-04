# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from helpdesk.api import leads as leads_api
from helpdesk.integrations.crm.leads import LeadsError

REPORT_FIELDS = ("report_link", "stage2_report_link", "erp_report_link")
TEXT_FIELDS = ("business_name", "contact_name", "phone", "email", *REPORT_FIELDS)
# who the client is: a merge keeps the older record's values and only fills gaps
IDENTITY_FIELDS = ("business_name", "contact_name", "phone", "email")
# what their checks found: a merge takes the newer record's values where it has them
CHECK_FIELDS = (
    *REPORT_FIELDS,
    "stage2_summary",
    "erp_summary",
    "problem_summary",
    "client_note",
    "voice_note",
)
PLACEHOLDER_NAME = "Unnamed business"
# how the ERP site words its refusal of a lead that shares an email or phone with another
# (the Leads page's lead form looks for the same words)
POSSIBLE_DUPLICATE = "possible duplicate"
# the website keeps voice notes to 3 minutes; this leaves room for any browser's encoding
VOICE_MAX_BYTES = 8 * 1024 * 1024


class BusinessHealthCheck(Document):
    """A finished Business Health Check from the TBO website: the client's basic details
    and a link to their report. The website creates it when the check is finished and
    updates it when the client leaves a phone number or email. Create Lead turns it into
    an ERPNext Lead on the ERP site."""

    def validate(self):
        self.trim_text_fields()
        self.set_placeholder_business_name()
        self.check_has_a_report()

    def trim_text_fields(self):
        """Strip spaces around the website's values; a blank value becomes empty."""
        for field in TEXT_FIELDS:
            value = self.get(field)
            if isinstance(value, str):
                self.set(field, value.strip() or None)

    def set_placeholder_business_name(self):
        """Clients may skip their business name; the record still needs a title."""
        if not self.business_name:
            self.business_name = PLACEHOLDER_NAME

    def check_has_a_report(self):
        """Every record comes from a check: Stage 1, Stage 2 or the ERP check (a client can
        take the ERP check alone), so at least one report link must be there."""
        if not any(self.get(field) for field in REPORT_FIELDS):
            frappe.throw(
                _("Add a report link: Stage 1, Stage 2 or the ERP check."),
                frappe.MandatoryError,
            )

    @frappe.whitelist(methods=["POST"])
    def create_lead(self, allow_duplicate: int | str | None = 0) -> dict:
        """An ERPNext Lead from this check, made on the ERP site as the signed-in person
        through the Leads page's create_lead, so the same Leads access and duplicate check
        apply. The report link goes on the lead as a note, and the lead's name is kept here.

        Returns {"lead", "noted"}, or {"duplicate": the ERP site's message} when another
        lead has the same email or phone: nothing is made until the person confirms with
        `allow_duplicate`."""
        self.reload()  # the saved record, not what the form sent
        self.check_permission("read")
        self.check_no_lead_yet()
        try:
            result = leads_api.create_lead(self.lead_details(), allow_duplicate)
        except LeadsError as e:
            if POSSIBLE_DUPLICATE not in str(e).casefold():
                raise
            frappe.clear_last_message()  # the form asks instead of showing an error
            return {"duplicate": str(e)}
        lead = result.get("name")
        if not lead:
            frappe.throw(_("The ERP site didn't say which lead it made. Check Leads."))
        self.db_set("lead", lead)
        return {"lead": lead, "noted": self.add_report_note(lead)}

    def check_no_lead_yet(self):
        if self.lead:
            frappe.throw(_("This check already has lead {0}.").format(self.lead))

    def lead_details(self) -> dict:
        """The lead's fields (the Leads page's create_lead keys); an unnamed business sends
        no company name."""
        company = None if self.business_name == PLACEHOLDER_NAME else self.business_name
        details = {
            "lead_name": self.contact_name or company or PLACEHOLDER_NAME,
            "company_name": company,
            "mobile_no": self.phone,
            "email_id": self.email,
        }
        return {key: value for key, value in details.items() if value}

    def add_report_note(self, lead: str) -> bool:
        """The report link, and the problem summary when the client described other
        problems, on the lead's timeline, so Sales has both on the lead. The lead is made by
        now, so a failed note doesn't undo it: False, and the form says so."""
        note = _("Business Health Check {0}: {1}").format(self.name, self.report_link)
        if self.problem_summary:
            note += "\n\n" + _("What they told us:") + "\n" + self.problem_summary
        try:
            leads_api.add_note(lead, note)
        except LeadsError:
            frappe.clear_last_message()
            return False
        return True

    @frappe.whitelist(methods=["POST"])
    def attach_voice_note(self) -> dict:
        """The website's upload of the client's voice note (multipart field "file", through
        run_doc_method). Frappe's upload_file takes only images and documents from users
        without desk access, like the website's API user, so recordings come here."""
        upload = frappe.request.files.get("file") if frappe.request else None
        if not upload:
            frappe.throw(_("Send the recording in the file field."))
        return self.save_voice_note(upload.stream.read(VOICE_MAX_BYTES + 1))

    def save_voice_note(self, content: bytes) -> dict:
        """The recording as a private file on this record, in voice_note. Needs write
        permission on the record; only real audio (judged by its first bytes) is kept."""
        self.check_permission("write")
        if not content or len(content) > VOICE_MAX_BYTES:
            frappe.throw(_("The recording must be under 8 MB."))
        extension = self.voice_extension(content)
        if not extension:
            frappe.throw(_("That isn't an audio recording."))
        file = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": f"voice-note-{self.name}.{extension}",
                "attached_to_doctype": self.doctype,
                "attached_to_name": self.name,
                "attached_to_field": "voice_note",
                "is_private": 1,
                "content": content,
            }
        )
        # the caller's write permission on this record was checked above
        file.save(ignore_permissions=True)
        self.db_set("voice_note", file.file_url)
        return {"file_url": file.file_url}

    @staticmethod
    def voice_extension(content: bytes) -> str | None:
        """The extension for a recording from its first bytes (never its name or claimed
        type): webm, ogg, wav, m4a or mp3; None for anything else."""
        head = content[:12]
        if head.startswith(b"\x1aE\xdf\xa3"):
            return "webm"
        if head.startswith(b"OggS"):
            return "ogg"
        if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
            return "wav"
        if head[4:8] == b"ftyp":
            return "m4a"
        if head.startswith(b"ID3") or head[:2] in (
            b"\xff\xfb",
            b"\xff\xf3",
            b"\xff\xf2",
        ):
            return "mp3"
        return None

    @frappe.whitelist(methods=["POST"])
    def merge_into(self, target: str) -> dict:
        """The website found that this record and the older `target` are the same client
        (same phone or email, given later in one of their checks): this record's findings
        move onto `target` and this record goes. Needs write permission on both. The
        website's API user may not delete records; this delete is part of a merge it may
        do, so it runs without the delete permission."""
        other = frappe.get_doc(self.doctype, target)
        if other.name == self.name:
            frappe.throw(_("A record can't be merged into itself."))
        self.check_permission("write")
        other.check_permission("write")
        other.absorb(self)
        other.save()
        self.move_attachments_to(other.name)
        other.add_comment(
            "Info",
            _(
                "Merged {0} into this record: the same client (same phone or email)."
            ).format(self.name),
        )
        frappe.delete_doc(self.doctype, self.name, ignore_permissions=True)
        return {"name": other.name}

    def absorb(self, newer: "BusinessHealthCheck"):
        """Take a newer record of the same client, in memory (the caller saves): its check
        results win where it has them; who the client is only fills gaps; the lead stays."""
        for field in IDENTITY_FIELDS:
            value = newer.get(field)
            if (
                value
                and value != PLACEHOLDER_NAME
                and (not self.get(field) or self.get(field) == PLACEHOLDER_NAME)
            ):
                self.set(field, value)
        for field in CHECK_FIELDS:
            if newer.get(field):
                self.set(field, newer.get(field))
        if not self.lead and newer.lead:
            self.lead = newer.lead

    def move_attachments_to(self, name: str):
        """Files on this record (e.g. the voice note) move to the record `name`, so deleting
        this one keeps them."""
        for file in frappe.get_all(
            "File",
            filters={
                "attached_to_doctype": self.doctype,
                "attached_to_name": self.name,
            },
            pluck="name",
        ):
            frappe.db.set_value("File", file, "attached_to_name", name)
