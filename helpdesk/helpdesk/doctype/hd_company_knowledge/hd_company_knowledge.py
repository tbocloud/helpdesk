# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from helpdesk import company_knowledge


class HDCompanyKnowledge(Document):
    # the rules live in helpdesk.company_knowledge (docs/messages.md, company knowledge)
    def validate(self):
        company_knowledge.validate_item(self)

    def on_update(self):
        # searched again: a changed item, a published or unpublished one
        company_knowledge.index_later(self.doctype, self.name)

    def on_trash(self):
        company_knowledge.remove_passages(self.doctype, self.name)
