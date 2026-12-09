# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""How Copilot's words read, everywhere it writes to people (the owner, 9 Dec 2026: "make the
messages easy to read, like paragraph points, everywhere in Copilot"): the answer first, short
paragraphs, and a list as points, one per line, never strung together in one sentence.

READABLE goes into every prompt whose words a person reads; `points` is the same for the code's
own sentences. The TBO Copilot panel keeps the lines as they are; Teams draws each point as its
own line (teams.adaptive)."""

READABLE = """Make it easy to read:
- the answer first, in one short sentence;
- then short paragraphs of one to three sentences, with an empty line between them;
- two or more items, steps or choices go one per line, each starting with "- ", never strung together in one
  sentence with commas."""

POINT = "- "


def points(items) -> str:
    """Items as points, one per line ("- helpdesk\\n- erpnext"); empty and repeated items left out."""
    return "\n".join(
        POINT + text
        for text in dict.fromkeys(str(i).strip() for i in items or ())
        if text
    )


def with_points(intro: str, items) -> str:
    """A sentence, then its items as points below it ("Apps with new code:\\n- helpdesk")."""
    listed = points(items)
    return f"{intro}\n{listed}" if listed else intro
