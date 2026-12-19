# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Voice notes, pictures, files and shared posts (phase 35, docs/messages.md): the switches, the
limits, the readings kept on the message, the AI answering what it read, our shared posts matched
to company knowledge, the speech-to-text call and the nightly clean-up. Every AI call is a fake.

    bench --site <test-site> run-tests --module helpdesk.tests.test_inbox_media
"""

import io
import json
import struct
import zipfile
from unittest.mock import patch

import frappe
from frappe.cache_manager import clear_doctype_map
from frappe.utils import add_days, add_months, add_to_date, now_datetime, nowdate

from helpdesk import ai_engine, ai_models, chat_messages, chatwoot_bridge, inbox_media
from helpdesk.api import messages as api
from helpdesk.test_utils import (
    ai_chat_answer,
    create_customer,
    enable_chatwoot_bridge,
    make_agent,
    make_ai_provider,
    make_chat_conversation,
    make_content_post,
    make_image_bytes,
    make_team,
    openai_http_response,
)
from helpdesk.tests import test_inbox_purposes as purposes_tests
from helpdesk.tests.test_ai_engine import POST, AIProviderCase
from helpdesk.tests.test_chat_messages import (
    DOWNLOAD,
    FakeDownload,
    MessagesCase,
    TicketsCase,
    kept,
)
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED, CALL_AI

# a customer's file on Meta's servers (Messenger, Instagram: chat_messages.is_meta_media)
META_CDN = "https://cdn.fbsbx.com/v/t59"

MESSAGE = "HD Chat Message"
FILE_ROW = "HD Chat Message File"
SETTINGS = "HD Chatwoot Settings"
ITEM = "HD Company Knowledge"
TRANSCRIBE = "helpdesk.ai_engine.transcribe"
MALAYALAM = "എനിക്ക് ഒരു ഡെമോ വേണം"
ENGLISH = "Hello, I would like a demo of your ERP software for my company please."
# make_chatwoot_payload's inbox, set outside Messages where the AI's first reply still answers
OUTSIDE_MESSAGES = 3


def ogg(seconds: float) -> bytes:
    """An Ogg Opus file's first and last pages: enough for its length."""
    first = b"OggS\x00\x02" + struct.pack("<q", 0) + b"\x00" * 12 + b"OpusHead\x01\x01"
    last = b"OggS\x00\x04" + struct.pack("<q", int(seconds * 48000)) + b"\x00" * 12
    return first + frappe.generate_hash(length=10).encode() + last


def m4a(seconds: int) -> bytes:
    header = b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00M4A mp42"
    mvhd = (
        b"mvhd" + b"\x00" * 4 + b"\x00" * 8 + struct.pack(">II", 1000, seconds * 1000)
    )
    return header + b"\x00\x00\x00\x6c" + mvhd


def make_pdf(pages: list[str]) -> bytes:
    """A small, real PDF with one line of text per page ('' for a page without text: a scan)."""
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [{}] /Count {} >>".format(
            " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages))), len(pages)
        ),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET" if text else ""
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * i} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return out


