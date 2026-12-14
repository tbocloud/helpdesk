# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Press through Copilot (Phase 18): what the team may ask of TBO's own Press, from Teams, the
desktop app or a Copilot run, on the client of helpdesk.copilot.press.

ACTIONS is the only place that says what Copilot may do, by level: a read answers at once, a
logged action runs at once and is written down, an approval action waits for an H65 card and runs
after Approve, and NEVER names what no path may call (a test keeps those names out of the code).
Press itself cannot limit what a key does, so this table is the guard
(docs/tbo-copilot.md, Press tools).
"""

import json
import re
import time
from datetime import timedelta

import frappe
import requests
from frappe import _
from frappe.utils import (
    add_to_date,
    format_datetime,
    get_datetime,
    get_fullname,
    now_datetime,
)
from frappe.utils.file_lock import LockTimeoutError
from frappe.utils.synchronization import filelock

from helpdesk.copilot import actions, press, press_new_site
from helpdesk.copilot.press import PressError
from helpdesk.copilot.style import with_points

READ, LOGGED, APPROVAL = "read", "logged", "approval"
KIND = "Press"
PING_TIMEOUT = 5
FOLLOW_SECONDS = 180  # how long an approved action's job is watched before reporting
FOLLOW_EVERY = 15
MAX_SITES = 500
CLIP = 4000
# one deploy at a time per bench group (the owner, 4 Dec 2026): an approved deploy waits this
# long for Press to finish another; the group's lock is held while one checks Press and starts,
# and kept a little after a start, until Press shows the new deploy as running
DEPLOY_WAIT_MINUTES = 120
DEPLOY_LOCK_SECONDS = 600
DEPLOY_SETTLE_SECONDS = 120
# a deploy Press took is followed to its end (the owner, 5 Dec 2026), for this long at most
DEPLOY_FOLLOW_HOURS = 2
FOLLOWING, FINISHED, FAILED, NOT_KNOWN = (
    actions.FOLLOWING,
    "Finished",
    "Failed",
    "Not known",
)
# the sites' custom domains (the owner, 5 Dec 2026: a site may have two or more): an address book
# in the cache, rebuilt daily and, after a domain no site had, at most this often
DOMAINS_KEY = "copilot:press-domains"
DOMAINS_KEEP_SECONDS = 2 * 24 * 3600
DOMAINS_RETRY_MINUTES = 10
# what the last address book saw and the domains each site lost, in the database (HDS Copilot
# Settings' hidden Press domains seen), so a cache emptied by a restart forgets no removed domain
# (a fresh-eyes review of PR #416)
DOMAINS_SEEN = "press_domains_seen"
# a site's Site Domain rows read in one call: an answer this long may be cut at the limit, so it
# removes none of the site's domains (CodeRabbit, PR #420)
SITE_DOMAINS_LIMIT = 100
# one rebuild of the address book at a time, so a slower one that read Press earlier never writes
# its book over a newer one's (CodeRabbit, PR #420); a second one waits this long, then gives up
DOMAINS_LOCK = "copilot_press_domains"
DOMAINS_LOCK_WAIT_SECONDS = 600
# what Press answers when it does not let Copilot read a doctype at all (not permitted, not allowed,
# no such doctype), as against a busy or unreachable Press, which is asked again (CodeRabbit,
# PR #416): without Site Domain the main domains alone are the book; without Release Pipeline a
# deploy's pipeline can't be read
NOT_READABLE = (401, 403, 404, 417)
# a deploy's site updates, read this many sites at a time (CodeRabbit, PR #416: one read of 50
# never finished a deploy of more sites)
UPDATE_BATCH = 20

# an action: its level, Press's method, what the target names, the risk for the approval card,
# and the job Press runs so the outcome can be followed
ACTIONS = {
    "backup": {
        "level": LOGGED,
        "method": "press.api.site.backup",
        "target": "site",
        "job": "Backup Site",
        "title": "Back up {target}",
    },
    "restart_bench": {
        "level": APPROVAL,
        "method": "press.api.bench.restart",
        "target": "bench",
        "risk": "normal",
        "job": "Bench Restart",  # Press's own name (press/agent.py restart_bench)
        "title": "Restart {target}",
    },
    "update_site": {
        "level": APPROVAL,
        "method": "press.api.site.update",
        "target": "site",
        "risk": "normal",
        # Press names the job by the update's kind (press/agent.py update_site)
        "job": ("Update Site Pull", "Update Site Migrate"),
        "title": "Update {target} to its bench's newest build",
    },
    "migrate_site": {
        "level": APPROVAL,
        "method": "press.api.site.migrate",
        "target": "site",
        "risk": "normal",
        "job": "Migrate Site",
        "title": "Migrate {target} (bench migrate)",
    },
    "change_plan": {
        "level": APPROVAL,
        "method": "press.api.site.change_plan",
        "target": "site",
        "risk": "normal",
        "extra": ("plan",),
        "title": "Change the plan of {target} to {plan}",
    },
    "deploy": {
        "level": APPROVAL,
        "method": "press.api.bench.deploy_and_update",
        "target": "group",
        "risk": "senior",
        "title": "Deploy the bench group {target} and update its sites",
    },
    "restore": {
        "level": APPROVAL,
        "method": "press.api.site.restore",
        "target": "site",
        "risk": "senior",
        "extra": ("files",),
        "job": "Restore Site",
        "title": "Restore {target} from a backup",
    },
    "new_site": {
        "level": APPROVAL,
        "method": "press.api.site.new",
        "target": "site",
        "risk": "senior",
        "extra": ("site",),
        "job": "New Site",
        "title": "Create the site {target}",
    },
}
# what no path through Copilot may call, by name; test_copilot_press keeps them out of the code
NEVER = (
    "press.api.site.archive",
    "press.api.site.reinstall",
    "press.api.site.deactivate",
    "press.api.site.login",
    "press.api.site.update_config",
    "press.api.site.delete_config",
    "press.api.site.run_sql_query_in_database",
    "press.api.site.kill_database_process",
    "press.api.site.uninstall_app",
    "press.api.site.remove_domain",
    "press.api.bench.archive",
    "press.api.bench.remove_app",
    "press.api.server.archive",
    "press.api.server.reboot",
    "press.api.client.delete",
    "press.api.client.insert",
    "press.api.client.set_value",
)


# --- reads -----------------------------------------------------------------------------------


def list_sites(status: str | None = "Active", query: str = "") -> list[dict]:
    """The team's sites on Press: name, status, bench group, server, plan."""
    filters = {}
    if status:
        filters["status"] = status
    if query:
        filters["name"] = ["like", f"%{query.strip().lower()}%"]
    return press.get_list(
        "Site",
        filters,
        ["name", "status", "group", "server", "plan", "bench", "creation", "host_name"],
        limit=MAX_SITES,
        order_by="name asc",
    )


def find_site(text: str) -> list[dict]:
    """The sites a person may mean by `text`: the exact name, else the site one of whose domains it
    is (`site_named`), else the names (or main domains) that start with it, else those that
    contain it. A whole domain is never matched by part of a name. Empty when there is none; a
    domain no site has yet rebuilds the address book soon (it may have been added in Press
    since)."""
    address = site_address(text)
    if not address:
        return []
    sites = list_sites(status=None)
    exact = [s for s in sites if s["name"].lower() == address]
    if exact:
        return exact
    owner = _domain_owner(address, sites)
    if owner:
        return [s for s in sites if s["name"] == owner]
    if _whole_domain(address):
        # a whole domain no site has as far as Copilot knows: never a guess at a site whose name
        # merely contains it, even with a book built a minute ago, since the domain may have been
        # added in Press since; the book is rebuilt and a later ask finds it (CodeRabbit, PR #416)
        refresh_domains_soon()
        return []

    def known_as(site):
        return [site["name"].lower(), (site.get("host_name") or "").lower()]

    starts = [
        s for s in sites if any(n.startswith(address + ".") for n in known_as(s))
    ] or [s for s in sites if any(n.startswith(address) for n in known_as(s))]
    found = starts or [s for s in sites if any(address in n for n in known_as(s))]
    if not found and "." in address:
        refresh_domains_soon()
    return found


def site_named(text: str) -> str | None:
    """The Press site `text` names exactly: its Press name, or any of its custom domains (the
    owner, 5 Dec 2026: a site may have two or more). None when it names no site."""
    address = site_address(text)
    if not address:
        return None
    sites = list_sites(status=None)
    exact = next((s["name"] for s in sites if s["name"].lower() == address), None)
    found = exact or _domain_owner(address, sites)
    if not found and "." in address:
        refresh_domains_soon()  # a domain added in Press since (CodeRabbit, PR #416)
    return found


def site_address(text: str) -> str:
    """What a person typed, as an address: the host alone, with no https://, user and password,
    port, path, query, fragment or trailing dot, lower case. The host comes after any @
    (CodeRabbit, PR #416)."""
    text = re.sub(r"^[a-z][a-z0-9+.-]*://", "", (text or "").strip().lower())
    authority = re.split(r"[/?#]", text, maxsplit=1)[0]
    return authority.rsplit("@", 1)[-1].split(":", 1)[0].rstrip(".")


def _whole_domain(address: str) -> bool:
    """Whether `address` reads as a whole domain (erp.galom.com, or one whose top-level label is
    punycode, portal.xn--p1ai), not part of a Press name (galom.tbo365)."""
    return bool(
        re.fullmatch(r"(?:[a-z0-9-]+\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})", address)
    )


