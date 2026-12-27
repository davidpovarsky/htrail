"""The one window. It draws a State and passes on what the person chose; it decides nothing."""
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk, Pango

from .apps_page import STYLE as APPS_STYLE, AppsPage
from .join import clean_code
from .sentence import level_name, sentence, text

ICONS = {"on": "object-select-symbolic", "wait": "content-loading-symbolic", "attention": "dialog-warning-symbolic",
         "off": "system-shutdown-symbolic", "join": "list-add-symbolic"}

STYLE = """
:root { --accent-bg-color: %(accent)s; --accent-fg-color: %(on_accent)s; --accent-color: %(accent)s; }
.pl-mark { min-width: 64px; min-height: 64px; border-radius: 999px; -gtk-icon-size: 30px;
           color: alpha(currentColor, .7); background: alpha(currentColor, .1); }
.pl-mark.on { color: %(on_accent)s; background: %(accent)s; }
.pl-mark.attention { color: var(--warning-color); background: alpha(var(--warning-bg-color), .2); }
.pl-mark.join { color: %(accent)s; background: alpha(%(accent)s, .15); }
.pl-person avatar, avatar.pl-person { color: %(accent)s; background: alpha(%(accent)s, .15); }
.pl-level { border-radius: 999px; padding: 3px 12px; font-weight: 600; font-size: .9em; }
.pl-level.high { background: %(high)s; color: %(on_high)s; }
.pl-level.none, .pl-level.unknown { background: %(none)s; color: %(on_none)s; }
.pl-level.blocked { background: %(blocked)s; color: %(on_blocked)s; }
""" + APPS_STYLE
# The colours of the other apps: iosapp/WireGuardIntegration/App/Home (PurelineStyle, PurelineLevelBadge).
LIGHT = dict(accent="#1F5C4A", on_accent="#FFFFFF", high="#BFE6CF", on_high="#0F5134", none="#E1E4E6", on_none="#454B50",
             blocked="#F9D3CF", on_blocked="#8E1F17", open="#FBE3C4", on_open="#7A4300")
DARK = dict(accent="#73C7A6", on_accent="#000000", high="#174630", on_high="#93E0B6", none="#3A3D40", on_none="#D3D7DA",
            blocked="#54211D", on_blocked="#FFB0A8", open="#4F3511", on_open="#FFCE8F")


def use_style():
    """Applies the colours now and whenever the system changes between light and dark."""
    provider, manager = Gtk.CssProvider(), Adw.StyleManager.get_default()

    def apply(*_):
        provider.load_from_string(STYLE % (DARK if manager.get_dark() else LIGHT))
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    manager.connect("notify::dark", apply)
    apply()


def label(content, *classes):
    return Gtk.Label(label=content, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, justify=Gtk.Justification.CENTER,
                     max_width_chars=34, css_classes=list(classes))