def make_docx(text: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(
            "word/document.xml",
            "<w:document><w:body><w:p><w:r><w:t>"
            + text
            + "</w:t></w:r></w:p></w:body></w:document>",
        )
    return out.getvalue()


def reading(kind="Photo", description="A photo.", text="", details="", cv=None):
    return {
        "response": {
            "kind": kind,
            "description": description,
            "text": text,
            "details": details,
            "cv": cv,
        },
        "cost": 0,
        "model": "fake-vision",
    }


def heard(text=ENGLISH, language=""):
    return {"text": text, "language": language, "model": "fake-stt"}


def make_item(title, text, kind="Campaign", status="Published", **values):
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


def publish(post: str, meta_id: str, permalink: str, target="Instagram"):
    frappe.get_doc(
        {
            "doctype": "HD Content Publish",
            "parent": post,
            "parenttype": "HD Content Post",
            "parentfield": "meta_publishes",
            "target": target,
            "status": "Published",
            "publish_kind": "Image",
            "meta_post_id": meta_id,
            "permalink": permalink,
            "published_on": now_datetime(),
        }
    ).db_insert()


class MediaCase(MessagesCase):
    """The Messages section on, with a chat to keep messages in. Files written to disk by a test
    are removed after it (the rows roll back, the files would not)."""

    def setUp(self):
        super().setUp()
        self.started = now_datetime()
        self.addCleanup(self.remove_files)
        for job in (inbox_media.VOICE_JOB, inbox_media.FILES_JOB):
            key = f"{inbox_media.CAP_TOLD_KEY}{job}:{nowdate()[:7]}"
            frappe.cache().delete_value(key)
            self.addCleanup(frappe.cache().delete_value, key)
        self.chat_row = None

    def remove_files(self):
        import os

        for name in frappe.get_all(
            "File",
            filters={"attached_to_doctype": MESSAGE, "creation": [">=", self.started]},
            pluck="name",
        ):
            path = frappe.get_doc("File", name).get_full_path()
            if os.path.exists(path):
                os.remove(path)

    def switch(self, **values):
        enable_chatwoot_bridge(**values)
        frappe.clear_document_cache(SETTINGS, SETTINGS)

    def media_chat(self, **values):
        if not self.chat_row:
            values.setdefault("status", "Pending")
            values.setdefault("channel", "Channel::Whatsapp")
            values.setdefault("window_closes_at", add_to_date(now_datetime(), hours=20))
            self.chat_row = make_chat_conversation(self.cid, **values)
        return self.chat_row

    def keep(
        self,
        data: bytes | None = None,
        file_type="Audio",
        name="voice.ogg",
        status="Waiting",
        direction="In",
        content="",
        message_id=None,
        **values,
    ):
        """A kept customer message with one file, copied as the copy job would have."""
        self.mid += 1
        doc = frappe.get_doc(
            {
                "doctype": MESSAGE,
                "conversation": self.media_chat().name,
                "chatwoot_message_id": message_id or self.mid,
                "direction": direction,
                "sender_type": "Customer" if direction == "In" else "Staff",
                "kind": "Text",
                "content": content,
                "sent_at": values.pop("sent_at", now_datetime()),
                "files": [
                    {
                        "file_type": file_type,
                        "source_url": f"{META_CDN}/files/{name}",
                        "ai_status": status,
                        **values,
                    }
                ],
            }
        ).insert(ignore_permissions=True)
        if data is not None:
            saved = frappe.get_doc(
                {
                    "doctype": "File",
                    "file_name": name,
                    "is_private": 1,
                    "content": data,
                    "attached_to_doctype": MESSAGE,
                    "attached_to_name": doc.name,
                }
            ).insert(ignore_permissions=True)
            frappe.db.set_value(
                FILE_ROW,
                doc.files[0].name,
                {"file": saved.file_url, "file_name": name, "size": len(data)},
            )
        return frappe.get_doc(MESSAGE, doc.name)

    def file_row(self, doc):
        return frappe.get_doc(FILE_ROW, doc.files[0].name)


class TestTheJobs(MediaCase):
    def test_voice_notes_and_pictures_have_left_coming(self):
        for job in ("inbox_voice", "inbox_files"):
            self.assertIn(job, ai_engine.JOBS)
            self.assertNotIn(job, ai_engine.COMING_JOBS)
        # and the purpose of a message, which came with phase 34
        self.assertNotIn("inbox_purpose", ai_engine.COMING_JOBS)
        # voice notes take a speech-to-text model of their own, never a section's chat model
        self.assertIn("inbox_voice", ai_engine.OWN_MODEL_JOBS)
        self.assertEqual(ai_engine.job_chain("inbox_voice"), [])
        # pictures and files follow the sections, like any chat job, until they get a model
        self.assertNotIn("inbox_files", ai_engine.OWN_MODEL_JOBS)

    def test_the_switches_are_off_by_default(self):
        meta = frappe.get_meta(SETTINGS)
        for field in (
            "voice_notes",
            "pictures_and_files",
            "shared_posts",
            "delete_old_files",
        ):
            self.assertEqual(str(meta.get_field(field).default), "0", field)

    def test_a_voice_note_without_a_model_says_where_to_choose_one(self):
        self.switch(voice_notes=1)
        doc = self.keep(ogg(4))
        with patch(POST) as post:
            inbox_media.read_message(doc.name)
        post.assert_not_called()
        row = self.file_row(doc)
        self.assertEqual(row.ai_status, "Skipped")
        self.assertIn("AI models page", row.ai_note)


class TestSwitchedOff(MediaCase):
    def test_nothing_is_marked_or_read_with_the_switches_off(self):
        with patch(DOWNLOAD, FakeDownload(ogg(3))), patch(
            TRANSCRIBE
        ) as transcribe, patch(AI_CONFIGURED, return_value=False):
            self.send(
                content="",
                attachments=[
                    {
                        "id": 1,
                        "file_type": "audio",
                        "data_url": f"{META_CDN}/v/voice.ogg",
                    }
                ],
            )
        transcribe.assert_not_called()
        row = kept(self.mid).files[0]
        self.assertTrue(row.file)
        self.assertFalse(row.ai_status)
        self.assertFalse(row.transcript)

    def test_a_switch_turned_off_before_the_reading_reads_nothing(self):
        doc = self.keep(ogg(3))
        with patch(TRANSCRIBE) as transcribe:
            inbox_media.read_message(doc.name)
        transcribe.assert_not_called()
        row = self.file_row(doc)
        self.assertEqual(row.ai_status, "Skipped")
        self.assertIn("switched off", row.ai_note)

    def test_a_staff_file_is_never_read(self):
        self.switch(voice_notes=1, pictures_and_files=1)
        doc = frappe.get_doc(
            {
                "doctype": MESSAGE,
                "direction": "Out",
                "files": [{"file_type": "Audio", "source_url": "https://x/a.ogg"}],
            }
        )
        inbox_media.before_keep(doc, {}, frappe.get_single(SETTINGS))
        self.assertFalse(doc.files[0].ai_status)


class TestVoiceNotes(MediaCase):
    def setUp(self):
        super().setUp()
        self.switch(voice_notes=1)

    def test_a_voice_note_is_copied_then_turned_into_text(self):
        with patch(DOWNLOAD, FakeDownload(ogg(6))), patch(
            TRANSCRIBE, return_value=heard()
        ) as transcribe, patch(AI_CONFIGURED, return_value=False):
            self.send(
                content="",
                attachments=[
                    {
                        "id": 1,
                        "file_type": "audio",
                        "data_url": f"{META_CDN}/v/voice.ogg",
                    }
                ],
            )
        row = kept(self.mid).files[0]
        self.assertEqual(row.ai_status, "Read")
        self.assertEqual(row.transcript, ENGLISH)
        self.assertEqual(row.language, "en")
        self.assertFalse(row.english)
        self.assertTrue(row.read_at)
        # the job, and the note's length for a model priced by the minute
        self.assertEqual(transcribe.call_args.kwargs["job"], "inbox_voice")
        self.assertAlmostEqual(transcribe.call_args.kwargs["seconds"], 6, places=1)
        self.assertTrue(transcribe.call_args.args[1].endswith(".ogg"))

    def test_a_malayalam_note_gets_english_for_staff(self):
        doc = self.keep(ogg(3))
        translated = {
            "response": {"language": "ml", "english": "I want a demo."},
            "cost": 0,
        }
        with patch(TRANSCRIBE, return_value=heard(MALAYALAM)), patch(
            CALL_AI, return_value=translated
        ) as ai:
            inbox_media.read_message(doc.name)
        row = self.file_row(doc)
        self.assertEqual((row.transcript, row.language), (MALAYALAM, "ml"))
        self.assertEqual(row.english, "I want a demo.")
        # counted as Voice notes, written by the AI receptionist's models
        self.assertEqual(ai.call_args.kwargs["job"], "inbox_voice")
        self.assertEqual(ai.call_args.kwargs["models_of"], "inbox_reply")
        self.assertIn(MALAYALAM, ai.call_args.args[1])

    def test_an_english_note_needs_no_translation(self):
        doc = self.keep(ogg(3))
        with patch(TRANSCRIBE, return_value=heard()), patch(CALL_AI) as ai:
            inbox_media.read_message(doc.name)
        ai.assert_not_called()
        self.assertEqual(self.file_row(doc).language, "en")

    def test_hindi_in_latin_letters_gets_english_too(self):
        doc = self.keep(ogg(3))
        translated = {"response": {"language": "hi", "english": "I need a demo."}}
        with patch(
            TRANSCRIBE, return_value=heard("mujhe aapka ek demo chahiye kal subah")
        ), patch(CALL_AI, return_value=translated):
            inbox_media.read_message(doc.name)
        row = self.file_row(doc)
        self.assertEqual((row.language, row.english), ("hi", "I need a demo."))

    def test_the_languages_scripts(self):
        self.assertEqual(inbox_media.guess_language(MALAYALAM), "ml")
        self.assertEqual(inbox_media.guess_language("أريد عرضا توضيحيا"), "ar")
        self.assertEqual(inbox_media.guess_language("मुझे डेमो चाहिए"), "hi")
        self.assertEqual(inbox_media.guess_language(ENGLISH), "en")
        self.assertEqual(inbox_media.language_code("Malayalam"), "ml")
        self.assertEqual(inbox_media.language_code("en-US"), "en")

    def test_a_note_longer_than_the_limit_is_not_sent(self):
        doc = self.keep(ogg(6 * 60))
        with patch(TRANSCRIBE) as transcribe:
            inbox_media.read_message(doc.name)
        transcribe.assert_not_called()
        row = self.file_row(doc)
        self.assertEqual(row.ai_status, "Skipped")
        self.assertIn("longer than 5 minutes", row.ai_note)

    def test_a_note_bigger_than_the_limit_is_not_sent(self):
        self.switch(voice_notes=1, max_read_mb=1)
        doc = self.keep(ogg(3) + b"\0" * (1024 * 1024 + 10))
        with patch(TRANSCRIBE) as transcribe:
            inbox_media.read_message(doc.name)
        transcribe.assert_not_called()
        self.assertIn("bigger than 1 MB", self.file_row(doc).ai_note)

    def test_the_lengths_of_the_formats_chats_send(self):
        self.assertAlmostEqual(inbox_media.audio_seconds(ogg(42)), 42, places=1)
        self.assertEqual(inbox_media.audio_seconds(m4a(75)), 75)
        self.assertAlmostEqual(
            inbox_media.audio_seconds(ai_engine.silent_wav(2)), 2, places=1
        )
        self.assertEqual(inbox_media.audio_seconds(b"not audio"), 0)
        # a WhatsApp file without an extension still goes as what it is
        self.assertEqual(inbox_media.audio_extension(ogg(1), "audio-123"), "ogg")
        self.assertEqual(inbox_media.audio_extension(m4a(1), None), "m4a")

    def test_the_monthly_cap(self):
        self.switch(voice_notes=1, voice_month_cap=1)
        self.keep(ogg(3), status="Read", read_at=now_datetime())
        doc = self.keep(ogg(3))
        # an Error Log outlives the test's rollback: it is only counted here
        with patch(TRANSCRIBE) as transcribe, patch.object(frappe, "log_error") as told:
            inbox_media.read_message(doc.name)
            inbox_media.read_message(self.keep(ogg(3)).name)
        transcribe.assert_not_called()
        self.assertIn("cap", self.file_row(doc).ai_note)
        # told once a month
        titles = [c.kwargs.get("title") for c in told.call_args_list]
        self.assertEqual(titles, ["TBO Chat: Voice notes reached its monthly cap"])

    def test_a_failing_model_marks_it_failed(self):
        doc = self.keep(ogg(3))
        error = ai_engine.AIProviderError(make_ai_provider(), "server", "down")
        with patch(TRANSCRIBE, side_effect=error):
            inbox_media.read_message(doc.name)
        row = self.file_row(doc)
        self.assertEqual(row.ai_status, "Failed")
        self.assertIn("couldn't read", row.ai_note)


class TestPicturesAndFiles(MediaCase):
    def setUp(self):
        super().setUp()
        self.switch(pictures_and_files=1)

    def test_a_picture_is_described_and_its_text_read(self):
        doc = self.keep(make_image_bytes("PNG"), file_type="Image", name="error.png")
        answer = reading(
            "Error screenshot",
            "A Sales Invoice form with a red error.",
            text="ValidationError: Customer is mandatory",
            details="Sales Invoice; saving fails",
        )
        with patch(CALL_AI, return_value=answer) as ai:
            inbox_media.read_message(doc.name)
        row = self.file_row(doc)
        self.assertEqual(
            (row.ai_status, row.reading_kind), ("Read", "Error screenshot")
        )
        self.assertIn("A Sales Invoice form", row.reading)
        self.assertIn("Text: ValidationError: Customer is mandatory", row.reading)
        self.assertIn("Details: Sales Invoice", row.reading)
        self.assertEqual(ai.call_args.kwargs["job"], "inbox_files")
        self.assertEqual(ai.call_args.kwargs["images"][0]["media_type"], "image/png")

    def test_a_big_picture_is_made_smaller_first(self):
        from PIL import Image

        out = io.BytesIO()
        Image.new("RGB", (3000, 2000), "teal").save(out, format="PNG")
        doc = self.keep(out.getvalue(), file_type="Image", name="big.png")
        with patch(CALL_AI, return_value=reading()) as ai:
            inbox_media.read_message(doc.name)
        image = ai.call_args.kwargs["images"][0]
        self.assertEqual(image["media_type"], "image/jpeg")
        import base64

        with Image.open(io.BytesIO(base64.b64decode(image["data"]))) as small:
            self.assertLessEqual(max(small.size), inbox_media.MAX_IMAGE_SIDE)

    def test_not_a_picture_is_skipped(self):
        doc = self.keep(b"not a picture", file_type="Image", name="x.png")
        with patch(CALL_AI) as ai:
            inbox_media.read_message(doc.name)
        ai.assert_not_called()
        self.assertEqual(self.file_row(doc).ai_status, "Skipped")

    def test_a_pdfs_text_is_read_and_a_cvs_key_facts_kept(self):
        text = "Anita Rao, Python developer with 5 years of experience in ERPNext"
        doc = self.keep(make_pdf([text]), file_type="File", name="cv.pdf")
        cv = {
            "name": "Anita Rao",
            "role": "Python developer",
            "experience": "5 years",
            "skills": ["Python", "ERPNext"],
            "email": "",
        }
        with patch(CALL_AI, return_value=reading("CV", "A CV.", cv=cv)) as ai:
            inbox_media.read_message(doc.name)
        row = self.file_row(doc)
        self.assertEqual((row.ai_status, row.reading_kind), ("Read", "CV"))
        # the PDF's own text was read here and given to the model as data
        self.assertIn(text, ai.call_args.args[1])
        self.assertIsNone(ai.call_args.kwargs["images"])
        self.assertIn(f"Text: {text}", row.reading)
        self.assertEqual(
            json.loads(row.cv_facts),
            {
                "name": "Anita Rao",
                "role": "Python developer",
                "experience": "5 years",
                "skills": "Python, ERPNext",
            },
        )

    def test_a_scan_sends_its_first_pages_to_the_model(self):
        from pypdf import PdfReader

        doc = self.keep(make_pdf([""] * 5), file_type="File", name="scan.pdf")
        with patch(
            CALL_AI, return_value=reading("Receipt", "A receipt.", text="Paid AED 500")
        ) as ai:
            inbox_media.read_message(doc.name)
        pdf = ai.call_args.kwargs["images"][0]
        self.assertEqual(pdf["media_type"], "application/pdf")
        import base64

        self.assertEqual(
            len(PdfReader(io.BytesIO(base64.b64decode(pdf["data"]))).pages), 3
        )
        self.assertIn("Text: Paid AED 500", self.file_row(doc).reading)

    def test_a_word_document_is_read(self):
        doc = self.keep(
            make_docx("Please quote for 20 ERPNext users"),
            file_type="File",
            name="rfq.docx",
        )
        with patch(
            CALL_AI, return_value=reading("Document", "A request for a quote.")
        ) as ai:
            inbox_media.read_message(doc.name)
        self.assertIn("Please quote for 20 ERPNext users", ai.call_args.args[1])
        self.assertEqual(self.file_row(doc).ai_status, "Read")

    def test_a_file_the_ai_doesnt_read_is_skipped(self):
        doc = self.keep(b"\x00\x01binary", file_type="File", name="data.bin")
        with patch(CALL_AI) as ai:
            inbox_media.read_message(doc.name)
        ai.assert_not_called()
        self.assertIn("PDFs", self.file_row(doc).ai_note)

    def test_an_answer_that_cant_be_read_is_no_reading(self):
        doc = self.keep(make_image_bytes("PNG"), file_type="Image", name="p.png")
        with patch(CALL_AI, return_value={"response": {"parse_error": True}}):
            inbox_media.read_message(doc.name)
        row = self.file_row(doc)
        self.assertEqual(row.ai_status, "Skipped")
        self.assertFalse(row.reading)

    def test_pdfs_go_as_documents_to_both_api_styles(self):
        pdf = [{"media_type": "application/pdf", "data": "QUJD", "name": "a.pdf"}]
        openai = ai_engine._openai_content("Read it", pdf)
        self.assertEqual(openai[1]["type"], "file")
        self.assertTrue(
            openai[1]["file"]["file_data"].startswith("data:application/pdf;base64,")
        )
        anthropic = ai_engine._anthropic_content("Read it", pdf)
        self.assertEqual(anthropic[0]["type"], "document")


class TestCVFactsForHR(MediaCase):
    def setUp(self):
        # after the rollback: the teams' assignment rules must leave Frappe's cached rule list too
        self.addCleanup(clear_doctype_map, "Assignment Rule", "HD Ticket")
        super().setUp()
        self.front = make_agent(f"front-{self.cid}@example.com")
        self.hr = make_agent(f"hr-{self.cid}@example.com")
        # both work Messages; only one of them is in HR
        desk = make_team(f"Front {self.cid}", [self.front, self.hr]).name
        self.switch(
            pictures_and_files=1,
            messages_team=desk,
            ticket_every_conversation=1,
        )

    def test_without_an_hr_team_everyone_in_messages_sees_them(self):
        self.assertTrue(inbox_media.can_see_cv(self.front))

    def test_with_an_hr_team_only_hr_and_managers_see_them(self):
        hr = make_team(f"HR {self.cid}", [self.hr]).name
        self.switch(cv_team=hr)
        self.assertFalse(inbox_media.can_see_cv(self.front))
        self.assertTrue(inbox_media.can_see_cv(self.hr))
        self.assertTrue(inbox_media.can_see_cv("Administrator"))
        row = frappe._dict(
            ai_status="Read", reading_kind="CV", cv_facts='{"name": "Anita"}'
        )
        self.assertEqual(inbox_media.file_view(row, False)["cv"], {})
        self.assertTrue(inbox_media.file_view(row, False)["cv_hidden"])
        self.assertEqual(inbox_media.file_view(row, True)["cv"], {"name": "Anita"})

    def test_the_chat_shows_the_reading_and_hides_the_cv_from_others(self):
        hr = make_team(f"HR {self.cid}", [self.hr]).name
        self.switch(cv_team=hr)
        doc = self.keep(
            make_pdf(["A CV"]),
            file_type="File",
            name="cv.pdf",
            status="Read",
            reading_kind="CV",
            reading="A CV.",
            cv_facts='{"name": "Anita Rao"}',
        )
        frappe.set_user(self.front)
        shown = api.get_conversation(doc.conversation)["messages"][-1]["files"][0]["ai"]
        self.assertEqual((shown["status"], shown["reading"]), ("Read", "A CV."))
        self.assertEqual(shown["cv"], {})
        frappe.set_user(self.hr)
        shown = api.get_conversation(doc.conversation)["messages"][-1]["files"][0]["ai"]
        self.assertEqual(shown["cv"], {"name": "Anita Rao"})


class TestWhatTheAIReads(MediaCase):
    def test_without_a_reading_the_text_is_as_before(self):
        message = {
            "id": 999999999,
            "content": "<p>See this</p>",
            "attachments": [{"file_type": "image"}, {"file_type": "audio"}],
        }
        self.assertEqual(
            chatwoot_bridge.message_text(message),
            "See this\n[Attachment: image, audio]",
        )

    def test_a_transcript_and_its_english_are_read_and_unread_files_listed(self):
        doc = self.keep(
            b"x",
            status="Read",
            transcript=MALAYALAM,
            language="ml",
            english="I want a demo.",
            content="Hi",
        )
        doc.append("files", {"file_type": "Video", "source_url": "https://x/v.mp4"})
        doc.save(ignore_permissions=True)
        text = inbox_media.text_for_ai(
            {
                "id": doc.chatwoot_message_id,
                "content": "Hi",
                "attachments": [{"file_type": "audio"}, {"file_type": "video"}],
            }
        )
        self.assertEqual(
            text,
            f"Hi\n[Voice note (ml): {MALAYALAM}]\n[In English: I want a demo.]\n[Attachment: video]",
        )
        # the same from the kept row
        self.assertEqual(inbox_media.text_for_ai(doc.name), text)

    def test_a_cv_is_read_with_its_facts(self):
        doc = self.keep(
            make_pdf(["A CV"]),
            file_type="File",
            name="cv.pdf",
            status="Read",
            reading_kind="CV",
            reading="A CV.",
            cv_facts='{"name": "Anita Rao", "role": "Python developer"}',
        )
        text = inbox_media.text_for_ai(doc.name)
        self.assertIn("[File cv.pdf, CV: A CV.]", text)
        self.assertIn("[CV: name: Anita Rao; role: Python developer]", text)


class TestTheAIAnswersIt(TicketsCase, MediaCase):
    """The AI's first reply answers what it read; while a voice note is read, the answer waits.
    In an inbox outside Messages: a Messages chat's only AI is the receptionist (the owner, 17
    Dec 2026), which answers what was heard (TestPurposesWaitForTheReading)."""

    def setUp(self):
        super().setUp()
        enable_chatwoot_bridge(
            voice_notes=1,
            inboxes=[
                {
                    "inbox_id": OUTSIDE_MESSAGES,
                    "inbox_name": "Outside Messages",
                    "channel_type": "Channel::Whatsapp",
                    "in_messages": 0,
                    "ai_replies": 1,
                }
            ],
        )

    def voice(self):
        return [
            {
                "id": 1,
                "file_type": "audio",
                "data_url": f"{META_CDN}/v/voice.ogg",
            }
        ]

    def test_the_answer_waits_while_the_note_is_read(self):
        chat = self.make_waiting_chat()
        doc = self.keep(ogg(4))
        event = chatwoot_bridge.ChatwootEvent(
            frappe.get_single(SETTINGS), "message_created", inbox_media.as_payload(doc)
        )
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=ai_chat_answer("Sure, a demo.")
        ) as ai:
            self.assertTrue(event.answer_first(chat))
            ai.assert_not_called()
            self.assertEqual(
                frappe.db.get_value(MESSAGE, doc.name, "answer_after_reading"), 1
            )
            with patch(TRANSCRIBE, return_value=heard()):
                inbox_media.read_message(doc.name)
        ai.assert_called_once()
        self.assertIn(ENGLISH, ai.call_args.args[1])
        self.assertEqual(self.api.posted(), ["Sure, a demo."])
        self.assertEqual(
            frappe.db.get_value(MESSAGE, doc.name, "answer_after_reading"), 0
        )

    def test_with_two_notes_the_last_reading_answers(self):
        chat = self.make_waiting_chat()
        first = self.keep(ogg(4))
        second = self.keep(ogg(4))
        self.assertTrue(inbox_media.answer_after_reading(chat, {}))
        frappe.db.set_value(MESSAGE, first.name, "answer_after_reading", 1)
        frappe.db.set_value(MESSAGE, second.name, "answer_after_reading", 0)
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=ai_chat_answer("Got both.")
        ) as ai, patch(TRANSCRIBE, return_value=heard()):
            inbox_media.read_message(first.name)
            ai.assert_not_called()
            self.assertEqual(
                frappe.db.get_value(MESSAGE, second.name, "answer_after_reading"), 1
            )
            inbox_media.read_message(second.name)
        ai.assert_called_once()

    def test_a_reading_that_never_finished_holds_nothing(self):
        chat = self.make_waiting_chat()
        doc = self.keep(ogg(4))
        frappe.db.set_value(
            MESSAGE,
            doc.name,
            {
                "creation": add_to_date(now_datetime(), minutes=-20),
                "answer_after_reading": 1,
            },
        )
        # a new message is answered at once
        self.assertFalse(inbox_media.answer_after_reading(chat, {}))
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=ai_chat_answer("Hello again.")
        ) as ai:
            self.assertEqual(inbox_media.finish_stale(), 1)
        ai.assert_called_once()
        self.assertEqual(self.file_row(doc).ai_status, "Failed")

    def test_a_chat_a_person_took_meanwhile_gets_no_ai_answer(self):
        chat = self.make_waiting_chat()
        doc = self.keep(ogg(4))
        inbox_media.answer_after_reading(chat, {})
        chat.set_values({"status": "Open"})
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI) as ai, patch(
            TRANSCRIBE, return_value=heard()
        ):
            inbox_media.read_message(doc.name)
        ai.assert_not_called()

    def make_waiting_chat(self):
        return chatwoot_bridge.ChatConversation(
            self.media_chat(inbox_id=OUTSIDE_MESSAGES), frappe.get_single(SETTINGS)
        )