def _domain_owner(address: str, sites: list[dict]) -> str | None:
    """The site whose domain `address` is: its main domain (Press's `host_name`, in the list
    already read), any other of its domains (the address book, once Press confirms the site still
    has it), or a site card's Site URL, in Press's spelling. A card never gives back a site Press
    took the domain from: the one Press just said no longer has it, or one an address book saw
    lose it (domains_seen, in the database), so a card not updated since the domain moved or was
    removed sends nothing there, also after the book is rebuilt or the cache emptied (CodeRabbit
    and a fresh-eyes review, PR #416). Names are compared without case, as Press compares
    them."""
    owner = next(
        (s["name"] for s in sites if (s.get("host_name") or "").lower() == address),
        None,
    )
    if owner:
        return owner
    owner = (domain_book().get("domains") or {}).get(address)
    if owner and _still_its_domain(owner, address):
        return owner
    not_its = {
        s.lower() for s in (domains_seen().get("removed") or {}).get(address) or []
    }
    if owner:
        not_its.add(owner.lower())
    spelt = {s["name"].lower(): s["name"] for s in sites}
    for card in frappe.get_all(
        "HDS Site Registry",
        filters={"press_site": ["is", "set"], "site_url": ["is", "set"]},
        fields=["site_url", "press_site"],
    ):
        site = (card.press_site or "").lower()
        if site_address(card.site_url) == address and site not in not_its:
            return spelt.get(site, card.press_site)
    return None


def _still_its_domain(site: str, address: str) -> bool:
    """Whether Press still has `address` as a domain of `site`. The book may be a day old, and a
    domain moved to another site must not send an action to the old one (CodeRabbit, PR #416):
    not confirmed, it is not used, and the book is rebuilt."""
    try:
        rows = press.get_list(
            "Site Domain", {"site": site, "domain": address}, ["domain"], limit=1
        )
    except PressError:
        return False  # not confirmed this time: the person names it again, or by Press's name
    if any((row.get("domain") or "").lower() == address for row in rows or []):
        return True
    refresh_domains_soon()
    return False


def domain_book() -> dict:
    """The address book: {"domains": {domain: site}, "main": {site: main domain}, "built_at"},
    or {} before it is built. Read with `expires`: on Frappe 15 a plain read keeps its answer for
    the rest of the request, and a book built after it (set with an expiry, which that copy never
    sees) would stay unknown until the next one."""
    return frappe.cache().get_value(DOMAINS_KEY, expires=True) or {}


def refresh_site_domains() -> dict:
    """Daily, and soon after a domain no site had: every custom domain of the sites Copilot sees,
    from Press, into the address book. A site's main domain comes with the site list
    (`host_name`); Press lists a site's other domains (Site Domain) only one site at a time, hence
    one call per site. A Press that refuses those leaves the main domains; a Press that can't be
    read keeps the book as it was. One rebuild runs at a time; one that waited too long for
    another keeps the book as it was."""
    if not press.configured():
        return {}
    try:
        with filelock(DOMAINS_LOCK, timeout=DOMAINS_LOCK_WAIT_SECONDS):
            return _rebuild_site_domains()
    except LockTimeoutError:
        return domain_book()


def _rebuild_site_domains() -> dict:
    """refresh_site_domains, under its lock. Only a site whose whole domain list Press gave counts
    as reached; the others keep, in what is stored, the domains already known for them, so a
    refused or cut-off list never loses who had a domain, and a later list without it still
    records the removal (CodeRabbit, PR #420)."""
    # read what the rebuild before this one wrote: this job's earlier reads (before the lock) would
    # otherwise show the database as it was then (a fresh-eyes review of PR #420)
    frappe.db.commit()  # only reads so far; runs in the daily job or its queue - nosemgrep
    try:
        sites = list_sites(status=None)
    except PressError:
        return domain_book()
    before = domains_seen() or domain_book()
    known = before.get("domains") or {}
    domains, main, reached, cut = {}, {}, set(), []
    refused = False
    for site in sites:
        host = (site.get("host_name") or "").lower()
        if host and host != site["name"].lower():
            domains[host], main[site["name"]] = site["name"], host
    for site in sites:
        try:
            rows = press.get_list(
                "Site Domain",
                {"site": site["name"]},
                ["domain", "site"],
                limit=SITE_DOMAINS_LIMIT,
            )
        except PressError as e:
            if e.status in NOT_READABLE:
                # this Press does not list a site's domains: the book keeps the main ones
                refused = True
            else:
                # Press busy or unreachable part way: the sites not reached keep the domains
                # already known for them (CodeRabbit, PR #416)
                _keep_known(domains, known, reached)
            break
        for row in rows or []:
            domain = (row.get("domain") or "").lower()
            if domain and domain != site["name"].lower():
                domains.setdefault(domain, site["name"])
        if len(rows or []) >= SITE_DOMAINS_LIMIT:
            # perhaps cut at the limit: the domains not in it are not known to be gone; kept
            # after every site is read, so a domain Press now lists under another site goes there
            cut.append(site["name"])
            continue
        reached.add(site["name"])
    for name in cut:
        _keep_known(domains, known, reached, only=name)
    seen = dict(domains)
    if refused:
        _keep_known(seen, known, reached)
    removed = _removed_domains(before, domains, reached)
    # written only here, in the daily job (or its rebuild soon after a new domain)
    frappe.db.set_single_value(
        "HDS Copilot Settings",
        DOMAINS_SEEN,
        json.dumps({"domains": seen, "removed": removed}, sort_keys=True),
    )
    frappe.db.commit()  # written before the lock is let go, for the next rebuild - nosemgrep
    book = {
        "domains": domains,
        "main": main,
        "removed": removed,
        "built_at": str(now_datetime()),
    }
    frappe.cache().set_value(DOMAINS_KEY, book, expires_in_sec=DOMAINS_KEEP_SECONDS)
    return book


def _keep_known(domains: dict, known: dict, reached: set, only: str | None = None):
    """Into `domains`, each domain `known` gave a site Press did not list in full this time (or
    only `only`), unless another site has it now."""
    for domain, owner in known.items():
        if owner not in reached and (only is None or owner == only):
            domains.setdefault(domain, owner)


def domains_seen() -> dict:
    """What the last address book saw, from the database: {"domains": {domain: site},
    "removed": {domain: [sites that lost it]}}, or {} before the first one."""
    try:
        seen = json.loads(
            frappe.db.get_single_value("HDS Copilot Settings", DOMAINS_SEEN) or "{}"
        )
    except ValueError:
        return {}
    return seen if isinstance(seen, dict) else {}


def _removed_domains(before: dict, domains: dict, reached: set) -> dict:
    """{domain: [sites that lost it]}, carried from book to book: a site whose domains Press
    listed in full this time and no longer has one it had, or one whose domain Press now lists
    under another site (a domain is one site's), and what earlier books kept, less a site that has
    the domain again. Otherwise a site Press did not list in full loses nothing. A site card never
    gives such a site back (_domain_owner)."""
    removed = {}
    for domain, sites in (before.get("removed") or {}).items():
        now = (domains.get(domain) or "").lower()
        kept = [s for s in sites if s != now]
        if kept:
            removed[domain] = kept
    for domain, site in (before.get("domains") or {}).items():
        now = domains.get(domain)
        if now != site and (site in reached or now is not None):
            removed[domain] = sorted({*removed.get(domain, []), site.lower()})
    return removed


def _book_is_fresh() -> bool:
    """Whether the address book was built in the last DOMAINS_RETRY_MINUTES."""
    built = domain_book().get("built_at")
    return bool(built) and now_datetime() - get_datetime(built) < timedelta(
        minutes=DOMAINS_RETRY_MINUTES
    )


def refresh_domains_soon():
    """The address book rebuilt in the background, at most once in DOMAINS_RETRY_MINUTES."""
    if _book_is_fresh():
        return
    frappe.enqueue(
        "helpdesk.copilot.press_tools.refresh_site_domains",
        queue="long",
        job_id="copilot-press-domains",
        deduplicate=True,
    )


def site_label(name: str) -> str:
    """A site as people know it: its main domain, with Press's name in brackets ("erp.galom.com
    (galom.tbo365.cloud)"); Press's name alone when it has none (a bench group too)."""
    host = (domain_book().get("main") or {}).get(name)
    return _("{0} ({1})").format(host, name) if host else name


def site_choice(site: dict) -> str:
    """One site of a "which do you mean?" list, by its main domain too when it has one."""
    host = site.get("host_name")
    if host and host.lower() != site["name"].lower():
        return _("{0} ({1})").format(host, site["name"])
    return site["name"]


def ping(site: str) -> dict:
    """Whether the site answers, and how fast, from the hub."""
    started = time.monotonic()
    try:
        response = requests.get(
            f"https://{site}/api/method/ping",
            timeout=PING_TIMEOUT,
            allow_redirects=False,
        )
        ok = response.status_code == 200
        code = response.status_code
    except requests.RequestException as e:
        ok, code = False, str(e)[:80]
    return {"ok": ok, "code": code, "ms": int((time.monotonic() - started) * 1000)}


def last_backup(site: str) -> dict | None:
    rows = press.get_list(
        "Site Backup",
        {"site": site, "status": "Success"},
        ["name", "creation", "with_files", "offsite"],
        limit=1,
    )
    return rows[0] if rows else None


def last_update(site: str) -> dict | None:
    rows = press.get_list(
        "Site Update", {"site": site}, ["name", "status", "creation"], limit=1
    )
    return rows[0] if rows else None


