"""Pureline for Linux. What it must do is in docs/PLATFORM_APPS.md."""
APP_ID = "com.davidpovarsky.Pureline"
# The one place that names the join service. An installed app keeps the address it was built with.
JOIN_URL = "https://pureline-130-110-238-163.nip.io"


class Problem(Exception):
    """Something to tell the person; `key` names the text."""

    def __init__(self, key):
        super().__init__(key)
        self.key = key


class Cancelled(Exception):
    """The person closed the system's own permission dialog, so there is nothing to report."""
