"""In-app help and settings screen, driven by keyboard, gamepad or mouse: opening, editing and input."""

import pygame

from tello_revived.config.paths import ANDROID
from tello_revived.i18n import t
from tello_revived.system import desktop_entry
from tello_revived.telemetry.flight_history import Flights
from tello_revived.ui.menu.pages import TAB_LABELS, TABS, MenuPages
from tello_revived.ui.menu.view import MenuView


class Menu:
    """The help and settings window over the flight screen. Its rows are in pages.py, drawing in view.py."""

    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self.is_open = False
        self.tab = 0
        self.sel = 0
        self.scroll = 0
        self.capture = None  # ("key" | "pad", action) while waiting for a new binding
        self.graph = None  # the Flight shown as a graph on the Flights page
        self.pending_delete = None  # a flight log waiting for the second Del / Square
        self.device = "mouse" if ANDROID else "keyboard"  # on a phone, taps come as mouse clicks
        self.flights = Flights()  # past flights, for the Flights page
        self.pages = MenuPages(self)
        self.view = MenuView(self)

    def rows(self):
        """The rows of the page that's showing."""
        return self.pages.rows()

    def draw(self):
        self.view.draw()

    # ---- what the rows' buttons do --------------------------------------------

    def run_mission(self, path):
        self.app.missions.start(path)
        if self.app.missions.current:
            self.close()  # watch it fly

    def run_preset(self, number):
        self.app.missions.start_preset(number)
        if self.app.missions.current:
            self.close()

    def show_graph(self, flight):
        self.graph = flight

    def selected_flight(self):
        """The flight Del / Square applies to: the one shown, or the one highlighted in the list."""
        if self.graph:
            return self.graph
        rows = self.rows()
        return getattr(rows[self.sel], "flight", None) if self.sel < len(rows) else None

    def delete_flight(self, flight):
        """First press asks, the second deletes the log (it can't be undone)."""
        if self.pending_delete != flight.path:
            self.pending_delete = flight.path
            return
        self.pending_delete = None
        try:
            flight.path.unlink()
        except OSError as e:
            return self.app.tello.log(t("menu.couldnt_delete_file_error", file=flight.path.name, error=e.strerror or e))
        self.flights.cache.pop(flight.path, None)
        self.graph = None
        self.app.tello.log(t("menu.deleted_file", file=flight.path.name))
        self._fix_selection(-1)

    def toggle_menu_entry(self):
        """Linux: add Tello Revived to the applications menu, or remove it if it's there."""
        if desktop_entry.installed():
            desktop_entry.remove()
            self.app.tello.log(t("app.removed_from_the_applications_menu"))
        elif problem := desktop_entry.add():
            self.app.tello.log(t("app.couldnt_add_to_the_applications_menu", problem=problem))
        else:
            self.app.tello.log(t("app.added_to_the_applications_menu"))

    # ---- open / close --------------------------------------------------------

    def open(self, tab="Help"):
        self.is_open = True
        self.tab = TABS.index(tab)
        self.sel = self.scroll = 0
        self.capture = None
        self._fix_selection(1)

    def close(self):
        self.is_open = False
        self.capture = None
        self.graph = None

    def toggle(self, tab):
        if self.is_open:
            self.close()
        else:
            self.open(tab)

    def toggle_help(self):
        self.toggle("Help")

    def toggle_settings(self):
        self.toggle("Keyboard")

    def toggle_missions(self):
        """The Autopilot page (ready-made and your own routes): opens it, or closes it if it's showing."""
        if self.is_open and self.tab == TABS.index("Autopilot") and not self.graph:
            self.close()
        elif self.is_open:
            self.switch_tab(TABS.index("Autopilot") - self.tab)
        else:
            self.open("Autopilot")

    # ---- editing -------------------------------------------------------------

    def changed(self, section, key):
        self.settings.save()
        self.app.on_setting_changed(section, key)

    def reset(self, section):
        self.settings.reset(section)
        self.app.on_setting_changed(section, None)
        self.app.tello.log(t("menu.page_reset_to_defaults", page=t(TAB_LABELS[TABS[self.tab]])))

    def activate(self, row, direction=1):
        s = self.settings
        if row.kind == "toggle":
            s[row.section][row.key] = not s[row.section][row.key]
        elif row.kind == "choice":
            values = [v for v, _ in row.options]
            cur = s[row.section][row.key]
            i = values.index(cur) if cur in values else 0
            s[row.section][row.key] = values[(i + direction) % len(values)]
        elif row.kind == "number":
            v = s[row.section][row.key] + direction * row.step
            v = min(row.hi, max(row.lo, v))
            s[row.section][row.key] = round(v, 4) if isinstance(row.step, float) else int(v)
        elif row.kind in ("key", "pad"):
            self.capture = (row.kind, row.key)
            return
        elif row.kind == "button":
            row.fn()
            return
        else:
            return
        self.changed(row.section, row.key)

    def clear_binding(self, row):
        if row.kind in ("key", "pad"):
            self.settings[row.section][row.key] = None
            self.changed(row.section, row.key)

    def bind(self, value):
        kind, action = self.capture
        section = "keys" if kind == "key" else "pad"
        self.settings[section][action] = value
        self.capture = None
        self.changed(section, action)

    # ---- input ---------------------------------------------------------------

    def handle_key(self, ev):
        self.device = "keyboard"
        if self.capture:
            if ev.key == pygame.K_ESCAPE:
                self.capture = None
            elif self.capture[0] == "key":
                self.bind(ev.scancode)
            return
        keys = self.settings["keys"]
        if TABS[self.tab] == "Flights" and ev.key == pygame.K_DELETE:
            if flight := self.selected_flight():
                self.delete_flight(flight)
            return
        self.pending_delete = None  # any other key cancels a delete
        if self.graph:  # back to the list (Tab still changes page)
            if ev.key == pygame.K_TAB:
                self.switch_tab(-1 if ev.mod & pygame.KMOD_SHIFT else 1)
            elif ev.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE, pygame.K_RETURN, pygame.K_SPACE):
                self.graph = None
            return
        rows = self.rows()
        row = rows[self.sel] if self.sel < len(rows) else None
        k = ev.key
        if ev.scancode == keys["autopilot"]:
            self.toggle_missions()
        elif k == pygame.K_ESCAPE or ev.scancode in (keys["help"], keys["settings"]):
            self.close()
        elif k == pygame.K_TAB:
            self.switch_tab(-1 if ev.mod & pygame.KMOD_SHIFT else 1)
        elif k in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            self.switch_tab(-1 if k == pygame.K_PAGEUP else 1)
        elif k in (pygame.K_UP, pygame.K_DOWN):
            self.move(-1 if k == pygame.K_UP else 1)
        elif row and k in (pygame.K_LEFT, pygame.K_RIGHT):
            if row.kind in ("toggle", "choice", "number"):
                self.activate(row, -1 if k == pygame.K_LEFT else 1)
        elif row and k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self.activate(row)
        elif row and k == pygame.K_DELETE:
            self.clear_binding(row)

    def handle_pad(self, b):
        self.device = "gamepad"
        if self.capture:
            if self.capture[0] == "pad":
                self.bind(b)
            return
        if TABS[self.tab] == "Flights" and b == "square":
            if flight := self.selected_flight():
                self.delete_flight(flight)
            return
        self.pending_delete = None  # any other button cancels a delete
        if self.graph:
            if b in ("l1", "r1"):
                self.switch_tab(-1 if b == "l1" else 1)
            elif b in ("circle", "cross"):
                self.graph = None
            return
        rows = self.rows()
        row = rows[self.sel] if self.sel < len(rows) else None
        if b == self.settings["pad"]["autopilot"] and b not in ("up", "down", "left", "right", "cross"):
            self.toggle_missions()
        elif b in ("circle",) or b == self.settings["pad"]["menu"]:
            self.close()
        elif b in ("l1", "r1"):
            self.switch_tab(-1 if b == "l1" else 1)
        elif b in ("up", "down"):
            self.move(-1 if b == "up" else 1)
        elif row and b in ("left", "right") and row.kind in ("toggle", "choice", "number"):
            self.activate(row, -1 if b == "left" else 1)
        elif row and b == "cross":
            self.activate(row)
        elif row and b == "square":
            self.clear_binding(row)

    def handle_mouse(self, ev):
        self.device = "mouse"
        if ev.type == pygame.MOUSEWHEEL:
            self.move(-ev.y)
            return
        if ev.type != pygame.MOUSEBUTTONDOWN or ev.button not in (1, 3):
            return
        self.capture = None
        view = self.view
        if view.box and not view.box.collidepoint(ev.pos) or view.close_rect and view.close_rect.collidepoint(ev.pos):
            return self.close()  # clicked (or tapped) outside the window, or its X
        if self.graph and not any(r.collidepoint(ev.pos) for r in view.tab_rects):
            self.graph = None  # a click goes back to the list
            return
        for i, rect in enumerate(view.tab_rects):
            if rect.collidepoint(ev.pos):
                self.switch_tab(i - self.tab)
                return
        rows = self.rows()
        for rect, i, value_rect in view.row_rects:
            if rect.collidepoint(ev.pos) and rows[i].selectable:
                self.sel = i
                back = ev.button == 3 or (value_rect and ev.pos[0] < value_rect.centerx
                                          and rows[i].kind in ("choice", "number"))
                self.activate(rows[i], -1 if back else 1)
                return

    def switch_tab(self, delta):
        self.graph = None
        self.tab = (self.tab + delta) % len(TABS)
        self.sel = self.scroll = 0
        self._fix_selection(1)

    def move(self, delta):
        rows = self.rows()
        if not any(r.selectable for r in rows):
            self.scroll = max(0, self.scroll + delta)
            return
        self.sel = (self.sel + delta) % len(rows)
        self._fix_selection(delta)

    def _fix_selection(self, delta):
        rows = self.rows()
        if not any(r.selectable for r in rows):
            return
        while not rows[self.sel].selectable:
            self.sel = (self.sel + (1 if delta >= 0 else -1)) % len(rows)
