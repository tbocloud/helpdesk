"""The CEO report's PDF (docs/ceo-report.md, "The slides"): the page itself, laid out on
slides. The same blocks in the same order and colours as `CeoReport.vue`, from the same
answers (`helpdesk.api.ceo_report`'s parts and scoreboard); nothing is worked out here but
where things go.

wkhtmltopdf's WebKit has no flexbox or grid, so every block's height is known here: blocks
fill a slide from the top, and one that doesn't fit starts the next."""

import math

from frappe import _
from frappe.utils import flt, getdate

from helpdesk.api.dm_report import month_label
from helpdesk.report_slides import COVER, SLIDE_OPTIONS, pages, pick, ring_slice
from helpdesk.slide_canvas import LEFT, WIDTH, columns

TEMPLATE = "helpdesk/templates/slides/ceo_report.html"
TOP, BOTTOM, GAP = 80, 682, 16

# as in desk/src/theme.css (light) and ceoReport.ts: a department's icon, its colour, and
# the brighter one on the dark panel
PARTS = {
    "sales": ("trending-up", "#1d4ed8", "#4f8dff"),
    "finance": ("landmark", "#047857", "#34d399"),
    "people": ("users", "#6d28d9", "#a78bfa"),
    "projects": ("folder-kanban", "#0e7490", "#22d3ee"),
    "support": ("ticket", "#c2410c", "#ff9f43"),
    "marketing": ("megaphone", "#be185d", "#f472b6"),
}
CARD_ICONS = {
    "invoiced": "receipt",
    "collected": "circle-check",
    "outstanding": "hourglass",
    "costs": "wallet",
    "net_cash": "trending-up",
    "cash": "landmark",
    "cover": "shield-check",
    "per_person": "users",
    "new_leads": "user-plus",
    "pipeline": "trending-up",
    "meetings": "calendar-check",
    "proposals": "file-text",
    "won": "trophy",
    "follow_ups": "alarm-clock",
    "people": "users",
    "score": "badge-check",
    "utilization": "gauge",
    "on_time": "list-checks",
    "leave": "plane",
    "need_support": "heart-handshake",
    "open": "folder-kanban",
    "delayed": "calendar-x",
    "progress": "gauge",
    "attention": "triangle-alert",
    "payments": "receipt",
    "amc": "shield-check",
    "tickets": "ticket",
    "resolved": "circle-check",
    "open_tickets": "hourglass",
    "sla": "shield-check",
    "source_leads": "user-plus",
    "best_source": "trophy",
    "published": "megaphone",
    "posts_on_time": "calendar-check",
}
# tone: (colour, its soft background)
TONES = {
    "info": ("#1d4ed8", "#e8f0fe"),
    "success": ("#047857", "#e3f5ee"),
    "warning": ("#a16207", "#fdf3dc"),
    "danger": ("#c81e1e", "#fdeaea"),
    "neutral": ("#5b6474", "#f1f4f7"),
}
NOTE_ICONS = {
    "success": "circle-check",
    "warning": "triangle-alert",
    "danger": "circle-alert",
}
PERSON_COLORS = (
    ("#0e4a5e", "#ddeff4"),
    ("#4c2a9e", "#ede7fb"),
    ("#8f3b0b", "#fdebdd"),
    ("#136b4a", "#e3f5ee"),
    ("#1e4fb8", "#e8f0fe"),
    ("#3b4453", "#e9edf1"),
)
# what the page's Overview picks of the departments (CeoReport.vue)
MONEY_CARDS = ("invoiced", "collected", "net_cash", "cover")
OVERVIEW_CHARTS = (
    ("finance", "money"),
    ("sales", "funnel"),
    ("finance", "owed"),
    ("support", "health"),
    ("projects", "states"),
    ("marketing", "sources"),
)
# rows of people or of the comparison that fit one slide
LIST_ROWS, TABLE_ROWS = 12, 13
PERSON_HEIGHT, BAR_HEIGHT, ROW_HEIGHT = 38, 23, 36
PODIUM_HEIGHT = 384


