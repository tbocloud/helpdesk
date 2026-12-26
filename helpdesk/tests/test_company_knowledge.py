# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Company knowledge (phase 33, docs/messages.md): the items, search by meaning and keywords, the
AI's rule (cited items only, prices only from items that allow them), Ask the AI, the TBO Chat
reply's hook and who may use the page. Every AI call is mocked: a fake embedding model turns text
into a vector of the topics it mentions, so meaning can be told from keywords.

    bench --site <test-site> run-tests --module helpdesk.tests.test_company_knowledge
"""

import re
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from helpdesk import ai_engine, company_knowledge
from helpdesk.api import company_knowledge as api
from helpdesk.copilot import conversation
from helpdesk.test_utils import (
    create_customer,
    enable_chatwoot_bridge,
    hold_commits,
    make_agent,
    make_ai_provider,
    make_article,
    make_content_post,
    make_team,
    openai_http_response,
)
from helpdesk.tests.test_ai_engine import POST, AIProviderCase
from helpdesk.tests.test_chatwoot_bridge import ChatwootCase

ITEM = "HD Company Knowledge"
PASSAGE = "HD Knowledge Passage"
SETTINGS = "HD Chatwoot Settings"
FAKE_MODEL = "fake-embedding-model"
EMBED = "helpdesk.ai_engine.embed"
OWN_MODEL = "helpdesk.ai_engine.own_model"
CALL_AI = "helpdesk.ai_engine.call_haiku"

# the fake model's topics: a text's vector counts the words of each topic it uses
TOPICS = (
    ("price", "prices", "cost", "costs", "fee", "fees", "how much", "charge"),
    ("vacancy", "vacancies", "hiring", "job", "jobs", "career", "openings", "cv"),
    ("hours", "open", "timings", "closed", "office", "visit"),
    ("payroll", "salary", "salaries", "wages", "wps"),
    ("training", "course", "courses", "class", "learn", "workshop"),
    ("offer", "discount", "deal", "promotion"),
    ("refund", "refunded", "money back", "cancel"),
    ("who are you", "founded", "partner", "about tbo"),
    ("implementation", "erpnext", "set up", "go live"),
)


def fake_vector(text: str) -> list[float]:
    text = text.lower()
    return [
        float(sum(bool(re.search(rf"\b{re.escape(w)}\b", text)) for w in topic))
        for topic in TOPICS
    ] + [0.05]


def fake_embed(texts, job=None):
    return {"vectors": [fake_vector(t) for t in texts], "model": FAKE_MODEL}


def own_model(job=None, settings=None):
    return FAKE_MODEL if job == company_knowledge.JOB else ""


def make_item(title, text, kind="FAQ", status="Published", **values):
    return frappe.get_doc(
        {
            "doctype": ITEM,
            "kind": kind,
            "title": title,
            "text": text,
            "status": status,
            **values,
        }
    ).insert(ignore_permissions=True)


def passages(item) -> list:
    return frappe.get_all(
        PASSAGE,
        filters={"source_doctype": ITEM, "source_name": item.name},
        fields=["name", "text", "model", "embedding", "valid_to"],
        order_by="position asc",
    )


class KnowledgeCase(FrappeTestCase):
    """Rolled back after each test; the fake embedding model is on unless a test turns it off."""

    meaning = True

    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        self.addCleanup(frappe.clear_document_cache, SETTINGS, SETTINGS)
        if self.meaning:
            self.embed = self.patch(EMBED, side_effect=fake_embed)
            self.patch(OWN_MODEL, side_effect=own_model)
        else:
            self.embed = self.patch(EMBED, side_effect=AssertionError("no model"))
            self.patch(OWN_MODEL, return_value="")

    def patch(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def make_catalogue(self):
        """What marketing and HR would keep: one fact per item."""
        later = add_days(nowdate(), 30)
        self.hours = make_item(
            "Office hours in Kochi",
            "Our Kochi office is open Sunday to Thursday, 9 am to 6 pm. Visit us at Infopark.",
            kind="Office hours and contact",
        )
        self.payroll = make_item(
            "TBO Payroll",
            "Runs salaries, payslips and WPS files for companies in the UAE.",
            kind="Product",
        )
        self.fee = make_item(
            "ERPNext training course fee",
            "The ERPNext training course costs AED 1,500 per person for 5 days.",
            kind="Price",
            price_allowed=1,
            purposes="Sales",
        )
        self.offer = make_item(
            "Year-end training offer",
            "AED 300 off every training course booked before 31 December.",
            kind="Offer",
            valid_to=later,
            purposes="Sales",
        )
        self.vacancy = make_item(
            "Python developer",
            "We are hiring a Python developer with 2 years of experience. Send your CV in this chat.",
            kind="Vacancy",
            purposes="Jobs",
        )
        self.about = make_item(
            "Who we are",
            "Team Back Office (TBO) is an ERPNext partner founded in 2015, in Kochi and Dubai.",
            kind="About TBO",
        )
        self.refund = make_item(
            "Refund policy",
            "Training fees are refunded in full if you cancel 7 days before the course starts.",
            kind="Policy",
        )
        self.implementation = make_item(
            "ERPNext implementation",
            "We set up ERPNext for your company, from the first workshop to go live.",
            kind="Service",
        )

    def first(self, question, **kwargs):
        results = company_knowledge.search(question, **kwargs)["results"]
        return results[0]["name"] if results else None


class TestSearchByMeaning(KnowledgeCase):
    def test_typical_questions_get_the_right_item_first(self):
        self.make_catalogue()
        questions = {
            "When is your office open?": self.hours,
            "How much does the ERPNext training cost?": self.fee,
            "Do you have any job openings?": self.vacancy,
            "Can you run our salaries and WPS?": self.payroll,
            "Who are you?": self.about,
            "Can I get my money back?": self.refund,
            "Is there a discount or a deal right now?": self.offer,
            "TBO Payroll": self.payroll,
        }
        for question, item in questions.items():
            with self.subTest(question=question):
                self.assertEqual(self.first(question), item.name)
        self.assertEqual(company_knowledge.search("Who are you?")["mode"], "meaning")

    def test_meaning_finds_an_item_that_shares_no_word_with_the_question(self):
        self.make_catalogue()
        # no word of "job openings" is in the vacancy's title or text: only its meaning matches
        self.assertFalse(
            company_knowledge.words("Do you have any job openings?")
            & company_knowledge.words(f"{self.vacancy.title} {self.vacancy.text}")
        )
        self.assertEqual(self.first("Do you have any job openings?"), self.vacancy.name)

    def test_a_question_in_another_language_is_scored_by_meaning_alone(self):
        self.make_catalogue()
        # a weak match (0.25), as embedding models give between two languages
        near = company_knowledge.decode(passages(self.payroll)[0].embedding)
        weak = [0.25 * x for x in near]
        with patch.object(
            company_knowledge, "query_vector", return_value=(weak, FAKE_MODEL)
        ):
            results = company_knowledge.search("ശമ്പളം കൊടുക്കാൻ സഹായിക്കുമോ?")[
                "results"
            ]
            self.assertEqual(results[0]["name"], self.payroll.name)
            self.assertAlmostEqual(results[0]["score"], 0.25, places=2)
            # the same weak match in English, with a word some item has, still isn't one
            names = [
                r["name"] for r in company_knowledge.search("a Python snake")["results"]
            ]
        self.assertNotIn(self.payroll.name, names)

    def test_each_passage_keeps_its_vector_and_the_model(self):
        item = make_item("TBO Payroll", "Runs salaries and WPS files.", kind="Product")
        [row] = passages(item)
        self.assertEqual(row.model, FAKE_MODEL)
        vector = company_knowledge.decode(row.embedding)
        self.assertAlmostEqual(sum(x * x for x in vector), 1.0, places=4)
        self.assertTrue(frappe.db.get_value(ITEM, item.name, "indexed_on"))

    def test_a_long_text_is_split_into_short_passages(self):
        text = "\n\n".join(f"Paragraph {n}. " + "word " * 120 for n in range(4))
        item = make_item("Long policy", text, kind="Policy")
        rows = passages(item)
        self.assertGreater(len(rows), 1)
        self.assertTrue(
            all(len(r.text) <= company_knowledge.PASSAGE_CHARS for r in rows)
        )

    def test_a_changed_item_is_searched_again_and_only_new_text_is_embedded(self):
        # two passages: a long first paragraph, then a short one
        first = ("Runs salaries and WPS files. " * 24).strip()
        item = make_item("TBO Payroll", f"{first}\n\nFor the UAE.", kind="Product")
        before = passages(item)
        self.assertEqual(len(before), 2)
        self.embed.reset_mock()
        item.text = f"{first}\n\nFor the UAE and Saudi Arabia."
        item.save(ignore_permissions=True)
        texts = self.embed.call_args.args[0]
        self.assertEqual(len(texts), 1)
        self.assertIn("Saudi Arabia", texts[0])
        after = passages(item)
        self.assertEqual(after[0].embedding, before[0].embedding)
        self.assertIn("Saudi Arabia", after[1].text)

    def test_unchanged_text_keeps_its_vector_without_a_call(self):
        item = make_item("TBO Payroll", "Runs salaries.", kind="Product")
        self.embed.reset_mock()
        item.team = None
        item.review_on = add_days(nowdate(), 90)
        item.save(ignore_permissions=True)
        self.embed.assert_not_called()
        self.assertEqual(passages(item)[0].model, FAKE_MODEL)

    def test_drafts_are_never_searched_and_unpublishing_drops_an_item(self):
        draft = make_item("Secret price", "AED 9,999 for everything.", status="Draft")
        self.assertEqual(passages(draft), [])
        item = make_item("TBO Payroll", "Runs salaries and WPS files.", kind="Product")
        self.assertTrue(passages(item))
        item.status = "Draft"
        item.save(ignore_permissions=True)
        self.assertEqual(passages(item), [])
        self.assertIsNone(self.first("TBO Payroll salaries"))

    def test_a_deleted_item_leaves_no_passage(self):
        item = make_item("TBO Payroll", "Runs salaries.", kind="Product")
        frappe.delete_doc(ITEM, item.name, ignore_permissions=True)
        self.assertEqual(passages(item), [])

    def test_the_purpose_keeps_a_vacancy_out_of_sales(self):
        self.make_catalogue()
        question = "Do you have any job openings?"
        self.assertEqual(self.first(question, purpose="Jobs"), self.vacancy.name)
        self.assertNotIn(
            self.vacancy.name,
            [
                r["name"]
                for r in company_knowledge.search(question, purpose="Sales")["results"]
            ],
        )

    def test_published_articles_are_searched_beside_the_items(self):
        article = make_article(
            "Run payroll in ERPNext",
            "<p>Open Payroll Entry, pick the month and submit the salary slips.</p>",
        )
        rows = frappe.get_all(
            PASSAGE,
            filters={"source_doctype": "HD Article", "source_name": article.name},
        )
        self.assertTrue(rows)
        results = company_knowledge.search("How do I process salaries?")["results"]
        self.assertEqual(results[0]["name"], article.name)
        article.status = "Draft"
        article.save(ignore_permissions=True)
        self.assertFalse(
            frappe.get_all(
                PASSAGE,
                filters={"source_doctype": "HD Article", "source_name": article.name},
            )
        )

    def test_a_failing_embedding_model_leaves_keyword_search(self):
        self.embed.side_effect = ai_engine.AIProviderError(
            make_ai_provider(), "server", "down"
        )
        item = make_item("TBO Payroll", "Runs salaries and WPS files.", kind="Product")
        [row] = passages(item)
        self.assertFalse(row.embedding)
        found = company_knowledge.search("TBO Payroll")
        self.assertEqual(found["mode"], "keywords")
        self.assertEqual(found["results"][0]["name"], item.name)

    def test_the_nightly_refresh_adds_missing_vectors(self):
        self.embed.side_effect = ai_engine.AIProviderError(
            make_ai_provider(), "server", "down"
        )
        item = make_item("TBO Payroll", "Runs salaries and WPS files.", kind="Product")
        self.embed.side_effect = fake_embed
        company_knowledge.refresh()
        self.assertEqual(passages(item)[0].model, FAKE_MODEL)


class TestKeywordsOnly(KnowledgeCase):
    """No embedding model chosen: keyword search, and no AI call at all."""

    meaning = False

    def test_exact_names_still_match(self):
        self.make_catalogue()
        found = company_knowledge.search("TBO Payroll")
        self.assertEqual(found["mode"], "keywords")
        self.assertEqual(found["results"][0]["name"], self.payroll.name)
        self.assertEqual(self.first("When is your office open?"), self.hours.name)
        self.embed.assert_not_called()
        self.assertIsNone(passages(self.payroll)[0].embedding)

    def test_a_question_sharing_no_word_finds_nothing(self):
        self.make_catalogue()
        self.assertIsNone(self.first("Can I get my money back?"))


class TestExpiry(KnowledgeCase):
    def test_an_expired_offer_is_never_used(self):
        self.make_catalogue()
        question = "Is there a discount or a deal right now?"
        self.assertEqual(self.first(question), self.offer.name)
        the_day_after = add_days(self.offer.valid_to, 1)
        # the day after it ends: out of search and of the reply, without re-indexing
        self.assertNotIn(
            self.offer.name,
            [
                r["name"]
                for r in company_knowledge.search(question, today=the_day_after)[
                    "results"
                ]
            ],
        )
        self.assertNotIn(
            self.offer.name,
            [
                i["name"]
                for i in company_knowledge.for_reply(question, today=the_day_after)
            ],
        )

    def test_an_offer_ended_by_hand_is_never_given_even_before_the_refresh(self):
        self.make_catalogue()
        question = "Is there a discount or a deal right now?"
        # changed straight in the database: its passages still say it runs
        frappe.db.set_value(ITEM, self.offer.name, "valid_to", add_days(nowdate(), -1))
        self.assertNotIn(
            self.offer.name,
            [i["name"] for i in company_knowledge.for_reply(question)],
        )
        company_knowledge.refresh()
        self.assertEqual(passages(self.offer), [])

    def test_an_item_saved_after_its_end_gets_no_passage(self):
        item = make_item(
            "Summer discount",
            "AED 200 off in July.",
            kind="Offer",
            valid_from=add_days(nowdate(), -60),
            valid_to=add_days(nowdate(), -1),
        )
        self.assertEqual(passages(item), [])

    def test_an_offer_not_started_yet_waits(self):
        item = make_item(
            "New year deal",
            "A discount deal from January.",
            kind="Offer",
            valid_from=add_days(nowdate(), 5),
        )
        self.assertTrue(passages(item))
        self.assertIsNone(self.first("Any discount deal?"))
        self.assertEqual(
            self.first("Any discount deal?", today=add_days(nowdate(), 5)), item.name
        )


class TestTheItemsRules(KnowledgeCase):
    def test_purposes_are_known_names_or_all(self):
        self.assertEqual(company_knowledge.purposes_of(""), "All")
        self.assertEqual(company_knowledge.purposes_of("jobs, sales"), "Sales, Jobs")
        self.assertEqual(company_knowledge.purposes_of("Sales, All"), "All")
        with self.assertRaises(frappe.ValidationError):
            company_knowledge.purposes_of("Marketing")

    def test_the_price_is_off_by_default(self):
        item = make_item("Course fee", "AED 1,500.", kind="Price")
        self.assertEqual(item.price_allowed, 0)

    def test_a_published_item_needs_its_text_and_dates_in_order(self):
        with self.assertRaises(frappe.ValidationError):
            make_item("Empty", "")
        with self.assertRaises(frappe.ValidationError):
            make_item(
                "Backwards",
                "Text.",
                valid_from=nowdate(),
                valid_to=add_days(nowdate(), -1),
            )

    def test_the_file_the_ai_may_send_must_be_public(self):
        with self.assertRaises(frappe.ValidationError):
            make_item("Brochure", "Our brochure.", send_file="/private/files/b.pdf")

    def test_a_campaign_links_a_post_published_through_the_content_calendar(self):
        customer = create_customer("Knowledge Test Customer").name
        post = make_content_post("Year-end offer reel", customer)
        frappe.get_doc(
            {
                "doctype": "HD Content Publish",
                "parent": post.name,
                "parenttype": "HD Content Post",
                "parentfield": "meta_publishes",
                "target": "Instagram",
                "status": "Published",
                "publish_kind": "Video",
                "meta_post_id": "17900000000000001",
                "permalink": "https://www.instagram.com/reel/abc/",
            }
        ).db_insert()
        picked = [p for p in api.content_posts("Year-end") if p["post"] == post.name]
        self.assertEqual(picked[0]["link_type"], "Instagram reel")
        item = make_item(
            "Year-end campaign",
            "Our year-end campaign.",
            kind="Campaign",
            links=[{"link_type": "Web page", "content_post": post.name}],
        )
        self.assertEqual(item.links[0].url, "https://www.instagram.com/reel/abc/")
        self.assertEqual(item.links[0].meta_post_id, "17900000000000001")
        self.assertEqual(item.links[0].link_type, "Instagram reel")

    def test_a_link_must_be_a_web_address(self):
        with self.assertRaises(frappe.ValidationError):
            make_item(
                "Bad link",
                "Text.",
                links=[{"link_type": "Web page", "url": "javascript:alert(1)"}],
            )


class TestThePriceRule(FrappeTestCase):
    """Decision 5: a price only from an item marked "AI may give this price"."""

    FEE = {
        "name": "KN-00001",
        "title": "Training fee",
        "url": "",
        "excerpt": "The course costs AED 1,500 per person.",
        "source": "Company knowledge",
        "price_allowed": True,
        "prices": ["1500"],
    }
    OFFER = {
        "name": "KN-00002",
        "title": "Year-end offer",
        "url": "",
        "excerpt": "AED 300 off every course.",
        "source": "Company knowledge",
        "price_allowed": False,
        "prices": [],
    }

    def test_an_allowed_price_reaches_the_customer(self):
        text = "The course costs AED 1,500 per person."
        self.assertEqual(conversation.safe_text(text, [self.FEE]), text)

    def test_a_price_from_an_item_that_doesnt_allow_it_is_removed(self):
        text = "Yes, there is an offer. You save AED 300 on every course."
        self.assertEqual(
            conversation.safe_text(text, [self.FEE, self.OFFER]),
            "Yes, there is an offer.",
        )

    def test_another_amount_is_removed_even_beside_an_allowed_one(self):
        text = "The course costs AED 1,500. Private classes cost AED 4,000."
        self.assertEqual(
            conversation.safe_text(text, [self.FEE]), "The course costs AED 1,500."
        )

    def test_a_promise_is_removed_whatever_the_price(self):
        text = "We will refund you AED 1,500 by Monday."
        self.assertEqual(conversation.safe_text(text, [self.FEE]), "")

    def test_without_company_knowledge_every_price_is_removed_as_before(self):
        article = {"name": "a", "title": "A", "url": "", "excerpt": "AED 1,500"}
        self.assertEqual(conversation.safe_text("It costs AED 1,500.", [article]), "")

    def test_only_the_items_links_and_file_survive(self):
        item = {
            **self.FEE,
            "url": "https://teambackoffice.com/training",
            "urls": [
                "https://teambackoffice.com/training",
                "https://hub.example.com/files/brochure.pdf",
            ],
        }
        text = (
            "See https://hub.example.com/files/brochure.pdf and https://teambackoffice.com/training "
            "or https://evil.example.com/x"
        )
        self.assertEqual(
            conversation.safe_text(text, [item]),
            "See https://hub.example.com/files/brochure.pdf and https://teambackoffice.com/training or",
        )

    def test_the_rules_join_the_prompt_only_with_an_item(self):
        self.assertEqual(conversation.knowledge_rules([]), "")
        self.assertEqual(
            conversation.knowledge_rules([{"name": "a", "source": "Knowledge base"}]),
            "",
        )
        self.assertIn(
            "AI may give this price: yes", conversation.knowledge_rules([self.FEE])
        )


class TestForReply(KnowledgeCase):
    def test_items_come_with_what_the_checks_need(self):
        self.make_catalogue()
        self.fee.append(
            "links", {"link_type": "Web page", "url": "https://teambackoffice.com/t"}
        )
        self.fee.save(ignore_permissions=True)
        [first, *_rest] = company_knowledge.for_reply(
            "How much does the ERPNext training cost?"
        )
        self.assertEqual(first["name"], self.fee.name)
        self.assertEqual(first["source"], "Company knowledge")
        self.assertTrue(first["price_allowed"])
        self.assertIn("1500", first["prices"])
        self.assertEqual(first["url"], "https://teambackoffice.com/t")
        self.assertIn("AED 1,500", first["excerpt"])

    def test_a_price_not_allowed_gives_no_amounts(self):
        self.make_catalogue()
        offer = next(
            i
            for i in company_knowledge.for_reply("Is there a discount or a deal?")
            if i["name"] == self.offer.name
        )
        self.assertFalse(offer["price_allowed"])
        self.assertEqual(offer["prices"], [])

    def test_only_items_close_to_the_best_are_given(self):
        self.make_catalogue()
        names = [i["name"] for i in company_knowledge.for_reply("Who are you?")]
        self.assertEqual(names[0], self.about.name)
        self.assertNotIn(self.payroll.name, names)


def ai_answer(text, sources=(), step="answer"):
    return {
        "response": {
            "fields": {},
            "next": step,
            "text": text,
            "sources": list(sources),
            "language": "en",
        },
        "cost": 0.001,
        "model": "test-model",
    }


class TestAskTheAI(KnowledgeCase):
    def test_the_reply_cites_the_items_it_used(self):
        self.make_catalogue()
        with patch(
            CALL_AI,
            return_value=ai_answer(
                "The ERPNext training course costs AED 1,500 per person for 5 days.",
                [self.fee.name],
            ),
        ) as ai:
            result = company_knowledge.ask("How much is the ERPNext training?")
        self.assertEqual(
            result["reply"],
            "The ERPNext training course costs AED 1,500 per person for 5 days.",
        )
        self.assertEqual([u["name"] for u in result["used"]], [self.fee.name])
        self.assertEqual(result["step"], "answer")
        self.assertEqual(result["notes"], [])
        prompt, message = ai.call_args.args
        self.assertEqual(prompt, conversation.PROMPT)
        self.assertIn(conversation.KNOWLEDGE_RULES, message)
        self.assertIn("AED 1,500 per person", message)
        self.assertIn("AI may give this price: yes", message)
        self.assertEqual(ai.call_args.kwargs["job"], company_knowledge.reply_job())

    def test_a_knowledge_base_article_is_given_to_the_ai_too(self):
        article = make_article("Payroll help", "How salaries and WPS files are made.")
        company_knowledge.rebuild()
        with patch(CALL_AI, return_value=ai_answer("Here is how.", [])) as ai:
            result = company_knowledge.ask("Can you run our salaries and WPS?")
        self.assertIn(article.name, [f["name"] for f in result["found"]])
        self.assertIn(
            f"- {article.name}: {company_knowledge.ARTICLE_KIND}:", ai.call_args.args[1]
        )

    def test_an_answer_naming_no_item_is_not_sent(self):
        self.make_catalogue()
        with patch(CALL_AI, return_value=ai_answer("We are the best.", [])):
            result = company_knowledge.ask("Who are you?")
        self.assertEqual(result["step"], "question")
        self.assertIn("I couldn't find this", result["reply"])
        self.assertTrue(result["notes"])

    def test_a_price_the_item_doesnt_allow_is_cut_and_said_so(self):
        self.make_catalogue()
        with patch(
            CALL_AI,
            return_value=ai_answer(
                "Yes, there is a year-end offer. You save AED 300 on a course.",
                [self.offer.name],
            ),
        ):
            result = company_knowledge.ask("Is there a discount or a deal?")
        self.assertEqual(result["reply"], "Yes, there is a year-end offer.")
        self.assertIn("AED 300", result["before_filter"])
        self.assertTrue(any("safety filter" in n for n in result["notes"]))

    def test_an_expired_offer_is_not_given_to_the_ai(self):
        self.make_catalogue()
        frappe.db.set_value(ITEM, self.offer.name, "valid_to", add_days(nowdate(), -1))
        with patch(CALL_AI, return_value=ai_answer("No offer now.", [])) as ai:
            result = company_knowledge.ask("Is there a discount or a deal?")
        self.assertNotIn(self.offer.name, [f["name"] for f in result["found"]])
        self.assertNotIn("AED 300", ai.call_args.args[1])

    def test_the_reply_job_follows_inbox_reply_once_it_ships(self):
        self.assertEqual(
            company_knowledge.reply_job(),
            "chat" if "inbox_reply" in ai_engine.COMING_JOBS else "inbox_reply",
        )


class TestWhoMayUseIt(KnowledgeCase):
    def setUp(self):
        super().setUp()
        self.editor = make_agent("knowledge.editor@example.com", "Editor")
        self.reader = make_agent("knowledge.reader@example.com", "Reader")
        self.outsider = make_agent("knowledge.outsider@example.com", "Outsider")
        editors = make_team("Knowledge Editors Test", [self.editor])
        front_desk = make_team("Front Desk Knowledge Test", [self.reader])
        enable_chatwoot_bridge(
            messages_section=1,
            messages_team=front_desk.name,
            knowledge_editors_team=editors.name,
        )

    def test_managers_and_the_editors_team_edit_messages_people_read(self):
        self.assertTrue(company_knowledge.can_edit("Administrator"))
        self.assertTrue(company_knowledge.can_edit(self.editor))
        self.assertFalse(company_knowledge.can_edit(self.reader))
        self.assertTrue(company_knowledge.can_read(self.reader))
        self.assertFalse(company_knowledge.can_read(self.outsider))
        self.assertEqual(company_knowledge.permission_query(self.outsider), "1 = 0")
        self.assertIsNone(company_knowledge.permission_query(self.reader))

    def test_an_editor_saves_through_the_page(self):
        frappe.set_user(self.editor)
        saved = api.save_item(
            {
                "kind": "Vacancy",
                "title": "QA engineer",
                "text": "We are hiring a QA engineer.",
                "status": "Published",
                "purposes": "Jobs",
            }
        )
        self.assertEqual(saved["purposes"], "Jobs")
        self.assertFalse(saved["price_allowed"])
        changed = api.save_item(
            {"title": "QA engineer (Kochi)", "modified": saved["modified"]},
            name=saved["name"],
        )
        self.assertEqual(changed["title"], "QA engineer (Kochi)")
        # someone else's later change is never overwritten
        with self.assertRaises(frappe.ValidationError):
            api.save_item(
                {"title": "Stale", "modified": saved["modified"]}, name=saved["name"]
            )

    def test_a_reader_reads_but_cannot_change(self):
        item = make_item("TBO Payroll", "Runs salaries.", kind="Product")
        frappe.set_user(self.reader)
        listed = api.get_items()
        self.assertIn(item.name, [r["name"] for r in listed["items"]])
        self.assertFalse(listed["can_edit"])
        with self.assertRaises(frappe.PermissionError):
            api.save_item({"title": "x"}, name=item.name)
        with self.assertRaises(frappe.PermissionError):
            api.delete_item(item.name)

    def test_others_get_nothing(self):
        make_item("TBO Payroll", "Runs salaries.", kind="Product")
        frappe.set_user(self.outsider)
        with self.assertRaises(frappe.PermissionError):
            api.get_items()
        with self.assertRaises(frappe.PermissionError):
            api.ask("Who are you?")
        self.assertEqual(frappe.get_list(ITEM), [])


class TestTheViews(KnowledgeCase):
    def test_expiring_soon_and_needs_review(self):
        soon = make_item(
            "Year-end offer",
            "A deal.",
            kind="Offer",
            valid_to=add_days(nowdate(), 3),
        )
        later = make_item(
            "Next year's offer",
            "A deal.",
            kind="Offer",
            valid_to=add_days(nowdate(), 90),
        )
        stale = make_item(
            "Old price list",
            "Prices.",
            kind="Price",
            review_on=add_days(nowdate(), -1),
        )
        expiring = [r["name"] for r in api.get_items("expiring")["items"]]
        self.assertIn(soon.name, expiring)
        self.assertNotIn(later.name, expiring)
        review = api.get_items("review")["items"]
        self.assertIn(stale.name, [r["name"] for r in review])
        self.assertTrue(
            next(r for r in review if r["name"] == stale.name)["review_due"]
        )
        row = next(r for r in api.get_items()["items"] if r["name"] == soon.name)
        self.assertTrue(row["expiring"])
        self.assertEqual(row["search"], "meaning")


class TestTheTboChatReply(ChatwootCase):
    """The hook in the bridge's prompt builder, behind "Company knowledge in AI replies"."""

    QUESTION = "What does the ERPNext training course fee cost?"

    def setUp(self):
        super().setUp()
        self.addCleanup(frappe.clear_document_cache, SETTINGS, SETTINGS)
        own = patch(OWN_MODEL, return_value="")
        own.start()
        self.addCleanup(own.stop)
        self.fee = make_item(
            "ERPNext training course fee",
            "The ERPNext training course costs AED 1,500 per person.",
            kind="Price",
            price_allowed=1,
            links=[{"link_type": "Web page", "url": "https://teambackoffice.com/t"}],
        )

    def test_on_the_reply_answers_from_the_item_with_its_price_and_link(self):
        enable_chatwoot_bridge(knowledge_in_replies=1)
        ai = self.ask_ai(
            ai_answer(
                "The ERPNext training course costs AED 1,500 per person: https://teambackoffice.com/t",
                [self.fee.name],
            ),
            content=self.QUESTION,
        )
        message = ai.call_args.args[1]
        self.assertIn(conversation.KNOWLEDGE_RULES, message)
        self.assertIn(f"- {self.fee.name}: Price: ERPNext training course fee", message)
        # the rules stand outside the chat's data, the items inside it
        self.assertLess(
            message.index(conversation.KNOWLEDGE_RULES), message.index("<<<")
        )
        self.assertGreater(message.index("AED 1,500 per person"), message.index("<<<"))
        self.assertEqual(
            self.api.posted(),
            [
                "The ERPNext training course costs AED 1,500 per person: https://teambackoffice.com/t"
            ],
        )

    def test_off_the_prompt_and_the_reply_are_as_before(self):
        ai = self.ask_ai(
            ai_answer(
                "The ERPNext training course costs AED 1,500 per person.",
                [self.fee.name],
            ),
            content=self.QUESTION,
        )
        message = ai.call_args.args[1]
        self.assertNotIn(conversation.KNOWLEDGE_RULES, message)
        self.assertNotIn("Company knowledge items", message)
        self.assertNotIn("AED 1,500", message)
        # no item was given: the price is cut, and an uncited answer is never sent
        self.assertNotIn("AED 1,500", " ".join(self.api.posted()))


