# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from helpdesk import inbox_purposes


class HDInboxPurpose(Document):
    # the rules live in helpdesk.inbox_purposes (docs/messages.md, Phase 34)
    def validate(self):
        inbox_purposes.validate_purpose(self)

    def on_update(self):
        # a team set on the purpose reaches the chats that waited for one
        inbox_purposes.on_purpose_update(self)
