"""Edit this pair for the next release. Recovery keeps the pair saved at activation."""
import re

NAME = "20261227-v22-accounts"
PREVIOUS = "20261227-v21-refused"


def work_name(name):
    date, label = name.split("-", 1)
    return f"{label}-{date}"


if NAME == PREVIOUS or not all(re.fullmatch(r"[0-9]{8}-[a-zA-Z0-9_-]+", n) for n in (NAME, PREVIOUS)):
    raise ValueError("expected two distinct dated release names")