def site_status(site: str) -> dict:
    """Plan, health, apps, last backup and last update of one site, in one answer."""
    info = press.call("press.api.site.get", name=site) or {}
    plan = press.call("press.api.site.current_plan", name=site) or {}
    apps = press.call("press.api.site.installed_apps", name=site) or []
    row = (
        press.get_list("Site", {"name": site}, ["bench", "group", "plan"], limit=1)
        or [{}]
    )[0]
    current = plan.get("current_plan") or {}
    usage = plan.get("usage_in_percent") or {}
    return {
        "site": site,
        "status": info.get("status"),
        "group": info.get("group") or row.get("group"),
        "bench": row.get("bench"),
        "server": info.get("server"),
        "version": info.get("frappe_version"),
        "plan": {
            "name": current.get("plan_title") or current.get("name") or row.get("plan"),
            "cpu_pct": usage.get("cpu"),
            "disk_pct": usage.get("disk"),
            "database_pct": usage.get("database"),
        },
        "apps": [
            {
                "app": a.get("app"),
                "branch": a.get("branch"),
                "hash": (a.get("hash") or "")[:7],
                "tag": a.get("tag"),
            }
            for a in apps
            if isinstance(a, dict)
        ],
        "last_deployed": (info.get("info") or {}).get("last_deployed"),
        "last_backup": last_backup(site),
        "last_update": last_update(site),
        "ping": ping(site),
    }


JOB_TARGETS = ("site", "bench", "group", "server")


def release_groups() -> list[str]:
    """Every release group Copilot's Press role shows."""
    rows = press.get_list("Release Group", {}, ["name"], limit=200, order_by="name asc")
    return [str(row["name"]) for row in rows if row.get("name")]


def find_group(name: str) -> str | None:
    """The bench group `name` as Press names it, when Copilot's Press role shows it; None
    otherwise. Asked of Press by name, so it works however many groups the role shows."""
    name = (name or "").strip()
    if not name:
        return None
    rows = press.get_list("Release Group", {"name": name}, ["name"], limit=1)
    found = str(rows[0].get("name") or "") if rows else ""
    return found if found.lower() == name.lower() else None


def group_for_deploy(name: str) -> tuple[str, str | None]:
    """The bench group a deploy is for (the owner, 30 Nov 2026): `name` itself when it is a bench
    group Copilot sees in Press, else the group of the site `name`, with that site. Refused when it
    is neither, before anyone is asked to approve."""
    name = (name or "").strip()
    if not name:
        frappe.throw(_("Which bench group or site? Name it as Press shows it."))
    group = find_group(name)
    if group:
        return group, None
    rows = press.get_list("Site", {"name": name}, ["name", "group"], limit=1)
    if not rows:
        # a site's custom domain names it too (the owner, 5 Dec 2026); asked only when no site has
        # that name, so a deploy by the site's name needs no list of every site (CodeRabbit, PR #416)
        site = site_named(name)
        if site:
            name = site
            rows = press.get_list("Site", {"name": name}, ["name", "group"], limit=1)
    if rows:
        # Press compares names without case: its own spelling is the one the deploy moves, also
        # when a site card spelt it otherwise (CodeRabbit, PR #416)
        name = str(rows[0].get("name") or name)
    group = rows[0].get("group") if rows else None
    if not group:
        frappe.throw(
            _(
                "{0} is neither a bench group nor a site Copilot can see in Press. Name the bench group, or the site as Press shows it or by one of its domains."
            ).format(name)
        )
    return str(group), name


def agent_jobs(filters: dict, fields: list[str], limit: int) -> list[dict]:
    """Agent Jobs the way Press allows them: Press answers an Agent Job list only with a site,
    bench, group or (owned) server filter (`AgentJob.get_list_query`), whatever the role. With a
    target, one call; without one, one call per release group the role shows, merged, newest
    first (the watcher's same fix, tbocloud-infra PR #9)."""
    if any(filters.get(key) for key in JOB_TARGETS):
        return press.get_list("Agent Job", filters, fields, limit=limit)
    found: dict[str, dict] = {}
    for group in release_groups():
        for row in press.get_list(
            "Agent Job", {**filters, "group": group}, fields, limit=limit
        ):
            found.setdefault(str(row.get("name")), row)
    rows = sorted(
        found.values(), key=lambda row: str(row.get("creation") or ""), reverse=True
    )
    return rows[:limit]


def jobs(
    site: str | None = None, bench: str | None = None, limit: int = 10
) -> list[dict]:
    filters = {}
    if site:
        filters["site"] = site
    if bench:
        filters["bench"] = bench
    return agent_jobs(
        filters,
        [
            "name",
            "job_type",
            "status",
            "creation",
            "start",
            "end",
            "duration",
            "site",
            "bench",
        ],
        limit=min(int(limit or 10), 50),
    )


def _redacted(value):
    """Press's output with passwords, tokens and credentials in URLs taken out (a failed job's
    output can carry a database URL, a trace a Redis password), for every reader: a person, their
    AI client, the worker (helpdesk.copilot.infra.redact)."""
    from helpdesk.copilot.infra import redact

    return redact(value)


def job(name: str) -> dict:
    """One Agent Job with its steps and their output, clipped, secrets taken out."""
    doc = press.call("press.api.site.job", job=name) or {}
    for step in doc.get("steps") or []:
        if isinstance(step, dict) and step.get("output"):
            step["output"] = str(step["output"])[-CLIP:]
    return _redacted(doc)


def failed_jobs(hours: int = 24) -> list[dict]:
    since = add_to_date(now_datetime(), hours=-max(int(hours or 24), 1))
    return agent_jobs(
        {"status": "Failure", "creation": [">", str(since)]},
        ["name", "job_type", "status", "creation", "site", "bench"],
        limit=50,
    )


def list_benches() -> list[dict]:
    return press.call("press.api.bench.all") or []


def deploy_history(group: str, limit: int = 10) -> list[dict]:
    return press.get_list(
        "Deploy Candidate Build",
        {"group": group},
        ["name", "status", "creation"],
        limit=min(int(limit or 10), 50),
    )


def list_servers() -> list[dict]:
    return press.call("press.api.server.all") or []


def site_logs(site: str) -> list:
    return _redacted(press.call("press.api.site.logs", name=site) or [])


def site_log(site: str, log: str) -> str:
    return _redacted(
        str(press.call("press.api.site.log", name=site, log=log) or "")[-CLIP * 4 :]
    )


def bench_logs(group: str, bench: str) -> list:
    return _redacted(press.call("press.api.bench.logs", name=group, bench=bench) or [])


# --- actions ---------------------------------------------------------------------------------


def spec(action: str) -> dict:
    if action not in ACTIONS:
        frappe.throw(
            _("Copilot does not know the Press action {0}. It knows: {1}.").format(
                action, ", ".join(ACTIONS)
            )
        )
    return ACTIONS[action]


def arguments(action: str, target: str, extra: dict | None = None) -> dict:
    """Press's arguments for the action: the target under its name, plus the extras it needs."""
    rule = spec(action)
    args = {"name": target}
    for key in rule.get("extra") or ():
        if not (extra or {}).get(key):
            frappe.throw(_("The action {0} needs {1}.").format(action, key))
        args[key] = extra[key]
    if action == "new_site":
        # the five fields Copilot builds and no other (Phase 45): never a server, restore files,
        # app subscriptions or country apps
        args = {"site": press_new_site.press_site(target, extra["site"])}
    if action == "deploy":
        # only these apps, and only these sites, when a person named them (the owner, 3 Dec
        # 2026: "update a particular app in a particular site, not all the bench")
        for key in ("apps", "sites"):
            names = names_of((extra or {}).get(key))
            if names:
                args[key] = names
    return args


