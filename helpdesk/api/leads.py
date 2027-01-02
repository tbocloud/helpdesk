"""The Leads page: sales leads read and written live in ERPNext on the CRM site, as the
signed-in person (docs/leads.md). Thin proxies to `tbo_smart.api.hub_leads`; the CRM
site decides what each person may see and do, and the API key never leaves the hub."""

import json
import re
from datetime import datetime

import frappe
from frappe import _
from frappe.utils import (
    add_days,
    add_months,
    cint,
    convert_utc_to_timezone,
    get_datetime,
    get_datetime_in_timezone,
    get_first_day,
    get_last_day,
    getdate,
    today,
    validate_email_address,
)

from helpdesk import lead_export, lead_mirror_read, whatsapp_outreach
from helpdesk.api import pending_calls
from helpdesk.company_roles import require as require_company
from helpdesk.company_roles import ticked
from helpdesk.content_team import is_sales_bd_role, only_sales_team
from helpdesk.divisions import (
    active_division,
    company_people,
    erp_time_zone,
    is_division_sales_user,
)
from helpdesk.integrations.crm.customers import add_to_helpdesk
from helpdesk.integrations.crm.leads import (
    LeadsError,
    LeadsNotDeployedError,
    LeadsUnavailableError,
    call,
    call_if_deployed,
    download,
    require_leads,
)
from helpdesk.sales_team import salespeople
from helpdesk.utils import only_active

VIEWS = ("all", "mine", "call_today", "follow_up", "called")
# what the hub's copy of the leads can answer while the ERP site is away (docs/lead-mirror.md)
COPY_VIEWS = ("all", "mine")
COPY_PARAMS = {
    "view",
    "mine",
    "search",
    "start",
    "page_length",
    # the copy answers without the stage cards' counts, so the page leaves them out
    "stage_counts",
    *lead_mirror_read.FILTER_COLUMNS,
}
# when a lead's earliest open follow-up is due: the Follow-up view's cards
DUE_BUCKETS = ("overdue", "today", "tomorrow", "week", "later")
# the tabs with a Follow-up due date filter
DUE_DAYS_VIEWS = ("follow_up", "mine")
PERIODS = ("today", "yesterday", "week", "month", "quarter", "custom")
# a day is a custom range of that one day on the ERP site, which an older TBO Smart reads too
DAYS_AGO = {"today": 0, "yesterday": 1}
# the Business overview's periods: the financial year starts on 1 April (India)
BUSINESS_PERIODS = ("month", "last_month", "quarter", "fy", "custom")
FY_START_MONTH = 4
MESSAGE_CHANNELS = ("whatsapp", "email")
PROPOSAL_SENT = "Proposal Sent"
FOLLOW_UP_REQUIRED = "Follow-up Required"
CLOSED_LOST = "Closed – Lost"
# moving a lead here needs a note that describes what happened, so whoever picks the lead up
# next can read it (docs/leads.md, Notes on a stage move; leads.ts has the same stages)
STAGES_NEEDING_NOTE = (
    "Contacted",
    "First Meeting Completed",
    "Second Meeting Completed",
    "Third Meeting Completed",
    "Positive / Interested",
    FOLLOW_UP_REQUIRED,
    "On Hold",
    CLOSED_LOST,
)
STAGE_NOTE_MIN_WORDS = 5
# the lead categories a bulk edit may set; with nothing else it is bulk_set_lead_category
CATEGORY_KEYS = ("industry", "state", "district", "org_size", "product")
# the most leads the ERP site writes in one bulk call
ERP_BULK_MAX = 500
# the call batch outcomes; an ERP site before them also takes the first two below, which
# TBO Smart still reads as Not answered
CALL_OUTCOMES = (
    "Connected",
    "Not answered",
    "Busy",
    "Call back",
    "Not interested",
    "Wrong number",
    "No answer",
    "Voicemail",
)
CALL_RESULTS = CALL_OUTCOMES[:6]
# how the ERP site sorted a lead's last email reply (TBO Smart, docs/prospecting.md Phase 2)
REPLY_CLASSES = (
    "Interested",
    "Question",
    "Objection",
    "Not now",
    "Not interested",
    "Unsubscribe",
    "Out of office",
    "New reply",
)
TELEPHONY = "tbo_smart.api.telephony"
# what the recording player may be handed back
AUDIO_TYPES = ("audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/ogg")
# what a lead photo may be handed back as: the ERP site only stores these
PHOTO_TYPES = ("image/jpeg", "image/png", "image/webp")
# a photo or a file is at most 10 MB on the ERP site; as base64 a third more
MAX_PHOTO_BASE64 = 14 * 1024 * 1024
# what a lead's file may open as in the browser; anything else is only saved, so a file
# attached on the ERP desk (HTML, SVG) never runs as this site's page
FILE_INLINE_TYPES = (*PHOTO_TYPES, "application/pdf")
PHOTO_METHOD = "helpdesk.api.leads.lead_photo"
PHOTO_CACHE = "private, max-age=3600"
MAX_PAGE = 100
# the hub and the ERP site share one worker pool on Frappe Cloud, so a read that was just
# answered is kept per person for a short while instead of asked again (docs/leads.md)
CACHE_PREFIX = "hd_leads"
READ_TTL = 60
OPTIONS_TTL = 600
# a lead with no department, or a department without its own setting, goes quiet after this
DEFAULT_STALE_DAYS = 3


def is_bd() -> bool:
    """The signed-in person is a BD: a Sales Employee who is no manager and heads no
    department. They call the leads that come to them and see nothing of the team's, so
    nobody else's lead is ever theirs to call (docs/leads.md, "BD view"). When the ERP site
    can't say whether they head a department they are treated as a BD."""
    if not is_sales_bd_role():
        return False
    try:
        departments = read_options(0).get("departments") or []
    except LeadsError:
        frappe.clear_last_message()
        return True
    return not any(d.get("is_head") for d in departments)


def refuse_bd(*pages: str) -> None:
    """For the screens that show the team's figures and the tools for managers, unless the
    company role ticks one of `pages`: the ERP site still keeps the figures to the leads
    they may see."""
    if not ticked(*pages) and is_bd():
        frappe.throw(
            _("This is for managers. Use Today's calls and My leads."),
            frappe.PermissionError,
        )


def refuse_team(*pages: str) -> None:
    """For the team's figures (Overview, Business, the team dashboard): not for a BD, nor a
    Division Sales User, who works their own and allocated leads (docs/companies.md), unless
    the company role ticks one of `pages`."""
    refuse_bd(*pages)
    if not ticked(*pages) and is_division_sales_user():
        frappe.throw(
            _("This is for managers. Use your leads."),
            frappe.PermissionError,
        )


def cached_read(part: str, params: dict, ttl: int, fresh, read, keep=bool):
    """`read()`'s answer, from the signed-in person's cache while it is fresh enough.
    `fresh` skips the cache and renews it. A failed read caches nothing, nor does an
    answer `keep` refuses (an ERP site that doesn't have the part yet)."""
    if not cint(fresh):
        hit = cached(part, params)
        if hit is not None:
            return hit
    result = read()
    if keep(result):
        frappe.cache.set_value(cache_key(part, params), result, expires_in_sec=ttl)
    return result


def cached(part: str, params: dict):
    """What `cached_read` holds for these, or None."""
    return frappe.cache.get_value(cache_key(part, params), expires=True)


def cache_key(part: str, params: dict) -> str:
    # per company too: the overview and reports a page asks for follow the active one
    division = active_division() or ""
    return f"{CACHE_PREFIX}:{frappe.session.user}:{division}:{part}:{json.dumps(params, sort_keys=True)}"


def clear_cached_reads() -> None:
    """After a lead or proposal changes: the signed-in person's cached figures go, so
    their next Overview is read again. Other people's age out within `READ_TTL`."""
    frappe.cache.delete_keys(f"{CACHE_PREFIX}:{frappe.session.user}:")


@frappe.whitelist()
def get_options(fresh: int | str = 0) -> dict:
    """Stages, sources, segments, territories and industries for the pickers, `owners`
    (everyone with a sales role on the ERP site, to name a lead's owner) and `salespeople`
    (those of the active company's sales team, for the pickers), and whether the ERP site
    has the Daily report and can log a call made outside MyOperator (`has_daily_report`,
    `can_log_call`: both came with the same TBO Smart).
    """
    require_leads()
    options = read_options(fresh)
    deployed = report_deployed()
    return {
        **options,
        "salespeople": salespeople(
            [{**row, "user": row.get("email")} for row in options.get("owners") or []]
        ),
        "can_log_call": deployed,
        "has_daily_report": deployed,
        # a BD gets Today's calls, My leads and Follow-up only
        "is_bd": is_bd(),
    }


def read_options(fresh: int | str = 0) -> dict:
    return cached_read(
        "options", {}, OPTIONS_TTL, fresh, lambda: call("get_options") or {}
    )


