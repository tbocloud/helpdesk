# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The website chat bubble's calls (phase 36.5, docs/messages.md): the work is in
helpdesk/channels/website.py.

The bubble runs on the website (another address than TBO Support), so each call:
- names the account by its public key, and the browser's Origin must be one of its addresses;
- is a "simple" cross-site request (a POST of text, or of a form with the file), so no preflight
  is needed, and the answer carries Access-Control-Allow-Origin for that address only;
- proves the visitor with their id and secret token in the body, never in the address (which
  servers log).
A visitor is never signed in: these are Guest calls, limited per visitor and per IP address."""

import json
from urllib.parse import urlencode

import frappe
from frappe import _
from werkzeug.wrappers import Response

from helpdesk.channels import website

MAX_BODY_BYTES = 64 * 1024
MAX_UPLOAD_BYTES = website.MAX_FILE_BYTES + 64 * 1024


def answer(data: dict, status: int = 200, origin: str | None = None) -> Response:
    response = Response(
        json.dumps(data, default=str), status=status, mimetype="application/json"
    )
    response.headers["Cache-Control"] = "no-store"
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
    return response


def body() -> dict:
    """The call's JSON, sent as text (a simple cross-site request)."""
    request = frappe.request
    if (request.content_length or 0) > MAX_BODY_BYTES:
        frappe.throw(_("The message is too big."))
    raw = request.get_data(cache=True)[: MAX_BODY_BYTES + 1]
    if len(raw) > MAX_BODY_BYTES:
        frappe.throw(_("The message is too big."))
    try:
        data = json.loads(raw.decode("utf-8") or "{}")
    except ValueError:
        frappe.throw(_("The bubble's call isn't readable."))
    return data if isinstance(data, dict) else {}


def call(handler, read=body) -> Response:
    """One call of the bubble: the account, the address it runs on, then `handler(account, data,
    ip)`; errors in words, with a status the bubble understands (403: start a new chat)."""
    origin = website.origin_of(frappe.request.headers.get("Origin") or "")
    allowed = None
    try:
        data = read()
        account = website.account_for(data.get("key"))
        if not website.allowed_origin(account, origin):
            frappe.throw(
                _("The chat doesn't run on this website."), frappe.PermissionError
            )
        allowed = origin
        if str(data.get("trap") or "").strip():
            # the hidden spam trap was filled in: answered as if kept, nothing done
            return answer({"ok": True}, origin=allowed)
        return answer(
            handler(account, data, frappe.local.request_ip or ""), origin=allowed
        )
    except website.TooMany as e:
        status, message = 429, str(e)
    except website.Forgotten as e:
        status, message = 403, str(e) or _(website.FORGOTTEN)
    except frappe.PermissionError as e:
        status, message = 403, str(e)
    except frappe.ValidationError as e:
        status, message = 400, str(e)
    frappe.clear_last_message()
    frappe.local.message_log = []
    return answer({"error": message}, status, allowed)


def visitor_of(account, data: dict):
    return website.visitor_for(account, data.get("visitor"), data.get("token"))


@frappe.whitelist(  # the website's visitors aren't users: each call is checked by its account's key and address, and the visitor by their token (website.visitor_for), and limited - nosemgrep
    allow_guest=True, methods=["POST"]
)
def start():
    """Name and email, once: the visitor's id and secret token for their browser."""
    return call(
        lambda account, data, ip: website.start(
            account, data.get("name"), data.get("email"), data.get("page"), ip
        )
    )


@frappe.whitelist(allow_guest=True, methods=["POST"])  # checked as start - nosemgrep
def send():
    """A visitor's message."""
    return call(
        lambda account, data, ip: website.send(
            account, visitor_of(account, data), data.get("text"), ip
        )
    )


@frappe.whitelist(allow_guest=True, methods=["POST"])  # checked as start - nosemgrep
def messages():
    """The chat's messages from the one after `after`, for the bubble."""
    return call(
        lambda account, data, ip: website.messages_for(
            account, visitor_of(account, data), data.get("after")
        )
    )


def form() -> dict:
    """An upload's form (a simple cross-site request too): its fields and the file."""
    request = frappe.request
    if (request.content_length or 0) > MAX_UPLOAD_BYTES:
        frappe.throw(
            _("A file is at most {0} MB.").format(
                website.MAX_FILE_BYTES // (1024 * 1024)
            )
        )
    data = {
        key: request.form.get(key)
        for key in ("key", "visitor", "token", "text", "trap")
    }
    file = request.files.get("file")
    data["file"] = file
    return data


@frappe.whitelist(allow_guest=True, methods=["POST"])  # checked as start - nosemgrep
def upload():
    """A visitor's picture or PDF, with an optional caption."""

    def handler(account, data, ip):
        file = data.get("file")
        if not file:
            frappe.throw(_("Choose a file first."))
        content = file.stream.read(website.MAX_FILE_BYTES + 1)
        return website.upload(
            account,
            visitor_of(account, data),
            file.filename,
            content,
            data.get("text"),
            ip,
        )

    return call(handler, read=form)


@frappe.whitelist(allow_guest=True, methods=["POST"])  # checked as start - nosemgrep
def resume():
    """The emailed link's code: the chat opens in this browser."""
    return call(lambda account, data, ip: website.resume(account, data.get("code"), ip))


@frappe.whitelist(  # a signed link that expires (website.file_link) - nosemgrep
    allow_guest=True, methods=["GET"]
)
def file(t: str = ""):
    """One of the chat's files, from a link the bubble got with its messages."""
    try:
        found = website.file_for(t)
    except (frappe.ValidationError, frappe.DoesNotExistError) as e:
        frappe.clear_last_message()
        return Response(str(e), status=404, mimetype="text/plain")
    response = Response(
        found.get_content(), status=200, mimetype=_mime(found.file_name)
    )
    response.headers["Content-Disposition"] = "inline; filename=" + json.dumps(
        found.file_name
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _mime(name: str) -> str:
    import mimetypes

    mime = mimetypes.guess_type(name or "")[0] or "application/octet-stream"
    # what a chat file is shown as: a picture or a PDF, never a page that could run a script
    return (
        mime
        if mime.startswith("image/") or mime == "application/pdf"
        else ("application/octet-stream")
    )


@frappe.whitelist(methods=["GET"])
def test_page(key: str):
    """The bubble on a page of TBO Support itself, for System Managers to try an account before the
    website gets the script line (phase 36.5, Testing)."""
    # not frappe.only_for: Frappe v15 skips it in tests, so the rule would go untested
    if "System Manager" not in frappe.get_roles():
        frappe.throw(
            _("Only System Managers can open the test page."), frappe.PermissionError
        )
    account = website.account_for(key)
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{frappe.utils.escape_html(account.account_name)}: chat test</title></head>
<body style="font-family: system-ui, sans-serif; margin: 40px; color: #1f2937">
<h1>{frappe.utils.escape_html(account.account_name)}</h1>
<p>A test page of TBO Support: the chat bubble, bottom right, works here as it will on the website.</p>
{website.script_line(account.channel_account)}
</body></html>"""
    return Response(page, status=200, mimetype="text/html")


def test_page_url(key: str) -> str:
    return frappe.utils.get_url(
        "/api/method/helpdesk.api.website_chat.test_page?" + urlencode({"key": key})
    )
