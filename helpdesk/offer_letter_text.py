"""The text of a job offer's letter (docs/hr-dashboard.md, "Editing the letter's text"): its
sections as HR edits them, and as the letter shows them. The words the hub starts with are in
templates/hr/job_offer_letter_<letter>.md, a "# " line starting each section.

A section's text is typed as a proposal's: a blank line starts a paragraph, "- " a list item,
"## " a subheading, **two stars** bold. {position} and the like are filled from the offer; a
paragraph or list item naming one that the offer leaves empty is left out."""

import re
from itertools import groupby

import frappe
from frappe.utils import cint, cstr, escape_html
from markupsafe import Markup

TEXTS = "templates/hr/job_offer_letter_{0}.md"
PLACEHOLDER = re.compile(r"\{([a-z ]+)\}")
BOLD = re.compile(r"\*\*(.+?)\*\*")
MAX_SECTIONS = 60


def default_sections(letter: str) -> list[dict]:
    """The hub's own text of a letter, "sales" or else the standard one."""
    letter = "sales" if letter == "sales" else "standard"
    text = frappe.read_file(
        frappe.get_app_path("helpdesk", *TEXTS.format(letter).split("/")),
        raise_not_found=True,
    )
    opening, *rest = re.split(r"^# ", text, flags=re.MULTILINE)
    sections = [section("opening", "", opening)]
    for part in rest:
        heading, _sep, body = part.partition("\n")
        sections.append(section(frappe.scrub(heading), heading, body))
    return sections


def section(key, heading, body, enabled=1) -> dict:
    """`key` names the hub's own section it came from, empty for one HR added."""
    return {
        "key": cstr(key),
        "section_type": "Custom",
        "enabled": cint(enabled),
        "heading": cstr(heading).strip()[:140],
        "body": cstr(body).strip(),
    }


def clean_sections(sections: list[dict]) -> list[dict]:
    if len(sections) > MAX_SECTIONS:
        frappe.throw(
            frappe._("A letter can have up to {0} sections.").format(MAX_SECTIONS)
        )
    return [
        section(s.get("key"), s.get("heading"), s.get("body"), s.get("enabled", 1))
        for s in sections
    ]


def filled_sections(sections: list[dict], values: dict[str, str]) -> list[dict]:
    """[{index, heading, body}] as HTML, without those switched off or with nothing to say.
    A `values` entry that is Markup goes in as it is, any other is escaped."""
    out = []
    for index, s in enumerate(sections):
        body = body_html(s["body"], values) if cint(s["enabled"]) else ""
        if body:
            heading = fill(s["heading"], values) or ""
            out.append({"index": index, "heading": heading, "body": body})
    return out


def body_html(text: str, values: dict[str, str]) -> Markup:
    out = []
    for block in re.split(r"\n\s*\n", text):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        for kind, group in groupby(lines, line_kind):
            filled = [fill(line.removeprefix(kind), values) for line in group]
            filled = [line for line in filled if line]
            if not filled:
                continue
            if kind == "- ":
                items = "".join(f"<li>{line}</li>" for line in filled)
                out.append(f"<ul>{items}</ul>")
            elif kind == "## ":
                out += [f"<h3>{line}</h3>" for line in filled]
            elif is_block(block, values):
                out += filled
            else:
                out.append(f"<p>{'<br>'.join(filled)}</p>")
    return Markup("\n".join(out))


def line_kind(line: str) -> str:
    return next((mark for mark in ("- ", "## ") if line.startswith(mark)), "")


def is_block(text: str, values: dict[str, str]) -> bool:
    """Only a value that is HTML of its own, such as a table, which no paragraph can hold."""
    alone = PLACEHOLDER.fullmatch(text.strip())
    return bool(alone) and isinstance(values.get(alone[1]), Markup)


def fill(line: str, values: dict[str, str]) -> Markup | None:
    """The line as HTML, or None when the offer leaves a value it names empty."""
    named = [name for name in PLACEHOLDER.findall(line) if name in values]
    if any(not values[name] for name in named):
        return None
    html = BOLD.sub(r"<strong>\1</strong>", escape_html(line))
    return Markup(
        PLACEHOLDER.sub(
            lambda m: str(Markup.escape(values[m[1]])) if m[1] in values else m[0],
            html,
        )
    )


def field_value(value: str, fields: str) -> Markup | str:
    """The value marked with the offer fields it comes from, for the page to scroll to."""
    if not value:
        return ""
    return Markup('<span data-field="{}">{}</span>').format(fields, value)


def facts_table(rows: list[tuple[str, str]], fields: str) -> Markup:
    if not rows:
        return Markup("")
    body = Markup("").join(
        Markup("<tr><th>{}</th><td>{}</td></tr>").format(*row) for row in rows
    )
    return Markup('<table class="facts" data-field="{}">{}</table>').format(
        fields, body
    )