@frappe.whitelist()
def list_leads(
    search: str | None = None,
    stage: str | None = None,
    owner: str | None = None,
    segment: str | None = None,
    view: str = "all",
    start: int | str = 0,
    page_length: int | str = 20,
    source: str | None = None,
    temperature: str | None = None,
    metric: str | None = None,
    period: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    department: str | None = None,
    industry: list | str | None = None,
    state: list | str | None = None,
    district: list | str | None = None,
    org_size: list | str | None = None,
    last_call_result: list | str | None = None,
    last_reply_class: list | str | None = None,
    product: list | str | None = None,
    # the page sends null while the Created by filter is off
    created_by_me: bool | int | str | None = None,
    due: str | None = None,
    due_from: str | None = None,
    due_to: str | None = None,
    stage_counts: int | str | None = 0,
    # the leads handed over from another department (a manager's list)
    handed_over: bool | int | str | None = None,
    assigned_to: str | None = None,
) -> dict:
    """A page of leads. With `stage_counts` the ERP site also counts the list per stage, its
    stage filter left out ({stage_counts: {stage: leads}}; missing from an older TBO Smart). `view` called lists the leads called at least once, last called first
    (`from_date` and `to_date` without a `metric` keep those last called in those days);
    `created_by_me` keeps the leads the person created, whoever owns them now. `due` (Follow-up only) keeps the leads whose earliest open
    follow-up is overdue, today, tomorrow, in the week after (`week`) or `later`. `due_from` and
    `due_to` (Follow-up and Mine only; either may be left out) keep the leads whose earliest open
    follow-up falls in those days, earliest first; on Follow-up they take the place of `due`. `industry`, `state`, `district`, `org_size`, `product`, `last_call_result`
    (the outcome of the lead's last call) and `last_reply_class` (how its last email reply
    was sorted) each take one value or a list (any of them); a
    list goes to the ERP site as JSON. `metric` with its period keeps the leads one number of the
    Overview counts (the ERP site picks them). `department` keeps one lead department's
    leads; the ERP site still shows only what the person may see. `assigned_to` keeps the leads
    with an open assignment or follow-up of that person, whoever owns them (a BD's: among
    their own leads)."""
    require_leads()
    if view not in VIEWS:
        frappe.throw(_("Pick All, Mine, Call today, Follow-up or Called."))
    if due and due not in DUE_BUCKETS:
        frappe.throw(_("Pick when the follow-ups are due."))
    # only the tabs that show the dates, read before a BD's All becomes Mine
    due_days = follow_up_days(due_from, due_to) if view in DUE_DAYS_VIEWS else {}
    mine = False
    if is_bd():
        # another BD may be calling the same lead: every list of a BD is the leads they own,
        # created or are assigned, Follow-up included (the ERP site picks them)
        view = "mine" if view == "all" else view
        mine, owner = True, None
    if period:
        check_period(period, from_date, to_date, dates_required=bool(metric))
    when = {"period": None, "from_date": None, "to_date": None}
    if metric:
        when = {
            "period": period or None,
            "from_date": from_date or None,
            "to_date": to_date or None,
        }
        if period in DAYS_AGO:
            when = erp_period(period, from_date, to_date)
    elif view == "called":
        when = {
            "period": None,
            "from_date": from_date or None,
            "to_date": to_date or None,
        }
    params = dict(
        search=(search or "").strip() or None,
        stage=stage or None,
        owner=owner or None,
        segment=segment or None,
        source=source or None,
        temperature=temperature or None,
        department=department or None,
        metric=metric or None,
        **category_params(
            industry=industry,
            state=state,
            district=district,
            org_size=org_size,
            product=product,
            last_call_result=check_call_results(last_call_result),
            last_reply_class=check_reply_classes(last_reply_class),
        ),
        **when,
        view=view,
        mine=1 if mine else None,
        created_by_me=1 if cint(created_by_me) else None,
        **({"due": due} if due and view == "follow_up" and not due_days else {}),
        **due_days,
        # cint: a malformed number is 0, never a server error
        start=max(cint(start), 0),
        page_length=min(max(cint(page_length) or 20, 1), MAX_PAGE),
        stage_counts=1 if cint(stage_counts) else None,
        handed_over=1 if cint(handed_over) else None,
        assigned_to=assigned_to or None,
    )
    result = read_or_copy(
        lambda: call("list_leads", **params), lambda: list_from_copy(params)
    )
    return result or {"rows": [], "total": 0}


# the list's own parameters an export takes: everything but the page and the stage counts
EXPORT_PARAMS = (
    "search",
    "stage",
    "owner",
    "segment",
    "view",
    "source",
    "temperature",
    "metric",
    "period",
    "from_date",
    "to_date",
    "department",
    "industry",
    "state",
    "district",
    "org_size",
    "last_call_result",
    "last_reply_class",
    "product",
    "created_by_me",
    "due",
    "due_from",
    "due_to",
    "handed_over",
    "assigned_to",
)


@frappe.whitelist()
def export_leads(**params) -> None:
    """The list under its tab, filters and search as an Excel workbook (docs/leads.md,
    Export), for everyone who can open Leads. Read through `list_leads`, so it holds exactly
    the leads the list does."""
    asked = {key: params.get(key) for key in EXPORT_PARAMS if key in params}
    rows = lead_export.collect(
        lambda start, page_length: list_leads(
            **asked, start=start, page_length=page_length
        )
    )
    lead_export.send_xlsx(rows)


# what Select all hands the list for each lead: enough to tick it and to mail it
PICK_FIELDS = ("name", "lead_name", "company_name", "email_id")


@frappe.whitelist()
def pick_all_leads(**params) -> list[dict]:
    """Every lead of the list under its tab, filters and search, for the list's Select all
    across pages (docs/leads.md, Send mail). Read like Export, so it is exactly the leads
    the list holds, and refused the same way above lead_export.MAX_ROWS."""
    asked = {key: params.get(key) for key in EXPORT_PARAMS if key in params}
    rows = lead_export.collect(
        lambda start, page_length: list_leads(
            **asked, start=start, page_length=page_length
        )
    )
    return [{key: row.get(key) for key in PICK_FIELDS} for row in rows]


def read_or_copy(read, copy):
    """`read` from the ERP site; when it can't be used right now and the hub's copy of the
    leads is ready, `copy` instead (docs/lead-mirror.md, phase 2a). The ERP's error stands
    when the copy has no answer either (`copy` returns None). The copy has no company, so
    someone working in one (an active company) never falls back to it."""
    try:
        return read()
    except LeadsUnavailableError as error:
        if (
            isinstance(error, LeadsNotDeployedError)
            or not lead_mirror_read.ready()
            # the copy has no company: someone working in one would see the others'
            or active_division()
        ):
            raise
        answer = copy()
        if answer is None:
            raise
        # frappe.throw queued the ERP's error for a toast; the page says it its own way
        frappe.clear_last_message()
        return answer


def list_from_copy(params: dict) -> dict | None:
    """The Leads list from the hub's copy: All and Mine, with the search and the filters the
    copy has columns for. None for anything else (a tab or filter only the ERP can work out),
    so the person is told the ERP is away instead of shown a wrong list."""
    asked = {key for key, value in params.items() if value not in (None, "")}
    if params["view"] not in COPY_VIEWS or asked - COPY_PARAMS:
        return None
    return lead_mirror_read.list_copy(
        frappe.session.user,
        search=params["search"],
        mine=params["view"] == "mine" or bool(params["mine"]),
        start=params["start"],
        page_length=params["page_length"],
        **{key: params.get(key) for key in lead_mirror_read.FILTER_COLUMNS},
    )


@frappe.whitelist()
def get_follow_up_counts(owner: str | None = None, fresh: int | str = 0) -> dict:
    """The Follow-up view's cards: {overdue, today, tomorrow, week, later}, the leads whose
    earliest open follow-up is due then (a BD's own, created or assigned; else `owner`'s, or all they
    see). `available` is false while the ERP site's TBO Smart is older than this."""
    require_leads()
    params = {"mine": 1} if is_bd() else {"owner": owner or None}
    result = cached_read(
        "follow_up_counts",
        params,
        READ_TTL,
        fresh,
        lambda: call_if_deployed("get_follow_up_counts", **params),
        keep=lambda answer: answer is not None,
    )
    return {**result, "available": True} if result is not None else {"available": False}


@frappe.whitelist()
def get_lead_calendar(
    from_date: str,
    to_date: str,
    mine: int | str = 0,
    owner: str | None = None,
    fresh: int | str = 0,
) -> dict:
    """The lead calendar: the follow-ups (each lead's earliest open follow-up day) and the
    meetings from `from_date` to `to_date` (at most 62 days), of the leads the person may
    see; a BD sees their own, others theirs with `mine`, or `owner`'s. {available,
    follow_ups, meetings}, `available` false while the ERP site's TBO Smart is older."""
    require_leads()
    params = {
        "from_date": from_date,
        "to_date": to_date,
        "mine": 1 if is_bd() or cint(mine) else 0,
        "owner": None if is_bd() else (owner or None),
    }
    result = cached_read(
        "lead_calendar",
        params,
        READ_TTL,
        fresh,
        lambda: call_if_deployed("get_lead_calendar", **params),
        keep=lambda answer: answer is not None,
    )
    if result is None:
        return {"available": False, "follow_ups": [], "meetings": []}
    return {**result, "available": True}


def check_call_results(value) -> list[str]:
    results = as_list(value)
    if bad := [result for result in results if result not in CALL_RESULTS]:
        frappe.throw(_("{0} is not a call result.").format(", ".join(bad)))
    return results


def check_reply_classes(value) -> list[str]:
    classes = as_list(value)
    if bad := [name for name in classes if name not in REPLY_CLASSES]:
        frappe.throw(_("{0} is not a reply class.").format(", ".join(bad)))
    return classes


def category_params(**filters) -> dict:
    """The category filters as the ERP site takes them: a JSON list, or None for no filter."""
    return {
        key: json.dumps(values) if (values := as_list(value)) else None
        for key, value in filters.items()
    }


