from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api import my_employee
from helpdesk.integrations.crm.client import CRMError


class FakeClient:
    base = "https://erp.example.com"

    def __init__(self, rows=None, error=False):
        self.rows, self.error, self.asked = rows or {}, error, []

    def get_list(self, doctype, fields, filters):
        self.asked.append(filters)
        if self.error:
            raise CRMError("down")
        return self.rows.get(filters[0][0], [])


class TestMyEmployee(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.key = "my_employee:Administrator"
        frappe.cache.delete_value(self.key)
        self.addCleanup(frappe.cache.delete_value, self.key)

    def ask(self, client):
        with (
            patch.object(my_employee.CRMClient, "from_settings", return_value=client),
            patch.object(my_employee.frappe.db, "get_single_value", return_value=1),
        ):
            return my_employee.get_my_employee()

    def test_title_and_public_picture_and_kept(self):
        client = FakeClient(
            {"user_id": [{"designation": "Lead", "image": "/files/a.png"}]}
        )
        found = self.ask(client)
        self.assertEqual(
            found, {"title": "Lead", "image": "https://erp.example.com/files/a.png"}
        )
        self.assertEqual(self.ask(client), found)
        self.assertEqual(len(client.asked), 1)
        # only ever the session user's own record
        self.assertEqual(client.asked[0][0], ["user_id", "=", "Administrator"])

    def test_found_by_company_email(self):
        client = FakeClient({"company_email": [{"designation": "HR", "image": None}]})
        self.assertEqual(self.ask(client), {"title": "HR", "image": ""})

    def test_a_picture_the_browser_cannot_open_is_left_out(self):
        for path in ("/private/files/a.png", "javascript:alert(1)", "http://x/a.png"):
            self.assertEqual(my_employee.public_image("https://e", path), "")

    def test_no_answer_is_empty(self):
        self.assertEqual(self.ask(FakeClient(error=True)), my_employee.NOTHING)
