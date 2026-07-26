"""Weather tools for the C-130J airdrop simulation.

Provides simulated meteorological data including surface weather at arbitrary
positions, Drop Zone conditions, and winds aloft at specified altitudes.
Data is representative of conditions suitable for a humanitarian airdrop mission.
"""

from __future__ import annotations

import asyncio
import random

from langchain_core.tools import tool

from core.models import ToolResult


@tool
async def get_weather_at_position(latitude: float, longitude: float) -> ToolResult:
    """Get weather conditions at a specific geographic position.

    Returns temperature, visibility, wind speed/direction, cloud cover, and
    precipitation data for the given coordinates.

    Args:
        latitude: Latitude in decimal degrees (-90 to 90).
        longitude: Longitude in decimal degrees (-180 to 180).
    """
    try:
        async with asyncio.timeout(30):
            if not -90 <= latitude <= 90:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid latitude {latitude}. Must be between -90 and 90.",
                )
            if not -180 <= longitude <= 180:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid longitude {longitude}. Must be between -180 and 180.",
                )

            # Simulate temperature (surface-level approximation)
            temperature_celsius = round(15.0 + random.uniform(-5.0, 5.0), 1)

            # Simulate wind
            wind_speed_kts = random.randint(5, 20)
            wind_direction_deg = random.randint(250, 310)  # Prevailing westerlies

            # Visibility
            visibility_sm = round(random.uniform(5.0, 10.0), 1)

            # Cloud cover
            cloud_layers = []
            if random.random() > 0.3:
                cloud_layers.append({
                    "type": random.choice(["SCT", "BKN", "FEW"]),
                    "base_ft": random.randint(3000, 8000),
                    "coverage_percent": random.randint(25, 75),
                })
            if random.random() > 0.6:
                cloud_layers.append({
                    "type": random.choice(["SCT", "OVC", "BKN"]),
                    "base_ft": random.randint(12000, 25000),
                    "coverage_percent": random.randint(40, 90),
                })

            # Precipitation
            precip_types = ["none", "none", "none", "light rain", "mist"]
            precipitation = random.choice(precip_types)

            data = {
                "position": {
                    "latitude": latitude,
                    "longitude": longitude,
                },
                "temperature_celsius": temperature_celsius,
                "dewpoint_celsius": round(temperature_celsius - random.uniform(3.0, 8.0), 1),
                "wind": {
                    "direction_deg": wind_direction_deg,
                    "speed_kts": wind_speed_kts,
                    "gust_kts": wind_speed_kts + random.randint(0, 8) if random.random() > 0.5 else None,
                },
                "visibility_statute_miles": visibility_sm,
                "clouds": cloud_layers,
                "precipitation": precipitation,
                "altimeter_inhg": round(29.92 + random.uniform(-0.15, 0.15), 2),
                "flight_conditions": "VFR" if visibility_sm >= 3.0 else "IFR",
            }

            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Weather retrieval timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve weather at position: {e}",
        )


@tool
async def get_dz_weather() -> ToolResult:
    """Get current weather conditions at the designated Drop Zone (DZ BRAVO).

    Returns surface weather critical for airdrop go/no-go decisions including
    surface winds, visibility, cloud ceiling, and any hazardous conditions.
    DZ BRAVO is located at coordinates 34.5N, 69.1E, elevation 5900 ft MSL.
    """
    try:
        async with asyncio.timeout(30):
            dz_elevation_ft = 5900
            dz_latitude = 34.5
            dz_longitude = 69.1

            # Surface winds at the DZ (critical for airdrop)
            surface_wind_dir = random.randint(260, 300)
            surface_wind_speed = random.randint(5, 15)
            gust_speed = surface_wind_speed + random.randint(3, 8) if random.random() > 0.4 else None

            # Visibility
            visibility_sm = round(random.uniform(4.0, 10.0), 1)

            # Cloud ceiling
            ceiling_ft_agl = random.randint(2500, 8000)

            # Temperature at DZ elevation
            temperature_celsius = round(
                15.0 - (dz_elevation_ft / 1000.0) * 2.0 + random.uniform(-3.0, 3.0), 1
            )

            # Airdrop-specific weather assessment
            winds_acceptable = surface_wind_speed <= 13
            visibility_acceptable = visibility_sm >= 3.0
            ceiling_acceptable = ceiling_ft_agl >= 1500

            if winds_acceptable and visibility_acceptable and ceiling_acceptable:
                airdrop_recommendation = "GO"
            else:
                limiting_factors = []
                if not winds_acceptable:
                    limiting_factors.append(
                        f"surface winds {surface_wind_speed} kts exceed 13 kt limit"
                    )
                if not visibility_acceptable:
                    limiting_factors.append(
                        f"visibility {visibility_sm} SM below 3 SM minimum"
                    )
                if not ceiling_acceptable:
                    limiting_factors.append(
                        f"ceiling {ceiling_ft_agl} ft AGL below 1500 ft minimum"
                    )
                airdrop_recommendation = f"NO-GO: {'; '.join(limiting_factors)}"

            data = {
                "drop_zone": "DZ BRAVO",
                "location": {
                    "latitude": dz_latitude,
                    "longitude": dz_longitude,
                    "elevation_ft_msl": dz_elevation_ft,
                },
                "surface_wind": {
                    "direction_deg": surface_wind_dir,
                    "speed_kts": surface_wind_speed,
                    "gust_kts": gust_speed,
                },
                "visibility_statute_miles": visibility_sm,
                "ceiling_ft_agl": ceiling_ft_agl,
                "temperature_celsius": temperature_celsius,
                "dewpoint_celsius": round(temperature_celsius - random.uniform(4.0, 10.0), 1),
                "altimeter_inhg": round(29.92 + random.uniform(-0.10, 0.10), 2),
                "precipitation": random.choice(["none", "none", "none", "light dust", "haze"]),
                "hazards": _generate_dz_hazards(),
                "airdrop_weather_assessment": {
                    "recommendation": airdrop_recommendation,
                    "surface_winds_acceptable": winds_acceptable,
                    "visibility_acceptable": visibility_acceptable,
                    "ceiling_acceptable": ceiling_acceptable,
                },
            }

            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="DZ weather retrieval timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve DZ weather: {e}",
        )


