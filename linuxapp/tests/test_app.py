"""Run from linuxapp: xvfb-run -a python3 -m pytest tests/test_app.py

The network, the keyring and the certificate store are stand-ins; the join service is the real one, on loopback.
"""
import json
from dataclasses import replace
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linuxapp"))
from pureline import Cancelled, Problem, health, sentence
from pureline.certificate import Certificates
from pureline.device import Device, State
from pureline.join import App, AppList, Joined, JoinService, clean_code, clean_name, new_keys
from pureline.network import settings_for
from pureline.outside import networks


class Network:
    def __init__(self):
        self.now, self.installed, self.refuses = "stopped", None, None

    def state(self): return self.now
    def exists(self): return self.installed is not None

    def install(self, joined, private_key):
        if self.refuses:
            raise self.refuses
        self.installed = settings_for(joined, private_key)

    def start(self):
        if self.refuses:
            raise self.refuses
        self.now = "running"

    def stop(self): self.now = "stopped"
    def remove(self): self.now, self.installed = "stopped", None


class Store:
    def __init__(self): self.ok, self.refuses = False, False
    def trusted(self, _): return self.ok
    def trust(self, _): self.ok = True

    def remove(self, _):
        if self.refuses:
            raise Cancelled
        self.ok = False


class Vault:
    value = None
    def load(self): return self.value
    def save(self, value): self.value = value


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    folder = tmp_path_factory.mktemp("certificate")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=Test filter", "-days", "2",
                    "-keyout", folder / "key", "-out", folder / "pem"], check=True, capture_output=True)
    return folder / "pem"


@pytest.fixture
def server(certificate):
    answer = Path("/tmp/pureline-join-test.json")
    answer.unlink(missing_ok=True)
    process = subprocess.Popen([sys.executable, "-B", ROOT / "macapp/Tests/join_service.py", certificate])
    for _ in range(100):
        if answer.exists() and answer.read_text().endswith("}"):
            break
        time.sleep(0.05)
    yield json.loads(answer.read_text())
    process.kill()
    process.wait()


def make(server, healthy=True):
    parts = Network(), Store(), Vault()
    return Device(*parts, lambda: JoinService(server["url"], loopback=True), lambda: healthy), *parts


def devices_on(server):
    return urllib.request.urlopen(server["url"] + "/count").read()


def test_join_level_and_leave(server):
    device, network, store, vault = make(server)
    device.join(server["codes"][0].lower(), "המחשב של דנה")
    state = device.state()
    assert (state.error, state.joined, state.level, state.person, state.phase) == (None, True, "high", "דנה", "off")
    assert network.installed["ipv4"]["address-data"][0]["address"].startswith("10.64.0.")
    assert "PRIVATE" not in repr(vault.value) and network.installed["wireguard"]["private-key"].get_string() not in repr(vault.value)
    device.join(server["codes"][0], "x")
    assert device.state().error == "join.badCode" and device.state().joined
    device.leave()
    assert device.state() == State() and vault.value is None and devices_on(server) == b"0"


@pytest.mark.parametrize("refusal", [Problem("error.system"), Cancelled(), RuntimeError()])
def test_failed_install_leaves_no_device_behind(server, refusal):
    device, network, _, vault = make(server)
    network.refuses = refusal
    device.join(server["codes"][0], "x")
    assert device.state().error and not device.state().joined and vault.value is None and devices_on(server) == b"0"


def test_leaving_can_be_finished_later(server):
    device, network, store, vault = make(server)
    device.join(server["codes"][0], "x")
    device.trust()
    store.refuses = True
    device.leave()
    assert device.state().removed and network.installed is None and vault.value is not None
    store.refuses = False
    device.leave()
    assert not device.state().joined and not store.ok


