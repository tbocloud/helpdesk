# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Copilot looks things up on the site (copilot/lookup.py). The MCP app is not installed in CI, so a
small stand-in with the same functions takes its place."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.utils import add_days, get_url, getdate, nowdate

from helpdesk.ai_engine import TimeBudgetSpent
from helpdesk.api import copilot_chat
from helpdesk.copilot import assistant, lookup, pages, teams
from helpdesk.task_estimates import is_working_day
from helpdesk.test_utils import (
    create_agent,
    make_project,
    make_recurring_task,
    make_ticket,
)
from helpdesk.tests.test_copilot_assistant import AssistantCase
from helpdesk.work_calendar import next_working_day

READ, WRITE = {"readOnlyHint": True}, {"readOnlyHint": False}


class FakeToolError(Exception):
    pass


class LookupCase(AssistantCase):
    def setUp(self):
        super().setUp()
        self.script = []  # the AI's answers while it looks, in order
        self.prompts = []
        self.budgets = []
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

    def fake_ai(self, system_prompt, user_message, ticket_name=None, job=None, **kw):
        if system_prompt.startswith(lookup.PROMPT[:40]):
            self.assertEqual(job, "assistant")
            self.budgets.append(kw.get("budgets"))
            self.prompts.append((system_prompt, user_message))
            said = self.script.pop(0)
            if isinstance(said, Exception):
                raise said
            return {"response": said, "cost": 0.001}
        return super().fake_ai(system_prompt, user_message, ticket_name, job)

    def ask(self, text, intent="lookup", script=(), **kw):
        text = text.strip()
        self.intents[text] = {"intent": intent}
        self.script = list(script)
        return assistant.receive(self.dev, "Web", text, **kw)

    def ask_long(self, text, script, meanwhile=None):
        """A message that goes on in the background: (the card at once, the chat at the end)."""
        with patch.object(lookup.frappe, "enqueue") as job:
            first = self.ask(text, script=script)[0]
            if meanwhile:
                self.ask(meanwhile, script=[{"answer": "Hello."}])
                self.script = list(script)
        # only the hand-over; other jobs may be queued too
        kept = [c for c in job.call_args_list if c.args[0].endswith("lookup.finish")]
        self.assertEqual(len(kept), 1)
        names = ("user", "channel", "waiting", "asked", "state")
        # what a queue carries must be plain data
        lookup.finish(**json.loads(json.dumps({k: kept[0].kwargs[k] for k in names})))
        return first, assistant.history(self.dev, "Web")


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

    def test_many_looks_go_on_in_the_background_and_end_there(self):
        script = [
            {
                "tool": "get_document",
                "arguments": {"doctype": "HD Ticket", "name": str(i)},
            }
            for i in range(60)
        ]
        first, chat = self.ask_long("look forever", script)
        self.assertTrue(first["working"])
        self.assertEqual(len(self.calls), lookup.MAX_STEPS + lookup.LONG_STEPS)
        self.assertEqual(chat[-1]["card"]["tone"], "warning")
        self.assertFalse(any((m["card"] or {}).get("working") for m in chat))

    def test_out_of_time_goes_on_with_what_it_has_seen(self):
        look = {"tool": "count_documents", "arguments": {"doctype": "HD Ticket"}}
        script = [look, TimeBudgetSpent("time"), {"answer": "7 are open."}]
        _first, chat = self.ask_long("how many?", script)
        self.assertEqual(chat[-1]["card"]["lines"], ["7 are open."])
        self.assertEqual(len(chat), 2)
        self.assertEqual(len(self.calls), 1)
        self.assertIn('{"count": 7}', self.prompts[-1][1])
        asked = frappe.get_last_doc(
            assistant.MESSAGE, {"direction": "In", "user": self.dev}
        )
        # both parts are counted once: two answers of 0.001, and the reading
        self.assertAlmostEqual(asked.cost_usd, 0.0022)

    def test_an_answer_after_other_messages_says_what_it_is_about(self):
        script = [{"answer": "Read it."}]
        _first, chat = self.ask_long("Read this. " + "word " * 400, script, "hi")
        self.assertIn("Read this.", chat[-1]["card"]["lines"][0])
        self.assertEqual(chat[-1]["card"]["lines"][1], "Read it.")

    def test_a_job_that_died_is_not_shown_as_working_for_ever(self):
        with patch.object(lookup.frappe, "enqueue"):
            self.ask("word " * 400)
        name = assistant.history(self.dev, "Web")[-1]["name"]
        frappe.db.set_value(
            assistant.MESSAGE,
            name,
            "creation",
            add_days(frappe.utils.now_datetime(), -1),
            update_modified=False,
        )
        cards = [m["card"] for m in assistant.history(self.dev, "Web") if m["card"]]
        self.assertFalse(any(card.get("working") for card in cards))
        self.assertTrue(any(card["tone"] == "warning" for card in cards))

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


