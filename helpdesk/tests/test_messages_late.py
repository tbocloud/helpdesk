# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Late replies in Messages (docs/messages.md, "Late replies"): who is told, when, and how often;
and the order of the "To answer" list. The office is open 9:00 to 18:00 in these tests, on the
days a test says, and the clock is the test's own."""

from datetime import datetime, time, timedelta
from unittest.mock import patch

import frappe
from frappe.utils import add_days, get_datetime, getdate, nowdate

from helpdesk import ai_receptionist, inbox_purposes, messages_late
from helpdesk.api import messages as api
from helpdesk.test_utils import give_teams_chat
from helpdesk.tests.test_inbox_purposes import OFFICE_OPEN_REALLY, agent
from helpdesk.tests.test_messages_notices import APPLYING, NoticesCase

CONVERSATION = "HD Chat Conversation"


class LateCase(NoticesCase):
    def setUp(self):
        super().setUp()
        self.day = getdate(add_days(nowdate(), 10))
        self.days_off = set()
        # PurposesCase keeps the office always open; these tests need the real rule
        self.patch("office_open", OFFICE_OPEN_REALLY)
        self.patch("office_hours", self.hours)
        self.settings(response_target_minutes=30, closing_notice_hours=4)
        self.write(APPLYING)
        frappe.db.delete("HD Notification", {"reference_name": self.row().name})

    def patch(self, name, value):
        patcher = patch.object(ai_receptionist, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def hours(self, day, settings):
        return None if getdate(day) in self.days_off else (time(9), time(18))

    def at(self, clock: str, days=0) -> datetime:
        return get_datetime(f"{add_days(self.day, days)} {clock}")

    def wrote(self, when, **values):
        """The customer's message nobody answered came at `when`."""
        frappe.db.set_value(
            CONVERSATION,
            self.row().name,
            {
                "status": "Open",
                "waiting_on": "Us",
                "waiting_since": when,
                "customer_last_message_at": when,
                "window_closes_at": when + timedelta(hours=24),
                **values,
            },
        )

    def told(self, now) -> list[str]:
        """Who the check at `now` tells."""
        before = len(self.notices())
        messages_late.run(now)
        return [n.user_to for n in self.notices()[before:]]


class TestLate(LateCase):
    def test_the_person_with_the_chat_is_told_once_when_the_target_passes(self):
        self.wrote(self.at("10:00"))
        self.assertEqual(self.told(self.at("10:29")), [])
        self.assertEqual(self.told(self.at("10:30")), [self.hr])
        self.assertEqual(self.told(self.at("10:31")), [])
        (notice,) = self.notices()
        self.assertEqual(
            notice.message,
            "Anita Rao has waited 30 min for a reply on WhatsApp. "
            "The reply window closes in 23 h.",
        )
        self.assertNothingOfTheirs(notice.message)
        self.assertNotIn(self.jobs, notice.message)

    def test_a_new_wait_is_told_again(self):
        self.wrote(self.at("10:00"))
        self.told(self.at("10:30"))
        self.wrote(self.at("12:00"))
        self.assertEqual(self.told(self.at("12:30")), [self.hr])

    def test_answered_tells_nobody(self):
        self.wrote(self.at("10:00"), waiting_since=None)
        self.assertEqual(self.told(self.at("11:00")), [])

    def test_the_ais_chat_and_spam_tell_nobody(self):
        self.wrote(self.at("10:00"), status="Pending")
        self.assertEqual(self.told(self.at("11:00")), [])
        self.wrote(self.at("10:00"), spam=1)
        self.assertEqual(self.told(self.at("11:00")), [])

    def test_a_message_at_night_counts_from_the_opening(self):
        self.wrote(self.at("22:00"))
        self.assertEqual(self.told(self.at("22:40")), [])
        self.assertEqual(self.told(self.at("09:10", days=1)), [])
        self.assertEqual(self.told(self.at("09:30", days=1)), [self.hr])

    def test_switching_it_on_tells_nobody_of_old_chats(self):
        self.wrote(self.at("10:00", days=-3))
        self.assertEqual(self.told(self.at("11:00")), [])
        # a channel without a window neither
        self.wrote(
            self.at("10:00", days=-3),
            channel="Channel::WebWidget",
            window_closes_at=None,
        )
        self.assertEqual(self.told(self.at("11:00")), [])

    def test_off_until_the_settings_say_so(self):
        self.settings(response_target_minutes=0, closing_notice_hours=0)
        self.wrote(self.at("10:00"))
        self.assertEqual(self.told(self.at("17:00")), [])


class TestClosing(LateCase):
    def setUp(self):
        super().setUp()
        self.settings(response_target_minutes=0, closing_notice_hours=4)

    def test_the_person_to_tell_when_late_is_told_too(self):
        head = agent(f"head-{self.cid}@example.com", "Hema", "Lead")
        give_teams_chat(head)
        frappe.db.set_value(inbox_purposes.PURPOSE, self.jobs, "late_person", head)
        self.wrote(self.at("14:00"))
        self.assertEqual(self.told(self.at("09:59", days=1)), [])
        self.assertCountEqual(self.told(self.at("10:00", days=1)), [self.hr, head])
        self.assertEqual(self.told(self.at("10:01", days=1)), [])
        self.assertIn("closes in 4 h.", self.notices()[0].message)

    def test_someone_who_may_not_see_the_chat_is_not_told(self):
        frappe.db.set_value(inbox_purposes.PURPOSE, self.jobs, "team_only", 1)
        self.settings(
            response_target_minutes=0, closing_notice_hours=4, late_person=self.bde
        )
        self.wrote(self.at("14:00"))
        self.assertEqual(self.told(self.at("10:00", days=1)), [self.hr])

    def test_when_the_time_falls_at_night_they_are_told_before_the_office_closes(self):
        # the window closes at 9:30; 4 hours before is 5:30
        self.wrote(self.at("09:30"))
        self.assertEqual(self.told(self.at("17:29")), [])
        self.assertEqual(self.told(self.at("17:30")), [self.hr])
        self.assertEqual(self.told(self.at("09:01", days=1)), [])

    def test_before_a_day_off(self):
        self.days_off.add(getdate(add_days(self.day, 1)))
        self.wrote(self.at("15:00"))
        self.assertEqual(self.told(self.at("17:30")), [self.hr])

    def test_a_closed_window_tells_nobody(self):
        self.wrote(self.at("10:00"))
        self.assertEqual(self.told(self.at("10:00", days=1)), [])

    def test_late_and_closing_together_are_one_notice(self):
        self.settings(response_target_minutes=30, closing_notice_hours=4)
        self.wrote(self.at("14:00"))
        self.assertEqual(self.told(self.at("10:00", days=1)), [self.hr])
        self.assertEqual(self.told(self.at("10:01", days=1)), [])


class TestTheListToAnswer(NoticesCase):
    def make_chat(self, n: int, **values) -> str:
        now = frappe.utils.now_datetime()
        return (
            frappe.get_doc(
                {
                    "doctype": CONVERSATION,
                    "conversation_id": self.cid + 100 + n,
                    "channel": "Channel::Whatsapp",
                    "inbox_id": self.row().inbox_id,
                    "contact_name": f"Order {self.cid} {n}",
                    "status": "Open",
                    "waiting_on": "Us",
                    "last_message_at": now - timedelta(minutes=n),
                    "waiting_since": now - timedelta(hours=1),
                    **values,
                }
            )
            .insert(ignore_permissions=True)
            .name
        )

    def listed(self) -> list[tuple]:
        rows = api.get_conversations(
            view="answer", search=f"Order {self.cid}", limit=100
        )["data"]
        return [(r["name"], r["group"]) for r in rows]

    def test_the_least_time_first_and_those_past_it_last(self):
        self.write(APPLYING)
        now = frappe.utils.now_datetime()
        hours = lambda n: now + timedelta(hours=n)  # noqa: E731
        over_old = self.make_chat(
            1, window_closes_at=hours(-50), last_message_at=hours(-74)
        )
        later = self.make_chat(2, window_closes_at=hours(20))
        soon = self.make_chat(3, window_closes_at=hours(3))
        website = self.make_chat(
            4, channel="Channel::WebWidget", waiting_since=hours(-10)
        )
        sooner = self.make_chat(5, window_closes_at=hours(1))
        over = self.make_chat(6, window_closes_at=hours(-1), last_message_at=hours(-25))
        self.make_chat(7, window_closes_at=hours(2), status="Pending")
        self.make_chat(8, window_closes_at=hours(2), waiting_on="Customer")
        self.make_chat(9, window_closes_at=hours(2), spam=1)
        self.assertEqual(
            self.listed(),
            [
                (sooner, "soon"),
                (soon, "soon"),
                # 14 hours left, counted as a day from the first unanswered message
                (website, "waiting"),
                (later, "waiting"),
                (over, "over"),
                (over_old, "over"),
            ],
        )

    def test_a_person_may_still_reply_on_instagram_for_some_days(self):
        self.write(APPLYING)
        now = frappe.utils.now_datetime()
        with patch.object(
            api.chat_messages, "tagged_accounts", return_value={"IG test"}
        ):
            name = self.make_chat(
                1,
                channel="Channel::Instagram",
                window_closes_at=now - timedelta(hours=2),
            )
            frappe.db.set_value(
                CONVERSATION,
                name,
                {"connection": "Instagram", "messaging_account": "IG test"},
            )
            self.assertEqual(self.listed(), [(name, "waiting")])
