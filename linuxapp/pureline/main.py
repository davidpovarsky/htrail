"""Starts the window. Closing it leaves the connection to NetworkManager, so filtering goes on."""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from . import APP_ID, health, sentence
from .certificate import Certificates
from .device import Device
from .join import JoinService
from .network import Network
from .vault import Keyring
from .window import HomeWindow, use_style

EVERY = 3


class Actions:
    """Runs what the person chose outside the drawing thread, one after the other."""

    def __init__(self, device, changed):
        self.device, self.changed, self.worker = device, changed, ThreadPoolExecutor(1)
        self.lists = ThreadPoolExecutor(1)  # reading the list of apps must not wait for a connection being made

    def __getattr__(self, name):
        if name == "join":
            return lambda code: self._run(self.device.join, code, GLib.get_host_name())
        return lambda *values: self._run(getattr(self.device, name), *values)

    def apps(self, done):
        self.lists.submit(lambda: GLib.idle_add(done, self.device.apps()))

    def choose(self, app, choice, done):
        self.lists.submit(lambda: GLib.idle_add(done, *self.device.choose(app, choice)))

    def _run(self, operation, *values):
        # Shown as busy at once, before the worker gets to it.
        self.device.busy = True
        self.changed()
        self.worker.submit(operation, *values).add_done_callback(lambda _: self.changed())


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.window = None
        self.watcher = ThreadPoolExecutor(1)

    def do_startup(self):
        Adw.Application.do_startup(self)
        if any(name.split("_")[0].split(".")[0] in ("he", "iw") for name in GLib.get_language_names()[:1]):
            sentence.language = "he"
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL if sentence.language == "he" else Gtk.TextDirection.LTR)
        use_style()
        close = Gio.SimpleAction.new("close", None)
        close.connect("activate", lambda *_: self.window and self.window.close())
        self.add_action(close)
        self.set_accels_for_action("app.close", ["<Control>w", "<Control>q"])

    def do_activate(self):
        if self.window is None:
            self.window = HomeWindow(None, application=self)
            self.watcher.submit(self._open)
        self.window.present()

    def _open(self):
        # The keyring may ask for its password first, so this must not hold up the window.
        self.device = Device(Network(), Certificates(), Keyring(), JoinService, health.ready)
        self.window.actions = Actions(self.device, self._changed)
        self._changed()
        GLib.idle_add(self._tick)

    def _tick(self):
        def check():
            try:
                self.device.refresh()
            finally:
                self._changed()
                # The next check waits for this one, so slow answers never pile up.
                GLib.timeout_add_seconds(EVERY, self._tick)
        self.watcher.submit(check)
        return GLib.SOURCE_REMOVE

    def _changed(self):
        # Reading the state asks NetworkManager, which answers within milliseconds.
        state = self.device.state()
        GLib.idle_add(lambda: self.window.show(state) and False)


def main():
    code = App().run(sys.argv)
    os._exit(code)  # threads that wait for an answer must not keep a closed app alive


if __name__ == "__main__":
    main()
