"""Drawing the menu: tabs, rows and their values, and the button guide."""

import time

import pygame

from tello_revived import VERSION
from tello_revived.config.paths import ANDROID
from tello_revived.i18n import N_, t
from tello_revived.input.labels import key_label, pad_label
from tello_revived.ui.menu.graph import FlightGraph
from tello_revived.ui.menu.pages import STREAM_KEYS, TAB_LABELS, TABS
from tello_revived.ui.theme import ACCENT, DIM, GREEN, KEY, RED, TEXT, YELLOW

LINE = (70, 80, 100)  # the window's outline and dividers
ROW_H = 28
HINT_H = 26  # line above the button bar for the highlighted setting's hint


class MenuView:
    """Draws the menu. Remembers where the tabs, rows and buttons are, for mouse clicks."""

    def __init__(self, menu):
        self.menu = menu
        self.settings = menu.settings
        self.tello = menu.app.tello
        self.window = menu.app.window
        self.graph = FlightGraph(self.window, self.settings)
        self.box = None  # where the window was drawn: a click outside it closes it
        self.close_rect = None  # its X button
        self.tab_rects = []
        self.row_rects = []

    def draw(self):
        window, screen = self.window, self.window.screen
        sw, sh = screen.get_size()
        box = pygame.Rect(0, 0, min(880, sw - 24), sh - 24)
        box.center = (sw // 2, sh // 2)
        self.box = box
        window.panel(box, 228)
        pygame.draw.rect(screen, LINE, box, 1)
        self.draw_tabs(box)
        if self.menu.graph:
            self.graph.draw(self.menu.graph, pygame.Rect(box.left + 20, box.top + 62, box.width - 40, box.height - 62 - 48))
        else:
            self.draw_rows(box)
        pygame.draw.line(screen, LINE, (box.left, box.bottom - 36), (box.right, box.bottom - 36))
        window.text(self.footer(), (box.centerx, box.bottom - 27), DIM, window.font_small, "midtop")

    def draw_tabs(self, box):
        """The tabs along the top, the close button and the version."""
        window, screen = self.window, self.window.screen
        self.tab_rects = []
        x = box.left + 16
        for i, name in enumerate(TABS):
            name = t(TAB_LABELS[name])
            img = window.font_small.render(name, True, (255, 255, 255))
            rect = pygame.Rect(x, box.top + 12, img.get_width() + 20, 28)
            if i == self.menu.tab:
                pygame.draw.rect(screen, (50, 75, 120), rect, border_radius=6)
            window.text(name, rect.center, (255, 255, 255) if i == self.menu.tab else DIM, window.font_small, "center")
            self.tab_rects.append(rect)
            x = rect.right + 6
        # close button, drawn as an X (phone fonts may not have the character)
        self.close_rect = pygame.Rect(box.right - 44, box.top + 12, 30, 28)
        inner = self.close_rect.inflate(-14, -12)
        for a, b in ((inner.topleft, inner.bottomright), (inner.bottomleft, inner.topright)):
            pygame.draw.line(screen, KEY, a, b, 3)
        version = window.font_small.render(f"Tello Revived v{VERSION}", True, DIM)
        if x + version.get_width() + 16 < self.close_rect.left:  # skip on narrow windows
            window.text(f"Tello Revived v{VERSION}", (self.close_rect.left - 12, box.top + 26), DIM, window.font_small,
                        "midright")
        pygame.draw.line(screen, LINE, (box.left, box.top + 50), (box.right, box.top + 50))

    def draw_rows(self, box):
        """The page's rows that fit, scrolled to keep the highlighted one in view, and its hint."""
        window, menu = self.window, self.menu
        top, bottom = box.top + 62, box.bottom - 44 - HINT_H
        rows = menu.rows()
        visible = max(1, (bottom - top) // ROW_H)
        if len(rows) + (TABS[menu.tab] == "Help") > visible:
            visible -= 1  # leave room for the "more" line
        if any(r.selectable for r in rows):
            menu.scroll = min(max(menu.scroll, menu.sel - visible + 1), menu.sel)
        menu.scroll = max(0, min(menu.scroll, max(0, len(rows) - visible + (1 if TABS[menu.tab] == "Help" else 0))))
        self.row_rects = []
        y = top
        if TABS[menu.tab] == "Help":
            if ANDROID:  # no keyboard column
                heads = [(20, N_("menu.column_control")), (330, N_("menu.column_gamepad"))]
            else:
                heads = [(20, N_("menu.column_control")), (330, N_("menu.column_keyboard")), (560, N_("menu.column_gamepad"))]
            for x_off, head in heads:
                window.text(t(head), (box.left + x_off, y), ACCENT, window.font_small)
            y += ROW_H
            visible -= 1
        for i in range(menu.scroll, min(len(rows), menu.scroll + visible)):
            rect = pygame.Rect(box.left + 8, y, box.width - 16, ROW_H - 2)
            value_rect = self.draw_row(rows[i], i == menu.sel, box, rect, y)
            self.row_rects.append((rect, i, value_rect))
            y += ROW_H
        if menu.scroll + visible < len(rows):
            window.text(f"v  {t('menu.more_below')}  v", (box.centerx, y + 5), DIM, window.font_small, "midtop")
        elif menu.scroll > 0:
            window.text(f"^  {t('menu.more_above')}  ^", (box.centerx, y + 5), DIM, window.font_small, "midtop")

        row = rows[menu.sel] if menu.sel < len(rows) and rows[menu.sel].selectable else None
        if row and row.hint and not menu.capture:
            window.text(t(row.hint), (box.left + 20, box.bottom - 36 - HINT_H + 4), ACCENT, window.font_small)

    def draw_row(self, row, selected, box, rect, y):
        """One row: its label, and for a setting its value. Returns where the value went (for clicks), or None."""
        window, screen = self.window, self.window.screen
        value_rect = None
        if row.kind == "help":
            what, kb, pad = row.label
            window.text(t(what), (box.left + 20, y + 5), font=window.font_small)
            if ANDROID:  # no keyboard column
                window.text(pad, (box.left + 330, y + 5), YELLOW, window.font_small)
            else:
                window.text(kb, (box.left + 330, y + 5), YELLOW, window.font_small)
                window.text(pad, (box.left + 560, y + 5), YELLOW, window.font_small)
        elif row.kind == "info":
            window.text(t(row.label), (box.left + 20, y + 5), DIM, window.font_small)
        elif row.kind == "text":
            window.text(t(row.label), (box.left + 20, y + 3), font=window.font)
        else:
            if selected:
                pygame.draw.rect(screen, (45, 65, 105), rect, border_radius=5)
            color = ACCENT if row.kind == "button" else TEXT
            window.text(t(row.label), (box.left + 20, y + 5), color, window.font_small)
            value, vcolor = self.value_text(row)
            if self.menu.capture and selected:
                blink = int(time.monotonic() * 3) % 2 == 0
                value = (t("menu.press_a_key") if self.menu.capture[0] == "key" else t("menu.press_a_pad_button")) if blink else ""
                vcolor = (255, 255, 255)
            if value:
                value_rect = window.text(value, (box.right - 24, y + 5), vcolor, window.font_small, "topright")
        return value_rect

    def value_text(self, row):
        s = self.settings
        if row.kind == "key":
            sc = s["keys"][row.key]
            dup = sc is not None and list(s["keys"].values()).count(sc) > 1
            return key_label(sc), RED if dup else YELLOW
        if row.kind == "pad":
            b = s["pad"][row.key]
            singles = [v for a, v in s["pad"].items() if not a.startswith("emergency")]
            dup = b is not None and not row.key.startswith("emergency") and singles.count(b) > 1
            return pad_label(b), RED if dup else YELLOW
        if row.kind == "toggle":
            on = s[row.section][row.key]
            return (t("menu.toggle_on") if on else t("menu.toggle_off")), GREEN if on else DIM
        if row.kind == "choice":
            cur = s[row.section][row.key]
            label = t(next((name for v, name in row.options if v == cur), str(cur)))
            if row.key in STREAM_KEYS and self.tello.stream_settings_ok is False:
                return f"<  {label}  >  {t('menu.not_supported')}", DIM
            return f"<  {label}  >", YELLOW
        if row.kind == "number":
            v = s[row.section][row.key]
            text = t("menu.pause_off") if row.key == "takeoff_pause" and v == 0 else row.fmt.format(v)
            return f"<  {text}  >", YELLOW
        return "", YELLOW

    def footer(self):
        if self.menu.graph:
            if self.menu.pending_delete == self.menu.graph.path:
                key = pad_label("square") if self.menu.device == "gamepad" else "Del"
                return t("menu.press_key_again_to_delete_this_flight", key=key)
            pages = f"{pad_label('l1')} / {pad_label('r1')}"
            return {"gamepad": t("menu.back_back_to_the_list_delete_delete", back=pad_label("circle"),
                                 delete=pad_label("square"), pages=pages),
                    "mouse": t("menu.click_back_to_the_list")}.get(self.menu.device,
                                                               t("menu.esc_back_to_the_list_del_delete_tab_page"))
        if self.menu.capture:
            return t("menu.esc_cancel") if self.menu.capture[0] == "pad" else t("menu.press_the_new_key_esc_cancel")
        if self.menu.device == "gamepad":
            return t("menu.d_pad_move_change_edit_edit_clear_clear",
                     edit=pad_label("cross"), clear=pad_label("square"), close=pad_label("circle"),
                     pages=f"{pad_label('l1')} / {pad_label('r1')}")
        if self.menu.device == "mouse":
            if ANDROID:
                return t("menu.tap_change_left_half_goes_back_tap")
            return t("menu.click_change_left_half_right_click_goes")
        return t("menu.up_down_move_left_right_change_enter")
