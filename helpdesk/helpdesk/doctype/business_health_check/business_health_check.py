# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from helpdesk.api import leads as leads_api
from helpdesk.integrations.crm.leads import LeadsError, LeadsUnavailableError

REPORT_FIELDS = ("report_link", "stage2_report_link", "erp_report_link")
TEXT_FIELDS = (
    "business_name",
    "contact_name",
    "phone",
    "email",
    *REPORT_FIELDS,
    "lead",
)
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
# the New Lead form's fields: the Leads page's create_lead keys, the ones Create Lead may send
LEAD_FORM_FIELDS = (
    "lead_name",
    "company_name",
    "email_id",
    "mobile_no",
    "source",
    "segment",
    "territory",
    "industry",
    "tbo_department",
    "lead_owner",
    "next_follow_up",
)
# who sees every check: managers, and the website's API user (Health Check API). Everyone
# else sees only the checks whose lead they own (Health checks in the helpdesk)
SEE_ALL_ROLES = ("System Manager", "Agent Manager", "Health Check API")
# the hub's local copy of the ERP's leads (docs/lead-mirror.md): read first when it has the lead
LEAD_MIRROR = "HD Lead Mirror"
# each report on the record, as the lead's note names it
REPORT_LABELS = (
    ("report_link", "Stage 1 report"),
    ("stage2_report_link", "Stage 2 report"),
    ("erp_report_link", "ERP check report"),
)
# how the ERP site words its refusal of a lead that shares an email or phone with another
# (the Leads page's lead form looks for the same words)
POSSIBLE_DUPLICATE = "possible duplicate"
# the website keeps voice notes to 3 minutes; this leaves room for any browser's encoding
VOICE_MAX_BYTES = 8 * 1024 * 1024


class BusinessHealthCheck(Document):
    """A finished Business Health Check from the TBO website: the client's basic details
    and a link to their report. The website creates it when the check is finished and
    updates it when the client leaves a phone number or email. Create Lead turns it into
    an ERPNext Lead on the ERP site; or a lead that already exists is linked by its ID.
    """

    def validate(self):
        self.trim_text_fields()
        self.set_placeholder_business_name()
        self.check_has_a_report()
        self.fill_lead_name()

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

    def fill_lead_name(self):
        """The lead's name and owner next to its ID. Create Lead and a merge set them; a
        lead ID typed in by hand is looked up in the hub's copy of the leads, else on the
        ERP site (as the person saving), and an ID it doesn't know is refused. When the
        ERP site can't be asked, the ID is kept and the name stays empty."""
        if not self.lead:
            self.lead_name = self.lead_owner = None
            return
        if self.flags.lead_name_known or not self.has_value_changed("lead"):
            return
        self.lead_name = self.lead_owner = None
        copy = mirrored_lead(self.lead)
        if copy:
            self.lead_name, self.lead_owner = copy.lead_name, copy.lead_owner
            return
        try:
            detail = leads_api.get_lead(self.lead)
        except (LeadsUnavailableError, frappe.PermissionError) as e:
            frappe.clear_last_message()
            frappe.msgprint(
                _(
                    "Lead {0} is linked, but its name couldn't be read from the ERP site: {1}"
                ).format(self.lead, e),
                indicator="orange",
                alert=True,
            )
            return
        except LeadsError as e:
            frappe.clear_last_message()
            frappe.throw(
                _("Lead {0} couldn't be checked on the ERP site: {1}").format(
                    self.lead, e
                )
            )
        lead = detail.get("lead") or {}
        self.lead_name = lead.get("lead_name") or None
        self.lead_owner = lead.get("lead_owner") or None

    def refresh_lead(self):
        """The lead's name and owner read again (from the hub's copy of the lead, else the
        ERP site, as the person asking), kept when they changed there, e.g. the lead was
        given to someone else. Quietly does nothing when neither can say."""
        if not self.lead:
            return
        lead = mirrored_lead(self.lead)
        if not lead:
            try:
                lead = leads_api.get_lead(self.lead).get("lead") or {}
            except (LeadsError, frappe.PermissionError):
                frappe.clear_last_message()
                return
        values = {
            "lead_name": lead.get("lead_name") or self.lead_name,
            "lead_owner": lead.get("lead_owner") or self.lead_owner,
        }
        if any(values[key] != self.get(key) for key in values):
            self.db_set(values)

    @frappe.whitelist()
    def get_lead_form(self) -> dict:
        """What the New Lead form opens with: the lead's details from this record, its
        remarks (the report links and what the client told us, which become the lead's
        first note) and the ERP site's pick lists. When the ERP site can't be reached or
        refuses the person (e.g. Administrator, who holds its integration role), its
        reason is shown at once and the form doesn't open: the lead couldn't be made."""
        self.check_permission("read")
        return {
            "values": {**self.lead_details(), "remarks": self.report_note()},
            "options": leads_api.get_options(),
        }

    @frappe.whitelist(methods=["POST"])
    def create_lead(
        self, data: dict | str | None = None, allow_duplicate: int | str | None = 0
    ) -> dict:
        """An ERPNext Lead on the ERP site, made as the signed-in person through the Leads
        page's create_lead, so the same Leads access and duplicate check apply. `data` is
        the New Lead form (its fields and `remarks`); without it, this record's details and
        report note are sent. The remarks go on the lead as a note, and the lead's ID and
        name are kept here.

        Returns {"lead", "lead_name", "noted"}, or {"duplicate": the ERP site's message}
        when another lead has the same email or phone: nothing is made until the person
        confirms with `allow_duplicate`."""
        self.reload()  # the saved record, not what the form sent
        self.check_permission("read")
        self.check_no_lead_yet()
        details, remarks = self.lead_form_values(data)
        try:
            result = leads_api.create_lead(details, allow_duplicate)
        except LeadsError as e:
            if POSSIBLE_DUPLICATE not in str(e).casefold():
                raise
            frappe.clear_last_message()  # the form asks instead of showing an error
            return {"duplicate": str(e)}
        # the ERP site answers with the lead as get_lead does: {"lead": {"name", ...}}
        made = result.get("lead") if isinstance(result.get("lead"), dict) else result
        lead = made.get("name")
        if not lead:
            frappe.throw(_("The ERP site didn't say which lead it made. Check Leads."))
        lead_name = made.get("lead_name") or details.get("lead_name")
        # the ERP site says who got it (round robin may pick); else the owner asked for
        lead_owner = made.get("lead_owner") or details.get("lead_owner")
        self.db_set({"lead": lead, "lead_name": lead_name, "lead_owner": lead_owner})
        noted = self.add_lead_note(lead, remarks) if remarks else True
        return {
            "lead": lead,
            "lead_name": lead_name,
            "lead_owner": lead_owner,
            "noted": noted,
        }

    def check_no_lead_yet(self):
        if self.lead:
            frappe.throw(_("This check already has lead {0}.").format(self.lead))

    def lead_form_values(self, data: dict | str | None) -> tuple[dict, str]:
        """The lead's fields and remarks from the New Lead form (only its own fields,
        trimmed, blanks left out), or this record's when there is no form."""
        if not data:
            return self.lead_details(), self.report_note()
        data = frappe.parse_json(data) if isinstance(data, str) else data
        if not isinstance(data, dict):
            frappe.throw(_("The lead's details must be a set of fields."))
        details = {}
        for key in LEAD_FORM_FIELDS:
            value = data.get(key)
            value = value.strip() if isinstance(value, str) else value
            if value:
                details[key] = value
        if not (details.get("lead_name") or details.get("company_name")):
            frappe.throw(_("Give the lead a contact name or a company."))
        remarks = data.get("remarks")
        return details, remarks.strip() if isinstance(remarks, str) else ""

    def lead_details(self) -> dict:
        """The lead's fields from this record (the Leads page's create_lead keys); an
        unnamed business sends no company name."""
        company = None if self.business_name == PLACEHOLDER_NAME else self.business_name
        details = {
            "lead_name": self.contact_name or company or PLACEHOLDER_NAME,
            "company_name": company,
            "mobile_no": self.phone,
            "email_id": self.email,
        }
        return {key: value for key, value in details.items() if value}

    def report_note(self) -> str:
        """The lead's first note: this record, a link to each report the client has, and
        what they told us at the end of their checks."""
        lines = [_("Business Health Check {0}").format(self.name)]
        for field, label in REPORT_LABELS:
            if self.get(field):
                lines.append(f"{_(label)}: {self.get(field)}")
        if self.problem_summary:
            lines += ["", _("What they told us:"), self.problem_summary]
        return "\n".join(lines)

    def add_lead_note(self, lead: str, note: str) -> bool:
        """The remarks on the lead's timeline, so Sales has the reports on the lead. The
        lead is made by now, so a failed note doesn't undo it: False, and the form says so.
        """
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
        permission on the record; only real audio (judged by its first bytes) is kept.
        """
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
        results win where it has them; who the client is only fills gaps; the lead stays.
        """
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
            self.lead_name = newer.lead_name
            self.lead_owner = newer.lead_owner
            self.flags.lead_name_known = True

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