class HomeWindow(Adw.ApplicationWindow):
    """`actions` has join(code), trust(), turn_on(), turn_off(), leave(), lock(code) and unlock(code); each returns at once."""

    def __init__(self, actions, **properties):
        super().__init__(title="Pureline", default_width=420, default_height=560, width_request=340, height_request=360,
                         **properties)
        self.actions, self.shown, self.joining_again = actions, None, False
        header = Adw.HeaderBar(show_title=False)
        view = Adw.ToolbarView()
        view.add_top_bar(header)
        self.toasts = Adw.ToastOverlay()
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, valign=Gtk.Align.CENTER,
                            margin_top=12, margin_bottom=36, margin_start=24, margin_end=24)
        self.toasts.set_child(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                 child=Adw.Clamp(maximum_size=400, child=self.body)))
        view.set_content(self.toasts)
        self.pages = Adw.NavigationView()
        self.pages.add(Adw.NavigationPage(title="Pureline", tag="home", child=view))
        self.set_content(self.pages)

    def show(self, state):
        if state == self.shown:
            return  # rebuilding would take away the keyboard focus and a half-typed code
        before, self.shown = self.shown, state
        if state.joined:
            self.joining_again = False
        if self.joining_again or not (state.joined or state.profile):
            if before is not None and getattr(self, "entry", None) is not None:
                self._update_join(state)
            else:
                self._replace(self._join(state))
        else:
            self.entry = None
            self._replace(self._connection(state))
            title = text(sentence(state)[0] + ".title")
            if before is not None and before.joined and sentence(before)[0] != sentence(state)[0]:
                self.announce(title, Gtk.AccessibleAnnouncementPriority.MEDIUM)

    def _replace(self, parts):
        while (child := self.body.get_first_child()) is not None:
            self.body.remove(child)
        for part in parts:
            self.body.append(part)

    # Joining

    def _join(self, state):
        self.entry = Adw.EntryRow(title=text("join.code"), input_purpose=Gtk.InputPurpose.ALPHA,
                                  input_hints=Gtk.InputHints.NO_SPELLCHECK | Gtk.InputHints.UPPERCASE_CHARS)
        self.entry.connect("changed", lambda _: self._update_join(self.shown))
        self.entry.connect("entry-activated", lambda _: self._submit())
        group = Adw.PreferencesGroup()
        group.add(self.entry)
        self.submit = self._button("join.action", self._submit, "suggested-action")
        self.problem = label("", "error")
        self._update_join(state)
        return [self._heading("join", text("join.title"), text("join.detail")), group, self.problem, self.submit]

    def _update_join(self, state):
        self.entry.set_sensitive(not state.busy)
        self.submit.set_sensitive(not state.busy and len(clean_code(self.entry.get_text())) == 10)
        self.submit.set_child(Adw.Spinner() if state.busy else None)
        if not state.busy:
            self.submit.set_label(text("join.action"))
        self.problem.set_label(text(state.error) if state.error else "")
        self.problem.set_visible(state.error is not None)

    def _submit(self):
        if self.submit.get_sensitive():
            self.actions.join(self.entry.get_text())

    # The connected computer

    def _connection(self, state):
        key, mark = sentence(state)
        parts = [self._heading(mark, text(key + ".title"), text(key + ".detail"))]
        if state.error:
            parts.append(label(text(state.error), "error"))
        if not state.joined:
            parts += self._unlocking(state) if state.locked else [self._button("join.again", self._join_again)]
            return parts
        group = Adw.PreferencesGroup()
        if not state.trusted and not state.removed:
            approval = Adw.PreferencesGroup(title=text("approval.title"), description=text("approval.detail"))
            approval.add(self._button("approval.action", self.actions.trust, "suggested-action", sensitive=not state.busy))
            parts.append(approval)
        if state.person:
            row = Adw.ActionRow(title=state.person, use_markup=False, subtitle=text("person.level"))
            avatar = Adw.Avatar(size=36, text=state.person, show_initials=True)
            avatar.add_css_class("pl-person")
            row.add_prefix(avatar)
            known = state.level if state.level in ("high", "none", "blocked") else "unknown"
            row.add_suffix(Gtk.Label(label=level_name(state.level), valign=Gtk.Align.CENTER, css_classes=["pl-level", known]))
            group.add(row)
        if state.offers_apps and state.level == "high" and not state.removed and not state.locked:  # at the other levels nothing or everything passes
            apps = Adw.ActionRow(title=text("apps.title"), activatable=True)
            apps.add_suffix(Gtk.Image(icon_name="go-next-symbolic", accessible_role=Gtk.AccessibleRole.PRESENTATION))
            apps.connect("activated", lambda _: self.pages.push(AppsPage(self.actions)))
            group.add(apps)
        if state.locked:
            return parts + self._unlocking(state) + ([group] if state.person else [])
        if state.trusted and state.phase in ("on", "checking", "unconfirmed") and not state.removed:
            lock = Adw.ButtonRow(title=text("lock.action"), sensitive=not state.busy)
            lock.connect("activated", lambda _: self._ask_code("lock", self.actions.lock, twice=True))
            group.add(lock)
        remove = Adw.ButtonRow(title=text("leave.action"), sensitive=not state.busy)
        remove.connect("activated", lambda _: self._ask("leave", "leave.action", self.actions.leave))
        group.add(remove)
        if not state.removed:
            parts.append(self._toggle(state))
        parts.append(group)
        return parts

    def _toggle(self, state):
        if state.phase in ("off", "failed"):
            return self._button("retry.action" if state.phase == "failed" else "on.action", self.actions.turn_on,
                                "suggested-action", sensitive=not state.busy)
        if state.phase == "connecting":
            return self._button("cancel.action", self.actions.turn_off, sensitive=not state.busy)
        if state.level == "none":  # nothing is filtered, so nothing would become exposed
            return self._button("disconnect.action", self.actions.turn_off, sensitive=not state.busy)
        name = "disconnect.action" if state.level == "blocked" else "off.action"
        return self._button(name, lambda: self._ask("off", "off.action", self.actions.turn_off), sensitive=not state.busy)

    def _unlocking(self, state):
        return [label(text("lock.on"), "dim-label"),
                self._button("unlock.action", lambda: self._ask_code("unlock", self.actions.unlock), sensitive=not state.busy)]

    def _join_again(self):
        self.joining_again, state, self.shown = True, self.shown, None
        self.show(state)

    def _ask(self, about, action, done):
        dialog = Adw.AlertDialog(heading=text(about + ".question"), body=text(about + ".message"),
                                 default_response="cancel", close_response="cancel")
        dialog.add_response("cancel", text("cancel.action"))
        dialog.add_response("yes", text(action))
        dialog.set_response_appearance("yes", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", lambda _, answer: done() if answer == "yes" else None)
        dialog.present(self)

    def _ask_code(self, about, done, twice=False):
        """A new code is typed twice, because nobody can read it back."""
        rows = [Adw.PasswordEntryRow(title=text(key)) for key in ((about + ".code", "lock.again") if twice else (about + ".code",))]
        group = Adw.PreferencesGroup()
        dialog = Adw.AlertDialog(heading=text(about + ".question"), body=text(about + ".message"), extra_child=group,
                                 close_response="cancel", default_response="yes")
        dialog.add_response("cancel", text("cancel.action"))
        dialog.add_response("yes", text(about + ".action"))
        dialog.set_response_appearance("yes", Adw.ResponseAppearance.SUGGESTED)

        def check(*_):
            code = rows[0].get_text()
            dialog.set_response_enabled("yes", len(code) >= 4 and all(row.get_text() == code for row in rows))
        for row in rows:
            row.set_activates_default(True)
            row.connect("changed", check)
            group.add(row)
        check()
        dialog.connect("response", lambda _, answer: done(rows[0].get_text()) if answer == "yes" else None)
        dialog.present(self)
        rows[0].grab_focus()

    # Pieces

    def _heading(self, mark, title, detail):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        # The words beside the mark say the same, so screen readers skip it.
        box.append(Gtk.Image(icon_name=ICONS[mark], halign=Gtk.Align.CENTER, margin_bottom=8, css_classes=["pl-mark", mark],
                             accessible_role=Gtk.AccessibleRole.PRESENTATION))
        box.append(label(title, "title-1"))
        if detail:  # empty when the title already says everything
            box.append(label(detail, "dim-label"))
        return box

    def _button(self, key, action, *classes, sensitive=True):
        button = Gtk.Button(label=text(key), halign=Gtk.Align.CENTER, sensitive=sensitive, css_classes=["pill", *classes])
        button.connect("clicked", lambda _: action())
        return button