class Slides:
    """Blocks placed down the slides, each {kind, y, h, ...}."""

    def __init__(self):
        self.slides: list[dict] = []
        self.y = 0

    def start(self, section: str, heading: str):
        """`heading` is the department's (or Overview), at the slide's top."""
        self.slides.append({"section": section, "heading": heading, "blocks": []})
        self.y = TOP

    def add(self, *blocks: dict):
        """`blocks` one under the other and never parted, such as a heading and what it is
        about; on a new slide when they don't fit this one."""
        height = sum(b["h"] + GAP for b in blocks) - GAP
        if self.y > TOP and self.y + height > BOTTOM:
            self.start(self.slides[-1]["section"], self.slides[-1]["heading"])
        for block in blocks:
            self.slides[-1]["blocks"].append({**block, "y": self.y})
            self.y += block["h"] + GAP


def send_deck(deck: dict, filename: str):
    from helpdesk.utils import send_report_pdf

    send_report_pdf(
        TEMPLATE,
        deck,
        filename,
        pdf_options=SLIDE_OPTIONS,
    )


def deck_context(parts: list[dict], board: dict, month: str) -> dict:
    """The whole report: the cover, the page's Overview with `board` (`get_scoreboard`'s
    answer), then each department."""
    slides = Slides()
    slides.start("overview", _("Overview"))
    slides.add({"kind": "hero", "h": 240, "spots": [hero_spot(p) for p in parts]})
    overview(slides, parts, board, month)
    for part in parts:
        department(slides, part)
    return {
        "title": _("CEO report"),
        "month": month,
        "slides": [
            cover_slide(parts),
            *({**slide, **named(slide)} for slide in slides.slides),
        ],
        "left": LEFT,
        "width": WIDTH,
    }


def named(slide: dict) -> dict:
    """A slide's title and sketch for the page picker (report_slides.outline), from the
    blocks on it."""
    kinds = [b["kind"] for b in slide["blocks"]]
    headings = [b["title"] for b in slide["blocks"] if b["kind"] == "heading"]
    first = kinds[0] in ("hero", "band")
    return {
        "kind": "blocks",
        "title": headings[0] if headings and not first else slide["heading"],
        "layout": "tiles"
        if first
        else "table"
        if "table" in kinds
        else "charts"
        if "row" in kinds
        else "notes",
    }


def pick_pages(deck: dict, parts: list[dict], pages: str | None) -> dict:
    """`deck` with the picked slides only; the cover then names the departments it holds."""
    kept = pick(deck["slides"], pages)
    sections = {slide["section"] for slide in kept}
    titles = [p["title"] for p in parts if p["key"] in sections]
    if titles and len(titles) < len(parts):
        kept = [
            {**s, "lede": " · ".join(titles)} if s["kind"] == "cover" else s
            for s in kept
        ]
    return {**deck, "slides": kept}


def cover_slide(parts: list[dict]) -> dict:
    """With the first four figures there are: the later ones stand in for a refused
    part."""
    ready = {(p["key"], c["key"]): c for p in parts for c in p["cards"]}
    wanted = (
        ("finance", "invoiced"),
        ("finance", "cash"),
        ("sales", "won"),
        ("projects", "open"),
        ("people", "people"),
        ("support", "tickets"),
    )
    found = [key for key in wanted if key in ready][:4]
    return {
        "kind": "cover",
        "section": COVER,
        "title": _("Cover"),
        "lede": _("Every department on a few pages."),
        "hero": [(ready[key]["label"], ready[key]["value"]) for key in found],
        "hero_of": [part for part, _card in found],
        "blocks": [],
    }


# ------------------------------------------------------------------ the page's tabs --