def as_list(value) -> list[str]:
    """One value, a list or a JSON list, as a list of non-empty strings."""
    if isinstance(value, str) and value.strip().startswith("["):
        value = frappe.parse_json(value)
    if not isinstance(value, list):
        value = [value]
    return [text for item in value if (text := str(item or "").strip())]


@frappe.whitelist()
def get_overview(
    period: str = "month",
    from_date: str | None = None,
    to_date: str | None = None,
    owner: str | None = None,
    fresh: int | str = 0,
) -> dict:
    """The Overview: the pipeline, the funnel and the period's figures for the
    leads the signed-in person may see (theirs, their team's or everyone's)."""
    require_leads()
    refuse_team("leads-overview")
    check_period(period, from_date, to_date)
    return read_overview(period, from_date, to_date, owner, fresh)


def read_overview(
    period,
    from_date,
    to_date,
    owner,
    fresh,
    source=None,
    department=None,
    stages_on=None,
) -> dict:
    """The ERP site's overview. `stages_on` (a date) asks for the stages as the leads stood at
    the end of that day; the answer's `stages_on` says whether the site could (an older TBO
    Smart drops it and counts them now)."""
    when = erp_period(period, from_date, to_date)
    narrow = narrowing(source, department)
    # sent only when asked, as source and department are
    on = {"stages_on": stages_on} if stages_on else {}
    return cached_read(
        "overview",
        {**when, "owner": owner or None, **narrow, **on},
        READ_TTL,
        fresh,
        lambda: applied(
            call("get_overview", **when, owner=owner or None, **narrow, **on) or {},
            narrow,
        ),
    )


def narrowing(source: str | None, department: str | None) -> dict:
    """The lead source and lead department the ERP site's figures keep to, only those picked:
    a TBO Smart older than these refuses an argument it doesn't know."""
    return {
        key: value
        for key, value in (("source", source), ("department", department))
        if value
    }


def applied(answer, narrow: dict):
    """`answer`, once the ERP site says it kept to the source and department asked for. An
    older TBO Smart drops arguments it doesn't know and answers with everyone's figures, so
    those are refused rather than shown as if they were narrowed."""
    if narrow and answer is not None:
        said = answer.get("narrowed") or {}
        if any(said.get(key) != value for key, value in narrow.items()):
            raise LeadsUnavailableError(
                _(
                    "The ERP site can't narrow these figures by department or source yet. Update TBO Smart there, or clear the filter."
                )
            )
    return answer


@frappe.whitelist()
def get_lead_intake(fresh: int | str = 0) -> dict:
    """New leads each salesperson took today and yesterday (imports left out), with the
    daily target from HD CRM Settings (0: none). `available` is false while the ERP
    site's TBO Smart is older than this, so the page leaves the strip out."""
    require_leads()
    refuse_team("leads-overview", "sales-team-dashboard")
    return read_lead_intake(fresh)


def read_erp_intake(fresh) -> dict | None:
    """The ERP site's intake for yesterday and today, uncut: its `people` are the enabled
    Sales Users the signed-in person may see. None while the ERP site is older than this."""
    day = getdate(today())
    return cached_read(
        "intake",
        {"day": str(day)},
        READ_TTL,
        fresh,
        lambda: call_if_deployed(
            "get_lead_intake", from_date=str(add_days(day, -1)), to_date=str(day)
        ),
        # None: an older ERP site, asked again next time so a deploy shows at once
        keep=lambda answer: answer is not None,
    )


def read_lead_intake(fresh) -> dict:
    result = read_erp_intake(fresh)
    if result is None:
        return {"available": False}
    # the target is the hub's own setting, so it is read live
    target = frappe.db.get_single_value("HD CRM Settings", "daily_lead_target")
    # the ERP site lists everyone with a sales role; the strip is the sales team only, and
    # each day's total is the sum of the rows shown so the numbers match the chips
    people, team_empty = only_sales_team(result.get("people") or [])
    team = {p.get("user") for p in people}
    # listed with no new lead only in their own company; whoever took one there is counted
    people = company_people(people)
    days = []
    for day in result.get("days") or []:
        rows = [r for r in day.get("by_owner") or [] if r.get("user") in team]
        days.append(
            {**day, "by_owner": rows, "total": sum(cint(r.get("count")) for r in rows)}
        )
    return {
        **result,
        "days": days,
        "people": people,
        "team_empty": team_empty,
        "available": True,
        "target": max(cint(target), 0),
    }


@frappe.whitelist()
def get_proposal_money(
    period: str = "month",
    from_date: str | None = None,
    to_date: str | None = None,
    owner: str | None = None,
    fresh: int | str = 0,
) -> dict:
    """The Overview's "Proposals & money": proposals sent, won, advances received in the
    period, and every payment split still to come in. `available` is false while the
    ERP site's TBO Smart is older than this."""
    require_leads()
    refuse_team("leads-overview", "sales-team-dashboard")
    check_period(period, from_date, to_date)
    return read_proposal_money(period, from_date, to_date, owner, fresh)


def read_proposal_money(period, from_date, to_date, owner, fresh) -> dict:
    when = erp_period(period, from_date, to_date)
    result = cached_read(
        "money",
        {**when, "owner": owner or None},
        READ_TTL,
        fresh,
        lambda: call_if_deployed("get_proposal_money", **when, owner=owner or None),
        keep=lambda answer: answer is not None,
    )
    return {**result, "available": True} if result is not None else {"available": False}


@frappe.whitelist()
def get_business_overview(
    period: str = "month",
    from_date: str | None = None,
    to_date: str | None = None,
    department: str | None = None,
    include_profit: int | str = 0,
    fresh: int | str = 0,
) -> dict:
    """The management-only Business overview (docs/leads.md): company-wide pipeline,
    proposals, onboardings and revenue. Who may see it is decided on the ERP site
    (System Manager or its TBO Management role) and nowhere else: a refusal there is a
    403 here. `available` is false while the ERP site's TBO Smart is older than this."""
    require_leads()
    refuse_team("leads-business")
    start, end = business_range(period, from_date, to_date)
    params = {
        "from_date": str(start),
        "to_date": str(end),
        "department": department or None,
        "include_profit": 1 if cint(include_profit) else 0,
    }
    result = cached_read(
        "business",
        params,
        READ_TTL,
        fresh,
        lambda: call_if_deployed(
            "get_business_overview",
            permission_message=_("Only management can see the Business overview."),
            **params,
        ),
        keep=lambda answer: answer is not None,
    )
    return (
        {**result, "available": True, "period": period}
        if result is not None
        else {"available": False}
    )


def business_range(period: str, from_date: str | None, to_date: str | None) -> tuple:
    """(from, to) of this month, last month, this quarter or financial year to date, or
    the dates picked."""
    if period not in BUSINESS_PERIODS:
        frappe.throw(
            _("Pick this month, last month, this quarter, this year or your own dates.")
        )
    now = getdate(today())
    if period == "custom":
        if not (from_date and to_date):
            frappe.throw(_("Pick both dates for your own period."))
        start, end = getdate(from_date), getdate(to_date)
        if end < start:
            frappe.throw(_("The to date is before the from date."))
        return start, end
    if period == "month":
        return getdate(get_first_day(now)), now
    if period == "last_month":
        first = getdate(add_months(get_first_day(now), -1))
        return first, getdate(get_last_day(first))
    if period == "quarter":
        return getdate(f"{now.year}-{3 * ((now.month - 1) // 3) + 1:02d}-01"), now
    year = now.year if now.month >= FY_START_MONTH else now.year - 1
    return getdate(f"{year}-{FY_START_MONTH:02d}-01"), now


def read_lead_analysis(
    period, from_date, to_date, owner, fresh, source=None, department=None
) -> dict:
    """The Overview's Calling performance and Lead quality. `available` is false while
    the ERP site's TBO Smart is older than this."""
    when = erp_period(period, from_date, to_date)
    narrow = narrowing(source, department)
    result = cached_read(
        "analysis",
        {**when, "owner": owner or None, **narrow},
        READ_TTL,
        fresh,
        lambda: applied(
            call_if_deployed(
                "get_lead_analysis", **when, owner=owner or None, **narrow
            ),
            narrow,
        ),
        keep=lambda answer: answer is not None,
    )
    return {**result, "available": True} if result is not None else {"available": False}


@frappe.whitelist()
def get_overview_page(
    period: str = "month",
    from_date: str | None = None,
    to_date: str | None = None,
    owner: str | None = None,
    fresh: int | str = 0,
) -> dict:
    """Everything the Overview shows, in one request: `overview`, `money`, `intake` and
    `analysis`. The ERP site shares the hub's worker pool, so the reads go one after
    another here instead of as parallel requests that wait on each other. The last three
    are optional: one that fails leaves the overview whole and says why in `errors`."""
    require_leads()
    refuse_team("leads-overview")
    check_period(period, from_date, to_date)
    overview = read_overview(period, from_date, to_date, owner, fresh)
    page = {
        # `people` is the page's picker: the active company's salespeople
        "overview": {
            **overview,
            "people": salespeople(overview.get("people") or [], keep=(owner,)),
        },
        "money": None,
        "intake": None,
        "analysis": None,
        "errors": {},
    }
    for part, read in (
        (
            "money",
            lambda: read_proposal_money(period, from_date, to_date, owner, fresh),
        ),
        ("intake", lambda: read_lead_intake(fresh)),
        (
            "analysis",
            lambda: read_lead_analysis(period, from_date, to_date, owner, fresh),
        ),
    ):
        try:
            page[part] = read()
        except LeadsError as e:
            # frappe.throw queued the message for a toast; the page shows it in place
            frappe.clear_last_message()
            page["errors"][part] = str(e)
    return page


