"""Phases 22 and 23: who Copilot goes to comes from one roles table, per customer and common, with
main and fallback people (copilot/people.py)."""

import inspect
import re
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from helpdesk.copilot import actions, approvals, deploy, people, teams, thread
from helpdesk.test_utils import (
    get_open_assignees,
    hold_commits,
    make_assignment,
    make_content_user,
    make_copilot_settings,
    make_hd_leave,
    make_tasky_user,
    make_ticket,
    set_customer_people,
)

FIRST = ("first.p22@people.example", "Asha First")
SECOND = ("second.p22@people.example", "Bilal Second")
FIXER = ("fixer.p22@people.example", "Chitra Fixer")
COORD = ("coord.p22@people.example", "Deepa Coordinator")
COMMON = ("common.p22@people.example", "Eldho Common")
RISK = ("risk.p22@people.example", "Farah Risk")
INFRA = ("infra.p22@people.example", "Gopal Infra")
INFRA_SENIOR = ("infrasenior.p22@people.example", "Hana Senior")
OTHER = ("other.p22@people.example", "Ivan Other")
SENIOR = ("approver.p22@people.example", "Jaya Senior")
LEAD = ("lead.p23@people.example", "Kavya Leader")
BACKUP = ("backup.p23@people.example", "Lina Backup")
CUSTOMER = "Phase 22 Customer"
BARE = "Phase 22 Bare Customer"


def row(role, user, level="Main", **more):
    return {"role": role, "person": user, "level": level, "active": 1, **more}