def overview(slides: Slides, parts: list[dict], board: dict, month: str):
    by_key = {p["key"]: p for p in parts}
    money = [c for c in by_key["finance"]["cards"] if c["key"] in MONEY_CARDS]
    if money:
        slides.add(heading(_("Money")), *tile_rows(money, 4))
    elif not by_key["finance"]["available"]:
        slides.add(heading(_("Money")), reason(by_key["finance"]["reason"]))
    top_performers(slides, board, month)
    charts = [
        chart_box(chart, PARTS[key][1])
        for key, name in OVERVIEW_CHARTS
        for chart in by_key[key]["charts"]
        if chart["key"] == name
    ]
    add_rows(slides, heading(_("Across the business")), chart_rows(charts))
    changes = [
        change_row(p["title"], card)
        for p in parts
        for card in p["cards"]
        if card["delta"] is not None
    ]
    title = heading(
        _("Against the month before"),
        _(
            "Every figure that has one to compare with. The current month is still running."
        ),
    )
    for rows in pages(changes, TABLE_ROWS) if changes else []:
        slides.add(
            title, {"kind": "table", "h": 44 + ROW_HEIGHT * len(rows), "rows": rows}
        )


def top_performers(slides: Slides, board: dict, month: str):
    """The podium with the two lists beside it; a list too long to stand there goes on
    under or on the next slide."""
    left, right = split(1.3)
    lists = [
        (
            _("Best in each department"),
            [(p, p["department"]) for p in board["departments"]],
        ),
        (
            _("Champion each month"),
            [(p, month_label(getdate(f"{p['month']}-01"))) for p in board["champions"]],
        ),
    ]
    boxes = [
        people_box(title, rows)
        for title, people in lists
        if people
        for rows in pages(people, LIST_ROWS)
    ]
    beside, y = [], 0
    while boxes and y + boxes[0]["h"] <= BOTTOM - TOP - 80:
        box = boxes.pop(0)
        beside.append({**box, "x": right[0], "w": right[1], "dy": y})
        y += box["h"] + GAP
    top = board["top"]
    empty = (
        _("Nobody finished enough work this month to be ranked.")
        if board["closed"]
        else _("Nobody has finished enough work yet to be ranked.")
    )
    main = {
        **podium(
            [(p["name"], str(p["score"]), p["department"] or "") for p in top],
            f"{_('Scoreboard')} · {month}",
            _("Top of the company"),
        ),
        "x": left[0],
        "w": left[1] if beside else WIDTH,
        "dy": 0,
        "empty": "" if top else empty,
    }
    height = main["h"] = max(PODIUM_HEIGHT, y - GAP)
    slides.add(
        heading(_("Top performers")),
        {"kind": "row", "h": height, "boxes": [main, *beside]},
    )
    for pair in pages(boxes, 2) if boxes else []:
        slides.add(side_by_side(pair))
    slides.add(
        text(
            _(
                "Scores count tasks, posts, hours and sales work. Champions are fixed when the month closes, so later changes to its work can move the podium but not the champion."
            )
        )
    )


def department(slides: Slides, part: dict):
    _icon, color, _bright = PARTS[part["key"]]
    slides.start(part["key"], part["title"])
    slides.add({"kind": "band", "h": 104, **hero_spot(part)})
    if not part["available"]:
        slides.add(reason(part["reason"]))
        return
    for row in tile_rows(part["cards"], 3 if len(part["cards"]) % 4 else 4):
        slides.add(row)
    if part["top"] and part["top"]["people"]:
        top = part["top"]
        best = podium(
            [(p["name"], p["value"], p["sub"]) for p in top["people"]],
            top["about"],
            top["title"],
        )
        slides.add(
            {
                "kind": "row",
                "h": best["h"],
                "boxes": [{**best, "x": LEFT, "w": WIDTH, "dy": 0}],
            }
        )
    for row in chart_rows([chart_box(c, color) for c in part["charts"]]):
        slides.add(row)
    if part["missing"]:
        words = " · ".join(missing_text(m) for m in part["missing"])
        slides.add(text(f"{_('Nothing to show this month:')} {words}"))
    title = heading(_("What stands out"), _("Why the department has its status."))
    add_rows(slides, title, note_rows(part["notes"]))


def add_rows(slides: Slides, title: dict, rows: list[dict]):
    """`rows` down the slides, the first never parted from its `title`."""
    if rows:
        slides.add(title, rows[0])
    for row in rows[1:]:
        slides.add(row)


# ----------------------------------------------------------------------- the blocks --


