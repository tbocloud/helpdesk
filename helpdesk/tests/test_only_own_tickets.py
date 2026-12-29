# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""HD Settings "People see only their own tickets" (docs/ticket-owners.md)."""

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.test_utils import (
    create_agent,
    create_customer,
    hold_commits,
    make_assignment,
    make_ticket,
)

RAISER = "own-tickets-raiser@example.com"
WORKER = "own-tickets-worker@example.com"
OTHER = "own-tickets-other@example.com"
MANAGER = "own-tickets-manager@example.com"


class TestOnlyOwnTickets(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        for user in (RAISER, WORKER, OTHER, MANAGER):
            create_agent(user)
        frappe.get_doc("User", MANAGER).add_roles("Agent Manager")
        self.customer = create_customer("Own Tickets Co").name
        self.ticket = make_ticket(
            subject="Raised by one", raised_by=RAISER, customer=self.customer
        )
        self.switch(1)

    def switch(self, on):
        frappe.db.set_single_value("HD Settings", "only_own_tickets", on)
        self.addCleanup(
            frappe.db.set_single_value, "HD Settings", "only_own_tickets", 0
        )

    def sees(self, user):
        """In the list and on the ticket itself, which must agree."""
        frappe.set_user(user)
        try:
            listed = bool(frappe.get_list("HD Ticket", {"name": self.ticket.name}))
            opened = frappe.has_permission("HD Ticket", "read", self.ticket.name)
        finally:
            frappe.set_user("Administrator")
        self.assertEqual(listed, bool(opened))
        return listed

    def test_only_the_raiser_and_the_managers_see_a_new_ticket(self):
        self.assertTrue(self.sees(RAISER))
        self.assertTrue(self.sees(MANAGER))
        self.assertFalse(self.sees(OTHER))

    def test_the_person_it_is_given_to_sees_it(self):
        self.assertFalse(self.sees(WORKER))
        make_assignment("HD Ticket", self.ticket.name, WORKER)
        self.assertTrue(self.sees(WORKER))
        self.assertFalse(self.sees(OTHER))

    def test_the_person_it_is_given_to_updates_and_closes_it(self):
        make_assignment("HD Ticket", self.ticket.name, WORKER)
        frappe.set_user(WORKER)
        doc = frappe.get_doc("HD Ticket", self.ticket.name)
        doc.priority = "High"
        doc.save()
        doc.status = "Closed"
        doc.save()
        doc.reload()
        self.assertEqual((doc.priority, doc.status), ("High", "Closed"))
        frappe.set_user("Administrator")
        self.assertTrue(self.sees(RAISER))
        self.assertFalse(self.sees(OTHER))

    def test_someone_else_cannot_change_it(self):
        frappe.set_user(OTHER)
        doc = frappe.get_doc("HD Ticket", self.ticket.name)
        doc.priority = "High"
        self.assertRaises(frappe.PermissionError, doc.save)

    def test_switched_off_every_agent_sees_it(self):
        self.switch(0)
        self.assertTrue(self.sees(OTHER))