def test_leaving_goes_around_the_tunnel(server):
    """The server closes the tunnel before it answers, so the request must not depend on it."""
    device, network, *_ = make(server)
    device.join(server["codes"][0], "x")
    device.turn_on()
    real, seen = device.service, []

    class Unreachable:
        def address(self): return ""

        def leave(self, token):
            seen.append(network.now)
            raise Problem("join.unreachable")
    device.service = Unreachable
    device.leave()
    assert set(seen) == {"stopped"} and network.now == "running"  # not left, so filtering is back
    assert device.state().joined and not device.state().removed and device.state().error == "join.unreachable"
    device.turn_off()
    device.leave()
    assert network.now == "stopped"  # it was off, and stays off
    device.service = real
    device.leave()
    assert device.state() == State() and devices_on(server) == b"0"


def test_removed_elsewhere_and_changed_level(server):
    device, *_ , vault = make(server)
    device.join(server["codes"][0], "x")
    vault.value = device.member = type(device.member)(**{**vars(device.member), "level": "blocked"})
    device.level_read = float("-inf")
    device.refresh()
    assert device.state().level == vault.value.level == "high"
    device.service().leave(device.member.token)
    device.level_read = float("-inf")
    device.refresh()
    assert device.state().removed and sentence.sentence(device.state())[0] == "status.removed"


def test_on_needs_an_answer_from_the_filter(server):
    healthy = []
    device, network, store, _ = make(server)
    device.health = lambda: bool(healthy)
    device.join(server["codes"][0], "x")
    device.trust()
    device.turn_on()
    assert device.state().phase == "checking"
    for _ in range(3):
        device.refresh()
    assert device.state().phase == "unconfirmed"
    healthy.append(1)
    device.refresh()
    assert sentence.sentence(device.state()) == ("status.on", "on")
    healthy.clear()
    device.refresh()
    assert device.state().phase != "on"
    device.turn_off()
    assert device.state().phase == "off"
    network.refuses = Problem("error.system")
    device.turn_on()
    assert device.state().phase == "failed" and device.state().error is None


def test_only_real_filtering_is_shown_as_on():
    on = dict(joined=True, phase="on", trusted=True, level="high")
    assert sentence.sentence(State(**on)) == ("status.on", "on")
    for change, key in [({"removed": True, "level": "none"}, "removed"), ({"level": "none", "trusted": False}, "unfiltered"),
                        ({"level": "blocked"}, "blocked"), ({"trusted": False}, "approval"), ({"joined": False}, "other"),
                        ({"phase": "failed", "level": "none"}, "failed")]:
        assert sentence.sentence(State(**{**on, **change}))[0] == "status." + key
        assert sentence.sentence(State(**{**on, **change}))[1] != "on"
    assert sentence.level_name("medium") == sentence.text("level.unknown")


def test_texts():
    assert sentence.LANGUAGES["he"].keys() == sentence.LANGUAGES["en"].keys()
    for state in ("on", "checking", "unconfirmed", "connecting", "failed", "off", "approval", "unfiltered", "blocked", "removed", "other"):
        assert {f"status.{state}.title", f"status.{state}.detail"} <= sentence.LANGUAGES["he"].keys()


@pytest.mark.parametrize("address", [None, "", "http://example.com", "ftp://example.com", "https://", "http://127.0.0.1"])
def test_only_secure_addresses(address):
    with pytest.raises(Problem, match="join.notOpen"):
        JoinService(address)


def test_code_name_and_keys():
    assert clean_code(" abcd-efg 234\u200f") == "ABCDEFG234"
    assert clean_name("\a\n") == "Linux" and len(clean_name("א" * 80)) == 60
    private, public = new_keys()
    assert len(private) == len(public) == 44 and new_keys()[0] != private


def test_the_filters_own_addresses_win_over_a_home_network():
    peer = settings_for(Joined("10.64.0.2", "t", "10.0.0.53", "192.0.2.1:1", "k", "", ("0.0.0.0/0", "::/0")), "k")["wireguard"]["peers"][0]
    assert peer["allowed-ips"] == ["0.0.0.0/0", "::/0", "10.0.0.53/32", "192.0.2.2/32"]


