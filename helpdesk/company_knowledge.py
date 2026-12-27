# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Company knowledge (TBO Copilot phase 33): TBO's own, current facts for the AI's replies.

Each HD Company Knowledge item is one fact: an offer, a price, a vacancy, the office hours. Published
items, and published knowledge base articles, are split into short passages (HD Knowledge Passage).
Each passage gets a vector from the embedding model of the AI job `knowledge_search`; the vectors
are kept on the hub and compared in Python, which is fine for a few thousand passages. Keywords are
scored beside the meaning, so exact names (a product, a place) still match. Without an embedding
model the search uses keywords only.

Only company knowledge and the knowledge base are kept as vectors. A customer's question is turned
into a vector to search with, and never kept.

The AI's rule (`for_reply`, and `conversation.knowledge_rules`): it answers only from the items it
was given, and gives a price only from an item marked "AI may give this price". The safety filter
(`conversation.safe_text`) still removes any other price, link or promise.
"""

import base64
import hashlib
import math
import re
from array import array

import frappe
from frappe import _
from frappe.query_builder.functions import Count, Max
from frappe.utils import add_days, cint, get_url, getdate, now_datetime, nowdate

from helpdesk import ai_engine, chat_messages
from helpdesk.api.ticket_ai import html_to_text, truncate
from helpdesk.search import STOPWORDS

ITEM = "HD Company Knowledge"
PASSAGE = "HD Knowledge Passage"
ARTICLE = "HD Article"
SETTINGS = "HD Chatwoot Settings"
JOB = "knowledge_search"
PUBLISHED = "Published"

KINDS = (
    "About TBO",
    "Service",
    "Product",
    "Offer",
    "Price",
    "Office hours and contact",
    "Vacancy",
    "Campaign",
    "FAQ",
    "Policy",
)
# the purposes of phase 34's settings (HD Inbox Purpose) will take these names
PURPOSES = ("Sales", "Jobs", "Support", "Accounts")
ALL = "All"
LINK_TYPES = ("Web page", "Instagram post", "Instagram reel", "Facebook post", "Ad")
# what an item found for a reply is called beside the knowledge base's articles
SOURCE_ITEM, SOURCE_ARTICLE = "Company knowledge", "Knowledge base"
ARTICLE_KIND = "Article"

# shown under Expiring soon this many days before the item's last day
EXPIRING_DAYS = 14
# a passage is about a paragraph: short enough that its vector says one thing
PASSAGE_CHARS = 700
# what the AI gets per item, and how many items
ITEM_CHARS = 1500
ARTICLE_CHARS = 500
REPLY_ITEMS = 4
# the customer's last messages that say what they ask now
QUESTION_MESSAGES = 3
QUESTION_CHARS = 1000
# meaning counts most; keywords keep exact names on top
MEANING_WEIGHT = 0.7
KEYWORD_WEIGHT = 0.3
# with vectors: the least combined score that is still a match
MIN_SCORE = 0.2
# keywords only: a word of the title (2), or two words of the text
MIN_KEYWORD_HITS = 2
# a reply gets only the items close to the best one
RELATIVE_SCORE = 0.5
# sources a nightly refresh indexes at most (new ones, or ones without vectors)
REFRESH_SOURCES = 200

WORD = re.compile(r"[^\W_]+", re.UNICODE)
# question words and fillers that would match every item
FILLER_WORDS = {
    "about",
    "also",
    "am",
    "any",
    "can",
    "could",
    "dear",
    "did",
    "do",
    "does",
    "get",
    "give",
    "has",
    "have",
    "hello",
    "hey",
    "hi",
    "how",
    "i",
    "know",
    "like",
    "me",
    "much",
    "my",
    "need",
    "our",
    "please",
    "tell",
    "thank",
    "thanks",
    "us",
    "want",
    "we",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "would",
    "you",
    "your",
}
SKIP_WORDS = set(STOPWORDS) | FILLER_WORDS

# the passages with their vectors, per site, kept while the passages don't change
_CACHE: dict[str, tuple] = {}


# --- who may use it ---------------------------------------------------------------------------------


def editors_team() -> str | None:
    return frappe.db.get_single_value(SETTINGS, "knowledge_editors_team") or None


def can_edit(user: str | None = None) -> bool:
    """Adds and changes items: System and Agent Managers, and the knowledge editors' team chosen
    in Settings → TBO Chat (marketing and HR, for example). No names or roles in the code."""
    user = user or frappe.session.user
    if chat_messages.is_manager(user):
        return True
    team = editors_team()
    return bool(team) and bool(
        frappe.db.exists("HD Team Member", {"parent": team, "user": user})
    )


def can_read(user: str | None = None) -> bool:
    """Reads the items and asks the AI: the editors, everyone who works Messages, and
    whoever's company role ticks it."""
    from helpdesk.company_roles import ticked

    user = user or frappe.session.user
    return (
        can_edit(user)
        or chat_messages.can_use(user)
        or ticked("company-knowledge", user=user)
    )