class TestCopilotPeople(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        mail = patch("frappe.sendmail")
        mail.start()
        self.addCleanup(mail.stop)
        for person in (
            FIRST,
            SECOND,
            FIXER,
            COORD,
            COMMON,
            RISK,
            INFRA,
            INFRA_SENIOR,
            OTHER,
            SENIOR,
            LEAD,
            BACKUP,
        ):
            make_tasky_user(*person)
        self.settings(new_ticket_notice="Off")
        # a ticket owner, so a new ticket here needs no choice (the owner, 28 Nov 2026: with no
        # owner or backup working the coordinators choose)
        self.customer(
            CUSTOMER,
            developers=[FIRST[0], SECOND[0]],
            coordinators=[COORD[0]],
            ticket_owner=OTHER[0],
        )
        self.customer(BARE)

    # --- helpers -------------------------------------------------------------------------

    COMMON_ROWS = (
        row(people.SENIOR, SENIOR[0]),
        row(people.FIX_APPROVER, SENIOR[0]),
        row(people.COORDINATOR, COMMON[0]),
        row(people.RISK, RISK[0]),
        row(people.LEADER, LEAD[0]),
    )

    def settings(self, rows=None, **values):
        values.setdefault("risk_alert_coordinators", 1)
        return make_copilot_settings(
            copilot_people=list(self.COMMON_ROWS if rows is None else rows), **values
        )

    def customer(self, name, developers=(), fixers=(), coordinators=(), **owners):
        if not frappe.db.exists("HD Customer", name):
            frappe.get_doc({"doctype": "HD Customer", "customer_name": name}).insert(
                ignore_permissions=True
            )
        if owners:
            frappe.db.set_value("HD Customer", name, owners)
        return set_customer_people(name, developers, fixers, coordinators)

    def ticket(self, customer=CUSTOMER) -> str:
        return str(
            make_ticket(subject="Invoice total is wrong", customer=customer).name
        )

    # --- the table and its levels --------------------------------------------------------

    def test_the_main_developer_takes_it_while_working(self):
        found = people.for_ticket(CUSTOMER)
        self.assertEqual((found["user"], found["step"]), (FIRST[0], "developer"))
        self.assertFalse(found["no_developer"])

    def test_fallback_1_takes_it_while_the_main_is_on_leave(self):
        make_hd_leave(FIRST[0], nowdate(), add_days(nowdate(), 3))
        found = people.for_ticket(CUSTOMER)
        self.assertEqual((found["user"], found["step"]), (SECOND[0], "developer"))
        self.assertIn("Asha First is on leave until", found["why"])
        self.assertIn("Fallback 1", found["why"])

    def test_several_at_one_level_take_turns(self):
        # the owner, 28 Nov 2026: never "the least busy"; whoever TBO AI gave a ticket longest ago
        set_customer_people(
            CUSTOMER,
            rows=[row(people.DEVELOPER, FIRST[0]), row(people.DEVELOPER, SECOND[0])],
        )
        self.assertEqual(people.for_ticket(CUSTOMER)["user"], FIRST[0])
        first = self.ticket()
        self.assertIn(FIRST[0], get_open_assignees(first))  # beside the ticket owner
        self.assertEqual(people.for_ticket(CUSTOMER)["user"], SECOND[0])
        # a ticket already with one of them stays with them
        self.assertEqual(people.for_ticket(CUSTOMER, first)["user"], FIRST[0])

    def test_a_row_past_until_or_paused_does_not_count(self):
        # Chitra, not Ivan: Ivan is the customer's ticket owner, never its developer
        set_customer_people(
            CUSTOMER,
            rows=[
                row(people.DEVELOPER, FIRST[0], until=add_days(nowdate(), -1)),
                row(people.DEVELOPER, SECOND[0], active=0),
                row(people.DEVELOPER, FIXER[0], "Fallback 1"),
            ],
        )
        self.assertEqual(people.for_ticket(CUSTOMER)["user"], FIXER[0])
        set_customer_people(
            CUSTOMER,
            rows=[
                row(people.DEVELOPER, FIRST[0], until=nowdate()),  # the last day counts
                row(people.DEVELOPER, FIXER[0], "Fallback 1"),
            ],
        )
        self.assertEqual(people.for_ticket(CUSTOMER)["user"], FIRST[0])

    def test_the_common_senior_takes_it_when_no_own_developer_works(self):
        make_hd_leave(FIRST[0], nowdate(), nowdate())
        make_hd_leave(SECOND[0], nowdate(), nowdate())
        found = people.for_ticket(CUSTOMER)
        self.assertEqual((found["user"], found["step"]), (SENIOR[0], "developer"))
        self.assertTrue(found["why"].startswith("senior"))
        # then a common Developer
        make_hd_leave(SENIOR[0], nowdate(), nowdate())
        self.settings(rows=[*self.COMMON_ROWS, row(people.DEVELOPER, FIXER[0])])
        self.assertEqual(people.for_ticket(CUSTOMER)["user"], FIXER[0])

    def test_the_customers_coordinator_chooses_when_no_developer_works(self):
        make_hd_leave(FIRST[0], nowdate(), nowdate())
        make_hd_leave(SECOND[0], nowdate(), nowdate())
        make_hd_leave(SENIOR[0], nowdate(), nowdate())
        found = people.for_ticket(CUSTOMER)
        self.assertEqual((found["user"], found["step"]), (COORD[0], "coordinator"))
        self.assertTrue(found["no_developer"])
        self.assertTrue(found["developer_set"])
        self.assertEqual(found["coordinators"], [COORD[0]])

    def test_a_customer_without_coordinators_uses_the_common_ones(self):
        # nobody set to take tickets anywhere (no Senior either)
        self.settings(rows=[r for r in self.COMMON_ROWS if r["role"] != people.SENIOR])
        self.assertEqual(people.coordinators(BARE), [COMMON[0]])
        self.assertEqual(people.coordinators_from(BARE), "common")
        found = people.for_ticket(BARE)
        self.assertEqual(found["user"], COMMON[0])
        self.assertFalse(found["developer_set"])
        self.assertIn("no developer set", found["why"])

    def test_the_customers_coordinators_away_go_on_to_the_common_ones(self):
        make_hd_leave(COORD[0], nowdate(), nowdate())
        self.assertEqual(people.coordinators_today(CUSTOMER), [COMMON[0]])

    def test_no_coordinator_working_a_leader_chooses(self):
        make_hd_leave(FIRST[0], nowdate(), nowdate())
        make_hd_leave(SECOND[0], nowdate(), nowdate())
        make_hd_leave(SENIOR[0], nowdate(), nowdate())
        make_hd_leave(COORD[0], nowdate(), nowdate())
        make_hd_leave(COMMON[0], nowdate(), nowdate())
        found = people.for_ticket(CUSTOMER)
        self.assertEqual((found["user"], found["step"]), (LEAD[0], "leader"))

    def test_a_ticket_owner_is_never_a_developer(self):
        # the owner, 28 Nov 2026: a customer with no Developer goes to the common people
        self.customer(BARE, ticket_owner=OTHER[0], backup_ticket_owner=BACKUP[0])
        self.assertEqual(people.developers(BARE), [SENIOR[0]])
        self.assertEqual(people.for_ticket(BARE)["user"], SENIOR[0])
        # a Developer row of the customer's own comes first
        self.customer(BARE, developers=[FIRST[0]])
        self.assertEqual(people.developers(BARE), [FIRST[0], SENIOR[0]])
        self.assertEqual(people.for_ticket(BARE)["user"], FIRST[0])

    def test_the_backup_owner_is_never_the_developer_either(self):
        # review of 30 Nov: also not as a holder of the ticket
        frappe.db.set_value("HD Customer", CUSTOMER, "backup_ticket_owner", FIRST[0])
        self.assertEqual(people.for_ticket(CUSTOMER)["user"], SECOND[0])
        self.assertIn(FIRST[0], people.developers(CUSTOMER))  # still shown as set

    def test_a_ticket_got_as_owner_is_not_a_developer_turn(self):
        # review of 30 Nov: Asha owns the bare customer; its ticket isn't her turn as developer
        self.customer(BARE, ticket_owner=FIRST[0])
        with self.sent():
            ticket = self.ticket(BARE)
        self.assertIn(FIRST[0], get_open_assignees(ticket))
        self.assertEqual(people.next_in_turn([FIRST[0], SECOND[0]]), FIRST[0])

    def test_only_active_agents_take_work_but_anyone_can_hear_news(self):
        plain = (
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": "plain.p22@people.example",
                    "first_name": "Kiran",
                    "send_welcome_email": 0,
                }
            )
            .insert(ignore_permissions=True)
            .name
        )
        self.assertEqual(people.working([plain]), [])  # cannot act in TBO Support (A17)
        self.assertEqual(people.working([plain], acting=False), [plain])
        make_hd_leave(plain, nowdate(), nowdate())
        self.assertEqual(people.working([plain], acting=False), [])
        frappe.db.set_value("HD Agent", OTHER[0], "is_active", 0)
        self.assertEqual(people.working([OTHER[0]]), [])
        set_customer_people(
            CUSTOMER,
            rows=[
                row(people.DEVELOPER, plain),
                row(people.DEVELOPER, FIRST[0], "Fallback 1"),
            ],
        )
        self.assertEqual(people.for_ticket(CUSTOMER)["user"], FIRST[0])

    def test_the_fix_approver_comes_first_for_a_fix_and_leave_moves_it_on(self):
        self.customer(
            CUSTOMER,
            developers=[FIRST[0], SECOND[0]],
            fixers=[FIXER[0]],
            coordinators=[COORD[0]],
        )
        found = people.for_ticket(CUSTOMER, fix=True)
        self.assertEqual((found["user"], found["step"]), (FIXER[0], "fix_approver"))
        self.assertEqual(people.for_ticket(CUSTOMER)["user"], FIRST[0])  # not a fix
        make_hd_leave(FIXER[0], nowdate(), nowdate())
        self.assertEqual(people.for_ticket(CUSTOMER, fix=True)["user"], FIRST[0])

    def test_with_no_leader_set_the_agent_managers_are_the_last_resort(self):
        self.settings(rows=[r for r in self.COMMON_ROWS if r["role"] != people.LEADER])
        self.assertEqual(people.leaders(), people.agent_managers())
        self.assertTrue(any("No Leader" in w for w in people.overview()["warnings"]))

    def test_with_no_senior_the_leaders_act_as_seniors(self):
        self.settings(rows=[r for r in self.COMMON_ROWS if r["role"] != people.SENIOR])
        self.assertEqual(people.seniors(), [LEAD[0]])

    def test_a_customer_holds_only_its_own_roles(self):
        with self.assertRaises(frappe.ValidationError) as caught:
            set_customer_people(CUSTOMER, rows=[row(people.SENIOR, SENIOR[0])])
        self.assertIn("set once for every customer", str(caught.exception))

    def test_only_tbo_support_changes_a_customers_copilot_settings(self):
        # review of #342: a customer's own manager may save their record, never change how far
        # Copilot goes or who approves its fixes
        from helpdesk.test_utils import create_user

        manager = create_user("customer.manager.p22@people.example").name
        frappe.set_user(manager)
        frappe.get_doc("HD Customer", CUSTOMER).save(ignore_permissions=True)
        for change in (
            {"custom_copilot_level": "Fix and data"},
            {"custom_copilot_enabled": 1},
        ):
            doc = frappe.get_doc("HD Customer", CUSTOMER)
            doc.update(change)
            with self.assertRaises(frappe.PermissionError):
                doc.save(ignore_permissions=True)
        doc = frappe.get_doc("HD Customer", CUSTOMER)
        doc.append(people.CUSTOMER_TABLE, row(people.FIX_APPROVER, manager))
        with self.assertRaises(frappe.PermissionError):
            doc.save(ignore_permissions=True)
        frappe.set_user("Administrator")
        doc = frappe.get_doc("HD Customer", CUSTOMER)
        doc.custom_copilot_level = "Fix and data"
        doc.save(ignore_permissions=True)
        self.assertEqual(
            frappe.db.get_value("HD Customer", CUSTOMER, "custom_copilot_level"),
            "Fix and data",
        )

    def test_a_hub_that_never_had_copilot_migrates_past_the_owner_patch(self):
        # review of #342: the patch read a customer field that only the later Copilot patches
        # add, and stopped the first migrate of a hub that never had Copilot
        from helpdesk.patches.v16_0_2 import copilot_developer_is_ticket_owner

        with patch.object(frappe.db, "has_column", return_value=False), patch.object(
            frappe, "get_all"
        ) as get_all:
            copilot_developer_is_ticket_owner.execute()
        get_all.assert_not_called()

    def test_the_code_names_nobody_and_picks_nobody_by_a_role(self):
        source = inspect.getsource(people)
        # the only role lookup is the documented last resort: the Agent Managers while no Leader is set
        self.assertEqual(source.count('"Has Role"'), 1)
        self.assertIn("def agent_managers", source)
        for word in ("get_roles(", "COORDINATOR_PROJECT_ROLE", "project_members("):
            self.assertNotIn(word, source)
        self.assertFalse(
            re.search(r"[\w.-]+@[\w-]+\.[\w.]+", source)
        )  # no email address

    # --- every new ticket, and the coordinator's choice -------------------------------------

    def sent(self):
        return patch("helpdesk.copilot.assistant.send", return_value="Web")

    def test_every_new_ticket_is_told_to_the_coordinators_with_assign_to(self):
        self.settings(new_ticket_notice="Teams and TBO Support")
        with self.sent() as send:
            ticket = self.ticket()
        (call,) = [c for c in send.call_args_list if c.args[0] == COORD[0]]
        card = call.args[1]
        self.assertIn(f"New ticket #{ticket}", card["title"])
        self.assertEqual(card["inputs"][0]["type"], "choice")
        offered = [value for _title, value in card["inputs"][0]["choices"]]
        self.assertIn(OTHER[0], offered)
        # the people who may take it first (its own, the common Senior), then its coordinator
        self.assertEqual(offered[:4], [FIRST[0], SECOND[0], SENIOR[0], COORD[0]])
        self.assertEqual(card["actions"][0]["verb"], people.ASSIGN)
        self.assertIn(
            ("Copilot goes to", "Asha First"), [tuple(f) for f in card["facts"]]
        )
        self.assertFalse(
            frappe.db.get_value("HD Ticket", ticket, "custom_copilot_waiting")
        )

    def test_assign_to_leaves_out_people_who_do_not_work_tickets(self):
        writer = make_content_user(
            "writer.p23@people.example", "Mona Writer", "DM Employee"
        )
        offered = [value for _title, value in people.choices(CUSTOMER)]
        self.assertNotIn(writer, offered)
        with self.sent():
            ticket = self.ticket()
            refused = self.press(COORD[0], ticket, person=writer)
        self.assertIn("does not work tickets", refused["replies"][0]["lines"][0])

    def test_tbo_support_only_keeps_the_notice_out_of_teams(self):
        self.settings(new_ticket_notice="TBO Support only")
        with self.sent() as send:
            self.ticket()
        self.assertTrue(send.call_args_list)
        self.assertTrue(
            all(c.kwargs.get("channel") == "Web" for c in send.call_args_list)
        )

    def test_off_stops_new_ticket_notices_but_not_the_choice(self):
        with self.sent() as send:
            self.ticket()
        self.assertFalse(send.call_args_list)
        make_hd_leave(OTHER[0], nowdate(), nowdate())  # the owner; no backup
        with self.sent() as send:
            ticket = self.ticket()
        (call,) = send.call_args_list
        self.assertIn("the ticket owner and backup are away", call.args[1]["title"])
        self.assertTrue(
            frappe.db.get_value("HD Ticket", ticket, "custom_copilot_waiting")
        )

    def test_no_ticket_owner_set_is_said_so(self):
        self.settings(new_ticket_notice="Teams and TBO Support")
        with self.sent() as send:
            ticket = self.ticket(BARE)
        (call,) = [c for c in send.call_args_list if c.args[0] == COMMON[0]]
        self.assertIn("no ticket owner is set", call.args[1]["title"])
        # its developer (here the common Senior) still has it meanwhile
        self.assertEqual(get_open_assignees(ticket), [SENIOR[0]])

    def test_the_notice_goes_only_to_coordinators_actually_set(self):
        # nobody set as coordinator: no new-ticket card to stand-ins or leaders (A11)
        self.settings(
            new_ticket_notice="Teams and TBO Support",
            rows=[r for r in self.COMMON_ROWS if r["role"] != people.COORDINATOR],
        )
        set_customer_people(CUSTOMER, developers=[FIRST[0], SECOND[0]])
        with self.sent() as send:
            self.ticket()
        self.assertFalse(send.call_args_list)

    def test_the_error_watchs_own_tickets_are_left_alone(self):
        self.settings(new_ticket_notice="Teams and TBO Support")
        with patch("frappe.enqueue") as enqueue:
            people.on_ticket_insert(
                frappe._dict(name="X", customer=CUSTOMER, custom_copilot_source="watch")
            )
            people.on_ticket_insert(frappe._dict(name="Y", customer=CUSTOMER))
        calls = enqueue.call_args_list
        (call,) = [c for c in calls if c.args[0].endswith(".tell_coordinators")]
        self.assertEqual(call.kwargs["ticket"], "Y")  # only the customer's own ticket
        # Phase 24: the Leaders see every new ticket in TBO Support, not the error watch's own
        leaders = [
            c.kwargs["ticket"]
            for c in calls
            if c.args[0].endswith(".tell_leaders_of_ticket")
        ]
        self.assertEqual(leaders, ["Y"])

    def test_no_owner_and_no_coordinator_a_leader_chooses(self):
        self.settings(
            new_ticket_notice="Teams and TBO Support",
            rows=[r for r in self.COMMON_ROWS if r["role"] != people.COORDINATOR],
        )
        with self.sent() as send:
            self.ticket(BARE)
        (call,) = send.call_args_list
        self.assertEqual(call.args[0], LEAD[0])
        self.assertIn("no ticket owner is set", call.args[1]["title"])

    def test_with_nobody_in_copilot_people_a_leader_still_chooses(self):
        # review of #380: a customer counted as "not set up" must still get the choice when
        # nobody can take its ticket; one whose ticket owner works gets no card
        self.settings(
            new_ticket_notice="Teams and TBO Support",
            rows=[row(people.LEADER, LEAD[0])],
        )
        with self.sent() as send:
            ticket = self.ticket(BARE)
        (call,) = send.call_args_list
        self.assertEqual(call.args[0], LEAD[0])
        self.assertIn("no ticket owner is set", call.args[1]["title"])
        self.assertTrue(
            frappe.db.get_value("HD Ticket", ticket, "custom_copilot_waiting")
        )
        self.customer(BARE, ticket_owner=OTHER[0])
        with self.sent() as send:
            self.ticket(BARE)
        self.assertFalse(send.call_args_list)

    def press(self, user, ticket, verb=people.ASSIGN, person=None, at=None):
        return people.press(
            user,
            "Web",
            verb,
            {
                "ticket": ticket,
                "at": at or str(add_to_date(now_datetime(), seconds=-5)),
            },
            {"person": person} if person else {},
        )

    def test_the_coordinator_assigns_someone_and_copilot_follows(self):
        make_hd_leave(FIRST[0], nowdate(), nowdate())
        make_hd_leave(SECOND[0], nowdate(), nowdate())
        with self.sent():
            ticket = self.ticket()
            result = self.press(COORD[0], ticket, person=OTHER[0])
        self.assertIn(
            "Assigned to Ivan Other by project coordinator Deepa Coordinator",
            result["replies"][0]["lines"][0],
        )
        # the developer TBO AI put beside the owner (the common Senior) stays
        self.assertEqual(get_open_assignees(ticket), sorted([OTHER[0], SENIOR[0]]))
        row_ = frappe.db.get_value(
            "HD Ticket",
            ticket,
            ["custom_copilot_person", "custom_copilot_waiting"],
            as_dict=True,
        )
        self.assertEqual(
            (row_.custom_copilot_person, row_.custom_copilot_waiting), (OTHER[0], 0)
        )
        found = people.for_ticket(CUSTOMER, ticket)
        self.assertEqual((found["user"], found["step"]), (OTHER[0], "chosen"))
        self.assertIn(OTHER[0], people.may_approve(CUSTOMER, ticket))

    def test_a_leader_who_chooses_is_named_so(self):
        with self.sent():
            ticket = self.ticket()
            result = self.press(LEAD[0], ticket, person=OTHER[0])
        self.assertIn("by leader Kavya Leader", result["replies"][0]["lines"][0])

    def test_the_first_choice_stands(self):
        with self.sent():
            ticket = self.ticket()
            sent_at = str(add_to_date(now_datetime(), seconds=-5))
            self.press(COORD[0], ticket, person=OTHER[0], at=sent_at)
            late = self.press(COMMON[0], ticket, person=FIXER[0], at=sent_at)
        self.assertEqual(get_open_assignees(ticket), sorted([FIRST[0], OTHER[0]]))
        self.assertIn("Ivan Other", late["card"]["lines"][0])

    def test_only_the_coordinators_and_leaders_choose(self):
        with self.sent():
            ticket = self.ticket()
            refused = self.press(OTHER[0], ticket, person=OTHER[0])
            stand_in = self.press(SENIOR[0], ticket, person=OTHER[0])
        self.assertIn(
            "Only this customer's project coordinators",
            refused["replies"][0]["lines"][0],
        )
        self.assertIn(
            "Only this customer's project coordinators",
            stand_in["replies"][0]["lines"][0],
        )  # a fix approver is not asked to choose
        self.assertFalse(
            frappe.db.get_value("HD Ticket", ticket, "custom_copilot_person")
        )

    def test_keep_leaves_the_ticket_where_it_is(self):
        with self.sent():
            ticket = self.ticket()
            if not get_open_assignees(ticket):
                make_assignment("HD Ticket", ticket, FIRST[0])
            holders = get_open_assignees(ticket)
            result = self.press(COORD[0], ticket, verb=people.KEEP)
        self.assertEqual(get_open_assignees(ticket), holders)
        self.assertIn("Kept with", result["replies"][0]["lines"][0])

    def test_coordinators_are_asked_again_each_morning_until_one_chooses(self):
        make_hd_leave(OTHER[0], nowdate(), add_days(nowdate(), 1))  # the owner
        with self.sent():
            ticket = self.ticket()
        self.assertEqual(
            get_open_assignees(ticket), [FIRST[0]]
        )  # its developer meanwhile
        with self.sent() as send:
            people.ask_again()
        self.assertTrue(send.call_args_list)
        frappe.db.delete("HD Leave", {"user": OTHER[0]})
        with self.sent() as send:
            people.ask_again()
        self.assertFalse(send.call_args_list)  # the owner is back
        self.assertFalse(
            frappe.db.get_value("HD Ticket", ticket, "custom_copilot_waiting")
        )
        # and TBO AI gives it to them too
        self.assertEqual(get_open_assignees(ticket), sorted([FIRST[0], OTHER[0]]))

    def test_a_coordinators_choice_keeps_the_developer(self):
        # review of 30 Nov: choosing replaced the developer TBO AI had put beside the owner
        make_hd_leave(OTHER[0], nowdate(), nowdate())  # the owner; no backup
        with self.sent():
            ticket = self.ticket()
        self.assertEqual(get_open_assignees(ticket), [FIRST[0]])
        with self.sent():
            people.choose(ticket, BACKUP[0], COORD[0])
        self.assertEqual(get_open_assignees(ticket), sorted([BACKUP[0], FIRST[0]]))

    def test_a_chosen_person_on_leave_no_longer_ends_the_wait(self):
        # review of 30 Nov: a stale choice kept the coordinators from being asked again
        make_hd_leave(OTHER[0], nowdate(), nowdate())  # the owner; no backup
        with self.sent():
            ticket = self.ticket()
            people.choose(ticket, BACKUP[0], COORD[0])
        doc = frappe.get_doc("HD Ticket", ticket)
        self.assertFalse(people.waits_for_a_choice(doc))

        make_hd_leave(BACKUP[0], nowdate(), nowdate())

        self.assertTrue(people.waits_for_a_choice(doc))

    def test_a_normal_assignment_ends_the_wait(self):
        make_hd_leave(FIRST[0], nowdate(), add_days(nowdate(), 1))
        make_hd_leave(SECOND[0], nowdate(), add_days(nowdate(), 1))
        make_hd_leave(SENIOR[0], nowdate(), add_days(nowdate(), 1))
        with self.sent():
            ticket = self.ticket()
        for holder in get_open_assignees(ticket):
            frappe.db.set_value(
                "ToDo",
                {"reference_name": ticket, "allocated_to": holder},
                "status",
                "Cancelled",
            )
        make_assignment("HD Ticket", ticket, OTHER[0])
        with self.sent() as send:
            people.ask_again()
        self.assertFalse(send.call_args_list)
        self.assertFalse(
            frappe.db.get_value("HD Ticket", ticket, "custom_copilot_waiting")
        )

    def test_someone_added_beside_the_chosen_person_keeps_the_choice(self):
        with self.sent():
            ticket = self.ticket()
            self.press(COORD[0], ticket, person=OTHER[0])
        people.add_to_ticket(ticket, COORD[0], "The customer asked for a person")
        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket, "custom_copilot_person"), OTHER[0]
        )
        # taken away from the chosen person by hand: the choice ends
        frappe.db.set_value(
            "ToDo",
            {"reference_name": ticket, "allocated_to": OTHER[0]},
            "status",
            "Cancelled",
        )
        make_assignment("HD Ticket", ticket, FIXER[0])
        self.assertFalse(
            frappe.db.get_value("HD Ticket", ticket, "custom_copilot_person")
        )

    def test_asked_again_only_people_working_today(self):
        make_hd_leave(FIRST[0], nowdate(), add_days(nowdate(), 1))
        make_hd_leave(SECOND[0], nowdate(), add_days(nowdate(), 1))
        with self.sent():
            self.ticket()
        for person in (COORD[0], COMMON[0], LEAD[0]):
            make_hd_leave(person, nowdate(), nowdate())
        with self.sent() as send:
            people.ask_again()
        self.assertFalse(send.call_args_list)  # a day off: nobody is asked

    # --- talk to a person ----------------------------------------------------------------

    def test_talk_to_a_person_brings_in_the_project_coordinator(self):
        with self.sent():
            ticket = self.ticket()
        with patch("helpdesk.copilot.thread.post") as post:
            thread.on_hand_over(ticket, "I want to talk to someone")
        self.assertIn(COORD[0], get_open_assignees(ticket))
        self.assertIn(COORD[0], post.call_args.kwargs["to"])

    def test_the_coordinators_and_leaders_write_in_the_ticket_chat(self):
        with self.sent():
            ticket = self.ticket()
        self.assertTrue(thread.may_write(COORD[0], ticket))
        self.assertTrue(thread.may_write(LEAD[0], ticket))
        self.assertFalse(thread.may_write(BACKUP[0], ticket))  # nothing to do with it

    # --- risk alerts ---------------------------------------------------------------------

    def test_risk_alerts_go_to_the_risk_people_and_the_coordinators(self):
        self.assertEqual(people.risk_recipients(CUSTOMER), [RISK[0], COORD[0]])
        self.settings(risk_alert_coordinators=0)
        self.assertEqual(people.risk_recipients(CUSTOMER), [RISK[0]])
        self.settings(
            risk_alert_coordinators=0,
            rows=[r for r in self.COMMON_ROWS if r["role"] != people.RISK],
        )
        self.assertEqual(people.risk_recipients(CUSTOMER), [LEAD[0]])  # else a Leader

    def test_a_risk_alert_reaches_them_and_skips_the_approver(self):
        with self.sent() as send:
            people.alert_risk(
                "A senior Press action",
                ["Asked by someone."],
                customer=CUSTOMER,
                skip=(COORD[0],),
            )
        told = [c.args[0] for c in send.call_args_list]
        self.assertEqual(told, [RISK[0]])
        self.assertIn(
            "who approves does not change", send.call_args.args[1]["lines"][-1]
        )

    # --- fix approvals -------------------------------------------------------------------

    def fake_run(self, ticket=None, customer=CUSTOMER):
        return frappe._dict(customer=customer, ticket=ticket, task=None, name="RUN-P22")

    def test_main_developer_first_then_the_fallback(self):
        self.assertEqual(
            approvals.pick_approver(self.fake_run(), sensitive=False), FIRST[0]
        )
        # the main wrote the fix (nobody approves their own): the fallback developer
        self.assertEqual(
            approvals.pick_approver(
                self.fake_run(), sensitive=False, exclude={FIRST[0]}
            ),
            SECOND[0],
        )
        # both wrote it: the common Fix Approver, never the project coordinator (Phase 24: the
        # owner, 17 Nov 2026: coordinators assign and are told; they never approve)
        self.assertEqual(
            approvals.pick_approver(
                self.fake_run(), sensitive=False, exclude={FIRST[0], SECOND[0]}
            ),
            SENIOR[0],
        )
        # the main is on leave: the fallback
        make_hd_leave(FIRST[0], nowdate(), nowdate())
        self.assertEqual(
            approvals.pick_approver(self.fake_run(), sensitive=False), SECOND[0]
        )

    def test_the_fix_approver_comes_before_the_developers(self):
        self.customer(
            CUSTOMER,
            developers=[FIRST[0], SECOND[0]],
            fixers=[FIXER[0]],
            coordinators=[COORD[0]],
        )
        self.assertEqual(
            approvals.pick_approver(self.fake_run(), sensitive=False), FIXER[0]
        )

    def test_the_common_fix_approvers_stand_in_after_the_customers_people(self):
        everyone = {FIRST[0], SECOND[0], COORD[0], COMMON[0]}
        self.assertEqual(
            approvals.pick_approver(self.fake_run(), sensitive=False, exclude=everyone),
            SENIOR[0],
        )

    def test_the_customers_people_deploy_only_an_approved_fix(self):
        # review of Phase 23: a fix merged on GitHub without its approval stays with the
        # seniors, the leaders and the managers
        from helpdesk.copilot import deploy

        approval = frappe.get_doc(
            {
                "doctype": "HDS Copilot Approval",
                "status": "Superseded",
                "repo": "tbocloud/demo",
                "number": 1,
                "head_sha": "a" * 40,
            }
        ).insert(ignore_permissions=True, ignore_links=True, ignore_mandatory=True)
        run = frappe._dict(
            customer=CUSTOMER,
            ticket=None,
            task=None,
            name="RUN-P23",
            approval=approval.name,
        )
        self.assertFalse(deploy.may_deploy(FIRST[0], run))
        self.assertTrue(deploy.may_deploy(LEAD[0], run))
        approval.db_set("status", "Approved")
        self.assertTrue(deploy.may_deploy(FIRST[0], run))
        self.assertFalse(deploy.may_deploy(OTHER[0], run))

    def test_a_sensitive_fix_still_needs_a_senior(self):
        self.assertEqual(
            approvals.pick_approver(self.fake_run(), sensitive=True), SENIOR[0]
        )

    def test_a_coordinator_never_approves_or_deploys(self):
        # Phase 24 (the owner, 17 Nov 2026): neither the customer's nor the common coordinator
        set_customer_people(
            CUSTOMER, developers=[FIRST[0], SECOND[0]], coordinators=[COORD[0]]
        )
        allowed = people.may_approve(CUSTOMER)
        self.assertNotIn(COMMON[0], allowed)
        self.assertNotIn(COORD[0], allowed)
        self.assertIn(LEAD[0], allowed)
        self.assertNotIn(OTHER[0], allowed)
        self.assertFalse(deploy.may_deploy(COORD[0]))
        self.assertFalse(deploy.may_deploy(COMMON[0]))

    def test_a_coordinator_who_chose_themselves_is_still_not_the_approver(self):
        set_customer_people(CUSTOMER, developers=[FIRST[0]], coordinators=[COORD[0]])
        ticket = self.ticket()
        frappe.db.set_value("HD Ticket", ticket, "custom_copilot_person", COORD[0])
        self.assertNotIn(COORD[0], people.may_approve(CUSTOMER, ticket))
        self.assertEqual(
            approvals.pick_approver(self.fake_run(ticket), sensitive=False), FIRST[0]
        )
        # a developer they chose does approve
        frappe.db.set_value("HD Ticket", ticket, "custom_copilot_person", SECOND[0])
        self.assertEqual(
            approvals.pick_approver(self.fake_run(ticket), sensitive=False), SECOND[0]
        )

    # --- infrastructure ------------------------------------------------------------------

    def test_infrastructure_people_decide_press_and_aws_actions(self):
        self.assertEqual(actions.deciders("normal"), [LEAD[0]])  # none set: a Leader
        self.settings(
            rows=[
                *self.COMMON_ROWS,
                row(people.INFRA, INFRA[0]),
                row(people.INFRA_SENIOR, INFRA_SENIOR[0]),
            ]
        )
        self.assertEqual(actions.deciders("normal"), [INFRA[0]])
        # the owner, 18 Nov 2026: a risky action, Infrastructure Senior first, else a Leader
        self.assertEqual(actions.deciders("senior"), [INFRA_SENIOR[0]])
        approval = frappe._dict(requested_by=OTHER[0], risk="senior")
        self.assertIn(
            "only Infrastructure Senior people or a Leader",
            actions.may_decide(approval, INFRA[0]),
        )
        self.assertIsNone(actions.may_decide(approval, INFRA_SENIOR[0]))
        self.assertIsNone(actions.may_decide(approval, LEAD[0]))
        # a normal one goes to Infrastructure (else Infrastructure Senior, else a Leader); a
        # senior may decide it too
        normal = frappe._dict(requested_by=OTHER[0], risk="normal")
        for person in (INFRA[0], INFRA_SENIOR[0], LEAD[0]):
            self.assertIsNone(actions.may_decide(normal, person), person)
        self.assertIn(
            "Only the Infrastructure people",
            actions.may_decide(
                frappe._dict(requested_by=OTHER[0], risk="normal"), SENIOR[0]
            ),
        )

    def test_infrastructure_news_reaches_the_seniors_too(self):
        # the owner, 28 Nov 2026: Infrastructure Seniors hear what the Infrastructure people hear
        self.settings(
            rows=[
                *self.COMMON_ROWS,
                row(people.INFRA, INFRA[0]),
                row(people.INFRA_SENIOR, INFRA_SENIOR[0]),
            ]
        )
        self.assertEqual(people.infra_today(), [INFRA[0], INFRA_SENIOR[0]])
        with patch("helpdesk.work_reminders.notify_users") as notify:
            told = people.tell_infra("The monitor went quiet")
        self.assertEqual(told, [INFRA[0], INFRA_SENIOR[0]])
        self.assertEqual(notify.call_args.args[0], [INFRA[0], INFRA_SENIOR[0]])
        # only to them, never the shared escalation channel (Phase 38)
        self.assertFalse(notify.call_args.kwargs["escalate"])
        # an approval nobody was given goes to both as well
        approval = frappe._dict(assigned_to=None, ticket=None, name="x", risk="normal")
        with patch.object(actions, "send_card") as card, patch(
            "helpdesk.work_reminders.notify_users"
        ):
            actions.announce(approval, "Restart bench-0015?")
        self.assertEqual(
            [c.args[0] for c in card.call_args_list], [INFRA[0], INFRA_SENIOR[0]]
        )

    def test_the_card_says_why_a_fallback_approves(self):
        # the owner, 29 Nov 2026: the card says who was passed over and why
        self.settings(
            rows=[
                *self.COMMON_ROWS,
                row(people.INFRA, INFRA[0]),
                row(people.INFRA, OTHER[0], "Fallback 1"),
            ]
        )
        make_hd_leave(INFRA[0], nowdate(), add_days(nowdate(), 2))
        payload = {"action": "restart_bench", "target": "bench-0015"}
        with patch.object(actions, "send_card"), patch(
            "helpdesk.work_reminders.notify_users"
        ):
            approval = actions.request(
                "Press", "Restart bench-0015", "", payload, user=FIRST[0]
            )
        self.assertEqual(approval.assigned_to, OTHER[0])
        self.assertTrue(
            approval.assigned_why.startswith("infrastructure (Fallback 1), because"),
            approval.assigned_why,
        )
        self.assertIn("Gopal Infra is on leave until", approval.assigned_why)
        self.assertIn(
            f"Ivan Other is asked as {approval.assigned_why}.",
            actions.card(approval)["lines"],
        )
        # nobody passed over: no such line
        frappe.db.delete("HD Leave", {"user": INFRA[0]})
        with patch.object(actions, "send_card"), patch(
            "helpdesk.work_reminders.notify_users"
        ):
            second = actions.request(
                "Press", "Restart bench-0016", "", {**payload, "target": "bench-0016"}
            )
        self.assertEqual((second.assigned_to, second.assigned_why), (INFRA[0], ""))
        self.assertEqual(actions.asked_as(second), [])

    def test_the_card_says_when_main_is_unset_or_only_the_asker(self):
        # review of #380: nobody away, yet a later level approves
        payload = {"action": "restart_bench", "target": "bench-0015"}

        def ask(target, user):
            with patch.object(actions, "send_card"), patch(
                "helpdesk.work_reminders.notify_users"
            ):
                return actions.request(
                    "Press",
                    f"Restart {target}",
                    "",
                    {**payload, "target": target},
                    user=user,
                )

        self.settings(
            rows=[*self.COMMON_ROWS, row(people.INFRA, OTHER[0], "Fallback 1")]
        )
        approval = ask("bench-0015", FIRST[0])
        self.assertEqual(approval.assigned_to, OTHER[0])
        self.assertEqual(
            approval.assigned_why,
            "infrastructure (Fallback 1), because nobody is set as infrastructure (Main)",
        )
        # Main is only the person who asked: nobody approves their own request
        self.settings(
            rows=[
                *self.COMMON_ROWS,
                row(people.INFRA, FIRST[0]),
                row(people.INFRA, OTHER[0], "Fallback 1"),
            ]
        )
        approval = ask("bench-0016", FIRST[0])
        self.assertEqual(
            approval.assigned_why,
            "infrastructure (Fallback 1), because Asha First asked for it",
        )
        # the only Infrastructure person asked: a Leader approves, and the card says why
        self.settings(rows=[*self.COMMON_ROWS, row(people.INFRA, FIRST[0])])
        approval = ask("bench-0017", FIRST[0])
        self.assertEqual(approval.assigned_to, LEAD[0])
        self.assertEqual(
            approval.assigned_why, "leader, because Asha First asked for it"
        )

    def test_agent_managers_see_alerts_only_while_standing_in_for_leaders(self):
        # review of #380: the Agent Managers see alerts only as the Leaders' stand-ins, while no
        # Leader is set (the alert chains end at them then); a set Leader takes that away
        manager = make_tasky_user(
            "manager.p380@people.example", "Mira Manager", roles=("Agent Manager",)
        )
        self.settings(rows=[r for r in self.COMMON_ROWS if r["role"] != people.LEADER])
        self.assertIn(manager, people.leaders())
        self.assertTrue(people.sees_alerts(manager))
        self.settings()
        self.assertTrue(people.sees_alerts(LEAD[0]))
        self.assertFalse(people.sees_alerts(manager))

    def test_with_no_infrastructure_working_a_leader_hears_it(self):
        self.settings(rows=[*self.COMMON_ROWS, row(people.INFRA, INFRA[0])])
        only_the_leader = patch.object(
            people,
            "working",
            side_effect=lambda users, acting=True: [u for u in users if u == LEAD[0]],
        )
        with only_the_leader:
            self.assertEqual(people.infra_today(), [LEAD[0]])
            # an alert's own messages never fall back to a Leader (they see it in their panel)
            self.assertEqual(people.infra_today(leader_fallback=False), [INFRA[0]])

    def test_a_normal_action_goes_to_infrastructure_senior_before_a_leader(self):
        # the owner, 5 Dec 2026: Infrastructure, else Infrastructure Senior, else a Leader; a
        # missing Infrastructure person never skips the senior
        payload = {"action": "restart_bench", "target": "bench-0015"}

        def ask(target, user=OTHER[0]):
            with patch.object(actions, "send_card"), patch(
                "helpdesk.work_reminders.notify_users"
            ):
                return actions.request(
                    "Press",
                    f"Restart {target}",
                    "",
                    {**payload, "target": target},
                    user=user,
                )

        # nobody in Infrastructure
        self.settings(
            rows=[*self.COMMON_ROWS, row(people.INFRA_SENIOR, INFRA_SENIOR[0])]
        )
        self.assertEqual(actions.deciders("normal"), [INFRA_SENIOR[0]])
        approval = ask("bench-0015")
        self.assertEqual(approval.assigned_to, INFRA_SENIOR[0])
        self.assertEqual(
            approval.assigned_why,
            "infrastructure senior, because nobody is set as infrastructure",
        )
        self.assertIsNone(actions.may_decide(approval, INFRA_SENIOR[0]))
        self.assertIsNone(actions.may_decide(approval, LEAD[0]))
        self.assertIn(
            "Only the Infrastructure people, Infrastructure Senior people or a Leader",
            actions.may_decide(approval, SENIOR[0]),
        )
        # the Infrastructure person is away
        self.settings(
            rows=[
                *self.COMMON_ROWS,
                row(people.INFRA, INFRA[0]),
                row(people.INFRA_SENIOR, INFRA_SENIOR[0]),
            ]
        )
        make_hd_leave(INFRA[0], nowdate(), add_days(nowdate(), 2))
        approval = ask("bench-0016")
        self.assertEqual(approval.assigned_to, INFRA_SENIOR[0])
        self.assertTrue(
            approval.assigned_why.startswith("infrastructure senior, because"),
            approval.assigned_why,
        )
        self.assertIn("Gopal Infra is on leave until", approval.assigned_why)
        frappe.db.delete("HD Leave", {"user": INFRA[0]})
        # the only Infrastructure person asked for it
        approval = ask("bench-0017", user=INFRA[0])
        self.assertEqual(approval.assigned_to, INFRA_SENIOR[0])
        self.assertEqual(
            approval.assigned_why,
            "infrastructure senior, because Gopal Infra asked for it",
        )
        # neither set: a Leader
        self.settings()
        self.assertEqual(actions.deciders("normal"), [LEAD[0]])
        self.assertEqual(ask("bench-0018").assigned_to, LEAD[0])

    def test_with_no_infrastructure_senior_a_leader_decides_heavy_actions(self):
        self.settings(rows=[*self.COMMON_ROWS, row(people.INFRA, INFRA[0])])
        # A3: a senior action can always be decided by someone
        self.assertEqual(actions.deciders("senior"), [LEAD[0]])
        self.assertIsNone(
            actions.may_decide(
                frappe._dict(requested_by=OTHER[0], risk="senior"), LEAD[0]
            )
        )

    # --- hand over someone's places ------------------------------------------------------

    def test_hand_over_moves_every_row_and_counts_first(self):
        set_customer_people(BARE, developers=[FIRST[0]], coordinators=[COORD[0]])
        counts = people.hand_over_places(COORD[0], OTHER[0], dry_run=1)
        self.assertEqual((counts["rows"], counts["approvals"]), (2, 0))
        self.assertEqual(people.coordinators(CUSTOMER), [COORD[0]])  # nothing moved yet
        people.hand_over_places(COORD[0], OTHER[0], dry_run=0)
        self.assertEqual(people.coordinators(CUSTOMER), [OTHER[0]])
        self.assertEqual(people.coordinators(BARE), [OTHER[0]])

    def test_hand_over_for_one_customer_and_twins_are_merged(self):
        set_customer_people(
            CUSTOMER, developers=[FIRST[0], SECOND[0]], coordinators=[COORD[0]]
        )
        set_customer_people(BARE, coordinators=[COORD[0]])
        counts = people.hand_over_places(
            SECOND[0], FIRST[0], customer=CUSTOMER, dry_run=0
        )
        self.assertEqual(counts["rows"], 1)
        own = {
            u
            for group in people.groups(people.DEVELOPER, "customer", CUSTOMER)
            for u in group["users"]
        }
        self.assertEqual(own, {FIRST[0]})  # one row left at each level
        people.hand_over_places(COORD[0], OTHER[0], customer=CUSTOMER, dry_run=0)
        self.assertEqual(
            people.coordinators(BARE), [COORD[0]]
        )  # another customer: untouched

    def test_hand_over_needs_two_different_enabled_people(self):
        with self.assertRaises(frappe.ValidationError):
            people.hand_over_places(COORD[0], COORD[0])

    # --- moving Phase 22's settings ------------------------------------------------------

    def test_phase_22_tables_become_rows(self):
        rows = people.rows_from_old_settings(
            {
                "approvers": [
                    frappe._dict(user="a@x.example", senior=1, active=1),
                    frappe._dict(user="b@x.example", senior=0, active=1),
                    frappe._dict(user="c@x.example", senior=0, active=0),
                ],
                "infrastructure_people": [
                    frappe._dict(user="d@x.example", senior=1, active=1)
                ],
                "deploy_notice_people": [frappe._dict(user="e@x.example", active=1)],
            }
        )
        found = {(r["role"], r["person"]) for r in rows}
        self.assertEqual(
            found,
            {
                (people.SENIOR, "a@x.example"),
                (people.FIX_APPROVER, "a@x.example"),
                (people.FIX_APPROVER, "b@x.example"),
                (people.INFRA_SENIOR, "d@x.example"),
                (people.DEPLOY, "e@x.example"),
            },
        )

    def test_developers_equal_to_the_owners_are_not_copied(self):
        same = frappe._dict(
            ticket_owner="o@x.example",
            backup_ticket_owner="b@x.example",
            custom_first_developer="o@x.example",
            custom_second_developer="b@x.example",
            coordinators=["c@x.example"],
        )
        self.assertEqual(
            [(r["role"], r["person"]) for r in people.rows_from_old_customer(same)],
            [(people.COORDINATOR, "c@x.example")],
        )
        own = frappe._dict(same, custom_first_developer="d@x.example")
        self.assertEqual(
            [
                (r["role"], r["person"], r["level"])
                for r in people.rows_from_old_customer(own)
                if r["role"] == people.DEVELOPER
            ],
            [
                (people.DEVELOPER, "d@x.example", "Main"),
                (people.DEVELOPER, "b@x.example", "Fallback 1"),
            ],
        )

    def test_one_developer_set_keeps_the_owners_in_the_other_place(self):
        only_second = frappe._dict(
            ticket_owner="a@x.example",
            backup_ticket_owner="b@x.example",
            custom_second_developer="c@x.example",
        )
        self.assertEqual(
            [
                (r["person"], r["level"])
                for r in people.rows_from_old_customer(only_second)
            ],
            [("a@x.example", "Main"), ("c@x.example", "Fallback 1")],
        )
        only_first = frappe._dict(
            ticket_owner="a@x.example",
            backup_ticket_owner="b@x.example",
            custom_first_developer="x@x.example",
        )
        self.assertEqual(
            [
                (r["person"], r["level"])
                for r in people.rows_from_old_customer(only_first)
            ],
            [("x@x.example", "Main"), ("b@x.example", "Fallback 1")],
        )

    # --- the cards and the overview ------------------------------------------------------

    def test_teams_draws_assign_to_as_a_list(self):
        card = teams.adaptive(
            {
                "title": "t",
                "inputs": [
                    {
                        "id": "person",
                        "type": "choice",
                        "label": "Assign to",
                        "choices": [["Ivan Other (0 open)", OTHER[0]]],
                    }
                ],
                "actions": [{"label": "Assign", "verb": people.ASSIGN, "data": {}}],
            }
        )
        (choice,) = [b for b in card["body"] if b["type"] == "Input.ChoiceSet"]
        self.assertEqual(
            choice["choices"], [{"title": "Ivan Other (0 open)", "value": OTHER[0]}]
        )
        self.assertIn("person", teams.CARD_INPUTS)

    def test_the_overview_shows_each_role_each_customer_and_the_empty_places(self):
        plain = (
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": "plain2.p23@people.example",
                    "first_name": "Omar",
                    "send_welcome_email": 0,
                }
            )
            .insert(ignore_permissions=True)
            .name
        )
        set_customer_people(
            BARE,
            rows=[
                row(people.DEVELOPER, plain),
                row(people.COORDINATOR, OTHER[0], until=add_days(nowdate(), -2)),
            ],
        )
        data = people.overview()
        rows = {r["customer"]: r for r in data["customers"]}
        self.assertEqual(rows[CUSTOMER]["today"], "Asha First")
        self.assertIn("Asha First", rows[CUSTOMER]["developers"])
        roles = {r["role"]: r for r in data["common"]}
        self.assertEqual(roles["Leader"]["today"], "Kavya Leader")
        warnings = " ".join(data["warnings"])
        self.assertIn("No Infrastructure people", warnings)
        self.assertIn("Omar", warnings)  # not an active agent
        self.assertIn("cover as Project Coordinator", warnings)
        self.assertNotIn("before Phase 22", warnings)