def names_of(value) -> list[str]:
    """App or site names as one sorted list without repeats: from a list, or text with commas."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple)):
        return []
    return sorted({str(v).strip() for v in value if str(v or "").strip()})


def apps_with_updates(group: str, info: dict | None = None) -> list[str]:
    """The apps of the bench group that have a newer commit to deploy, as Press shows them
    (`info`: Press's deploy_information of the group, read already)."""
    names = []
    info = press.deploy_information(group) if info is None else info
    for row in info.get("apps") or []:
        current, following = press.app_commits(row)
        if row.get("app") and following and following != current:
            names.append(row["app"])
    return sorted(names)


def deploy_title(group: str, extra: dict | None) -> str:
    apps, sites = names_of((extra or {}).get("apps")), names_of(
        (extra or {}).get("sites")
    )
    if sites and apps:
        return _("Deploy {0} to the site {1} (bench group {2})").format(
            ", ".join(apps), ", ".join(site_label(s) for s in sites), group
        )
    if sites:
        return _(
            "Deploy every update of the bench group {0} to the site {1} only"
        ).format(group, ", ".join(site_label(s) for s in sites))
    if apps:
        return _("Deploy {0} on the bench group {1} and update its sites").format(
            ", ".join(apps), group
        )
    return ACTIONS["deploy"]["title"].format(target=group)


def describe(action: str, target: str, extra: dict | None = None) -> tuple[str, str]:
    """The card's title and details: what exactly would run."""
    rule = spec(action)
    if action == "deploy":
        title = deploy_title(target, extra)
    else:
        title = rule["title"].format(
            target=site_label(target),
            **{k: str(v)[:60] for k, v in (extra or {}).items()},
        )
    args = arguments(action, target, extra)
    details = f"{rule['method']} " + " ".join(
        f"{k}={json.dumps(v, default=str)[:200]}" for k, v in args.items()
    )
    if action == "deploy" and args.get("sites"):
        # the approver reads which site moves, and that the group's other sites stay
        details = (
            _(
                "Only {0} is updated; the other sites on the bench group {1} stay as they are."
            ).format(", ".join(args["sites"]), target)
            + "\n"
            + details
        )
    return title, details


def run(
    action: str,
    target: str,
    user: str,
    channel: str,
    extra: dict | None = None,
    ticket: str | None = None,
    wait: bool = True,
    follow_busy: bool = False,
) -> dict:
    """A logged action runs now; an approval action asks first and runs after Approve.
    `wait` False: answer once Press took it, with its job as it stands, instead of watching the
    job for up to FOLLOW_SECONDS (the desktop app asks for the status itself; Phase 23, C5).
    `follow_busy` (a chat): a deploy asked while Press is deploying the bench group sends no
    card; Copilot follows that deploy and tells the person when it ends (the owner, 9 Dec 2026).

    Returns {"ran": True, "result": …}, {"approval": name, "title": …, "approver": …}, or with
    `follow_busy`, {"busy": True, "title": …, "target": …} (nobody was asked).
    """
    from helpdesk.copilot.assistant import log_action

    rule = spec(action)
    for_site = None
    approver_lines = []
    if action == press_new_site.ACTION:
        # the name, group, apps, plan and reason, each checked with Press before anyone is asked
        # (Phase 45); one site name, one request: a second ask joins the open one
        target, site, approver_lines = press_new_site.build(target, extra)
        extra = {"site": site}
        for existing in press_new_site.open_requests(target):
            if not press_new_site.same_request(existing, site):
                # another group, apps or plan: the approver reads one request per name
                frappe.throw(press_new_site.other_request(existing))
            found = joined(
                existing,
                user,
                channel,
                {"site": site},
                target,
                None,
                ticket,
                kind="press_new_site",
            )
            if found:
                return found
    if action == "deploy":
        # a person may name the site; Press builds its bench group's new release (the owner,
        # 30 Nov 2026) and moves only that site to it (the owner, 3 Dec 2026)
        target, for_site = group_for_deploy(target)
        extra = dict(extra or {})
        if for_site:
            extra["for_site"] = for_site
            extra["sites"] = [for_site]
        apps = names_of(extra.get("apps"))
        if [a.lower() for a in apps] == ["all"]:
            apps = []
        extra["apps"] = apps
    title, details = describe(action, target, extra)
    if approver_lines:
        details = "\n".join([*approver_lines, details])
    args = arguments(action, target, extra)
    overlap = []
    if action == "deploy":
        # the same app on the same site, asked by anyone while a card is open: no second card
        # (the owner, 4 Dec 2026); a request that only partly meets an open one gets its own card,
        # which says so. An open request is found first: its app may have no new code by now
        # because it is being deployed, and the person joins it rather than being refused.
        open_requests = open_deploys(target)
        for existing, theirs in open_requests:
            if covers(theirs, args):
                found = joined(existing, user, channel, args, target, for_site, ticket)
                if found:
                    return found
        # approved and running in Press already: the person joins it, unless newer code of what
        # they ask came in after it started (the owner, 9 Dec 2026)
        for existing, theirs in running_deploys(target):
            if covers(theirs, args) and not newer_than_taken(existing, args):
                found = joined(
                    existing,
                    user,
                    channel,
                    args,
                    target,
                    for_site,
                    ticket,
                    running=True,
                )
                if found:
                    return found
        info = press.deploy_information(target)
        if extra["apps"]:
            with_updates = apps_with_updates(target, info)
            unknown = [a for a in extra["apps"] if a not in with_updates]
            if unknown:
                frappe.throw(
                    "\n".join(
                        [
                            _(
                                "{0}: no new code to deploy on the bench group {1}."
                            ).format(", ".join(unknown), target),
                            with_points(_("Apps with new code:"), with_updates)
                            if with_updates
                            else _("No app of it has new code."),
                        ]
                    )
                )
        if follow_busy and press_busy(info):
            log_action(
                user,
                channel,
                "press_deploy",
                "OK",
                args,
                f"Press busy: following {target}",
                ticket=ticket,
            )
            return {
                "busy": True,
                "title": title,
                "target": target,
                "for_site": for_site,
                "apps": args.get("apps") or [],
            }
        for existing, theirs in open_requests:
            shared = shared_apps(theirs, args)
            if shared:
                overlap.append(
                    _("{0} is also in {1}'s open request {2}.").format(
                        ", ".join(shared),
                        get_fullname(existing.requested_by),
                        existing.name,
                    )
                )
        if overlap:
            details = "\n".join([details, *overlap])
    if rule["level"] == LOGGED:
        try:
            result = press.call(rule["method"], **args)
        except PressError as e:
            log_action(
                user, channel, f"press_{action}", "Error", args, str(e), ticket=ticket
            )
            raise
        followed = (
            (follow(rule, target) if wait else latest_job(rule, target))
            if rule.get("job")
            else None
        )
        text = outcome_text(action, target, followed)
        log_action(user, channel, f"press_{action}", "OK", args, text, ticket=ticket)
        return {"ran": True, "result": result, "job": followed, "text": text}
    approval = actions.request(
        KIND,
        title,
        details,
        {"action": action, "method": rule["method"], "args": args, "target": target},
        risk=rule.get("risk") or "normal",
        user=user,
        via=channel,
        ticket=ticket,
    )
    log_action(
        user,
        channel,
        f"press_{action}",
        "OK",
        args,
        f"asked: {approval.name}",
        ticket=ticket,
    )
    return {
        "approval": approval.name,
        "title": approval.title,
        "approver": approval.assigned_to,
        "why": approval.get("assigned_why") or "",
        "status": approval.status,
        "target": target,
        "for_site": for_site,
        "apps": args.get("apps") or [],
        "overlap": overlap,
    }


def as_copilot_asks(approval, payload: dict) -> bool:
    """Whether the approved payload is exactly what `run` (or Copilot's infrastructure proposal)
    builds for its action and target, at the action's own risk: the card the approver read came
    from the same action, so what runs is what they approved."""
    action = payload.get("action")
    rule = ACTIONS.get(action) if isinstance(action, str) else None
    target = payload.get("target")
    args = payload.get("args")
    if (
        not rule
        or not target
        or not isinstance(args, dict)
        or payload.get("method") != rule["method"]
        or rule["method"] in NEVER
        or approval.risk != (rule.get("risk") or "normal")
    ):
        return False
    extra = {key: args.get(key) for key in rule.get("extra") or ()}
    if action == "deploy":
        extra = {"apps": args.get("apps"), "sites": args.get("sites")}
    try:
        expected = arguments(action, target, extra)
    except frappe.ValidationError:
        return False
    return args == expected


def execute_approved(name: str):
    """Background, right after Approve: the exact approved payload goes to Press, the job is
    followed, the outcome is written on the record and told to everyone who asked. A deploy
    starts only while nothing else deploys its bench group (_deploy_approved)."""
    approval = frappe.get_doc(actions.ACTION, name)
    if approval.kind != KIND or approval.status != actions.APPROVED:
        return
    payload = frappe.parse_json(approval.payload or "{}") or {}
    action, args = payload.get("action"), payload.get("args") or {}
    from helpdesk.copilot import press_downloads

    if action == press_downloads.ACTION:
        # a backup download: no Press action runs; the person who asked gets its card
        return press_downloads.execute_approved(approval, payload)
    if not as_copilot_asks(approval, payload):
        actions.mark_executed(
            name,
            False,
            _(
                "The approved request is not one Copilot asks for this action, so nothing ran."
            ),
        )
        return
    if action == "deploy":
        return _deploy_approved(approval, payload)
    if action == press_new_site.ACTION:
        return _new_site_approved(approval, payload)
    rule = ACTIONS[action]
    try:
        result = press.call(rule["method"], **args)
        followed = (
            follow(rule, payload.get("target") or args.get("name"))
            if rule.get("job")
            else None
        )
        text = outcome_text(
            action, payload.get("target") or args.get("name"), followed, result
        )
        ok = not (followed and followed.get("status") == "Failure")
    except PressError as e:
        text, ok = _("Press refused: {0}").format(str(e)[:300]), False
    except frappe.ValidationError as e:
        # what changed between the card and Approve (a site moved): nothing ran, and the person
        # who asked is told why
        frappe.clear_last_message()
        text, ok = _("Nothing ran: {0}").format(str(e)[:300]), False
    _report(approval, ok, text)


def _new_site_approved(approval, payload: dict):
    """A new site after Approve (Phase 45): checked once more (the name may have been taken
    since), then asked of Press with the approved fields; its New Site job is followed in the
    background (press_new_site.follow) and everyone who asked hears when it is ready."""
    site, target = payload["args"]["site"], payload["target"]
    try:
        press_new_site.recheck(site)
    except PressError as e:
        return _report(
            approval,
            False,
            _("Nothing ran: Press could not be read: {0}").format(str(e)[:300]),
        )
    except frappe.ValidationError as e:
        frappe.clear_last_message()
        return _report(approval, False, _("Nothing ran: {0}").format(str(e)[:300]))
    try:
        result = press.call(ACTIONS[press_new_site.ACTION]["method"], site=site)
    except PressError as e:
        if submission_unsure(e):
            # a timeout or a dropped connection after the request left: Press may be creating
            # the site anyway, so it is looked for, not reported as refused
            return press_new_site.started(approval, None, target, unsure=True)
        return _report(approval, False, _("Press refused: {0}").format(str(e)[:300]))
    press_new_site.started(approval, result, target)


def _report(approval, ok: bool, text: str, record: dict | None = None):
    """The outcome on the record, to everyone who asked (the person who asked and the people who
    asked for the same since), and on the ticket. `record`: more of the outcome (a deploy Copilot
    follows to its end), kept with it before anyone is told."""
    from helpdesk.copilot import assistant

    approval = actions.mark_executed(approval.name, ok, text, record=record)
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
                title=f"Copilot could not report the Press action {approval.name}"
            )
    _note_on_ticket(approval, text)