def permission_query(user: str | None = None) -> str | None:
    return None if can_read(user) else "1 = 0"


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
    if ptype in (None, "read", "print", "report", "export", "select"):
        return can_read(user)
    return can_edit(user)


def in_replies(settings=None) -> bool:
    """The switch "Company knowledge in AI replies" (off by default)."""
    settings = settings or frappe.get_cached_doc(SETTINGS)
    return bool(cint(settings.get("knowledge_in_replies")))


# --- the item's rules -------------------------------------------------------------------------------


def purposes_of(value: str | None) -> str:
    """The item's purposes as kept: known names in their order, or All."""
    names = [p.strip() for p in (value or "").split(",") if p.strip()]
    if not names or any(n.lower() == ALL.lower() for n in names):
        return ALL
    known = {p.lower(): p for p in PURPOSES}
    unknown = [n for n in names if n.lower() not in known]
    if unknown:
        frappe.throw(
            _("Unknown purpose {0}: use {1} or All.").format(
                ", ".join(unknown), ", ".join(PURPOSES)
            )
        )
    chosen = {known[n.lower()] for n in names}
    return ", ".join(p for p in PURPOSES if p in chosen)


def validate_item(doc):
    doc.title = (doc.title or "").strip()
    doc.purposes = purposes_of(doc.purposes)
    if (
        doc.valid_from
        and doc.valid_to
        and getdate(doc.valid_to) < getdate(doc.valid_from)
    ):
        frappe.throw(_("Valid to must be on or after valid from."))
    if doc.status == PUBLISHED and not (doc.text or "").strip():
        frappe.throw(
            _("Write the text before publishing: the AI answers only from it.")
        )
    if doc.send_file and doc.send_file.startswith("/private/"):
        frappe.throw(
            _(
                "A customer can open only a public file. Upload the file the AI may send as public."
            )
        )
    for row in doc.get("links") or []:
        fill_from_post(row)
        url = (row.url or "").strip()
        if not url:
            frappe.throw(
                _("Links row {0}: add the URL or pick a post.").format(row.idx)
            )
        if not re.match(r"https?://", url):
            frappe.throw(
                _("Links row {0}: the URL must start with https://").format(row.idx)
            )
        row.url = url


def fill_from_post(row):
    """A link picked from the content calendar: the post's live link and Meta ID."""
    if not row.get("content_post"):
        return
    published = published_posts(post=row.content_post, limit=10)
    if not published:
        frappe.throw(
            _(
                "Links row {0}: {1} isn't published on Facebook or Instagram yet."
            ).format(row.idx, row.content_post)
        )
    # a post on both Facebook and Instagram: the one whose link was picked, else the newest
    post = next((p for p in published if p.permalink == row.get("url")), published[0])
    row.meta_post_id = post.meta_post_id
    if not row.get("url"):
        row.url = post.permalink
    if row.get("link_type") in (None, "", "Web page"):
        row.link_type = post.link_type


