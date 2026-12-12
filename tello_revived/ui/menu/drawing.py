"""Drawing the menu: tabs, rows and their values, the button guide, and flight graphs."""

import time

import pygame

from tello_revived import VERSION
from tello_revived.i18n import N_, t
from tello_revived.input.labels import key_label, pad_label
from tello_revived.ui.menu.pages import STREAM_KEYS, TAB_LABELS, TABS
from tello_revived.config.paths import ANDROID

ACCENT = (120, 190, 255)
YELLOW = (240, 200, 60)
RED = (240, 70, 60)
GREEN = (90, 220, 120)
DIM = (150, 150, 150)
ROW_H = 28
HINT_H = 26  # line above the button bar for the highlighted setting's hint


class MenuDrawing:
    """Part of Menu: everything it draws. Remembers where tabs and rows are, for mouse clicks."""

    def draw(self):
        app, screen = self.app, self.app.screen
        sw, sh = screen.get_size()
        box = pygame.Rect(0, 0, min(880, sw - 24), sh - 24)
        box.center = (sw // 2, sh // 2)
        self.box = box
        app.panel(box, 228)
        pygame.draw.rect(screen, (70, 80, 100), box, 1)
        self.draw_tabs(box)
        if self.graph:
            self.draw_graph(pygame.Rect(box.left + 20, box.top + 62, box.width - 40, box.height - 62 - 48))
        else:
            self.draw_rows(box)
        pygame.draw.line(screen, (70, 80, 100), (box.left, box.bottom - 36), (box.right, box.bottom - 36))
        app.text(self.footer(), (box.centerx, box.bottom - 27), DIM, app.font_small, "midtop")

    def draw_tabs(self, box):
        """The tabs along the top, the close button and the version."""
        app, screen = self.app, self.app.screen
        self.tab_rects = []
        x = box.left + 16
        for i, name in enumerate(TABS):
            name = t(TAB_LABELS[name])
            img = app.font_small.render(name, True, (255, 255, 255))
            rect = pygame.Rect(x, box.top + 12, img.get_width() + 20, 28)
            if i == self.tab:
                pygame.draw.rect(screen, (50, 75, 120), rect, border_radius=6)
            app.text(name, rect.center, (255, 255, 255) if i == self.tab else DIM, app.font_small, "center")
            self.tab_rects.append(rect)
            x = rect.right + 6
        # close button, drawn as an X (phone fonts may not have the character)
        self.close_rect = pygame.Rect(box.right - 44, box.top + 12, 30, 28)
        inner = self.close_rect.inflate(-14, -12)
        for a, b in ((inner.topleft, inner.bottomright), (inner.bottomleft, inner.topright)):
            pygame.draw.line(screen, (200, 205, 215), a, b, 3)
        version = app.font_small.render(f"Tello Revived v{VERSION}", True, DIM)
        if x + version.get_width() + 16 < self.close_rect.left:  # skip on narrow windows
            app.text(f"Tello Revived v{VERSION}", (self.close_rect.left - 12, box.top + 26), DIM, app.font_small,
                     "midright")
        pygame.draw.line(screen, (70, 80, 100), (box.left, box.top + 50), (box.right, box.top + 50))

    def draw_rows(self, box):
        """The page's rows that fit, scrolled to keep the highlighted one in view, and its hint."""
        app = self.app
        top, bottom = box.top + 62, box.bottom - 44 - HINT_H
        rows = self.rows()
        visible = max(1, (bottom - top) // ROW_H)
        if len(rows) + (TABS[self.tab] == "Help") > visible:
            visible -= 1  # leave room for the "more" line
        if any(r.selectable for r in rows):
            self.scroll = min(max(self.scroll, self.sel - visible + 1), self.sel)
        self.scroll = max(0, min(self.scroll, max(0, len(rows) - visible + (1 if TABS[self.tab] == "Help" else 0))))
        self.row_rects = []
        y = top
        if TABS[self.tab] == "Help":
            if ANDROID:  # no keyboard column
                heads = [(20, N_("menu.column_control")), (330, N_("menu.column_gamepad"))]
            else:
                heads = [(20, N_("menu.column_control")), (330, N_("menu.column_keyboard")), (560, N_("menu.column_gamepad"))]
            for x_off, head in heads:
                app.text(t(head), (box.left + x_off, y), ACCENT, app.font_small)
            y += ROW_H
            visible -= 1
        for i in range(self.scroll, min(len(rows), self.scroll + visible)):
            rect = pygame.Rect(box.left + 8, y, box.width - 16, ROW_H - 2)
            value_rect = self.draw_row(rows[i], i == self.sel, box, rect, y)
            self.row_rects.append((rect, i, value_rect))
            y += ROW_H
        if self.scroll + visible < len(rows):
            app.text(f"v  {t('menu.more_below')}  v", (box.centerx, y + 5), DIM, app.font_small, "midtop")
        elif self.scroll > 0:
            app.text(f"^  {t('menu.more_above')}  ^", (box.centerx, y + 5), DIM, app.font_small, "midtop")

        row = rows[self.sel] if self.sel < len(rows) and rows[self.sel].selectable else None
        if row and row.hint and not self.capture:
            app.text(t(row.hint), (box.left + 20, box.bottom - 36 - HINT_H + 4), ACCENT, app.font_small)

    def draw_row(self, row, selected, box, rect, y):
        """One row: its label, and for a setting its value. Returns where the value went (for clicks), or None."""
        app, screen = self.app, self.app.screen
        value_rect = None
        if row.kind == "help":
            what, kb, pad = row.label
            app.text(t(what), (box.left + 20, y + 5), font=app.font_small)
            if ANDROID:  # no keyboard column
                app.text(pad, (box.left + 330, y + 5), YELLOW, app.font_small)
            else:
                app.text(kb, (box.left + 330, y + 5), YELLOW, app.font_small)
                app.text(pad, (box.left + 560, y + 5), YELLOW, app.font_small)
        elif row.kind == "info":
            app.text(t(row.label), (box.left + 20, y + 5), DIM, app.font_small)
        elif row.kind == "text":
            app.text(t(row.label), (box.left + 20, y + 3), font=app.font)
        else:
            if selected:
                pygame.draw.rect(screen, (45, 65, 105), rect, border_radius=5)
            color = ACCENT if row.kind == "button" else (235, 235, 235)
            app.text(t(row.label), (box.left + 20, y + 5), color, app.font_small)
            value, vcolor = self.value_text(row)
            if self.capture and selected:
                blink = int(time.monotonic() * 3) % 2 == 0
                value = (t("menu.press_a_key") if self.capture[0] == "key" else t("menu.press_a_pad_button")) if blink else ""
                vcolor = (255, 255, 255)
            if value:
                value_rect = app.text(value, (box.right - 24, y + 5), vcolor, app.font_small, "topright")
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
            if row.key in STREAM_KEYS and self.app.tello.stream_settings_ok is False:
                return f"<  {label}  >  {t('menu.not_supported')}", DIM
            return f"<  {label}  >", YELLOW
        if row.kind == "number":
            v = s[row.section][row.key]
            text = t("menu.pause_off") if row.key == "takeoff_pause" and v == 0 else row.fmt.format(v)
            return f"<  {text}  >", YELLOW
        return "", YELLOW

    def footer(self):
        if self.graph:
            if self.pending_delete == self.graph.path:
                key = pad_label("square") if self.device == "gamepad" else "Del"
                return t("menu.press_key_again_to_delete_this_flight", key=key)
            pages = f"{pad_label('l1')} / {pad_label('r1')}"
            return {"gamepad": t("menu.back_back_to_the_list_delete_delete", back=pad_label("circle"),
                                 delete=pad_label("square"), pages=pages),
                    "mouse": t("menu.click_back_to_the_list")}.get(self.device,
                                                               t("menu.esc_back_to_the_list_del_delete_tab_page"))
        if self.capture:
            return t("menu.esc_cancel") if self.capture[0] == "pad" else t("menu.press_the_new_key_esc_cancel")
        if self.device == "gamepad":
            return t("menu.d_pad_move_change_edit_edit_clear_clear",
                     edit=pad_label("cross"), clear=pad_label("square"), close=pad_label("circle"),
                     pages=f"{pad_label('l1')} / {pad_label('r1')}")
        if self.device == "mouse":
            if ANDROID:
                return t("menu.tap_change_left_half_goes_back_tap")
            return t("menu.click_change_left_half_right_click_goes")
        return t("menu.up_down_move_left_right_change_enter")
    def draw_graph(self, area):
        """Height, battery and speed over one flight, as three stacked line charts."""
        app, f = self.app, self.graph
        app.screen.fill((16, 18, 24), area.inflate(12, 8))  # solid: nothing behind shows through the charts
        minutes, seconds = divmod(int(f.duration), 60)
        app.text(t("menu.flight_of_date_time_battery_start_end", date=f"{f.started:%Y-%m-%d %H:%M}",
                   time=f"{minutes}:{seconds:02d}", start=f.battery_start, end=f.battery_end),
                 (area.left, area.top), font=app.font)
        dist, dist_unit = app.distance_units()
        speed, speed_unit = app.speed_units()
        charts = [(t("menu.chart_height", unit=dist_unit), [h / 100 * dist for h in f.heights], ACCENT),
                  (t("menu.chart_battery"), f.batteries, GREEN),
                  (t("menu.chart_speed", unit=speed_unit), [v / 10 * speed for v in f.speeds], YELLOW)]
        top, gap = area.top + 34, 14
        height = (area.bottom - top - gap * (len(charts) - 1)) // len(charts)
        for i, (title, values, colour) in enumerate(charts):
            chart = pygame.Rect(area.left + 60, top + i * (height + gap), area.width - 60, height)
            self.draw_chart(chart, title, f.times, values, colour, last=i == len(charts) - 1)

    def draw_chart(self, rect, title, times, values, colour, last):
        app, screen = self.app, self.app.screen
        pygame.draw.rect(screen, (40, 46, 60), rect, 1)
        app.text(title, (rect.left + 6, rect.top + 4), DIM, app.font_small)
        if len(values) < 2 or times[-1] <= times[0]:
            return
        low, high = min(values), max(values)
        if high - low < 1e-6:
            low, high = low - 1, high + 1
        span = times[-1] - times[0]
        inner = rect.inflate(-8, -24).move(0, 8)
        points = [(inner.left + (t - times[0]) / span * inner.width,
                   inner.bottom - (v - low) / (high - low) * inner.height) for t, v in zip(times, values)]
        pygame.draw.lines(screen, colour, False, points, 2)
        app.text(f"{high:.1f}", (rect.left - 6, inner.top), DIM, app.font_small, "topright")
        app.text(f"{low:.1f}", (rect.left - 6, inner.bottom), DIM, app.font_small, "bottomright")
        if last:  # time axis under the bottom chart
            app.text("0:00", (rect.left, rect.bottom + 2), DIM, app.font_small, "topleft")
            m, s = divmod(int(span), 60)
            app.text(f"{m}:{s:02d}", (rect.right, rect.bottom + 2), DIM, app.font_small, "topright")