class TestPurposesWaitForTheReading(purposes_tests.PurposesCase, MediaCase):
    """With purposes on (phase 34), a voice note still being read holds the purpose's reading and
    the receptionist's turn; once it is read, the purpose is read with what was heard and the
    receptionist answers by the purpose's mode."""

    def setUp(self):
        super().setUp()
        enable_chatwoot_bridge(voice_notes=1)

    def test_the_purpose_is_read_from_the_voice_note_once_it_is_heard(self):
        voice = [{"id": 1, "file_type": "audio", "data_url": f"{META_CDN}/v/v.ogg"}]
        # the webhook keeps the note, and its reading job hasn't run yet
        with patch(DOWNLOAD, FakeDownload(ogg(4))), patch(
            "helpdesk.inbox_media.read_message"
        ):
            first = self.say("", attachments=voice)
        self.assertNotIn("inbox_purpose", first.jobs())
        self.assertNotIn("inbox_reply", first.jobs())
        self.assertEqual(self.api.posted(), [])
        note = kept(self.mid)
        self.assertEqual(
            frappe.db.get_value(MESSAGE, note.name, "answer_after_reading"), 1
        )

        ai = purposes_tests.FakeAI(
            purposes_tests.reading(self.sales, 92, name="Anita"),
            purposes_tests.reply("We do! Shall we book a free demo?"),
        )
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            purposes_tests.CALL_AI, ai
        ), patch(purposes_tests.SUMMARY_AI, ai), patch(
            TRANSCRIBE, return_value=heard()
        ):
            inbox_media.read_message(note.name)
        self.assertIn(ENGLISH, ai.prompt("inbox_purpose"))
        self.assertIn("inbox_reply", ai.jobs())
        self.assertEqual(self.row().purpose, self.sales)
        # one answer, after the receptionist's first-reply disclosure
        posted = self.api.posted()
        self.assertEqual(len(posted), 1)
        self.assertTrue(posted[0].endswith("We do! Shall we book a free demo?"))

    def test_a_routing_failure_once_the_note_is_heard_goes_by_the_fallback(self):
        # #458's rollback fix on this path too: no purpose is left. The owner, 11 Dec 2026: never
        # the ERP support chat's questions about an error, so the fallback purpose's Off mode: a
        # person, without an AI word
        frappe.db.set_value(purposes_tests.PURPOSE, self.other, "ai_mode", "Off")
        voice = [{"id": 1, "file_type": "audio", "data_url": f"{META_CDN}/v/v.ogg"}]
        with patch(DOWNLOAD, FakeDownload(ogg(4))), patch(
            "helpdesk.inbox_media.read_message"
        ):
            self.say("", attachments=voice)
        note = kept(self.mid)
        ai = purposes_tests.FakeAI(
            purposes_tests.reading(self.sales, 92, name="Anita"),
            purposes_tests.reply("We do! Shall we book a free demo?"),
        )
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            purposes_tests.CALL_AI, ai
        ), patch(purposes_tests.SUMMARY_AI, ai), patch(
            TRANSCRIBE, return_value=heard()
        ), patch(
            "helpdesk.inbox_purposes.route",
            side_effect=frappe.ValidationError("broken"),
        ):
            inbox_media.read_message(note.name)
        row = self.row()
        self.assertFalse(row.purpose)
        self.assertNotIn("chat", ai.jobs())
        self.assertEqual(self.api.posted(), [])
        self.assertEqual(row.status, "Open")


