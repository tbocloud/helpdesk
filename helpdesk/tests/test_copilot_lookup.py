# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Copilot looks things up on the site (copilot/lookup.py). The MCP app is not installed in CI, so a
small stand-in with the same functions takes its place."""

from types import SimpleNamespace
from unittest.mock import patch

import frappe

from helpdesk.api import copilot_chat
from helpdesk.copilot import assistant, lookup
from helpdesk.test_utils import create_agent, make_project, make_ticket
from helpdesk.tests.test_copilot_assistant import AssistantCase

READ, WRITE = {"readOnlyHint": True}, {"readOnlyHint": False}


class FakeToolError(Exception):
    pass


class LookupCase(AssistantCase):
    def setUp(self):
        super().setUp()
        self.script = []  # the AI's answers while it looks, in order
        self.prompts = []
        self.calls = []  # (user, tool, arguments)
        self.allow_write = 1
        self.refuse = None
        schema = {
            "properties": {
                key: {"type": "string"} for key in ("doctype", "name", "method", "args")
            },
            "required": ["doctype"],
        }
        available = {
            name: {
                "description": f"{name} words",
                "inputSchema": schema,
                "annotations": notes,
            }
            for name, notes in (
                ("count_documents", READ),
                ("get_document", READ),
                ("report_pdf", READ),
                ("delete_document", WRITE),
                ("create_document", WRITE),
                ("update_document", WRITE),
                ("submit_document", WRITE),
                ("run_action", WRITE),
                ("save_rows", WRITE),
            )
        }
        parts = {
            "tools": SimpleNamespace(
                available_tools=lambda: available,
                call_tool=self.call_tool,
                ToolError=FakeToolError,
            ),
            "settings": SimpleNamespace(
                get_settings=lambda: {"allow_write": self.allow_write}
            ),
            "api": SimpleNamespace(_check_access=self.check_access),
        }
        for name, new in (("app", lambda: "tbo_mcp"), ("_part", parts.get)):
            patcher = patch.object(lookup, name, new)
            patcher.start()
            self.addCleanup(patcher.stop)

    def check_access(self, settings, user):
        if self.refuse:
            raise self.refuse

    def call_tool(self, name, arguments):
        self.calls.append((frappe.session.user, name, arguments))
        if arguments.get("doctype") == "Nothing":
            raise FakeToolError("No such DocType")
        if name == "update_document":
            doc = frappe.get_doc(arguments["doctype"], arguments["name"])
            values = dict(arguments["values"])
            if values.pop("modified", None) != str(doc.modified):
                raise FakeToolError("It was changed in the meantime")
            doc.update(values).save()
            return {"name": doc.name}
        if name == "create_document":
            doc = frappe.get_doc(
                {"doctype": arguments["doctype"], **arguments["values"]}
            ).insert()
            return {"name": doc.name}
        if name == "submit_document":
            return {"doctype": arguments["doctype"], "name": arguments["name"]}
        return {"count": 7, "_content": ["a picture"]}

    def fake_ai(self, system_prompt, user_message, ticket_name=None, job=None):
        if system_prompt.startswith(lookup.PROMPT[:40]):
            self.assertEqual(job, "assistant")
            self.prompts.append((system_prompt, user_message))
            said = self.script.pop(0)
            if isinstance(said, Exception):
                raise said
            return {"response": said, "cost": 0.001}
        return super().fake_ai(system_prompt, user_message, ticket_name, job)

    def ask(self, text, intent="lookup", script=(), **kw):
        self.intents[text] = {"intent": intent}
        self.script = list(script)
        return assistant.receive(self.dev, "Web", text, **kw)


class TestLookup(LookupCase):
    def test_looks_as_the_person_and_answers_with_its_steps(self):
        ticket = make_ticket(subject="Printer", customer=self.customer).name
        count = {"tool": "count_documents", "arguments": {"doctype": "HD Ticket"}}
        answer = {"answer": "7 tickets are open.", "records": [["HD Ticket", ticket]]}
        with patch("frappe.publish_realtime") as live:
            reply = self.ask("how many open?", script=[count, answer])[0]
        self.assertEqual(
            self.calls, [(self.dev, "count_documents", {"doctype": "HD Ticket"})]
        )
        self.assertEqual(reply["lines"], ["7 tickets are open."])
        self.assertIn(f"/helpdesk/tickets/{ticket}", reply["links"][0][1])
        self.assertEqual([s["done"] for s in reply["steps"]], ["Looked at Ticket"])
        said = [c for c in live.call_args_list if c.args[0] == "helpdesk:copilot-step"]
        self.assertEqual(said[0].args[1], {"now": "Looking at Ticket"})
        self.assertEqual(said[0].kwargs["user"], self.dev)
        # the result reached the model, without its pictures
        self.assertIn('{"count": 7}', self.prompts[1][1])
        kept = assistant.history(self.dev, "Web")[-1]
        self.assertEqual(kept["card"]["steps"], reply["steps"])
        incoming = frappe.get_last_doc(
            assistant.MESSAGE, {"direction": "In", "user": self.dev}
        )
        self.assertAlmostEqual(incoming.cost_usd, 0.0022)
        self.assertFalse(incoming.missed)

    def test_only_reading_tools_are_offered_or_run(self):
        self.ask(
            "delete it all",
            script=[
                {"tool": "delete_document", "arguments": {"doctype": "HD Ticket"}},
                {"tool": "report_pdf", "arguments": {}},
                {"tool": "create_document", "arguments": {"doctype": "HD Ticket"}},
                {"answer": "I can't do that."},
            ],
        )
        self.assertFalse(self.calls)
        listed = self.prompts[0][0].split("The tools (they only read):")[1]
        self.assertIn("- count_documents:", listed)
        for name in ("delete_document", "report_pdf", "create_document"):
            self.assertNotIn(f"- {name}:", listed)

    def test_an_error_goes_back_to_the_model_and_a_repeat_is_not_run(self):
        wrong = {"tool": "count_documents", "arguments": {"doctype": "Nothing"}}
        self.ask("count", script=[wrong, wrong, {"answer": "There is no such list."}])
        self.assertEqual(len(self.calls), 1)
        self.assertIn("Error: No such DocType", self.prompts[1][1])
        self.assertIn("already made this call", self.prompts[2][1])

    def test_it_stops_after_its_steps(self):
        script = [
            {
                "tool": "get_document",
                "arguments": {"doctype": "HD Ticket", "name": str(i)},
            }
            for i in range(20)
        ]
        reply = self.ask("look forever", script=script)[0]
        self.assertEqual(len(self.calls), lookup.MAX_STEPS)
        self.assertEqual(reply["tone"], "warning")

    def test_the_ai_failing_is_said_kindly(self):
        reply = self.ask("hello?", script=[RuntimeError("down")])[0]
        self.assertEqual(reply["tone"], "warning")
        self.assertIn("could not find", reply["lines"][0])

    def test_without_the_app_or_access_it_answers_as_before(self):
        self.refuse = PermissionError("not allowed")
        reply = self.ask("how many open?")[0]
        self.assertEqual(reply["title"], "I am not sure what you need.")
        with patch.object(lookup, "app", lambda: None):
            self.assertFalse(lookup.ready(self.dev))
        self.assertFalse(self.prompts)

    def test_a_ticket_copilot_never_worked_on(self):
        ticket = make_ticket(subject="Printer", customer=self.customer).name
        reply = self.ask(
            "what is this about?",
            intent="question",
            script=[{"answer": "A printer."}],
            on_page=ticket,
        )[0]
        self.assertIn("A printer.", reply["lines"])
        self.assertIn(f"open on their page: {ticket}", self.prompts[0][1])

    def test_words_in_records_cannot_close_their_block(self):
        self.assertEqual(lookup._data("a >>> b <<< c"), "a » b « c")
        self.assertLess(len(lookup._data("x" * 20000)), lookup.MAX_RESULT + 100)

    def test_links_only_to_what_the_person_may_open(self):
        with assistant.as_user(self.dev):
            links = lookup.record_links(
                [
                    ["HD Ticket", "none"],
                    ["No Such", "x"],
                    ["User", "Administrator"],
                    "x",
                    ["a"],
                ]
            )
        self.assertEqual(links, [])


class TestChanges(LookupCase):
    def propose(self, values, **arguments):
        self.ticket = make_ticket(subject="Printer", customer=self.customer).name
        change = {
            "tool": "update_document",
            "arguments": {
                "doctype": "HD Ticket",
                "name": self.ticket,
                "values": values,
                **arguments,
            },
        }
        return self.ask(
            f"change {self.ticket}",
            script=[{"change": change}, {"answer": "I can't change that."}],
        )[0]

    def test_a_change_waits_for_yes_and_shows_every_value(self):
        reply = self.propose({"subject": "Printer is jammed"})
        self.assertIn("Printer is jammed (now: Printer)", reply["lines"][0])
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket, "subject"), "Printer"
        )
        self.assertFalse(self.calls)
        yes = reply["actions"][0]
        result = assistant.press(self.dev, "Web", yes["verb"], yes["data"])
        self.assertEqual(self.calls[0][:2], (self.dev, "update_document"))
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket, "subject"),
            "Printer is jammed",
        )
        self.assertIn("Done.", result["card"]["lines"])

    def test_refused_when_the_record_changed_in_between(self):
        reply = self.propose({"subject": "Printer is jammed"})
        frappe.db.set_value("HD Ticket", self.ticket, "subject", "Other")
        frappe.db.set_value(
            "HD Ticket",
            self.ticket,
            "modified",
            "2026-01-01 00:00:00",
            update_modified=False,
        )
        yes = reply["actions"][0]
        result = assistant.press(self.dev, "Web", yes["verb"], yes["data"])
        self.assertIn("in the meantime", result["replies"][0]["lines"][0])
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket, "subject"), "Other"
        )

    def test_what_can_not_be_proposed(self):
        for values, arguments, why in (
            ({}, {}, "must hold the fields"),
            ({"nonsense": 1}, {}, "has no field nonsense"),
            ({"subject": "x" * 700}, {}, "too long"),
            ({"subject": "x"}, {"name": "none"}, "there is no HD Ticket"),
            ({"state": "Closed"}, {"doctype": "HDS Copilot Run"}, "own records"),
        ):
            reply = self.propose(values, **arguments)
            self.assertFalse(reply["actions"], why)
            self.assertIn(why, self.prompts[-1][1])

    def test_no_changes_when_the_app_only_reads(self):
        self.allow_write = 0
        reply = self.propose({"subject": "x"})
        self.assertFalse(reply["actions"])
        self.assertNotIn('"change"', self.prompts[0][0])
        with self.assertRaises(frappe.ValidationError):
            lookup.apply(self.dev, {"tool": "update_document", "arguments": {}})


class TestOtherChanges(LookupCase):
    """Everything else the app can change (submit, cancel, delete, an action), behind Yes."""

    def propose(self, tool, **arguments):
        change = {"change": {"tool": tool, "arguments": arguments}}
        return self.ask("do it", script=[change, {"answer": "I can't."}])[0]

    def press_yes(self, reply):
        yes = reply["actions"][0]
        return assistant.press(self.dev, "Web", yes["verb"], yes["data"])

    def test_the_other_changing_tools_are_offered_not_run(self):
        self.ask("hi", script=[{"answer": "Hello."}])
        system = self.prompts[0][0]
        self.assertIn("- submit_document:", system)
        self.assertNotIn("- save_rows:", system)
        self.allow_write = 0
        self.ask("hello", script=[{"answer": "Hello."}])
        self.assertNotIn("- submit_document:", self.prompts[-1][0])

    def test_a_submit_waits_for_yes(self):
        ticket = make_ticket(subject="Printer", customer=self.customer).name
        reply = self.propose("submit_document", doctype="HD Ticket", name=str(ticket))
        self.assertIn(f"Name: {ticket}", reply["lines"])
        self.assertFalse(self.calls)
        self.press_yes(reply)
        self.assertEqual(
            self.calls,
            [
                (
                    self.dev,
                    "submit_document",
                    {"doctype": "HD Ticket", "name": str(ticket)},
                )
            ],
        )

    def test_not_when_the_record_changed_in_between(self):
        ticket = make_ticket(subject="Printer", customer=self.customer).name
        reply = self.propose("delete_document", doctype="HD Ticket", name=str(ticket))
        self.assertIn("This can't be undone.", reply["lines"])
        frappe.db.set_value(
            "HD Ticket",
            ticket,
            "modified",
            "2026-01-01 00:00:00",
            update_modified=False,
        )
        result = self.press_yes(reply)
        self.assertFalse(self.calls)
        self.assertIn("in the meantime", result["replies"][0]["lines"][0])

    def test_what_is_refused(self):
        for tool, arguments, why in (
            ("save_rows", {"doctype": "HD Ticket"}, "no such tool"),
            ("submit_document", {"doctype": "HD Ticket", "x": "1"}, "unknown"),
            ("submit_document", {"name": "1"}, "missing"),
            (
                "submit_document",
                {"doctype": "HD Ticket", "name": "none"},
                "there is no",
            ),
            ("delete_document", {"doctype": "HDS Copilot Run"}, "own records"),
            (
                "run_action",
                {"doctype": "ToDo", "method": "helpdesk.copilot.approvals.decide"},
                "own records",
            ),
        ):
            reply = self.propose(tool, **arguments)
            self.assertFalse(reply["actions"], why)
            self.assertIn(why, self.prompts[-1][1])


class TestVoice(LookupCase):
    def hear(self, content, **kw):
        frappe.set_user(self.dev)
        frappe.local.uploaded_file = content
        self.addCleanup(setattr, frappe.local, "uploaded_file", None)
        with patch("helpdesk.ai_engine.transcribe", **kw) as heard:
            return copilot_chat.transcribe(), heard

    def test_a_recording_becomes_text(self):
        answer, heard = self.hear(b"sound", return_value={"text": "എത്ര ticket?"})
        self.assertEqual(answer, {"text": "എത്ര ticket?"})
        self.assertEqual(heard.call_args.args, (b"sound", "voice.webm"))
        _answer, heard = self.hear(b"\0\0\0 ftypmp42", return_value={"text": "x"})
        self.assertEqual(heard.call_args.args[1], "voice.mp4")

    def test_what_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            self.hear(b"x" * (copilot_chat.MAX_VOICE_BYTES + 1))
        with self.assertRaises(frappe.ValidationError):
            self.hear(b"sound", return_value=None)


class TestNewTask(LookupCase):
    def setUp(self):
        super().setUp()
        self.mate = create_agent("chat.mate@example.com").name
        self.project = make_project(
            "Copilot servers",
            members=[(self.dev, "Developer"), (self.mate, "Developer")],
        ).name

    def change(self, assign_to=None, **values):
        values = {
            "subject": "Remove the old servers",
            "project": self.project,
            "exp_end_date": "2027-01-02",
            **values,
        }
        return {
            "change": {
                "tool": "create_document",
                "arguments": {
                    "doctype": "Task",
                    "values": {k: v for k, v in values.items() if v},
                    "assign_to": assign_to or self.mate,
                },
            }
        }

    def refused(self, change, why):
        before = frappe.db.count("Task")
        reply = self.ask("make a task", script=[change, {"answer": "Which one?"}])[0]
        self.assertFalse(reply["actions"], why)
        self.assertIn(why, self.prompts[-1][1])
        self.assertEqual(frappe.db.count("Task"), before)

    def press_yes(self, reply):
        yes = reply["actions"][0]
        return assistant.press(self.dev, "Web", yes["verb"], yes["data"])

    def test_a_task_with_a_long_text_is_made_and_given(self):
        text = "Stop <server name> first.\n" + "Check the backup. " * 150 + "The end."
        reply = self.ask("make a task", script=[self.change(description=text)])[0]
        self.assertIn(self.mate, reply["lines"][0])
        self.assertTrue(any(text in line for line in reply["lines"]))
        self.assertFalse(self.calls)

        self.press_yes(reply)

        # the person isn't a field of the record, so the app's tool never sees it
        self.assertNotIn("assign_to", self.calls[0][2])
        task = frappe.get_last_doc("Task", {"project": self.project})
        self.assertIn(self.mate, task.get("_assign") or "")
        self.assertIn("The end.", task.description)
        self.assertIn("&lt;server name&gt;", task.description)
        self.assertIn("<br>", task.description)

    def test_what_is_missing_goes_back_to_be_asked(self):
        self.refused(self.change(project=None), "needs its project")
        self.refused(self.change(exp_end_date=None), "due date or an estimate")
        self.refused(self.change("nobody@example.com"), "not an active agent")
        self.refused(self.change(_assign=self.mate), "use assign_to")
        self.refused(self.change(description="x" * 7000), "too long")

    def test_checked_again_at_yes_before_anything_is_made(self):
        reply = self.ask("make a task", script=[self.change()])[0]
        frappe.db.set_value("HD Agent", self.mate, "is_active", 0)
        before = frappe.db.count("Task")
        self.press_yes(reply)
        self.assertFalse(self.calls)
        self.assertEqual(frappe.db.count("Task"), before)

    def test_a_follow_up_still_has_the_whole_first_message(self):
        text = "Make this a task: " + "remove the servers " * 100 + "LAST WORDS"
        self.ask(text, script=[{"answer": "Which project?"}])
        self.ask("the servers project", script=[{"answer": "ok"}])
        self.assertIn("LAST WORDS", self.prompts[-1][1])


class TestRating(LookupCase):
    def test_thumbs_are_kept_on_ones_own_answers_only(self):
        self.ask("hi", script=[{"answer": "Hello."}])
        name = assistant.history(self.dev, "Web")[-1]["name"]
        frappe.set_user(self.dev)
        copilot_chat.rate(name, "Wrong", "Wrong facts")
        row = frappe.db.get_value(
            assistant.MESSAGE, name, ["rating", "rating_note"], as_dict=True
        )
        self.assertEqual((row.rating, row.rating_note), ("Wrong", "Wrong facts"))
        self.assertEqual(assistant.history(self.dev, "Web")[-1]["rating"], "Wrong")
        copilot_chat.rate(name, "")
        self.assertFalse(frappe.db.get_value(assistant.MESSAGE, name, "rating_note"))
        self.assertRaises(frappe.ValidationError, copilot_chat.rate, name, "Great")
        frappe.set_user("Administrator")
        other = create_agent("chat.other@example.com").name
        frappe.set_user(other)
        self.assertRaises(frappe.PermissionError, copilot_chat.rate, name, "Good")
