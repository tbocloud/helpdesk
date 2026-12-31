# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

"""Time worked outside the work day, waiting for or decided by a manager: see
helpdesk.overtime and docs/overtime.md."""

from frappe.model.document import Document
from frappe.utils import add_to_date, flt


class HDOvertimeSheet(Document):
    def validate(self):
        self.hours = round(sum(flt(row.hours) for row in self.tasks), 2)
        self.approved_hours = round(
            sum(flt(row.approved_hours) for row in self.tasks), 2
        )
        self.to_time = add_to_date(self.from_time, hours=self.hours)
