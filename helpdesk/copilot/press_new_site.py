# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""A new site on TBO's Press, asked through Copilot (Phase 45; the owner, 14 Dec 2026: "make that
option too by taking approval, ask needed information like site names").

Copilot asks for the site's name, its bench group, the apps, the plan and a reason, and checks
each with Press before anyone is asked to approve: the name by Press's own rules and that it is
free, the group among those Copilot's Press role shows, the apps among that group's, the plan
among those Press offers for it. Press is sent those five fields only (`FIELDS`): never a
server, restore files, app subscriptions or country apps. Copilot never reads the site's
Administrator password; the person opens the site from the Press dashboard.

The request itself is press_tools' `new_site` action (an approval, decided by a Senior). After
Approve the hub checks once more, asks Press, and follows the New Site job (`follow`), then tells
everyone who asked. Teams and the desk panel ask with a two-card form (`form_card`), the desktop
app with its own questions (helpdesk.api.copilot_press.new_site_options and check_site_name).
"""

import re
import time

import frappe
from frappe import _

from helpdesk.copilot import press
from helpdesk.copilot.press import PressError

ACTION = "new_site"
# Press's validate_subdomain (press/utils): lowercase letters, digits and hyphens, not starting or
# ending with a hyphen, 5 to 32 characters
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*[a-z0-9]$")
NAME_MIN, NAME_MAX = 5, 32
# all Copilot ever sends Press for a new site (press.api.site.new's `site`)
FIELDS = ("name", "domain", "group", "apps", "plan")
# what a request may carry besides the site's name
ASKED = ("site_name", "group", "apps", "plan", "reason")
REASON_CHARS = 300
# the New Site job, followed in the background: one look a run, FOLLOW_EVERY seconds apart, each
# run queueing the next, so no worker is held for the hour and other jobs go between looks
FOLLOW_MINUTES = 60
FOLLOW_SECONDS = FOLLOW_MINUTES * 60
FOLLOW_EVERY = 20
FOLLOW_TIMEOUT = FOLLOW_EVERY + press.TIMEOUT + 60
# Press shows no New Site job for the site this long: it was most likely never made
NO_JOB_MINUTES = 10
DONE = ("Success", "Failure", "Delivery Failure", "Cancelled")
# press.api.site.exists takes 10 calls a minute from one address (Press's rate_limit)
BUSY = 429
# the form's buttons (Teams and the desk panel), and its fields' ids: their own names, since Teams
# hands a card's inputs over inside the button's data (another button's "apps" stays its own)
VERBS = ("new_site_start", "new_site_next", "new_site_ask")
INPUT_IDS = {
    "site_name": "new_site_name",
    "group": "new_site_group",
    "apps": "new_site_apps",
    "plan": "new_site_plan",
    "reason": "new_site_reason",
}


# --- what Press offers ------------------------------------------------------------------------


def root_domain() -> str:
    """The domain new sites get on TBO's Press (Press Settings → Domain), lower case."""
    found = press.call("press.api.site.get_domain")
    # Press answers frappe.db.get_value with a list of fields: a one-item list
    if isinstance(found, (list, tuple)):
        found = found[0] if found else ""
    if isinstance(found, dict):
        found = found.get("domain")
    domain = str(found or "").strip().lower().strip(".")
    if not domain:
        frappe.throw(_("Press has no domain for new sites (Press Settings, Domain)."))
    return domain


def group_apps(group: str) -> list[dict]:
    """The apps a new site on `group` may have, as Press offers them (frappe first): its newest
    active bench's apps (press.api.site.get_new_site_options)."""
    options = press.call("press.api.site.get_new_site_options", group=group) or {}
    apps, seen = [], set()
    for version in options.get("versions") or []:
        found = (version or {}).get("group") or {}
        if str(found.get("name") or "").lower() != group.lower():
            continue
        for row in found.get("apps") or []:
            app = str((row or {}).get("app") or "").strip()
            if app and app not in seen:
                seen.add(app)
                apps.append({"app": app, "title": str(row.get("app_title") or app)})
    if not apps:
        frappe.throw(
            _(
                "Press offers no apps on the bench group {0}: it needs an active bench before a site can go on it."
            ).format(group)
        )
    apps.sort(
        key=lambda a: a["app"] != "frappe"
    )  # stable: the group's own order after frappe
    return apps