def test_a_blocked_or_removed_computer_still_hears_about_it(server):
    """Through the tunnel nothing answers it, so the question goes around."""
    device, network, _, vault = make(server)
    device.join(server["codes"][0], "x")
    asked, said = [], ["blocked"]

    class Service:
        def address(self): return "203.0.113.9"

        def read(self, token, around=None):
            asked.append(around)
            if around is None:
                raise Problem("join.unreachable")
            if said[0] == "removed":
                raise Problem("join.removed")
            return "דנה", said[0]

        def apps(self, *_, **way): raise Problem("join.unreachable")
    device.service = Service
    device.turn_on()
    assert vault.value.server == "203.0.113.9"
    for level in ("blocked", "high"):
        said[0], device.level_read = level, float("-inf")
        device.refresh()
        assert device.state().level == level
    said[0], device.level_read = "removed", float("-inf")
    device.refresh()
    assert device.state().removed and asked == ["203.0.113.9"] * 3


class Older:
    """The join service of a server from before the list of apps."""
    def __init__(self, real): self.real = real

    def __getattr__(self, name): return getattr(self.real, name)

    def apps(self, *_, **way): raise Problem("join.rejected")


def test_choosing_for_apps_that_cannot_be_filtered(server):
    device, network, *_ = make(server)
    assert device.apps() is None  # nobody joined yet
    device.join(server["codes"][0], "x")
    real, device.service = device.service, lambda: Older(real())
    device.refresh()
    assert device.member.level == "high" and not device.state().offers_apps  # no row that leads to an error
    device.service, device.level_read = real, float("-inf")
    device.refresh()
    assert device.state().offers_apps
    found = device.apps()
    assert found.blocked and len(found.apps) > 50 and not any(a.choice or a.managed for a in found.apps)
    device.network.now = "running"  # asked beside the tunnel, or through it where that is the only way
    for choice in ("block", "open"):
        found, kept = device.choose("whatsapp", choice)
        assert kept and [a.id for a in found.apps if a.choice == choice] == ["whatsapp"]
    found, kept = device.choose("no-such-app", "open")
    assert not kept and found is not None
    network.now = "stopped"
    device.service().leave(device.member.token)
    assert device.apps() is None and device.state().removed


def test_a_choice_whose_answer_got_lost_still_counts(server):
    device, *_ = make(server)
    device.join(server["codes"][0], "x")
    real = device.service

    class Lost:
        def apps(self, *values, **way): return real().apps(*values, **way)

        def choose(self, *values, **way):
            real().choose(*values, **way)
            raise Problem("join.unreachable")
    device.service = Lost
    assert device.choose("telegram", "block")[1]


def test_ways_out_leave_the_tunnel_aside():
    row = "{} {} 0100000A 0003 0 0 {} {} 0 0 0"
    table = "\n".join(["head", row.format("wlan0", "00000000", 600, "00000000"), row.format("pureline", "00000000", 50, "00000000"),
                       row.format("eth0", "00000000", 100, "00000000"), row.format("eth1", "0000000A", 1, "00FFFFFF")])
    assert networks(table) == ["eth0", "wlan0"]


def test_a_connection_without_the_default_route_is_refused():
    with pytest.raises(Problem):
        settings_for(Joined("10.64.0.2", "t", "10.0.0.53", "192.0.2.1:1", "k", "", ("10.0.0.0/8",)), "k")


