"""The units heights and speeds are shown in (Settings > HUD > Units)."""

# (factor from metres, name) for distances, then speeds and climb rate (from m/s)
UNITS = {
    "metric": (1, "m", 1, "m/s", 1, "m/s"),
    "metric_kmh": (1, "m", 3.6, "km/h", 1, "m/s"),
    "imperial": (3.28084, "ft", 2.23694, "mph", 3.28084, "ft/s"),
}


def distance_units(settings):
    """(factor from metres, name) for heights."""
    return UNITS[settings["hud"]["units"]][0:2]


def speed_units(settings):
    """(factor from m/s, name) for speeds."""
    return UNITS[settings["hud"]["units"]][2:4]


def climb_units(settings):
    """(factor from m/s, name) for the climb rate."""
    return UNITS[settings["hud"]["units"]][4:6]
