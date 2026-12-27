"""The membership lives in the person's own keyring: its token can read the level and remove the device."""
import json
from dataclasses import asdict, dataclass

import gi
gi.require_version("Secret", "1")
from gi.repository import GLib, Secret

from . import APP_ID, Problem

_SCHEMA = Secret.Schema.new(APP_ID, Secret.SchemaFlags.NONE, {"kind": Secret.SchemaAttributeType.STRING})
_WHERE = {"kind": "membership"}


@dataclass(frozen=True)
class Membership:
    token: str
    certificate: str
    person: str
    level: str
    server: str = ""  # where the join service was last found; a blocked computer cannot look names up
    receipt: str = ""  # confirms a saved unlock across a crash


class Keyring:
    def load(self):
        try:
            text = Secret.password_lookup_sync(_SCHEMA, _WHERE, None)
            return Membership(**json.loads(text)) if text else None
        except (GLib.Error, ValueError, TypeError):
            raise Problem("error.keyring") from None

    def save(self, value):
        try:
            if value is None:
                Secret.password_clear_sync(_SCHEMA, _WHERE, None)
            elif not Secret.password_store_sync(_SCHEMA, _WHERE, Secret.COLLECTION_DEFAULT, "Pureline",
                                                json.dumps(asdict(value)), None):
                raise Problem("error.keyring")
        except GLib.Error:
            raise Problem("error.keyring") from None
