"""The calls the hub makes to our self-hosted Postiz's public API (docs/postiz-publishing.md).

One organisation's API key goes in the `Authorization` header as it is. Errors come back as
`PostizError` with a message safe to show people: the key never appears in it."""

import frappe
import requests
from frappe import _

from helpdesk.ai_engine import redact

SETTINGS = "HD Postiz Settings"
TIMEOUT = 60
# uploads of up to 1 GB of video take longer than a normal call
UPLOAD_TIMEOUT = 600


class PostizError(Exception):
    """Postiz refused a request or couldn't be reached.

    `transient` means trying again later may work; `timed_out` that Postiz may have acted
    before the answer was lost; `user_message` is safe to show people."""

    def __init__(
        self,
        user_message: str,
        transient: bool = False,
        timed_out: bool = False,
        status: int | None = None,
    ):
        super().__init__(user_message)
        self.user_message = user_message
        self.transient = transient
        self.timed_out = timed_out
        self.status = status


class PostizClient:
    def __init__(self, base_url: str, api_key: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    @classmethod
    def from_settings(cls) -> "PostizClient":
        settings = frappe.get_cached_doc(SETTINGS)
        key = settings.get_password("api_key", raise_exception=False)
        if not settings.enabled or not key:
            raise PostizError(
                _(
                    "Postiz publishing is switched off. A System Manager turns it on in Settings → Postiz."
                )
            )
        return cls(settings.base_url, key)

    # ------------------------------------------------------------------ calls --

    def is_connected(self) -> bool:
        return bool(self.request("GET", "is-connected").get("connected", True))

    def integrations(self, group: str | None = None) -> list[dict]:
        return self.request(
            "GET", "integrations", params={"group": group} if group else None
        )

    def connect_link(self, identifier: str, redirect_url: str) -> str:
        answer = self.request(
            "POST",
            "integrations/connect",
            json={
                "integration": identifier,
                "redirectUrl": redirect_url,
                "allowMultiple": False,
            },
        )
        return answer["url"]

    def integration_settings(self, integration_id: str) -> dict:
        answer = self.request("GET", f"integration-settings/{integration_id}")
        return answer.get("output", answer)

    def upload(self, file_name: str, content: bytes) -> dict:
        """Sends one file; answers Postiz's media: `id`, `path`, `status`."""
        return self.request(
            "POST",
            "upload",
            files={"file": (file_name, content)},
            timeout=UPLOAD_TIMEOUT,
        )

    def media_status(self, media_id: str) -> str:
        return self.request("GET", f"media/{media_id}/status").get("status", "ready")

    def create_post(self, payload: dict) -> list[dict]:
        """`[{"postId", "integration"}]`; `postId` is the id `posts()` returns."""
        return self.request("POST", "posts", json=payload)

    def posts(self, start: str, end: str) -> list[dict]:
        answer = self.request(
            "GET", "posts", params={"startDate": start, "endDate": end}
        )
        return answer.get("posts", []) if isinstance(answer, dict) else answer

    def delete_post(self, post_id: str):
        """Deletes the post's whole group; one post per group is what the hub sends."""
        try:
            self.request("DELETE", f"posts/{post_id}")
        except PostizError as e:
            if e.status != 404:  # already gone is what we wanted
                raise

    # -------------------------------------------------------------- transport --

    def request(self, method: str, path: str, timeout: int = TIMEOUT, **kwargs):
        url = f"{self.base_url}/{path}"
        try:
            response = requests.request(
                method,
                url,
                headers={"Authorization": self.api_key},
                timeout=timeout,
                **kwargs,
            )
        except requests.Timeout as e:
            raise PostizError(
                _("Postiz didn't answer in time."), transient=True, timed_out=True
            ) from e
        except requests.RequestException as e:
            raise PostizError(_("Couldn't reach Postiz."), transient=True) from e
        if response.ok:
            return response.json() if response.content else {}
        raise self.error(response)

    def error(self, response) -> PostizError:
        status = response.status_code
        try:
            message = str(response.json().get("msg") or "")
        except (ValueError, AttributeError):
            message = ""
        message = redact(message, self.api_key)
        if status == 429:
            return PostizError(
                _("Postiz's hourly limit is used up; the hub tries again later."),
                transient=True,
                status=status,
            )
        if status >= 500:
            return PostizError(
                _("Postiz had a problem ({0}).").format(status),
                transient=True,
                status=status,
            )
        if status in (401, 403):
            return PostizError(
                _(
                    "Postiz refused the hub's key. Check the key in Settings → Postiz, and that this site may reach Postiz."
                ),
                status=status,
            )
        return PostizError(
            message or _("Postiz refused the request ({0}).").format(status),
            status=status,
        )
