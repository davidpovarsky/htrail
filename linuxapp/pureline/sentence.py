"""The one sentence on screen. "On" only when pictures are really checked. Order as in docs/PLATFORM_APPS.md."""
import json
from pathlib import Path

LANGUAGES = {file.stem: json.loads(file.read_text("utf-8")) for file in (Path(__file__).parent / "texts").glob("*.json")}
language = "en"


def text(key):
    return LANGUAGES[language].get(key, key)


def sentence(state):
    """(key of the text, mark): the marks are on, wait, attention, off."""
    if state.removed:
        return "status.removed", "attention"
    if not state.joined:
        # Another user of this computer connected it. The level is theirs to see, so nothing is promised here.
        return "status.other", "off"
    if state.phase in ("on", "checking", "unconfirmed"):
        if state.level == "none":
            return "status.unfiltered", "off"
        if state.level == "blocked":
            return "status.blocked", "off"
        if state.phase == "on" and not state.trusted:
            return "status.approval", "attention"  # secure pages fail instead of being filtered
    marks = {"on": "on", "off": "off", "connecting": "wait", "checking": "wait"}
    return "status." + state.phase, marks.get(state.phase, "attention")


def level_name(level):
    return text("level." + (level if level in ("high", "none", "blocked") else "unknown"))
