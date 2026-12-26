# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The connection to the TBO AI gateway, and what is recorded about the AI's answers.

Models, provider keys and spending are managed on the gateway (docs/ai-models.md). Here: its
address and key, the alerts when a model fails too often, the quality events, and the Copilot
worker's test results. Nothing here returns a prompt or a customer's text.
"""

import contextlib
import re
import zlib

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, flt, getdate, now_datetime, nowdate

from helpdesk import ai_engine, ai_gateway

LOG = "HDS AI Usage Log"
SETTINGS = "HDS Hub Settings"


def rate(part: int, whole: int) -> float | None:
    return round(part / whole * 100, 1) if whole else None


def can_change(user: str | None = None) -> bool:
    """Only System Managers change the AI connection."""
    user = user or frappe.session.user
    return user == "Administrator" or "System Manager" in frappe.get_roles(user)


PRICING = "HDS Model Pricing"
MILLION = 1_000_000


# --- alerts: a model that fails, or a fallback that answers, more than the limit ------------------

ALERT_MIN_CALLS = 10
ALERT_QUIET_HOURS = 6
ALERT_KEY = "ai_models:alerted:{0}"
ALERT_FIELDS = {
    "error_rate": "model_alert_error_rate",
    "fallback_rate": "model_alert_fallback_rate",
}


def alert_limits(settings=None) -> dict:
    """The limits in percent; 0 switches that alert off."""
    settings = settings or ai_engine.get_hub_settings()
    return {key: cint(settings.get(field)) for key, field in ALERT_FIELDS.items()}


def send_alert(subject: str) -> None:
    """To the System and Agent Managers, in the app and in the team's chat channel."""
    from helpdesk.github_sync import admin_users
    from helpdesk.work_reminders import notify_users

    notify_users(
        admin_users(),
        SETTINGS,
        SETTINGS,
        subject,
        escalate=True,
        once=False,
    )


def _alert_once(
    key: str, subject: str, sent: list[str], hours: int = ALERT_QUIET_HOURS
) -> None:
    cache_key = ALERT_KEY.format(key)
    if frappe.cache.get_value(cache_key, expires=True):
        return
    send_alert(subject)
    frappe.cache.set_value(cache_key, 1, expires_in_sec=hours * 3600)
    sent.append(subject)


# a model's monthly token limit: told at these shares of it, once each a month
LIMIT_LEVELS = (100, 80)


def watch() -> list[str]:
    """Hourly: tells the managers when a model failed, or the fallback answered, more often
    than the limit in the last hour (one alert per model in six hours), and when a model
    reaches 80% and 100% of its monthly token limit (once each a month). Never raises."""
    sent: list[str] = []
    try:
        limits = alert_limits()
        if limits["error_rate"] or limits["fallback_rate"]:
            _watch_calls(limits, sent)
        _watch_month_limits(sent)
    except Exception:
        with contextlib.suppress(Exception):
            frappe.log_error(title="AI model alerts not checked")
    return sent


def _watch_month_limits(sent: list[str]) -> None:
    month = nowdate()[:7]
    for row in frappe.get_all(
        PRICING,
        filters={"monthly_token_limit": [">", 0]},
        fields=["name", "monthly_token_limit"],
    ):
        used = ai_engine.month_tokens(row.name)
        share = used / (row.monthly_token_limit * MILLION) * 100
        level = next((n for n in LIMIT_LEVELS if share >= n), None)
        if not level:
            continue
        figures = (row.name, round(used / MILLION, 1), flt(row.monthly_token_limit))
        if level == 100:
            subject = _(
                "AI model {0} has used its monthly token limit ({1} of {2} million tokens). Jobs that use it first wait until next month, or until the limit is raised in AI models."
            ).format(*figures)
        else:
            subject = _(
                "AI model {0} has used {3}% of its monthly token limit ({1} of {2} million tokens). At 100% the jobs that use it first stop until next month."
            ).format(*figures, round(share))
        _alert_once(f"limit:{row.name}:{month}:{level}", subject, sent, hours=32 * 24)


def _watch_calls(limits: dict, sent: list[str]) -> None:
    """A model failing, or the fallback answering, at least the limit in the last hour."""
    rows = frappe.get_all(
        LOG,
        filters={"creation": [">=", add_to_date(now_datetime(), hours=-1)]},
        fields=["model", "status", "fallback"],
        limit=0,
    )
    by_model: dict[str, list] = {}
    for row in rows:
        if row.model:
            by_model.setdefault(row.model, []).append(row)
    for model, mine in by_model.items():
        failed = sum(1 for r in mine if r.status == "Failed")
        share = rate(failed, len(mine)) or 0
        if (
            limits["error_rate"]
            and len(mine) >= ALERT_MIN_CALLS
            and share >= limits["error_rate"]
        ):
            _alert_once(
                f"errors:{model}",
                _(
                    "AI model {0}: {1}% of its calls failed in the last hour ({2} of {3})."
                ).format(model, share, failed, len(mine)),
                sent,
            )
    answered = [r for r in rows if r.status != "Failed"]
    rescued = sum(1 for r in answered if r.fallback)
    share = rate(rescued, len(answered)) or 0
    if (
        limits["fallback_rate"]
        and len(answered) >= ALERT_MIN_CALLS
        and share >= limits["fallback_rate"]
    ):
        _alert_once(
            "fallback",
            _(
                "AI fallback: the fallback model gave {0}% of the answers in the last hour ({1} of {2})."
            ).format(share, rescued, len(answered)),
            sent,
        )