def test_health_answer():
    good = {"schema": 1, "nonce": "a" * 32, "ready": True, "runtime_manifest": "0" * 64, "timestamp": 1000,
            "coverage": {"ipv4": "filtered", "ipv6": "blocked"}}
    assert health.valid(json.dumps(good).encode(), "a" * 32, 1015)
    for change in ({"schema": 2}, {"nonce": "b" * 32}, {"ready": 1}, {"runtime_manifest": None}, {"runtime_manifest": "0" * 63},
                   {"timestamp": 999}, {"timestamp": "x"}, {"coverage": {"ipv4": "open"}}, {"coverage": None}):
        assert not health.valid(json.dumps({**good, **change}).encode(), "a" * 32, 1015)
    assert not health.valid(b"[]", "", 0) and not health.valid(b"<html>", "", 0)


def test_certificate_state_comes_from_the_system(tmp_path, certificate):
    bundle, pem = tmp_path / "bundle", certificate.read_text()
    bundle.write_text("# other\n")
    store = Certificates(bundle, ("true",))
    assert not store.trusted(pem)
    with pytest.raises(Problem, match="certificate.failed"):
        store.trust(pem)  # the helper said yes, but nothing changed
    bundle.write_text("# ours\n" + pem)
    assert store.trusted(pem) and not store.trusted("") and not store.trusted("nonsense")
    with pytest.raises(Cancelled):
        Certificates(bundle, ("sh", "-c", "exit 126")).remove(pem)


# The window

def pump(seconds=0.3):
    from gi.repository import GLib
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)


def texts_in(widget):
    from gi.repository import Gtk
    found = [widget.get_label()] if isinstance(widget, (Gtk.Label, Gtk.Button)) and widget.get_label() else []
    child = widget.get_first_child()
    while child:
        if child.get_visible():
            found += texts_in(child)
        child = child.get_next_sibling()
    return found


CASES = {
    "join": State(), "join-error": State(error="join.badCode"), "off": State(True, True, trusted=True, person="דנה", level="high"),
    "on": State(True, True, "on", True, person="דנה", level="high", offers_apps=True),
    "approval": State(True, True, "on", False, person="דנה", level="high"),
    "unfiltered": State(True, True, "on", True, person="אבא", level="none"),
    "blocked": State(True, True, "on", True, person="יוסי", level="blocked"),
    "failed": State(True, True, "failed", True, person="דנה", level="high"),
    "removed": State(True, False, "off", True, True, person="דנה", level="high"),
    "other": State(False, True, "on"),
}


@pytest.fixture(scope="module")
def window():
    from pureline.window import Adw, Gtk, HomeWindow, use_style
    Adw.init()
    sentence.language = "he"
    Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
    use_style()
    window = HomeWindow(Asked())
    window.present()
    yield window
    sentence.language = "en"


class Asked:
    def __init__(self): self.calls = []
    def __getattr__(self, name): return lambda *values: self.calls.append((name, *values))


@pytest.mark.parametrize("name", CASES)
def test_window_says_what_is_true(window, name):
    state = CASES[name]
    window.show(state)
    pump()
    said = texts_in(window.body)
    if state.joined or state.profile:
        assert sentence.text(sentence.sentence(state)[0] + ".title") in said
    assert (sentence.text("status.on.title") in said) == (name == "on")
    assert (sentence.text("approval.action") in said) == (name == "approval")
    assert (sentence.text("off.action") in said) == (name in ("on", "approval"))
    folder = ROOT / "linuxapp/.pictures"
    if folder.is_dir():  # for a person to look at
        for scheme in ("light", "dark"):
            draw(window, folder / f"{name}-{scheme}.png", scheme)


def draw(window, file, scheme):
    from gi.repository import Adw, Gtk
    manager = Adw.StyleManager.get_default()
    manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK if scheme == "dark" else Adw.ColorScheme.FORCE_LIGHT)
    pump(0.5)
    size = window.get_width(), window.get_height()
    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(window).snapshot(snapshot, *size)
    window.get_renderer().render_texture(snapshot.to_node(), None).save_to_png(str(file))