class TestSharedPosts(MediaCase):
    def setUp(self):
        super().setUp()
        self.switch(shared_posts=1)
        self.offer = make_item(
            "Year-end ERPNext offer",
            "AED 300 off ERPNext implementation booked before 31 December.",
            links=[
                {
                    "link_type": "Instagram post",
                    "url": "https://www.instagram.com/p/C1a2B3c4D5e/",
                    "meta_post_id": "17890000000000001",
                }
            ],
        )

    def share(self, url=None, content="", file_type="share", **overrides):
        attachments = (
            [{"id": 1, "file_type": file_type, "data_url": url}] if url else []
        )
        with patch(AI_CONFIGURED, return_value=False):
            self.send(content=content, attachments=attachments, **overrides)
        return kept(self.mid)

    def test_a_shared_instagram_post_is_matched_by_its_meta_id(self):
        doc = self.share(
            "https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=17890000000000001&signature=abc",
            channel="Channel::Instagram",
        )
        self.assertEqual(doc.shared_items, self.offer.name)
        self.assertIn("asset_id=17890000000000001", doc.shared_link)
        self.assertIn(
            f"[Shared our post: Year-end ERPNext offer ({self.offer.name})]",
            inbox_media.text_for_ai(doc.name),
        )

    def test_our_link_pasted_in_whatsapp_is_matched(self):
        doc = self.share(
            content="Is this still on? https://instagram.com/p/C1a2B3c4D5e/?igsh=xyz",
            channel="Channel::Whatsapp",
        )
        self.assertEqual(doc.shared_items, self.offer.name)

    def test_a_facebook_post_id_matches_with_or_without_the_page(self):
        item = make_item(
            "Payroll launch",
            "TBO Payroll is live.",
            links=[
                {
                    "link_type": "Facebook post",
                    "url": "https://www.facebook.com/teambackoffice/posts/pfbid0abc",
                    "meta_post_id": "102938475610_556677889900",
                }
            ],
        )
        doc = self.share(
            content="https://m.facebook.com/story.php?story_fbid=556677889900&id=102938475610"
        )
        self.assertEqual(doc.shared_items, item.name)

    def test_the_campaigns_other_items_come_too(self):
        customer = create_customer(f"Shared posts {self.cid}").name
        reel = make_content_post("Diwali reel", customer, campaign=f"Diwali {self.cid}")
        poster = make_content_post(
            "Diwali poster", customer, campaign=f"Diwali {self.cid}"
        )
        publish(
            reel.name, "17890000000000777", "https://www.instagram.com/reel/Dw1w2w3w4w/"
        )
        publish(
            poster.name, "17890000000000888", "https://www.instagram.com/p/Dp1p2p3p4p/"
        )
        diwali = make_item(
            "Diwali offer",
            "20% off training in October.",
            links=[{"link_type": "Web page", "content_post": poster.name}],
        )
        # the customer shares the reel, which no item links: the poster's campaign item answers
        doc = self.share(
            "https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=17890000000000777&signature=x",
            channel="Channel::Instagram",
        )
        self.assertEqual(doc.shared_items, diwali.name)

    def test_a_draft_or_ended_item_is_never_matched(self):
        frappe.db.set_value(ITEM, self.offer.name, "valid_to", add_days(nowdate(), -1))
        doc = self.share(content="https://www.instagram.com/p/C1a2B3c4D5e/")
        self.assertFalse(doc.shared_items)

    def test_off_nothing_is_matched(self):
        self.switch(shared_posts=0)
        doc = self.share(content="https://www.instagram.com/p/C1a2B3c4D5e/")
        self.assertFalse(doc.shared_items)

    def test_another_post_isnt_ours(self):
        doc = self.share(
            "https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=17000000000000999&signature=x"
        )
        self.assertFalse(doc.shared_items)

    def test_the_ai_answers_from_the_shared_campaigns_items(self):
        doc = self.share(content="https://www.instagram.com/p/C1a2B3c4D5e/ how much?")
        message = {
            "id": doc.chatwoot_message_id,
            "message_type": "incoming",
            "content": doc.content,
        }

        def articles():
            chat = chatwoot_bridge.ChatConversation(
                frappe.get_doc("HD Chat Conversation", doc.conversation),
                frappe.get_single(SETTINGS),
            )
            return [a["name"] for a in chat.find_articles([message])]

        # "Company knowledge in AI replies" is off: the shared post's items come all the same
        self.assertEqual(articles()[0], self.offer.name)
        self.switch(shared_posts=0)
        self.assertNotIn(self.offer.name, articles())

    def test_the_keys_of_a_link(self):
        self.assertEqual(
            inbox_media.link_keys("https://www.instagram.com/reel/C1a2B3c4D5e/?igsh=1"),
            {"ig:C1a2B3c4D5e", "url:instagram.com/reel/c1a2b3c4d5e"},
        )
        self.assertEqual(inbox_media.id_keys("102_556"), {"id:102_556", "id:556"})
        # Meta's media server: only the ID counts, never its address
        self.assertEqual(
            inbox_media.link_keys(
                "https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=1789000&x=1"
            ),
            {"id:1789000"},
        )
        self.assertEqual(inbox_media.link_keys("https://teambackoffice.com"), set())


