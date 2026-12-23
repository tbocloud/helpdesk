# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The Company knowledge page (TBO Copilot phase 33, docs/messages.md): the items by kind, the
Expiring soon and Needs review views, the editor, and Ask the AI.

Who: the editors (System and Agent Managers, and the knowledge editors' team of Settings → TBO
Chat) change items; everyone who works Messages reads them and may ask the AI
(`company_knowledge.can_edit`, `can_read`). Each call checks again.
"""

import frappe
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import add_days, cint, get_fullname, nowdate

from helpdesk import ai_engine, chat_messages, company_knowledge
from helpdesk.company_roles import require_record
from helpdesk.utils import agent_only

ITEM = company_knowledge.ITEM
VIEWS = ("all", "expiring", "review", "drafts")
# what the editor sends; the rest of the item is kept by the server
FIELDS = (
    "kind",
    "title",
    "status",
    "purposes",
    "price_allowed",
    "valid_from",
    "valid_to",
    "text",
    "send_file",
    "team",
    "review_on",
)
LINK_FIELDS = ("link_type", "url", "content_post")
MAX_QUESTION = 2000


def _require_read():
    if not company_knowledge.can_read():
        frappe.throw(_("Company knowledge isn't open to you."), frappe.PermissionError)


def _require_edit():
    if not company_knowledge.can_edit():
        frappe.throw(
            _(
                "Only managers and the knowledge editors' team change company knowledge."
            ),
            frappe.PermissionError,
        )


def _item(name: str):
    if not name or not frappe.db.exists(ITEM, name):
        frappe.throw(_("This item was not found."), frappe.DoesNotExistError)
    return frappe.get_doc(ITEM, name)


@frappe.whitelist()
@agent_only
def get_items(
    view: str = "all", kind: str | None = None, search: str | None = None
) -> dict:
    """The items of a view, by kind then title, with what each view counts and how the search
    works now (by meaning, or keywords only)."""
    _require_read()
    if view not in VIEWS:
        frappe.throw(_("Unknown view: {0}").format(view))
    item = frappe.qb.DocType(ITEM)
    query = frappe.qb.from_(item).select(
        item.name,
        item.kind,
        item.title,
        item.status,
        item.purposes,
        item.price_allowed,
        item.valid_from,
        item.valid_to,
        item.review_on,
        item.team,
        item.modified,
    )
    query = _in_view(query, item, view)
    if kind:
        query = query.where(item.kind == kind)
    search = (search or "").strip()
    if search:
        like = f"%{search}%"
        query = query.where(
            item.title.like(like) | item.text.like(like) | (item.name == search)
        )
    rows = query.orderby(item.title).limit(500).run(as_dict=True)
    order = {k: i for i, k in enumerate(company_knowledge.KINDS)}
    rows.sort(key=lambda r: (order.get(r.kind, len(order)), (r.title or "").lower()))
    searchable = _searchable([r.name for r in rows])
    return {
        "items": [_row(r, searchable.get(r.name)) for r in rows],
        "counts": {v: _count(v) for v in VIEWS},
        "can_edit": company_knowledge.can_edit(),
        "is_manager": chat_messages.is_manager(),
        "kinds": list(company_knowledge.KINDS),
        "purposes": list(company_knowledge.PURPOSES),
        "link_types": list(company_knowledge.LINK_TYPES),
        "search_mode": "meaning"
        if ai_engine.own_model(company_knowledge.JOB)
        else "keywords",
        "in_replies": company_knowledge.in_replies(),
        "expiring_days": company_knowledge.EXPIRING_DAYS,
    }


def _in_view(query, item, view: str):
    today = nowdate()
    if view == "expiring":
        soon = add_days(today, company_knowledge.EXPIRING_DAYS)
        return query.where(item.valid_to >= today).where(item.valid_to <= soon)
    if view == "review":
        # the review day has come, or the item ended while still published
        return query.where(
            (item.review_on <= today)
            | ((item.status == company_knowledge.PUBLISHED) & (item.valid_to < today))
        )
    if view == "drafts":
        return query.where(item.status == "Draft")
    return query


def _count(view: str) -> int:
    item = frappe.qb.DocType(ITEM)
    query = frappe.qb.from_(item).select(Count(item.name))
    return cint(_in_view(query, item, view).run()[0][0])


def _searchable(names: list[str]) -> dict[str, dict]:
    """Per item: its passages, and how many have a vector."""
    if not names:
        return {}
    passage = frappe.qb.DocType(company_knowledge.PASSAGE)
    rows = (
        frappe.qb.from_(passage)
        .select(
            passage.source_name,
            Count(passage.name).as_("passages"),
            Count(passage.embedding).as_("vectors"),
        )
        .where(passage.source_doctype == ITEM)
        .where(passage.source_name.isin(names))
        .groupby(passage.source_name)
        .run(as_dict=True)
    )
    return {r.source_name: r for r in rows}


def _row(r, searchable) -> dict:
    flags = company_knowledge.flags(r)
    if not searchable:
        search = "no"
    elif searchable.vectors:
        search = "meaning"
    else:
        search = "keywords"
    return {
        "name": r.name,
        "kind": r.kind,
        "title": r.title,
        "status": r.status,
        "purposes": r.purposes or company_knowledge.ALL,
        "price_allowed": bool(r.price_allowed),
        "valid_from": str(r.valid_from) if r.valid_from else None,
        "valid_to": str(r.valid_to) if r.valid_to else None,
        "review_on": str(r.review_on) if r.review_on else None,
        "team": r.team or "",
        "modified": str(r.modified),
        "search": search,
        **flags,
    }


@frappe.whitelist()
@agent_only
def get_item(name: str) -> dict:
    _require_read()
    return _full(_item(name))


def _full(doc) -> dict:
    return {
        "name": doc.name,
        **{f: doc.get(f) for f in FIELDS},
        "price_allowed": bool(doc.price_allowed),
        "valid_from": str(doc.valid_from) if doc.valid_from else None,
        "valid_to": str(doc.valid_to) if doc.valid_to else None,
        "review_on": str(doc.review_on) if doc.review_on else None,
        "links": [
            {
                "link_type": row.link_type,
                "url": row.url,
                "content_post": row.content_post or "",
                "meta_post_id": row.meta_post_id or "",
            }
            for row in doc.get("links") or []
        ],
        "indexed_on": str(doc.indexed_on) if doc.indexed_on else None,
        "modified": str(doc.modified),
        "modified_by": get_fullname(doc.modified_by),
        "can_edit": company_knowledge.can_edit(),
        **company_knowledge.flags(doc),
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def save_item(values: dict | str, name: str | None = None) -> dict:
    """A new item, or the changes to one. `modified`, when sent, must still be the item's: someone
    else's later change is never overwritten."""
    _require_edit()
    values = frappe.parse_json(values) or {}
    if name:
        doc = _item(name)
        if values.get("modified") and str(doc.modified) != str(values["modified"]):
            frappe.throw(
                _(
                    "{0} changed this item meanwhile. Open it again to see the change."
                ).format(get_fullname(doc.modified_by))
            )
    else:
        doc = frappe.new_doc(ITEM)
    doc.update({f: values[f] for f in FIELDS if f in values})
    doc.price_allowed = cint(doc.price_allowed)
    for date_field in ("valid_from", "valid_to", "review_on"):
        doc.set(date_field, doc.get(date_field) or None)
    if isinstance(values.get("links"), list):
        doc.set(
            "links",
            [
                {f: (row.get(f) or None) for f in LINK_FIELDS}
                for row in values["links"]
                if isinstance(row, dict)
            ],
        )
    require_record(doc)
    # the editors' rights were checked above; the doctype's roles give write to managers only
    if name:
        doc.save(ignore_permissions=True)
    else:
        doc.insert(ignore_permissions=True)
    return _full(doc)