def split(ratio: float) -> list[tuple[int, int]]:
    """(x, width) of two boxes side by side, the first `ratio` times as wide."""
    first = round((WIDTH - GAP) * ratio / (ratio + 1))
    return [(LEFT, first), (LEFT + first + GAP, WIDTH - GAP - first)]


def side_by_side(boxes: list[dict], count: int = 2) -> dict:
    """A row of `count` equal places, every box as tall as the tallest."""
    height = max(b["h"] for b in boxes)
    return {
        "kind": "row",
        "h": height,
        "boxes": [
            {**box, "h": height, "x": x, "w": w, "dy": 0}
            for box, (x, w) in zip(boxes, columns(count, gap=GAP))
        ],
    }


def lines(words: str, width: int, size: float) -> int:
    """How many lines `words` take in `width`, on the safe side for a wide font."""
    return max(1, math.ceil(len(words) * size * 0.56 / width)) if words else 0


def heading(title: str, note: str = "") -> dict:
    return {"kind": "heading", "h": 46 if note else 22, "title": title, "note": note}


def text(words: str) -> dict:
    return {"kind": "text", "h": 18 * lines(words, WIDTH, 13), "text": words}


def reason(words: str) -> dict:
    return {
        "kind": "reason",
        "h": 32 + 20 * lines(words, WIDTH - 70, 15),
        "text": words,
    }


def hero_spot(part: dict) -> dict:
    icon, _color, bright = PARTS[part["key"]]
    status = {
        "success": _("On track"),
        "warning": _("Watch"),
        "danger": _("Act now"),
    }
    ring = part["ring"]
    return {
        "title": part["title"],
        "icon": icon,
        "color": bright,
        "status": status[part["status"]] if part["available"] else _("Not available"),
        "figure": f"{ring['percent']}%" if ring else "—",
        "about": ring["label"]
        if ring
        else _("No figure this month")
        if part["available"]
        else "",
        "ring": arc(ring["percent"]) if ring else None,
    }


def arc(percent: float) -> dict:
    """The page's ring (TargetRing.vue) on a 48 x 48 square: its slice, and where its round
    ends go."""
    angle = 2 * math.pi * percent / 100
    return {
        "path": ring_slice(24, 22.5, 17.5, 0, angle) if percent else "",
        "x": round(24 + 20 * math.sin(angle), 2),
        "y": round(24 - 20 * math.cos(angle), 2),
    }


