"""Blocks for slides whose every card, chart and table has its place on the page, so they
line up from slide to slide (helpdesk/templates/slides/project_report.html draws them).

All positions are pixels on the 1280 x 720 page (a panel's own content counts from the
panel's corner). wkhtmltopdf's WebKit has no flexbox or grid, and a table that grows with
its text would push the rest off the slide, so heights are fixed and long names are cut."""

import math

from frappe.utils import cint, flt

LEFT, WIDTH = 52, 1176
TOP, BOTTOM = 130, 676
GAP = 15

NAVY, TEAL, INK, SLATE = "#1e3a5f", "#17657f", "#0f172a", "#475569"
BLUE, RED, AMBER, GREEN = "#1d4ed8", "#c81e1e", "#a16207", "#047857"
VIOLET, GRAY = "#6d28d9", "#64748b"
TRACK, RULE = "#e8edf4", "#dfe6ee"
# a badge's fill and edge by the colour of its words
BADGES = {
    GREEN: ("#e9f7f1", "#a7d9c4"),
    AMBER: ("#fdf5e6", "#e8cf9d"),
    RED: ("#fdeeee", "#efb4b4"),
    BLUE: ("#ecf1fe", "#b3c5f5"),
    GRAY: ("#f1f5f9", "#cbd5e1"),
}


def columns(count: int, x=LEFT, width=WIDTH, gap=GAP) -> list[tuple[int, int]]:
    """(x, width) of `count` equal boxes side by side, filling `width` to the pixel."""
    edges = [round(i * (width + gap) / count) for i in range(count + 1)]
    return [(x + a, b - a - gap) for a, b in zip(edges, edges[1:])]


# ----------------------------------------------------------------- cards and text --


def tile(box, y, h, label, value, sub="", color=TEAL, wide=False) -> dict:
    """A number card; `wide` puts the figure beside its label."""
    x, w = box
    value = str(value)
    # a long figure (an amount) gets smaller instead of being cut
    size = 31 if wide else 26
    room = w - 28
    while size > 13 and not wide and len(value) * size * 0.58 > room:
        size -= 1
    return {
        "kind": "tile",
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "label": label,
        "value": value,
        "sub": sub,
        "color": color,
        "wide": wide,
        "size": size,
    }


def tiles(y, cards: list[tuple], h=88, wide=False) -> list[dict]:
    """A row of cards from (label, value, sub, colour)."""
    return [
        tile(box, y, h, *card, wide=wide)
        for box, card in zip(columns(len(cards)), cards)
    ]


def words(x, y, w, text, cls="muted") -> dict:
    return {"kind": "words", "x": x, "y": y, "w": w, "text": text, "cls": cls}


def remark(x, y, w, h, title, text, color=TEAL, stacked=False) -> dict:
    """A sentence in a white box with a coloured edge; `stacked` puts the title above."""
    return {
        "kind": "remark",
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "title": title,
        "text": text,
        "color": color,
        "stacked": stacked,
    }


# ------------------------------------------------------------------------ panels --


def panel(x, y, w, h, title, keys=(), color=TEAL) -> dict:
    """A white card for a chart; `keys` its colour legend, [(label, colour)]."""
    return {
        "kind": "panel",
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "title": title,
        "legend": list(keys),
        "color": color,
        "shapes": [],
        "texts": [],
    }


def rect(box, x, y, w, h, fill, r=2, o=1):
    if w > 0 and h > 0:
        box["shapes"].append(
            {
                "kind": "rect",
                "x": round(x, 1),
                "y": round(y, 1),
                "w": round(w, 2),
                "h": round(h, 2),
                "r": min(r, round(w / 2, 1)),
                "fill": fill,
                "o": o,
            }
        )


def line(box, x1, y1, x2, y2, fill=RULE, width=1.35):
    """An upright or level line, as a thin box: a 1px one comes and goes with the zoom a
    PDF is read at, and this WebKit draws SVG strokes that thin too dark."""
    if x1 == x2:
        rect(box, x1 - width / 2, y1, width, y2 - y1, fill, 0)
    else:
        rect(box, x1, y1 - width / 2, x2 - x1, width, fill, 0)


def dashes(box, x, y1, y2, stroke):
    """A dashed upright line: short ones, since this WebKit drops a dash pattern."""
    y = y1
    while y < y2:
        line(box, x, y, x, min(y + 4, y2), stroke, 1.5)
        y += 7


def circle(box, x, y, r, fill, stroke="#ffffff", width=1.5):
    box["shapes"].append(
        {
            "kind": "circle",
            "x": round(x, 1),
            "y": round(y, 1),
            "r": r,
            "fill": fill,
            "stroke": stroke,
            "width": width,
        }
    )