@frappe.whitelist(methods=["POST"])
@agent_only
def delete_item(name: str) -> dict:
    _require_edit()
    doc = _item(name)
    require_record(doc, "delete")
    frappe.delete_doc(ITEM, doc.name, ignore_permissions=True)
    return {"ok": True}


@frappe.whitelist(methods=["POST"])
@agent_only
def ask(question: str, purpose: str | None = None) -> dict:
    """Ask the AI: the reply the TBO Chat AI would give, and the items it used. Nothing is sent."""
    _require_read()
    if purpose and purpose not in company_knowledge.PURPOSES:
        frappe.throw(_("Unknown purpose {0}").format(purpose))
    question = (question or "").strip()[:MAX_QUESTION]
    if not ai_engine.get_providers(company_knowledge.reply_job()):
        frappe.throw(_("AI isn't set up. Add an API key in Settings → AI providers."))
    return company_knowledge.ask(question, purpose or None)


@frappe.whitelist()
@agent_only
def content_posts(search: str | None = None) -> list[dict]:
    """Posts the content calendar published on Facebook or Instagram, to link to a campaign."""
    _require_edit()
    return [
        {
            "post": r.post,
            "title": (r.title or "")[:140],
            "customer": r.customer or "",
            "link_type": r.link_type,
            "url": r.permalink or "",
            "meta_post_id": r.meta_post_id or "",
            "published_on": str(r.published_on) if r.published_on else None,
        }
        for r in company_knowledge.published_posts(search=(search or "").strip())
    ]


@frappe.whitelist(methods=["POST"])
@agent_only
def rebuild_search() -> dict:
    """Managers: every published item and article searched again, in a job (a new embedding
    model, or the first time)."""
    if not chat_messages.is_manager():
        frappe.throw(_("Only managers rebuild the search."), frappe.PermissionError)
    frappe.enqueue(
        "helpdesk.company_knowledge.rebuild",
        queue="long",
        job_id="company-knowledge-rebuild",
        deduplicate=True,
    )
    return {"ok": True}
