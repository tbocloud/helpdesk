from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api import meta as meta_api
from helpdesk.integrations.crm.leads import LeadsError
from helpdesk.integrations.meta import connect, lead_ads, signing
from helpdesk.test_utils import (
    FakeGraph,
    call_lead_webhook,
    enable_meta,
    enable_meta_lead_ads,
    hold_commits,
    leadgen_payload,
    make_division,
    make_meta_connection,
    make_project,
    meta_refusal,
)

LEAD_USER = "lead.ads@meta.example"
ENQUEUE = "helpdesk.integrations.meta.lead_ads.frappe.enqueue"
ERP = "helpdesk.integrations.meta.lead_ads.leads.call"
LEAD = {
    "created_time": "2026-12-11T04:00:00+0000",
    "form_id": "form-1",
    "ad_id": "ad-1",
    "ad_name": "December offer",
    "campaign_name": "Winter leads",
    "field_data": [
        {"name": "full_name", "values": ["Anita Rao"]},
        {"name": "email", "values": ["anita@example.com"]},
        {"name": "phone_number", "values": ["+919847012345"]},
        {"name": "company_name", "values": ["Rao Traders"]},
        {"name": "which_service", "values": ["ERP", "Website"]},
    ],
}


class FakeERP:
    """The ERP site's hub leads API: records each call; `create` is what create_lead does."""

    def __init__(self, create=None, matches=None):
        self.calls = []
        self.create = create or (lambda data: {"name": "CRM-LEAD-0001"})
        self.matches = matches or []

    def __call__(self, method, **params):
        self.calls.append((method, params))
        if method == "create_lead":
            return self.create(params["data"])
        if method == "find_duplicate_leads":
            return self.matches
        return {}

    def methods(self):
        return [m for m, _ in self.calls]

    def params(self, method):
        return next(p for m, p in self.calls if m == method)


class LeadAdsCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        enable_meta()
        enable_meta_lead_ads(LEAD_USER, lead_department="Digital Sales")
        self.project = make_project("Lead Ads Client").name
        self.connection = make_meta_connection(self.project, leads_allowed=1)
        patcher = patch(ENQUEUE)
        self.enqueue = patcher.start()
        self.addCleanup(patcher.stop)

    def receive(self, leadgen_id="lead-1", page_id="page-1"):
        return call_lead_webhook(leadgen_payload(leadgen_id, page_id))

    def process(self, erp: FakeERP, leadgen_id="lead-1", lead=None):
        with (
            FakeGraph({f"GET {leadgen_id}": lead or LEAD}).patch(),
            patch(ERP, side_effect=erp),
        ):
            lead_ads.process(leadgen_id)
        return frappe.get_doc(lead_ads.LEAD, leadgen_id)


class TestTheWebhook(LeadAdsCase):
    GOOD = {"hub.mode": "subscribe", "hub.challenge": "1158201444"}

    def check(self, **args):
        return call_lead_webhook(method="GET", signature=None, args=args)

    def test_metas_check_is_answered_with_our_token_only(self):
        good = {**self.GOOD, "hub.verify_token": lead_ads.verify_token()}
        answer = self.check(**good)
        self.assertEqual(
            (answer.status_code, answer.get_data(as_text=True)), (200, "1158201444")
        )
        for args in (
            {**good, "hub.verify_token": "a guess"},
            {**good, "hub.mode": "unsubscribe"},
            {**good, "hub.challenge": "<script>alert(1)</script>"},
        ):
            with self.subTest(args=args):
                self.assertEqual(self.check(**args).status_code, 403)

    def test_a_signed_lead_is_kept_once_and_queued(self):
        self.assertEqual(self.receive().status_code, 200)
        # Meta sends a lead again when it missed the 200
        self.assertEqual(self.receive().status_code, 200)
        doc = frappe.get_doc(lead_ads.LEAD, "lead-1")
        self.assertEqual(
            (doc.status, doc.page_id, doc.form_id), ("Queued", "page-1", "form-1")
        )
        self.assertEqual(self.enqueue.call_count, 1)
        self.assertEqual(self.enqueue.call_args.kwargs["name"], "lead-1")

    def test_an_unsigned_or_wrongly_signed_body_is_refused(self):
        body = leadgen_payload("lead-x")
        for signature in (None, "sha256=00", "sign-with-other-secret"):
            with self.subTest(signature=signature):
                answer = (
                    call_lead_webhook(body, secret="other")
                    if signature == "sign-with-other-secret"
                    else call_lead_webhook(body, signature=signature)
                )
                self.assertEqual(answer.status_code, 403)
        self.assertFalse(frappe.db.exists(lead_ads.LEAD, "lead-x"))

    def test_nothing_is_kept_while_lead_ads_are_off(self):
        frappe.db.set_single_value("HD Meta Settings", "leads_enabled", 0)
        frappe.clear_cache(doctype="HD Meta Settings")
        self.assertEqual(self.receive().status_code, 200)
        self.assertFalse(frappe.db.exists(lead_ads.LEAD, "lead-1"))


