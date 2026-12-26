# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Sets up AI jobs, models and provider accounts for tests. The app has no screen or API for
these any more: they are records, and the models themselves are managed on the TBO AI gateway."""

import frappe

from helpdesk import ai_engine, ai_models

STYLE_PROVIDER = {
    "Anthropic": "Anthropic",
    "Anthropic-compatible": "Anthropic-compatible",
}
MODEL_FIELDS = {
    "name": "display_name",
    "provider": "ai_provider",
    "input_price": "input_cost_per_1m",
    "output_price": "output_cost_per_1m",
    "minute_price": "audio_cost_per_minute",
    "limit_m": "monthly_token_limit",
    "listed": "listed",
}


def save_job(job: str, values: dict):
    doc = frappe.get_doc(ai_models.SETTINGS)
    row = next((r for r in doc.ai_jobs if r.job == job), None)
    row = row or doc.append("ai_jobs", {"job": job})
    row.update({k: v for k, v in values.items() if k != "expected_model"})
    doc.save(ignore_permissions=True)
    ai_engine.reset_provider_state()


def save_provider(values: dict):
    name = values["name"]
    exists = frappe.db.exists(ai_engine.PROVIDER_DOCTYPE, name)
    doc = (
        frappe.get_doc(ai_engine.PROVIDER_DOCTYPE, name)
        if exists
        else frappe.new_doc(ai_engine.PROVIDER_DOCTYPE)
    )
    doc.update(
        {
            "provider_name": name,
            "api_style": values["style"],
            "base_url": values["url"],
            "enabled": int(values.get("enabled", True)),
            "json_mode": int(values.get("json_mode", True)),
        }
    )
    if values.get("key"):
        doc.api_key = values["key"]
    doc.save(ignore_permissions=True)
    ai_engine.forget_provider(name)


def save_model(values: dict):
    model = values["model"]
    if frappe.db.exists(ai_models.PRICING, model):
        doc = frappe.get_doc(ai_models.PRICING, model)
    else:
        doc = frappe.new_doc(ai_models.PRICING)
        doc.update({"model_id": model, "display_name": model, "is_active": 1})
    doc.update({MODEL_FIELDS[k]: v for k, v in values.items() if k in MODEL_FIELDS})
    if "provider" in values:
        style = frappe.db.get_value(
            ai_engine.PROVIDER_DOCTYPE, values["provider"], "api_style"
        )
        doc.provider = STYLE_PROVIDER.get(style or values["provider"], "OpenAI")
    doc.save(ignore_permissions=True)


def save_alerts(values: dict):
    doc = frappe.get_doc(ai_models.SETTINGS)
    doc.update({ai_models.ALERT_FIELDS[k]: v for k, v in values.items()})
    doc.save(ignore_permissions=True)