def published_posts(
    search: str | None = None, post: str | None = None, limit: int = 50
) -> list:
    """Posts the content calendar published on Facebook or Instagram, newest first, with their
    live link and Meta ID (HD Content Publish)."""
    publish = frappe.qb.DocType("HD Content Publish")
    content = frappe.qb.DocType("HD Content Post")
    query = (
        frappe.qb.from_(publish)
        .join(content)
        .on(content.name == publish.parent)
        .select(
            content.name.as_("post"),
            content.title,
            content.customer,
            publish.target,
            publish.publish_kind,
            publish.meta_post_id,
            publish.permalink,
            publish.published_on,
        )
        .where(publish.parenttype == "HD Content Post")
        .where(publish.status == "Published")
        .orderby(publish.published_on, order=frappe.qb.desc)
        .limit(limit)
    )
    if post:
        query = query.where(content.name == post)
    if search:
        query = query.where(
            content.title.like(f"%{search}%") | content.name.like(f"%{search}%")
        )
    rows = query.run(as_dict=True)
    for row in rows:
        row.link_type = (
            "Facebook post"
            if row.target == "Facebook"
            else "Instagram reel"
            if row.publish_kind == "Video"
            else "Instagram post"
        )
    return rows


def expired(valid_to, today=None) -> bool:
    return bool(valid_to) and getdate(valid_to) < getdate(today or nowdate())


def applies(row, today=None, purpose: str | None = None) -> bool:
    """An item or passage counts today, and for the purpose (None: any)."""
    today = getdate(today or nowdate())
    if row.get("valid_from") and getdate(row.valid_from) > today:
        return False
    if expired(row.get("valid_to"), today):
        return False
    if purpose and (row.get("purposes") or ALL) != ALL:
        return purpose in [p.strip() for p in row.purposes.split(",")]
    return True


# --- passages: the index ----------------------------------------------------------------------------


def index_later(doctype: str, name: str):
    """Search the source again in a job: its vectors come from the AI system, which may be slow.
    Not deduplicated: a job already running read the item before this change."""
    frappe.enqueue(
        "helpdesk.company_knowledge.index",
        queue="short",
        enqueue_after_commit=True,
        now=frappe.flags.in_test,
        doctype=doctype,
        name=name,
    )


def on_article_change(doc, method=None):
    """A knowledge base article was saved: published ones are searched, others drop out."""
    index_later(ARTICLE, doc.name)


def on_article_trash(doc, method=None):
    remove_passages(ARTICLE, doc.name)


def remove_passages(doctype: str, name: str):
    frappe.db.delete(PASSAGE, {"source_doctype": doctype, "source_name": name})


def searchable(doctype: str, doc) -> bool:
    if doctype == ARTICLE:
        return doc.status == PUBLISHED
    return doc.status == PUBLISHED and not expired(doc.valid_to)


def split_text(text: str, size: int = PASSAGE_CHARS) -> list[str]:
    """Paragraphs packed into passages of at most `size` characters; a longer paragraph is cut
    between sentences."""
    pieces = []
    for paragraph in re.split(r"\n\s*\n", (text or "").strip()):
        paragraph = re.sub(r"\s+", " ", paragraph).strip()
        if len(paragraph) <= size:
            if paragraph:
                pieces.append(paragraph)
            continue
        sentence_run = ""
        for sentence in re.split(r"(?<=[.!?؟])\s+", paragraph):
            while len(sentence) > size:
                if sentence_run:
                    pieces.append(sentence_run)
                    sentence_run = ""
                pieces.append(sentence[:size])
                sentence = sentence[size:]
            if sentence_run and len(sentence_run) + 1 + len(sentence) > size:
                pieces.append(sentence_run)
                sentence_run = ""
            sentence_run = f"{sentence_run} {sentence}".strip()
        if sentence_run:
            pieces.append(sentence_run)
    passages, current = [], ""
    for piece in pieces:
        if current and len(current) + 2 + len(piece) > size:
            passages.append(current)
            current = ""
        current = f"{current}\n\n{piece}" if current else piece
    if current:
        passages.append(current)
    return passages


def parts_of(doctype: str, doc) -> list[dict]:
    """The source's passages, each with the text its vector is made from (kind and title first,
    so a short passage still says what it is about)."""
    if doctype == ARTICLE:
        kind, text, values = ARTICLE_KIND, html_to_text(doc.content), {}
    else:
        kind, text = doc.kind, doc.text
        values = {
            "purposes": doc.purposes or ALL,
            "valid_from": doc.valid_from,
            "valid_to": doc.valid_to,
            "price_allowed": cint(doc.price_allowed),
        }
    parts = []
    for position, chunk in enumerate(split_text(text) or [""]):
        embed_text = f"{kind}: {doc.title}\n\n{chunk}".strip()
        parts.append(
            {
                "title": doc.title,
                "kind": kind,
                "position": position,
                "text": chunk,
                "embed_text": embed_text,
                "text_hash": hashlib.sha1(embed_text.encode()).hexdigest(),
                "purposes": ALL,
                **values,
            }
        )
    return parts


