# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import json
import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, cstr, now_datetime

from helpdesk.lead_checklists import (
    CHECKLISTS,
    MAX_MEETINGS,
    MAX_TABLE_ROWS,
    MAX_TEXT,
    parts_of,
)


class HDLeadChecklist(Document):
    """A lead's discovery checklist (docs/lead-checklists.md), carried through its meetings: one
    per lead and checklist, so its name is both. Each save is for one meeting (`flags.round`,
    1 for the first); an item ticked then keeps that meeting as its `round`, and the meeting's
    notes (`flags.round_notes`) are kept in `meetings`."""

    def autoname(self):
        self.name = self.name_for(self.lead, self.checklist)

    def validate(self):
        self.validate_checklist()
        self.validate_round()
        self.clean_answers()
        self.record_round()
        self.count_ticks()

    @staticmethod
    def name_for(lead: str, checklist: str) -> str:
        return f"{lead}-{re.sub(r'[^a-z]+', '-', checklist.lower()).strip('-')}"

    def validate_checklist(self):
        if not CHECKLISTS.get(self.checklist, {}).get("sections"):
            frappe.throw(_("The {0} checklist isn't ready yet.").format(self.checklist))

    def validate_round(self):
        """A save is for one of the lead's meetings, 1 to `MAX_MEETINGS`; a checklist may start
        at a later one (the lead's type changed after its first meeting). Without one (an edit
        from the desk) it is the latest."""
        latest = max([m["no"] for m in self.meetings_list()] or [1])
        self.flags.round = cint(self.flags.round) or latest
        if not 1 <= self.flags.round <= MAX_MEETINGS:
            frappe.throw(
                _("A checklist is filled in over at most {0} meetings.").format(
                    MAX_MEETINGS
                )
            )

    def clean_answers(self):
        """Only the checklist's own items, each in its shape; text is trimmed and capped. A box
        ticked now gets this meeting as its round; one ticked before keeps its own."""
        given = frappe.parse_json(self.answers) if self.answers else {}
        given = given if isinstance(given, dict) else {}
        before = self.answers_before()
        kept = {}
        for part in parts_of(self.checklist):
            if part["kind"] == "table":
                kept[part["id"]] = self.clean_rows(
                    part, given.get(part["id"]), before.get(part["id"])
                )
                continue
            for item in part["items"]:
                value = given.get(item["id"])
                kept[item["id"]] = (
                    self.clean_check(value, before.get(item["id"]))
                    if part["kind"] == "checks"
                    else self.clean_text(value)
                )
        self.answers = kept

    def record_round(self):
        """This meeting's notes, the meeting it was held as and who saved it when."""
        meetings = self.meetings_list()
        earlier = next((m for m in meetings if m["no"] == self.flags.round), {})
        notes = self.flags.round_notes
        kept = [m for m in meetings if m["no"] != self.flags.round]
        kept.append(
            {
                "no": self.flags.round,
                "meeting": self.flags.round_meeting or earlier.get("meeting"),
                "notes": self.clean_text(notes)
                if notes is not None
                else earlier.get("notes", ""),
                "saved_on": str(now_datetime()),
                "saved_by": frappe.session.user,
            }
        )
        # a JSON field takes a dict, not a list, so the list goes in as text
        self.meetings = json.dumps(sorted(kept, key=lambda m: m["no"]))

    def count_ticks(self):
        """Ticked items and fixed rows with a box, out of all of them: the list's progress."""
        self.ticked = self.total = 0
        for answers in self.boxes():
            self.total += len(answers)
            self.ticked += sum(1 for answer in answers if answer["done"])

    def boxes(self):
        """Each part's answers that have a box: its checks, or a fixed table's rows."""
        for part in parts_of(self.checklist):
            if part["kind"] == "checks":
                yield [self.answers[item["id"]] for item in part["items"]]
            elif part["kind"] == "table" and part["rows"] and part["ticks"]:
                yield self.answers[part["id"]]

    def meetings_list(self) -> list[dict]:
        meetings = frappe.parse_json(self.meetings) if self.meetings else []
        return [
            m for m in (meetings or []) if isinstance(m, dict) and cint(m.get("no"))
        ]

    def answers_before(self) -> dict:
        before = self.get_doc_before_save()
        answers = before and before.answers
        answers = frappe.parse_json(answers) if isinstance(answers, str) else answers
        return answers if isinstance(answers, dict) else {}

    def clean_rows(self, part: dict, rows, before) -> list[dict]:
        """A fixed table keeps exactly its rows, its first column being the row's label; an
        open one keeps the rows given (at least its blank ones, at most `MAX_TABLE_ROWS`)."""
        rows = rows if isinstance(rows, list) else []
        before = before if isinstance(before, list) else []
        columns = [c["id"] for c in part["columns"]]
        if part["rows"]:
            columns = columns[1:]
            count = len(part["rows"])
        else:
            count = max(part["blank_rows"], min(len(rows), MAX_TABLE_ROWS))
        kept = []
        for index in range(count):
            row = self.at(rows, index)
            box = (
                self.ticked_box(row.get("done"), self.at(before, index))
                if part["ticks"]
                else {}
            )
            kept.append(
                {**box, **{col: self.clean_text(row.get(col)) for col in columns}}
            )
        return kept

    def clean_check(self, value, before) -> dict:
        value = value if isinstance(value, dict) else {}
        return {
            **self.ticked_box(value.get("done"), before),
            "notes": self.clean_text(value.get("notes")),
        }

    def ticked_box(self, done, before) -> dict:
        """`done`, and the meeting it was ticked in when it is."""
        if not done:
            return {"done": False}
        before = before if isinstance(before, dict) else {}
        kept = cint(before.get("round")) if before.get("done") else 0
        return {"done": True, "round": kept or self.flags.round}

    @staticmethod
    def at(rows: list, index: int) -> dict:
        row = rows[index] if index < len(rows) else None
        return row if isinstance(row, dict) else {}

    @staticmethod
    def clean_text(value) -> str:
        return cstr(value).strip()[:MAX_TEXT] if isinstance(value, str) else ""