@frappe.whitelist()
def get_daily_report(
    date: str | None = None, owner: str | None = None, fresh: int | str = 0
) -> dict:
    """The Daily Sales Performance Report for one day (default today): one row per
    salesperson the signed-in person may see, or just `owner`. The hub adds the targets,
    each person's pace against them and the text to paste into WhatsApp. `available` is
    false while the ERP site's TBO Smart is older than this, so the tab stays out."""
    from helpdesk.daily_sales_report import prepare

    require_leads()
    refuse_bd("leads-overview")
    day = getdate(date) if date else getdate(today())
    result = cached_read(
        "daily_report",
        {"date": str(day), "owner": owner or None},
        READ_TTL,
        fresh,
        lambda: call_if_deployed(
            "get_daily_report", date=str(day), owner=owner or None
        ),
        keep=lambda answer: answer is not None,
    )
    if result is None:
        return {"available": False}
    report = prepare(result, owner=owner)
    # whom the page's picker offers; the report itself keeps the day of someone who left
    pickable = [
        {"user": p["user"], "full_name": p.get("full_name")}
        for p in only_active(report["people"], keep=(owner,))
    ]
    return {**report, "pickable": pickable, "available": True}


def report_deployed() -> bool:
    """Whether the ERP site has the daily report and `log_call`, which ship together. Asked
    through the signed-in person's own report, remembered for ten minutes once it is
    there; any failure is "not now", never an error on the lead page."""
    require_leads()
    day = str(getdate(today()))
    try:
        return bool(
            cached_read(
                "report_deployed",
                {},
                OPTIONS_TTL,
                0,
                lambda: call_if_deployed(
                    "get_daily_report", date=day, owner=frappe.session.user
                )
                is not None,
            )
        )
    except LeadsError:
        frappe.clear_last_message()
        return False


def erp_wall_time(value: str) -> str:
    """A call back time as the ERP site takes it: its own clock time (`erp_time_zone`, one
    clock for every company). The browser sends the moment with its offset
    (a salesperson in Riyadh and the hub in India are hours apart); a time without one is
    already the ERP's clock time. It must be in the future there."""
    zone = erp_time_zone()
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        moment = get_datetime(value)
    if moment.tzinfo:
        moment = convert_utc_to_timezone(moment, zone)
    wall = moment.replace(tzinfo=None, second=0, microsecond=0)
    if wall < get_datetime_in_timezone(zone).replace(
        tzinfo=None, second=0, microsecond=0
    ):
        frappe.throw(_("The call back time has to be in the future."))
    return wall.strftime("%Y-%m-%d %H:%M:%S")


@frappe.whitelist(methods=["POST"])
def log_call(
    lead: str,
    outcome: str,
    note: str | None = None,
    callback_at: str | None = None,
    number: str | None = None,
) -> dict:
    """A call made outside MyOperator, logged on the lead as the signed-in person; it
    counts in today's report, so their cached reads go. The ERP site also sets the
    lead's last call result and moves its stage (`stage` in the answer). Call back needs
    `callback_at`, the follow-up. `number` is the lead's number that was called (default:
    its main number); a Wrong number marks that number, and the lead only when none is
    left."""
    require_leads()
    if outcome not in CALL_OUTCOMES:
        frappe.throw(
            _(
                "Pick Connected, Not answered, Busy, Call back, Not interested or Wrong number."
            )
        )
    callback_at = (callback_at or "").strip() or None
    if outcome == "Call back":
        if not callback_at:
            frappe.throw(_("Say when to call back."))
        callback_at = erp_wall_time(callback_at)
    logged = call_if_deployed(
        "log_call",
        post=True,
        lead=lead,
        outcome=outcome,
        note=(note or "").strip() or None,
        callback_at=callback_at,
        number=(number or "").strip() or None,
    )
    if logged is None:
        frappe.throw(
            _("The ERP site can't log calls yet. It needs the latest TBO Smart."),
            LeadsUnavailableError,
        )
    clear_cached_reads()
    pending_calls.resolve(lead=lead)
    return logged


def check_period(
    period: str,
    from_date: str | None,
    to_date: str | None,
    dates_required: bool = True,
) -> None:
    if period not in PERIODS:
        frappe.throw(
            _("Pick today, yesterday, a week, a month, a quarter or your own dates.")
        )
    if dates_required and period == "custom" and not (from_date and to_date):
        frappe.throw(_("Pick both dates for your own period."))


def follow_up_days(due_from: str | None, due_to: str | None) -> dict:
    """The follow-up days as the ERP site takes them, only the sides given (an older ERP site
    without them still answers while the filter is off)."""
    days = {
        key: str(getdate(value))
        for key, value in (("due_from", due_from), ("due_to", due_to))
        if value
    }
    if len(days) == 2 and days["due_to"] < days["due_from"]:
        frappe.throw(_("The follow-up end date is before the start date."))
    return days


def erp_period(period: str, from_date: str | None, to_date: str | None) -> dict:
    """The period as the ERP site takes it: today and yesterday as a one-day custom range;
    dates only for a custom period."""
    if period in DAYS_AGO:
        day = str(add_days(getdate(today()), -DAYS_AGO[period]))
        return {"period": "custom", "from_date": day, "to_date": day}
    custom = period == "custom"
    return {
        "period": period,
        "from_date": from_date if custom else None,
        "to_date": to_date if custom else None,
    }


@frappe.whitelist()
def get_lead(name: str) -> dict:
    """The lead, its timeline, its quotations and the stages it may move to."""
    require_leads()
    detail = (
        read_or_copy(
            lambda: call("get_lead", name=name),
            lambda: lead_mirror_read.lead_copy(frappe.session.user, name),
        )
        or {}
    )
    lead = detail.get("lead", {})
    user = frappe.session.user
    theirs = lead.get("assigned_to_me") or user in (
        lead.get("lead_owner"),
        lead.get("created_by"),
    )
    if not theirs and is_bd():
        # the ERP site also opens a lead whose assignment to them is closed, or their team's;
        # a BD opens what My leads lists (one they only created is read only there)
        frappe.throw(
            _("This lead is someone else's. You can open only your own leads."),
            frappe.PermissionError,
        )
    if detail.get("documents") and lead.get("tbo_department"):
        detail["documents"] = apply_department_documents(
            name, detail["documents"], lead["tbo_department"]
        )
    return add_whatsapp_box(add_hub_customer(add_contacts(detail)))


# --- the Documents box per lead department -----------------------------------------------
# On the ERP site, each TBO Lead Department has a "Lead Stages" table (lead_stages): rows of
# Department Lead Stage, each a Lead Stage (the box's name) and Show as (the TBO Proposal
# type the box makes). A department without rows keeps the standard box.

# what a row may be shown as: each is a TBO Proposal type on the ERP site
PLAN_DOCUMENT_TYPES = (
    "Proposal",
    "Quotation",
    "Work Order",
    "BRD",
    "SRS",
    "Implementation Plan",
)
# always last, and without any action, while a department's table is in use
DELIVERY_DOCUMENT_TYPES = ("Project", "UAT")
LEAD_DEPARTMENT_DOCTYPE = "TBO Lead Department"
DEPARTMENT_STAGE_DOCTYPE = "Department Lead Stage"
DEPARTMENT_STAGES_FIELD = "lead_stages"


def read_department_documents(department: str) -> list[dict]:
    """The department's Lead Stages rows from the ERP site, in their order:
    [{lead_stage, show_as}]. Empty when it has none, or while the ERP site doesn't have
    the table yet (the Documents box then stays as it was)."""

    def read():
        try:
            return (
                call(
                    "get_list",
                    api="frappe.client",
                    doctype=DEPARTMENT_STAGE_DOCTYPE,
                    parent=LEAD_DEPARTMENT_DOCTYPE,
                    filters=json.dumps(
                        {
                            "parent": department,
                            "parenttype": LEAD_DEPARTMENT_DOCTYPE,
                            "parentfield": DEPARTMENT_STAGES_FIELD,
                        }
                    ),
                    fields=json.dumps(["lead_stage", "show_as", "idx"]),
                    order_by="idx asc",
                    limit_page_length=50,
                )
                or []
            )
        except LeadsError:
            # no table yet, or the API user can't read it: the standard box, and why in the log
            frappe.clear_last_message()
            # it stays so until someone sets the table up: once a day is enough to see it
            told = f"{CACHE_PREFIX}:lead-stages-unread:{department}"
            if not frappe.cache.get_value(told):
                frappe.cache.set_value(told, 1, expires_in_sec=86400)
                frappe.log_error(
                    title=f"Couldn't read the Lead Stages of lead department {department}",
                    message=frappe.get_traceback(),
                )
            return []

    return cached_read(
        "department_documents",
        {"department": department},
        READ_TTL,
        0,
        read,
        keep=lambda answer: answer is not None,
    )


def department_plan(department: str) -> dict[str, str]:
    """{Show as: the box's name (its Lead Stage)} in the department's order. A lead has one
    document of each type, so each Show as counts once: the first row wins."""
    plan = {}
    for row in read_department_documents(department):
        doc_type = (row.get("show_as") or "").strip()
        if doc_type in PLAN_DOCUMENT_TYPES and doc_type not in plan:
            plan[doc_type] = (row.get("lead_stage") or "").strip() or doc_type
    return plan


