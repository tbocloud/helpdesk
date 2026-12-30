"""A meeting's time in each person's own country (docs/meetings.md, "Country times").

What is stored stays the site's time; a time zone only says how a time is read."""

from functools import lru_cache
from zoneinfo import ZoneInfo

import frappe
import pytz
from frappe import _
from frappe.geo.country_info import get_all
from frappe.utils import get_datetime, get_system_timezone

from helpdesk.utils import agent_only


@frappe.whitelist()
@agent_only
def get_country_times() -> dict:
    """The countries a meeting's time can be picked in, a country with several time zones
    once for each, with the reader's own (`mine`)."""
    mine = listed(frappe.db.get_value("User", frappe.session.user, "time_zone"))
    names = {**_labels(), mine: label(mine)}
    return {
        "options": [
            {"value": zone, "label": name}
            for zone, name in sorted(names.items(), key=lambda item: item[1])
        ],
        "mine": mine,
    }


@lru_cache(maxsize=1)
def _countries() -> dict[str, str]:
    """{time zone: country}, old names (Asia/Calcutta) included. A zone several countries
    share goes to the one whose own it is (Europe/London: United Kingdom)."""
    found = {}
    for country, info in get_all().items():
        for zone in info.get("timezones") or []:
            found.setdefault(zone, country)
    return {**found, "Europe/London": "United Kingdom"}


@lru_cache(maxsize=1)
def _labels() -> dict[str, str]:
    """{time zone: "India", "United States (New York)"}, for the zones offered: the
    current names only."""
    common = pytz.common_timezones_set
    zones = {z: c for z, c in _countries().items() if z in common}
    several = [*zones.values()]
    return {
        zone: f"{country} ({_city(zone)})" if several.count(country) > 1 else country
        for zone, country in zones.items()
    }


def _city(zone: str) -> str:
    return zone.split("/")[-1].replace("_", " ")


def listed(zone: str | None) -> str:
    """`zone` as it is offered: its current name (Asia/Calcutta is Asia/Kolkata), or the
    site's when there is none."""
    zone = zone if zone in pytz.all_timezones_set else get_system_timezone()
    labels = _labels()
    if zone in labels:
        return zone
    country = _countries().get(zone)
    return next(
        (
            other
            for other, its_country in _countries().items()
            if its_country == country and other in labels and same_clock(zone, other)
        ),
        zone,
    )


def label(zone: str) -> str:
    zone = listed(zone)
    return _labels().get(zone) or _city(zone)


def checked(zone: str | None) -> str | None:
    """A time zone picked in a form, refused when there is no such one."""
    if zone and zone not in pytz.all_timezones_set:
        frappe.throw(_("Pick a country from the list for the meeting's time."))
    return zone or None


def in_zone(value, zone: str | None):
    """A site time as the clock reads in `zone` then."""
    value = get_datetime(value)
    if not zone:
        return value
    site = value.replace(tzinfo=ZoneInfo(get_system_timezone()))
    return site.astimezone(ZoneInfo(zone)).replace(tzinfo=None)


def same_clock(one: str | None, other: str | None, when=None) -> bool:
    """Whether both read the same time at `when` (now); none is the site's."""
    when = when or frappe.utils.now_datetime()
    return in_zone(when, one) == in_zone(when, other)