class TestEmbeddingsCall(AIProviderCase):
    """ai_engine.embed: the job's model through OpenAI's embeddings API, logged like any call."""

    def test_the_request_and_the_vectors_in_order(self):
        provider = make_ai_provider(model="text-embedding-3-small")
        body = {
            "data": [
                {"index": 1, "embedding": [0.0, 1.0]},
                {"index": 0, "embedding": [1.0, 0.0]},
            ],
            "usage": {"prompt_tokens": 12, "total_tokens": 12},
        }
        with patch.object(ai_engine, "get_providers", return_value=[provider]), patch(
            POST, return_value=openai_http_response(body=body)
        ) as post:
            result = ai_engine.embed(["first", "second"])
        self.assertEqual(result["vectors"], [[1.0, 0.0], [0.0, 1.0]])
        self.assertEqual(result["model"], "text-embedding-3-small")
        self.assertEqual(post.call_args.args[0], "https://api.openai.com/v1/embeddings")
        self.assertEqual(
            post.call_args.kwargs["json"],
            {"model": "text-embedding-3-small", "input": ["first", "second"]},
        )
        log = frappe.get_last_doc(
            "HDS AI Usage Log", filters={"job": "knowledge_search"}
        )
        self.assertEqual((log.model, log.input_tokens), ("text-embedding-3-small", 12))

    def test_no_model_means_no_call(self):
        with patch(POST) as post:
            self.assertIsNone(ai_engine.embed(["x"]))
        post.assert_not_called()

    def test_an_anthropic_style_model_makes_no_vectors(self):
        with patch.object(
            ai_engine,
            "get_providers",
            return_value=[make_ai_provider("Anthropic-compatible")],
        ), patch(POST) as post:
            self.assertIsNone(ai_engine.embed(["x"]))
        post.assert_not_called()

    def test_the_backup_answers_when_the_model_fails(self):
        first = make_ai_provider(model="embed-a")
        backup = make_ai_provider(model="embed-b", override=True)
        ok = openai_http_response(
            body={"data": [{"index": 0, "embedding": [1.0]}], "usage": {}}
        )
        with patch.object(
            ai_engine, "get_providers", return_value=[first, backup]
        ), patch(POST, side_effect=[openai_http_response(500, {}), ok]):
            result = ai_engine.embed(["x"])
        self.assertEqual(result["model"], "embed-b")

    def test_the_job_is_on_the_ai_models_page_with_its_own_model_only(self):
        self.assertIn("knowledge_search", ai_engine.JOBS)
        self.assertIn("knowledge_search", ai_engine.OWN_MODEL_JOBS)
        self.assertNotIn("knowledge_search", ai_engine.COMING_JOBS)
        self.assertEqual(ai_engine.job_chain("knowledge_search"), [])
