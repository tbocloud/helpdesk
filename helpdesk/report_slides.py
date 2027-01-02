"""The reports' slide-deck PDFs (docs/sales-reports.md, "The download"): wide 16:9 pages
with number cards, donut and bar charts, drawn by `helpdesk/templates/slides/`.

wkhtmltopdf's WebKit has no flexbox, grid or canvas, so the charts are inline SVG and every
row of boxes is a table; the geometry is worked out here, not in the template."""

import math
from collections import Counter
from zlib import crc32

import frappe
from frappe import _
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
# the column chart's plot, under which every seventh day's date is written
COLUMNS_HEIGHT = 300
COLUMNS_LABELS = 28


def color(index: int) -> str:
    return PALETTE[index % len(PALETTE)]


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


# the slides of a deck that belong to none of its report's sections
COVER, CLOSING = "cover", "closing"


class Deck:
    """A report's slides, for `helpdesk/templates/slides/deck.html`. Every text is
    worded by the caller (translated, numbers formatted); the deck only lays them out.

    Slide kinds: `cover`, `tiles` (number cards, with an optional chart under them),
    `charts` (up to three chart cards side by side: a ring, bars or columns each),
    `table` (split over as many slides as it needs), `review` (cards of this month
    against last), `notes`, `heat` (a weekday by time-of-day grid).

    `large` sets the type at presentation size (the Client report, which is shown to
    the client), with fewer table rows to a slide to make room. `section` changes the
    running head and foot for the slides added after it, for a deck that carries
    another report's slides (the Digital Marketing report's client pages).

    `sections` keeps to the report's sections someone picked (all of them without):
    `part` says which one the slides added after it belong to, and those of a section
    left out are skipped."""

    TABLE_ROWS = 11
    LARGE_TABLE_ROWS = 8

    def __init__(
        self,
        eyebrow: str,
        foot: str,
        large: bool = False,
        sections: set[str] | None = None,
    ):
        self.eyebrow = eyebrow
        self.foot = foot
        self.large = large
        self.sections = sections
        self.current: str | None = None
        self.slides: list[dict] = []

    def has(self, section: str | None) -> bool:
        return not section or self.sections is None or section in self.sections

    def part(self, section: str):
        self.current = section
        return self

    def add(self, kind: str, title: str = "", note: str | None = None, **parts):
        if not self.has(self.current):
            return self
        self.slides.append(
            {
                "kind": kind,
                "section": self.current or COVER,
                "title": title,
                "note": note,
                "eyebrow": self.eyebrow,
                "foot": self.foot,
                **parts,
            }
        )
        return self

    def section(self, eyebrow: str, foot: str):
        self.eyebrow = eyebrow
        self.foot = foot
        return self

    def cover(
        self,
        kicker: str,
        title: str,
        lede: str,
        hero: list[tuple],
        hero_section: str | None = None,
    ):
        """`hero`: up to four (label, value) headline numbers; they are the
        `hero_section`'s, and go when no slide of it is kept (`pick`)."""
        hero = hero[:4]
        return self.add(
            "cover",
            title,
            kicker=kicker,
            lede=lede,
            hero=hero,
            hero_of=[hero_section] * len(hero) if hero_section else None,
        )

    def tiles(
        self,
        title: str,
        note: str | None,
        tiles: list[dict],
        chart=None,
        per_row: int = 4,
    ):
        """`tiles`: {label, value, sub?, tone?, chip?, split?}, `per_row` to a row;
        `chip` a change beside the value ({text, tone}), `split` the value's parts under
        it ({label, value, color, chip?}); `chart` an optional {title, kind, data,
        height?} card under them."""
        for i, tile in enumerate(tiles):
            tile.setdefault("sub", "")
            tile["accent"] = TONE_COLORS[tile["tone"]] if tile.get("tone") else color(i)
        rows = [tiles[i : i + per_row] for i in range(0, len(tiles), per_row)]
        return self.add("tiles", title, note, rows=rows, chart=chart, per_row=per_row)

    def charts(self, title: str, note: str | None, *cards: dict):
        """Up to three chart cards: {title, kind: "donut" | "bars" | "columns", data,
        center?, accent?, empty}."""
        return self.add("charts", title, note, cards=[c for c in cards if c][:3])

    def table(
        self,
        title: str,
        note: str | None,
        columns: list[dict],
        rows: list[dict],
        empty: str,
        size: int | None = None,
    ):
        """`columns`: {key, label, num?, width?, wrap?} (`wrap` lets a number column of a set
        width break its label over lines); `rows`: dicts of words. One slide per `size`
        rows; a single slide saying `empty` when there are none."""
        size = size or (self.LARGE_TABLE_ROWS if self.large else self.TABLE_ROWS)
        for page in pages(rows, size):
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

    def heat(self, title: str, note: str | None, grid: dict, callout: str, empty: str):
        """`grid`: {hours: [label], rows: [{day, cells: [{level, text} | None]}]}, each
        cell's `level` 0 to 3, from the faintest shade; `callout` a line under it."""
        return self.add("heat", title, note, grid=grid, callout=callout, empty=empty)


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


