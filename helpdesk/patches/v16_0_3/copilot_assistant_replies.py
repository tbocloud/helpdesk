import frappe

COPILOT = "HDS Copilot Settings"
HUB = "HDS Hub Settings"


def execute():
    """Phase 41: Copilot writes its replies (on), and its new AI purpose, Copilot assistant, starts
    on the model the chat purpose has (the owner's decision 4a, 8 Dec 2026)."""
    if not _copilot_saved("assistant_writes_replies"):
        frappe.db.set_single_value(COPILOT, "assistant_writes_replies", 1)
    _assistant_row_like_chat()


def _copilot_saved(field: str) -> bool:
    singles = frappe.qb.DocType("Singles")
    column = singles["field"]
    return bool(
        frappe.qb.from_(singles)
        .select(column)
        .where(singles.doctype == COPILOT)
        .where(column == field)
        .run()
    )


def _assistant_row_like_chat():
    """A copy of the chat purpose's row in Models per job, when it has one and the new purpose has
    none: without a row a purpose uses the section's model, which may not be chat's."""
    rows = frappe.get_all(
        "HDS AI Job",
        filters={"parent": HUB, "parenttype": HUB, "parentfield": "ai_jobs"},
        fields=[
            "job",
            "idx",
            "openai_model",
            "anthropic_model",
            "primary_section",
            "allow_fallback",
            "model",
            "backup_model",
        ],
        order_by="idx asc",
    )
    chat = next((r for r in rows if r.job == "chat"), None)
    if not chat or any(r.job == "assistant" for r in rows):
        return
    copy = {k: v for k, v in chat.items() if k not in ("job", "idx")}
    frappe.get_doc(
        {
            "doctype": "HDS AI Job",
            "parent": HUB,
            "parenttype": HUB,
            "parentfield": "ai_jobs",
            "idx": max(r.idx or 0 for r in rows) + 1,
            "job": "assistant",
            **copy,
        }
    ).db_insert()
    frappe.clear_document_cache(HUB, HUB)
