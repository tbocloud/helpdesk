# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Needs me (docs/needs-me.md): what waits for a person, once each and late first; who watches the
chats nobody has; and the news, which can be cleared without losing anything to do."""

from datetime import timedelta

import frappe
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from helpdesk import chat_watch
from helpdesk.api import messages_waiting
from helpdesk.api import needs_me as api
from helpdesk.test_utils import (
    make_assigned_ticket,
    make_assignment,
    make_hd_leave,
    make_project,
    make_task,
    make_ticket,
)
from helpdesk.tests.test_inbox_purposes import agent
from helpdesk.tests.test_messages_late import CONVERSATION, LateCase
from helpdesk.tests.test_messages_notices import APPLYING

NOTIFICATION = "HD Notification"


class NeedsMeCase(LateCase):
    def setUp(self):
        super().setUp()
        self.watcher = self.manager("nm-watcher@example.com", "Wafa")
        self.deputy = self.manager("nm-deputy@example.com", "Dev")
        frappe.db.delete(
            NOTIFICATION, {"user_to": ["in", [self.hr, self.watcher, self.deputy]]}
        )

    def manager(self, email: str, name: str) -> str:
        user = agent(email, name, "Manager")
        frappe.get_doc("User", user).add_roles("Agent Manager")
        return user

    def waits(self, minutes: int, **values):
        self.wrote(now_datetime() - timedelta(minutes=minutes), **values)

    def page(self, user: str) -> dict:
        frappe.set_user(user)
        try:
            return api.get_needs_me()
        finally:
            frappe.set_user("Administrator")

    def chat(self, user: str) -> dict | None:
        """This test's chat on `user`'s list."""
        name = self.row().name
        found = [i for i in self.page(user)["items"] if name in i["about"]]
        self.assertLessEqual(len(found), 1)
        return found[0] if found else None

    def item(self, user: str, name: str) -> dict | None:
        return next((i for i in self.page(user)["items"] if i["name"] == name), None)

    def notice(self, user: str, message: str, **values) -> str:
        doc = frappe.get_doc(
            {
                "doctype": NOTIFICATION,
                "user_from": "Administrator",
                "user_to": user,
                "notification_type": "Reminder",
                "message": message,
                **values,
            }
        )
        doc.flags.skip_delivery = doc.flags.ignore_links = True
        return doc.insert(ignore_permissions=True).name


class TestChats(NeedsMeCase):
    def setUp(self):
        super().setUp()
        # the office never closes here: the page reads the real clock
        self.patch("back_at", lambda settings, moment=None: moment)

    def test_a_chat_is_on_its_persons_list_once_and_late_after_the_target(self):
        self.waits(10)
        item = self.chat(self.hr)
        self.assertFalse(item["late"] or item["free"])
        self.assertEqual([h["user"] for h in item["holders"]], [self.hr])
        self.waits(31)
        self.assertTrue(self.chat(self.hr)["late"])
        # nobody else's
        self.assertIsNone(self.chat(self.watcher))

    def test_answered_it_is_gone(self):
        self.waits(10)
        self.wrote(now_datetime(), waiting_on="Customer", waiting_since=None)
        self.assertIsNone(self.chat(self.hr))

    def test_nobodys_chat_is_the_watchers_and_can_be_taken_once(self):
        self.settings(chat_watcher=self.watcher, chat_deputy=self.deputy)
        self.waits(10)
        self.give_up_the_chat()
        item = self.chat(self.watcher)
        self.assertTrue(item["free"])
        # one person answers for it, not everyone
        self.assertIsNone(self.chat(self.deputy))
        self.assertIsNone(self.chat(self.hr))
        frappe.set_user(self.watcher)
        api.take("chat", self.row().name)
        frappe.set_user(self.deputy)
        with self.assertRaises(frappe.ValidationError):
            api.take("chat", self.row().name)
        frappe.set_user("Administrator")
        self.assertEqual(self.assignees(), [self.watcher])

    def test_without_a_watcher_its_team_sees_it(self):
        self.waits(10)
        self.give_up_the_chat()
        self.assertTrue(self.chat(self.hr)["free"])

    def test_the_lead_has_it_once_it_waited_that_long(self):
        self.settings(late_person=self.deputy, late_person_minutes=120)
        self.waits(100)
        self.assertIsNone(self.chat(self.deputy))
        self.waits(121)
        self.assertTrue(self.chat(self.deputy)["told"])


class TestWatcher(NeedsMeCase):
    def test_the_deputy_watches_on_leave_days(self):
        self.settings(chat_watcher=self.watcher, chat_deputy=self.deputy)
        self.assertEqual(chat_watch.watcher(), self.watcher)
        make_hd_leave(self.watcher, nowdate(), nowdate())
        self.assertEqual(chat_watch.watcher(), self.deputy)
        make_hd_leave(self.deputy, nowdate(), nowdate())
        self.assertEqual(chat_watch.watcher(), "")

    def test_a_late_chat_nobody_has_is_told_to_the_watcher_then_the_lead(self):
        self.settings(
            chat_watcher=self.watcher,
            late_person=self.deputy,
            late_person_minutes=120,
        )
        self.give_up_the_chat()
        self.wrote(self.at("10:00"))
        self.assertEqual(self.told(self.at("10:30")), [self.watcher])
        self.assertEqual(self.told(self.at("12:00")), [self.deputy])

    def test_a_late_chat_someone_has_is_told_to_them(self):
        self.settings(chat_watcher=self.watcher)
        self.wrote(self.at("10:00"))
        self.assertEqual(self.told(self.at("10:30")), [self.hr])

    def test_a_chat_the_watcher_may_not_see_is_its_teams(self):
        outsider = agent("nm-outsider@example.com", "Omar", "Outside")
        frappe.db.set_value("HD Inbox Purpose", self.jobs, "team_only", 1)
        self.settings(chat_watcher=outsider)
        self.give_up_the_chat()
        self.wrote(self.at("10:00"))
        self.assertEqual(self.told(self.at("10:30")), [self.hr])

    def test_set_and_changed_by_those_who_may(self):
        save = messages_waiting.save_notices
        saved = save(60, self.deputy, 120, self.watcher, self.deputy, "09:30", "18:30")
        self.assertEqual(
            [saved[k] for k in ("watcher", "deputy", "today", "opens", "closes")],
            [self.watcher, self.deputy, self.watcher, "09:30", "18:30"],
        )
        # what isn't sent stays
        self.assertEqual(save(45, self.deputy, 120)["watcher"], self.watcher)
        self.assertEqual(save(45)["opens"], "09:30")
        for wrong in (
            (self.watcher, self.watcher),
            ("", self.deputy),
            ("Guest", ""),
            (self.watcher, "", "18:00", "09:00"),
            (self.watcher, "", "09:00", ""),
        ):
            with self.subTest(wrong=wrong):
                with self.assertRaises(frappe.ValidationError):
                    save(60, "", 0, *wrong)


class TestOtherWork(NeedsMeCase):
    def test_tickets_mine_and_for_the_watcher_nobodys(self):
        mine = make_assigned_ticket("Invoice has no QR code", self.hr)
        free = str(make_ticket("Cannot sign in").name)
        frappe.db.set_value(
            "HD Ticket", free, {"_assign": None, "status_category": "Open"}
        )
        frappe.db.set_value(
            "HD Ticket",
            mine,
            {
                "first_responded_on": None,
                "response_by": add_to_date(now_datetime(), hours=-1),
            },
        )
        self.settings(chat_watcher=self.watcher)
        self.assertTrue(self.item(self.hr, mine)["late"])
        self.assertIsNone(self.item(self.hr, free))
        self.assertIsNone(self.item(self.watcher, mine))
        self.assertTrue(self.item(self.watcher, free)["free"])
        # waits for the customer: nothing to do
        frappe.db.set_value("HD Ticket", mine, "status_category", "Paused")
        self.assertIsNone(self.item(self.hr, mine))

    def test_tasks_due_today_or_late_only(self):
        project = make_project("Needs Me - Rollout", members=[(self.hr, "Developer")])
        names = {}
        for day in (-2, 0, 3):
            names[day] = make_task(
                project.name, f"Task {day}", add_days(nowdate(), day)
            ).name
            # a due date on a day off moves when it is saved
            frappe.db.set_value(
                "Task", names[day], "exp_end_date", add_days(nowdate(), day)
            )
            make_assignment("Task", names[day], self.hr)
        self.assertTrue(self.item(self.hr, names[-2])["late"])
        self.assertFalse(self.item(self.hr, names[0])["late"])
        self.assertIsNone(self.item(self.hr, names[3]))

    def test_late_first_and_customers_before_tasks(self):
        rows = [
            api._item("task", "a", "", due="2026-12-01", late=True),
            api._item("chat", "b", "", since="2027-01-02 10:00:00"),
            api._item(
                "chat", "c", "", since="2026-12-20 10:00:00", late=True, over=True
            ),
            api._item(
                "chat", "d", "", since="2027-01-01 10:00:00", late=True, over=False
            ),
        ]
        self.assertEqual(
            [r["name"] for r in sorted(rows, key=api._order)], ["d", "c", "a", "b"]
        )


class TestNews(NeedsMeCase):
    def test_ten_notices_of_a_kind_are_one_row_and_are_cleared_at_once(self):
        for n in range(10):
            self.notice(
                self.hr,
                f"Push {n}\nmore",
                reference_doctype="HD GitHub Delivery",
                reference_name=f"D{n}",
            )
        self.notice(
            self.hr, "You are the champion", reference_doctype="HD Team Champion"
        )
        page = self.page(self.hr)
        groups = {g["kind"]: g for g in page["news"]}
        self.assertEqual(groups["HD GitHub Delivery"]["title"], "10 code changes")
        self.assertEqual(len(groups["HD GitHub Delivery"]["latest"]), api.EXAMPLES)
        self.assertEqual(groups["HD Team Champion"]["title"], "You are the champion")
        self.assertEqual(page["counts"]["news"], 11)
        frappe.set_user(self.hr)
        api.clear_news(
            groups["HD GitHub Delivery"]["newest"], kind="HD GitHub Delivery"
        )
        self.assertEqual(
            [g["kind"] for g in api.get_needs_me()["news"]], ["HD Team Champion"]
        )

    def test_clearing_keeps_mentions_others_notices_and_what_came_later(self):
        old = self.notice(self.hr, "Old")
        seen = frappe.db.get_value(NOTIFICATION, old, "creation")
        later = self.notice(self.hr, "Later")
        frappe.db.set_value(
            NOTIFICATION, later, "creation", add_to_date(seen, minutes=1)
        )
        others = self.notice(self.watcher, "Theirs")
        ticket = make_ticket("Named here").name
        mentions = [
            self.notice(
                self.hr,
                "<p>See this</p>",
                notification_type="Mention",
                reference_ticket=ticket,
            )
            for _ in range(2)
        ]
        # two mentions on a ticket are one thing to look at
        (item,) = [i for i in self.page(self.hr)["items"] if i["kind"] == "mention"]
        self.assertEqual(sorted(item["notices"]), sorted(mentions))
        self.assertEqual(item["detail"], "See this")
        frappe.set_user(self.hr)
        api.clear_news(str(seen))
        unread = frappe.get_all(
            NOTIFICATION,
            filters={"name": ["in", [old, later, others, *mentions]], "read": 0},
            pluck="name",
        )
        self.assertEqual(set(unread), {later, others, *mentions})

    def test_a_notice_about_something_to_do_is_not_news(self):
        self.patch("back_at", lambda settings, moment=None: moment)
        self.write(APPLYING, n=1)
        self.waits(40)
        name = self.row().name
        self.notice(
            self.hr,
            "Anita has waited 40 min",
            reference_doctype=CONVERSATION,
            reference_name=name,
        )
        page = self.page(self.hr)
        self.assertEqual(len([i for i in page["items"] if name in i["about"]]), 1)
        self.assertNotIn(CONVERSATION, [g["kind"] for g in page["news"]])