def tile_rows(cards: list[dict], count: int) -> list[dict]:
    if not cards:
        return []
    return [
        side_by_side([tile(card, (WIDTH - GAP) // count) for card in row], count)
        for row in pages(cards, count)
    ]


def tile(card: dict, width: int) -> dict:
    color, soft = TONES[card["tone"] or "info"]
    sub_lines = lines(card["sub"], width - 48, 13)
    height = 92 + (22 if card["delta_text"] else 0) + 18 * sub_lines
    return {
        "kind": "tile",
        "h": max(height, 116),
        "label": card["label"],
        "value": card["value"],
        # a long figure (an amount in crores) gets smaller instead of being cut
        "size": min(25, int((width - 48) / max(len(card["value"]) * 0.62, 1))),
        "delta_text": card["delta_text"],
        "arrow": card["delta"] and ("arrow-up" if card["delta"] > 0 else "arrow-down"),
        "sub": card["sub"],
        "icon": CARD_ICONS.get(card["key"]),
        "color": color,
        "soft": soft,
    }


def chart_rows(boxes: list[dict]) -> list[dict]:
    return [side_by_side(pair) for pair in pages(boxes, 2)] if boxes else []


def chart_box(chart: dict, color: str) -> dict:
    """A chart as the page draws it: `color`, the department's, where no tone means
    anything."""
    donut = chart["kind"] == "donut"
    rows = chart["rows"]
    top = max((flt(r["value"]) for r in rows), default=0) or 1
    body = max(166, 24 * len(rows)) if donut else BAR_HEIGHT * len(rows)
    return {
        "kind": "chart",
        "h": 58 + body + (22 if chart["note"] else 0),
        "title": chart["title"],
        "note": chart["note"],
        "accent": color,
        "donut": donut_slices(rows) if donut else None,
        "total": f"{sum(flt(r['value']) for r in rows):g}",
        # the figures' column fits the longest one, so every bar starts and ends in line
        "figures": 14 + round(8 * max((len(r["text"]) for r in rows), default=0)),
        "rows": [
            {
                "label": r["label"],
                "text": r["text"],
                "share": round(flt(r["value"]) * 100 / top, 1),
                "color": color
                if r["tone"] == "info" and not donut
                else TONES[r["tone"]][0],
            }
            for r in rows
        ],
    }


def donut_slices(rows: list[dict]) -> list[dict]:
    total = sum(flt(r["value"]) for r in rows) or 1
    slices, start = [], 0.0
    for row in rows:
        sweep = 2 * math.pi * flt(row["value"]) / total
        slices.append(
            {
                "path": ring_slice(80, 75, 56, start, sweep),
                "color": TONES[row["tone"]][0],
            }
        )
        start += sweep
    return slices


def podium(people: list[tuple], eyebrow: str, title: str) -> dict:
    """`people`: up to three (name, figure, words under it), the first first."""
    spots = [
        {
            "place": place,
            "height": height,
            "person": person(people[place - 1][0]) if len(people) >= place else None,
            "value": people[place - 1][1] if len(people) >= place else "",
            "note": people[place - 1][2] if len(people) >= place else "",
        }
        for place, height in ((2, 118), (1, 150), (3, 86))
    ]
    return {
        "kind": "podium",
        "h": PODIUM_HEIGHT,
        "eyebrow": eyebrow,
        "title": title,
        "spots": spots,
        "empty": "",
    }


def people_box(title: str, rows: list[tuple]) -> dict:
    return {
        "kind": "people",
        "h": 56 + PERSON_HEIGHT * len(rows),
        "title": title,
        "rows": [
            {**person(p["name"]), "label": label, "score": p["score"]}
            for p, label in rows
        ],
    }


def person(name: str) -> dict:
    """The initials and colour PersonAvatar.vue gives a name."""
    code = 0
    for letter in name:
        unit = int.from_bytes(letter.encode("utf-16-le")[:2], "little")
        code = (code * 31 + unit) & 0xFFFFFFFF
    signed = code - 0x100000000 if code & 0x80000000 else code
    color, soft = PERSON_COLORS[abs(signed) % len(PERSON_COLORS)]
    return {
        "name": name,
        "initials": "".join(w[0] for w in name.split()[:2]).upper(),
        "color": color,
        "soft": soft,
    }


def note_rows(notes: list[dict]) -> list[dict]:
    if not notes:
        return []
    labels = {"success": _("Good"), "warning": _("Watch"), "danger": _("Act now")}
    boxes = [
        {
            "kind": "note",
            "h": 52 + 19 * lines(n["text"], WIDTH // 2 - 90, 14),
            "text": n["text"],
            "label": labels[n["tone"]],
            "icon": NOTE_ICONS[n["tone"]],
            "color": TONES[n["tone"]][0],
            "soft": TONES[n["tone"]][1],
        }
        for n in notes
    ]
    return [side_by_side(pair) for pair in pages(boxes, 2)]


def missing_text(missing: dict) -> str:
    label, why = missing["label"], (missing["reason"] or "").rstrip(".")
    return f"{label} ({why})" if why else label


def change_row(title: str, card: dict) -> dict:
    return {
        "figure": card["label"],
        "department": title,
        "now": card["value"],
        "before": card["before_text"],
        "change": change_text(card),
    }


def change_text(card: dict) -> str:
    """A card's change in the page's words (`changeText` in CeoComparison.vue)."""
    delta, before = card["delta"], card["before"]
    if not delta:
        return _("Same")
    way = "↑" if delta > 0 else "↓"
    # a share moves by points: 23% to 9% is 14 points down, not 61%
    if card["value"].endswith("%"):
        return f"{way} " + _("{0} pts").format(f"{abs(delta):g}")
    if not before:
        return f"{way} " + _("from 0")
    return f"{way} {int(abs(delta) / abs(before) * 100 + 0.5)}%"