def apply_department_documents(lead: str, chain: dict, department: str) -> dict:
    """The lead's documents as its department sets them out. Without rows the chain is as
    the ERP site sent it. With them:
    - the document types the department doesn't use are marked Skipped on the ERP site,
      once ("Not used by <department>"), so the chain moves past them;
    - the box shows the department's steps in the chain's order, each named after its Lead
      Stage, then Project and UAT sign-off, which take no action (`department_plan` tells the
      page)."""
    plan = department_plan(department)
    steps = chain.get("steps") or []
    if not plan or not steps:
        return chain
    unused = [
        step["document_type"]
        for step in steps
        if step.get("document_type") in PLAN_DOCUMENT_TYPES
        and step["document_type"] not in plan
        and not (step.get("name") or step.get("done") or step.get("skipped"))
    ]
    if unused and chain.get("can_steer") and not chain.get("blocked"):
        from helpdesk.api.proposals import skip_steps

        try:
            skipped = skip_steps(
                lead, unused, _("Not used by {0}").format(department), status="Skipped"
            )
            if skipped and skipped.get("steps"):
                chain, steps = skipped, skipped["steps"]
        except LeadsError:
            # the box is still shown the department's way; the ERP's refusal is logged
            frappe.clear_last_message()
            frappe.log_error(
                title=f"Couldn't skip the unused documents of {lead}",
                message=frappe.get_traceback(),
            )
    # in the chain's order (each document is made from the accepted one before it), whatever the
    # rows' order; an ERP site with the department chain already sends just these
    shown = [
        {**step, "label": plan[step["document_type"]]}
        if step.get("document_type") in plan
        else step
        for step in steps
        if step.get("document_type") in plan
        or step.get("document_type") in DELIVERY_DOCUMENT_TYPES
    ]
    chain = {**chain, "steps": shown, "department_plan": department}
    upcoming = chain.get("next")
    if upcoming and upcoming.get("document_type") in plan:
        label = plan[upcoming["document_type"]]
        chain["next"] = {
            **upcoming,
            "label": _("Open {0}").format(label)
            if upcoming.get("action") == "open"
            else _("Create {0}").format(label),
        }
    elif upcoming and upcoming.get("document_type") in PLAN_DOCUMENT_TYPES:
        # a step the department doesn't use that couldn't be skipped: no button for it
        chain["next"] = None
        chain["note"] = _(
            "A step this department doesn't use is still open. Ask a manager to skip it."
        )
    return chain


# what add_lead_contact writes on each line of its note, and the key it is read back under
CONTACT_FIELDS = (
    ("Number", "number"),
    ("Email", "email"),
    ("Company", "company"),
    ("Remarks", "remarks"),
)


def add_contacts(detail: dict) -> dict:
    """The notes add_lead_contact wrote come off the timeline and become the lead's
    `contacts`, newest first: [{name, number, email, company, remarks, added_by, added_on}].
    The ERP site has nowhere else to keep a second person on a number (docs/leads.md,
    "One lead per number")."""
    contacts, timeline = [], []
    for entry in detail.get("timeline") or []:
        contact = read_contact_note(entry) if entry.get("kind") == "note" else None
        if contact:
            contacts.append(contact)
        else:
            timeline.append(entry)
    detail["timeline"] = timeline
    detail["contacts"] = contacts
    return detail


def read_contact_note(entry: dict) -> dict | None:
    """The contact a "New contact: <name>" note holds, or None for any other note. The note
    was written in its author's language, so the English and the translated labels are read."""
    lines = [line.strip() for line in (entry.get("text") or "").splitlines()]
    heads = {"New contact: {0}", _("New contact: {0}")}
    prefixes = {head.split("{0}")[0] for head in heads}
    first = lines[0] if lines else ""
    prefix = next((p for p in prefixes if first.startswith(p)), None)
    if not prefix or not first[len(prefix) :].strip():
        return None
    labels = {}
    for label, key in CONTACT_FIELDS:
        labels[label.lower()] = key
        labels[_(label).lower()] = key
    contact = {
        "name": first[len(prefix) :].strip(),
        "added_by": entry.get("who_name") or entry.get("who"),
        "added_on": entry.get("at"),
    }
    key = None
    for line in lines[1:]:
        label, _sep, value = line.partition(":")
        if labels.get(label.strip().lower()):
            key = labels[label.strip().lower()]
            contact[key] = value.strip()
        elif key and line:
            # remarks typed over several lines go on with the field above them
            contact[key] = f"{contact[key]}\n{line}".strip()
    return {k: v for k, v in contact.items() if v}


def add_hub_customer(detail: dict) -> dict:
    """The hub's own customer of the lead's ERPNext Customer (matched by name, as the customer
    sync does), for a link to its page."""
    customer = detail.get("lead", {}).get("customer")
    if customer:
        customer["hub_customer"] = frappe.db.exists(
            "HD Customer", customer.get("customer_name")
        )
    return detail


def add_whatsapp_box(detail: dict) -> dict:
    """The lead's WhatsApp reply box, when the ERP site sends its conversation."""
    if detail.get("lead", {}).get("whatsapp") is not None:
        detail["lead"]["whatsapp_box"] = whatsapp_outreach.lead_box(detail["lead"])
    return detail


@frappe.whitelist()
def get_lead_departments(fresh: int | str = 0) -> dict:
    """Every lead department with its heads and members, for Settings → CRM.
    `available` is false while the ERP site's TBO Smart is older than departments, so
    the section stays out."""
    require_leads()
    result = cached_read(
        "departments",
        {},
        READ_TTL,
        fresh,
        lambda: call_if_deployed("get_lead_departments"),
        keep=lambda answer: answer is not None,
    )
    if result is None:
        return {"available": False, "departments": []}
    return {"available": True, "departments": result}


@frappe.whitelist(methods=["POST"])
def save_lead_department(values: dict | str, name: str | None = None) -> dict:
    """Adds a lead department (or edits `name`): `department_name`, `lead_type`,
    `is_active`, `heads`, `viewers` and `members` (users), `products` (the names callers call under,
    each with an intro line and an on/off switch) and the call-batch rules. Only System Managers and Sales Managers
    on the ERP site may; it says so when it refuses."""
    require_leads()
    return change_department(
        "save_lead_department", values=parse_data(values), name=name or None
    )


@frappe.whitelist(methods=["POST"])
def set_lead_department_active(name: str, active: int | str = 1) -> dict:
    """Turns a lead department on or off; its leads stay where they are."""
    require_leads()
    return change_department(
        "set_lead_department_active", name=name, active=1 if cint(active) else 0
    )


def change_department(method: str, **params) -> dict:
    """A department write on the ERP site; the signed-in person's cached reads go, as the
    departments (and what they may see) changed, and everyone's cached pickers, which say
    who heads a department (`is_bd`): a new head gets the managers' screens straight away.
    """
    saved = call_if_deployed(
        method,
        post=True,
        permission_message=_(
            "Only a System Manager or Sales Manager on the ERP site can manage lead departments."
        ),
        **params,
    )
    if saved is None:
        frappe.throw(
            _(
                "The ERP site can't manage lead departments yet. It needs the latest TBO Smart."
            ),
            LeadsUnavailableError,
        )
    clear_cached_reads()
    frappe.cache.delete_keys(f"{CACHE_PREFIX}:*:options:")
    return saved


@frappe.whitelist()
def find_duplicate_leads(
    email: str | None = None,
    phone: str | None = None,
    company: str | None = None,
    exclude: str | None = None,
) -> dict:
    """Leads the signed-in person can see that share the email, phone or company typed on
    the lead form (`exclude`: the lead being edited), each with what it matched on.
    `available` is false while the ERP site's TBO Smart is older than this, so the
    form skips the check."""
    require_leads()
    email, phone, company = ((value or "").strip() for value in (email, phone, company))
    if not (email or phone or company):
        return {"available": True, "matches": []}
    matches = call_if_deployed(
        "find_duplicate_leads",
        email=email or None,
        phone=phone or None,
        company=company or None,
        exclude=(exclude or "").strip() or None,
    )
    if matches is None:
        return {"available": False, "matches": []}
    return {"available": True, "matches": matches}


def merge_call(method: str, post: bool = False, **params) -> dict:
    """A merge call on the ERP site; a 403 says who may merge."""
    require_leads()
    if not all((value or "").strip() for value in params.values()):
        frappe.throw(_("Pick both leads first."))
    result = call_if_deployed(
        method,
        post=post,
        permission_message=_(
            "Only a Sales Manager, a System Manager or the head of the leads' department can merge leads."
        ),
        **{key: value.strip() for key, value in params.items()},
    )
    if result is None:
        frappe.throw(
            _("The ERP site can't merge leads yet. It needs the latest TBO Smart."),
            LeadsUnavailableError,
        )
    return result


@frappe.whitelist()
def get_merge_preview(first: str, second: str) -> dict:
    """Two leads side by side for the Merge dialog: {leads: [{name, lead_name, company_name,
    email_id, mobile_no, tbo_stage, owner_name, creation, numbers, new_numbers, counts}]},
    `counts` being what sits on each (notes, calls, ...) and `new_numbers` how many of its
    numbers the other lead lacks."""
    return merge_call("get_merge_preview", first=first, second=second)


