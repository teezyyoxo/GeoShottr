"""Flight caption templates. Only the named fields below can be substituted."""

import re

DEFAULT_CAPTION = (
    "{flight}\n{route}\n{aircraft}\n{tail}\n{place}\n{coordinates}\n{altitude}\n{simulator}"
)

# Button label and maximum UTF-8 size after expansion. Allow four bytes per
# character in place names. IPTC Caption/Abstract has a 2,000-byte limit.
FIELDS = {
    "flight": ("Flight number", 12),
    "route": ("Route", 29),
    "aircraft": ("Aircraft", 80),
    "tail": ("Tail number", 20),
    "origin": ("Departure", 12),
    "destination": ("Arrival", 12),
    "place": ("Place", 720),
    "coordinates": ("Coordinates", 36),
    "simulator": ("Simulator", 32),
    "altitude": ("Altitude", 48),
    "feet": ("Feet", 20),
    "meters": ("Meters", 20),
}
TOKEN = re.compile(r"\{([a-z]+)\}")


def validate_caption(template: str) -> None:
    if not template.strip():
        raise ValueError("Add text or a flight detail, or turn captions off in Experimental.")
    if len(template) > 512 or template.count("\n") >= 12:
        raise ValueError("Use up to 512 characters across 12 lines.")
    if any(c != "\n" and not c.isprintable() for c in template):
        raise ValueError("Remove special formatting or tabs from your caption.")
    literal = TOKEN.sub("", template)
    keys = TOKEN.findall(template)
    if "{" in literal or "}" in literal or any(k not in FIELDS for k in keys):
        raise ValueError("Use the buttons below to insert a valid field in braces.")
    if len(literal.encode()) + sum(FIELDS[k][1] for k in keys) > 2000:
        raise ValueError("Shorten the caption so all flight details will fit in the JPEG.")


def render_caption(template: str, values: dict[str, str]) -> str:
    """Skip a missing detail along with its line's labels and punctuation."""
    lines = []
    for line in template.split("\n"):
        if all(values.get(key) for key in TOKEN.findall(line)):
            lines.append(TOKEN.sub(lambda m: values[m[1]], line).strip())
    return "\n".join(lines).strip()
