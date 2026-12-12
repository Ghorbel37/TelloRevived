"""The graph of one past flight, on the menu's Flights page."""

import pygame

from tello_revived.i18n import t
from tello_revived.ui.theme import ACCENT, DIM, GREEN, YELLOW
from tello_revived.ui.units import distance_units, speed_units


class FlightGraph:
    def __init__(self, window, settings):
        self.window = window
        self.settings = settings

    def draw(self, flight, area):
        """Height, battery and speed over one flight, as three stacked line charts."""
        window, f = self.window, flight
        window.screen.fill((16, 18, 24), area.inflate(12, 8))  # solid: nothing behind shows through the charts
        minutes, seconds = divmod(int(f.duration), 60)
        window.text(t("menu.flight_of_date_time_battery_start_end", date=f"{f.started:%Y-%m-%d %H:%M}",
                      time=f"{minutes}:{seconds:02d}", start=f.battery_start, end=f.battery_end),
                    (area.left, area.top), font=window.font)
        dist, dist_unit = distance_units(self.settings)
        speed, speed_unit = speed_units(self.settings)
        charts = [(t("menu.chart_height", unit=dist_unit), [h / 100 * dist for h in f.heights], ACCENT),
                  (t("menu.chart_battery"), f.batteries, GREEN),
                  (t("menu.chart_speed", unit=speed_unit), [v / 10 * speed for v in f.speeds], YELLOW)]
        top, gap = area.top + 34, 14
        height = (area.bottom - top - gap * (len(charts) - 1)) // len(charts)
        for i, (title, values, colour) in enumerate(charts):
            chart = pygame.Rect(area.left + 60, top + i * (height + gap), area.width - 60, height)
            self.draw_chart(chart, title, f.times, values, colour, last=i == len(charts) - 1)

    def draw_chart(self, rect, title, times, values, colour, last):
        window, screen = self.window, self.window.screen
        pygame.draw.rect(screen, (40, 46, 60), rect, 1)
        window.text(title, (rect.left + 6, rect.top + 4), DIM, window.font_small)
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
        window.text(f"{high:.1f}", (rect.left - 6, inner.top), DIM, window.font_small, "topright")
        window.text(f"{low:.1f}", (rect.left - 6, inner.bottom), DIM, window.font_small, "bottomright")
        if last:  # time axis under the bottom chart
            window.text("0:00", (rect.left, rect.bottom + 2), DIM, window.font_small, "topleft")
            m, s = divmod(int(span), 60)
            window.text(f"{m}:{s:02d}", (rect.right, rect.bottom + 2), DIM, window.font_small, "topright")