def columns(
    values: list,
    labels: list[str],
    fill: str,
    width: int,
    plot: int = COLUMNS_HEIGHT,
    mark_every: int = 7,
) -> dict:
    """A column per value, as SVG rectangles `width` wide and `plot` tall at the
    largest, each `mark_every`th labelled under its column (the first from its left
    edge, so it isn't cut); a day of 0 gets no column but keeps its place."""
    top = max((flt(v) for v in values), default=0)
    step = width / len(values) if values else 0
    gap = min(step * 0.25, 4)
    bars = []
    for i, (value, label) in enumerate(zip(values, labels)):
        height = round(flt(value) * plot / top, 1) if top else 0
        bars.append(
            {
                "x": round(i * step + gap / 2, 1),
                "y": round(plot - height, 1),
                "w": round(step - gap, 1),
                "h": height,
                "label": label if i % mark_every == 0 else "",
                "anchor": "start" if i == 0 else "middle",
                "mid": round(gap / 2 if i == 0 else i * step + step / 2, 1),
            }
        )
    return {
        "width": width,
        "plot": plot,
        "height": plot + COLUMNS_LABELS,
        "fill": fill,
        "top": top,
        "bars": bars,
    }


def whole(amount, currency) -> str:
    """An amount in whole units, for a slide's big figures."""
    from frappe.utils import fmt_money

    return fmt_money(flt(amount), 0, currency)


def number(value) -> str:
    """A count with the site's thousands separators (3,361; 1,00,000 in India)."""
    from frappe.utils import fmt_money

    return fmt_money(flt(value), 0)


def short_money(amount, currency) -> str:
    """An amount in a few characters, for a big figure: ₹6.45L or ₹1.2Cr in rupees,
    $12.5K or $3.4M otherwise; under a thousand in full."""
    import frappe

    amount = flt(amount)
    units = (
        ((1e7, "Cr"), (1e5, "L"), (1e3, "K"))
        if currency == "INR"
        else ((1e9, "B"), (1e6, "M"), (1e3, "K"))
    )
    size, suffix = next(((s, u) for s, u in units if abs(amount) >= s), (1, ""))
    if not suffix:
        return whole(amount, currency)
    symbol = (
        frappe.db.get_value("Currency", currency, "symbol", cache=True) or currency
        if currency
        else ""
    )
    return f"{symbol}{amount / size:.2f}".rstrip("0").rstrip(".") + suffix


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


def read_sections(sections: str | None, known) -> set[str]:
    """The sections a download holds, from their names with commas ("summary,hours");
    all the report's (`known`) without any. An unknown one is refused."""
    picked = {name.strip() for name in (sections or "").split(",") if name.strip()}
    if picked - set(known):
        frappe.throw(_("Unknown report section."), frappe.ValidationError)
    return picked or set(known)


def slide_ids(slides: list[dict]) -> list[str]:
    """What a download's `pages` calls each slide: its section, and a short code of its
    title and of how many before it have the same one, so that it stays the same while the
    figures on it move."""
    seen = Counter()
    ids = []
    for slide in slides:
        place = (slide["section"], slide["title"])
        seen[place] += 1
        code = crc32(f"{slide['title']}|{seen[place]}".encode())
        ids.append(f"{slide['section']}.{code:08x}")
    return ids


def outline(slides: list[dict]) -> list[dict]:
    """A deck's slides for ChoosePagesDialog: each one's id, section, title (numbered when
    several have the same one) and the `layout` and `charts` its sketch shows."""
    places = [(slide["section"], slide["title"]) for slide in slides]
    total, seen = Counter(places), Counter()
    listed = []
    for slide, place, name in zip(slides, places, slide_ids(slides)):
        seen[place] += 1
        listed.append(
            {
                "id": name,
                "section": slide["section"],
                "title": _("{0} ({1} of {2})").format(
                    slide["title"], seen[place], total[place]
                )
                if total[place] > 1
                else slide["title"],
                "layout": slide.get("layout") or slide["kind"],
                "charts": [card["kind"] for card in slide.get("cards") or []]
                if slide.get("kind") == "charts"
                else [],
            }
        )
    return listed


def pick(slides: list[dict], pages: str | None) -> list[dict]:
    """The slides named in `pages` (`slide_ids`, with commas), or all without any. One that
    isn't there any more is refused: the figures moved since the pages were picked. A
    cover keeps only the headline figures whose section (`hero_of`) still has a slide."""
    wanted = {name.strip() for name in (pages or "").split(",") if name.strip()}
    if not wanted:
        return slides
    ids = slide_ids(slides)
    if wanted - set(ids):
        frappe.throw(
            _("The report has changed since you chose its pages. Choose them again."),
            frappe.ValidationError,
        )
    kept = [slide for slide, name in zip(slides, ids) if name in wanted]
    sections = {slide["section"] for slide in kept}
    return [
        {
            **slide,
            "hero": [
                figure
                for figure, section in zip(slide["hero"], slide["hero_of"])
                if section in sections
            ],
        }
        if slide.get("hero_of")
        else slide
        for slide in kept
    ]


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
