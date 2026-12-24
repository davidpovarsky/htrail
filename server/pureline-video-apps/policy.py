"""Optional rule: too many blocked moments close the whole video, not only those moments.

The setting belongs to the customer. Until the server knows customers it is one file:
    {"whole_video": {"enabled": true, "share": 0.3, "at_least": 6}}
A video closes when at least `at_least` judged pictures were blocked and they are at least
`share` of all judged ones. The file is read again when it changes. Default: off.
"""
from __future__ import annotations

import json
import os
import time
from collections import OrderedDict
from pathlib import Path

FILE = Path(os.environ.get("PURELINE_VIDEO_POLICY", "/srv/pureline-poc/config/video-policy.json"))
OFF = {"enabled": False, "share": .3, "at_least": 6}
KEEP = 12 * 3600


def parse(text):
    rule = {**OFF, **json.loads(text).get("whole_video", {})}
    share, least = float(rule["share"]), int(rule["at_least"])
    if not 0 <= share <= 1 or least < 1 or not isinstance(rule["enabled"], bool):
        raise ValueError("whole_video")
    return {"enabled": rule["enabled"], "share": share, "at_least": least}


class WholeVideo:
    def __init__(self, file=FILE):
        self.file, self.stamp, self.checked, self.rule = file, None, 0, OFF
        self.videos = OrderedDict()  # video -> [blocked pictures, allowed pictures, closed until]

    def current(self):
        now = time.monotonic()
        if now - self.checked >= 2 or not self.checked:
            self.checked = now
            try:
                stamp = self.file.stat().st_mtime_ns
                if stamp != self.stamp:
                    self.rule, self.stamp = parse(self.file.read_text("utf-8")), stamp
            except FileNotFoundError:
                self.rule, self.stamp = OFF, None
            except (OSError, ValueError, TypeError, AttributeError):
                pass  # a broken file keeps the last good rule
        return self.rule

    def closed(self, video):
        entry = self.videos.get(video)
        return bool(self.current()["enabled"] and entry and entry[2] > time.monotonic())

    def add(self, video, picture, blocked):
        """Count a judged moment once, whatever quality or part it came in. True when it closes the video."""
        rule = self.current()
        if not rule["enabled"]:
            return False
        entry = self.videos.setdefault(video, [set(), set(), 0])
        self.videos.move_to_end(video)
        while len(self.videos) > 500:
            self.videos.popitem(last=False)
        entry[0 if blocked else 1].add(picture)
        bad = len(entry[0])
        if entry[2] <= time.monotonic() and bad >= rule["at_least"] and bad >= rule["share"] * (bad + len(entry[1])):
            entry[2] = time.monotonic() + KEEP
            return True
        return False
