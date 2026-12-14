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


def bars(rows: list[dict], key: str = "value") -> list[dict]:
    """`rows` with `width`: each one's `key` as a percent of the largest, at least 1 so a
    small value still shows."""
    top = max((flt(r.get(key)) for r in rows), default=0)
    return [
        {**r, "width": max(round(flt(r.get(key)) * 100 / top), 1) if top else 0}
        for r in rows
    ]


def pages(rows: list, size: int) -> list[list]:
    """`rows` split into slides of `size`; one empty slide when there are none."""
    return [rows[i : i + size] for i in range(0, len(rows), size)] or [[]]
