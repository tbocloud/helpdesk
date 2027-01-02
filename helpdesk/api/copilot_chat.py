"""The Copilot panel in TBO Support (Phase 6, H20): the staff assistant on the web.

The same engine as the Teams bot (helpdesk.copilot.assistant); docs/tbo-copilot.md, "Staff assistant".
"""

import json

import frappe
from frappe import _

from helpdesk.copilot import assistant, today
from helpdesk.utils import agent_only

CHANNEL = "Web"
# two minutes of a browser's recording, with room
MAX_VOICE_BYTES = 8 * 1024 * 1024


def _parse(value, default):
    if isinstance(value, str):
        try:
            return json.loads(value) if value else default
        except ValueError:
            return default
    return value if value is not None else default


@frappe.whitelist()
@agent_only
def history(limit: int = 40) -> dict:
    """The person's panel chat, oldest first, and the chat's name (files are uploaded to it)."""
    chat = assistant.chat_for(frappe.session.user, CHANNEL)
    return {
        "chat": chat.name,
        "messages": assistant.history(frappe.session.user, CHANNEL, int(limit)),
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def send(
    message: str = "",
    files: list | str | None = None,
    ticket: str | None = None,
    page: str | None = None,
) -> dict:
    """A message (and files already uploaded to the person's chat); the chat after Copilot's answer.
    `ticket` is the one open beside the panel: a message that names none is about it.
    `page` is the address of the page beside it, so that "this page" and "here" have a meaning."""
    user = frappe.session.user
    chat = assistant.chat_for(user, CHANNEL)
    names = [
        name
        for name in _parse(files, [])
        if frappe.db.get_value(
            "File", name, ["attached_to_doctype", "attached_to_name"]
        )
        == (assistant.CHAT, chat.name)
    ]
    assistant.receive(
        user, CHANNEL, message or "", names, on_page=ticket, page=page
    )  # the replies are kept in the chat
    return history()


@frappe.whitelist(methods=["POST"])
@agent_only
def transcribe() -> dict:
    """The panel's microphone: a short recording as text, for the message box. Nothing is kept;
    the person reads it before sending. The model is the one voice notes use (AI models)."""
    from helpdesk import ai_engine

    content = getattr(frappe.local, "uploaded_file", None)
    if content is None and frappe.request and frappe.request.files.get("file"):
        content = frappe.request.files["file"].stream.read(MAX_VOICE_BYTES + 1)
    if not content:
        frappe.throw(_("The recording is empty."))
    if len(content) > MAX_VOICE_BYTES:
        frappe.throw(_("That recording is too long. Keep it under two minutes."))
    # Safari records mp4, the others webm
    kind = "mp4" if content[4:8] == b"ftyp" else "webm"
    try:
        heard = ai_engine.transcribe(content, f"voice.{kind}")
    except ai_engine.AIProviderError:
        frappe.log_error(title="Copilot could not turn a recording into text")
        frappe.throw(_("The recording could not be turned into text. Try again."))
    if heard is None:
        frappe.throw(_("No speech-to-text model is set (AI models, Voice notes)."))
    return {"text": heard["text"]}


@frappe.whitelist(methods=["POST"])
@agent_only
def rate(message: str, rating: str = "", note: str = "") -> dict:
    """The thumbs under one of Copilot's answers: Good, Wrong (and what was wrong), or taken back."""
    if rating not in ("", "Good", "Wrong"):
        frappe.throw(_("Unknown rating"))
    row = frappe.db.get_value(
        assistant.MESSAGE, message, ["user", "direction"], as_dict=True
    )
    if not row or row.user != frappe.session.user or row.direction != "Out":
        frappe.throw(_("That answer is not in your chat."), frappe.PermissionError)
    frappe.db.set_value(
        assistant.MESSAGE,
        message,
        {"rating": rating, "rating_note": note[:1000] if rating == "Wrong" else ""},
        update_modified=False,
    )
    return {"rating": rating}


@frappe.whitelist()
@agent_only
def get_today() -> list[dict]:
    """The Today card at the top of the panel: what needs the person now (copilot/today.py)."""
    return today.items()


@frappe.whitelist(methods=["POST"])
@agent_only
def show_decision(kind: str, name: str) -> dict:
    """The Today card's button on a decision: its own card, with Approve and Reject, in the chat."""
    today.show(frappe.session.user, CHANNEL, kind, name)
    return history()


@frappe.whitelist(methods=["POST"])
@agent_only
def attach():
    """The paperclip in Copilot's chats (Phase 23, A6). Frappe's upload_file calls this with the
    uploaded file instead of saving it, because agents have no write permission on HDS Copilot
    Chat itself: the File goes on the person's own chat, or on a ticket's chat they may write in."""
    from helpdesk.copilot import thread

    user = frappe.session.user
    chat = str(frappe.form_dict.get("docname") or "")
    content = getattr(frappe.local, "uploaded_file", None)
    filename = getattr(frappe.local, "uploaded_filename", None)
    if not chat or content is None or not filename:
        frappe.throw(_("No file came with the upload."))
    row = frappe.db.get_value(assistant.CHAT, chat, ["user", "ticket"], as_dict=True)
    if not row:
        frappe.throw(_("That chat does not exist."), frappe.DoesNotExistError)
    if row.ticket:
        # the answer decides `allowed`; nothing is shown without it
        allowed = frappe.has_permission(  # nosemgrep
            "HD Ticket", "read", str(row.ticket)
        ) and thread.may_write(user, str(row.ticket))
    else:
        allowed = row.user == user
    if not allowed:
        frappe.throw(_("You may not add files to that chat."), frappe.PermissionError)
    return frappe.get_doc(
        {
            "doctype": "File",
            "attached_to_doctype": assistant.CHAT,
            "attached_to_name": chat,
            "file_name": filename,
            "is_private": 1,
            "content": content,
        }
    ).save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
@agent_only
def press(
    verb: str,
    data: dict | str | None = None,
    inputs: dict | str | None = None,
    card_message: str | None = None,
) -> dict:
    """A button on a card; the pressed card (`card_message`) is updated to how it looks now."""
    user = frappe.session.user
    chat = assistant.chat_for(user, CHANNEL)
    result = assistant.press(user, CHANNEL, verb, _parse(data, {}), _parse(inputs, {}))
    if card_message and result.get("card"):
        owner = frappe.db.get_value(assistant.MESSAGE, card_message, "chat")
        if owner == chat.name:
            frappe.db.set_value(
                assistant.MESSAGE,
                card_message,
                "card",
                json.dumps(result["card"], ensure_ascii=False),
                update_modified=False,
            )
    return history()
