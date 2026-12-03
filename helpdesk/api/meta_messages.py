"""Meta's WhatsApp Cloud API webhook: customers' WhatsApp messages straight into TBO Support
(phase 36.3, docs/messages.md). The marketing app's Meta endpoints are `api/meta.py`; the reading
of the deliveries is `helpdesk/channels/whatsapp.py`."""

import frappe
from werkzeug.wrappers import Response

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
    request = frappe.request
    if request.method == "GET":
        challenge = channel.subscription_answer(request.args)
        if challenge is None:
            return Response("", status=403, mimetype="text/plain")
        return Response(challenge, status=200, mimetype="text/plain")
    if (request.content_length or 0) > channel.MAX_BODY_BYTES:
        return Response("", status=413, mimetype="text/plain")
    raw = request.get_data()
    if len(raw) > channel.MAX_BODY_BYTES:
        return Response("", status=413, mimetype="text/plain")
    return receive(channel.WhatsAppAdapter(), raw, request.headers)