# --- benchmarks: our own test set, and public numbers beside it ---------------------------------

EVAL_RUN = "HDS Model Eval Run"
EVAL_REQUEST = "HDS Model Eval Request"


def store_eval(
    model: str,
    results: list,
    job: str = "investigate",
    source: str = "Worker",
    ran_on=None,
) -> str:
    """Keeps one run of the test set as scores per case number. A case's text, its expected
    answer and Copilot's own summary are dropped here: they never reach the hub's records."""
    model = str(model or "").strip()
    if not model:
        frappe.throw(_("The report names no model."))
    rows = []
    for item in results if isinstance(results, list) else []:
        if not isinstance(item, dict):
            continue
        case = item.get("case")
        case_id = case.get("id") if isinstance(case, dict) else case
        if not case_id:
            continue
        found = item.get("filesFound", item.get("files_found"))
        rows.append(
            {
                "case_id": str(case_id)[:40],
                "right": 1 if item.get("right") else 0,
                "confidence": frappe.utils.flt(item.get("confidence")),
                "files_found": len(found) if isinstance(found, list) else cint(found),
                "tokens": cint(item.get("tokens")),
                "cost_usd": frappe.utils.flt(item.get("costUsd", item.get("cost_usd"))),
                "minutes": frappe.utils.flt(item.get("minutes")),
                "outcome": str(item.get("outcome") or "")[:140],
            }
        )
    if not rows:
        frappe.throw(_("The report has no cases."))
    right = sum(r["right"] for r in rows)
    doc = frappe.get_doc(
        {
            "doctype": EVAL_RUN,
            "model": model,
            "job": job if job in ai_engine.JOBS else "investigate",
            "ran_on": getdate(ran_on or nowdate()),
            "source": source,
            "cases_total": len(rows),
            "cases_right": right,
            "accuracy": round(right / len(rows) * 100, 1),
            "avg_minutes": round(sum(r["minutes"] for r in rows) / len(rows), 1),
            "total_cost_usd": round(sum(r["cost_usd"] for r in rows), 2),
            "results": rows,
        }
    ).insert(ignore_permissions=True)
    return doc.name


# --- quality: what people and checks say about a model's work -----------------------------------

EVENT = "HDS AI Quality Event"
EVENT_KINDS = (
    "Unsupported answer",
    "Safety cut",
    "Bad answer format",
    "Missing reference",
    "Hand-over",
    "Answered",
    "Draft made",
    "Draft used",
    "Draft changed",
)


def record_event(kind: str, model: str | None = None, **more) -> None:
    """One quality signal. Never raises and never blocks the caller: a lost event is better
    than a reply that fails. `detail` is a short code or a file or field name, never a
    customer's text."""
    try:
        if kind not in EVENT_KINDS:
            return
        frappe.get_doc(
            {
                "doctype": EVENT,
                "kind": kind,
                "model": (model or "")[:140],
                "job": more.get("job"),
                "ticket": more.get("ticket"),
                "copilot_run": more.get("copilot_run"),
                "value": more.get("value"),
                "detail": str(more.get("detail") or "")[:140],
            }
        ).insert(ignore_permissions=True)
    except Exception:
        # not even a failing error log may reach the caller
        with contextlib.suppress(Exception):
            frappe.log_error(title="AI quality event not recorded")


def record_references(run: str, references) -> None:
    """What the worker's reference check found for a run: how many cited files, functions,
    doctypes and fields it checked, and which do not exist."""
    if not isinstance(references, dict):
        return
    # the worker sends a list; anything else counts as nothing missing, never as a refusal
    listed = references.get("missing")
    missing = [
        {
            "kind": str(m.get("kind") or "")[:40],
            "value": str(m.get("value") or "")[:200],
        }
        for m in (listed if isinstance(listed, list) else [])
        if isinstance(m, dict) and m.get("value")
    ][:50]
    checked = cint(references.get("checked"))
    frappe.db.set_value(
        "HDS Copilot Run",
        run,
        {
            "references_checked": checked,
            "references_missing": len(missing),
            "missing_references": frappe.as_json(missing) if missing else None,
        },
        update_modified=False,
    )
    model = frappe.db.get_value("HDS Copilot Run", run, "model_used")
    for item in missing:
        record_event(
            "Missing reference",
            model,
            job="investigate",
            copilot_run=run,
            detail=f"{item['kind']}: {item['value']}",
        )


