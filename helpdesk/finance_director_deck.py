"""The Finance monthly report's PDF (docs/finance-monthly-report.md, "The PDF"): the slides
`helpdesk.api.finance_director.slides` words for the page, placed on 1280 x 720 pages as
the Finance Director's sample lays them out. Nothing is worked out here but where things
go, so the PDF shows the page's own figures.

A slide's rows go down the page: number cards at their own height, tables at theirs, and
chart cards share what is left. A table longer than the room carries on over as many
slides as it needs, each titled "(1 of 3)", and breaks before the footer."""

from frappe import _

from helpdesk import slide_canvas as c
from helpdesk.report_slides import SLIDE_OPTIONS

TEMPLATE = "helpdesk/templates/slides/finance_report.html"
LEFT, WIDTH = 46, 1188
TOP, BOTTOM, GAP = 102, 676, 13
TILE_H = 86
CHART_MIN, CHART_MAX = 190, 300
ROW_H, HEAD_H = 29, 27
COMPACT_ROW_H, COMPACT_HEAD_H = 20, 22
CARD_TITLE = 34
INK, SLATE, MUTED, RULE = "#0f172a", "#334155", "#64748b", "#e5e9f0"
TRACK = "#eef1f5"
TONES = {"good": "#047857", "bad": "#c81e1e"}
# a badge's words, fill and edge by its tone
BADGES = {
    "good": ("#047857", "#e6f4ee", "#e6f4ee"),
    "info": ("#1d4ed8", "#e8efff", "#e8efff"),
    "warn": ("#a15c07", "#fdf0d8", "#fdf0d8"),
    "bad": ("#c81e1e", "#fde8e8", "#fde8e8"),
}


def send_deck(context: dict, filename: str):
    from helpdesk.utils import send_report_pdf

    send_report_pdf(TEMPLATE, context, filename, pdf_options=SLIDE_OPTIONS)


def deck_context(report: dict, slides: list[dict]) -> dict:
    eyebrow = " · ".join(
        part
        for part in (
            _("Finance monthly report"),
            report.get("company"),
            report["label"],
        )
        if part
    )
    return {
        "title": _("Finance monthly report"),
        "eyebrow": eyebrow,
        "foot": _("Confidential: internal finance report") + " · " + report["label"],
        "slides": [page for slide in slides for page in place(slide)],
    }


def span_boxes(blocks: list[dict]) -> list[tuple[int, int]]:
    """(x, width) of a row's blocks by their spans of 12."""
    total = sum(b.get("span") or 12 for b in blocks)
    edges, seen = [0], 0
    for b in blocks:
        seen += b.get("span") or 12
        edges.append(round(seen * (WIDTH + GAP) / max(total, 12)))
    return [(LEFT + a, right - a - GAP) for a, right in zip(edges, edges[1:])]


def layout(blocks: list[dict]) -> str:
    """What a slide's sketch shows in the page picker (report_slides.outline)."""
    kinds = {b["kind"] for b in blocks}
    if "table" in kinds and "panel" not in kinds:
        return "table"
    if "review" in kinds:
        return "review"
    if "panel" in kinds:
        return "charts"
    return "tiles" if "tile" in kinds else "notes"


# ------------------------------------------------------------------ the slides --


