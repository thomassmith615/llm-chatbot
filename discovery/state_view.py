"""
Current values, as the model reads them.

The object index says what exists; it does not say what anything is set to or
how objects relate. A request like "cool down whatever feeds Line B" needs
both: which machines Line B's sequence names, and what their temperature is
now, so a relative change ("15 degrees lower") becomes a value.

Each named object becomes one line: its file, tag and name, then its fields.
A nested block is shown in brackets; a list of repeated values (a line's
machine sequence) is shown as a list. The view stops at a size budget and
says so, so a large catalog degrades to the object index rather than an
enormous prompt.
"""

import os
from lxml import etree


def _value(element):
    """A leaf's text, a list for repeated leaves, or a bracketed block."""
    children = [c for c in element if isinstance(c.tag, str)]
    if not children:
        return (element.text or "").strip()
    tags = [c.tag for c in children]
    if len(set(tags)) == 1 and len(tags) > 1 and all(len(c) == 0 for c in children):
        return "[" + ", ".join((c.text or "").strip() for c in children) + "]"
    return "{" + "; ".join(f"{c.tag}={_value(c)}" for c in children) + "}"


def describe_state(input_dir, limit_chars=16000):
    """
    One line per named object across the XML files in input_dir.

    Args:
        input_dir: Directory of working XML files.
        limit_chars: Budget for the whole view.

    Returns:
        str: The view, ending with a note if it was cut short.
    """
    lines = []
    used = 0
    for root, _, files in os.walk(input_dir):
        for name in sorted(files):
            if not name.endswith(".xml"):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, input_dir).replace(os.sep, "/")
            tree = etree.parse(path)
            for element in tree.iter():
                if not isinstance(element.tag, str):
                    continue
                object_name = element.findtext("NAME")
                if not object_name:
                    continue
                fields = [
                    f"{c.tag}={_value(c)}"
                    for c in element
                    if isinstance(c.tag, str) and c.tag != "NAME"
                ]
                line = f"{rel} {element.tag} {object_name}: " + ", ".join(fields)
                if used + len(line) > limit_chars:
                    lines.append("(more objects not shown)")
                    return "\n".join(lines)
                lines.append(line)
                used += len(line) + 1
    return "\n".join(lines)