def _note_on_ticket(approval, text: str):
    """The words on the request's ticket. A comment that fails is logged and undone alone: the
    outcome already written (and a deploy's following) stays (CodeRabbit, PR #416)."""
    if not approval.ticket:
        return
    from helpdesk.intake import add_comment

    frappe.db.savepoint("copilot_press_note")
    try:
        add_comment(
            approval.ticket, f"<p><b>Press:</b> {frappe.utils.escape_html(text)}</p>"
        )
    except Exception:
        frappe.db.rollback(save_point="copilot_press_note")
        frappe.log_error(
            title=f"Copilot could not note the Press action {approval.name} on its ticket"
        )


def deploy_group(
    group: str,
    apps: list | None = None,
    sites: list | None = None,
    info: dict | None = None,
) -> dict:
    """plan_deploy, then the deploy itself: Press's answer, the apps sent and the apps skipped."""
    plan = plan_deploy(group, apps=apps, sites=sites, info=info)
    return {
        "result": press.deploy_and_update(group, plan["chosen"], plan["moving"]),
        "apps": [a["app"] for a in plan["chosen"]],
        "skipped": plan["skipped"],
    }


def plan_deploy(
    group: str,
    apps: list | None = None,
    sites: list | None = None,
    info: dict | None = None,
) -> dict:
    """What a deploy of the bench group sends, as Phase 2's train does it: the newest commit of
    every app with an update, and every site of the group moves to the new bench with backups.
    `apps` / `sites` named: only those apps take their newest commit (the others keep theirs),
    and only those sites move; the group's other sites stay on their bench (the owner, 3 Dec
    2026). A named app with no new code any more (a deploy brought it meanwhile) is skipped, and
    NothingNew says when none is left (the owner, 4 Dec 2026); a named site no longer on the
    group refuses it. Press is not asked to deploy here."""
    info = info or press.deploy_information(group)
    only_apps, only_sites = names_of(apps), names_of(sites)
    chosen, moving = [], []
    for row in info.get("apps") or []:
        current, following = press.app_commits(row)
        if only_apps and row.get("app") not in only_apps:
            continue
        if following and following != current:
            chosen.append(
                {
                    "app": row.get("app"),
                    "release": row.get("next_release"),
                    "hash": following,
                }
            )
    missing = sorted(set(only_apps) - {a["app"] for a in chosen})
    on_group = {site.get("name"): site for site in info.get("sites") or []}
    gone = sorted(set(only_sites) - set(on_group))
    if gone:
        frappe.throw(
            _("{0}: not on the bench group {1} any more.").format(
                ", ".join(gone), group
            )
        )
    for site in on_group.values():
        if only_sites and site.get("name") not in only_sites:
            continue
        moving.append(
            {
                "name": site.get("name"),
                "server": site.get("server"),
                "bench": site.get("bench"),
                "skip_failing_patches": False,
                "skip_backups": False,
            }
        )
    if not chosen:
        raise NothingNew(", ".join(missing))
    return {"chosen": chosen, "moving": moving, "skipped": missing}


# --- one deploy at a time per bench group (the owner, 4 Dec 2026) ----------------------------


class NothingNew(frappe.ValidationError):
    """Nothing the deploy names has new code any more: a deploy brought it meanwhile. Its message
    is the apps (empty: the whole group)."""


def _wanted(request: dict) -> tuple[set, set]:
    """A deploy request's apps and sites; empty means every app with new code, or every site."""
    return set(names_of(request.get("apps"))), set(names_of(request.get("sites")))


def covers(old: dict, new: dict) -> bool:
    """Whether the deploy `old` already brings everything `new` asks for: the same bench group,
    every app of `new` (or `old` takes every app with new code) to every site of `new` (or `old`
    moves every site of the group)."""
    if old.get("name") != new.get("name"):
        return False
    old_apps, old_sites = _wanted(old)
    new_apps, new_sites = _wanted(new)
    apps = not old_apps or bool(new_apps and new_apps <= old_apps)
    sites = not old_sites or bool(new_sites and new_sites <= old_sites)
    return apps and sites


def shared_apps(old: dict, new: dict) -> list[str]:
    """The apps two deploys of one bench group would both bring to a site they share ([] when
    they don't meet)."""
    if old.get("name") != new.get("name"):
        return []
    old_apps, old_sites = _wanted(old)
    new_apps, new_sites = _wanted(new)
    if old_sites and new_sites and not old_sites & new_sites:
        return []
    if old_apps and new_apps:
        return sorted(old_apps & new_apps)
    return sorted(old_apps or new_apps) or [_("every app with new code")]


def open_deploys(group: str) -> list[tuple]:
    """The bench group's deploy requests still open, oldest first, each with its arguments:
    waiting for a decision, or approved and not run yet (waiting for Press included)."""
    found = []
    for row in frappe.get_all(
        actions.ACTION,
        filters={
            "kind": KIND,
            "status": ["in", (actions.PENDING, actions.APPROVED)],
            "expires_at": [">", now_datetime()],
        },
        fields=["name", "payload"],
        order_by="creation asc",
    ):
        payload = frappe.parse_json(row.payload or "{}") or {}
        args = payload.get("args") or {}
        if payload.get("action") == "deploy" and args.get("name") == group:
            found.append((frappe.get_doc(actions.ACTION, row.name), args))
    return found


def running_deploys(group: str) -> list[tuple]:
    """The bench group's deploys Press took and Copilot follows to their end, oldest first, each
    with its arguments (the owner, 9 Dec 2026: asked again while it runs, no second card)."""
    found = []
    for row in frappe.get_all(
        actions.ACTION,
        filters={"kind": KIND, "status": actions.EXECUTED, "deploy_end": FOLLOWING},
        fields=["name", "payload"],
        order_by="executed_at asc",
    ):
        payload = frappe.parse_json(row.payload or "{}") or {}
        args = payload.get("args") or {}
        if payload.get("action") == "deploy" and args.get("name") == group:
            found.append((frappe.get_doc(actions.ACTION, row.name), args))
    return found


def _taken_key(name: str) -> str:
    return frappe.cache().make_key(f"copilot:press-deploy-took:{name}")


def remember_taken(name: str, chosen: list[dict]):
    """The commit of each app a deploy took, while Copilot follows it: a later ask for newer code
    of the same app is not that deploy (newer_than_taken). Kept in the cache, so a deploy of TBO
    Support's own bench may lose it: then nobody is told of newer code, never wrongly. Never
    raises: Press took the deploy already, and its outcome must still be written."""
    try:
        frappe.cache().set_value(
            _taken_key(name),
            {a["app"]: a["hash"] for a in chosen if a.get("app") and a.get("hash")},
            expires_in_sec=(DEPLOY_FOLLOW_HOURS + 1) * 3600,
        )
    except Exception:
        frappe.log_error(title=f"Copilot could not keep what the deploy {name} took")


def newer_than_taken(existing, args: dict) -> list[str]:
    """The apps `args` asks for (every app the running deploy took, when it names none) whose
    newest commit in Press is not the one the running deploy `existing` took: newer code came in
    after it started. Empty when Copilot doesn't know what it took, or Press can't be asked."""
    taken = frappe.cache().get_value(_taken_key(existing.name)) or {}
    if not taken:
        return []
    wanted = set(names_of(args.get("apps"))) or set(taken)
    try:
        info = press.deploy_information(args["name"])
    except PressError:
        return []
    newer = []
    for row in info.get("apps") or []:
        app = row.get("app")
        if app in wanted and app in taken:
            _current, following = press.app_commits(row)
            if following and following != taken[app]:
                newer.append(app)
    return sorted(newer)


def press_busy(info: dict) -> bool:
    """Whether Press is deploying the bench group now, as its deploy_information shows it."""
    return bool(
        info.get("deploy_in_progress") or info.get("has_running_release_pipeline")
    )


def joined(
    existing,
    user,
    channel,
    args,
    target,
    for_site,
    ticket,
    running: bool = False,
    kind: str = "press_deploy",
) -> dict | None:
    """`user` asked for what `existing` already brings: they are added to it and hear how it went,
    and no second card goes out. `running`: `existing` is approved and Press is deploying it. None
    when `existing` ended meanwhile: the ask is a new one."""
    from helpdesk.copilot.assistant import log_action

    if actions.add_asker(existing, user, running=running) is None:
        return None
    log_action(
        user,
        channel,
        kind,
        "OK",
        args,
        f"already asked: {existing.name}",
        ticket=ticket,
    )
    return {
        "approval": existing.name,
        "joined": True,
        "title": existing.title,
        "requested_by": existing.requested_by,
        "requested_at": str(existing.creation),
        "approver": existing.assigned_to,
        "why": "",
        "status": existing.status,
        "waiting": bool(existing.get("waiting_since")),
        "running": running,
        "decided_by": existing.decided_by,
        "decided_at": str(existing.decided_at or "") or None,
        "target": target,
        "for_site": for_site,
        "apps": args.get("apps") or [],
        "overlap": [],
    }


def _deploy_lock_key(group: str) -> str:
    return frappe.cache().make_key(f"copilot:press-deploy:{group}")


# the holder check and the change in one Redis step (CodeRabbit, PR #410): a lock that lapsed and
# was taken by another approval is never renewed nor freed by the one that lost it
_RENEW_IF_HELD = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('expire', KEYS[1], ARGV[2]) end return 0"
)
_FREE_IF_HELD = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) end return 0"
)