def index(doctype: str, name: str):
    """The source's passages, written again: published and current ones get passages, others none.
    A passage whose text and model are unchanged keeps its vector; the others get new ones. When
    the AI system can't make them, the passages are kept for keyword search and the nightly
    refresh tries again."""
    doc = frappe.get_doc(doctype, name) if frappe.db.exists(doctype, name) else None
    if not doc or not searchable(doctype, doc):
        remove_passages(doctype, name)
        return
    parts = parts_of(doctype, doc)
    model = ai_engine.own_model(JOB)
    if model:
        old = {
            row.text_hash: row
            for row in frappe.get_all(
                PASSAGE,
                filters={"source_doctype": doctype, "source_name": name},
                fields=["text_hash", "model", "embedding"],
            )
            if row.model == model and row.embedding
        }
        for part in parts:
            if part["text_hash"] in old:
                part["model"] = model
                part["embedding"] = old[part["text_hash"]].embedding
        missing = [part for part in parts if not part.get("embedding")]
        vectors, made_by = make_vectors([part["embed_text"] for part in missing])
        for part, vector in zip(missing, vectors or []):
            part["model"] = made_by
            part["embedding"] = encode(vector)
    remove_passages(doctype, name)
    for part in parts:
        part.pop("embed_text")
        frappe.get_doc(
            {
                "doctype": PASSAGE,
                "source_doctype": doctype,
                "source_name": name,
                **part,
            }
        ).insert(ignore_permissions=True)
    if doctype == ITEM:
        frappe.db.set_value(
            ITEM, name, "indexed_on", now_datetime(), update_modified=False
        )


def make_vectors(texts: list[str]) -> tuple[list | None, str]:
    """(vectors, model) from the AI system, or (None, "") when it can't make them now. A
    provider's failure is recorded and alerted by the AI engine; only a fault of ours is logged."""
    if not texts:
        return None, ""
    try:
        result = ai_engine.embed(texts, JOB)
    except ai_engine.AIProviderError:
        return None, ""
    except Exception:
        frappe.log_error(title="Company knowledge: vectors not made")
        return None, ""
    if not result:
        return None, ""
    return result["vectors"], result["model"]


def encode(vector) -> str:
    """A vector kept as unit length, float32, base64: a dot product is then the cosine."""
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return base64.b64encode(array("f", (x / norm for x in vector)).tobytes()).decode()


def decode(text: str) -> array:
    vector = array("f")
    vector.frombytes(base64.b64decode(text))
    return vector


def unit(vector) -> array:
    return decode(encode(vector))


def similarity(a, b) -> float:
    if a is None or b is None or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def refresh(limit: int | None = REFRESH_SOURCES, everything: bool = False):
    """Nightly: expired items and unpublished or deleted sources drop out; published sources
    without passages, or without vectors of the job's model, are indexed again (at most `limit`,
    None for all). `everything` indexes every published source again (Rebuild search)."""
    today = nowdate()
    passage = frappe.qb.DocType(PASSAGE)
    frappe.qb.from_(passage).delete().where(passage.valid_to < today).run()
    source = ["source_doctype", "source_name"]
    indexed = {
        (row.source_doctype, row.source_name)
        for row in frappe.get_all(PASSAGE, fields=source)
    }
    model = ai_engine.own_model(JOB)
    # sources with a passage that has no vector of the job's model
    stale = (
        {
            (row.source_doctype, row.source_name)
            for row in frappe.get_all(
                PASSAGE,
                fields=source,
                or_filters=[["embedding", "is", "not set"], ["model", "!=", model]],
            )
        }
        if model
        else set()
    )
    item = frappe.qb.DocType(ITEM)
    wanted = {
        (ITEM, name)
        for name in frappe.qb.from_(item)
        .select(item.name)
        .where(item.status == PUBLISHED)
        .where(item.valid_to.isnull() | (item.valid_to >= today))
        .run(pluck=True)
    } | {
        (ARTICLE, name)
        for name in frappe.get_all(ARTICLE, filters={"status": PUBLISHED}, pluck="name")
    }
    for doctype, name in indexed - wanted:
        remove_passages(doctype, name)
    due = [
        key
        for key in sorted(wanted)
        if everything or key not in indexed or key in stale
    ]
    for doctype, name in due[:limit] if limit else due:
        index(doctype, name)
    return len(due)