def path(box, d, fill="none", stroke="none", width=1):
    box["shapes"].append(
        {"kind": "path", "d": d, "fill": fill, "stroke": stroke, "width": width}
    )


def diamond(box, x, y, fill, stroke, r=7):
    path(
        box,
        f"M{x:.1f} {y - r:.1f}L{x + r:.1f} {y:.1f}L{x:.1f} {y + r:.1f}L{x - r:.1f} {y:.1f}Z",
        fill,
        stroke,
        2,
    )


def text(
    box,
    x,
    y,
    w,
    value,
    align="left",
    size=12,
    color=SLATE,
    bold=False,
    h=16,
    line_h=None,
):
    """Words in a panel, cut with … at `w`; `line_h` lets them wrap inside `h`."""
    box["texts"].append(
        {
            "x": round(x, 1),
            "y": round(y, 1),
            "w": round(w, 1),
            "h": h,
            "text": value,
            "align": align,
            "size": size,
            "color": color,
            "bold": bold,
            "line": line_h,
        }
    )


def empty(box, message):
    text(box, 17, box["h"] / 2 - 12, box["w"] - 34, message, "center", 14, GRAY, h=20)


def bars(
    box,
    rows: list[dict],
    name_w,
    text_w,
    top=None,
    y=None,
    h=None,
    pitch=30,
    thick=11,
    track=True,
):
    """Horizontal bars in a panel: rows of {name, parts [(value, colour)], text, mark?},
    `top` the value of a full bar, `mark` a tick (the estimate). The rows spread over the
    room there is, up to `pitch` apart."""
    y = (54 if box["legend"] else 38) if y is None else y
    h = box["h"] - y - 14 if h is None else h
    if not rows:
        return
    pitch = min(pitch, h / len(rows))
    thick = min(thick, pitch * 0.62)
    x = 17 + name_w + 10
    width = box["w"] - x - text_w - 27
    top = top or max(sum(flt(v) for v, _c in r["parts"]) for r in rows) or 1
    size = 12 if pitch >= 17 else 11
    for i, r in enumerate(rows):
        middle = y + pitch * i + pitch / 2
        text(box, 17, middle - 8, name_w, r["name"], "right", size)
        if track:
            rect(box, x, middle - thick / 2, width, thick, TRACK, 4)
        at = x
        shown = [(flt(v), c) for v, c in r["parts"] if flt(v) > 0]
        for value, color in shown:
            # a sliver stays visible, and the parts stay apart
            length = max(min(value / top, 1) * width, 2.5)
            space = 1.5 if len(shown) > 1 else 0
            rect(box, at, middle - thick / 2, length - space, thick, color, 3)
            at += length
        if r.get("mark"):
            tick = x + min(r["mark"] / top, 1) * width
            rect(box, tick - 2.5, middle - thick / 2 - 3, 5, thick + 6, "#ffffff", 0)
            rect(box, tick - 1.2, middle - thick / 2 - 3, 2.4, thick + 6, INK, 0)
        text(
            box, x + width + 10, middle - 8, text_w, r["text"], "left", size, INK, True
        )


def pie(box, parts: list[tuple], cx, cy, r, hole=0, total_label=""):
    """A pie of (label, value, colour), a ring when it has a `hole` with the total in it."""
    total = sum(value for _l, value, _c in parts)
    angle = -math.pi / 2
    point = lambda a, d: (cx + d * math.cos(a), cy + d * math.sin(a))  # noqa: E731
    for _label, value, color in parts:
        if not value:
            continue
        # a full circle has no start and end, so it stops just short
        sweep = min(2 * math.pi * value / total, 2 * math.pi - 0.0001)
        large = 1 if sweep > math.pi else 0
        (x1, y1), (x2, y2) = point(angle, r), point(angle + sweep, r)
        d = f"M{x1:.2f} {y1:.2f}A{r} {r} 0 {large} 1 {x2:.2f} {y2:.2f}"
        if hole:
            (x3, y3), (x4, y4) = point(angle + sweep, hole), point(angle, hole)
            d += f"L{x3:.2f} {y3:.2f}A{hole} {hole} 0 {large} 0 {x4:.2f} {y4:.2f}Z"
        else:
            d += f"L{cx} {cy}Z"
        path(box, d, color, "#ffffff", 1.5)
        if not hole and value / total >= 0.08:
            x, y = point(angle + sweep / 2, r * 0.6 if value < total else 0)
            text(box, x - 30, y - 12, 60, value, "center", 20, "#ffffff", True, 24)
        angle += sweep
    if hole:
        text(box, cx - hole, cy - 20, 2 * hole, total, "center", 26, INK, True, 28)
        text(box, cx - hole, cy + 8, 2 * hole, total_label, "center", 11, GRAY)


