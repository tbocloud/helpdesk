"""The reports' slide-deck PDFs (docs/sales-reports.md, "The download"): wide 16:9 pages
with number cards, donut and bar charts, drawn by `helpdesk/templates/slides/`.

wkhtmltopdf's WebKit has no flexbox, grid or canvas, so the charts are inline SVG and every
row of boxes is a table; the geometry is worked out here, not in the template."""

import math

from frappe.utils import flt

# 16:9, as a presentation slide. wkhtmltopdf takes the width and height over the page size
# send_report_pdf names, and Frappe already turns smart shrinking off, so 1px is 1/96 inch
# and a slide is 1280 x 720. The page has no margin (slides/base.html's .print-format rule,
# where Frappe reads it): each slide draws its own
SLIDE_OPTIONS = {
    "orientation": "Portrait",
    "page-width": "338.7mm",
    "page-height": "190.5mm",
}
# the command center palette (desk/src/theme.css, light theme), in the order charts take it
PALETTE = (
    "#1d4ed8",
    "#6d28d9",
    "#0e7490",
    "#047857",
    "#a16207",
    "#c2410c",
    "#be185d",
    "#c81e1e",
)
# the ERP site's stage colour names (tbo_smart lead_pipeline/statuses.py) as the palette
# draws them, so a stage looks the same in every chart
STAGE_COLORS = {
    "gray": "#64748b",
    "blue": "#1d4ed8",
    "orange": "#c2410c",
    "cyan": "#0e7490",
    "teal": "#0f766e",
    "violet": "#6d28d9",
    "green": "#047857",
    "amber": "#a16207",
    "red": "#c81e1e",
}
DONUT_RADIUS = 84
DONUT_WIDTH = 34


def color(index: int) -> str:
    return PALETTE[index % len(PALETTE)]


def stage_color(name: str | None, index: int) -> str:
    return STAGE_COLORS.get(name or "", color(index))


def donut(parts: list[dict]) -> dict:
    """A ring of `parts` ({label, value, color}): each part's slice as an SVG path
    (`path`) and its share, starting at the top and going clockwise. Parts of 0 get no
    slice but stay in the legend. Paths, not a dashed circle: wkhtmltopdf's WebKit drops
    the dashes after the first."""
    total = sum(flt(p["value"]) for p in parts)
    centre = DONUT_RADIUS + DONUT_WIDTH
    outer, inner = DONUT_RADIUS + DONUT_WIDTH / 2, DONUT_RADIUS - DONUT_WIDTH / 2
    start = 0.0
    segments = []
    for part in parts:
        sweep = 2 * math.pi * flt(part["value"]) / total if total else 0
        segments.append(
            {
                **part,
                "share": round(flt(part["value"]) * 100 / total) if total else 0,
                "path": ring_slice(centre, outer, inner, start, sweep) if sweep else "",
            }
        )
        start += sweep
    return {
        "total": total,
        "radius": DONUT_RADIUS,
        "width": DONUT_WIDTH,
        "size": 2 * centre,
        "segments": segments,
    }


def ring_slice(centre: float, outer: float, inner: float, start: float, sweep: float):
    """The SVG path of a ring's slice from `start` for `sweep` radians, clockwise from the
    top. A whole ring stops a hair short, since an arc can't end where it starts."""
    sweep = min(sweep, 2 * math.pi - 0.0001)
    end = start + sweep
    large = 1 if sweep > math.pi else 0

    def point(radius, angle):
        return (
            f"{centre + radius * math.sin(angle):.2f} "
            f"{centre - radius * math.cos(angle):.2f}"
        )

    return (
        f"M {point(outer, start)} A {outer} {outer} 0 {large} 1 {point(outer, end)} "
        f"L {point(inner, end)} A {inner} {inner} 0 {large} 0 {point(inner, start)} Z"
    )


def bars(rows: list[dict], key: str = "value", top: float | None = None) -> list[dict]:
    """`rows` with `width`: each one's `key` as a percent of `top` (else of the largest),
    at least 1 so a small value still shows."""
    top = top or max((flt(r.get(key)) for r in rows), default=0)
    return [
        {
            **r,
            "width": min(max(round(flt(r.get(key)) * 100 / top), 1), 100) if top else 0,
        }
        for r in rows
    ]


def pages(rows: list, size: int) -> list[list]:
    """`rows` split into slides of `size`; one empty slide when there are none."""
    return [rows[i : i + size] for i in range(0, len(rows), size)] or [[]]


# tone → the colour a slide draws it in (status colours only where they carry meaning)
TONE_COLORS = {
    "success": "#047857",
    "warning": "#a16207",
    "danger": "#c81e1e",
    "info": "#1d4ed8",
    None: "#64748b",
    "neutral": "#64748b",
}