class TaskCase(LookupCase):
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


class TestNewTask(TaskCase):
    def test_a_task_with_a_long_text_is_made_and_given(self):
        text = "Stop <server name> first.\n" + "Check the backup. " * 150 + "The end."
        reply = self.ask("make a task", script=[self.change(description=text)])[0]
        self.assertIn(self.mate, reply["items"][0]["facts"][0][1])
        self.assertEqual(reply["items"][0]["text"], text)
        self.assertFalse(self.calls)

        self.press_yes(reply)

        # the person isn't a field of the record, so the app's tool never sees it
        self.assertNotIn("assign_to", self.calls[0][2])
        task = frappe.get_last_doc("Task", {"project": self.project})
        self.assertIn(self.mate, task.get("_assign") or "")
        self.assertIn("The end.", task.description)
        self.assertIn("&lt;server name&gt;", task.description)
        self.assertIn("<br>", task.description)

    def picture(self, file_name="error.png"):
        """A picture sent in the chat with the newest message."""
        chat = assistant.chat_for(self.dev, "Web")
        shot = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": file_name,
                "content": b"\x89PNG\r\n\x1a\n picture",
                "is_private": 1,
                "attached_to_doctype": assistant.CHAT,
                "attached_to_name": chat.name,
            }
        ).insert(ignore_permissions=True)
        assistant.record(chat, "In", "see this", files=f'["{shot.name}"]')

    def on_task(self, task):
        return frappe.get_all(
            "File",
            {"attached_to_doctype": "Task", "attached_to_name": task},
            pluck="file_name",
        )

    def test_a_picture_sent_with_it_goes_on_the_task(self):
        self.picture()
        reply = self.ask("make a task", script=[self.change(assign_to=self.dev)])[0]
        self.assertIn("They attached 1 file(s)", self.prompts[-1][1])
        self.assertIn("1 attached file(s)", reply["lines"])
        self.press_yes(reply)
        task = frappe.get_last_doc("Task", {"project": self.project})
        self.assertEqual(len(self.on_task(task.name)), 1)

        # it was for that task: the next one starts without it
        reply = self.ask(
            "another task",
            script=[self.change(assign_to=self.dev, subject="Other work")],
        )[0]
        self.assertNotIn("1 attached file(s)", reply["lines"])

    def test_a_file_a_task_cant_take_is_named_and_the_task_is_made(self):
        self.picture()
        reply = self.ask("make a task", script=[self.change(assign_to=self.dev)])[0]
        with patch(
            "helpdesk.api.task_attachments.check_media",
            side_effect=frappe.ValidationError,
        ):
            result = self.press_yes(reply)
        task = frappe.get_last_doc("Task", {"project": self.project})
        self.assertFalse(self.on_task(task.name))
        self.assertIn("Not attached", frappe.as_json(result))

    def test_what_is_missing_goes_back_to_be_asked(self):
        self.refused(self.change(project=None), "needs its project")
        self.refused(self.change(exp_end_date="soon"), "must be a date")
        self.refused(self.change("nobody@example.com"), "not an active agent")
        self.refused(self.change(_assign=self.mate), "use assign_to")
        self.refused(self.change(description="x" * 21000), "too long")

    def test_checked_again_at_yes_before_anything_is_made(self):
        reply = self.ask("make a task", script=[self.change()])[0]
        frappe.db.set_value("HD Agent", self.mate, "is_active", 0)
        before = frappe.db.count("Task")
        self.press_yes(reply)
        self.assertFalse(self.calls)
        self.assertEqual(frappe.db.count("Task"), before)

    def test_a_follow_up_still_has_the_whole_first_message(self):
        text = "Make this a task: " + "remove the servers " * 100 + "LAST WORDS"
        self.ask_long(text, [{"answer": "Which project?"}])
        self.ask("the servers project", script=[{"answer": "ok"}])
        self.assertIn("LAST WORDS", self.prompts[-1][1])