def rebuild():
    """Every published source again; an unchanged passage keeps its vector."""
    refresh(limit=None, everything=True)


# --- search -----------------------------------------------------------------------------------------


def stem(word: str) -> str:
    """A rough English stem, so vacancies finds vacancy and pricing finds price."""
    if word.endswith("ies") and len(word) > 4:
        word = word[:-3] + "y"
    elif word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        word = word[:-1]
    if word.endswith("ing") and len(word) > 5:
        word = word[:-3]
    elif word.endswith("ed") and len(word) > 4:
        word = word[:-2]
    if word.endswith("e") and len(word) > 3:
        word = word[:-1]
    return word


def words(text: str) -> set[str]:
    return {
        stem(word)
        for word in WORD.findall((text or "").lower())
        if len(word) > 1 and word not in SKIP_WORDS
    }


def keyword_hits(terms: set[str], row) -> int:
    """2 for each term in the title (or kind), 1 for each in the text."""
    return sum(2 * (t in row.title_words) + (t in row.text_words) for t in terms)


def _passages() -> list:
    """Every passage with its vector, read again only when the passages changed."""
    passage = frappe.qb.DocType(PASSAGE)
    count, latest = (
        frappe.qb.from_(passage)
        .select(Count(passage.name), Max(passage.modified))
        .run()[0]
    )
    key = (count, str(latest))
    cached = _CACHE.get(frappe.local.site)
    if cached and cached[0] == key:
        return cached[1]
    rows = frappe.get_all(
        PASSAGE,
        fields=[
            "name",
            "source_doctype",
            "source_name",
            "title",
            "kind",
            "text",
            "purposes",
            "valid_from",
            "valid_to",
            "price_allowed",
            "model",
            "embedding",
        ],
        limit=0,
    )
    for row in rows:
        embedding = row.pop("embedding", None)
        row.vector = decode(embedding) if embedding else None
        row.title_words = words(f"{row.title} {row.kind}")
        row.text_words = words(row.text)
    _CACHE[frappe.local.site] = (key, rows)
    return rows


def query_vector(text: str) -> tuple[array | None, str]:
    """The question's vector and the model that made it; (None, "") without one."""
    if not ai_engine.own_model(JOB):
        return None, ""
    vectors, model = make_vectors([text])
    if not vectors:
        return None, ""
    return unit(vectors[0]), model


def search(
    text: str,
    purpose: str | None = None,
    limit: int = 10,
    today=None,
    articles: bool = True,
) -> dict:
    """The sources that best answer `text`, best first: {results, mode}. Each result is a source
    (an item or an article) with its best passage and score. `mode` is "meaning" when the
    question got a vector, else "keywords". Only what applies today and to the purpose counts."""
    text = (text or "").strip()[:QUESTION_CHARS]
    terms = words(text)
    vector, model = query_vector(text) if text else (None, "")
    rows = [
        (row, keyword_hits(terms, row))
        for row in _passages()
        if (articles or row.source_doctype != ARTICLE) and applies(row, today, purpose)
    ]
    # a question in Malayalam or Arabic shares no word with English items: keywords then say
    # nothing, so they must not pull every score down
    by_words = any(hits for _row, hits in rows)
    best: dict[tuple, tuple] = {}
    for row, hits in rows:
        if vector is not None and row.vector is not None and row.model == model:
            meaning = similarity(vector, row.vector)
            keyword = hits / (3 * len(terms)) if terms else 0.0
            score = max(meaning, 0.0)
            if by_words:
                score = MEANING_WEIGHT * score + KEYWORD_WEIGHT * keyword
            if score < MIN_SCORE:
                continue
        else:
            # no vector of the question's model yet (the AI system failed, or another model
            # made it): found by its keywords until the nightly refresh adds one
            if hits < MIN_KEYWORD_HITS:
                continue
            score = hits / (3 * len(terms))
        key = (row.source_doctype, row.source_name)
        if key not in best or score > best[key][0]:
            best[key] = (score, row)
    ranked = sorted(best.values(), key=lambda pair: pair[0], reverse=True)[:limit]
    return {
        "mode": "meaning" if vector is not None else "keywords",
        "results": [
            {
                "doctype": row.source_doctype,
                "name": row.source_name,
                "title": row.title,
                "kind": row.kind,
                "passage": row.text,
                "score": round(score, 3),
            }
            for score, row in ranked
        ],
    }


