# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from helpdesk.api import content_portal
from helpdesk.test_utils import (
    add_contact_in_customer,
    create_customer,
    get_reminder_messages,
    hold_commits,
    make_content_post,
    make_portal_contact,
    make_tasky_user,
    run_as_user,
    set_content_settings,
)

CUSTOMER = "Al Noor Trading LLC"
OTHER_CUSTOMER = "Gulf Star Logistics"
CLIENT_EMAIL = "fatima.rashid@alnoor-portal.example"
SHARED_EMAIL = "marketing@shared-portal.example"
WRITER = ("writer@agency-portal.example", "Nisha Writer")
# an agent outside the content team: may open the customer, not change posts
SUPPORT_AGENT = ("support@agency-portal.example", "Vivek Support")


class TestContentPortal(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        create_customer(CUSTOMER)
        create_customer(OTHER_CUSTOMER)
        make_portal_contact(CUSTOMER, CLIENT_EMAIL)
        set_content_settings(enable_client_portal=1)
        frappe.cache.delete_value(content_portal.otp_key(CLIENT_EMAIL))

    def post(self, title, status="Client Review", customer=CUSTOMER, **kwargs):
        return make_content_post(
            title,
            customer,
            status=status,
            publish_on=add_to_date(now_datetime(), days=3),
            **kwargs,
        )

    def signed_in(self, email=CLIENT_EMAIL):
        session = {
            "email": email,
            "customers": content_portal.customers_for_email(email),
        }
        return patch.object(content_portal, "get_session", return_value=session)

    # ------------------------------------------------------------ identity --

    def test_email_reaches_every_customer_it_is_a_contact_of(self):
        make_portal_contact(OTHER_CUSTOMER, SHARED_EMAIL)
        contact = frappe.db.get_value("Contact", {"email_id": SHARED_EMAIL}, "name")
        add_contact_in_customer(frappe.get_doc("HD Customer", CUSTOMER), contact)

        self.assertEqual(
            content_portal.customers_for_email(SHARED_EMAIL.upper()),
            sorted([CUSTOMER, OTHER_CUSTOMER]),
        )
        self.assertEqual(content_portal.customers_for_email("nobody@x.example"), [])

    # ----------------------------------------------------------------- otp --

    def test_unknown_email_gets_the_same_answer_but_no_code(self):
        known = content_portal.request_code(CLIENT_EMAIL)
        unknown = content_portal.request_code("stranger@x.example")

        self.assertTrue(known["success"] and unknown["success"])
        self.assertTrue(frappe.cache.get_value(content_portal.otp_key(CLIENT_EMAIL)))
        self.assertFalse(
            frappe.cache.get_value(content_portal.otp_key("stranger@x.example"))
        )

    def test_resend_waits_for_cooldown(self):
        content_portal.request_code(CLIENT_EMAIL)
        again = content_portal.request_code(CLIENT_EMAIL)
        self.assertFalse(again["success"])

    def test_code_signs_in_once_and_locks_after_wrong_tries(self):
        content_portal.request_code(CLIENT_EMAIL)
        code = frappe.cache.get_value(content_portal.otp_key(CLIENT_EMAIL))["otp"]
        wrong = "000000" if code != "000000" else "111111"

        with patch.object(content_portal, "start_session") as start:
            self.assertFalse(content_portal.verify_code(CLIENT_EMAIL, wrong)["success"])
            self.assertTrue(content_portal.verify_code(CLIENT_EMAIL, code)["success"])
            start.assert_called_once_with(CLIENT_EMAIL, [CUSTOMER], [])
            # used up
            self.assertFalse(content_portal.verify_code(CLIENT_EMAIL, code)["success"])

        frappe.cache.delete_value(content_portal.otp_key(CLIENT_EMAIL))
        frappe.cache.set_value(
            content_portal.otp_key(CLIENT_EMAIL),
            {
                "otp": code,
                "sent_at": str(now_datetime()),
                "attempts": content_portal.OTP_MAX_ATTEMPTS,
            },
            expires_in_sec=60,
        )
        with patch.object(content_portal, "start_session") as start:
            self.assertFalse(content_portal.verify_code(CLIENT_EMAIL, code)["success"])
            start.assert_not_called()

    def test_portal_off_refuses_sign_in(self):
        set_content_settings(enable_client_portal=0)
        with self.assertRaises(frappe.PermissionError):
            content_portal.request_code(CLIENT_EMAIL)

    # ---------------------------------------------------------------- data --

    def test_client_sees_only_client_stage_posts_and_safe_fields(self):
        review = self.post("Eid offer", writer="Administrator")
        self.post("Internal draft", status="Drafting")
        self.post("Other client's post", customer=OTHER_CUSTOMER)

        posts = content_portal.get_portal_posts(CUSTOMER, {"customers": [CUSTOMER]})

        self.assertEqual([p.name for p in posts], [review.name])
        self.assertNotIn("writer", posts[0])
        self.assertEqual(posts[0].images, [])

    # ------------------------------------------------------------- actions --

    def test_approve_records_the_decision(self):
        post = self.post("Eid offer")
        with self.signed_in():
            content_portal.approve(post.name)

        post.reload()
        self.assertEqual(post.status, "Approved")
        self.assertTrue(post.client_decided_on)
        self.assertTrue(
            frappe.db.exists(
                "Comment",
                {"reference_name": post.name, "content": ("like", f"%{CLIENT_EMAIL}%")},
            )
        )

    def test_request_changes_needs_notes_and_keeps_them(self):
        post = self.post("Eid offer")
        with self.signed_in():
            with self.assertRaises(frappe.ValidationError):
                content_portal.request_changes(post.name, "  ")
            content_portal.request_changes(post.name, "Use the green logo")

        post.reload()
        self.assertEqual(post.status, "Changes Requested")
        self.assertEqual(post.client_feedback, "Use the green logo")

    def test_approve_many_skips_decided_posts(self):
        waiting = self.post("Carousel 1")
        approved = self.post("Carousel 2", status="Approved")
        with self.signed_in():
            result = content_portal.approve_many([waiting.name, approved.name])

        self.assertEqual(result["approved"], [waiting.name])
        self.assertEqual(result["statuses"], {waiting.name: "Approved"})

    def test_cannot_touch_other_customers_or_internal_posts(self):
        other = self.post("Not yours", customer=OTHER_CUSTOMER)
        draft = self.post("Not ready", status="Drafting")
        with self.signed_in():
            for post in (other, draft):
                with self.assertRaises(frappe.DoesNotExistError):
                    content_portal.approve(post.name)
                with self.assertRaises(frappe.DoesNotExistError):
                    content_portal.add_comment(post.name, "hello")

    def test_decided_post_cannot_be_approved_again(self):
        post = self.post("Already live", status="Scheduled")
        with self.signed_in():
            with self.assertRaises(frappe.ValidationError):
                content_portal.approve(post.name)

    def test_signed_out_client_is_refused(self):
        post = self.post("Eid offer")
        with patch.object(content_portal, "get_session", return_value=None):
            with self.assertRaises(frappe.AuthenticationError):
                content_portal.approve(post.name)

    # -------------------------------------------------------------- agents --

    def test_share_needs_a_valid_email(self):
        self.assertEqual(content_portal.portal_emails(CUSTOMER), [CLIENT_EMAIL])
        with self.assertRaises(frappe.ValidationError):
            content_portal.send_portal_access(CUSTOMER, "not an email")

        result = content_portal.send_portal_access(CUSTOMER, CLIENT_EMAIL)
        self.assertTrue(result["success"])

    def test_sharing_to_a_new_email_makes_it_a_contact(self):
        new_email = "owner@alnoor-portal.example"
        content_portal.send_portal_access(CUSTOMER, new_email.upper())

        self.assertIn(new_email, content_portal.portal_emails(CUSTOMER))
        self.assertEqual(content_portal.customers_for_email(new_email), [CUSTOMER])
        self.assertTrue(frappe.cache.get_value(content_portal.otp_key(new_email)))
        # a second share reuses the contact instead of adding it again
        frappe.cache.delete_value(content_portal.otp_key(new_email))
        content_portal.send_portal_access(CUSTOMER, new_email)
        self.assertEqual(content_portal.portal_emails(CUSTOMER).count(new_email), 1)


class TestManagerApproval(FrappeTestCase):
    """Posts go to a manager in the portal before the client sees them."""

    MANAGER = "lead@agency-portal.example"
    OTHER_MANAGER = "second@agency-portal.example"

    def setUp(self):
        hold_commits(self)
        create_customer(CUSTOMER)
        make_portal_contact(CUSTOMER, CLIENT_EMAIL)
        set_content_settings(enable_client_portal=1)
        for email in (self.MANAGER, self.OTHER_MANAGER, CLIENT_EMAIL):
            frappe.cache.delete_value(content_portal.otp_key(email))

    def post(self, title, status="Design", days=3):
        return make_content_post(
            title,
            CUSTOMER,
            status=status,
            publish_on=add_to_date(now_datetime(), days=days),
        )

    def manager_session(self, email=None):
        session = {"email": email or self.MANAGER, "customers": [], "branches": []}
        return patch.object(content_portal, "get_session", return_value=session)

    def send(self, *posts, emails=None):
        return content_portal.send_for_manager_approval(
            [p.name for p in posts], [self.MANAGER] if emails is None else emails
        )

    def test_sending_puts_posts_in_internal_review_and_emails_every_manager(self):
        first, second = self.post("Eid offer"), self.post("Reel", status="Idea")
        with patch.object(frappe, "sendmail") as sendmail:
            result = self.send(
                first, second, emails=[self.MANAGER.upper(), self.OTHER_MANAGER]
            )

        self.assertEqual(result["sent"], 2)
        self.assertEqual(result["emailed"], [self.MANAGER, self.OTHER_MANAGER])
        for post in (first, second):
            post.reload()
            self.assertEqual(post.status, "Internal Review")
            self.assertEqual(
                [row.email for row in post.manager_approvers],
                [self.MANAGER, self.OTHER_MANAGER],
            )
            self.assertEqual(post.manager_requested_by, frappe.session.user)
        for email in (self.MANAGER, self.OTHER_MANAGER):
            self.assertTrue(frappe.cache.get_value(content_portal.otp_key(email)))
        # the link opens the manager's list, even for an address that is also a client
        message = sendmail.call_args.kwargs["message"]
        self.assertIn("customer=__manager__", message)
        self.assertIn("24 hours", message)

    def test_sending_needs_a_manager_and_a_post_still_being_made(self):
        post = self.post("Eid offer")
        with self.assertRaises(frappe.ValidationError):
            self.send(post, emails=[])
        with self.assertRaises(frappe.ValidationError):
            self.send(post, emails=["not an email"])
        with self.assertRaises(frappe.ValidationError):
            self.send(self.post("Live", status="Published"))

    def test_manager_signs_in_and_sees_only_the_posts_sent_to_them(self):
        mine = self.post("Eid offer")
        self.post("Not sent")
        self.send(mine)
        frappe.cache.delete_value(content_portal.otp_key(self.MANAGER))

        self.assertTrue(content_portal.request_code(self.MANAGER)["success"])
        self.assertTrue(frappe.cache.get_value(content_portal.otp_key(self.MANAGER)))
        session = {"email": self.MANAGER, "customers": [], "branches": []}
        self.assertEqual(
            content_portal.session_accounts(session), [content_portal.MANAGER_ACCOUNT]
        )
        posts = content_portal.get_portal_posts(content_portal.MANAGER_ACCOUNT, session)
        self.assertEqual([p.name for p in posts], [mine.name])
        self.assertEqual(posts[0].customer, CUSTOMER)
        with self.manager_session(self.OTHER_MANAGER):
            with self.assertRaises(frappe.DoesNotExistError):
                content_portal.approve(mine.name)

    def test_with_a_see_every_list_others_see_only_what_they_sent(self):
        sender = make_tasky_user(*WRITER, roles=("DM Coordinator",))
        theirs = self.post("Sent by the writer")
        run_as_user(sender, lambda: self.send(theirs))
        ours = self.post("Sent by the admin")
        self.send(ours)
        set_content_settings(all_approvals_emails=self.OTHER_MANAGER)

        def visible(email):
            session = {"email": email, "customers": [], "branches": []}
            posts = content_portal.get_portal_posts(
                content_portal.MANAGER_ACCOUNT, session
            )
            return {p.name: p for p in posts}

        # the head of approvals sees and decides on every post, though not sent to them
        every = visible(self.OTHER_MANAGER)
        self.assertEqual(set(every), {theirs.name, ours.name})
        self.assertTrue(every[theirs.name].can_decide)
        self.assertEqual(every[theirs.name].sent_by, WRITER[1])
        # the manager it was sent to, who sent none, no longer sees them
        self.assertEqual(visible(self.MANAGER), {})
        # whoever sent it follows it, but the managers decide
        own = visible(sender)
        self.assertEqual(set(own), {theirs.name})
        self.assertFalse(own[theirs.name].can_decide)
        with self.manager_session(sender):
            with self.assertRaises(frappe.PermissionError):
                content_portal.approve(theirs.name)
            self.assertEqual(content_portal.approve_many([theirs.name])["approved"], [])
        with self.manager_session(self.OTHER_MANAGER):
            content_portal.approve(theirs.name)
        self.assertEqual(
            frappe.db.get_value("HD Content Post", theirs.name, "status"),
            "Manager Approved",
        )

    def test_manager_approves_one_or_many(self):
        one, two, three = (self.post(t) for t in ("One", "Two", "Three"))
        self.send(one, two, three)
        with self.manager_session():
            self.assertEqual(
                content_portal.approve(one.name)["status"], "Manager Approved"
            )
            result = content_portal.approve_many([one.name, two.name, three.name])
            content_portal.add_comment(two.name, "Looks good")

        self.assertEqual(result["approved"], [two.name, three.name])
        one.reload()
        self.assertEqual(one.status, "Manager Approved")
        self.assertEqual(one.manager_decided_by, self.MANAGER)
        self.assertTrue(one.manager_decided_on)
        self.assertTrue(
            frappe.db.exists(
                "Comment",
                {"reference_name": two.name, "comment_by": f"{self.MANAGER} (manager)"},
            )
        )

    def test_manager_requests_changes_and_the_client_never_sees_them(self):
        post = self.post("Eid offer")
        self.send(post)
        with self.manager_session():
            with self.assertRaises(frappe.ValidationError):
                content_portal.request_changes(post.name, "  ")
            result = content_portal.request_changes(post.name, "Smaller logo")

        self.assertEqual(result["status"], "Changes Requested")
        post.reload()
        self.assertEqual(post.manager_feedback, "Smaller logo")
        self.assertEqual(post.manager_decision, "Changes Requested")
        self.assertEqual(post.manager_decided_by, self.MANAGER)
        self.assertFalse(post.client_feedback)
        # the manager's notes stay in the building; the client's portal skips the post
        self.assertNotIn("manager_feedback", content_portal.CLIENT_FIELDS)
        self.assertEqual(
            content_portal.get_portal_posts(CUSTOMER, {"customers": [CUSTOMER]}), []
        )
        # the portal email shows it as not approved, with the notes, and can't send it
        access = content_portal.get_portal_access(CUSTOMER)
        self.assertEqual(access["ready"], [])
        self.assertEqual(
            [(p.name, p.manager_feedback) for p in access["not_approved"]],
            [(post.name, "Smaller logo")],
        )
        # a new round for the manager starts clean
        self.send(post)
        post.reload()
        self.assertFalse(post.manager_feedback)
        self.assertFalse(post.manager_decision)

    def test_manager_rejects_with_a_reason_and_the_post_stays_with_the_team(self):
        make_tasky_user(*WRITER)
        post = self.post("Eid offer")
        post.db_set("writer", WRITER[0])
        self.send(post)
        with self.manager_session():
            with self.assertRaises(frappe.ValidationError):
                content_portal.reject(post.name, " ")
            self.assertEqual(
                content_portal.reject(post.name, "Wrong offer")["status"],
                "Manager Rejected",
            )
            # decided: it can't be approved or rejected again
            with self.assertRaises(frappe.ValidationError):
                content_portal.approve(post.name)

        post.reload()
        self.assertEqual(post.status, "Manager Rejected")
        self.assertEqual(post.manager_decision, "Rejected")
        self.assertEqual(post.manager_feedback, "Wrong offer")
        # unlike Changes Requested, the writer's part doesn't reopen and they aren't told
        self.assertFalse(
            [
                m
                for m in get_reminder_messages(WRITER[0], post.name)
                if "Manager Rejected" in m
            ]
        )
        # the portal email lists it as not approved, with the reason
        self.assertEqual(
            [
                (p.name, p.status)
                for p in content_portal.get_portal_access(CUSTOMER)["not_approved"]
            ],
            [(post.name, "Manager Rejected")],
        )
        client = {"email": CLIENT_EMAIL, "customers": [CUSTOMER], "branches": []}
        self.assertEqual(content_portal.get_portal_posts(CUSTOMER, client), [])
        with patch.object(content_portal, "get_session", return_value=client):
            with self.assertRaises(frappe.DoesNotExistError):
                content_portal.approve(post.name)
        # the team can rework it and send it to a manager again
        self.send(post)
        post.reload()
        self.assertEqual(post.status, "Internal Review")

    def test_after_a_send_back_a_client_request_for_changes_is_the_clients(self):
        post = self.post("Eid offer")
        self.send(post)
        with self.manager_session():
            content_portal.reject(post.name, "Wrong offer")
        post.reload()
        post.status = "Client Review"
        post.save()
        client = {"email": CLIENT_EMAIL, "customers": [CUSTOMER], "branches": []}
        with patch.object(content_portal, "get_session", return_value=client):
            content_portal.request_changes(post.name, "New photo")

        post.reload()
        self.assertEqual(post.client_feedback, "New photo")
        self.assertFalse(post.manager_feedback)
        self.assertEqual(
            [p.name for p in content_portal.get_portal_posts(CUSTOMER, client)],
            [post.name],
        )
        self.assertTrue(content_portal.session_sees(client, post))

    def test_a_manager_who_sent_it_back_does_not_see_the_rework_until_asked_again(self):
        post = self.post("Eid offer")
        self.send(post)
        with self.manager_session():
            content_portal.request_changes(post.name, "Smaller logo")
        post.reload()
        # the reworked post lands in Internal Review again without a new request
        post.status = "Internal Review"
        post.save()

        self.assertEqual(content_portal.manager_posts(self.MANAGER), [])
        with self.manager_session():
            with self.assertRaises(frappe.DoesNotExistError):
                content_portal.approve(post.name)
        self.send(post)
        self.assertEqual(content_portal.manager_posts(self.MANAGER), [post.name])

    def test_approve_many_skips_a_post_another_manager_sent_back(self):
        sent_back, waiting = self.post("One"), self.post("Two")
        self.send(sent_back, waiting, emails=[self.MANAGER, self.OTHER_MANAGER])
        with self.manager_session(self.OTHER_MANAGER):
            content_portal.reject(sent_back.name, "Off brand")
        with self.manager_session():
            result = content_portal.approve_many([sent_back.name, waiting.name])

        self.assertEqual(result["approved"], [waiting.name])

    def test_a_rejected_post_cant_be_published_or_approved(self):
        post = self.post("Eid offer")
        self.send(post)
        with self.manager_session():
            content_portal.reject(post.name, "Wrong offer")

        for status in ("Published", "Approved", "Scheduled"):
            post = frappe.get_doc("HD Content Post", post.name)
            post.status = status
            post.published_url = "https://instagram.example/p/1"
            with self.assertRaisesRegex(frappe.ValidationError, "rejected"):
                post.save()
        # reworked, it goes back to the manager as before
        post = frappe.get_doc("HD Content Post", post.name)
        post.status = "Internal Review"
        post.save()

    def test_approval_records_the_decision(self):
        post = self.post("Eid offer")
        self.send(post)
        with self.manager_session():
            content_portal.approve(post.name)
        post.reload()
        self.assertEqual(post.manager_decision, "Approved")

    def test_client_portal_email_sends_manager_approved_posts_on(self):
        approved, waiting = self.post("Approved"), self.post("Waiting")
        self.send(approved, waiting)
        with self.manager_session():
            content_portal.approve(approved.name)

        access = content_portal.get_portal_access(CUSTOMER)
        self.assertEqual([p.name for p in access["ready"]], [approved.name])
        self.assertEqual([p.name for p in access["not_approved"]], [waiting.name])
        self.assertEqual(access["in_review"], [])
        with patch.object(frappe, "sendmail") as sendmail:
            result = content_portal.send_portal_access(CUSTOMER, CLIENT_EMAIL)

        self.assertEqual(result["sent_to_client"], 1)
        # the client's link opens their own account
        self.assertIn("customer=Al%20Noor", sendmail.call_args.kwargs["message"])
        self.assertEqual(
            frappe.db.get_value("HD Content Post", approved.name, "status"),
            "Client Review",
        )
        self.assertEqual(
            frappe.db.get_value("HD Content Post", waiting.name, "status"),
            "Internal Review",
        )
        # the manager's list empties once it's the client's
        self.assertEqual(content_portal.manager_posts(self.MANAGER), [waiting.name])
        # and the next portal email shows it as waiting for the client
        access = content_portal.get_portal_access(CUSTOMER)
        self.assertEqual([p.name for p in access["in_review"]], [approved.name])
        # an agent outside the content team doesn't see the client's posts listed
        make_tasky_user(*SUPPORT_AGENT)
        access = run_as_user(
            SUPPORT_AGENT[0], lambda: content_portal.get_portal_access(CUSTOMER)
        )
        self.assertEqual(access["in_review"], [])

    def test_portal_email_offers_the_periods_posts_and_sends_the_picked(self):
        picked, other = self.post("Picked"), self.post("Next month", days=40)
        self.send(picked, other)
        with self.manager_session():
            content_portal.approve_many([picked.name, other.name])

        access = content_portal.get_portal_access(
            CUSTOMER, start=nowdate(), end=add_days(nowdate(), 10)
        )
        self.assertEqual([p.name for p in access["ready"]], [picked.name])
        result = content_portal.send_portal_access(
            CUSTOMER, CLIENT_EMAIL, posts=f'["{picked.name}"]'
        )

        self.assertEqual(result["sent_to_client"], 1)
        for post, status in ((picked, "Client Review"), (other, "Manager Approved")):
            self.assertEqual(
                frappe.db.get_value("HD Content Post", post.name, "status"), status
            )


class TestContentSettingsTemplates(FrappeTestCase):
    def setUp(self):
        hold_commits(self)

    def test_unknown_placeholder_is_refused(self):
        settings = frappe.get_single("HD Content Settings")
        settings.missed_post_subject = "Missed {campaign_name}"
        with self.assertRaises(frappe.ValidationError):
            settings.save()

    def test_render_falls_back_to_default_and_escapes_values(self):
        settings = frappe.get_single("HD Content Settings")
        settings.missed_post_subject = ""
        settings.missed_post_message = "<p>{title} {unknown}</p>"
        subject, message = settings.render(
            "missed_post", {"title": "<b>Sale</b>", "customer": "Al Noor"}
        )
        self.assertIn("Al Noor", subject)
        self.assertEqual(message, "<p>&lt;b&gt;Sale&lt;/b&gt; {unknown}</p>")


class TestPortalPage(FrappeTestCase):
    def setUp(self):
        hold_commits(self)

    def test_page_has_one_portal_script_and_an_icon(self):
        from helpdesk.www.content_portal import get_context

        frappe.db.set_single_value("HD Content Settings", "enable_client_portal", 1)
        context = get_context(frappe._dict())
        html = frappe.render_template("helpdesk/www/content-portal.html", context)

        # a duplicated renderPortal once left the script unparseable and the page blank
        self.assertEqual(html.count("function renderPortal("), 1)
        self.assertEqual(html.count("function renderSignIn("), 1)
        self.assertIn(f'<link rel="icon" href="{context.favicon}"', html)