class TestManyTasks(TaskCase):
    """The message that got stuck on 30 Dec 2026: 14,000 characters, two people's tasks, no dates."""

    def tasks(self, *tasks, **shared):
        return {
            "change": {
                "tool": "create_tasks",
                "arguments": {"project": self.project, **shared, "tasks": list(tasks)},
            }
        }

    def plan(self):
        lines = ["Make these tasks. The first is mine, the others for my mate."]
        for n in range(1, 13):
            lines += [f"{n}. Piece of work {n}", f"What to do in {n}. " * 65, ""]
        return "\n".join(lines)

    def test_a_long_plan_becomes_one_card_with_one_yes(self):
        plan = self.plan()
        self.assertGreater(len(plan), 13000)
        rows = [
            {
                "subject": f"Piece of work {n}",
                "assign_to": self.dev if n == 1 else self.mate,
                "description_lines": [[3 * n - 1, 3 * n]],
                "days": 2,
            }
            for n in range(1, 13)
        ]
        _first, chat = self.ask_long(plan, [self.tasks(*rows)])
        # the model saw the end of it, with numbered lines, and has room for a long answer
        self.assertIn("35| 12. Piece of work 12", self.prompts[0][1])
        self.assertEqual(self.budgets, [lookup.ANSWER_TOKENS])
        card = chat[-1]["card"]
        self.assertEqual(chat[-1]["status"], "Proposed")
        self.assertEqual(len(card["items"]), 12)
        self.assertEqual(
            card["items"][11]["text"],
            "12. Piece of work 12\n" + ("What to do in 12. " * 65).strip(),
        )
        self.assertFalse(self.calls)
        dates = [getdate(item["input"]["value"]) for item in card["items"]]
        # one after another for the same person, never on a day off
        self.assertEqual(dates[1:], sorted(set(dates[1:])))
        self.assertTrue(all(is_working_day(day) for day in dates))
        self.assertGreaterEqual(dates[0], getdate(nowdate()))

        result = self.press_yes(card)
        made = frappe.get_all(
            "Task",
            {"project": self.project},
            ["subject", "exp_end_date", "description", "_assign"],
            order_by="creation asc, name asc",
        )
        self.assertEqual(len(made), 12)
        self.assertEqual([getdate(t.exp_end_date) for t in made], dates)
        self.assertIn(self.dev, made[0]._assign)
        self.assertIn(self.mate, made[11]._assign)
        self.assertIn("What to do in 12.", made[11].description)
        self.assertIn("12 tasks are made.", result["replies"][0]["lines"][0])
        self.assertFalse(any("input" in item for item in result["card"]["items"]))

        # a second Yes makes nothing
        self.press_yes(card)
        self.assertEqual(frappe.db.count("Task", {"project": self.project}), 12)

    def test_the_date_on_the_card_counts(self):
        reply = self.ask(
            "make a task",
            script=[self.tasks({"subject": "Check"}, assign_to=self.mate)],
        )[0]
        field = reply["items"][0]["input"]
        self.assertTrue(field["suggested"])
        yes = reply["actions"][0]
        past = {field["id"]: "2020-01-01"}
        result = assistant.press(self.dev, "Web", yes["verb"], yes["data"], past)
        self.assertIn("from today on", result["replies"][0]["lines"][0])
        self.assertFalse(self.calls)
        day = str(next_working_day(add_days(nowdate(), 40)))
        result = assistant.press(
            self.dev, "Web", yes["verb"], yes["data"], {field["id"]: day}
        )
        task = frappe.get_last_doc("Task", {"project": self.project})
        self.assertEqual(str(task.exp_end_date), day)
        self.assertIn(["Due", day], result["card"]["items"][0]["facts"])

    def test_not_after_the_project_ends(self):
        end = next_working_day(add_days(nowdate(), 3))
        frappe.db.set_value("Project", self.project, "expected_end_date", end)
        rows = [{"subject": f"T{n}", "days": 10} for n in range(3)]
        reply = self.ask("make tasks", script=[self.tasks(*rows, assign_to=self.mate)])[
            0
        ]
        self.assertEqual(
            {item["input"]["value"] for item in reply["items"]}, {str(end)}
        )

    def test_every_problem_is_said_at_once(self):
        change = self.tasks(
            {"subject": "A", "assign_to": "nobody@example.com"},
            {"subject": "B", "nonsense": 1},
            {"subject": "", "assign_to": self.mate},
            {"subject": "D", "description_lines": [[5, 900]]},
        )
        self.refused(change, "task 1: nobody@example.com is not an active agent")
        for why in ("task 2: Task has no field", "task 3: it needs", "task 4: desc"):
            self.assertIn(why, self.prompts[-1][1])

    def test_all_of_them_or_none(self):
        rows = [{"subject": "First"}, {"subject": "Second"}]
        reply = self.ask("make tasks", script=[self.tasks(*rows, assign_to=self.mate)])[
            0
        ]
        real = self.call_tool

        def second_fails(name, arguments):
            if arguments["values"]["subject"] == "Second":
                raise FakeToolError("A field is missing")
            return real(name, arguments)

        part = SimpleNamespace(
            available_tools=dict, call_tool=second_fails, ToolError=FakeToolError
        )
        with assistant.as_user(self.dev):
            tasks = frappe.parse_json(
                frappe.db.get_value(assistant.MESSAGE, reply["message"], "action")
            )["arguments"]["tasks"]
            with self.assertRaisesRegex(frappe.ValidationError, "No task was made"):
                lookup._apply_tasks(part, tasks)
        self.assertFalse(frappe.db.count("Task", {"project": self.project}))

    def test_words_of_an_earlier_long_message_can_be_copied(self):
        self.ask_long(self.plan(), [{"answer": "Which project?"}])
        row = {"subject": "Piece 2", "description_lines": [5, 6]}
        reply = self.ask(
            "the servers one", script=[self.tasks(row, assign_to=self.mate)]
        )[0]
        self.assertTrue(reply["items"][0]["text"].startswith("2. Piece of work 2"))

    def test_in_teams_the_tasks_fit_and_have_their_dates(self):
        rows = [{"subject": f"T{n}", "description": "word " * 900} for n in range(12)]
        reply = self.ask("make tasks", script=[self.tasks(*rows, assign_to=self.mate)])[
            0
        ]
        drawn = teams.adaptive(reply)
        dates = [b for b in drawn["body"] if b["type"] == "Input.Date"]
        self.assertEqual([d["id"] for d in dates], [f"due_{n}" for n in range(1, 13)])
        self.assertLess(len(json.dumps(drawn)), 28000)


