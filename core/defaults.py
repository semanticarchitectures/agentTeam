"""Default environment values for backward compatibility.

When a scenario file does not contain an `environment` section, these defaults
are used to populate the EnvironmentStateStore. Values fall within the random
generation ranges already defined by tool implementations:

- Wind speed: 5–20 knots
- Wind direction: 250–310 degrees
- Temperature: 10–20 °C
- Visibility: 5–10 statute miles
- Altimeter: 29.77–30.07 inHg

Requirements: 7.1, 7.2
"""

from __future__ import annotations


def generate_default_weather() -> dict:
    """Generate weather defaults matching current random ranges.

    Returns a dict with weather conditions for all three locations (dz, enroute,
    home_base). Each location uses midpoint values from the existing random
    generation ranges to provide a sensible, safe starting state.

    All values satisfy GO criteria for airdrop operations:
    - Surface wind <= 13 kt
    - Visibility >= 3.0 SM
    - Ceiling >= 1500 ft AGL
    """
    return {
        "dz": {
            "wind_direction_deg": 270,
            "wind_speed_kt": 10,
            "gust_speed_kt": None,
            "visibility_sm": 7.0,
            "ceiling_ft": 5000,
            "temperature_celsius": 15.0,
            "altimeter_inhg": 29.92,
        },
        "enroute": {
            "wind_direction_deg": 280,
            "wind_speed_kt": 12,
            "gust_speed_kt": None,
            "visibility_sm": 8.0,
            "ceiling_ft": 10000,
            "temperature_celsius": 12.0,
            "altimeter_inhg": 29.92,
        },
        "home_base": {
            "wind_direction_deg": 260,
            "wind_speed_kt": 8,
            "gust_speed_kt": None,
            "visibility_sm": 9.0,
            "ceiling_ft": 6000,
            "temperature_celsius": 18.0,
            "altimeter_inhg": 29.95,
        },
    }


def generate_default_aircraft() -> dict:
    """Generate aircraft state defaults.

    Returns a sensible starting state representing an aircraft parked on the
    ramp before mission start: engines off, zero airspeed/altitude, full fuel
    load for a C-130J mission.
    """
    return {
        "altitude_ft": 0,
        "airspeed_kias": 0,
        "heading_deg": 0,
        "fuel_lbs": 35000,
        "engines_status": "off",
        "configuration": "parked",
        "flap_deg": 0,
        "gear": "down",
        "vertical_speed_fpm": 0,
    }


def generate_default_winds_aloft() -> list[dict]:
    """Generate winds aloft defaults with standard atmosphere bands.

    Returns a list of wind bands at common reporting altitudes with
    progressively increasing wind speeds and westerly directions, matching
    the pattern used by the existing `get_winds_aloft` tool:
    - Base speed formula: ~10 + (altitude_ft / 1000) * 2.5
    - Direction trends from southwest at low levels to strong westerlies aloft

    Bands are provided at 5000, 10000, 18000, 24000, and 30000 ft.
    """
    return [
        {
            "altitude_ft": 5000,
            "wind_direction_deg": 250,
            "wind_speed_kt": 22,
            "temperature_celsius": 5.0,
            "turbulence": "none",
        },
        {
            "altitude_ft": 10000,
            "wind_direction_deg": 260,
            "wind_speed_kt": 35,
            "temperature_celsius": -5.0,
            "turbulence": "none",
        },
        {
            "altitude_ft": 18000,
            "wind_direction_deg": 270,
            "wind_speed_kt": 55,
            "temperature_celsius": -21.0,
            "turbulence": "light",
        },
        {
            "altitude_ft": 24000,
            "wind_direction_deg": 275,
            "wind_speed_kt": 70,
            "temperature_celsius": -33.0,
            "turbulence": "light",
        },
        {
            "altitude_ft": 30000,
            "wind_direction_deg": 280,
            "wind_speed_kt": 85,
            "temperature_celsius": -45.0,
            "turbulence": "none",
        },
    ]