def _take_deploy_lock(group: str, owner: str) -> bool:
    """One approved deploy of a bench group checks Press and starts at a time: Redis SET NX with an
    expiry, so a crash cannot hold it for ever. Never taken twice, not even by the same request
    (two overlapping minutes of start_waiting_deploys must not start it twice)."""
    return bool(
        frappe.cache().set(  # SET NX needs the raw call; the key is the site's own - nosemgrep
            _deploy_lock_key(group), owner, ex=DEPLOY_LOCK_SECONDS, nx=True
        )
    )


def _hold_deploy_lock(group: str, owner: str, seconds: int) -> bool:
    """Whether `owner` still holds the group's lock, renewed for `seconds` when it does."""
    return bool(
        frappe.cache().eval(  # one atomic step; the key is the site's own - nosemgrep
            _RENEW_IF_HELD, 1, _deploy_lock_key(group), owner, seconds
        )
    )


def _release_deploy_lock(group: str, owner: str):
    frappe.cache().eval(  # one atomic step; the key is the site's own - nosemgrep
        _FREE_IF_HELD, 1, _deploy_lock_key(group), owner
    )


def _deploy_approved(approval, payload: dict):
    """An approved deploy starts only while nothing else deploys its bench group; otherwise it
    waits, and start_waiting_deploys tries again when Press is free. It reaches Press only while
    it still holds the group's lock."""
    args = payload.get("args") or {}
    group = args["name"]
    if not _take_deploy_lock(group, approval.name):
        return _wait(
            approval,
            group,
            _("another approved deploy of {0} is starting").format(group),
        )
    started = unsure = False
    follow_sites = reference = None
    try:
        info = press.deploy_information(group)
        if info.get("deploy_in_progress") or info.get("has_running_release_pipeline"):
            return _wait(
                approval, group, _("Press is already deploying {0}").format(group)
            )
        try:
            plan = plan_deploy(
                group, apps=args.get("apps"), sites=args.get("sites"), info=info
            )
        except NothingNew as e:
            frappe.clear_last_message()
            behind = sites_left_behind(group, args, info)
            if behind:
                # the group has the new code, but these sites still run an older bench: never
                # "already deployed". Moving a site is its own approved action (update_site),
                # whose job Copilot follows (CodeRabbit, PR #410)
                frappe.throw(
                    _(
                        "{0} has no new code for the bench group {1} any more, but {2} still run an older build of it. Ask Copilot to update {2}: that moves them to the group's newest build."
                    ).format(str(e) or _("Every app"), group, ", ".join(behind))
                )
            return _report(approval, True, already_deployed(approval, group, str(e)))
        else:
            # the look at Press above may be old by now: only the lock's holder may deploy
            if not _hold_deploy_lock(group, approval.name, DEPLOY_LOCK_SECONDS):
                return _lost_lock(approval, group)
            try:
                result = press.deploy_and_update(group, plan["chosen"], plan["moving"])
            except PressError as e:
                # a timeout or a dropped connection after the request left: Press may be building
                # it anyway, so the group stays locked (CodeRabbit, PR #410)
                if submission_unsure(e):
                    started = unsure = True
                raise
            started = True
            reference = str(result or "")[:140]
            remember_taken(approval.name, plan["chosen"])
            text = " ".join(
                [
                    outcome_text(
                        "deploy", payload.get("target") or group, None, result
                    ),
                    _("Copilot tells you when Press has finished it."),
                ]
            )
            follow_sites = [site["name"] for site in plan["moving"]]
            if plan["skipped"]:
                text = " ".join(
                    [
                        text,
                        _(
                            "{0} had no new code any more (already deployed), so only {1} went."
                        ).format(
                            ", ".join(plan["skipped"]),
                            ", ".join(a["app"] for a in plan["chosen"]),
                        ),
                    ]
                )
            ok = True
    except PressError as e:
        if not started and "already in progress" in str(e).lower():
            # Press refuses a second deploy of a group that is deploying (its Bench Update checks
            # deploy_in_progress): a request that reached Press late waits instead of failing
            return _wait(
                approval, group, _("Press is already deploying {0}").format(group)
            )
        if unsure:
            text = _(
                "Press did not answer in time, so the deploy may have started anyway ({0}). Copilot keeps {1} locked for {2} minutes; look at the bench group in Press before asking again."
            ).format(str(e)[:200], group, DEPLOY_LOCK_SECONDS // 60)
        else:
            text = _("Press refused: {0}").format(str(e)[:300])
        ok = False
    except frappe.ValidationError as e:
        # what changed between the card and Approve (a site moved, a site behind on more than was
        # asked): nothing ran
        frappe.clear_last_message()
        text, ok = _("Nothing ran: {0}").format(str(e)[:300]), False
    finally:
        if started:
            # kept a little, until Press shows the deploy as running (only if still ours); kept
            # longer when Press did not answer, so nothing else starts while it may be building
            _hold_deploy_lock(
                group,
                approval.name,
                DEPLOY_LOCK_SECONDS if unsure else DEPLOY_SETTLE_SECONDS,
            )
        else:
            _release_deploy_lock(group, approval.name)
    if approval.get("waiting_since"):
        waited = int(
            (now_datetime() - get_datetime(approval.waiting_since)).total_seconds()
            // 60
        )
        text = " ".join(
            [
                _("Waited {0} min for the earlier deploy of {1}.").format(
                    waited, group
                ),
                text,
            ]
        )
    following = None
    if ok and follow_sites is not None:
        # followed by follow_started_deploys until Press has finished (the owner, 5 Dec 2026), and
        # kept before anyone is told: a deploy of TBO Support's own bench restarts its workers
        # (CodeRabbit, PR #416)
        following = {
            "deploy_end": FOLLOWING,
            "deploy_sites": "\n".join(follow_sites),
            # Press's answer: which build is this deploy's (_its_build)
            "deploy_reference": reference,
        }
    _report(approval, ok, text, following)


def submission_unsure(error: PressError) -> bool:
    """Whether a failed call may still have reached Press: a timeout or a dropped connection after
    the request left. A connection that never opened, or an answer from Press, is certain."""
    cause = error.__cause__
    return isinstance(cause, requests.RequestException) and not isinstance(
        cause, requests.ConnectTimeout
    )


def _lost_lock(approval, group: str):
    """The group's lock lapsed while this request looked at Press, and another approval took it:
    nothing is sent to Press on an old look; the request waits and tries again."""
    return _wait(
        approval, group, _("another approved deploy of {0} took over").format(group)
    )


def sites_left_behind(group: str, request: dict, info: dict) -> list[str]:
    """The sites a request names (every site of the group when it names none) that Press still
    shows behind the group's newest build: an earlier deploy built it for other sites, so the
    group has nothing new while these sites still run an older bench (CodeRabbit, PR #410)."""
    _apps, sites = _wanted(request)
    named = sorted(sites) or [s.get("name") for s in info.get("sites") or []]
    return [
        site
        for site in named
        if (press.call("press.api.site.check_for_updates", name=site) or {}).get(
            "update_available"
        )
    ]


def _wait(approval, group: str, reason: str):
    """Press is busy with the bench group: the approved deploy stays Approved and waits. The people
    who asked and the Infrastructure people hear it once."""
    from helpdesk.copilot import assistant, people

    if approval.get("waiting_since"):
        return  # still waiting: they were told
    now = now_datetime()
    text = _(
        "Waiting: {0}. It starts as soon as that finishes (for up to {1} hours)."
    ).format(reason, DEPLOY_WAIT_MINUTES // 60)
    approval.db_set(
        {
            "waiting_since": now,
            # live while it waits, past the hour an approval normally keeps
            "expires_at": add_to_date(now, minutes=DEPLOY_WAIT_MINUTES + 30),
            "execution_log": text,
        },
        update_modified=False,
    )
    actions.refresh_cards(approval.name)
    actions.locked(approval, "also_asked_by")
    for person in actions.askers(approval):
        try:
            assistant.send(
                person,
                assistant.text_card(
                    _("{0}: approved. {1}").format(approval.title, text)
                ),
                action_approval=approval.name,
                ticket=approval.ticket,
            )
        except Exception:
            frappe.log_error(
                title=f"Copilot could not tell the wait of {approval.name}"
            )
    people.tell_infra(
        _('A deploy of {0} waits for the one running now: "{1}", asked by {2}.').format(
            group, approval.title, get_fullname(approval.requested_by)
        ),
        actions.ACTION,
        approval.name,
    )


def already_deployed(approval, group: str, apps: str) -> str:
    """Why an approved deploy started nothing, as done. It names the Copilot deploy that brought the
    apps only when exactly one could have: a deploy of the group in the last hours that took these
    apps (or every app) and that Press accepted. It may have been accepted before this request was
    made, while Press was still building it. Otherwise it names nobody, rather than the wrong
    person."""
    what = apps or _("this bench group")
    wanted = set(names_of(apps))
    found = []
    for row in frappe.get_all(
        actions.ACTION,
        filters={
            "kind": KIND,
            "status": actions.EXECUTED,
            "name": ["!=", approval.name],
            "executed_at": [
                ">=",
                add_to_date(now_datetime(), minutes=-3 * DEPLOY_WAIT_MINUTES),
            ],
            # a deploy Press took, not another request that found nothing new
            "execution_log": ["like", "%Press accepted%"],
        },
        fields=["payload", "requested_by", "executed_at"],
    ):
        payload = frappe.parse_json(row.payload or "{}") or {}
        request = payload.get("args") or {}
        took = set(names_of(request.get("apps")))
        if (
            payload.get("action") == "deploy"
            and request.get("name") == group
            and (not took or not wanted or wanted & took)
        ):
            found.append(row)
    if len(found) == 1:
        return _(
            "Already deployed with the deploy {0} asked for at {1}: nothing new for {2} on {3} any more."
        ).format(
            get_fullname(found[0].requested_by),
            format_datetime(found[0].executed_at, "HH:mm"),
            what,
            group,
        )
    return _("Already deployed: nothing new for {0} on {1} any more.").format(
        what, group
    )


def start_waiting_deploys(now=None):
    """Cron, every minute: each approved deploy waiting for Press tries again, oldest first. One
    that has waited DEPLOY_WAIT_MINUTES is not run, and the people who asked and the
    Infrastructure people are told."""
    from helpdesk.copilot import people

    for name in frappe.get_all(
        actions.ACTION,
        filters={
            "kind": KIND,
            "status": actions.APPROVED,
            "waiting_since": ["is", "set"],
        },
        order_by="waiting_since asc",
        pluck="name",
    ):
        try:
            approval = frappe.get_doc(actions.ACTION, name)
            waited = (now or now_datetime()) - get_datetime(approval.waiting_since)
            if waited.total_seconds() >= DEPLOY_WAIT_MINUTES * 60:
                group = (
                    frappe.parse_json(approval.payload or "{}").get("args") or {}
                ).get("name")
                _report(
                    approval,
                    False,
                    _(
                        "Not run: {0} stayed busy with another deploy for {1} hours. Ask again when it is free."
                    ).format(group, DEPLOY_WAIT_MINUTES // 60),
                )
                people.tell_infra(
                    _(
                        'A deploy of {0} was not run after waiting {1} hours: "{2}", asked by {3}.'
                    ).format(
                        group,
                        DEPLOY_WAIT_MINUTES // 60,
                        approval.title,
                        get_fullname(approval.requested_by),
                    ),
                    actions.ACTION,
                    name,
                )
            else:
                execute_approved(name)
            frappe.db.commit()  # one deploy at a time; a failure on the next must not undo this - nosemgrep
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"Copilot could not start the waiting deploy {name}")


# --- a deploy Press took, followed to its end (the owner, 5 Dec 2026) ---------------------------


def follow_started_deploys(now=None):
    """Cron, every minute: each deploy Press took is followed until Press has updated its sites
    (or its build failed); then everyone who asked and the approver hear how it ended. A cron, not
    a job that waits: a deploy of TBO Support's own bench restarts its workers."""
    for name in frappe.get_all(
        actions.ACTION,
        filters={"kind": KIND, "deploy_end": FOLLOWING},
        order_by="executed_at asc",
        pluck="name",
    ):
        try:
            follow_deploy(frappe.get_doc(actions.ACTION, name), now)
            frappe.db.commit()  # each deploy told once; a failure on the next must not undo it - nosemgrep
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"Copilot could not follow the deploy {name}")
    # the same minute's look, so no new scheduled job (and no migrate) is needed
    tell_deploy_watchers(now)


# --- a deploy asked while Press was deploying its bench group (the owner, 9 Dec 2026) -----------

WATCH = "deploy_watch"


def watch(target: str, for_site: str | None, apps) -> dict:
    """What a chat message keeps for a deploy asked while Press was busy (its `action`): which bench
    group to look at, and what the person asked for there."""
    return {
        "type": WATCH,
        "group": target,
        "site": for_site or "",
        "apps": names_of(apps),
    }


def tell_deploy_watchers(now=None):
    """The people who asked for a deploy while Press was deploying its bench group: told once Press
    has finished, with what of theirs still has new code and a button to ask for it; told after
    DEPLOY_FOLLOW_HOURS that Copilot stopped following. Each message is told once, under its row's
    lock, and committed alone."""
    from helpdesk.copilot.assistant import MESSAGE

    now = now or now_datetime()
    rows = frappe.get_all(
        MESSAGE,
        filters={
            "direction": "Out",
            "action": ["like", f'%"type": "{WATCH}"%'],
            "action_status": ["is", "not set"],
            "creation": [">", add_to_date(now, hours=-(DEPLOY_FOLLOW_HOURS + 1))],
        },
        fields=["name", "user", "action", "creation", "ticket"],
        order_by="creation asc",
    )
    looked = {}
    for row in rows:
        try:
            asked = frappe.parse_json(row.action or "{}") or {}
            group = asked.get("group")
            if not group:
                continue
            if group not in looked:
                looked[group] = press.deploy_information(group)
            info = looked[group]
            late = now - get_datetime(row.creation) > timedelta(
                hours=DEPLOY_FOLLOW_HOURS
            )
            if press_busy(info) and not late:
                continue  # still deploying: the next minute looks again
            if frappe.db.get_value(MESSAGE, row.name, "action_status", for_update=True):
                continue  # told by an overlapping run
            reply, status = _watch_end(asked, info, timed_out=press_busy(info))
            frappe.db.set_value(
                MESSAGE,
                row.name,
                {"action_status": status, "result": "\n".join(reply["lines"])[:500]},
                update_modified=False,
            )
            frappe.db.commit()  # kept before they are told, so never told twice - nosemgrep
            from helpdesk.copilot import assistant

            assistant.send(row.user, reply, ticket=row.ticket)
            frappe.db.commit()  # one person at a time - nosemgrep
        except PressError:
            frappe.db.rollback()  # Press could not be asked: the next minute tries again
            looked.pop(group, None)
        except Exception:
            frappe.db.rollback()
            frappe.log_error(
                title=f"Copilot could not tell the deploy watch {row.name}"
            )


def _watch_end(asked: dict, info: dict, timed_out: bool) -> tuple[dict, str]:
    """The card for one person whose deploy waited on Press, and the message's new status."""
    from helpdesk.copilot import assistant

    group, site = asked["group"], asked.get("site") or ""
    if timed_out:
        return (
            assistant.card(
                _("Still deploying: {0}").format(group),
                [
                    _(
                        "Press was still deploying {0} after {1} hours, so I stopped following it."
                    ).format(group, DEPLOY_FOLLOW_HOURS),
                    _(
                        "Look at the bench group in Press, and ask again when it is free."
                    ),
                ],
                tone="warning",
            ),
            "Expired",
        )
    wanted = set(names_of(asked.get("apps")))
    left = [a for a in apps_with_updates(group, info) if not wanted or a in wanted]
    lines = [_("Press has finished the deploy that was running on {0}.").format(group)]
    buttons = []
    if left:
        lines.append(with_points(_("Still new code, not deployed yet:"), left))
        buttons.append(
            assistant.button(
                _("Ask to deploy it"),
                "press_deploy",
                "positive",
                target=site or group,
                apps=left,
            )
        )
    elif site and sites_left_behind(group, {"sites": [site]}, info):
        lines.append(
            _(
                '{0} still runs an older build of {1}. Say "update {0}" to move it to the newest one.'
            ).format(site_label(site), group)
        )
    else:
        lines.append(
            _("No new code is left for {0}: it is deployed.").format(
                ", ".join(sorted(wanted))
            )
            if wanted
            else _("No new code is left to deploy on {0}.").format(group)
        )
    return (
        assistant.card(
            _("Deploy finished: {0}").format(group),
            lines,
            actions=buttons,
            tone="default" if left else "good",
        ),
        "Done",
    )


def follow_deploy(approval, now=None):
    """One look at Press for the deploy: ended, it is told; else the next minute looks again. One
    still running after DEPLOY_FOLLOW_HOURS is told as not known."""
    payload = frappe.parse_json(approval.payload or "{}") or {}
    group = (payload.get("args") or {}).get("name")
    started = get_datetime(approval.executed_at)
    sites = [s for s in (approval.deploy_sites or "").split("\n") if s.strip()]
    try:
        ended = deploy_ended(group, sites, approval.get("deploy_reference"))
    except PressError:
        ended = None  # Press could not be asked this time; the next minute tries again
    if ended:
        return _deploy_told(approval, *ended)
    if (now or now_datetime()) - started > timedelta(hours=DEPLOY_FOLLOW_HOURS):
        return _deploy_told(
            approval,
            NOT_KNOWN,
            _(
                "Press had not finished it after {0} hours, so Copilot stopped following. Look at the bench group {1} in Press."
            ).format(DEPLOY_FOLLOW_HOURS, group),
        )


def deploy_ended(
    group: str, sites: list[str], reference: str | None = None
) -> tuple | None:
    """How the deploy ended, from Press's builds of the group and updates of its sites: (FINISHED
    or FAILED, the words), or None while it runs. Read as the release train reads it
    (helpdesk.copilot.deploy._follow): a failed build ends it at once, since Press then changes no
    site. Only its own build counts (_its_build); while Press can't say which that is, it is
    followed on, never guessed (CodeRabbit, PR #416). Once that build has succeeded, each site's
    first update made after the build ended decides: an earlier deploy's update of the site, or one
    made in Press while it built, comes before that, and a later deploy's after it."""
    from helpdesk.copilot.deploy import SITE_DONE, SITE_FAILED

    build, pipeline, until = _its_build(group, reference)
    if pipeline.get("status") == "Failure":
        # Press's new deploy flow stopped: its checks, its build or the benches. Told before any
        # build: one that failed before building has none, and the group's next build is a later
        # deploy's (CodeRabbit, PR #416)
        return FAILED, _("Press's deploy {0} failed: {1}").format(
            pipeline["name"], _press_link("release-pipeline", pipeline["name"])
        )
    if build.get("status") == "Failure":
        return FAILED, _(
            "Press's build {0} failed, so no site was changed: {1}"
        ).format(build["name"], _press_link("deploy-candidate-build", build["name"]))
    if build.get("status") != "Success":
        return None  # building, or not made yet
    if not sites:
        return FINISHED, _(
            "Finished: Press built the new bench of {0} (no site was moved)."
        ).format(group)
    if not build.get("build_end"):
        # Press has not said when it ended: an update made while it built must not finish it, so
        # it is followed on (Not known after the hours) (CodeRabbit, PR #416)
        return None
    # from the build's end, not when Copilot wrote the start down: a worker slow to write it must
    # not hide this deploy's own update (CodeRabbit, PR #416)
    since = get_datetime(build["build_end"])
    first = {}
    for at in range(0, len(sites), UPDATE_BATCH):
        _first_updates(sites[at : at + UPDATE_BATCH], since, first, until)
    failed = [s for s in sites if (first.get(s) or {}).get("status") in SITE_FAILED]
    if failed:
        return FAILED, _(
            "Press could not update {0} ({1}). Press puts a site back on its old code when its update fails."
        ).format(
            ", ".join(site_label(s) for s in failed),
            ", ".join(sorted({first[s]["status"] for s in failed})),
        )
    if all((first.get(s) or {}).get("status") in SITE_DONE for s in sites):
        return FINISHED, _("Finished: Press updated {0}.").format(
            ", ".join(site_label(s) for s in sites)
        )
    return None


def _first_updates(batch: list[str], since, first: dict, until=None):
    """Each site's first Site Update since `since`, into `first`: Press lists no field that ties an
    update to its build, and a later deploy's update of the site comes after this one's
    (CodeRabbit, PR #416). Only one made before `until` (when the group's next build ended) is
    this deploy's: a site without one then is never decided by that later deploy's update, and
    stays followed. One read for the batch, oldest first; when Press's answer was cut at its
    limit, each site still without one is read alone."""
    fields = ["name", "site", "status", "creation"]
    limit = len(batch) * 5

    def ours(update):
        return not until or get_datetime(update.get("creation")) < until

    rows = press.get_list(
        "Site Update",
        filters={"site": ["in", batch], "creation": [">=", str(since)]},
        fields=fields,
        limit=limit,
        order_by="creation asc",
    )
    for update in rows:
        if ours(update):
            first.setdefault(update.get("site"), update)
    if len(rows) < limit:
        return
    for site in batch:
        if site in first:
            continue
        for update in press.get_list(
            "Site Update",
            filters={"site": site, "creation": [">=", str(since)]},
            fields=fields,
            limit=1,
            order_by="creation asc",
        ):
            if ours(update):
                first[site] = update


BUILD_FIELDS = ["name", "status", "creation", "deploy_candidate", "build_end"]


def _its_build(group: str, reference: str | None) -> tuple[dict, dict, object]:
    """The deploy's own build, its Release Pipeline when Press's answer named one, and when the
    group's next build ended (None: not yet), after which a site update may be that deploy's. The
    build is {} while Press can't say which is its own yet: never the build made nearest the
    start, which may be another deploy's, failed (CodeRabbit, PR #416).

    Press's old deploy flow answers with the build (or the deploy candidate it builds), and that
    build is read by its name. Its new one (Release Pipelines, as on TBO's Press) answers with the
    pipeline, whose build is the group's first made after the pipeline, as Press itself tells a
    pipeline's build; Press refuses a second deploy of a group while a pipeline runs. Nothing is
    read from a window of the group's builds, so neither a start written down late nor a busy
    group's later builds can hide this one (CodeRabbit, PR #416)."""
    if not reference:
        return {}, {}, None
    build = _first_build(group, {"name": reference}) or _first_build(
        group, {"deploy_candidate": reference}
    )
    if build:
        return build, {}, _next_build_end(group, build)
    pipeline = _release_pipeline(reference)
    if not pipeline.get("creation"):
        return {}, pipeline, None
    made = get_datetime(pipeline["creation"])
    first = _first_build(group, {"creation": [">=", str(made)]})
    return first, pipeline, _next_build_end(group, first)


def _first_build(group: str, filters: dict) -> dict:
    """The group's first build (oldest) that matches, or {}."""
    rows = press.get_list(
        "Deploy Candidate Build",
        filters={"group": group, **filters},
        fields=BUILD_FIELDS,
        limit=1,
        order_by="creation asc",
    )
    return next((b for b in rows or [] if b), {})


def _next_build_end(group: str, build: dict):
    """When the group's next deploy's build ended (None: none has): a build made after this one,
    of another deploy candidate (both builds of one candidate are one deploy), that succeeded. A
    failed build changes no site, so it never cuts this deploy's own updates off (a fresh-eyes
    review of PR #416). Asked of Press on its own, the earliest end first, so any number of
    builds between them never hides it (CodeRabbit, PR #416)."""
    if not build.get("creation"):
        return None
    filters = {
        "group": group,
        "status": "Success",
        "creation": [">", str(get_datetime(build["creation"]))],
        "build_end": ["is", "set"],
    }
    if build.get("deploy_candidate"):
        filters["deploy_candidate"] = ["!=", build["deploy_candidate"]]
    rows = press.get_list(
        "Deploy Candidate Build",
        filters=filters,
        fields=["name", "build_end"],
        limit=1,
        order_by="build_end asc",
    )
    ends = [
        get_datetime(b["build_end"]) for b in rows or [] if b and b.get("build_end")
    ]
    return min(ends) if ends else None


def _release_pipeline(name: str) -> dict:
    """Press's Release Pipeline of that name, or {}: Press's answer named a build, or this Press
    does not let Copilot read pipelines (then the deploy is followed until DEPLOY_FOLLOW_HOURS)."""
    try:
        rows = press.get_list(
            "Release Pipeline", {"name": name}, ["name", "status", "creation"], limit=1
        )
    except PressError as e:
        if e.status in NOT_READABLE:
            return {}
        raise  # busy: the next minute asks again
    return next((r for r in rows or [] if r.get("name") == name), {})


def _press_link(doctype_path: str, name: str) -> str:
    """A record's page in Press's desk."""
    from helpdesk.copilot import settings as copilot_settings

    url = (copilot_settings.get_settings().get("press_url") or "").rstrip("/")
    return f"{url}/app/{doctype_path}/{name}"


def _deploy_told(approval, end: str, text: str):
    """The deploy's end on the record, to everyone who asked and the approver, and on the ticket:
    once, even when two runs of the cron overlap (the row is locked and looked at again)."""
    from helpdesk.copilot import assistant

    if (
        frappe.db.get_value(
            actions.ACTION, approval.name, "deploy_end", for_update=True
        )
        != FOLLOWING
    ):
        return
    approval.db_set(
        {
            "deploy_end": end,
            "deploy_ended_at": now_datetime(),
            "execution_log": "\n".join(
                line for line in (approval.execution_log, text) if line
            ),
        },
        update_modified=False,
    )
    # on the ticket before anyone is told: a comment that fails is logged, never a reason to tell
    # everyone again the next minute (CodeRabbit, PR #416)
    _note_on_ticket(approval, text)
    # kept before the first message: a worker stopped while it tells people never leaves the deploy
    # Following, to be told again the next minute (CodeRabbit, PR #416)
    frappe.db.commit()  # runs in the cron - nosemgrep
    for person in dict.fromkeys([*actions.askers(approval), approval.decided_by]):
        if not person:
            continue
        try:
            assistant.send(
                person,
                assistant.text_card(
                    _("{0}: {1}").format(approval.title, text),
                    "good" if end == FINISHED else "warning",
                ),
                action_approval=approval.name,
                ticket=approval.ticket,
            )
        except Exception:
            frappe.log_error(
                title=f"Copilot could not tell the end of the deploy {approval.name}"
            )


def job_type_filter(job):
    """The Agent Job type filter for an action: one name, or any of several (an update is Press's
    "Update Site Pull" or "Update Site Migrate")."""
    return ["in", list(job)] if isinstance(job, (list, tuple)) else job


def latest_job(rule: dict, target: str) -> dict | None:
    """The newest job of the action's type on the target, read once."""
    key = rule["target"] if rule["target"] in ("site", "bench") else "site"
    try:
        rows = press.get_list(
            "Agent Job",
            {key: target, "job_type": job_type_filter(rule["job"])},
            ["name", "status", "creation", "start", "end", "duration"],
            limit=1,
        )
    except PressError:
        return None
    return rows[0] if rows else None


def follow(rule: dict, target: str) -> dict | None:
    """The newest job of the action's type on the target, watched until it ends or the time is up."""
    key = rule["target"] if rule["target"] in ("site", "bench") else "site"
    deadline = time.monotonic() + FOLLOW_SECONDS
    latest = None
    while True:
        try:
            rows = press.get_list(
                "Agent Job",
                {key: target, "job_type": job_type_filter(rule["job"])},
                ["name", "status", "creation", "start", "end", "duration"],
                limit=1,
            )
        except PressError:
            rows = []
        latest = rows[0] if rows else latest
        if (
            latest
            and latest.get("status") in ("Success", "Failure")
            or time.monotonic() >= deadline
        ):
            return latest
        time.sleep(FOLLOW_EVERY)


def outcome_text(action: str, target: str, followed: dict | None, result=None) -> str:
    target = site_label(target)
    if followed:
        status = followed.get("status") or "Pending"
        duration = followed.get("duration")
        return _("{0} on {1}: job {2} {3}{4}").format(
            action.replace("_", " "),
            target,
            followed.get("name"),
            status.lower(),
            f" ({duration})" if duration and status in ("Success", "Failure") else "",
        )
    if result not in (None, "", {}, []):
        return _("{0} on {1}: Press accepted it ({2}).").format(
            action.replace("_", " "), target, str(result)[:120]
        )
    return _("{0} on {1}: Press accepted it.").format(action.replace("_", " "), target)