class TestInstagramFiles(MediaCase):
    def test_metas_media_servers_are_fetched_and_nothing_else(self):
        # on main, TBO Chat's own host is checked in copy_one, and each redirect too;
        # this is Meta's part
        for url, allowed in (
            ("https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=1", True),
            ("https://scontent-xyz.cdninstagram.com/v/a.jpg", True),
            ("https://video.xx.fbcdn.net/v/a.mp4", True),
            ("https://chat.example.com/rails/x.ogg", False),
            ("http://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=1", False),
            ("https://fbcdn.net.evil.example/a.jpg", False),
            ("http://169.254.169.254/latest/meta-data", False),
        ):
            self.assertEqual(chat_messages.is_meta_media(url), allowed, url)


class TestTranscriptionCall(AIProviderCase):
    """ai_engine.transcribe: the job's model through OpenAI's transcriptions API, logged like any
    call, priced by tokens or by the minute."""

    def test_the_request_and_the_usage_row(self):
        provider = make_ai_provider(model="gpt-4o-transcribe")
        body = {
            "text": "Hello",
            "usage": {"type": "tokens", "input_tokens": 30, "output_tokens": 4},
        }
        with patch.object(ai_engine, "get_providers", return_value=[provider]), patch(
            POST, return_value=openai_http_response(body=body)
        ) as post:
            result = ai_engine.transcribe(b"OggS...", "voice-1.ogg", seconds=3)
        self.assertEqual(
            result, {"text": "Hello", "language": "", "model": "gpt-4o-transcribe"}
        )
        self.assertEqual(
            post.call_args.args[0], "https://api.openai.com/v1/audio/transcriptions"
        )
        self.assertEqual(
            post.call_args.kwargs["data"],
            {"model": "gpt-4o-transcribe", "response_format": "json"},
        )
        name, data, kind = post.call_args.kwargs["files"]["file"]
        self.assertEqual((name, data, kind), ("voice-1.ogg", b"OggS...", "audio/ogg"))
        log = frappe.get_last_doc("HDS AI Usage Log", filters={"job": "inbox_voice"})
        self.assertEqual(
            (log.model, log.input_tokens, log.status),
            ("gpt-4o-transcribe", 30, "Success"),
        )

    def test_a_model_priced_by_the_minute_costs_its_minutes(self):
        frappe.get_doc(
            {
                "doctype": "HDS Model Pricing",
                "model_id": "whisper-test",
                "display_name": "whisper-test",
                "provider": "OpenAI",
                "audio_cost_per_minute": 0.006,
            }
        ).insert(ignore_permissions=True)
        self.assertAlmostEqual(
            ai_engine.estimate_cost("whisper-test", ai_engine._Usage(0, 0, 90)), 0.009
        )
        provider = make_ai_provider(model="whisper-test")
        body = {"text": "Hi", "usage": {"type": "duration", "seconds": 120}}
        with patch(POST, return_value=openai_http_response(body=body)):
            ai_engine.transcribe_with(
                provider, b"x", "v.ogg", job="inbox_voice", seconds=5
            )
        log = frappe.get_last_doc("HDS AI Usage Log", filters={"model": "whisper-test"})
        # the provider's own length wins over ours
        self.assertAlmostEqual(log.estimated_cost_usd, 0.012)

    def test_no_model_means_no_call(self):
        with patch(POST) as post:
            self.assertIsNone(ai_engine.transcribe(b"x", "v.ogg"))
        post.assert_not_called()

    def test_an_anthropic_style_model_hears_nothing(self):
        with patch.object(
            ai_engine,
            "get_providers",
            return_value=[make_ai_provider("Anthropic-compatible")],
        ), patch(POST) as post:
            self.assertIsNone(ai_engine.transcribe(b"x", "v.ogg"))
        post.assert_not_called()

    def test_the_backup_answers_when_the_model_fails(self):
        first = make_ai_provider(model="stt-a")
        backup = make_ai_provider(model="stt-b", override=True)
        ok = openai_http_response(body={"text": "Hi"})
        with patch.object(
            ai_engine, "get_providers", return_value=[first, backup]
        ), patch(POST, side_effect=[openai_http_response(500, {}), ok]):
            self.assertEqual(ai_engine.transcribe(b"x", "v.ogg")["model"], "stt-b")

    def test_trying_the_job_sends_a_second_of_silence(self):
        self.assertIn("Choose a model", ai_models.try_job("inbox_voice")["message"])
        provider = make_ai_provider(model="gpt-4o-transcribe")
        with patch.object(
            ai_engine, "get_providers", return_value=[provider]
        ), patch.object(
            ai_engine, "job_row", return_value=frappe._dict(model="gpt-4o-transcribe")
        ), patch(
            POST, return_value=openai_http_response(body={"text": ""})
        ) as post:
            result = ai_models.try_job("inbox_voice")
        self.assertTrue(result["ok"])
        self.assertTrue(post.call_args.args[0].endswith("/audio/transcriptions"))
        self.assertTrue(post.call_args.kwargs["files"]["file"][1].startswith(b"RIFF"))

    def test_another_jobs_models_answer_and_the_job_is_counted(self):
        provider = make_ai_provider()
        with patch.object(
            ai_engine, "get_providers", return_value=[provider]
        ) as providers, patch.object(
            ai_engine,
            "complete",
            return_value=('{"english": "Hi"}', ai_engine._Usage(1, 1)),
        ) as complete:
            result = ai_engine.call_haiku(
                "Reply with JSON", "x", job="inbox_voice", models_of="inbox_reply"
            )
        providers.assert_called_once_with("inbox_reply")
        self.assertEqual(complete.call_args.kwargs["job"], "inbox_voice")
        self.assertEqual(result["response"], {"english": "Hi"})

    def test_the_model_list_keeps_a_price_per_minute(self):
        ai_models.save_model(
            {
                "model": "whisper-1-test",
                "provider": "OpenAI",
                "minute_price": 0.006,
                "new": 1,
            }
        )
        self.assertEqual(
            frappe.db.get_value(
                "HDS Model Pricing", "whisper-1-test", "audio_cost_per_minute"
            ),
            0.006,
        )
        listed = next(m for m in ai_models.catalog() if m["model"] == "whisper-1-test")
        self.assertEqual(listed["minute_price"], 0.006)