@frappe.whitelist(methods=["POST"])
def merge_leads(keep: str, merge: str) -> dict:
    """Merges lead `merge` into `keep` (a manager, or the head of their department): its
    numbers, empty fields and everything linked move to `keep`, and it is deleted. Returns
    the kept lead as `get_lead` does."""
    detail = merge_call("merge_leads", post=True, keep=keep, merge=merge)
    clear_cached_reads()
    return add_whatsapp_box(detail)


@frappe.whitelist()
def get_stale_leads(fresh: int | str = 0) -> dict:
    """The signed-in person's leads with no activity for longer than their department
    allows, for the "No activity" chip on the list. `available` is false while the ERP
    site's TBO Smart is older than this."""
    require_leads()
    require_company("leads", "edit")
    rows = cached_read(
        "stale",
        {},
        READ_TTL,
        fresh,
        lambda: read_stale_leads(read_options(fresh).get("departments") or []),
        keep=lambda answer: answer is not None,
    )
    if rows is None:
        return {"available": False, "leads": []}
    return {"available": True, "leads": rows}


def stale_days(department: str | None, departments: list[dict]) -> int:
    """How many idle days make a lead in `department` stale: the department's own
    `stale_after_days`, else the default."""
    for row in departments:
        if row.get("name") == department and cint(row.get("stale_after_days")) > 0:
            return cint(row["stale_after_days"])
    return DEFAULT_STALE_DAYS


def read_stale_leads(
    departments: list[dict],
    acting_user: str | None = None,
):
    """The stale leads the acting user (default: the signed-in person) may see, each kept
    only once idle for its own department's days; None while the ERP site's TBO Smart is
    older than `get_stale_leads`. The ERP site is asked for the shortest of the
    departments' days, so every department's threshold can be applied here."""
    days = min(
        [DEFAULT_STALE_DAYS]
        + [
            cint(d.get("stale_after_days"))
            for d in departments
            if cint(d.get("stale_after_days")) > 0
        ]
    )
    rows = call_if_deployed(
        "get_stale_leads",
        acting_user=acting_user,
        days=days,
    )
    if rows is None:
        return None
    return [
        row
        for row in rows
        if cint(row.get("idle_days"))
        >= stale_days(row.get("tbo_department"), departments)
    ]


@frappe.whitelist(methods=["POST"])
def create_lead(data: dict | str, allow_duplicate: int | str = 0) -> dict:
    """A new lead. The ERP site refuses one whose email another lead already has until the
    person confirms with `allow_duplicate`, and one whose number another lead has always
    (docs/leads.md, "One lead per number")."""
    require_leads()
    require_company("leads", "create")
    data = parse_data(data)
    # a new lead needs a number to call (the form says so first); the email is optional
    if not (data.get("mobile_no") or "").strip():
        frappe.throw(_("Give the mobile number."), title=_("Mobile"))
    extra = {"allow_duplicate": 1} if cint(allow_duplicate) else {}
    result = call("create_lead", post=True, data=data, **extra) or {}
    clear_cached_reads()
    return result


@frappe.whitelist(methods=["POST"])
def update_lead(name: str, data: dict | str) -> dict:
    require_leads()
    require_company("leads", "edit")
    data = parse_data(data)
    if "next_follow_up" in data:
        # "No follow-up": the date is cleared, not set to an empty string
        data["next_follow_up"] = (data["next_follow_up"] or "").strip() or None
    result = call("update_lead", post=True, name=name, data=data) or {}
    # a new follow-up date: the previous follow-up's ToDo is done, so close it; no date at all
    # (cleared): every open follow-up ToDo of the lead is closed, so no reminder is left
    if "next_follow_up" in data:
        result["closed_follow_ups"] = close_previous_follow_up_todos(
            name, data["next_follow_up"]
        )
    clear_cached_reads()
    return result


# the ERP site's lead doctype(s) a follow-up ToDo points at
FOLLOW_UP_TODO_DOCTYPES = ["Lead", "CRM Lead"]


def close_previous_follow_up_todos(lead: str, new_date: str | None) -> int:
    """Closes the lead's open follow-up ToDos on the ERP site whose date isn't `new_date`:
    once the next follow-up is set, the one before it is done. Without `new_date` (the
    follow-up was cleared) every open dated ToDo of the lead is closed. Only dated ToDos count
    (an assignment ToDo without a date is left alone, so the lead stays assigned).
    Never fails the save: a problem is logged and the date change stands. Returns how
    many ToDos were closed."""
    try:
        todos = (
            call(
                "get_list",
                api="frappe.client",
                doctype="ToDo",
                filters=json.dumps(
                    [
                        ["reference_type", "in", FOLLOW_UP_TODO_DOCTYPES],
                        ["reference_name", "=", lead],
                        ["status", "=", "Open"],
                        ["date", "is", "set"],
                    ]
                    + ([["date", "!=", new_date]] if new_date else [])
                ),
                fields=json.dumps(["name"]),
                limit_page_length=50,
            )
            or []
        )
        for todo in todos:
            call(
                "set_value",
                api="frappe.client",
                post=True,
                doctype="ToDo",
                name=todo["name"],
                fieldname="status",
                value="Closed",
            )
        return len(todos)
    except LeadsError:
        # the toast queued for the failure isn't the person's concern: the date was saved
        frappe.clear_last_message()
        frappe.log_error(
            title=f"Couldn't close the previous follow-up ToDos of {lead}",
            message=frappe.get_traceback(),
        )
        return 0


@frappe.whitelist()
def get_category_counts(fresh: int | str = 0) -> dict:
    """How many of the person's leads have each industry, state, district,
    organisation size, product and last call result, for the list's filter counts. Empty on an older TBO Smart, where
    the filters simply show no counts."""
    require_leads()
    return (
        cached_read(
            "category_counts",
            {},
            READ_TTL,
            fresh,
            lambda: call_if_deployed("get_category_counts"),
            keep=lambda answer: answer is not None,
        )
        or {}
    )


@frappe.whitelist(methods=["POST"])
def add_industry(name: str) -> dict:
    """A new industry for the pick list: {name, created}. Managers only (the ERP site
    says so when it refuses)."""
    require_leads()
    result = category_write(
        "add_industry",
        _(
            "Only a System Manager or Sales Manager on the ERP site can add an industry."
        ),
        name=(name or "").strip(),
    )
    # the pick list is cached for ten minutes: this person sees the new one at once
    frappe.cache.delete_keys(f"{CACHE_PREFIX}:{frappe.session.user}:*:options")
    return result


@frappe.whitelist(methods=["POST"])
def bulk_set_lead_category(leads: list | str, values: dict | str) -> dict:
    """Sets industry, state, district, organisation size and/or product (`values`; an empty
    value clears one) on many leads: {updated, skipped}. Managers only; a department's head may
    set the product alone."""
    require_leads()
    names = as_list(leads)
    if not names:
        frappe.throw(_("Pick the leads first."))
    return category_write(
        "bulk_set_lead_category",
        _(
            "Only a System Manager or Sales Manager on the ERP site can set categories in bulk. A department head may set the product."
        ),
        leads=names,
        values=parse_data(values),
    )


@frappe.whitelist(methods=["POST"])
def bulk_update_leads(leads: list | str, values: dict | str) -> dict:
    """Bulk edit: sets the owner, stage, source, segment, city, next follow-up and/or the
    categories in `values` on the picked leads ("" clears one): {updated, skipped}. The ERP
    site takes at most ERP_BULK_MAX leads a call, so more go in batches; categories alone go
    as `bulk_set_lead_category`, which an older TBO Smart has too."""
    require_leads()
    require_company("leads", "edit")
    names = list(dict.fromkeys(as_list(leads)))
    if not names:
        frappe.throw(_("Pick the leads first."))
    values = parse_data(values)
    only_categories = set(values) <= set(CATEGORY_KEYS)
    method = "bulk_set_lead_category" if only_categories else "bulk_update_leads"
    updated, skipped = 0, []
    for start in range(0, len(names), ERP_BULK_MAX):
        result = category_write(
            method,
            _(
                "Only a System Manager or Sales Manager on the ERP site can edit leads in bulk. A department head may set the product."
            ),
            leads=names[start : start + ERP_BULK_MAX],
            values=values,
        )
        updated += cint(result.get("updated"))
        skipped += result.get("skipped") or []
    return {"updated": updated, "skipped": skipped}


def category_write(method: str, permission_message: str, **params) -> dict:
    result = call_if_deployed(
        method, post=True, permission_message=permission_message, **params
    )
    if result is None:
        frappe.throw(
            _("The ERP site can't do this yet. It needs the latest TBO Smart."),
            LeadsUnavailableError,
        )
    clear_cached_reads()
    return result


@frappe.whitelist(methods=["POST"])
def set_stage(
    name: str,
    stage: str,
    note: str | None = None,
    next_follow_up: str | None = None,
) -> dict:
    """Move the lead on the ERP site. Some stages need a `note` that describes what happened
    (STAGES_NEEDING_NOTE); Follow-up Required also needs `next_follow_up`, the day to follow up."""
    require_leads()
    require_company("leads", "edit")
    note = (note or "").strip()
    if stage in STAGES_NEEDING_NOTE and len(note.split()) < STAGE_NOTE_MIN_WORDS:
        frappe.throw(
            _(
                "Describe what happened in at least {0} words, so whoever picks the lead up next understands it."
            ).format(STAGE_NOTE_MIN_WORDS),
            title=_("Note"),
        )
    if stage == PROPOSAL_SENT:
        refuse_proposal_sent_without_proposal(name)
    if stage == FOLLOW_UP_REQUIRED:
        if not next_follow_up:
            frappe.throw(_("Pick the follow-up date."), title=_("Follow-up date"))
        # the date first: if the ERP site refuses it, the lead isn't left moved without one
        update_lead(name, {"next_follow_up": str(getdate(next_follow_up))})
    result = call("set_stage", post=True, name=name, stage=stage, note=note or None)
    if stage == CLOSED_LOST:
        add_lost_note(name, note)
    clear_cached_reads()
    return result or {}


