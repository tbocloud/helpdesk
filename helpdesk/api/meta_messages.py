"""Meta's webhooks: customers' WhatsApp (phase 36.3), Messenger and Instagram (36.4) messages
straight into TBO Support (docs/messages.md). The marketing app's Meta endpoints are `api/meta.py`;
the reading of the deliveries is `helpdesk/channels/whatsapp.py` and
`helpdesk/channels/messenger_platform.py`."""

import json

import frappe
from werkzeug.wrappers import Response

from helpdesk import channels
from helpdesk.channels import messenger_platform
from helpdesk.channels import whatsapp as channel
from helpdesk.chatwoot_bridge import receive


@frappe.whitelist(  # Meta can't log in: a GET must name an enabled account's verify token, and a POST carry the signature of an enabled account's app secret, before anything is read - nosemgrep
    allow_guest=True, methods=["GET", "POST"]
)
def whatsapp():
    """GET: Meta's check of the address (hub.challenge answered as plain text, else 403).
    POST: a delivery, signed with the app secret (X-Hub-Signature-256) over the exact bytes Meta
    sent, so it is read from the raw body. Each message and tick is logged and queued, and Meta
    gets its 200 at once; Meta retries for up to 7 days while it doesn't."""
    return _webhook(channel.subscription_answer, channel.WhatsAppAdapter)


@frappe.whitelist(  # Meta can't log in: checked as whatsapp, against the Messenger accounts - nosemgrep
    allow_guest=True, methods=["GET", "POST"]
)
def messenger():
    """Meta's Messenger webhook (the app's `page` subscription), as `whatsapp`."""
    return _webhook(
        lambda query: messenger_platform.subscription_answer(channels.MESSENGER, query),
        messenger_platform.MessengerAdapter,
    )


@frappe.whitelist(  # Meta can't log in: checked as whatsapp, against the Instagram accounts - nosemgrep
    allow_guest=True, methods=["GET", "POST"]
)
def instagram():
    """Meta's Instagram webhook (the app's `instagram` subscription), as `whatsapp`."""
    return _webhook(
        lambda query: messenger_platform.subscription_answer(channels.INSTAGRAM, query),
        messenger_platform.InstagramAdapter,
    )


@frappe.whitelist(  # Instagram fetches the file we send: a signed link that expires (messenger_platform.file_link) - nosemgrep
    allow_guest=True, methods=["GET"]
)
def file(t: str = ""):
    """A file we send on Instagram, for Instagram to fetch: for 15 minutes from the message."""
    try:
        found = messenger_platform.file_for(t)
    except (frappe.ValidationError, frappe.DoesNotExistError) as e:
        frappe.clear_last_message()
        return Response(str(e), status=404, mimetype="text/plain")
    response = Response(
        found.get_content(),
        status=200,
        mimetype=messenger_platform.clean_mime(None, found.file_name),
    )
    response.headers["Content-Disposition"] = "inline; filename=" + json.dumps(
        found.file_name
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _webhook(answer, adapter):
    request = frappe.request
    if request.method == "GET":
        challenge = answer(request.args)
        if challenge is None:
            return Response("", status=403, mimetype="text/plain")
        return Response(challenge, status=200, mimetype="text/plain")
    if (request.content_length or 0) > channel.MAX_BODY_BYTES:
        return Response("", status=413, mimetype="text/plain")
    raw = request.get_data()
    if len(raw) > channel.MAX_BODY_BYTES:
        return Response("", status=413, mimetype="text/plain")
    return receive(adapter(), raw, request.headers)