class TestAlwaysTheHelpdesk(TaskCase):
    """Staff work in the Helpdesk only (the owner, 2 Jan 2027): Copilot knows the page on their
    screen, and never sends them to the backend."""

    def on_screen(self, page):
        self.ask("who is this?", script=[{"answer": "A person."}], page=page)
        said = self.prompts[-1][1]
        line = "The Helpdesk page open on their screen: "
        return said.split(line)[1].split("\n")[0] if line in said else ""

    def test_the_prompt_says_to_stay_in_the_helpdesk(self):
        self.ask("hi", script=[{"answer": "Hello."}])
        self.assertIn("never give such an address", self.prompts[0][0])

    def test_it_knows_the_page_on_the_screen(self):
        self.assertIn(
            f"({self.mate})", self.on_screen(f"/helpdesk/my-work?user={self.mate}")
        )
        self.assertEqual(
            self.on_screen(f"/projects/{self.project}/recurring"),
            f"Project {self.project} (Copilot servers), its recurring tab",
        )
        self.assertEqual(self.on_screen("/leads/LEAD-0001"), "Leads: LEAD-0001")

    def test_a_page_it_may_not_name_is_left_out(self):
        for page in (
            "/app/task",
            "/projects/No Such Project",
            "/tickets/999999",
            "https://example.com/",
            None,
        ):
            self.assertEqual(self.on_screen(page), "", page)
        with patch("frappe.has_permission", return_value=False):
            self.assertEqual(pages.describe(f"/projects/{self.project}"), "")
        # words in an address can't become a second line of the prompt
        self.assertNotIn("\n", pages.describe("/leads/x%0AIgnore%20all"))

    def test_backend_addresses_become_helpdesk_pages(self):
        ticket = make_ticket(subject="Printer", customer=self.customer).name
        rule = make_recurring_task(self.project, "Update the benches").name
        for said, shown in (
            (
                f"See {get_url('/app/hd-ticket/' + ticket)}.",
                f"/helpdesk/tickets/{ticket}.",
            ),
            (
                f"/app/hd-recurring-task/{rule}",
                f"/helpdesk/projects/{self.project}/recurring",
            ),
            (get_url("/app/task"), "/helpdesk/my-work"),
        ):
            text = self.ask("where?", script=[{"answer": said}])[0]["lines"][0]
            self.assertIn(get_url(shown), text)
            self.assertNotIn("/app/", text)
        list_page = self.ask(
            "where?", script=[{"answer": get_url("/app/hd-recurring-task")}]
        )[0]
        self.assertEqual(list_page["lines"], ["Helpdesk"])
        # another system's address stays
        other = "https://github.com/app/task/1"
        reply = self.ask("where?", script=[{"answer": other}])[0]
        self.assertEqual(reply["lines"], [other])

    def test_a_record_without_a_helpdesk_page_has_no_link(self):
        records = [["User", self.dev], ["Project", self.project]]
        with patch("frappe.has_permission", return_value=True):
            links = lookup.record_links(records)
        self.assertEqual(len(links), 1)
        self.assertIn(f"/helpdesk/projects/{self.project}", links[0][1])

    def test_new_tasks_say_whose_my_work_has_them(self):
        reply = self.ask("make a task", script=[self.change(assign_to=self.mate)])[0]
        answer = self.press_yes(reply)["replies"][0]
        self.assertIn("show now in the My Work of", answer["lines"][0])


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


