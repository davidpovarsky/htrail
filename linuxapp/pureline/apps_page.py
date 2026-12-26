"""The apps that cannot be filtered, and what to do with each. The same screen exists in the apps of the other systems."""
from gi.repository import Adw, Gio, GLib, Gtk

from . import sentence
from .sentence import text

# One look for all systems: the colour of an app's letter follows from its id (docs/PLATFORM_APPS.md).
COLOURS = ("#C13584", "#1668D6", "#1A7F45", "#0F7F66", "#4B6FD6", "#B4232A", "#8A5A00", "#6B4FB3")
STYLE = """
.pl-app { border-radius: 8px; min-width: 32px; min-height: 32px; color: white; font-weight: 700; }
.pl-level.open { background: %(open)s; color: %(on_open)s; }
""" + "".join(f".pl-app.c{i} {{ background: {colour}; }}\n" for i, colour in enumerate(COLOURS))
TAGS = {"": ("apps.undecided", "open"), "open": ("level.none", "none"), "block": ("level.blocked", "blocked")}


def name_of(app):
    return app.names.get(sentence.language) or app.names.get("en") or app.id


class AppsPage(Adw.NavigationPage):
    """`actions` has apps(done) and choose(id, choice, done); both answer later, in the drawing thread."""

    def __init__(self, actions):
        super().__init__(title=text("apps.title"), tag="apps")
        self.actions, self.rows = actions, []
        self.search = Gtk.SearchEntry(placeholder_text=text("apps.search"), margin_bottom=12)
        self.search.connect("search-changed", lambda _: self._filter())
        self.note = Gtk.Label(wrap=True, xalign=0, margin_bottom=12, css_classes=["dim-label"])
        self.nothing = Gtk.Label(label=text("apps.nothing"), visible=False, margin_top=24, css_classes=["dim-label"])
        self.groups = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=12, margin_bottom=24, margin_start=16, margin_end=16)
        for part in (self.note, self.search, self.groups, self.nothing):
            body.append(part)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=Adw.Clamp(maximum_size=520, child=body))
        self.wait = Adw.Spinner(width_request=32, height_request=32, halign=Gtk.Align.CENTER)
        retry = Gtk.Button(label=text("retry.action"), halign=Gtk.Align.CENTER, css_classes=["pill"])
        retry.connect("clicked", lambda _: self.load())
        self.failed = Adw.StatusPage(icon_name="network-offline-symbolic", title=text("apps.failed"), child=retry)
        self.stack = Gtk.Stack()
        for part in (self.wait, self.scroll, self.failed):
            self.stack.add_child(part)
        self.toasts = Adw.ToastOverlay(child=self.stack)
        view = Adw.ToolbarView(content=self.toasts)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        self.load()

    def load(self):
        self.stack.set_visible_child(self.wait)
        self.actions.apps(self.show_list)

    def show_list(self, found):
        if found is None:
            self.stack.set_visible_child(self.failed)
            return
        place = self.scroll.get_vadjustment().get_value()
        while (child := self.groups.get_first_child()) is not None:
            self.groups.remove(child)
        self.rows = []
        waiting = [a for a in found.apps if not a.choice]
        self.note.set_label(text("apps.note") + (" " + text("apps.untilBlocked" if found.blocked else "apps.untilToday")
                                                 if waiting else ""))
        for title, apps in (("apps.toChoose", waiting), ("apps.chosen", [a for a in found.apps if a.choice])):
            if apps:
                group = Adw.PreferencesGroup(title=text(title))
                for app in apps:
                    row = self._row(app)
                    group.add(row)
                    self.rows.append((group, row, " ".join([*app.names.values(), app.id]).casefold()))
                self.groups.append(group)
        self._filter()
        self.stack.set_visible_child(self.scroll)
        # The list is drawn anew after a choice; the person stays where they were.
        GLib.idle_add(lambda: self.scroll.get_vadjustment().set_value(place) and False)

    def _row(self, app):
        name = name_of(app)
        row = Adw.ActionRow(title=name, use_markup=False)
        row.add_prefix(Gtk.Label(label=name[0].upper(), valign=Gtk.Align.CENTER,
                                 css_classes=["pl-app", f"c{sum(app.id.encode()) % len(COLOURS)}"],
                                 accessible_role=Gtk.AccessibleRole.PRESENTATION))
        key, look = TAGS.get(app.choice, TAGS[""])
        tag = Gtk.Label(label=text(key), valign=Gtk.Align.CENTER, css_classes=["pl-level", look])
        if app.managed:
            row.set_subtitle(text("apps.managed"))
            row.add_suffix(tag)
            return row
        menu, actions = Gio.Menu(), Gio.SimpleActionGroup()
        choose = Gio.SimpleAction.new_stateful("choose", GLib.VariantType("s"), GLib.Variant("s", app.choice))
        choose.connect("activate", lambda _, value: self._choose(app, value.get_string()))
        actions.add_action(choose)
        for value in ("block", "open"):
            menu.append(text("apps." + value), f"row.choose::{value}")
        inside = Gtk.Box(spacing=6)
        inside.append(tag)
        inside.append(Gtk.Image(icon_name="pan-down-symbolic"))
        button = Gtk.MenuButton(child=inside, menu_model=menu, valign=Gtk.Align.CENTER, css_classes=["flat"])
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"{name}, {text(key)}"])
        row.insert_action_group("row", actions)
        row.add_suffix(button)
        row.set_activatable_widget(button)
        return row

    def _choose(self, app, choice):
        if choice == app.choice:
            return
        self.groups.set_sensitive(False)

        def done(found, kept):
            self.groups.set_sensitive(True)
            if found is not None:
                self.show_list(found)
            if not kept:
                self.toasts.add_toast(Adw.Toast(title=text("apps.notSaved")))
        self.actions.choose(app.id, choice, done)

    def _filter(self):
        wanted, shown = self.search.get_text().strip().casefold(), set()
        for group, row, words in self.rows:
            row.set_visible(wanted in words)
            if wanted in words:
                shown.add(group)
        for group in {g for g, _, _ in self.rows}:
            group.set_visible(group in shown)
        self.nothing.set_visible(bool(self.rows) and not shown)
