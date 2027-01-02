# Copyright (c) 2027, Quark Cyber Systems FZC and Contributors
# See license.txt

from datetime import datetime, timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk import messages_silence as silence

MONDAY = datetime(2027, 1, 4, 10, 0)


def every_day_ten_to_six(day):
    start = datetime(day.year, day.month, day.day, 10)
    return [(start, start + timedelta(hours=8))]


class TestMessagesSilence(FrappeTestCase):
    def setUp(self):
        frappe.db.delete(silence.EVENT)
        frappe.db.delete(silence.ACCOUNT)
        frappe.db.set_global(silence.TOLD, "")
        self.told = []
        for target, value in (
            ("helpdesk.messages_silence.tell", self.told.append),
            ("helpdesk.work_hours.work_windows", every_day_ten_to_six),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        frappe.get_doc(
            {
                "doctype": silence.ACCOUNT,
                "account_name": "Silence test",
                "connection": "WhatsApp",
                "enabled": 1,
                "channel_account": "silence-1",
            }
        ).db_insert()

    def delivery(self, at, source="whatsapp"):
        event = frappe.get_doc(
            {
                "doctype": silence.EVENT,
                "event_key": f"silence-{source}-{at}",
                "source": source,
                "status": "Processed",
            }
        )
        event.db_insert()
        event.db_set("creation", at, update_modified=False)

    def test_told_once_after_a_work_day_and_once_when_back(self):
        self.delivery(MONDAY + timedelta(hours=4))  # 14:00
        silence.run(MONDAY + timedelta(hours=7))  # three hours: nothing
        self.assertEqual(self.told, [])
        next_day = MONDAY + timedelta(days=1)
        silence.run(next_day + timedelta(hours=3))  # seven work hours, a night between
        self.assertEqual(self.told, [])
        silence.run(next_day + timedelta(hours=4))  # eight
        silence.run(next_day + timedelta(hours=5))
        self.assertEqual(len(self.told), 1)
        self.assertIn("WhatsApp", self.told[0])

        self.delivery(next_day + timedelta(hours=6))
        silence.run(next_day + timedelta(hours=6, minutes=5))
        silence.run(next_day + timedelta(hours=6, minutes=20))
        self.assertEqual(len(self.told), 2)
        self.assertIn("again", self.told[1])

    def test_nobody_is_told_at_night(self):
        self.delivery(MONDAY)
        silence.run(MONDAY + timedelta(hours=12))  # 22:00, after eight work hours
        self.assertEqual(self.told, [])

    def test_mail_coming_in_does_not_hide_it(self):
        self.delivery(MONDAY)
        self.delivery(MONDAY + timedelta(days=1), source="email")
        silence.run(MONDAY + timedelta(days=1, hours=1))
        self.assertEqual(len(self.told), 1)

    def test_a_site_without_meta_or_without_any_message_is_left_alone(self):
        silence.run(MONDAY + timedelta(days=3))
        self.delivery(MONDAY)
        frappe.db.delete(silence.ACCOUNT)
        silence.run(MONDAY + timedelta(days=3))
        self.assertEqual(self.told, [])