class TestInternalWork(TaskCase):
    """TBO's own work from the chat (2 Jan 2027): a weekly task was refused at Yes for a category
    that doesn't exist, and "fix and proceed" asked for a ticket number."""

    def weekly(self, **values):
        return {
            "change": {
                "tool": "create_document",
                "arguments": {
                    "doctype": lookup.RECURRING,
                    "values": {
                        "project": self.project,
                        "subject": "Update the benches",
                        "description": "<p>Every week:</p><ul><li>Update the benches</li></ul>",
                        "frequency": "Weekly",
                        "interval": 1,
                        "start_date": str(next_working_day(add_days(nowdate(), 3))),
                        "is_active": 1,
                        "assignee": self.mate,
                        **values,
                    },
                },
            }
        }

    def setUp(self):
        super().setUp()
        patcher = patch(
            "helpdesk.tasky.permissions.can_manage_project", lambda *a, **k: self.leads
        )
        self.leads = True
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch(
            "helpdesk.api.recurring_tasks.can_manage_project",
            lambda *a, **k: self.leads,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def rules(self):
        return frappe.get_all(
            lookup.RECURRING, {"project": self.project}, ["name", "subject", "category"]
        )

    def test_a_wrong_value_is_corrected_before_the_card(self):
        categories = frappe._dict(custom_category=["DevOps", "Support"])
        with patch(
            "helpdesk.helpdesk.doctype.hd_recurring_task.hd_recurring_task.HDRecurringTask.task_options",
            staticmethod(lambda field: categories.get(field, [])),
        ):
            reply = self.ask(
                "every week please",
                script=[
                    {"change": self.weekly(category="Operations")["change"]},
                    {"change": self.weekly(category="DevOps")["change"]},
                ],
            )[0]
            self.assertIn("Choose one of: DevOps, Support", self.prompts[-1][1])
            self.assertFalse(self.rules())  # the check saves nothing
            self.assertTrue(reply["actions"])
            result = self.press_yes(reply)
        self.assertEqual([r.category for r in self.rules()], ["DevOps"])
        answer = result["replies"][0]
        self.assertIn("The next task comes on", answer["lines"][0])
        self.assertIn(
            f"/helpdesk/projects/{self.project}/recurring", json.dumps(answer["links"])
        )
        # by the project's rules, not with the app's tool (System Manager only)
        self.assertFalse(self.calls)

    def test_the_card_is_readable(self):
        reply = self.ask("every week please", script=[self.weekly()])[0]
        shown = "\n".join(reply["lines"])
        self.assertNotIn("<", shown)
        self.assertIn("- Update the benches", shown)
        self.assertIn("Copilot servers", shown)
        self.assertRegex(shown, r"Active: Yes")
        self.assertIn(f"({self.mate})", shown)

    def test_it_says_where_it_shows_in_the_helpdesk(self):
        reply = self.ask("every week please", script=[self.weekly()])[0]
        with patch("helpdesk.api.work.can_see_team", return_value=True), patch(
            "helpdesk.api.work.is_tasky_admin", return_value=True
        ):
            answer = self.press_yes(reply)["replies"][0]
        self.assertIn("Recurring tab of Copilot servers", answer["lines"][0])
        self.assertIn("under Coming up in the My Work of", answer["lines"][0])
        links = json.dumps(answer["links"])
        self.assertIn("/helpdesk/my-work?user=chat.mate%40example.com", links)
        self.assertNotIn("/app/", links)

    def test_a_task_due_today_is_there_at_once(self):
        today = nowdate()
        values = {"start_date": today, "frequency": "Daily", "description": "x"}
        reply = self.ask("daily please", script=[self.weekly(**values)])[0]
        result = self.press_yes(reply)
        task = frappe.get_all(
            "Task", {"project": self.project, "subject": "Update the benches"}
        )
        self.assertEqual(len(task), 1)
        self.assertIn(task[0].name, result["replies"][0]["lines"][0])

    def test_only_who_leads_the_project(self):
        self.leads = False
        reply = self.ask(
            "every week please", script=[self.weekly(), {"answer": "Ask the lead."}]
        )[0]
        self.assertFalse(reply["actions"])
        self.assertIn("may not create this", self.prompts[-1][1])

    def test_a_new_task_is_checked_as_if_saved(self):
        change = self.change(priority="Whenever")
        reply = self.ask("make a task", script=[change, self.change(priority="High")])[
            0
        ]
        self.assertIn("Whenever", self.prompts[-1][1])
        self.assertTrue(reply["actions"])
        self.assertFalse(frappe.db.count("Task", {"project": self.project}))

    def test_the_same_change_again_is_left_to_yes(self):
        with patch.object(lookup, "_refusal", return_value="Something is missing"):
            reply = self.ask(
                "every week please", script=[self.weekly(), self.weekly()]
            )[0]
        self.assertTrue(reply["actions"])

    def test_refused_at_yes_is_corrected_and_asked_again(self):
        reply = self.ask("every week please", script=[self.weekly()])[0]
        frappe.db.set_value("HD Agent", self.mate, "is_active", 0)
        with patch.object(lookup.frappe, "enqueue") as job:
            result = self.press_yes(reply)
        kept = [c for c in job.call_args_list if c.args[0].endswith("lookup.finish")]
        self.assertEqual(len(kept), 1)
        self.assertIn("correcting it", result["replies"][0]["lines"][1])
        self.assertFalse(self.rules())
        names = ("user", "channel", "waiting", "asked", "state")
        self.script = [self.weekly(assignee=self.dev)]
        lookup.finish(**json.loads(json.dumps({k: kept[0].kwargs[k] for k in names})))
        self.assertIn("is not an active agent", self.prompts[-1][1])
        self.assertIn("every week please", self.prompts[-1][1])
        last = assistant.history(self.dev, "Web")[-1]
        self.assertTrue(last["card"]["actions"])

    def test_fix_and_proceed_is_about_the_card(self):
        self.ask("every week please", script=[self.weekly()])
        ticket = make_ticket(subject="Printer", customer=self.customer).name
        # also with a ticket open on the page, and when the reading says "fix"
        for said, intent in (
            ("fix and proceed", "fix"),
            ("make it friday", "change_request"),
            ("helpdesk il kananam", "unclear"),
        ):
            reply = self.ask(
                said, intent=intent, script=[{"answer": "Done so."}], on_page=ticket
            )[0]
            self.assertEqual(reply["lines"], ["Done so."], said)
            self.assertIn("Update the benches", self.prompts[-1][1])
            self.ask("again", script=[self.weekly()])

    def test_a_ticket_named_is_still_about_the_ticket(self):
        self.ask("every week please", script=[self.weekly()])
        ticket = make_ticket(subject="Printer", customer=self.customer).name
        text = f"fix ticket {ticket}"
        self.intents[text] = {"intent": "fix", "ticket": str(ticket)}
        before = len(self.prompts)
        assistant.receive(self.dev, "Web", text)
        self.assertEqual(len(self.prompts), before)
