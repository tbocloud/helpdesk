"""A small client for Meta's Graph API (docs/meta-publishing.md; WhatsApp: docs/messages.md, 36.3).

The version is one setting (HD Meta Settings > Graph API Version) with one default here.
Error messages never carry the request, so a token can't end up in a log or a toast."""

import hashlib
import hmac
import time

import frappe
import requests
from frappe import _

# Meta retires each version about two years after its release (v25.0: July 2028)
DEFAULT_GRAPH_VERSION = "v25.0"
GRAPH_HOST = "https://graph.facebook.com"
DIALOG_HOST = "https://www.facebook.com"
TIMEOUT = 60

# Graph error codes worth another try: temporary failure, rate limits, unknown error
TRANSIENT_CODES = {1, 2, 4, 17, 32, 341, 368, 613}
# of those, the refusals for going over a limit: Meta did nothing, so even the call that
# makes something public can be tried again (codes 1 and 2 and a 5xx may come after it posted)
LIMIT_CODES = {4, 17, 32, 341, 368, 613}
# WhatsApp's own codes worth another try (phase 36.3): too many messages from the number
# (130429) or to one customer (131056), and Meta's temporary failures. Only WhatsApp's endpoints
# answer them.
WHATSAPP_TRANSIENT_CODES = {130429, 131056, 131000, 131016, 133004}
# the token is no longer valid (expired, revoked, password changed)
TOKEN_CODES = {190}
# the waits (seconds) between tries while Meta says trying again may work (`retrying`)
RETRY_WAITS = (2, 5)


class MetaError(Exception):
    """Meta refused a request or couldn't be reached.

    `transient` means trying again later may work; `token_expired` that the connection
    must be made again; `user_message` is safe to show people."""

    def __init__(
        self,
        user_message: str,
        transient: bool = False,
        token_expired: bool = False,
        code: int | None = None,
        subcode: int | None = None,
    ):
        super().__init__(user_message)
        self.user_message = user_message
        self.transient = transient
        self.token_expired = token_expired
        self.code = code
        # Meta's error_subcode, which tells Messenger's refusals apart (phase 36.4)
        self.subcode = subcode


def graph_version() -> str:
    return (
        frappe.db.get_single_value("HD Meta Settings", "graph_api_version")
        or DEFAULT_GRAPH_VERSION
    )


class GraphClient:
    def __init__(self, token: str | None = None, app_secret: str | None = None):
        self.token = token
        self.app_secret = app_secret
        self.base = f"{GRAPH_HOST}/{graph_version()}"

    def get(self, path: str, **params) -> dict:
        return self.request("GET", path, params)

    def post(self, path: str, safe_to_retry: bool = True, **params) -> dict:
        """`safe_to_retry` is False for the call that makes something public: if it
        times out, Meta may still have posted, so it is reported, not repeated."""
        return self.request("POST", path, params, safe_to_retry)

    def request(
        self, method: str, path: str, params: dict, safe_to_retry: bool = True
    ) -> dict:
        params = {k: v for k, v in params.items() if v is not None}
        if self.token:
            params["access_token"] = self.token
            if self.app_secret:
                params["appsecret_proof"] = hmac.new(
                    self.app_secret.encode(), self.token.encode(), hashlib.sha256
                ).hexdigest()
        url = f"{self.base}/{path.lstrip('/')}"
        try:
            if method == "GET":
                response = requests.get(url, params=params, timeout=TIMEOUT)
            else:
                response = requests.post(url, data=params, timeout=TIMEOUT)
        except requests.RequestException as e:
            if safe_to_retry:
                raise MetaError(
                    _("Couldn't reach Meta ({0}).").format(type(e).__name__),
                    transient=True,
                ) from None
            raise MetaError(
                _(
                    "Meta didn't answer, so the post may or may not have gone out. Check the page before trying again."
                )
            ) from None
        return self.answer(response, safe_to_retry)

    def call(
        self,
        method: str,
        path: str,
        params: dict | None = None,
        json: dict | None = None,
        data: dict | None = None,
        files: dict | None = None,
        safe_to_retry: bool = True,
    ) -> dict:
        """A request with the token in the Authorization header, never in the address, and a
        JSON or multipart body: WhatsApp's Cloud API (phase 36.3). `safe_to_retry` is False for a
        message: when Meta doesn't answer, it may still have sent it, so it is not sent again."""
        params = {k: v for k, v in (params or {}).items() if v is not None}
        headers = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
            if self.app_secret:
                params["appsecret_proof"] = hmac.new(
                    self.app_secret.encode(), self.token.encode(), hashlib.sha256
                ).hexdigest()
        try:
            response = requests.request(
                method,
                f"{self.base}/{path.lstrip('/')}",
                params=params or None,
                json=json,
                data=data,
                files=files,
                headers=headers,
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            if safe_to_retry:
                raise MetaError(
                    _("Couldn't reach Meta ({0}).").format(type(e).__name__),
                    transient=True,
                ) from None
            raise MetaError(
                _(
                    "Meta didn't answer, so it may or may not have gone out. Check before sending it again."
                )
            ) from None
        return self.answer(response)

    def answer(self, response, safe_to_retry: bool = True) -> dict:
        """The body of Meta's answer, or its refusal raised. `safe_to_retry` False (a post that
        makes something public): a passing failure is reported as maybe-posted, not to retry."""
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.ok and "error" not in body:
            return body
        error = self.error_from(response.status_code, body.get("error") or {})
        if error.transient and not safe_to_retry and error.code not in LIMIT_CODES:
            raise MetaError(
                _(
                    "{0}. The post may or may not have gone out. Check the page before trying again."
                ).format(error.user_message.rstrip(".")),
                code=error.code,
            )
        raise error

    @staticmethod
    def error_from(status: int, error: dict) -> MetaError:
        code = error.get("code")
        subcode = error.get("error_subcode")
        message = error.get("error_user_msg") or error.get("message") or ""
        if code in TOKEN_CODES:
            return MetaError(
                _("The connection to Meta has expired. Connect Meta again."),
                token_expired=True,
                code=code,
                subcode=subcode,
            )
        transient = (
            code in TRANSIENT_CODES or code in WHATSAPP_TRANSIENT_CODES or status >= 500
        )
        return MetaError(
            _("Meta said: {0}").format(
                message or _("error {0}").format(code or status)
            ),
            transient=transient,
            code=code,
            subcode=subcode,
        )


def retrying(call, waits: tuple = RETRY_WAITS):
    """`call()`, tried again after each wait while Meta says trying again may work (busy, too many
    messages, its own failures); any other refusal, or the last one, is raised."""
    for wait in (*waits, None):
        try:
            return call()
        except MetaError as error:
            if not error.transient or wait is None:
                raise
            time.sleep(wait)