# --- drafts: whether the agent sent the AI's draft reply as written, changed, or not at all -------

DRAFT_KEY = "ai_models:draft:{0}:{1}"
DRAFT_HOURS = 24
DRAFT_USED = 0.9
DRAFT_CHANGED = 0.4
MAX_SHINGLES = 3000


def shingles(text: str | None) -> set[int]:
    """A text as checksums of its runs of three words: enough to say how much of one text is
    in another, and nothing a person could read back."""
    words = re.findall(r"\w+", frappe.utils.strip_html(text or "").lower())
    if not words:
        return set()
    runs = [" ".join(words[i : i + 3]) for i in range(max(1, len(words) - 2))]
    return {zlib.crc32(run.encode()) for run in runs[:MAX_SHINGLES]}


def note_draft(ticket: str, model: str | None, reply: str) -> None:
    """An AI draft reply was made for the agent. Only its checksums are kept, for a day, to
    compare with what the agent sends. A redraft of a waiting draft by the same model is the
    same draft; by another model it is a new one, so what the agent sends counts for the model
    that made it, and the replaced draft stays unused."""
    try:
        marks = shingles(reply)
        if not marks:
            return
        key = DRAFT_KEY.format(ticket, frappe.session.user)
        waiting = frappe.cache.get_value(key, expires=True)
        frappe.cache.set_value(
            key,
            {"model": model or "", "marks": sorted(marks)},
            expires_in_sec=DRAFT_HOURS * 3600,
        )
        if not waiting or (waiting.get("model") or "") != (model or ""):
            record_event("Draft made", model, job="draft", ticket=ticket)
    except Exception:
        with contextlib.suppress(Exception):
            frappe.log_error(title="AI draft not noted")


def on_communication_insert(doc, method=None):
    """Communication after_insert: an agent's sent reply is compared with the AI draft made
    for it. Never blocks the reply."""
    try:
        if doc.reference_doctype != "HD Ticket" or not doc.reference_name:
            return
        if doc.communication_type != "Communication" or doc.sent_or_received != "Sent":
            return
        key = DRAFT_KEY.format(doc.reference_name, frappe.session.user)
        draft = frappe.cache.get_value(key, expires=True)
        if not draft:
            return
        frappe.cache.delete_value(key)
        marks = set(draft.get("marks") or [])
        kept = len(marks & shingles(doc.content)) / len(marks) if marks else 0
        if kept >= DRAFT_USED:
            kind = "Draft used"
        elif kept >= DRAFT_CHANGED:
            kind = "Draft changed"
        else:
            return
        record_event(
            kind,
            draft.get("model"),
            job="draft",
            ticket=doc.reference_name,
            value=round(kept * 100),
        )
    except Exception:
        with contextlib.suppress(Exception):
            frappe.log_error(title="AI draft not compared with the reply")


# --- the AI gateway's models (the desktop app), beside TBO Support's own ------------------------

GATEWAY_SOURCE = "Desktop app (AI gateway)"


def save_gateway(values: dict) -> dict:
    """The TBO AI gateway's address (`url`) and TBO Support's own key for it (`call_key`): the
    only AI connection there is. Every call goes through it, so it is saved only once the gateway
    answers its health check and takes the key."""
    if not can_change():
        frappe.throw(
            _("Only System Managers set up the AI gateway."), frappe.PermissionError
        )
    doc = frappe.get_doc(SETTINGS)
    if "url" in values:
        doc.gateway_url = str(values.get("url") or "").strip()
    if values.get("call_key") is not None:
        doc.gateway_key = str(values.get("call_key")).strip()
    doc.gateway_for_all = 1
    doc.save(ignore_permissions=True)
    if doc.gateway_url and not ai_gateway.call_key() and ai_gateway.admin_key():
        # a LiteLLM gateway, with its admin key: TBO Support makes its own key there
        try:
            doc.gateway_key = ai_gateway.make_call_key()
        except ai_gateway.GatewayError as e:
            frappe.throw(
                _("The gateway did not make TBO Support's key: {0}").format(str(e))
            )
        doc.save(ignore_permissions=True)
    # the flags are about the address and key used until now
    flags = [ai_gateway.ALIVE_KEY, ai_gateway.KEY_WORKS_KEY]
    frappe.cache.delete_value(flags)
    problem = ""
    if not ai_gateway.for_all():
        problem = _("Give the gateway's address and TBO Support's gateway key first.")
    elif not ai_gateway.alive(fresh=True):
        problem = _("The gateway does not answer at {0}.").format(ai_gateway.base_url())
    elif not ai_gateway.key_works():
        problem = _("The gateway refused TBO Support's key.")
    if problem:
        # the error rolls the save back, so the earlier address and key stay
        frappe.cache.delete_value(flags)
        frappe.throw(problem + " " + _("Nothing was changed."))
    ai_engine.reset_provider_state()
    return ai_gateway.status()