class TestCleanUp(MediaCase):
    def setUp(self):
        super().setUp()
        self.old = add_months(now_datetime(), -13)

    def test_off_by_default_nothing_is_deleted(self):
        doc = self.keep(
            b"old voice", status="Read", transcript="Hello", sent_at=self.old
        )
        self.assertEqual(inbox_media.clean_up_files(), 0)
        self.assertTrue(self.file_row(doc).file)

    def test_old_customer_files_go_and_their_text_stays(self):
        self.switch(delete_old_files=1)
        doc = self.keep(
            b"old voice " + frappe.generate_hash().encode(),
            status="Read",
            transcript="Hello, a demo please.",
            content="Voice",
            sent_at=self.old,
        )
        url = self.file_row(doc).file
        self.assertGreaterEqual(inbox_media.clean_up_files(), 1)
        row = self.file_row(doc)
        self.assertFalse(row.file)
        self.assertEqual(str(row.deleted_on), nowdate())
        self.assertIn("12 months", row.note)
        self.assertEqual(row.transcript, "Hello, a demo please.")
        self.assertEqual(frappe.db.get_value(MESSAGE, doc.name, "content"), "Voice")
        self.assertFalse(
            frappe.db.exists("File", {"file_url": url, "attached_to_name": doc.name})
        )

    def test_recent_files_and_staff_files_stay(self):
        self.switch(delete_old_files=1)
        recent = self.keep(b"recent", sent_at=add_months(now_datetime(), -11))
        ours = self.keep(b"ours", direction="Out", sent_at=self.old)
        inbox_media.clean_up_files()
        self.assertTrue(self.file_row(recent).file)
        self.assertTrue(self.file_row(ours).file)

    def test_the_months_are_a_setting(self):
        self.switch(delete_old_files=1, keep_files_months=24)
        doc = self.keep(b"kept", sent_at=self.old)
        inbox_media.clean_up_files()
        self.assertTrue(self.file_row(doc).file)