class TestMakingTheLead(LeadAdsCase):
    def setUp(self):
        super().setUp()
        self.receive()

    def test_the_lead_goes_to_the_projects_company_on_the_erp_site(self):
        make_division("KSAD", "KSA")
        frappe.db.set_value("Project", self.project, "division", "KSAD")
        erp = FakeERP()
        self.process(erp)
        self.assertEqual(erp.params("create_lead")["erp_company"], "ERP KSAD")

    def test_a_new_lead_is_made_as_the_settings_person_with_the_answers_as_a_note(self):
        erp = FakeERP()
        doc = self.process(erp)
        self.assertEqual((doc.status, doc.erp_lead), ("Created", "CRM-LEAD-0001"))
        self.assertEqual(
            (doc.person_name, doc.email, doc.phone, doc.project, doc.page_name),
            (
                "Anita Rao",
                "anita@example.com",
                "+919847012345",
                self.project,
                "Client Page",
            ),
        )
        self.assertEqual(erp.methods(), ["create_lead", "add_note"])
        create = erp.params("create_lead")
        self.assertEqual(
            create["data"],
            {
                "lead_name": "Anita Rao",
                "email_id": "anita@example.com",
                "mobile_no": "+919847012345",
                "company_name": "Rao Traders",
                "source": "Meta Lead Ads",
                "tbo_department": "Digital Sales",
            },
        )
        self.assertEqual(create["acting_user"], LEAD_USER)
        self.assertIsNone(create["erp_company"], "a project without a company")
        note = erp.params("add_note")
        self.assertEqual(note["name"], "CRM-LEAD-0001")
        self.assertIn(
            "Meta lead ad on Client Page, campaign Winter leads", note["note"]
        )
        self.assertIn("which_service: ERP, Website", note["note"])

    def test_first_and_last_name_make_the_name_when_there_is_no_full_name(self):
        lead = {
            **LEAD,
            "field_data": [
                {"name": "first_name", "values": ["Anita"]},
                {"name": "last_name", "values": ["Rao"]},
                {"name": "work_phone_number", "values": ["9847012345"]},
            ],
        }
        erp = FakeERP()
        doc = self.process(erp, lead=lead)
        self.assertEqual(doc.person_name, "Anita Rao")
        data = erp.params("create_lead")["data"]
        self.assertEqual(
            (data["lead_name"], data["mobile_no"], "email_id" in data),
            ("Anita Rao", "9847012345", False),
        )

    def test_a_number_already_on_a_lead_adds_the_note_there(self):
        def refuse(data):
            raise LeadsError(
                "Possible duplicate of CRM-LEAD-0007 (Anil): it already has the number 9847012345, and a number belongs to one lead."
            )

        erp = FakeERP(
            create=refuse,
            matches=[
                {"name": "CRM-LEAD-0003", "matched_on": ["email"]},
                {"name": "CRM-LEAD-0007", "matched_on": ["phone"]},
            ],
        )
        doc = self.process(erp)
        self.assertEqual((doc.status, doc.erp_lead), ("Duplicate", "CRM-LEAD-0007"))
        self.assertEqual(erp.params("add_note")["name"], "CRM-LEAD-0007")

    def test_a_duplicate_the_person_cannot_see_keeps_the_erp_sites_words(self):
        refusal = "Possible duplicate of CRM-LEAD-0007 (Anil): it already has the number 9847012345, and a number belongs to one lead."

        def refuse(data):
            raise LeadsError(refusal)

        doc = self.process(FakeERP(create=refuse))
        self.assertEqual((doc.status, doc.error), ("Duplicate", refusal))

    def test_an_erp_refusal_fails_the_lead_and_the_hourly_job_tries_again(self):
        def down(data):
            raise LeadsError(
                "Couldn't reach the ERP site (erp.example). Try again in a minute."
            )

        doc = self.process(FakeERP(create=down))
        self.assertEqual((doc.status, doc.attempts), ("Failed", 1))
        self.assertIn("Couldn't reach the ERP site", doc.error)
        self.enqueue.reset_mock()
        lead_ads.retry_failed()
        self.assertEqual(self.enqueue.call_args.kwargs["name"], "lead-1")
        frappe.db.set_value(lead_ads.LEAD, "lead-1", "attempts", lead_ads.MAX_ATTEMPTS)
        self.enqueue.reset_mock()
        lead_ads.retry_failed()
        self.enqueue.assert_not_called()

    def test_a_meta_refusal_fails_the_lead(self):
        with (
            FakeGraph(
                {"GET lead-1": meta_refusal(100, "Unsupported get request")}
            ).patch(),
            patch(ERP, side_effect=FakeERP()) as erp,
        ):
            lead_ads.process("lead-1")
        self.assertEqual(
            frappe.db.get_value(lead_ads.LEAD, "lead-1", "status"), "Failed"
        )
        erp.assert_not_called()

    def test_a_lead_fails_while_meta_is_off(self):
        frappe.db.set_single_value("HD Meta Settings", "enabled", 0)
        frappe.clear_cache(doctype="HD Meta Settings")
        doc = self.process(FakeERP())
        self.assertEqual(doc.status, "Failed")
        self.assertIn("Meta isn't set up yet", doc.error)

    def test_a_lead_already_made_is_not_made_again(self):
        self.process(FakeERP())
        erp = FakeERP()
        self.process(erp)
        self.assertEqual(erp.calls, [])

    def test_a_page_without_lead_ads_allowed_is_ignored_until_retried(self):
        frappe.db.set_value(
            "HD Meta Connection", self.connection.name, "leads_allowed", 0
        )
        erp = FakeERP()
        doc = self.process(erp)
        self.assertEqual(doc.status, "Ignored")
        self.assertEqual(erp.calls, [])
        frappe.db.set_value(
            "HD Meta Connection", self.connection.name, "leads_allowed", 1
        )
        self.enqueue.reset_mock()
        meta_api.retry_lead("lead-1")
        self.assertEqual(
            frappe.db.get_value(lead_ads.LEAD, "lead-1", "status"), "Queued"
        )
        self.assertEqual(self.process(FakeERP()).status, "Created")

    def test_only_a_failed_or_ignored_lead_can_be_retried(self):
        self.process(FakeERP())
        with self.assertRaises(frappe.ValidationError):
            meta_api.retry_lead("lead-1")

    def test_recent_leads_and_retry_are_for_system_managers(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            meta_api.recent_leads()
        with self.assertRaises(frappe.PermissionError):
            meta_api.retry_lead("lead-1")
        frappe.set_user("Administrator")
        self.assertEqual([r["name"] for r in meta_api.recent_leads()], ["lead-1"])


class TestConnectingForLeads(LeadAdsCase):
    def sign_in(self, granted):
        state = signing.make_state("Administrator", self.project)
        routes = {
            "GET oauth/access_token": [
                {"access_token": "short"},
                {"access_token": "long-lived"},
            ],
            "GET me/permissions": {
                "data": [{"permission": s, "status": "granted"} for s in granted]
            },
        }
        with FakeGraph(routes).patch():
            connect.finish_login("code", state, "Administrator")
        return frappe.get_doc("HD Meta Connection", self.project)

    def pick_page(self, subscribe):
        graph = FakeGraph(
            {
                "GET me/accounts": {
                    "data": [
                        {
                            "id": "page-1",
                            "name": "Client Page",
                            "access_token": "page-token",
                            "tasks": ["CREATE_CONTENT"],
                        }
                    ]
                },
                "POST page-1/subscribed_apps": subscribe,
            }
        )
        with graph.patch():
            connection = connect.select_page(self.project, "page-1")
        return connection, graph

    def test_the_sign_in_asks_for_the_lead_ads_permissions_only_when_on(self):
        self.assertTrue(set(connect.LEAD_SCOPES) <= set(connect.scopes()))
        self.assertEqual(len(connect.scopes()), len(set(connect.scopes())))
        frappe.db.set_single_value("HD Meta Settings", "leads_enabled", 0)
        frappe.clear_cache(doctype="HD Meta Settings")
        self.assertFalse(set(connect.LEAD_SCOPES) & set(connect.scopes()))

    def test_a_client_who_allows_them_gets_their_page_subscribed(self):
        connection = self.sign_in(connect.SCOPES + connect.LEAD_SCOPES)
        self.assertTrue(connection.leads_allowed)
        connection, graph = self.pick_page({"success": True})
        self.assertIn(
            ("POST", "page-1/subscribed_apps", {"subscribed_fields": "leadgen"}),
            graph.calls,
        )
        self.assertFalse(connection.leads_error)
        self.assertTrue(meta_api.connection_summary(self.project)["leads_allowed"])

    def test_a_client_who_declines_them_still_connects(self):
        connection = self.sign_in(connect.SCOPES)
        self.assertFalse(connection.leads_allowed)
        connection, graph = self.pick_page({"success": True})
        self.assertEqual(connection.status, "Connected")
        self.assertNotIn("POST", [m for m, _p, _q in graph.calls])

    def test_a_refused_subscription_is_kept_and_the_page_still_connects(self):
        self.sign_in(connect.SCOPES + connect.LEAD_SCOPES)
        connection, _graph = self.pick_page(meta_refusal(200, "Permissions error", 403))
        self.assertEqual(connection.status, "Connected")
        self.assertIn(
            "didn't let the hub receive this Page's leads", connection.leads_error
        )


class TestLeadAdsSettings(LeadAdsCase):
    def test_lead_ads_need_a_person_who_is_not_administrator(self):
        for user, words in (
            (None, "pick the person"),
            ("Administrator", "Administrator"),
        ):
            with self.subTest(user=user):
                settings = frappe.get_doc("HD Meta Settings")
                settings.lead_user = user
                with self.assertRaises(frappe.ValidationError) as caught:
                    settings.save(ignore_permissions=True)
                self.assertIn(words, str(caught.exception))

    def test_the_page_shows_the_webhook_address_and_token(self):
        payload = meta_api.get_lead_settings()
        self.assertTrue(payload["webhook_url"].endswith(lead_ads.WEBHOOK_PATH))
        self.assertEqual(payload["verify_token"], lead_ads.verify_token())
        self.assertEqual(payload["settings"]["lead_user"], LEAD_USER)
        self.assertTrue(payload["meta_enabled"])

    def test_the_page_saves_only_its_own_fields(self):
        saved = meta_api.save_lead_settings(
            {"lead_department": "Website", "app_id": "999", "enabled": 0}
        )
        self.assertEqual(saved["settings"]["lead_department"], "Website")
        settings = frappe.get_doc("HD Meta Settings")
        self.assertEqual((settings.app_id, settings.enabled), ("123456", 1))

    def test_the_meta_page_leaves_the_lead_fields_alone(self):
        meta_api.save_settings({"lead_user": None, "leads_enabled": 0})
        settings = frappe.get_doc("HD Meta Settings")
        self.assertEqual((settings.leads_enabled, settings.lead_user), (1, LEAD_USER))

    def test_the_lead_ads_page_is_for_system_managers(self):
        frappe.set_user("Guest")
        for call in (
            meta_api.get_lead_settings,
            lambda: meta_api.save_lead_settings({"lead_department": "X"}),
        ):
            with self.assertRaises(frappe.PermissionError):
                call()


class TestTheProjectsLeadDepartment(LeadAdsCase):
    DEPARTMENTS = [
        {"name": "StayVeX", "department_name": "StayVeX", "is_active": 1},
        {"name": "GrowthX", "department_name": "GrowthX", "is_active": 1},
        {"name": "Old", "department_name": "Old", "is_active": 0},
    ]

    def erp(self):
        erp = FakeERP()
        departments = self.DEPARTMENTS

        def answer(method, **params):
            if method == "get_lead_departments":
                erp.calls.append((method, params))
                return departments
            return erp(method, **params)

        return erp, answer

    def test_the_active_departments_of_the_projects_site_are_offered(self):
        erp, answer = self.erp()
        with patch(ERP, side_effect=answer):
            options = meta_api.lead_departments(self.project)
        self.assertEqual([o["value"] for o in options], ["StayVeX", "GrowthX"])
        self.assertEqual(erp.params("get_lead_departments")["acting_user"], LEAD_USER)

    def test_the_projects_department_wins_over_the_default(self):
        _erp, answer = self.erp()
        with patch(ERP, side_effect=answer):
            summary = meta_api.set_lead_department(self.project, "StayVeX")
        self.assertEqual(summary["lead_department"], "StayVeX")
        self.receive()
        erp = FakeERP()
        self.process(erp)
        self.assertEqual(erp.params("create_lead")["data"]["tbo_department"], "StayVeX")

    def test_clearing_it_goes_back_to_the_default(self):
        frappe.db.set_value(
            "HD Meta Connection", self.project, "lead_department", "StayVeX"
        )
        meta_api.set_lead_department(self.project, "")
        self.receive()
        erp = FakeERP()
        self.process(erp)
        self.assertEqual(
            erp.params("create_lead")["data"]["tbo_department"], "Digital Sales"
        )

    def test_a_closed_or_unknown_department_is_refused(self):
        _erp, answer = self.erp()
        for department in ("Old", "Nowhere"):
            with self.subTest(department=department), patch(
                ERP, side_effect=answer
            ), self.assertRaises(frappe.ValidationError):
                meta_api.set_lead_department(self.project, department)
        self.assertFalse(
            frappe.db.get_value("HD Meta Connection", self.project, "lead_department")
        )