def place(slide: dict) -> list[dict]:
    """One slide of the page as one or more PDF slides."""
    rows = slide["rows"]
    fixed = {i: natural_height(row["blocks"]) for i, row in enumerate(rows)}
    charts = [i for i, h in fixed.items() if h is None]
    # a table that doesn't fit carries on: the slide keeps what fits of it
    room = BOTTOM - TOP - GAP * (len(rows) - 1) - sum(h for h in fixed.values() if h)
    chart_h = max(CHART_MIN, min(CHART_MAX, room // len(charts))) if charts else 0
    out, y, blocks = [], TOP, []
    title = slide["title"]
    for i, row in enumerate(rows):
        boxes = span_boxes(row["blocks"])
        if fixed[i] is None:
            for box, b in zip(boxes, row["blocks"]):
                blocks += draw(b, box, y, chart_h)
            y += chart_h + GAP
            continue
        only_table = len(row["blocks"]) == 1 and row["blocks"][0]["kind"] == "table"
        if only_table and not row["blocks"][0].get("plain"):
            table = row["blocks"][0]
            found = table_pages(table, BOTTOM - y)
            for n, places in enumerate(found):
                if n:
                    out.append(blocks)
                    blocks, y = [], TOP
                last = n == len(found) - 1
                blocks += table_blocks(table, places, boxes[0], y, last)
                lines = len(page_lines(table, places, last)[0])
                y += table_height(table, lines) + GAP
            continue
        for box, b in zip(boxes, row["blocks"]):
            blocks += draw(b, box, y, fixed[i])
        y += fixed[i] + GAP
    out.append(blocks)
    return [
        {
            "kind": "slide",
            "section": slide["section"],
            "layout": layout(page),
            "title": _("{0} ({1} of {2})").format(title, n + 1, len(out))
            if len(out) > 1
            else title,
            "note": slide["note"],
            "blocks": page,
        }
        for n, page in enumerate(out)
    ]


def natural_height(blocks: list[dict]) -> int | None:
    """The row's height when its blocks set it; None for chart cards, which share the rest."""
    kinds = {b["kind"] for b in blocks}
    if kinds == {"tiles"}:
        return TILE_H
    if kinds <= {"mix", "bars", "columns"}:
        if any(b["kind"] == "bars" and b.get("table") for b in blocks):
            return None
        if all(b["kind"] == "bars" and b["span"] == 12 for b in blocks):
            return CARD_TITLE + 24 * max(len(b["rows"]) for b in blocks) + 14
        return None
    if kinds == {"ageing"}:
        return 100 + 34 + 5 * 32 + 10
    if kinds == {"review"}:
        return CARD_TITLE + 20 + 4 * 27 + 10
    if kinds == {"follow"}:
        return CARD_TITLE + 24 * len(blocks[0]["lines"]) + 14
    if kinds == {"table"}:
        if len(blocks) == 1 and not blocks[0].get("plain"):
            return table_height(blocks[0], all_lines(blocks[0]))
        return max(plain_height(b) for b in blocks)
    return None


# ---------------------------------------------------------------------- blocks --


def draw(b: dict, box, y, h) -> list[dict]:
    x, w = box
    kind = b["kind"]
    if kind == "tiles":
        return tiles(b, y)
    if kind == "mix":
        return [mix(b, x, y, w, h)]
    if kind == "bars":
        return bars(b, x, y, w, h)
    if kind == "columns":
        return [columns(b, x, y, w, h)]
    if kind == "ageing":
        return [ageing(b, x, y, w, h)]
    if kind == "review":
        return [review(b, x, y, w, h)]
    if kind == "follow":
        return [follow(b, x, y, w, h)]
    if kind == "table":
        return plain_table(b, x, y, w, h)
    return []


def tiles(b: dict, y) -> list[dict]:
    boxes = c.columns(len(b["tiles"]), LEFT, WIDTH, GAP)
    out = []
    for (x, w), t in zip(boxes, b["tiles"]):
        value = str(t["value"])
        size = 24
        while size > 14 and len(value) * size * 0.6 > w - 26:
            size -= 1
        out.append(
            {
                "kind": "tile",
                "x": x,
                "y": y,
                "w": w,
                "h": TILE_H,
                "label": t["label"],
                "value": value,
                "sub": t["sub"],
                "bar": t["bar"],
                "strong": t["strong"],
                "size": size,
            }
        )
    return out


def card(title, x, y, w, h, legend=()) -> dict:
    box = c.panel(x, y, w, h, title, [(k["label"], k["color"]) for k in legend])
    return box


def empty(box, message):
    c.text(
        box, 17, box["h"] / 2 - 10, box["w"] - 34, message, "center", 13, MUTED, h=20
    )


def mix(b: dict, x, y, w, h) -> dict:
    """Quoted and converted per department, then the expense split by department."""
    box = card(b["title"], x, y, w, h)
    inner = w - 34
    at = 40
    if b.get("empty"):
        c.text(box, 17, at + 30, inner, b["empty"], "center", 13, MUTED, h=20)
        at += 80
    else:
        for g in b["groups"]:
            c.text(box, 17, at, inner * 0.45, g["label"], size=12, color=INK, bold=True)
            c.text(
                box,
                17 + inner * 0.35,
                at,
                inner * 0.65,
                f"{g['summary']} · {g['converted']} · {g['rate']}",
                "right",
                11,
                SLATE,
            )
            at += 20
            for bar in g["bars"]:
                length = max(
                    inner * 0.62 * bar["share"] / 100, 3 if bar["value"] else 0
                )
                c.rect(box, 17, at + 1, length, 13, bar["color"], 2)
                c.text(
                    box,
                    17 + length + 7,
                    at,
                    inner * 0.45,
                    bar["text"],
                    size=11,
                    color=INK,
                )
                at += 18
            at += 6
    split = b["split"]
    c.line(box, 17, at, w - 17, at, RULE)
    at += 8
    c.text(box, 17, at, inner * 0.6, split["label"], size=12, color=INK, bold=True)
    c.text(box, 17 + inner * 0.5, at, inner * 0.5, split["total"], "right", 11, SLATE)
    at += 20
    left = 17
    for part in split["parts"]:
        length = inner * part["share"] / 100
        if length > 0:
            c.rect(box, left, at, max(length - 2, 1), 12, part["color"], 0)
        left += length
    if not any(p["share"] for p in split["parts"]):
        c.rect(box, 17, at, inner, 12, TRACK, 0)
    at += 18
    third = inner / 3
    for i, part in enumerate(split["parts"]):
        px = 17 + third * i
        c.rect(box, px, at + 3, 9, 9, part["color"], 2)
        c.text(
            box,
            px + 13,
            at,
            third - 15,
            f"{part['label']} {part['text']}",
            size=11,
            color=SLATE,
        )
    return box


def bars(b: dict, x, y, w, h) -> list[dict]:
    """Bars, and under them the accounts' table when the card has one."""
    box = card(b["title"], x, y, w, h, b["legend"])
    out = [box]
    if b.get("empty"):
        empty(box, b["empty"])
        return out
    rows = [
        {
            "name": r["label"],
            "parts": [(p["share"], p["color"]) for p in r["parts"]],
            "text": r["text"],
        }
        for r in b["rows"]
    ]
    name_w = min(max(110, w * 0.28), 190)
    if b.get("table"):
        hbars(box, rows, 36, 24, name_w)
        chart_h = 36 + 24 * len(rows) + 6
        t = b["table"]
        fit = max(int((h - chart_h - 12 - 24) // 22), 0)
        out += grid(t, t["rows"][:fit], x + 14, y + chart_h, w - 28, 22, 24)
    else:
        top_y = 54 if b["legend"] else 38
        pitch = min(28 if len(rows) <= 5 else 22, (h - top_y - 10) / max(len(rows), 1))
        hbars(box, rows, top_y, pitch, name_w)
    return out


def hbars(box, rows: list[dict], top_y, pitch, name_w, text_w=96):
    """Bars with their names on the left and their figures on the right; each part's
    length is its share of the longest bar."""
    x = 17 + name_w + 8
    width = box["w"] - x - text_w - 17
    thick = min(11, pitch * 0.5)
    for i, r in enumerate(rows):
        middle = top_y + pitch * i + pitch / 2
        c.text(box, 17, middle - 8, name_w, r["name"], size=12, color=SLATE)
        c.rect(box, x, middle - thick / 2, width, thick, TRACK, 3)
        at = x
        shown = [(v, color) for v, color in r["parts"] if v > 0]
        for value, color in shown:
            length = max(width * min(value, 100) / 100, 2.5)
            c.rect(
                box,
                at,
                middle - thick / 2,
                length - (1.5 if len(shown) > 1 else 0),
                thick,
                color,
                3,
            )
            at += length
        c.text(
            box,
            box["w"] - 17 - text_w,
            middle - 8,
            text_w,
            r["text"],
            "right",
            12,
            INK,
            True,
        )


def columns(b: dict, x, y, w, h) -> dict:
    """Grouped columns over the labels, on a round axis."""
    box = card(b["title"], x, y, w, h, b["legend"])
    if b.get("empty"):
        empty(box, b["empty"])
        return box
    plot_x, plot_w = 52, w - 52 - 17
    plot_y = 58 if b["legend"] else 42
    plot_h = h - plot_y - 30
    ticks = b["ticks"]
    for i, tick in enumerate(ticks):
        ty = plot_y + plot_h - plot_h * i / (len(ticks) - 1)
        c.line(box, plot_x, ty, plot_x + plot_w, ty, RULE if i else "#cbd5e1", 1)
        c.text(box, 10, ty - 8, plot_x - 16, tick["label"], "right", 10, MUTED)
    n = max(len(b["labels"]), 1)
    group = plot_w / n
    count = max(len(b["series"]), 1)
    bar_w = min(20, group * 0.72 / count)
    for i, label in enumerate(b["labels"]):
        gx = plot_x + group * i + (group - bar_w * count - 3 * (count - 1)) / 2
        for k, series in enumerate(b["series"]):
            value = series["values"][i]
            bh = plot_h * min(value, 100) / 100
            c.rect(
                box,
                gx + k * (bar_w + 3),
                plot_y + plot_h - bh,
                bar_w,
                bh,
                series["color"],
                2,
            )
        c.text(
            box,
            plot_x + group * i,
            plot_y + plot_h + 7,
            group,
            label,
            "center",
            10.5,
            MUTED,
        )
    return box


def ageing(b: dict, x, y, w, h) -> dict:
    box = card(b["title"], x, y, w, h)
    inner = w - 34
    c.text(box, 17, 36, inner, b["total"], size=25, color=INK, bold=True, h=32)
    at, left = 76, 17
    shown = [band for band in b["bands"] if band["share"] > 0]
    for band in shown:
        length = inner * band["share"] / 100
        c.rect(box, left, at, max(length - 2, 1.5), 24, band["color"], 3)
        left += length
    if not shown:
        c.rect(box, 17, at, inner, 24, TRACK, 3)
    at += 40
    cols = (
        (17, inner * 0.4, "left"),
        (17 + inner * 0.4, inner * 0.2, "right"),
        (17 + inner * 0.6, inner * 0.27, "right"),
        (17 + inner * 0.87, inner * 0.13, "right"),
    )
    for (cx, cw, align), label in zip(
        cols, (_("Overdue by"), b["counted"], _("Amount"), _("Share"))
    ):
        c.text(box, cx, at, cw, label, align, 10.5, MUTED)
    at += 20
    c.line(box, 17, at, w - 17, at, RULE, 1)
    for band in b["bands"]:
        middle = at + 16
        c.rect(box, 17, middle - 4.5, 9, 9, band["color"], 2)
        c.text(box, 32, middle - 8, cols[0][1] - 15, band["label"], size=12, color=INK)
        c.text(box, cols[1][0], middle - 8, cols[1][1], band["count"], "right", 12, INK)
        c.text(
            box,
            cols[2][0],
            middle - 8,
            cols[2][1],
            band["amount"],
            "right",
            12,
            INK,
            True,
        )
        c.text(
            box,
            cols[3][0],
            middle - 8,
            cols[3][1],
            band["share_text"],
            "right",
            12,
            SLATE,
        )
        at += 32
        c.line(box, 17, at, w - 17, at, RULE, 1)
    return box


def review(b: dict, x, y, w, h) -> dict:
    box = card(b["title"], x, y, w, h)
    inner = w - 34
    label_w = inner * 0.34
    col_w = (inner - label_w) / 3
    at = 36
    for i, label in enumerate(b["labels"]):
        c.text(box, 17 + label_w + col_w * i, at, col_w, label, "right", 10.5, MUTED)
    at += 18
    for row in b["rows"]:
        c.line(box, 17, at, w - 17, at, RULE, 1)
        c.text(box, 17, at + 6, label_w, row["label"], size=12, color=INK)
        tones = row.get("tones") or [None, None, None]
        for i, key in enumerate(("now", "before", "till")):
            c.text(
                box,
                17 + label_w + col_w * i,
                at + 6,
                col_w,
                row[key],
                "right",
                12,
                TONES.get(tones[i]) or (INK if i == 0 else SLATE),
                i == 0,
            )
        at += 27
    return box


def follow(b: dict, x, y, w, h) -> dict:
    box = card(b["title"], x, y, w, h)
    at = 36
    for line in b["lines"]:
        c.text(box, 17, at, 70, line["lead"], size=12, color=INK, bold=True)
        c.text(box, 82, at, w - 99, line["text"], size=12, color=SLATE)
        at += 24
    return box


# ---------------------------------------------------------------------- tables --


def row_size(b: dict) -> tuple[int, int]:
    return (COMPACT_ROW_H, COMPACT_HEAD_H) if b.get("compact") else (ROW_H, HEAD_H)


def table_height(b: dict, lines: int) -> int:
    row_h, head_h = row_size(b)
    return head_h + row_h * max(lines, 1)


def all_lines(b: dict) -> int:
    return len(b["rows"]) + (1 if b.get("total") else 0)


def table_pages(b: dict, room: int) -> list[list[int]]:
    """The table's rows a slide at a time, as their places: the first slide has `room`,
    the next ones a whole slide. A long list (`page_total`) keeps a line on each for what
    that slide adds up to; any other table ends with its total."""
    row_h, head_h = row_size(b)
    count, per_page = len(b["rows"]), b.get("page_total")
    extra = 1 if (per_page or b.get("total")) else 0
    found, start = [], 0
    while True:
        fits = max(int((room - head_h) // row_h), extra + 1)
        if not per_page and count - start + extra <= fits:
            found.append(list(range(start, count)))
            return found
        take = fits - 1 if per_page else fits
        if not per_page and start + take >= count:
            # the rest of the rows fill the slide: the last goes on with the total
            take = count - start - 1
        found.append(list(range(start, min(start + take, count))))
        start += take
        if start >= count:
            return found
        room = BOTTOM - TOP


def page_lines(b: dict, places: list[int], last: bool) -> tuple[list, bool]:
    """The slide's rows of the table, and whether the last of them is a total."""
    rows = [b["rows"][i] for i in places]
    if b.get("page_total") and rows:
        from helpdesk.api.finance_director import full

        amount = sum(b["amounts"][i] for i in places)
        line = [{"text": "", "bold": True} for _col in b["columns"]]
        line[0] = {"text": _("This page"), "bold": True}
        line[1] = {"text": _("{0} bills").format(len(places)), "bold": True}
        line[-1] = {"text": full(amount, b["currency"]), "bold": True}
        return rows + [line], True
    if last and b.get("total") and (rows or b["rows"] == []):
        return rows + [b["total"]], True
    return rows, False


def table_blocks(b: dict, places: list[int], box, y, last: bool) -> list[dict]:
    x, w = box
    row_h, head_h = row_size(b)
    rows, total = page_lines(b, places, last)
    if not b["rows"] and b.get("empty"):
        rows = [
            [{"text": b["empty"], "muted": True}]
            + [{"text": ""}] * (len(b["columns"]) - 1)
        ]
        total = False
    return grid(b, rows, x, y, w, row_h, head_h, total=total)


def cell_of(value: dict) -> dict:
    """A cell of the page's table as slide_canvas draws it, with its dot and badge."""
    tone = value.get("tone")
    badge = value.get("badge")
    color = TONES.get(tone) if tone else (MUTED if value.get("muted") else None)
    out = c.cell(
        value.get("text") or "",
        color,
        bool(value.get("bold")),
        bar=value.get("bar"),
        bar_color="#0e7490",
    )
    if badge:
        ink, fill, edge = BADGES[badge]
        out["badge"] = {
            "text": value.get("text") or "",
            "color": ink,
            "fill": fill,
            "edge": edge,
        }
        out["text"] = ""
    out["dot"] = value.get("dot")
    if value.get("bar") is not None:
        out["text"] = ""
    return out


def grid(
    b: dict, rows: list, x, y, w, row_h, head_h, total=False, plain=False
) -> list[dict]:
    cols = [(col["label"], col["weight"], col["align"]) for col in b["columns"]]
    lined = []
    for i, row in enumerate(rows):
        is_total = total and i == len(rows) - 1
        lined.append(
            {"cells": [cell_of(v) for v in row], "total": is_total, "h": row_h}
        )
    block = c.table(x, y, w, cols, lined, row_h, head_h)
    block["plain"] = plain
    if plain:
        block["shapes"] = []
        at = head_h
        c.rect(block, 0, at - 1, w, 1, RULE, 0)
        for row in block["rows"]:
            at += row["h"]
            c.rect(block, 0, at - 1, w, 1, RULE, 0)
    return [block]


def plain_height(b: dict) -> int:
    rows = len(b["rows"]) or 1
    return CARD_TITLE + 22 + 24 * rows + 10


def plain_table(b: dict, x, y, w, h) -> list[dict]:
    """A small table in a white card with its title, as on the overview slides."""
    box = card(b["title"] or "", x, y, w, h)
    if b.get("note"):
        box["note"] = b["note"]
    out = [box]
    rows = b["rows"]
    if not rows:
        empty(box, b.get("empty") or "")
        return out
    fit = max(int((h - CARD_TITLE - 22 - 8) // 24), 1)
    out += grid(b, rows[:fit], x + 14, y + CARD_TITLE, w - 28, 24, 22, plain=True)
    return out
