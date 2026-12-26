# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""AI models and the TBO AI gateway, after the review of PR #364: a refused gateway write keeps
what worked, the usage read keeps whole days in rows of their own, the pages count each source
for what it says, and the gateway switch never leaves a job without a key.

The benchmark source test needs the HDS Public Benchmark change migrated (its column grows to
500 characters)."""

from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase
from frappe.utils import nowdate

from helpdesk import ai_engine, ai_gateway, ai_models
from helpdesk.test_utils import hold_commits, set_ai_providers
from helpdesk.tests import ai_setup

LOG = "HDS AI Usage Log"
PRICING = "HDS Model Pricing"
PROVIDER = "HDS AI Provider"
DAY = "HDS Gateway Usage Day"
DEEPSEEK = "DeepSeek"
DEEPSEEK_KEY = "sk-deepseek-review-123456"
QWEN_KEY = "sk-qwen-review-123456"
GATEWAY = "https://gw.test"
GATEWAY_KEY = "sk-tbo-support-gateway-0002"
ADMIN_KEY = "sk-gateway-admin-0002"

REPORT = [
    {"case": {"id": "A1"}, "right": True, "minutes": 4, "costUsd": 0.5},
    {"case": {"id": "A2"}, "right": False, "minutes": 6, "costUsd": 0.3},
]
FULL_MARKS = [{**REPORT[0]}, {**REPORT[1], "right": True}]
DRAFT = (
    "Hello Asha, thank you for writing to us. The invoice total was wrong because the tax "
    "template was missing on the item. We have added the template and the total is right now. "
    "Please open the invoice again and tell us if anything still looks wrong."
)


def set_hub(**values):
    doc = frappe.get_doc("HDS Hub Settings")
    doc.update(values)
    doc.save(ignore_permissions=True)


def add_provider(name=DEEPSEEK, url="https://api.deepseek.test", key=DEEPSEEK_KEY):
    return ai_setup.save_provider(
        {"name": name, "style": "OpenAI-compatible", "url": url, "key": key, "new": 1}
    )


def add_model(model, provider, **more):
    return ai_setup.save_model(
        {"model": model, "provider": provider, "listed": 1, "new": 1, **more}
    )


def log(model, **more):
    return frappe.get_doc(
        {
            "doctype": LOG,
            "model": model,
            "provider": "OpenAI",
            "job": "triage",
            "status": "Success",
            "duration_ms": 1200,
            "estimated_cost_usd": 0.01,
            "input_tokens": 100,
            "output_tokens": 20,
            **more,
        }
    ).insert(ignore_permissions=True)


def gateway_call(model="openai/gpt-5.6-luna", user="dev@example.com", **more):
    """One call as the gateway's usage log lists it."""
    return {
        "request_id": frappe.generate_hash(length=8),
        "model": model,
        "model_group": "tbo-default",
        "custom_llm_provider": model.split("/")[0] if "/" in model else "",
        "user": user,
        "spend": 0.02,
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "request_duration_ms": 2000,
        "status": "success",
        **more,
    }


def failed_calls(model, count):
    return [
        gateway_call(
            model,
            status="failure",
            metadata={"error_information": {"error_class": "RateLimitError"}},
        )
        for _i in range(count)
    ]


def answered(status=200, body=None):
    return MagicMock(
        ok=status < 400, status_code=status, json=MagicMock(return_value=body or {})
    )


def posted(admin, path):
    """What TBO Support posted to one of the gateway's admin paths, in order."""
    return [
        c.kwargs["json"]
        for c in admin.call_args_list
        if c.args == ("POST", GATEWAY + path)
    ]


def patched(admin, path):
    """What TBO Support changed in place on one of the gateway's admin paths, in order."""
    return [
        c.kwargs["json"]
        for c in admin.call_args_list
        if c.args == ("PATCH", GATEWAY + path)
    ]


def refuse_new_models(admin, when):
    """The gateway refuses a new model when `when(its litellm_params)` says so; every other
    admin call answers."""

    def answer(method, url, **kwargs):
        if (method, url) == ("POST", GATEWAY + "/model/new") and when(
            kwargs["json"]["litellm_params"]
        ):
            return answered(503)
        return answered()

    admin.side_effect = answer


class ReviewCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        for doctype in (
            LOG,
            DAY,
            PRICING,
            PROVIDER,
            "HDS Model Eval Run",
            "HDS Model Eval Request",
            "HDS AI Quality Event",
            "HDS Public Benchmark",
        ):
            frappe.db.delete(doctype)
        ai_engine.forget_provider(DEEPSEEK)
        ai_engine.forget_provider("Qwen")
        frappe.cache.delete_keys("ai_engine:month_tokens:")
        self.forget_gateway()
        self.addCleanup(self.forget_gateway)
        # the providers called straight, no job rows; everything here is rolled back
        set_ai_providers(ai_jobs=[], gateway_for_all=0)

    def forget_gateway(self):
        frappe.cache.delete_value(
            [
                ai_gateway.ALIVE_KEY,
                ai_gateway.KEY_WORKS_KEY,
                ai_gateway.DOWN_KEY,
                ai_gateway.DOWN_ALERT_KEY,
            ]
        )

    def patch_admin(self):
        """The gateway's admin API (requests.request); it answers unless a test says otherwise."""
        admin = patch("requests.request", return_value=answered())
        self.addCleanup(admin.stop)
        return admin.start()