def test_typing_a_code_survives_the_regular_check(window):
    window.actions = asked = Asked()
    window.shown, window.entry = None, None
    window.show(State())
    assert not window.submit.get_sensitive()
    window.entry.set_text("abcde-fg23")
    assert not window.submit.get_sensitive()
    window.entry.set_text("abcde-fg234")
    window.show(State(error="join.unreachable"))
    assert window.entry.get_text() == "abcde-fg234" and window.problem.get_visible()
    window.submit.emit("clicked")
    assert asked.calls == [("join", "abcde-fg234")]
    window.show(State(busy=True))
    assert not window.submit.get_sensitive()


def test_turning_off_asks_first(window):
    window.actions = asked = Asked()
    window.show(CASES["on"])
    pump(0.1)
    find(window.body, sentence.text("off.action")).emit("clicked")
    pump(0.1)
    dialog = window.get_visible_dialog()
    assert not asked.calls and dialog.get_heading() == sentence.text("off.question")
    dialog.emit("response", "cancel")
    assert not asked.calls
    dialog.emit("response", "yes")
    assert asked.calls == [("turn_off",)]
    dialog.force_close()


def find(widget, label):
    from gi.repository import Gtk
    if isinstance(widget, Gtk.Button) and widget.get_label() == label:
        return widget
    child = widget.get_first_child()
    while child:
        if (found := find(child, label)) is not None:
            return found
        child = child.get_next_sibling()


APPS = AppList((App("instagram", {"he": "אינסטגרם", "en": "Instagram"}), App("facebook", {"he": "פייסבוק", "en": "Facebook"}),
                App("whatsapp", {"he": "וואטסאפ", "en": "WhatsApp"}, "open"),
                App("telegram", {"he": "טלגרם", "en": "Telegram"}, "block"),
                App("maccabi", {"he": "מכבי", "en": "Maccabi"}, "open", True)), True)


def test_the_list_of_apps(window):
    from pureline.apps_page import AppsPage
    window.actions = asked = Asked()
    window.pages.push(page := AppsPage(asked))
    (name, answer), = asked.calls
    assert name == "apps"
    answer(None)
    pump(0.1)
    assert sentence.text("apps.failed") == page.failed.get_title() and page.stack.get_visible_child() is page.failed
    answer(APPS)
    pump(0.5)
    said = texts_in(page.groups)
    assert [said.count(sentence.text(k)) for k in ("apps.undecided", "level.none", "level.blocked", "apps.managed")] == [2, 2, 1, 1]
    assert sentence.text("apps.untilBlocked") in page.note.get_label()
    folder = ROOT / "linuxapp/.pictures"
    if folder.is_dir():
        for scheme in ("light", "dark"):
            draw(window, folder / f"apps-{scheme}.png", scheme)
    page.search.set_text("tele")
    page._filter()
    assert [row.get_title() for _, row, _ in page.rows if row.get_visible()] == ["טלגרם"]
    page.search.set_text("zzz")
    page._filter()
    assert page.nothing.get_visible()
    page.search.set_text("")
    page._filter()
    rows = {row.get_title(): row for _, row, _ in page.rows}
    assert rows["מכבי"].get_activatable_widget() is None  # chosen by someone else
    rows["אינסטגרם"].get_activatable_widget().activate_action("row.choose", GLib_string("block"))
    name, app, choice, done = asked.calls[-1]
    assert (name, app, choice) == ("choose", "instagram", "block") and not page.groups.get_sensitive()
    done(APPS, False)
    assert page.groups.get_sensitive()
    window.pages.pop()


def GLib_string(value):
    from gi.repository import GLib
    return GLib.Variant("s", value)


def test_the_way_to_the_list_exists_only_where_choices_matter(window):
    window.actions = Asked()
    for name, there in (("on", True), ("off", True), ("unfiltered", False), ("blocked", False), ("removed", False), ("older", False)):
        window.show(CASES["off"] if name == "older" else replace(CASES[name], offers_apps=True))
        assert (sentence.text("apps.title") in texts_in(window.body)) == there, name