def add_lost_note(name: str, note: str) -> None:
    """The ERP site keeps a Closed – Lost note only as the lost reason, which the lead page
    isn't sent, so it is added as a note too. Never fails the move, which is already saved."""
    try:
        call("add_note", post=True, name=name, note=note)
    except LeadsError:
        frappe.clear_last_message()
        frappe.log_error(
            title=f"Couldn't add the lost note to {name}",
            message=frappe.get_traceback(),
        )


def refuse_proposal_sent_without_proposal(name: str) -> None:
    """Proposal Sent counts as a send on the targets and reports, so until a proposal has
    reached the client the move goes through `proposals.mark_sent_outside` with the file
    that went. The ERP site's `won_refused` is set exactly while none has (docs/leads.md,
    Proposal Sent needs the proposal); an older TBO Smart sends none and nothing changes."""
    lead = (call("get_lead", name=name) or {}).get("lead") or {}
    if lead.get("won_refused"):
        frappe.throw(
            _(
                "Proposal Sent needs the proposal that went to the client. Attach the file that was sent, or make the proposal with New proposal."
            ),
            title=_("Proposal Sent"),
        )


@frappe.whitelist(methods=["POST"])
def add_lead_number(
    lead: str,
    number: str,
    label: str | None = None,
    person: str | None = None,
    designation: str | None = None,
    make_primary: int | str = 0,
    note: str | None = None,
    on_call: int | str = 0,
) -> dict:
    """Adds a contact number to the lead: {numbers}. The ERP site refuses a number another
    lead has (docs/leads.md, "One lead per number"). `make_primary` makes it the main
    number; the old one stays, marked Old. `on_call` records it as added during a call.
    """
    require_leads()
    if not (number or "").strip():
        frappe.throw(_("Type the number first."))
    return change_numbers(
        "add_lead_number",
        lead=lead,
        number=number.strip(),
        label=label or None,
        person=(person or "").strip() or None,
        designation=(designation or "").strip() or None,
        make_primary=1 if cint(make_primary) else 0,
        note=(note or "").strip() or None,
        on_call=1 if cint(on_call) else 0,
    )


@frappe.whitelist(methods=["POST"])
def update_lead_number(
    lead: str,
    number_id: str,
    status: str | None = None,
    label: str | None = None,
    person: str | None = None,
    designation: str | None = None,
    make_primary: int | str = 0,
    note: str | None = None,
) -> dict:
    """Changes a number's status (Active, Not reachable, Wrong number, Old), label or
    person, or makes it the main number: {numbers}."""
    require_leads()
    return change_numbers(
        "update_lead_number",
        lead=lead,
        number_id=number_id,
        status=status or None,
        label=label or None,
        person=person,
        designation=designation,
        make_primary=1 if cint(make_primary) else 0,
        note=note,
    )


@frappe.whitelist(methods=["POST"])
def remove_lead_number(lead: str, number_id: str) -> dict:
    """Takes a number off the lead for good: managers only (the ERP site says so when it
    refuses). A salesperson marks it Old or Wrong number instead."""
    require_leads()
    return change_numbers(
        "remove_lead_number",
        permission_message=_("Only a manager can remove a number."),
        lead=lead,
        number_id=number_id,
    )


def change_numbers(method: str, **params) -> dict:
    """A number write on the ERP site. The signed-in person's cached reads go: the lead
    list and Today's calls show the main number."""
    result = call_if_deployed(
        method,
        post=True,
        **params,
    )
    if result is None:
        frappe.throw(
            _(
                "The ERP site can't keep more than one number yet. It needs the latest TBO Smart."
            ),
            LeadsUnavailableError,
        )
    clear_cached_reads()
    return result


@frappe.whitelist(methods=["POST"])
def add_note(name: str, note: str) -> dict:
    require_leads()
    note = (note or "").strip()
    if not note:
        frappe.throw(_("Write the note first."))
    return call("add_note", post=True, name=name, note=note) or {}


@frappe.whitelist(methods=["POST"])
def add_lead_contact(
    lead: str,
    contact_name: str,
    number: str | None = None,
    email: str | None = None,
    company: str | None = None,
    remarks: str | None = None,
    fill_email: int | str = 0,
) -> dict:
    """Someone typed in New lead whose number is already on `lead`: they go on that lead as
    a contact, in a note on its timeline, instead of a second lead (docs/leads.md, "One lead
    per number"). A lead keeps a number once, so the ERP site has nowhere else to put a second
    person on it. With `fill_email` the typed email also becomes the lead's (the form sends
    it only when the lead has none): {email_filled}."""
    require_leads()
    contact_name = (contact_name or "").strip()
    if not contact_name:
        frappe.throw(_("Type the contact's name first."))
    email = (email or "").strip()
    lines = [_("New contact: {0}").format(contact_name)]
    for label, value in (
        (_("Number"), number),
        (_("Email"), email),
        (_("Company"), company),
        (_("Remarks"), remarks),
    ):
        if (value or "").strip():
            lines.append(f"{label}: {value.strip()}")
    call("add_note", post=True, name=lead, note="\n".join(lines))
    filled = False
    if cint(fill_email) and email and validate_email_address(email):
        try:
            call("update_lead", post=True, name=lead, data={"email_id": email})
            filled = True
        except LeadsError:
            # the contact is on the lead; the email is only left unfilled
            frappe.clear_last_message()
    clear_cached_reads()
    return {"email_filled": filled}


@frappe.whitelist(methods=["POST"])
def create_lead_customer(name: str, link_existing: int | str = 0) -> dict:
    """The lead's customer on the ERP site, made once its proposal has gone and it is in
    Proposal Sent (the ERP site decides; docs/leads.md, Create customer), and in the hub.
    {customer}, or {existing} with nothing made when the client's name is already a
    customer's: `link_existing` links the lead to that one."""
    require_leads()
    require_company("leads", "edit")
    result = call_if_deployed(
        "create_lead_customer",
        post=True,
        name=name,
        link_existing=cint(link_existing),
    )
    if result is None:
        frappe.throw(
            _(
                "The ERP site can't create customers from a lead yet. It needs the latest TBO Smart."
            ),
            LeadsUnavailableError,
        )
    if result.get("existing"):
        return {"existing": result["existing"]}
    clear_cached_reads()
    lead = result["lead"]
    bring_in_customer(lead["customer"]["customer_name"], lead.get("website"))
    return {"customer": add_hub_customer(result)["lead"]["customer"]}


def bring_in_customer(name: str, website: str | None) -> None:
    """The new customer in the hub at once, not with the next hourly sync. Never fails the
    request: the ERP site has the customer, and the sync tries again."""
    if frappe.db.exists("HD Customer", name):
        return
    try:
        add_to_helpdesk(name, website)
    except (frappe.ValidationError, frappe.DuplicateEntryError):
        frappe.clear_last_message()
        frappe.log_error(
            title=f"Couldn't add customer {name} to helpdesk",
            message=frappe.get_traceback(),
        )


# --- handover to another department (TBO Smart's sales/handover.py) -------------


@frappe.whitelist()
def get_handover_choices(name: str) -> dict:
    """{available, can_hand_over, departments: [{name, lead_type, members}]}: where the
    signed-in person may hand the lead over to. `available` is false while the ERP site's
    TBO Smart is older than handovers."""
    require_leads()
    answer = call_if_deployed("get_handover_choices", name=name)
    if answer is None:
        return {"available": False, "can_hand_over": False, "departments": []}
    departments = [
        {**d, "members": only_active(d.get("members") or [])}
        for d in answer.get("departments") or []
    ]
    return {"available": True, **answer, "departments": departments}


@frappe.whitelist(methods=["POST"])
def handover_lead(name: str, department: str, owner: str, reason: str) -> dict:
    """Hands the lead over to `department`, owned by `owner` (one of its members), for
    `reason` (required). The ERP site checks who may: the lead's owner, a head of its
    department or a manager. Returns the lead as get_lead does, or {handed_over} when the
    person can't see it any more."""
    require_leads()
    if not (reason or "").strip():
        frappe.throw(_("Say why the lead is handed over."))
    result = call_if_deployed(
        "handover_lead",
        post=True,
        permission_message=_(
            "Only the lead's owner, a head of its department or a manager can hand it over."
        ),
        name=name,
        department=(department or "").strip(),
        owner=(owner or "").strip(),
        reason=reason.strip(),
    )
    if result is None:
        frappe.throw(
            _("The ERP site can't hand leads over yet. It needs the latest TBO Smart."),
            LeadsUnavailableError,
        )
    clear_cached_reads()
    return add_whatsapp_box(result) if result.get("lead") else result


# --- AI runs leads: the AI proposes, a person decides and sends -----------------


@frappe.whitelist()
def get_lead_ai(name: str) -> dict:
    """The lead's "AI suggests": summary, sentiment, intent, next best action, a
    stage to suggest and a draft, its health and likely duplicates."""
    require_leads()
    return call("get_lead_ai", name=name) or {}