def price(plan: dict) -> str:
    """A plan's price a month, in the currencies Press gives ("USD 10 / INR 800 a month")."""
    parts = [
        f"{currency} {amount:g}"
        for currency, amount in (
            ("USD", _number(plan.get("price_usd"))),
            ("INR", _number(plan.get("price_inr"))),
        )
        if amount
    ]
    return _("{0} a month").format(" / ".join(parts)) if parts else _("free")


def _number(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def group_bench_plans() -> set[str]:
    """The plans with which Press puts a new site on the bench group it is asked for: those
    get_site_plans lists without `private_bench_support` (with it, press.api.site.new puts the
    site on a private bench of its own, whatever group it is asked for). Only these are offered,
    since the approver approves a site on the group they read. It fails closed: a plan Press
    doesn't list here is never offered, an empty answer offers none, and a PressError stops the
    form."""
    return {
        str(row.get("name"))
        for row in press.call("press.api.site.get_site_plans") or []
        if isinstance(row, dict)
        and row.get("name")
        and not row.get("private_bench_support")
    }


def group_plans(group: str) -> list[dict]:
    """The plans Press offers a new site on `group`, cheapest first, each with its price; never
    one that would put the site on a private bench of its own."""
    plans = []
    on_group = group_bench_plans()
    for row in press.call("press.api.site.get_plans", rg=group) or []:
        name = str((row or {}).get("name") or "").strip()
        if not name or name not in on_group:
            continue
        plan = {
            "name": name,
            "title": str(row.get("plan_title") or name),
            "price_usd": _number(row.get("price_usd")),
            "price_inr": _number(row.get("price_inr")),
        }
        plans.append({**plan, "price": price(plan)})
    if not plans:
        frappe.throw(_("Press offers no plan for a site on {0}.").format(group))
    plans.sort(key=lambda p: (p["price_usd"], p["price_inr"], p["name"]))
    return plans


def options(group: str = "") -> dict:
    """What a new site may be: with no group, Press's domain and the bench groups Copilot's
    Press role shows; for one group, also its apps and plans."""
    from helpdesk.copilot import press_tools

    domain = root_domain()
    if not (group or "").strip():
        return {"domain": domain, "groups": press_tools.release_groups()}
    found = _group(group)
    return {
        "domain": domain,
        "group": found,
        "apps": group_apps(found),
        "plans": group_plans(found),
    }


def _group(name: str) -> str:
    from helpdesk.copilot import press_tools

    found = press_tools.find_group(name)
    if found:
        return found
    groups = press_tools.release_groups()
    frappe.throw(
        "\n".join(
            [
                _("{0} is not a bench group Copilot can see in Press.").format(
                    (name or "").strip() or _("(none)")
                )
                if (name or "").strip()
                else _("Which bench group should the site go on?"),
                *(
                    [_("The bench groups: {0}.").format(", ".join(groups))]
                    if groups
                    else []
                ),
            ]
        )
    )


# --- the name --------------------------------------------------------------------------------


def split_name(text: str, domain: str) -> str:
    """What a person typed, as the part before Press's domain: "acmeco", from "acmeco",
    "acmeco.tbo365.cloud" or "https://acmeco.tbo365.cloud/app"."""
    from helpdesk.copilot.press_tools import site_address

    address = site_address(text)
    suffix = "." + domain
    return address[: -len(suffix)] if address.endswith(suffix) else address


def name_problem(name: str, domain: str) -> str | None:
    """Why `name` can't be a site's name on Press (its own rules), or None."""
    if not name:
        return _("Which name? The part before .{0}, for example acme.").format(domain)
    if "." in name:
        return _(
            "Only the part before .{0}: a new site gets Press's domain, and a custom domain is added later in Press."
        ).format(domain)
    if not NAME_RE.match(name):
        return _(
            "{0}: use lowercase letters, digits and hyphens, not starting or ending with a hyphen."
        ).format(name)
    if len(name) < NAME_MIN:
        return _("{0} is too short: a name has {1} to {2} characters.").format(
            name, NAME_MIN, NAME_MAX
        )
    if len(name) > NAME_MAX:
        return _("{0} is too long: a name has {1} to {2} characters.").format(
            name, NAME_MIN, NAME_MAX
        )
    return None


def check_name(text: str, domain: str | None = None) -> dict:
    """Whether the site `text` names can be made on Press: by Press's rules, and not taken."""
    domain = domain or root_domain()
    name = split_name(text, domain)
    problem = name_problem(name, domain)
    site = f"{name}.{domain}" if name else ""
    if not problem:
        taken = _taken(name, domain)
        if taken is None:
            problem = _(
                "Press is busy checking names (it takes 10 a minute): try again in a minute."
            )
        elif taken:
            problem = _("{0} is taken on Press: choose another name.").format(site)
    return {
        "name": name,
        "domain": domain,
        "site": site,
        "free": not problem,
        "problem": problem or "",
    }


def _taken(name: str, domain: str) -> bool | None:
    """Whether Press has a site by this name; None when Press is too busy to say (429)."""
    try:
        return bool(press.call("press.api.site.exists", subdomain=name, domain=domain))
    except PressError as e:
        if e.status == BUSY:
            return None
        raise


# --- the request -----------------------------------------------------------------------------


def build(target: str, extra: dict | None) -> tuple[str, dict, list[str]]:
    """The checked request: the site's full name, Press's `site` (FIELDS only), and the lines
    the approver reads. Throws, saying what to change, when anything is not right."""
    from helpdesk.copilot import press_tools

    extra = dict(extra or {})
    unknown = sorted(set(extra) - set(ASKED))
    if unknown:
        frappe.throw(
            _(
                "A new site takes only its name, bench group, apps, plan and a reason; not {0}."
            ).format(", ".join(unknown))
        )
    reason = " ".join(str(extra.get("reason") or "").split())[:REASON_CHARS]
    checked = check_name(extra.get("site_name") or target)
    if not checked["free"]:
        frappe.throw(checked["problem"])
    group = _group(str(extra.get("group") or ""))
    apps = group_apps(group)
    offered = [a["app"] for a in apps]
    wanted = set(press_tools.names_of(extra.get("apps"))) | {"frappe"}
    missing = sorted(wanted - set(offered))
    if missing:
        frappe.throw(
            _("{0}: not an app of the bench group {1}. Its apps: {2}.").format(
                ", ".join(missing), group, ", ".join(offered)
            )
        )
    plan = _plan(group, str(extra.get("plan") or ""))
    if not reason:
        frappe.throw(_("Why, or for whom? A short reason, for the approver."))
    site = {
        "name": checked["name"],
        "domain": checked["domain"],
        "group": group,
        "apps": [
            app for app in offered if app in wanted
        ],  # frappe first, the group's order
        "plan": plan["name"],
    }
    lines = [
        _("Bench group: {0}").format(group),
        _("Apps: {0}").format(", ".join(site["apps"])),
        _("Plan: {0} ({1})").format(plan["title"], plan["price"]),
        _("Reason: {0}").format(reason),
    ]
    return checked["site"], site, lines


def _plan(group: str, wanted: str) -> dict:
    plans = group_plans(group)
    key = wanted.strip().lower()
    found = next(
        (p for p in plans if key and key in (p["name"].lower(), p["title"].lower())),
        None,
    )
    if found:
        return found
    frappe.throw(
        "\n".join(
            [
                _("{0} is not a plan Press offers on {1}.").format(wanted, group)
                if key
                else _("Which plan?"),
                _("The plans: {0}.").format(
                    "; ".join(f"{p['title']} ({p['price']})" for p in plans)
                ),
            ]
        )
    )


def press_site(target: str, site) -> dict:
    """Press's `site` as Copilot builds it: the five fields and no other, for `target`. What the
    approver read is what runs (press_tools.as_copilot_asks)."""
    if not isinstance(site, dict) or set(site) != set(FIELDS):
        frappe.throw(
            _("Copilot sends Press only {0} for a new site.").format(", ".join(FIELDS))
        )
    if f"{site['name']}.{site['domain']}" != target:
        frappe.throw(_("The new site's name and its request differ."))
    apps = site["apps"]
    if not isinstance(apps, list) or apps[:1] != ["frappe"]:
        frappe.throw(_("A new site's apps start with frappe."))
    return {key: site[key] for key in FIELDS}


def recheck(site: dict):
    """Right before Press is asked, after Approve: the name still free, and the group, apps and
    plan still offered. Throws what changed; nothing is made then. When Press is too busy to say
    whether the name is free (429), Press checks it itself as it creates the site."""
    if _taken(site["name"], site["domain"]):
        frappe.throw(
            _("{0} is taken on Press: choose another name.").format(
                f"{site['name']}.{site['domain']}"
            )
        )
    group = _group(site["group"])
    offered = {a["app"] for a in group_apps(group)}
    gone = [app for app in site["apps"] if app not in offered]
    if gone:
        frappe.throw(
            _("{0} is no longer an app of the bench group {1}.").format(
                ", ".join(gone), group
            )
        )
    if site["plan"] not in {p["name"] for p in group_plans(group)}:
        frappe.throw(
            _("Press no longer offers the plan {0} on {1}.").format(site["plan"], group)
        )


def open_requests(target: str) -> list:
    """The live requests for the same site (waiting for a decision, or approved and not run):
    one site name, one request."""
    from helpdesk.copilot import actions, press_tools

    found = []
    for row in frappe.get_all(
        actions.ACTION,
        filters={
            "kind": press_tools.KIND,
            "status": ["in", (actions.PENDING, actions.APPROVED)],
            "expires_at": [">", frappe.utils.now_datetime()],
        },
        fields=["name", "payload"],
        order_by="creation asc",
    ):
        payload = frappe.parse_json(row.payload or "{}") or {}
        if payload.get("action") == ACTION and payload.get("target") == target:
            found.append(frappe.get_doc(actions.ACTION, row.name))
    return found


def same_request(existing, site: dict) -> bool:
    """Whether an open request asks Press for exactly this site (group, apps and plan too)."""
    payload = frappe.parse_json(existing.payload or "{}") or {}
    return ((payload.get("args") or {}).get("site") or {}) == site


def other_request(existing) -> str:
    """Why a second, different ask for the same name is refused: what the open one asks for,
    and how it can change. One site name, one request: the approver reads one."""
    from frappe.utils import get_fullname

    payload = frappe.parse_json(existing.payload or "{}") or {}
    site = (payload.get("args") or {}).get("site") or {}
    return _(
        "{0} is already asked for by {1} ({2}): bench group {3}, apps {4}, plan {5}. One site name has one request: wait for its decision, or ask {6} to reject it, then ask again."
    ).format(
        payload.get("target") or "",
        get_fullname(existing.requested_by) or existing.requested_by,
        existing.name,
        site.get("group") or "",
        ", ".join(site.get("apps") or []),
        site.get("plan") or "",
        # get_fullname(None) would name the person asking now
        (get_fullname(existing.assigned_to) if existing.assigned_to else "")
        or _("the approver"),
    )


# --- after Approve ---------------------------------------------------------------------------


def started(approval, result, site: str, unsure: bool = False):
    """Press took the new site: the record says so (committed before anyone is told: Press has
    the site now), everyone who asked hears it, and its New Site job is followed in the
    background until it ends. `unsure`: Press didn't answer in time after the request left, so
    it may be creating the site; its job is looked for."""
    from helpdesk.copilot import press_tools

    job = str((result or {}).get("job") or "") if isinstance(result, dict) else ""
    if unsure:
        text = _(
            "Press did not answer in time, so it may be creating {0}. I will look for its job and tell you."
        ).format(site)
    elif job:
        text = _(
            "Press is creating {0} (job {1}). I will tell you when it is ready."
        ).format(site, job)
    else:
        text = _("Press is creating {0}. I will tell you when it is ready.").format(
            site
        )
    try:
        # a record makes mark_executed commit before the first message goes out
        press_tools._report(
            approval, True, text, record={"executed_at": frappe.utils.now_datetime()}
        )
    except frappe.ValidationError:
        # the request expired while Press was asked: Press took the site all the same, so the
        # record says it ran, and everyone who heard "expired" hears this
        from helpdesk.copilot import actions

        frappe.clear_last_message()
        approval.db_set(
            {
                "status": actions.EXECUTED,
                "executed_at": frappe.utils.now_datetime(),
                "execution_log": text[: actions.LOG_CHARS],
            },
            update_modified=False,
        )
        frappe.db.commit()  # kept before anyone is told; a background job - nosemgrep
        actions.refresh_cards(approval.name)
        tell(approval, True, text)
    now = time.time()
    frappe.enqueue(
        "helpdesk.copilot.press_new_site.follow",
        queue="long",
        timeout=FOLLOW_TIMEOUT,
        approval=approval.name,
        site=site,
        job=job,
        until=now + FOLLOW_SECONDS,
        # a job Press named exists: reads that fail for a while never make it "no job"
        seen=int(bool(job)),
        enqueue_after_commit=True,
    )


def follow(
    approval: str,
    site: str,
    job: str = "",
    until: float = 0,
    seen: int = 0,
    quiet: float = 0,
):
    """Background: one look at the New Site job, FOLLOW_EVERY seconds after the last. Not ended
    yet, the next look is queued, so other jobs on the queue go between looks; a worker stopped
    the usual way finishes its look first (RQ's warm shutdown), while one killed mid-look ends
    the chain (the person can still ask "status of job …"). Ended, past FOLLOW_MINUTES, or no job
    for the site after NO_JOB_MINUTES of looks that read Press (only when Press named none),
    everyone who asked hears how it went. `seen`: the job is known (Press named it, or a look
    found it). `quiet`: seconds of looks that read Press and found no job; a look that could not
    read Press adds nothing, so an outage never uses up the NO_JOB_MINUTES."""
    until = until or time.time() + FOLLOW_SECONDS
    time.sleep(FOLLOW_EVERY)
    filters = (
        {"site": site, "name": job} if job else {"site": site, "job_type": "New Site"}
    )
    try:
        rows = press.get_list(
            "Agent Job", filters, ["name", "status", "duration"], limit=1
        )
        read = 1
    except PressError:
        # Press unreadable is not "no job": often it is why the request timed out, and the site
        # may be there all the same
        rows, read = [], 0
    row = rows[0] if rows else {}
    status = row.get("status") or ""
    job = row.get("name") or job
    seen = seen or int(bool(row))
    if read and not row:
        quiet += FOLLOW_EVERY
    # not ended: looked at again while there is time, and while a job is shown, may still show,
    # or Press could not be read
    if (
        status not in DONE
        and time.time() < until
        and (seen or not read or quiet < NO_JOB_MINUTES * 60)
    ):
        frappe.enqueue(
            "helpdesk.copilot.press_new_site.follow",
            queue="long",
            timeout=FOLLOW_TIMEOUT,
            approval=approval,
            site=site,
            job=job,
            until=until,
            seen=seen,
            quiet=quiet,
        )
        return
    finish(approval, site, job, status, seen, quiet >= NO_JOB_MINUTES * 60)


def finish(
    approval: str, site: str, job: str, status: str, seen: int, no_job: bool = True
):
    """The New Site job's end on the record (committed first), then to everyone who asked, and
    on every copy of the card. `no_job`: looks that read Press found no job for NO_JOB_MINUTES;
    without that, a job never seen is not called failed, since the site may be there."""
    from helpdesk.copilot import actions

    failed = False
    if status == "Success":
        ok, text = True, ready_text(site)
    elif status in DONE:
        failed = True
        ok, text = False, _(
            "Press could not create {0}: job {1} ended {2}. Its log is in the Press dashboard."
        ).format(site, job, status.lower())
    elif not seen and not no_job:
        ok, text = False, _(
            "Press could not be read for long enough to find its job, so I can't tell whether {0} was created. Check the Press dashboard before asking again."
        ).format(site)
    elif not seen:
        failed = True
        ok, text = False, _(
            "Press shows no New Site job for {0} after {1} minutes: it may not have been created. Check the Press dashboard before asking again."
        ).format(site, NO_JOB_MINUTES)
    else:
        ok, text = True, _(
            '{0} is still being created after {1} minutes (job {2}). Ask "status of job {2}" later.'
        ).format(site, FOLLOW_MINUTES, job)
    record = frappe.get_doc(actions.ACTION, approval)
    record.db_set(
        {
            "execution_log": "\n".join(
                line for line in (record.execution_log, text) if line
            )[: actions.LOG_CHARS],
            **({"status": actions.FAILED} if failed else {}),
        },
        update_modified=False,
    )
    frappe.db.commit()  # the outcome is kept before anyone is told; a background job - nosemgrep
    # the cards show the log: "ready" as much as "failed"
    actions.refresh_cards(approval)
    tell(record, ok, text)


def ready_text(site: str) -> str:
    url = (
        frappe.db.get_single_value("HDS Copilot Settings", "press_url") or ""
    ).rstrip("/")
    where = (
        _(
            "open it from the Press dashboard ({0}/dashboard/sites/{1}), Login as Administrator"
        ).format(url, site)
        if url
        else _("open it from the Press dashboard, Login as Administrator")
    )
    return _("{0} is ready: https://{0}. To sign in, {1}.").format(site, where)


def tell(approval, ok: bool, text: str):
    """The end of the New Site job, to everyone who asked and on the ticket."""
    from helpdesk.copilot import actions, assistant, press_tools

    for person in actions.askers(approval):
        try:
            assistant.send(
                person,
                assistant.text_card(
                    _("{0}: {1}").format(approval.title, text),
                    "good" if ok else "warning",
                ),
                action_approval=approval.name,
                ticket=approval.ticket,
            )
        except Exception:
            frappe.log_error(
                title=f"Copilot could not report the new site of {approval.name}"
            )
    press_tools._note_on_ticket(approval, text)


# --- the form (Teams and the desk panel) ------------------------------------------------------


def form_card(user: str, values: dict | None = None, problem: str = "") -> dict:
    """Card 1: the bench group and the name, filled with what the message named."""
    from helpdesk.copilot import assistant, press_tools

    values = values or {}
    with assistant.as_user(user):
        domain = root_domain()
        groups = press_tools.release_groups()
    if not groups:
        return assistant.text_card(
            _("Copilot's Press role shows no bench group, so it can't create a site."),
            "warning",
        )
    group = values.get("group") or ""
    chosen = next((g for g in groups if g.lower() == group.lower()), "")
    return assistant.card(
        _("A new site on Press"),
        [
            *([problem] if problem else []),
            _(
                "First the bench group and the name (the part before .{0}); then its apps and plan. A Senior approves it before Press creates it."
            ).format(domain),
        ],
        # the plan and apps a message named go on to card 2
        actions=[
            assistant.button(
                _("Next"),
                "new_site_next",
                "positive",
                **{k: values[k] for k in ("plan", "apps") if values.get(k)},
            )
        ],
        inputs=[
            {
                "id": INPUT_IDS["group"],
                "label": _("Bench group"),
                "type": "choice",
                "choices": [[g, g] for g in groups],
                "value": chosen,
            },
            {
                "id": INPUT_IDS["site_name"],
                "label": _("Name (5 to 32 lowercase letters, digits, hyphens)"),
                "value": split_name(values.get("site_name") or "", domain),
            },
        ],
        tone="warning" if problem else "default",
    )


def details_card(
    user: str, values: dict, problem: str = "", checked: dict | None = None
) -> dict:
    """Card 2: the chosen group's apps and plans, and the reason, for the site checked on card 1."""
    from helpdesk.copilot import assistant
    from helpdesk.copilot.press_tools import names_of

    with assistant.as_user(user):
        found = options(values["group"])
    apps = [a for a in found["apps"] if a["app"] != "frappe"]
    site = (checked or {}).get("site") or f"{values['site_name']}.{found['domain']}"
    # what was named already (in the message, or typed before a problem), when Press offers it;
    # "all apps" ticks every app the group offers
    named = set(names_of(values.get("apps")))
    every = {n.lower() for n in named} == {"all"}
    ticked = ",".join(a["app"] for a in apps if every or a["app"] in named)
    wanted = (values.get("plan") or "").strip().lower()
    plan = next(
        (
            p["name"]
            for p in found["plans"]
            if wanted in (p["name"].lower(), p["title"].lower())
        ),
        "",
    )
    return assistant.card(
        _("A new site: {0}").format(site),
        [
            *([problem] if problem else []),
            _(
                "frappe is always installed. Tick the other apps, pick the plan and say why."
            ),
        ],
        facts=[(_("Bench group"), found["group"])],
        actions=[
            assistant.button(
                _("Ask for approval"),
                "new_site_ask",
                "positive",
                site_name=values["site_name"],
                group=found["group"],
            ),
            assistant.button(
                _("Change the name or group"),
                "new_site_start",
                site_name=values["site_name"],
                group=found["group"],
            ),
        ],
        inputs=[
            *(
                [
                    {
                        "id": INPUT_IDS["apps"],
                        "label": _("Apps"),
                        "type": "multi",
                        "choices": [[a["title"], a["app"]] for a in apps],
                        "value": ticked,
                    }
                ]
                if apps
                else []
            ),
            {
                "id": INPUT_IDS["plan"],
                "label": _("Plan"),
                "type": "choice",
                "choices": [
                    [f"{p['title']} ({p['price']})", p["name"]] for p in found["plans"]
                ],
                "value": plan,
            },
            {
                "id": INPUT_IDS["reason"],
                "label": _("Why, or for whom (the approver reads it)"),
                "value": values.get("reason") or "",
            },
        ],
        tone="warning" if problem else "default",
    )


def press_form(user: str, channel: str, verb: str, data: dict, inputs: dict) -> dict:
    """A button of the form: Next (card 1 checked, card 2 shown), Ask for approval (the request
    made), or back to card 1. A problem comes back on the same card, with what was typed."""
    from helpdesk.copilot import assistant, press_tools

    values = {
        key: str(
            (inputs or {}).get(INPUT_IDS[key]) or (data or {}).get(key) or ""
        ).strip()
        for key in ASKED
    }
    try:
        if verb == "new_site_start":
            return {"replies": [form_card(user, values)]}
        if verb == "new_site_next":
            if not values["group"]:
                return {
                    "replies": [
                        form_card(
                            user, values, _("Which bench group should the site go on?")
                        )
                    ]
                }
            with assistant.as_user(user):
                checked = check_name(values["site_name"])
                if not checked["free"]:
                    return {"replies": [form_card(user, values, checked["problem"])]}
                values["group"] = _group(values["group"])
            values["site_name"] = checked["name"]
            return {"replies": [details_card(user, values, checked=checked)]}
        # new_site_ask
        with assistant.as_user(user):
            asked = press_tools.run(
                ACTION,
                values["site_name"],
                user,
                channel,
                extra={key: values[key] for key in ASKED if values[key]},
            )
    except (PressError, frappe.ValidationError, frappe.PermissionError) as e:
        frappe.clear_last_message()
        problem = str(e)
        # the same card again, with the problem; when Press can't even draw it, the problem alone
        drawers = [form_card]
        if verb == "new_site_ask" and values["group"]:
            drawers.insert(0, details_card)
        for draw in drawers:
            try:
                return {"replies": [draw(user, values, problem)]}
            except (PressError, frappe.ValidationError, frappe.PermissionError):
                frappe.clear_last_message()
        return {"replies": [assistant.text_card(problem, "warning")]}
    return {"replies": [assistant.asked_card(user, asked)]}