# --- the AI's rule ----------------------------------------------------------------------------------


def for_reply(
    text: str, purpose: str | None = None, limit: int = REPLY_ITEMS, today=None
) -> list[dict]:
    """The items (and knowledge base articles) the AI may answer `text` from, best first, shaped
    like `find_related_articles`' articles so the reply's checks treat them alike: `name`,
    `title`, `url`, `excerpt`, plus `source`, `kind`, `price_allowed`, `prices`, `urls` (the
    links the AI may give) and `valid_to`. Each item is read again: one unpublished or expired
    since it was indexed is never given."""
    results = search(text, purpose, limit=limit, today=today)["results"]
    if not results:
        return []
    top = results[0]["score"]
    items = []
    for result in results:
        if result["score"] < top * RELATIVE_SCORE:
            break
        item = (
            _article_for_reply(result)
            if result["doctype"] == ARTICLE
            else _item_for_reply(result["name"], today, purpose)
        )
        if item:
            items.append(item)
    return items


def _item_for_reply(name: str, today=None, purpose: str | None = None) -> dict | None:
    from helpdesk.copilot.conversation import amounts

    doc = frappe.get_doc(ITEM, name) if frappe.db.exists(ITEM, name) else None
    if not doc or doc.status != PUBLISHED or not applies(doc, today, purpose):
        return None
    links = [row.url for row in doc.get("links") or [] if row.url]
    file_url = get_url(doc.send_file) if doc.send_file else ""
    text = (doc.text or "").strip()
    return {
        "name": doc.name,
        "title": doc.title,
        "url": links[0] if links else "",
        "urls": [*links, *([file_url] if file_url else [])],
        "excerpt": truncate(text, ITEM_CHARS),
        "source": SOURCE_ITEM,
        "kind": doc.kind,
        "price_allowed": bool(cint(doc.price_allowed)),
        # every amount the item states: the safety filter lets only these through
        "prices": sorted(amounts(f"{doc.title} {text} {doc.valid_to or ''}"))
        if cint(doc.price_allowed)
        else [],
        "valid_to": str(doc.valid_to) if doc.valid_to else "",
        "file_url": file_url,
    }


def _article_for_reply(result: dict) -> dict | None:
    if frappe.db.get_value(ARTICLE, result["name"], "status") != PUBLISHED:
        return None
    return {
        "name": result["name"],
        "title": result["title"],
        "url": get_url(f"/helpdesk/kb-public/articles/{result['name']}"),
        "excerpt": truncate(result["passage"], ARTICLE_CHARS),
        "source": SOURCE_ARTICLE,
    }


def is_item(article: dict) -> bool:
    return article.get("source") == SOURCE_ITEM


def split(articles: list[dict]) -> tuple[list[dict], list[dict]]:
    """(company knowledge items, the other articles)."""
    return (
        [a for a in articles if is_item(a)],
        [a for a in articles if not is_item(a)],
    )


def question_of(customer_text: list[str]) -> str:
    """What the customer asks now: their last messages, newest first."""
    recent = [t for t in customer_text[-QUESTION_MESSAGES:] if t]
    return truncate("\n".join(reversed(recent)), QUESTION_CHARS)


def add_to_articles(
    articles: list[dict], customer_text: list[str], settings=None
) -> list[dict]:
    """The TBO Chat reply's articles, with the company knowledge found for the customer's last
    messages, while "Company knowledge in AI replies" is on. Off: the articles as they are."""
    if not in_replies(settings) or not customer_text:
        return articles
    try:
        found = for_reply(question_of(customer_text))
    except Exception:
        # the reply still goes, from the knowledge base alone
        frappe.log_error(title="Company knowledge: not found for a reply")
        return articles
    names = {a["name"] for a in articles}
    return [*articles, *(item for item in found if item["name"] not in names)]