def can_see_all(user: str | None = None) -> bool:
    """Managers and the website's API user see every check; others only their leads'."""
    user = user or frappe.session.user
    return user == "Administrator" or bool(
        set(SEE_ALL_ROLES) & set(frappe.get_roles(user))
    )


def permission_query(user: str | None = None) -> str | None:
    """Lists: a person who isn't a manager sees only the checks whose lead they own."""
    user = user or frappe.session.user
    if can_see_all(user):
        return None
    return f"`tabBusiness Health Check`.`lead_owner` = {frappe.db.escape(user)}"


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
    """One check (and its voice note): the same rule as the lists."""
    user = user or frappe.session.user
    return can_see_all(user) or bool(doc.lead_owner and doc.lead_owner == user)


def mirror_on() -> bool:
    """The hub has its copy of the ERP's leads (docs/lead-mirror.md) on this site."""
    if "lead_mirror_on" not in frappe.local.flags:
        frappe.local.flags.lead_mirror_on = bool(
            frappe.db.exists("DocType", LEAD_MIRROR)
        )
    return frappe.local.flags.lead_mirror_on


def mirrored_lead(lead: str):
    """The lead's name and owner from the hub's copy, or None when it isn't copied (the
    copy is off, the lead is too new, or this site has no copy)."""
    if not lead or not mirror_on():
        return None
    return frappe.db.get_value(
        LEAD_MIRROR, lead, ["lead_name", "lead_owner"], as_dict=True
    )


def follow_lead_mirror(doc, method=None):
    """doc_events on HD Lead Mirror: when the ERP changes a lead (given to someone else,
    renamed), every check with that lead takes its new name and owner, so the check moves
    to the new owner's Health checks within a minute, with nobody opening it."""
    for name, lead_name, lead_owner in frappe.get_all(
        "Business Health Check",
        filters={"lead": doc.name},
        fields=["name", "lead_name", "lead_owner"],
        as_list=True,
    ):
        if (lead_name, lead_owner) != (doc.lead_name, doc.lead_owner):
            frappe.db.set_value(
                "Business Health Check",
                name,
                {"lead_name": doc.lead_name, "lead_owner": doc.lead_owner},
                update_modified=False,
            )
