# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""AI Models (Phase 31): every attempt is recorded with its speed and, when it fails, the kind of
error; each job may choose its own first section and fallback; the pages read both per model."""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk import ai_engine, ai_models
from helpdesk.test_utils import (
    hold_commits,
    openai_http_response,
    patch_anthropic_sdk,
    set_ai_providers,
)
from helpdesk.tests import ai_setup

LOG = "HDS AI Usage Log"
PRICING = "HDS Model Pricing"
DEEPSEEK = "DeepSeek"
DEEPSEEK_KEY = "sk-deepseek-secret-123456"


def fresh_month():
    """Forget the counted tokens of the month, so the next count reads the log."""
    frappe.cache.delete_keys("ai_engine:month_tokens:")


def add_provider(
    name=DEEPSEEK,
    style="OpenAI-compatible",
    url="https://api.deepseek.test",
    key=DEEPSEEK_KEY,
    **more,
):
    return ai_setup.save_provider(
        {"name": name, "style": style, "url": url, "key": key, "new": 1, **more}
    )


def add_model(model, provider, **more):
    return ai_setup.save_model(
        {"model": model, "provider": provider, "listed": 1, "new": 1, **more}
    )


def log(model, job="triage", status="Success", ms=1200, **more):
    return frappe.get_doc(
        {
            "doctype": LOG,
            "model": model,
            "provider": "OpenAI",
            "job": job,
            "status": status,
            "duration_ms": ms,
            "estimated_cost_usd": 0.01,
            "input_tokens": 100,
            "output_tokens": 20,
            **more,
        }
    ).insert(ignore_permissions=True)


class ModelsCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        frappe.db.delete(LOG)
        for doctype in (
            "HDS Model Eval Run",
            "HDS Model Eval Request",
            "HDS AI Quality Event",
            "HDS Gateway Usage Day",
        ):
            frappe.db.delete(doctype)
        # an empty model list and no provider accounts
        frappe.db.delete(PRICING)
        frappe.db.delete("HDS AI Provider")
        ai_engine.forget_provider(DEEPSEEK)
        fresh_month()
        from helpdesk import ai_gateway

        frappe.cache.delete_value(
            [
                ai_gateway.ALIVE_KEY,
                ai_gateway.KEY_WORKS_KEY,
                ai_gateway.DOWN_KEY,
                ai_gateway.DOWN_ALERT_KEY,
            ]
        )
        # no job rows: each test starts from the settings' own order and fallback, the
        # providers called straight
        set_ai_providers(ai_jobs=[], gateway_for_all=0)


class TestEveryAttemptIsRecorded(ModelsCase):
    def test_a_success_has_its_speed(self):
        with patch("requests.post", return_value=openai_http_response(text="{}")):
            ai_engine.call_haiku("Answer in JSON", "hello", job="triage")

        row = frappe.get_last_doc(LOG)
        self.assertEqual((row.status, row.model), ("Success", "gpt-test-model"))
        self.assertEqual(row.source, "TBO Support")
        self.assertIsNotNone(row.duration_ms)
        self.assertFalse(row.error_class)

    def test_a_failure_is_a_row_and_the_fallback_answers(self):
        patch_anthropic_sdk(
            self,
            SimpleNamespace(
                content=[SimpleNamespace(type="text", text="{}")],
                usage=SimpleNamespace(input_tokens=5, output_tokens=5),
                stop_reason="end_turn",
            ),
        )
        refused = openai_http_response(
            429, {"error": {"message": "Rate limit reached for sk-secret-123456"}}
        )
        with patch("requests.post", return_value=refused):
            ai_engine.call_haiku("Answer in JSON", "hello", job="triage")

        rows = frappe.get_all(
            LOG,
            fields=["model", "status", "error_class", "error_message", "fallback"],
            order_by="creation asc",
        )
        self.assertEqual(
            [(r.model, r.status, r.fallback) for r in rows],
            [("gpt-test-model", "Failed", 0), ("kimi-k2.6", "Success", 1)],
        )
        self.assertEqual(rows[0].error_class, "rate_limit")
        self.assertIn("429", rows[0].error_message)
        self.assertNotIn("sk-secret-123456", rows[0].error_message)


class TestFallbackPerJob(ModelsCase):
    def order(self, job):
        return [p.slot for p in ai_engine.get_providers(job)]

    def test_a_job_chooses_its_first_section_and_its_fallback(self):
        set_ai_providers(
            ai_jobs=[
                {"job": "fix", "primary_section": "Anthropic-compatible"},
                {"job": "chat", "allow_fallback": "Off"},
            ]
        )
        self.assertEqual(self.order("triage"), ["OpenAI", "Anthropic-compatible"])
        self.assertEqual(self.order("fix"), ["Anthropic-compatible", "OpenAI"])
        self.assertEqual(self.order("chat"), ["OpenAI"])

    def test_a_job_may_fall_back_when_the_settings_say_no(self):
        set_ai_providers(
            ai_failover=0, ai_jobs=[{"job": "triage", "allow_fallback": "On"}]
        )
        self.assertEqual(self.order("triage"), ["OpenAI", "Anthropic-compatible"])
        self.assertEqual(self.order("draft"), ["OpenAI"])

    def test_the_worker_gets_each_jobs_own_order(self):
        set_ai_providers(
            ai_jobs=[
                {
                    "job": "fix",
                    "primary_section": "Anthropic-compatible",
                    "allow_fallback": "Off",
                }
            ]
        )
        models = ai_engine.worker_models()
        self.assertEqual([m["model"] for m in models["fix"]], ["kimi-k2.6"])
        self.assertEqual(len(models["investigate"]), 2)


REPORT = [
    {
        "case": {"id": "A1", "ticket": "0218", "expected_root_cause": "bug"},
        "right": True,
        "confidence": 0.9,
        "filesFound": ["a.py", "b.py"],
        "summary": "A private diagnosis that must not be kept",
        "tokens": 1000,
        "costUsd": 0.5,
        "minutes": 4,
        "outcome": "submitted",
    },
    {"case": {"id": "A2"}, "right": False, "minutes": 6, "costUsd": 0.3},
]


class TestBenchmarks(ModelsCase):
    def test_a_report_is_kept_as_scores_only(self):
        name = ai_models.store_eval("gpt-test-model", REPORT, ran_on="2026-10-17")

        run = frappe.get_doc("HDS Model Eval Run", name)
        self.assertEqual((run.cases_total, run.cases_right, run.accuracy), (2, 1, 50.0))
        self.assertEqual((run.avg_minutes, run.total_cost_usd), (5.0, 0.8))
        self.assertEqual([r.case_id for r in run.results], ["A1", "A2"])
        self.assertEqual(run.results[0].files_found, 2)
        kept = frappe.as_json(run.as_dict())
        for private in ("private diagnosis", "0218", "expected_root_cause"):
            self.assertNotIn(private, kept)


class TestModelAndBackupPerJob(ModelsCase):
    def setUp(self):
        super().setUp()
        add_provider()
        add_model("deepseek-chat", DEEPSEEK)
        add_model("kimi-k2.6", "Anthropic-compatible")

    def chain(self, job):
        return [(p.slot, p.model) for p in ai_engine.get_providers(job)]

    def test_a_used_up_limit_stops_the_job_and_the_backup_waits(self):
        ai_setup.save_job(
            "triage", {"model": "deepseek-chat", "backup_model": "kimi-k2.6"}
        )
        ai_setup.save_model({"model": "deepseek-chat", "limit_m": 0.001})
        log("deepseek-chat", input_tokens=900, output_tokens=200)
        fresh_month()

        with patch("requests.post") as post, self.assertRaises(
            frappe.ValidationError
        ) as refused:
            ai_engine.call_haiku("Answer in JSON", "hello", job="triage")

        self.assertIn("monthly token limit", str(refused.exception))
        post.assert_not_called()
        # a backup past its own limit is left out; the model still answers
        ai_setup.save_model({"model": "deepseek-chat", "limit_m": 0})
        ai_setup.save_model({"model": "kimi-k2.6", "limit_m": 0.001})
        log("kimi-k2.6", input_tokens=2000)
        fresh_month()
        self.assertEqual(self.chain("triage"), [(DEEPSEEK, "deepseek-chat")])

    def test_only_allowed_models_and_both_empty_works_as_before(self):
        add_model("unticked", DEEPSEEK, listed=0)
        for values in (
            {"model": "unticked"},
            {"backup_model": "kimi-k2.6"},
            {"model": "kimi-k2.6", "backup_model": "kimi-k2.6"},
        ):
            with self.assertRaises(frappe.ValidationError, msg=values):
                ai_setup.save_job("triage", values)

        ai_setup.save_job(
            "triage", {"model": "kimi-k2.6", "backup_model": "deepseek-chat"}
        )
        self.assertEqual(
            self.chain("triage"),
            [("Anthropic-compatible", "kimi-k2.6"), (DEEPSEEK, "deepseek-chat")],
        )
        # back to the sections: a backup never stays without a model
        with self.assertRaises(frappe.ValidationError):
            ai_setup.save_job("triage", {"model": ""})
        ai_setup.save_job("triage", {"model": "", "backup_model": ""})
        self.assertEqual(
            self.chain("triage"),
            [("OpenAI", "gpt-test-model"), ("Anthropic-compatible", "kimi-k2.6")],
        )

    def test_the_worker_gets_the_jobs_model_and_backup(self):
        ai_setup.save_job(
            "investigate", {"model": "deepseek-chat", "backup_model": "kimi-k2.6"}
        )
        ai_setup.save_model(
            {"model": "deepseek-chat", "input_price": 0.28, "output_price": 0.42}
        )

        entries = ai_engine.worker_models()["investigate"]

        self.assertEqual(
            [(e["section"], e["model"]) for e in entries],
            [(DEEPSEEK, "deepseek-chat"), ("Anthropic-compatible", "kimi-k2.6")],
        )
        self.assertEqual(
            (entries[0]["price_in"], entries[0]["price_out"]), (0.28, 0.42)
        )
        self.assertNotIn(DEEPSEEK_KEY, frappe.as_json(ai_engine.worker_models()))


class TestEveryApplication(ModelsCase):
    def setUp(self):
        super().setUp()
        add_provider()
        add_model("deepseek-chat", DEEPSEEK)
        add_model("kimi-k2.6", "Anthropic-compatible")

    def test_the_ai_receptionist_takes_its_own_model_and_backup(self):
        ai_setup.save_job(
            "inbox_reply", {"model": "deepseek-chat", "backup_model": "kimi-k2.6"}
        )

        self.assertEqual(
            [p.model for p in ai_engine.get_providers("inbox_reply")],
            ["deepseek-chat", "kimi-k2.6"],
        )
        # the customers' ERP chat keeps its own job and model
        self.assertNotIn(
            "deepseek-chat", [p.model for p in ai_engine.get_providers("chat")]
        )


GATEWAY = "https://gw.test"
GATEWAY_KEY = "sk-tbo-support-gateway-0001"


def answered(status=200, body=None):
    from unittest.mock import MagicMock

    return MagicMock(
        ok=status < 400, status_code=status, json=MagicMock(return_value=body or {})
    )


class TestEverythingThroughTheGateway(ModelsCase):
    def setUp(self):
        super().setUp()
        from helpdesk import ai_gateway

        self.gw = ai_gateway
        doc = frappe.get_doc("HDS Hub Settings")
        doc.update(
            {
                "gateway_url": GATEWAY,
                "gateway_key": GATEWAY_KEY,
                "gateway_admin_key": "sk-gateway-admin-0001",
                "gateway_for_all": 1,
            }
        )
        doc.save(ignore_permissions=True)
        # the gateway answers unless a test says otherwise
        frappe.cache.set_value(ai_gateway.ALIVE_KEY, 1)
        frappe.cache.set_value(ai_gateway.KEY_WORKS_KEY, 1)
        ai_engine.forget_provider(ai_gateway.SLOT)
        self.admin = patch("requests.request", return_value=answered())
        self.admin_calls = self.admin.start()
        self.addCleanup(self.admin.stop)

    def admin_paths(self):
        return [
            (c.args[0], c.args[1].replace(GATEWAY, ""))
            for c in self.admin_calls.call_args_list
        ]

    def admin_body(self, path, method="POST"):
        return next(
            c.kwargs["json"]
            for c in self.admin_calls.call_args_list
            if c.args[1] == GATEWAY + path and c.args[0] == method
        )

    def test_every_call_goes_to_the_gateway_with_tbo_supports_key(self):
        with patch(
            "requests.post", return_value=openai_http_response(text="{}")
        ) as post:
            ai_engine.call_haiku("Answer in JSON", "hello", job="triage")

        self.assertEqual(post.call_args.args[0], GATEWAY + "/v1/chat/completions")
        self.assertEqual(
            post.call_args.kwargs["headers"]["Authorization"], f"Bearer {GATEWAY_KEY}"
        )
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertIn("max_tokens", body)
        self.assertEqual(body["response_format"], {"type": "json_object"})
        row = frappe.get_last_doc(LOG)
        self.assertEqual(
            (row.provider, row.model, row.status),
            (self.gw.SLOT, "deepseek-flash", "Success"),
        )

    def test_the_backup_is_tried_through_the_gateway_too(self):
        add_provider()
        add_model("deepseek-chat", DEEPSEEK)
        add_model("kimi-k2.6", "Anthropic-compatible")
        ai_setup.save_job(
            "chat", {"model": "deepseek-chat", "backup_model": "kimi-k2.6"}
        )
        busy = openai_http_response(429, {"error": {"message": "slow down"}})
        with patch(
            "requests.post", side_effect=[busy, openai_http_response(text="{}")]
        ) as post:
            result = ai_engine.call_haiku("Answer in JSON", "hello", job="chat")

        self.assertEqual(result["model"], "kimi-k2.6")
        self.assertEqual(
            [(c.args[0], c.kwargs["json"]["model"]) for c in post.call_args_list],
            [
                (GATEWAY + "/v1/chat/completions", "deepseek-chat"),
                (GATEWAY + "/v1/chat/completions", "kimi-k2.6"),
            ],
        )

    def test_a_gateway_found_down_stays_down_for_the_rest_of_the_request(self):
        """Frappe 15 (the CI's) keeps a request's own copy of a cached value and doesn't update it
        when a value with an expiry is written; the next call must still see the gateway down."""
        import pickle

        import requests

        cache = frappe.cache

        def set_value_as_frappe_15(
            key, val, user=None, expires_in_sec=None, shared=False
        ):
            key = cache.make_key(key, user, shared)
            if not expires_in_sec:
                frappe.local.cache[key] = val
            cache.set(key, pickle.dumps(val), ex=expires_in_sec)

        with patch.object(cache, "set_value", set_value_as_frappe_15), patch(
            "requests.get", side_effect=requests.ConnectionError("no route")
        ):
            cache.set_value(self.gw.ALIVE_KEY, 1)  # the request's copy says "up"
            self.assertTrue(self.gw.alive())
            self.assertFalse(self.gw.alive(fresh=True))
            self.assertFalse(self.gw.alive())

    def test_nothing_else_is_called_when_the_gateway_is_down(self):
        import requests

        with patch("requests.get", side_effect=requests.ConnectionError("down")), patch(
            "requests.post"
        ) as post, patch("helpdesk.ai_engine.send_provider_alert") as alert:
            self.gw.alive(fresh=True)
            for _i in range(2):
                with self.assertRaises(ai_engine.AIProviderError):
                    ai_engine.call_haiku("Answer in JSON", "hello", job="triage")
        post.assert_not_called()
        self.assertEqual(alert.call_count, 1)
        self.assertIn("waits until it answers", alert.call_args.args[0])

    def test_a_gateway_that_stops_during_a_call_is_not_replaced(self):
        import requests

        gone = requests.ConnectionError("down")
        with patch("requests.get", side_effect=gone), patch(
            "requests.post", side_effect=gone
        ) as post, patch("helpdesk.ai_engine.send_provider_alert"):
            with self.assertRaises(ai_engine.AIProviderError):
                ai_engine.call_haiku("Answer in JSON", "hello", job="triage")
        self.assertEqual(
            {c.args[0] for c in post.call_args_list}, {GATEWAY + "/v1/chat/completions"}
        )

    def test_the_older_investigation_never_calls_a_provider_directly(self):
        with self.assertRaises(frappe.ValidationError):
            ai_engine.get_client()

    def test_the_watch_tells_when_it_stops_and_when_it_answers_again(self):
        import requests

        with patch("helpdesk.ai_engine.send_provider_alert") as alert:
            with patch("requests.get", side_effect=requests.ConnectionError("down")):
                self.assertEqual(self.gw.watch(), "down")
                self.assertEqual(self.gw.watch(), "down")
            self.assertEqual(alert.call_count, 1)
            with patch("requests.get", return_value=answered()):
                self.assertEqual(self.gw.watch(), "back")
                self.assertEqual(self.gw.watch(), "up")
        self.assertEqual(alert.call_count, 2)
        self.assertIn("answers again", alert.call_args.args[0])

    def test_the_switch_turns_on_only_when_the_gateway_answers_and_takes_the_key(self):
        frappe.db.set_single_value("HDS Hub Settings", "gateway_for_all", 0)
        with patch("requests.get", side_effect=[answered(), answered(401)]):
            with self.assertRaises(frappe.ValidationError) as refused:
                ai_models.save_gateway({"for_all": 1})
        self.assertIn("refused", str(refused.exception))
        with patch("requests.get", side_effect=[answered(), answered()]):
            status = ai_models.save_gateway({"for_all": 1})
        self.assertTrue(status["for_all"])

    def test_turning_it_on_makes_tbo_supports_own_key(self):
        doc = frappe.get_doc("HDS Hub Settings")
        doc.update({"gateway_for_all": 0, "gateway_key": ""})
        doc.save(ignore_permissions=True)
        self.admin_calls.return_value = answered(body={"key": "sk-made-by-the-gateway"})

        with patch("requests.get", side_effect=[answered(), answered()]):
            status = ai_models.save_gateway({"for_all": 1})

        self.assertTrue(status["for_all"])
        self.assertEqual(self.gw.call_key(), "sk-made-by-the-gateway")
        alias = self.admin_body("/key/generate")["key_alias"]
        self.assertTrue(alias.startswith("tbo-support:"), alias)
        self.assertNotIn("sk-made-by-the-gateway", frappe.as_json(status))

    def test_the_worker_is_sent_to_the_gateway(self):
        entries = ai_engine.worker_models()["investigate"]

        self.assertEqual(
            [(e["section"], e["model"]) for e in entries],
            [(self.gw.SLOT, "deepseek-flash"), (self.gw.SLOT, "qwen3.8-flash")],
        )

    def test_the_usage_read_from_the_gateway_is_the_desktop_apps_only(self):
        def call(alias):
            return {
                "model": "openai/gpt-5.6-luna",
                "model_group": "tbo-default",
                "user": "dev@example.com",
                "spend": 0.01,
                "metadata": {"user_api_key_alias": alias} if alias else {},
            }

        totals = self.gw.totals([call("desktop:abc"), call("tbo-support"), call("")])

        self.assertEqual(sum(t["requests"] for t in totals.values()), 2)


FULL_MARKS = [{**REPORT[0]}, {**REPORT[1], "right": True}]


class TestAlerts(ModelsCase):
    def setUp(self):
        super().setUp()
        self.forget()
        self.addCleanup(self.forget)
        ai_setup.save_alerts({"error_rate": 20, "fallback_rate": 30})

    def forget(self):
        frappe.cache.delete_value(
            [
                ai_models.ALERT_KEY.format(key)
                for key in ("errors:gpt-test-model", "errors:kimi-k2.6", "fallback")
            ]
        )
        frappe.cache.delete_keys(ai_models.ALERT_KEY.format("limit:"))

    def test_a_model_near_or_past_its_monthly_limit_alerts_once_a_month(self):
        add_provider()
        add_model("deepseek-chat", DEEPSEEK, limit_m=1)
        log("deepseek-chat", input_tokens=850_000, output_tokens=0)
        fresh_month()

        with patch("helpdesk.ai_models.send_alert") as send:
            first = ai_models.watch()
            again = ai_models.watch()

        self.assertEqual(len(first), 1)
        self.assertIn("85%", first[0])
        self.assertEqual(again, [])
        send.assert_called_once()
        log("deepseek-chat", input_tokens=200_000)
        fresh_month()
        with patch("helpdesk.ai_models.send_alert"):
            used_up = ai_models.watch()
        self.assertEqual(len(used_up), 1)
        self.assertIn("has used its monthly token limit", used_up[0])

    def test_a_failing_model_alerts_once(self):
        for i in range(12):
            log("gpt-test-model", status="Failed" if i < 4 else "Success")
        # too few calls to say anything
        log("kimi-k2.6", status="Failed")

        with patch("helpdesk.ai_models.send_alert") as send:
            first = ai_models.watch()
            second = ai_models.watch()

        self.assertEqual(len(first), 1)
        self.assertIn("gpt-test-model", first[0])
        self.assertIn("33.3%", first[0])
        self.assertEqual(second, [])
        send.assert_called_once()

    def test_the_fallback_answering_too_often_alerts(self):
        for i in range(10):
            log("kimi-k2.6", fallback=1 if i < 4 else 0)

        with patch("helpdesk.ai_models.send_alert"):
            sent = ai_models.watch()

        self.assertEqual(len(sent), 1)
        self.assertIn("40.0%", sent[0])

    def test_older_calls_and_a_limit_of_0_do_not_alert(self):
        rows = [log("gpt-test-model", status="Failed") for _ in range(12)]
        with patch("helpdesk.ai_models.send_alert") as send:
            ai_setup.save_alerts({"error_rate": 0, "fallback_rate": 0})
            self.assertEqual(ai_models.watch(), [])
            ai_setup.save_alerts({"error_rate": 20})
            for row in rows:
                frappe.db.set_value(
                    LOG,
                    row.name,
                    "creation",
                    frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-2),
                    update_modified=False,
                )
            self.assertEqual(ai_models.watch(), [])
        send.assert_not_called()


DRAFT = (
    "Hello Asha, thank you for writing to us. The invoice total was wrong because the tax "
    "template was missing on the item. We have added the template and the total is right now. "
    "Please open the invoice again and tell us if anything still looks wrong."
)


class TestDraftsAndCustomerAnswers(ModelsCase):
    def setUp(self):
        super().setUp()
        from helpdesk.test_utils import make_ticket

        self.ticket = make_ticket(subject="Draft").name
        key = ai_models.DRAFT_KEY.format(self.ticket, frappe.session.user)
        frappe.cache.delete_value(key)
        self.addCleanup(frappe.cache.delete_value, key)

    def send(self, content, direction="Sent"):
        from helpdesk.test_utils import make_ticket_communication

        make_ticket_communication(
            self.ticket, content, "agent@example.com", sent_or_received=direction
        )

    def test_only_checksums_of_a_draft_are_kept(self):
        ai_models.note_draft(self.ticket, "gpt-test-model", DRAFT)

        kept = frappe.cache.get_value(
            ai_models.DRAFT_KEY.format(self.ticket, frappe.session.user)
        )
        self.assertEqual(kept["model"], "gpt-test-model")
        self.assertTrue(all(isinstance(mark, int) for mark in kept["marks"]))
        self.assertNotIn("invoice", frappe.as_json(kept))
        event = frappe.get_last_doc("HDS AI Quality Event")
        self.assertEqual(
            (event.kind, event.ticket, event.detail), ("Draft made", self.ticket, "")
        )


def gateway_call(
    model="openai/gpt-5.6-luna",
    alias="tbo-default",
    user="dev@example.com",
    ms=2000,
    **more,
):
    return {
        "request_id": frappe.generate_hash(length=8),
        "model": model,
        "model_group": alias,
        "custom_llm_provider": model.split("/")[0] if "/" in model else "",
        "user": user,
        "spend": 0.02,
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "request_duration_ms": ms,
        "status": "success",
        "messages": "A PROMPT THAT MUST NOT BE KEPT",
        **more,
    }


class TestTheGateway(ModelsCase):
    def setUp(self):
        super().setUp()
        from helpdesk import ai_gateway

        self.gw = ai_gateway
        frappe.db.delete("HDS Gateway Usage Day")
        doc = frappe.get_doc("HDS Hub Settings")
        doc.update(
            {
                "gateway_sync": 1,
                "gateway_url": "https://ai.example.com",
                "gateway_viewer_key": "sk-viewer-test",
            }
        )
        doc.save(ignore_permissions=True)

    def answer(self, calls, status=200):
        from unittest.mock import MagicMock

        return MagicMock(
            ok=status < 400,
            status_code=status,
            json=MagicMock(return_value={"data": calls, "total_pages": 1}),
        )

    def test_calls_become_totals_per_day_model_and_person(self):
        failed = gateway_call(
            status="failure",
            metadata={"error_information": {"error_class": "RateLimitError"}},
        )
        calls = [gateway_call(ms=1000), gateway_call(ms=3000), failed]
        calls.append(gateway_call(user="lead@example.com"))
        with patch("requests.get", return_value=self.answer(calls)) as get:
            result = self.gw.sync(days=1)
            again = self.gw.sync(days=1)  # reading again never doubles

        self.assertTrue(result["ok"] and again["ok"])
        self.assertEqual(
            get.call_args.kwargs["headers"]["Authorization"], "Bearer sk-viewer-test"
        )
        rows = frappe.get_all(
            "HDS Gateway Usage Day", fields=["*"], order_by="gateway_user asc"
        )
        self.assertEqual(
            [(r.gateway_user, r.requests, r.failures) for r in rows],
            [("dev@example.com", 3, 1), ("lead@example.com", 1, 0)],
        )
        self.assertEqual((rows[0].p50_ms, rows[0].p95_ms), (1000, 3000))
        self.assertIn("RateLimitError", rows[0].error_classes)
        self.assertNotIn("PROMPT", frappe.as_json(rows))
        # the real model, with the desktop app's name for it beside it
        self.assertEqual(
            (rows[0].model, rows[0].gateway_alias, rows[0].gateway_provider),
            ("gpt-5.6-luna", "tbo-default", "openai"),
        )

    def test_a_refused_key_is_noted_not_raised(self):
        with patch("requests.get", return_value=self.answer([], status=401)):
            result = self.gw.sync(days=1)
        self.assertFalse(result["ok"])
        self.assertIn("refused", self.gw.status()["note"])

    def test_off_means_nothing_is_asked(self):
        frappe.db.set_single_value("HDS Hub Settings", "gateway_sync", 0)
        frappe.clear_document_cache("HDS Hub Settings", "HDS Hub Settings")
        with patch("requests.get") as get:
            self.assertFalse(self.gw.sync()["ok"])
        get.assert_not_called()

    def test_the_address_must_be_https(self):
        with self.assertRaises(frappe.ValidationError):
            ai_models.save_gateway({"url": "http://ai.example.com"})