def prompt_block(items: list[dict]) -> str:
    """The items as the AI reads them, in the chat's data."""
    lines = ["Company knowledge items (TBO's own facts, current today):"]
    for item in items:
        kind = item.get("kind") or ARTICLE_KIND
        lines.append(f"- {item['name']}: {kind}: {item['title']}")
        lines.append(
            "  AI may give this price: "
            + ("yes" if item.get("price_allowed") else "no")
        )
        if item.get("valid_to"):
            lines.append(f"  Valid until: {item['valid_to']}")
        lines.append(f"  Text: {item['excerpt']}")
        if item.get("urls"):
            lines.append("  Links: " + ", ".join(item["urls"]))
    return "\n".join(lines)


def reply_job() -> str:
    """The TBO Chat reply's AI job: `inbox_reply` once it has left "coming", else `chat`."""
    if "inbox_reply" in ai_engine.JOBS and "inbox_reply" not in ai_engine.COMING_JOBS:
        return "inbox_reply"
    return "chat"


def ask(question: str, purpose: str | None = None) -> dict:
    """Ask the AI: the reply the TBO Chat AI would give `question` from company knowledge, and the
    items it used. The same prompt, rules and safety filter as a real reply; nothing is sent or
    kept but the usage row."""
    from helpdesk.copilot import conversation

    question = (question or "").strip()
    if not question:
        frappe.throw(_("Type a customer's question."))
    items = for_reply(question, purpose)
    chat = "\n\n".join(
        [
            prompt_block(items) if items else "Company knowledge items: none match.",
            "The chat so far, oldest first (the last one is the latest):",
            f"[Customer]\n{question}",
        ]
    )
    message = "\n\n".join(
        [
            conversation.TBO_CHAT_NOTE + conversation.knowledge_rules(items),
            "Fields so far: {}",
            "Knowledge base article names: "
            + (", ".join(a["name"] for a in items) or "none"),
            "The chat, as data:",
            "<<<",
            chat,
            ">>>",
        ]
    )
    result = ai_engine.call_haiku(conversation.PROMPT, message, job=reply_job())
    answer = result.get("response") if isinstance(result.get("response"), dict) else {}
    found = [
        {
            "name": a["name"],
            "title": a["title"],
            "kind": a.get("kind") or ARTICLE_KIND,
            "source": a["source"],
        }
        for a in items
    ]
    if not answer or answer.get("parse_error"):
        return {
            "reply": "",
            "step": "error",
            "used": [],
            "found": found,
            "notes": [_("The AI's answer couldn't be read: a person would take over.")],
        }
    raw = str(answer.get("text") or "")
    reply = conversation.safe_text(raw, items)
    used = conversation.cited(answer, items)
    step = answer.get("next") if answer.get("next") in conversation.NEXT else "question"
    notes = []
    if conversation.cut_for_safety(raw, reply):
        notes.append(
            _(
                "The safety filter took out a price, link or promise the AI wrote; the customer would not see it."
            )
        )
    if step == "answer" and not used:
        notes.append(
            _(
                "The AI named no item it was given, so this answer would not be sent: the customer would be asked what they need instead."
            )
        )
        reply = conversation._offer(frappe._dict(language=answer.get("language")))
        step = "question"
    elif step == "handover":
        notes.append(_("The AI would hand the chat to a person."))
    elif step == "summary":
        notes.append(_("The AI would raise a ticket for a person."))
    return {
        "reply": reply,
        "before_filter": raw if reply != raw else "",
        "step": step,
        "used": [
            {
                "name": a["name"],
                "title": a["title"],
                "kind": a.get("kind") or ARTICLE_KIND,
                "source": a["source"],
            }
            for a in used
        ],
        "found": found,
        "notes": notes,
    }


# --- the page's lists -------------------------------------------------------------------------------


def flags(row, today=None) -> dict:
    """What the list shows in colour: expired, expiring soon, review due."""
    today = getdate(today or nowdate())
    soon = add_days(today, EXPIRING_DAYS)
    return {
        "expired": expired(row.valid_to, today),
        "expiring": bool(row.valid_to)
        and today <= getdate(row.valid_to) <= getdate(soon),
        "review_due": bool(row.review_on) and getdate(row.review_on) <= today,
    }
