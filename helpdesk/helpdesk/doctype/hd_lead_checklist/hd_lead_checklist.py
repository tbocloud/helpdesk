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


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


class HDLeadChecklist(Document):
    """A lead's discovery checklist (docs/lead-checklists.md), carried through its meetings: one
    per lead and checklist on an ERP site (`crm_source`, empty for the CRM connection), so its
    name is all three. Each save is for one meeting (`flags.round`,
    1 for the first); an item first written in then keeps that meeting as its `round`, and
    the meeting's notes (`flags.round_notes`) are kept in `meetings`."""

    def autoname(self):
        self.name = self.name_for(self.lead, self.checklist, self.crm_source)

    def validate(self):
        self.validate_checklist()
        self.validate_round()
        self.clean_answers()
        self.record_round()
        self.count_ticks()

    def on_update(self):
        self.attach_files()

    @staticmethod
    def name_for(lead: str, checklist: str, site: str | None = None) -> str:
        """The CRM connection's keep the name they always had; another site's say which."""
        name = f"{lead}-{re.sub(r'[^a-z]+', '-', checklist.lower()).strip('-')}"
        return f"{name}-{slug(site)}" if site else name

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
        """Only the checklist's own items, each in its shape; text is trimmed and capped. An item
        or row is done once something is written in it: done now, it gets this meeting as its
        round; done before, it keeps its own."""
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
            if part["kind"] == "checks":
                kept[part["id"]] = self.clean_added(
                    given.get(part["id"]), before.get(part["id"])
                )
            for item in part["items"]:
                value = given.get(item["id"])
                if part["kind"] == "checks":
                    kept[item["id"]] = self.clean_check(value, before.get(item["id"]))
                elif part["kind"] == "picks":
                    kept[item["id"]] = self.clean_pick(
                        part, value, before.get(item["id"])
                    )
                elif part["kind"] == "yesno":
                    kept[item["id"]] = self.clean_yes_no(
                        item, value, before.get(item["id"])
                    )
                else:
                    kept[item["id"]] = self.clean_text(value)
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
        """Items and tracked fixed rows written in, out of all of them: the list's progress."""
        self.ticked = self.total = 0
        for answers in self.boxes():
            self.total += len(answers)
            self.ticked += sum(1 for answer in answers if answer["done"])

    def boxes(self):
        """Each part's tracked answers: its checks (not the rows added), boxes or questions,
        or a fixed table's rows."""
        for part in parts_of(self.checklist):
            if part["kind"] in ("checks", "picks", "yesno"):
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
        open one keeps the rows written in, at most `MAX_TABLE_ROWS`."""
        columns = [c["id"] for c in part["columns"]]
        if part["rows"]:
            columns = columns[1:]
        return self.clean_list(
            rows, before, columns, part["ticks"], len(part["rows"]) or None
        )

    def clean_added(self, rows, before) -> list[dict]:
        """The rows added to a list of checks: a topic and its notes, the empty ones dropped."""
        return self.clean_list(rows, before, ["topic", "notes"], True)

    def clean_list(
        self, rows, before, columns: list, track: bool, count: int | None = None
    ) -> list[dict]:
        """`count` rows (without one, those written in, at most `MAX_TABLE_ROWS`), each with
        `columns`; with `track`, done when something is written in it."""
        rows = rows if isinstance(rows, list) else []
        before = before if isinstance(before, list) else []
        if count is None:
            rows = [
                row
                for row in rows[:MAX_TABLE_ROWS]
                if isinstance(row, dict)
                and any(self.clean_text(row.get(c)) for c in columns)
            ]
        kept = []
        for index in range(len(rows) if count is None else count):
            row = self.at(rows, index)
            cells = {col: self.clean_text(row.get(col)) for col in columns}
            box = (
                self.ticked_box(any(cells.values()), self.at(before, index))
                if track
                else {}
            )
            kept.append({**box, **cells})
        return kept

    def clean_check(self, value, before) -> dict:
        value = value if isinstance(value, dict) else {}
        notes = self.clean_text(value.get("notes"))
        return {**self.ticked_box(bool(notes), before), "notes": notes}

    def clean_pick(self, part: dict, value, before) -> dict:
        """A box ticked by hand; with the part's `notes`, its notes while it is ticked."""
        value = value if isinstance(value, dict) else {}
        box = self.ticked_box(value.get("done"), before)
        if not part.get("notes"):
            return box
        return {
            **box,
            "notes": self.clean_text(value.get("notes")) if box["done"] else "",
        }

    def clean_yes_no(self, item: dict, value, before) -> dict:
        """Yes, No or not answered yet; the detail and the file only with a Yes to a question
        asking for them."""
        value = value if isinstance(value, dict) else {}
        answer = value.get("answer") if value.get("answer") in ("Yes", "No") else ""
        detail = (
            self.clean_text(value.get("detail"))
            if answer == "Yes" and item.get("detail")
            else ""
        )
        kept = {
            **self.ticked_box(bool(answer), before),
            "answer": answer,
            "detail": detail,
        }
        if item.get("attach"):
            kept.update(
                self.clean_file(value.get("file") if answer == "Yes" else None, before)
            )
        return kept

    def clean_file(self, name, before) -> dict:
        """The File attached to a Yes: one this person uploaded and nobody has attached
        elsewhere, or the one already kept. Its link and name come from the File itself."""
        empty = {"file": "", "file_url": "", "file_name": ""}
        if not name or not isinstance(name, str):
            return empty
        found = frappe.db.get_value(
            "File",
            name,
            ["name", "file_url", "file_name", "owner", "attached_to_name"],
            as_dict=True,
        )
        if not found:
            return empty
        already = isinstance(before, dict) and before.get("file") == name
        unattached = found.owner == frappe.session.user and found.attached_to_name in (
            None,
            "",
            self.name,
        )
        if not (already or unattached):
            return empty
        return {
            "file": found.name,
            "file_url": found.file_url,
            "file_name": found.file_name,
        }

    def attach_files(self):
        """Files kept in the answers are attached to the checklist, so they stay with it."""
        answers = frappe.parse_json(self.answers) if self.answers else {}
        for item_id, value in (answers or {}).items():
            name = value.get("file") if isinstance(value, dict) else None
            if not name:
                continue
            frappe.db.set_value(
                "File",
                name,
                {
                    "attached_to_doctype": self.doctype,
                    "attached_to_name": self.name,
                    "attached_to_field": item_id,
                },
                update_modified=False,
            )

    def ticked_box(self, done, before) -> dict:
        """`done`, and the meeting it was first done in when it is."""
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