class GatewayCase(ReviewCase):
    """Every call goes through the gateway, which answers and takes TBO Support's key."""

    def setUp(self):
        super().setUp()
        set_hub(
            gateway_url=GATEWAY,
            gateway_key=GATEWAY_KEY,
            gateway_admin_key=ADMIN_KEY,
            gateway_for_all=1,
        )
        frappe.cache.set_value(ai_gateway.ALIVE_KEY, 1)
        frappe.cache.set_value(ai_gateway.KEY_WORKS_KEY, 1)
        ai_engine.forget_provider(ai_gateway.SLOT)
        self.admin = self.patch_admin()


class TestUsageRowKeys(ReviewCase):
    """Finding 1: a day's row key holds everything its totals are grouped by."""

    def test_two_providers_of_one_model_are_two_rows(self):
        calls = [
            gateway_call("openai/gpt-x"),
            gateway_call("azure/gpt-x"),
            gateway_call("azure/gpt-x"),
        ]

        self.assertEqual(ai_gateway.store_day(nowdate(), calls), 2)

        rows = frappe.get_all(
            DAY,
            fields=["model", "gateway_provider", "requests", "day_key"],
            order_by="gateway_provider asc",
        )
        self.assertEqual(
            [(r.model, r.gateway_provider, r.requests) for r in rows],
            [("gpt-x", "azure", 2), ("gpt-x", "openai", 1)],
        )
        self.assertEqual(len({r.day_key for r in rows}), 2)

    def test_names_alike_in_their_first_140_characters_keep_their_own_rows(self):
        person = "p" * 150
        calls = [gateway_call(user=person + "a"), gateway_call(user=person + "b")]

        self.assertEqual(ai_gateway.store_day(nowdate(), calls), 2)

        keys = frappe.get_all(DAY, pluck="day_key")
        self.assertEqual(len(set(keys)), 2)
        self.assertTrue(all(len(key) <= 140 for key in keys), keys)


class TestAWholeDayOrNothing(ReviewCase):
    """Finding 2: a day with more pages than are read keeps its earlier totals."""

    def setUp(self):
        super().setUp()
        set_hub(
            gateway_sync=1,
            gateway_url="https://ai.example.com",
            gateway_viewer_key="sk-viewer-test",
        )

    def pages(self, total_pages):
        body = {"data": [gateway_call(), gateway_call()], "total_pages": total_pages}
        return MagicMock(ok=True, status_code=200, json=MagicMock(return_value=body))

    def test_a_day_past_the_page_limit_is_not_read(self):
        with (
            patch.object(ai_gateway, "PAGE_SIZE", 2),
            patch.object(ai_gateway, "MAX_PAGES", 2),
        ):
            with patch("requests.get", return_value=self.pages(2)):
                rows = ai_gateway.fetch_day("https://ai.example.com", "k", nowdate())
            self.assertEqual(len(rows), 4)
            for total_pages in (3, 0):
                with patch("requests.get", return_value=self.pages(total_pages)):
                    with self.assertRaises(ai_gateway.GatewayError):
                        ai_gateway.fetch_day("https://ai.example.com", "k", nowdate())

            ai_gateway.store_day(nowdate(), [gateway_call()])  # an earlier reading
            with patch("requests.get", return_value=self.pages(3)) as get:
                result = ai_gateway.sync(days=1)

        self.assertEqual(get.call_count, 2)
        self.assertFalse(result["ok"])
        self.assertIn("more than 4 calls", result["note"])
        self.assertEqual(frappe.get_all(DAY, pluck="requests"), [1])


class TestAModelTheGatewayRefuses(GatewayCase):
    """Finding 3: a model save the gateway refuses leaves the model it served."""

    def setUp(self):
        super().setUp()
        add_provider()
        add_provider("Qwen", url="https://qwen.test", key=QWEN_KEY)
        add_model("glm-5", DEEPSEEK)
        self.admin.reset_mock()

    def test_a_new_model_has_nothing_to_write_back(self):
        refuse_new_models(self.admin, lambda params: True)

        with self.assertRaises(frappe.ValidationError):
            add_model("kimi-k3", DEEPSEEK)

        self.assertEqual(len(posted(self.admin, "/model/new")), 1)


