# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

from frappe.model.document import Document

QUEUED = "Queued"
CREATED = "Created"
DUPLICATE = "Duplicate"
FAILED = "Failed"
IGNORED = "Ignored"


class HDMetaLead(Document):
    """One lead ads form fill Meta sent (docs/meta-lead-ads.md); `helpdesk.integrations.meta.lead_ads`
    reads it from Meta and makes the lead on the ERP site."""