@tool
async def get_winds_aloft(altitude_ft: int) -> ToolResult:
    """Get wind data at a specified altitude for flight planning and CARP computation.

    Returns wind direction, speed, temperature, and turbulence information at the
    requested altitude. Used for computing drift during airdrop and route planning.

    Args:
        altitude_ft: Altitude in feet above mean sea level (1000-45000 ft).
    """
    try:
        async with asyncio.timeout(30):
            if altitude_ft < 1000 or altitude_ft > 45000:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Invalid altitude {altitude_ft} ft. "
                        "Winds aloft data available between 1000 and 45000 ft."
                    ),
                )

            # Wind speed generally increases with altitude (jet stream effect)
            base_speed = 10 + (altitude_ft / 1000) * 2.5
            wind_speed_kts = int(base_speed + random.randint(-5, 5))

            # Direction tends toward westerlies at higher altitudes
            if altitude_ft < 10000:
                wind_direction = random.randint(240, 320)
            elif altitude_ft < 25000:
                wind_direction = random.randint(250, 290)
            else:
                wind_direction = random.randint(260, 280)  # Strong westerlies aloft

            # Temperature lapse rate with altitude
            temperature_celsius = round(
                15.0 - (altitude_ft / 1000.0) * 2.0 + random.uniform(-1.5, 1.5), 1
            )

            # Turbulence assessment
            turbulence_probability = min(
                0.4, (altitude_ft / 45000) * 0.3 + random.uniform(0, 0.15)
            )
            if turbulence_probability > 0.3:
                turbulence = "moderate"
            elif turbulence_probability > 0.15:
                turbulence = "light"
            else:
                turbulence = "none"

            # Icing potential (between freezing level and FL250)
            freezing_level_ft = 8000 + random.randint(-500, 500)
            icing = "none"
            if freezing_level_ft <= altitude_ft <= 25000:
                if random.random() > 0.5:
                    icing = random.choice(["light rime", "light mixed", "moderate rime"])

            data = {
                "altitude_ft": altitude_ft,
                "wind": {
                    "direction_deg": wind_direction,
                    "speed_kts": max(0, wind_speed_kts),
                },
                "temperature_celsius": temperature_celsius,
                "turbulence": turbulence,
                "icing": icing,
                "freezing_level_ft": freezing_level_ft,
                "density_altitude_ft": altitude_ft + random.randint(-200, 600),
                "pressure_altitude_ft": altitude_ft + random.randint(-100, 100),
            }

            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description=f"Winds aloft retrieval at {altitude_ft} ft timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve winds aloft at {altitude_ft} ft: {e}",
        )


def _generate_dz_hazards() -> list[str]:
    """Generate a list of potential DZ weather hazards."""
    possible_hazards = [
        "dust devils reported vicinity DZ",
        "wind shear below 500 ft AGL",
        "mountain wave turbulence",
        "blowing dust reducing visibility",
        "thermal activity near DZ",
    ]
    # Usually no hazards, occasionally one
    if random.random() > 0.7:
        return [random.choice(possible_hazards)]
    return []