def legend(box, parts: list[tuple], x, middle, w, pitch=33):
    """(label, value, colour) as rows with the value and its share, centred on `middle`."""
    total = sum(value for _l, value, _c in parts)
    y = middle - pitch * len(parts) / 2
    for label, value, color in parts:
        circle(box, x + 5, y + pitch / 2, 5, color, color, 0)
        text(box, x + 19, y + pitch / 2 - 9, w - 110, label, size=14, color=INK, h=18)
        text(box, x + w - 90, y + pitch / 2 - 9, 40, value, "right", 14, INK, True, 18)
        share = f"{round(value * 100 / total)}%" if total else ""
        text(box, x + w - 46, y + pitch / 2 - 9, 46, share, "right", 14, GRAY, h=18)
        line(box, x, y + pitch, x + w, y + pitch)
        y += pitch


def axis_top(value) -> int:
    """The round number a chart's axis ends at, with an even half of it."""
    size = 10 ** max(len(str(cint(value))) - 1, 0)
    return next(
        step * size for step in (2, 4, 6, 8, 10, 20) if step * size >= max(value, 2)
    )


# ------------------------------------------------------------------------ tables --


def cell(
    value="",
    color=None,
    bold=False,
    wrap=False,
    bar=None,
    bar_color=TEAL,
    badge=None,
    heat=None,
    lines=False,
) -> dict:
    """A table cell: words, with a small `bar` (a percentage) or a `badge` (words, colour)
    before them; `wrap` allows two lines, `lines` as many as its row has room for, `heat`
    shades the whole cell."""
    if badge:
        fill, edge = BADGES[badge[1]]
        badge = {"text": badge[0], "color": badge[1], "fill": fill, "edge": edge}
    return {
        "text": "" if value is None else str(value),
        "color": color,
        "bold": bold,
        "wrap": wrap or lines,
        "lines": lines,
        "bar": None if bar is None else max(0, min(100, bar)),
        "bar_color": bar_color,
        "badge": badge,
        "heat": heat,
    }


def table(x, y, w, cols: list[tuple], rows: list, row_h=31, head_h=27) -> dict:
    """A fixed table: `cols` (heading, weight, "" | "r" | "c"), the weights shared out over
    `w`; `rows` lists of cells or plain words, a dict {cells, total, h} for a total line or
    a taller row."""
    weights = sum(weight for _l, weight, _a in cols)
    edges, seen = [0], 0
    for _label, weight, _align in cols:
        seen += weight
        edges.append(round(seen * w / weights))
    lined = []
    for row in rows:
        row = row if isinstance(row, dict) else {"cells": row}
        lined.append(
            {
                "cells": [c if isinstance(c, dict) else cell(c) for c in row["cells"]],
                "total": bool(row.get("total")),
                "h": row.get("h") or row_h,
            }
        )
    block = {
        "kind": "table",
        "x": x,
        "y": y,
        "w": w,
        "head_h": head_h,
        "cols": [
            {"label": label, "align": align, "w": right - left}
            for (label, _w, align), left, right in zip(cols, edges, edges[1:])
        ],
        "rows": lined,
        "shapes": [],
    }
    block["h"] = table_height(block)
    table_ground(block)
    return block


def table_ground(block: dict):
    """The colours behind a table's words, drawn as one piece: cells that each paint
    their own leave hairlines between them."""
    w, h, head_h, r = block["w"], block["h"], block["head_h"], 9
    rows = block["rows"]
    foot = f"V{h - r}A{r} {r} 0 0 1 {w - r} {h}H{r}A{r} {r} 0 0 1 0 {h - r}Z"
    path(block, f"M0 {head_h}H{w}" + foot, "#ffffff")
    at = head_h
    for i, row in enumerate(rows):
        last = i == len(rows) - 1
        if row["total"] and last:
            path(block, f"M0 {at}H{w}" + foot, "#f1f5f9")
        elif not last:
            rect(block, 0, at + row["h"] - 1.35, w, 1.35, RULE, 0)
        at += row["h"]
    path(
        block,
        f"M0 {head_h}V{r}A{r} {r} 0 0 1 {r} 0H{w - r}A{r} {r} 0 0 1 {w} {r}V{head_h}Z",
        NAVY,
    )


def table_height(block: dict) -> int:
    return block["head_h"] + sum(r["h"] for r in block["rows"])


def shade(value, top) -> tuple[str, str]:
    """(fill, ink) of a heat cell: the brand teal, darker for more, its words readable."""
    share = min(flt(value) / top, 1) if top else 0
    low, high = (216, 229, 234), (23, 101, 127)
    mix = [round(a + (b - a) * share) for a, b in zip(low, high)]
    return "#{:02x}{:02x}{:02x}".format(*mix), "#ffffff" if share > 0.6 else INK
