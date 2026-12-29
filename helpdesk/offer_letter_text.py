"""The text of a job offer's letter and of the appointment letter after it (docs/hr-dashboard.md,
"Editing the letter's text"): its sections as HR edits them, and as the letter shows them. The
words the hub starts with are in templates/hr/job_offer_letter_standard.md and _sales.md, and in
templates/hr/appointment_letter/, a "# " line starting each section; HR's own offer letters are
HD Offer Letter Template records.

A section's text is typed as a proposal's: a blank line starts a paragraph, "- " a list item,
"## " a subheading, **two stars** bold. {position} and the like are filled from the offer; a
paragraph or list item naming one that the offer leaves empty is left out."""

import re
from itertools import groupby

import frappe
from frappe.utils import cint, cstr, escape_html
from markupsafe import Markup

TEMPLATE = "HD Offer Letter Template"
# the offer letters that come with the hub; any other is a template's name
BUILT_IN = {"standard": "Standard", "accounts": "Accounts", "sales": "Sales"}
OFFER_TEXT = "job_offer_letter_{0}.md"
APPOINTMENT_TEXT = "appointment_letter/{0}.md"
# not an "Account Manager", who looks after customers
ACCOUNTS_ROLE = r"\b(accounts|accountant|accounting|finance|financial)\b"
# the roles HR has an appointment letter for, and the designations each is for; every other role
# has the "standard" one. Each role's file has only the sections that are its own
APPOINTMENT_ROLES = {
    "accountant": ACCOUNTS_ROLE,
    "content_writer": r"\b(content writer|copywriter)\b",
    "digital_marketer": r"\bdigital market(er|ing)\b",
    "erp_consultant": r"\b(erp|erpnext|functional)\b.*\bconsultant\b",
    "frappe_developer": r"\b(frappe|erp|erpnext)\b.*\bdeveloper\b",
    "graphic_designer": r"\bgraphics? designer\b",
    "project_coordinator": r"\bproject co-?ordinator\b",
    "videographer_editor": r"\b(videographer|video editor)\b",
}
# the section saying what the job is; empty in the standard letter, for HR to write
DUTIES = "role_&_responsibilities"
PLACEHOLDER = re.compile(r"\{([a-z ]+)\}")
BOLD = re.compile(r"\*\*(.+?)\*\*")
MAX_SECTIONS = 60


def default_sections(letter: str) -> list[dict]:
    """A letter's text before anything is changed for an offer: "sales", "accounts" (the standard
    one with an accountant's duties), "standard" or one of HR's own."""
    if letter not in BUILT_IN:
        return clean_sections(
            frappe.parse_json(frappe.get_cached_doc(TEMPLATE, letter).sections)
        )
    text = read_text(OFFER_TEXT, "sales" if letter == "sales" else "standard")
    sections = split_sections(text)
    if letter == "accounts":
        duties = section(DUTIES, "", read_text(OFFER_TEXT, "accounts_duties"))
        fill_bodies(sections, [duties])
    return sections


def appointment_sections(letter: str) -> list[dict]:
    """The hub's own text of an appointment letter: the standard one with the role's duties and
    how it is evaluated, both left for HR to write when the role has no letter of its own."""
    sections = split_sections(read_text(APPOINTMENT_TEXT, "standard"))
    if letter in APPOINTMENT_ROLES:
        fill_bodies(sections, split_sections(read_text(APPOINTMENT_TEXT, letter)))
    return sections


def appointment_role(offer: dict) -> str:
    """The appointment letter an offer starts on, by its designation; its department only makes it
    an accountant's, as for the offer's own letter."""
    role = cstr(offer.get("designation")).lower()
    for key, words in APPOINTMENT_ROLES.items():
        if re.search(words, role):
            return key
    department = cstr(offer.get("department")).lower()
    return "accountant" if re.search(ACCOUNTS_ROLE, department) else "standard"


def split_sections(text: str) -> list[dict]:
    opening, *rest = re.split(r"^# ", text, flags=re.MULTILINE)
    sections = [section("opening", "", opening)]
    for part in rest:
        heading, _sep, body = part.partition("\n")
        sections.append(section(frappe.scrub(heading), heading, body))
    return sections


def role_words(used_for: str | None) -> list[str]:
    """What a template is used for, one entry per comma or line, without repeats."""
    words = [" ".join(w.split()) for w in re.split(r"[,\n]", used_for or "")]
    first = {}
    for word in words:
        if word:
            first.setdefault(word.lower(), word)
    return list(first.values())


def template_for(offer: dict) -> str | None:
    """HR's own letter for the offer's designation or department. The longest words that match
    win, so "Senior Developer" goes before "Developer"."""
    role = f"{offer.get('designation') or ''}\n{offer.get('department') or ''}".lower()
    rows = frappe.qb.get_query(
        TEMPLATE,
        fields=["name", "used_for"],
        filters={"enabled": 1},
        order_by="letter_name asc",
    ).run(as_dict=True)
    matches = [
        (len(word), row.name)
        for row in rows
        for word in role_words(row.used_for)
        # whole words, so "Intern" isn't found in "International"
        if re.search(rf"(?<!\w){re.escape(word.lower())}s?(?!\w)", role)
    ]
    return max(matches, key=lambda m: m[0])[1] if matches else None


def fill_bodies(sections: list[dict], own: list[dict]) -> None:
    bodies = {s["key"]: s["body"] for s in own if s["body"]}
    for s in sections:
        s["body"] = bodies.get(s["key"], s["body"])


def read_text(kind: str, name: str) -> str:
    return frappe.read_file(
        frappe.get_app_path(
            "helpdesk", "templates", "hr", *kind.format(name).split("/")
        ),
        raise_not_found=True,
    )


def changed_texts(own: dict, texts: dict | str, standard) -> str | None:
    """HR's own text as kept, {letter: its sections}: `own` with `texts` over it. One the same as
    `standard(letter)`, the hub's, isn't kept, so it follows the hub's."""
    texts = frappe.parse_json(texts) if isinstance(texts, str) else texts
    kept = {**own, **{key: clean_sections(s) for key, s in texts.items()}}
    kept = {key: s for key, s in kept.items() if s != standard(key)}
    return frappe.as_json(kept) if kept else None


def needs_duties(letter: str, sections: list[dict]) -> bool:
    """Whether the letter still doesn't say what the job is. The sales letter's own text does, and
    one of HR's own does unless it leaves that section empty."""
    if letter == "sales":
        return False
    duties = [s for s in sections if s["key"] == DUTIES and s["enabled"]]
    if letter not in {*BUILT_IN, *APPOINTMENT_ROLES}:
        return any(not s["body"] for s in duties)
    return not any(s["body"] for s in duties)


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