class TestANewGatewayAddressIsChecked(GatewayCase):
    """Finding 9: while every call goes through the gateway, a new address or call key is
    checked as when the switch goes on."""

    def test_a_new_address_that_does_not_answer_is_refused(self):
        with patch(
            "requests.get", side_effect=requests.ConnectionError("no route")
        ) as get:
            with self.assertRaises(frappe.ValidationError) as refused:
                ai_models.save_gateway({"url": "https://other-gw.test"})

        self.assertIn("does not answer", str(refused.exception))
        self.assertIn("Nothing was changed", str(refused.exception))
        self.assertTrue(get.call_args.args[0].startswith("https://other-gw.test"))
        # the refused address's "down" isn't left for the gateway that stays in use
        self.assertIsNone(frappe.cache.get_value(ai_gateway.ALIVE_KEY, expires=True))
        self.assertIsNone(
            frappe.cache.get_value(ai_gateway.KEY_WORKS_KEY, expires=True)
        )

    def test_a_new_call_key_the_gateway_refuses_is_refused(self):
        with patch("requests.get", side_effect=[answered(), answered(401)]):
            with self.assertRaises(frappe.ValidationError) as refused:
                ai_models.save_gateway({"call_key": "sk-another-gateway-key-01"})

        self.assertIn("refused", str(refused.exception))


class TestTheGatewaysCredentials(GatewayCase):
    def test_a_credential_not_there_yet_is_written_new(self):
        def answer(method, url, **kwargs):
            if method == "PATCH":
                return answered(404)
            return answered()

        self.admin.side_effect = answer
        ai_gateway.save_credential(
            "Fresh", {"api_key": "sk-fresh-123456", "api_base": "https://x.test"}
        )
        self.assertEqual(
            [c.args[0] for c in self.admin.call_args_list], ["PATCH", "DELETE", "POST"]
        )
        self.assertNotIn(
            "credential_values_to_delete", self.admin.call_args.kwargs["json"]
        )

    def test_a_credential_without_an_address_not_there_yet_is_written_new(self):
        self.admin.side_effect = lambda method, url, **kwargs: answered(
            404 if method == "PATCH" else 200
        )
        ai_gateway.save_credential("Claude", {"api_key": "sk-claude-123456"})
        calls = self.admin.call_args_list
        self.assertEqual([c.args[0] for c in calls], ["PATCH", "DELETE", "POST"])
        # the PATCH-only list goes with the PATCH, never with the new credential
        self.assertEqual(
            calls[0].kwargs["json"]["credential_values_to_delete"], ["api_base"]
        )
        self.assertNotIn("credential_values_to_delete", calls[2].kwargs["json"])

    def test_a_credential_without_an_address_changes_in_place_too(self):
        ai_gateway.save_credential("Claude", {"api_key": "sk-claude-123456"})
        self.assertEqual([c.args[0] for c in self.admin.call_args_list], ["PATCH"])
        # an earlier address goes explicitly: the gateway merges a change into what it has
        self.assertEqual(
            self.admin.call_args.kwargs["json"]["credential_values_to_delete"],
            ["api_base"],
        )

    def test_a_refused_change_without_an_address_keeps_the_key_too(self):
        self.admin.side_effect = lambda method, url, **kwargs: answered(
            503 if method == "PATCH" else 200
        )
        with self.assertRaises(ai_gateway.GatewayError):
            ai_gateway.save_credential("Claude", {"api_key": "sk-claude-new-123456"})
        self.assertEqual([c.args[0] for c in self.admin.call_args_list], ["PATCH"])

    def test_a_model_written_back_after_a_timeout_meets_no_twin(self):
        calls = []

        def answer(method, url, **kwargs):
            calls.append((method, url.replace(GATEWAY, "")))
            if (
                url.endswith("/model/new")
                and len([c for c in calls if c[1] == "/model/new"]) == 1
            ):
                raise requests.ReadTimeout("slow")
            return answered()

        self.admin.side_effect = answer
        with self.assertRaises(ai_gateway.GatewayError):
            ai_gateway.save_model(
                "glm-5", {"model": "openai/glm-5"}, previous={"model": "openai/old"}
            )
        # delete, the timed-out write, delete again, then the write-back
        self.assertEqual(
            calls,
            [
                ("POST", "/model/delete"),
                ("POST", "/model/new"),
                ("POST", "/model/delete"),
                ("POST", "/model/new"),
            ],
        )


class TestReferencesOfAnyShape(ReviewCase):
    def test_odd_shapes_count_as_nothing_missing(self):
        for references in (
            {"checked": 3, "missing": 1},
            {"checked": 3, "missing": "acme/x.py"},
            {"checked": "many", "missing": {"kind": "file"}},
            {"checked": None, "missing": None},
            "not a dict",
        ):
            # never raises: a report is never refused for the shape of its check
            ai_models.record_references("CPR-no-such-run", references)