@frappe.whitelist(methods=["POST"])
def refresh_lead_ai(name: str) -> dict:
    require_leads()
    return call("refresh_lead_ai", post=True, name=name) or {}


@frappe.whitelist(methods=["POST"])
def apply_ai_stage(name: str) -> dict:
    """Moves the lead to the stage the AI suggested, as the signed-in person."""
    require_leads()
    result = call("apply_ai_stage", post=True, name=name) or {}
    clear_cached_reads()
    return result


@frappe.whitelist(methods=["POST"])
def dismiss_ai_stage(name: str) -> dict:
    require_leads()
    return call("dismiss_ai_stage", post=True, name=name) or {}


@frappe.whitelist(methods=["POST"])
def draft_lead_message(name: str, channel: str, language: str = "en") -> dict:
    """A WhatsApp or email text to edit and send from the person's own app; the
    ERP site sends nothing."""
    require_leads()
    if channel not in MESSAGE_CHANNELS:
        frappe.throw(_("Pick WhatsApp or email."))
    return (
        call(
            "draft_lead_message",
            post=True,
            name=name,
            channel=channel,
            language=language if language in ("en", "ml") else "en",
        )
        or {}
    )


@frappe.whitelist(methods=["POST"])
def log_message_sent(name: str, channel: str, text: str) -> dict:
    """The person sent the message from their own WhatsApp or mail: put it on the
    lead's timeline as theirs."""
    require_leads()
    if channel not in MESSAGE_CHANNELS:
        frappe.throw(_("Pick WhatsApp or email."))
    text = (text or "").strip()
    if not text:
        frappe.throw(_("Write the message first."))
    return (
        call("log_message_sent", post=True, name=name, channel=channel, text=text) or {}
    )


# --- calls through MyOperator (TBO Smart's docs/telephony-myoperator.md) ----------


@frappe.whitelist(methods=["POST"])
def click_to_call(name: str, number: str | None = None) -> dict:
    """MyOperator rings the signed-in person's phone, then the lead (`number`: one of
    the lead's own numbers; default its mobile)."""
    require_leads()
    return (
        call(
            "click_to_call",
            post=True,
            api=TELEPHONY,
            lead=name,
            number=(number or "").strip() or None,
        )
        or {}
    )


@frappe.whitelist()
def get_call_status(reference_id: str) -> dict:
    """Where the signed-in person's click-to-call is, for the call box: `state` is
    calling, ringing, ringing_lead, on_call or ended (the ERP site answers only the person
    who placed the call)."""
    require_leads()
    return (
        call(
            "get_call_status",
            api=TELEPHONY,
            reference_id=(reference_id or "").strip(),
        )
        or {}
    )


@frappe.whitelist(methods=["POST"])
def refresh_call(reference_id: str) -> dict:
    """The call box's last try when it can't see a call any more: the ERP site looks the
    signed-in person's own recent calls up at the provider and stores the missing ones.
    `{stored}`; `{stored: 0}` while the ERP site's TBO Smart is older than this."""
    require_leads()
    return call_if_deployed(
        "refresh_call",
        post=True,
        api=TELEPHONY,
        reference_id=(reference_id or "").strip(),
    ) or {"stored": 0}


@frappe.whitelist(methods=["POST"])
def end_call(reference_id: str) -> dict:
    """End call in the call box: the ERP site asks the provider to drop the signed-in
    person's own click-to-call (CallerDesk only). `{ok}`; a refusal says to hang up on the
    phone."""
    require_leads()
    return (
        call(
            "end_call",
            post=True,
            api=TELEPHONY,
            reference_id=(reference_id or "").strip(),
        )
        or {}
    )


@frappe.whitelist()
def get_incoming_call() -> dict:
    """{enabled, call}: the call coming in to the signed-in person now, for the incoming
    notice; `enabled` false means they aren't set up for calling and the page stops asking.
    """
    require_leads()
    return call("get_incoming_call", api=TELEPHONY) or {}


@frappe.whitelist()
def call_recording(call: str) -> None:
    """A call's recording, streamed from the ERP site, which plays it only to people
    who may read the lead."""
    require_leads()
    content, content_type = download(
        "call_recording", api=TELEPHONY, call=(call or "").strip()
    )
    frappe.local.response.filename = f"call-{call}.mp3"
    frappe.local.response.filecontent = content
    frappe.local.response.content_type = (
        content_type if content_type in AUDIO_TYPES else "audio/mpeg"
    )
    frappe.local.response.display_content_as = "inline"
    frappe.local.response.type = "download"


# --- place and photos (docs/leads.md) ----------------------------------------------


@frappe.whitelist()
def get_lead_photos(lead: str) -> dict:
    """{available, photos}: the lead's photos newest first. `available` is false while the
    ERP site's TBO Smart is older than lead photos, so the card stays out."""
    require_leads()
    photos = call_if_deployed("get_lead_photos", lead=lead)
    if photos is None:
        return {"available": False, "photos": []}
    return {"available": True, "photos": photos}


@frappe.whitelist(methods=["POST"])
def upload_lead_photo(
    lead: str, filename: str, content: str, caption: str | None = None
) -> dict:
    """A photo on the lead as the signed-in person (`content` base64; the ERP site checks
    it is a PNG, JPEG or WebP of at most 10 MB and that the lead has room)."""
    require_leads()
    if not content or len(content) > MAX_PHOTO_BASE64:
        frappe.throw(_("Choose a photo of at most 10 MB."))
    return (
        call(
            "upload_lead_photo",
            post=True,
            lead=lead,
            filename=(filename or "").strip()[:120] or "photo",
            content=content,
            caption=(caption or "").strip()[:140] or None,
        )
        or {}
    )


@frappe.whitelist(methods=["POST"])
def delete_lead_photo(lead: str, file: str) -> dict:
    require_leads()
    return call("delete_lead_photo", post=True, lead=lead, file=file) or {}


@frappe.whitelist()
def lead_photo(lead: str, file: str, thumb: int | str = 0) -> None:
    """A lead photo's image (`thumb` 1: a small one), streamed from the ERP site, which
    shows it only to people who may read the lead."""
    require_leads()
    content, content_type = download(
        "get_lead_photo", lead=lead, file=file, thumb=1 if cint(thumb) else 0
    )
    if content_type not in PHOTO_TYPES:
        frappe.throw(_("That photo isn't available."), frappe.DoesNotExistError)
    frappe.local.response.filename = f"{file}.{content_type.split('/')[1]}"
    frappe.local.response.filecontent = content
    frappe.local.response.content_type = content_type
    frappe.local.response.display_content_as = "inline"
    frappe.local.response.type = "download"


# --- files (docs/leads.md) ----------------------------------------------------------


@frappe.whitelist()
def get_lead_files(lead: str) -> dict:
    """{available, files}: the lead's files newest first. `available` is false while the
    ERP site's TBO Smart is older than lead files, so the card stays out."""
    require_leads()
    files = call_if_deployed("get_lead_files", lead=lead)
    if files is None:
        return {"available": False, "files": []}
    return {"available": True, "files": files}


@frappe.whitelist(methods=["POST"])
def upload_lead_file(lead: str, filename: str, content: str) -> dict:
    """A file on the lead as the signed-in person (`content` base64; the ERP site checks its
    type, that it is at most 10 MB and that the lead has room)."""
    require_leads()
    if not content or len(content) > MAX_PHOTO_BASE64:
        frappe.throw(_("Choose a file of at most 10 MB."))
    return (
        call(
            "upload_lead_file",
            post=True,
            lead=lead,
            filename=(filename or "").strip()[:140],
            content=content,
        )
        or {}
    )


@frappe.whitelist(methods=["POST"])
def delete_lead_file(lead: str, file: str) -> dict:
    require_leads()
    return call("delete_lead_file", post=True, lead=lead, file=file) or {}


@frappe.whitelist()
def lead_file(lead: str, file: str, filename: str | None = None) -> None:
    """A lead file's bytes, streamed from the ERP site, which shows it only to people who may
    read the lead. PDFs and pictures open in the browser; anything else is saved, as plain
    bytes. `filename` is only the name the browser saves it as."""
    require_leads()
    content, content_type = download("get_lead_file", lead=lead, file=file)
    send_file(content, content_type, filename, file)


def send_file(
    content: bytes, content_type: str, filename: str | None, fallback: str
) -> None:
    """Answer with a file from the ERP site: PDFs and pictures open in the browser, anything
    else is saved as plain bytes, under `filename` cleaned (or `fallback`)."""
    inline = content_type in FILE_INLINE_TYPES
    frappe.local.response.filename = (
        re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", filename or "").strip()[:140] or fallback
    )
    frappe.local.response.filecontent = content
    frappe.local.response.content_type = (
        content_type if inline else "application/octet-stream"
    )
    frappe.local.response.display_content_as = "inline" if inline else "attachment"
    frappe.local.response.type = "download"


def cache_lead_photo(response, request) -> None:
    """after_request hook: a photo is the same bytes every time (its file never changes), so
    the browser keeps it for an hour, for that person only."""
    if request.path.endswith(PHOTO_METHOD) and response.status_code == 200:
        response.headers["Cache-Control"] = PHOTO_CACHE


def parse_data(data: dict | str) -> dict:
    data = frappe.parse_json(data) if isinstance(data, str) else data
    if not isinstance(data, dict):
        frappe.throw(_("The lead's details must be a set of fields."))
    return data
