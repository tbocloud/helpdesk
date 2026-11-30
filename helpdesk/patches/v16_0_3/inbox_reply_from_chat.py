import frappe

SETTINGS = "HDS Hub Settings"
JOB = "HDS AI Job"
FIELDS = (
    "openai_model",
    "anthropic_model",
    "primary_section",
    "allow_fallback",
    "model",
    "backup_model",
)


def execute():
    """Phase 32: TBO Chat's AI reply moves from the job `chat` to its own job `inbox_reply`. A site
    whose `chat` row chose models or a fallback gets the same choices for `inbox_reply`, so the
    reply keeps its models until a System Manager changes them on the AI models page.

    The row is written on its own: saving the hub settings would run their checks and hooks."""
    rows = frappe.get_all(
        JOB,
        filters={"parenttype": SETTINGS, "parentfield": "ai_jobs"},
        fields=["job", "idx", *FIELDS],
    )
    chat = next((r for r in rows if r.job == "chat"), None)
    if not chat or any(r.job == "inbox_reply" for r in rows):
        return
    values = {field: chat.get(field) for field in FIELDS if chat.get(field)}
    if not values:
        return
    row = frappe.get_doc(
        {
            "doctype": JOB,
            "parent": SETTINGS,
            "parenttype": SETTINGS,
            "parentfield": "ai_jobs",
            "idx": max(r.idx or 0 for r in rows) + 1,
            "job": "inbox_reply",
            **values,
        }
    )
    row.db_insert()
    frappe.clear_document_cache(SETTINGS, SETTINGS)