# the reports' ratings (HR levels, Digital ratings) → their tone
RATING_TONES = {
    "Excellent": "success",
    "Good": "success",
    "Average": "warning",
    "Needs improvement": "danger",
}


class Deck:
    """A report's slides, for `helpdesk/templates/slides/deck.html`. Every text is
    worded by the caller (translated, numbers formatted); the deck only lays them out.

    Slide kinds: `cover`, `tiles` (number cards, with an optional chart under them),
    `charts` (two chart cards side by side: a ring or bars each), `table` (split over
    as many slides as it needs), `review` (cards of this month against last), `notes`."""

    TABLE_ROWS = 11

    def __init__(self, eyebrow: str, foot: str):
        self.eyebrow = eyebrow
        self.foot = foot
        self.slides: list[dict] = []

    def add(self, kind: str, title: str = "", note: str | None = None, **parts):
        self.slides.append({"kind": kind, "title": title, "note": note, **parts})
        return self

    def cover(self, kicker: str, title: str, lede: str, hero: list[tuple]):
        """`hero`: up to four (label, value) headline numbers."""
        return self.add("cover", title, kicker=kicker, lede=lede, hero=hero[:4])

    def tiles(self, title: str, note: str | None, tiles: list[dict], chart=None):
        """`tiles`: {label, value, sub?, tone?}, four to a row; `chart` an optional
        {title, kind, data} card under them."""
        for i, tile in enumerate(tiles):
            tile.setdefault("sub", "")
            tile["accent"] = TONE_COLORS[tile["tone"]] if tile.get("tone") else color(i)
        rows = [tiles[i : i + 4] for i in range(0, len(tiles), 4)]
        return self.add("tiles", title, note, rows=rows, chart=chart)

    def charts(self, title: str, note: str | None, *cards: dict):
        """Up to two chart cards: {title, kind: "donut" | "bars", data, center?}."""
        return self.add("charts", title, note, cards=[c for c in cards if c][:2])

    def table(
        self,
        title: str,
        note: str | None,
        columns: list[dict],
        rows: list[dict],
        empty: str,
        size: int | None = None,
    ):
        """`columns`: {key, label, num?}; `rows`: dicts of words. One slide per `size`
        rows; a single slide saying `empty` when there are none."""
        for page in pages(rows, size or self.TABLE_ROWS):
            self.add("table", title, note, columns=columns, rows=page, empty=empty)
        return self

    def review(self, title: str, note: str | None, cards: list[dict], labels: tuple):
        """`cards`: the reports' review cards ({title, rows: [{label, value, previous,
        tone}], note}); `labels` (this month, last month). Up to four a slide."""
        for page in pages(cards, 4):
            self.add("review", title, note, cards=page, labels=labels)
        return self

    def notes(self, title: str, note: str | None, items: list[dict], labels: dict):
        """`items`: {text, tone}; `labels` the word for each tone."""
        for page in pages(items, 6):
            self.add("notes", title, note, entries=page, labels=labels)
        return self


def bar_chart(rows: list[tuple], top: float | None = None) -> list[dict]:
    """Bars from (label, value, text) rows, each in the palette's next colour; a fourth
    item, a tone, colours a bar where the colour means something. `top` is a full bar
    (100 for percents), else the largest value is."""
    return bars(
        [
            {
                "label": row[0],
                "value": row[1],
                "text": row[2],
                "color": TONE_COLORS[row[3]] if len(row) > 3 else color(i),
            }
            for i, row in enumerate(rows)
        ],
        top=top,
    )


def whole(amount, currency) -> str:
    """An amount in whole units, for a slide's big figures."""
    from frappe.utils import fmt_money

    return fmt_money(flt(amount), 0, currency)


def ring(parts: list[tuple], text=None) -> dict:
    """A ring from (label, value, colour) parts; `text` words a value (money, say) for
    the legend and the centre, which otherwise show the bare count."""
    chart = donut(
        [{"label": label, "value": value, "color": c} for label, value, c in parts]
    )
    if text:
        chart["total_text"] = text(chart["total"])
        for segment in chart["segments"]:
            segment["text"] = text(segment["value"])
    return chart


def send_deck(deck: Deck, title: str, filename: str):
    """Answers the request with `deck` as a 16:9 slide-deck PDF."""
    from helpdesk.utils import send_report_pdf

    send_report_pdf(
        "helpdesk/templates/slides/deck.html",
        deck_context(deck, title),
        filename,
        pdf_options=SLIDE_OPTIONS,
    )


def deck_context(deck: Deck, title: str) -> dict:
    return {
        "title": title,
        "deck": deck,
        "palette": PALETTE,
        "tones": TONE_COLORS,
    }
