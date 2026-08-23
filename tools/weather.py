"""Weather tools for the C-130J airdrop simulation.

Provides simulated meteorological data including surface weather at arbitrary
positions, Drop Zone conditions, and winds aloft at specified altitudes.
Data is representative of conditions suitable for a humanitarian airdrop mission.
"""

from __future__ import annotations

import asyncio
import random

from langchain_core.tools import tool

from core.environment import get_active_store
from core.models import ToolResult
from core.sensor_noise import apply_noise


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

            # Try to read from the environment state store
            weather_state = None
            try:
                store = get_active_store()
                result = store.get_weather("enroute")
                # If result is a dict, it's a failure response
                if not isinstance(result, dict):
                    weather_state = result
            except RuntimeError:
                # Store not initialized — fall back to random generation
                pass

            if weather_state is not None:
                # Read authoritative values from store and apply sensor noise

                temperature_celsius = round(apply_noise(weather_state.temperature_celsius), 1)
                dewpoint_celsius = round(temperature_celsius - random.uniform(3.0, 8.0), 1)

                wind_direction_deg = int(round(apply_noise(weather_state.wind_direction_deg)))
                wind_speed_kts = int(round(apply_noise(weather_state.wind_speed_kt)))
                gust_kts = (
                    int(round(apply_noise(weather_state.gust_speed_kt)))
                    if weather_state.gust_speed_kt is not None
                    else None
                )

                visibility_sm = round(apply_noise(weather_state.visibility_sm), 1)
                altimeter_inhg = round(apply_noise(weather_state.altimeter_inhg), 2)

                # Derive cloud layers from ceiling_ft
                cloud_layers = []
                ceiling_ft = weather_state.ceiling_ft
                if ceiling_ft < 99999:
                    # Primary cloud layer at the ceiling
                    if ceiling_ft < 3000:
                        layer_type = "OVC"
                        coverage = random.randint(75, 100)
                    elif ceiling_ft < 8000:
                        layer_type = "BKN"
                        coverage = random.randint(50, 87)
                    else:
                        layer_type = "SCT"
                        coverage = random.randint(25, 50)
                    cloud_layers.append({
                        "type": layer_type,
                        "base_ft": ceiling_ft,
                        "coverage_percent": coverage,
                    })

                # Derive precipitation from store
                precipitation = weather_state.precipitation

                flight_conditions = "VFR" if weather_state.visibility_sm >= 3.0 and ceiling_ft >= 1000 else "IFR"
            else:
                # Fallback to random generation (backward compatibility)
                temperature_celsius = round(15.0 + random.uniform(-5.0, 5.0), 1)
                dewpoint_celsius = round(temperature_celsius - random.uniform(3.0, 8.0), 1)

                wind_speed_kts = random.randint(5, 20)
                wind_direction_deg = random.randint(250, 310)
                gust_kts = wind_speed_kts + random.randint(0, 8) if random.random() > 0.5 else None

                visibility_sm = round(random.uniform(5.0, 10.0), 1)
                altimeter_inhg = round(29.92 + random.uniform(-0.15, 0.15), 2)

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

                precip_types = ["none", "none", "none", "light rain", "mist"]
                precipitation = random.choice(precip_types)

                flight_conditions = "VFR" if visibility_sm >= 3.0 else "IFR"

            data = {
                "position": {
                    "latitude": latitude,
                    "longitude": longitude,
                },
                "temperature_celsius": temperature_celsius,
                "dewpoint_celsius": dewpoint_celsius,
                "wind": {
                    "direction_deg": wind_direction_deg,
                    "speed_kts": wind_speed_kts,
                    "gust_kts": gust_kts,
                },
                "visibility_statute_miles": visibility_sm,
                "clouds": cloud_layers,
                "precipitation": precipitation,
                "altimeter_inhg": altimeter_inhg,
                "flight_conditions": flight_conditions,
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

            # GO/NO-GO thresholds
            wind_threshold_kt = 13.0
            visibility_threshold_sm = 3.0
            ceiling_threshold_ft = 1500

            try:
                store = get_active_store()
                weather = store.get_weather("dz")

                # If store returns a failure dict, propagate it
                if isinstance(weather, dict) and weather.get("status") == "failure":
                    return ToolResult(
                        status="failure",
                        data=None,
                        error_description=weather.get("error_description", "DZ weather unavailable"),
                    )

                # Extract authoritative values from the store
                auth_wind_speed = weather.wind_speed_kt
                auth_wind_dir = weather.wind_direction_deg
                auth_gust_speed = weather.gust_speed_kt
                auth_visibility = weather.visibility_sm
                auth_ceiling = weather.ceiling_ft
                auth_temperature = weather.temperature_celsius
                auth_altimeter = weather.altimeter_inhg
                auth_precipitation = weather.precipitation
                auth_hazards = weather.hazards

                # Apply sensor noise to displayed values
                # Wind speed: cap noise at ±0.9 kt (Req 8.3)
                # Calculate noise_percent that limits max offset to 0.9 kt
                if auth_wind_speed > 0:
                    wind_noise_percent = min(
                        store.noise_percent,
                        (0.9 / auth_wind_speed) * 100.0,
                    )
                else:
                    wind_noise_percent = store.noise_percent

                displayed_wind_speed = round(
                    apply_noise(
                        auth_wind_speed,
                        noise_percent=wind_noise_percent,
                        threshold=wind_threshold_kt,
                        threshold_direction="below",
                    ),
                    1,
                )

                displayed_wind_dir = round(
                    apply_noise(auth_wind_dir, noise_percent=store.noise_percent)
                )

                displayed_visibility = round(
                    apply_noise(
                        auth_visibility,
                        noise_percent=store.noise_percent,
                        threshold=visibility_threshold_sm,
                        threshold_direction="above",
                    ),
                    1,
                )

                displayed_ceiling = round(
                    apply_noise(
                        auth_ceiling,
                        noise_percent=store.noise_percent,
                        threshold=ceiling_threshold_ft,
                        threshold_direction="above",
                    )
                )

                displayed_temperature = round(
                    apply_noise(auth_temperature, noise_percent=store.noise_percent), 1
                )

                displayed_altimeter = round(
                    apply_noise(auth_altimeter, noise_percent=store.noise_percent), 2
                )

                # Apply noise to gust speed if present
                displayed_gust = None
                if auth_gust_speed is not None:
                    displayed_gust = round(
                        apply_noise(auth_gust_speed, noise_percent=store.noise_percent)
                    )

                # Compute GO/NO-GO from authoritative values only (Req 8.1, 8.4)
                winds_acceptable = auth_wind_speed <= wind_threshold_kt
                visibility_acceptable = auth_visibility >= visibility_threshold_sm
                ceiling_acceptable = auth_ceiling >= ceiling_threshold_ft

                if winds_acceptable and visibility_acceptable and ceiling_acceptable:
                    airdrop_recommendation = "GO"
                else:
                    limiting_factors = []
                    if not winds_acceptable:
                        limiting_factors.append(
                            f"surface winds {auth_wind_speed} kts exceed {int(wind_threshold_kt)} kt limit"
                        )
                    if not visibility_acceptable:
                        limiting_factors.append(
                            f"visibility {auth_visibility} SM below {visibility_threshold_sm} SM minimum"
                        )
                    if not ceiling_acceptable:
                        limiting_factors.append(
                            f"ceiling {auth_ceiling} ft AGL below {int(ceiling_threshold_ft)} ft minimum"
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
                        "direction_deg": displayed_wind_dir,
                        "speed_kts": displayed_wind_speed,
                        "gust_kts": displayed_gust,
                    },
                    "visibility_statute_miles": displayed_visibility,
                    "ceiling_ft_agl": displayed_ceiling,
                    "temperature_celsius": displayed_temperature,
                    "dewpoint_celsius": round(displayed_temperature - random.uniform(4.0, 10.0), 1),
                    "altimeter_inhg": displayed_altimeter,
                    "precipitation": auth_precipitation,
                    "hazards": auth_hazards,
                    "airdrop_weather_assessment": {
                        "recommendation": airdrop_recommendation,
                        "surface_winds_acceptable": winds_acceptable,
                        "visibility_acceptable": visibility_acceptable,
                        "ceiling_acceptable": ceiling_acceptable,
                    },
                    "authoritative_values": {
                        "wind_speed_kt": auth_wind_speed,
                        "visibility_sm": auth_visibility,
                        "ceiling_ft_agl": auth_ceiling,
                    },
                    "thresholds": {
                        "wind_speed_kt": wind_threshold_kt,
                        "visibility_sm": visibility_threshold_sm,
                        "ceiling_ft_agl": ceiling_threshold_ft,
                    },
                }

                return ToolResult(status="success", data=data, error_description=None)

            except RuntimeError:
                # Store not initialized — fall back to random generation for backward compat
                pass

            # Fallback: original random generation behavior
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

            # Try reading from the environment state store
            use_store = False
            try:
                store = get_active_store()
                winds_band = store.get_winds_at_altitude(altitude_ft)
                # Check if we got a failure dict back
                if isinstance(winds_band, dict) and winds_band.get("status") == "failure":
                    use_store = False
                else:
                    use_store = True
            except RuntimeError:
                use_store = False

            if use_store:
                # Read authoritative values from the store
                wind_speed_kts = winds_band.wind_speed_kt
                wind_direction = winds_band.wind_direction_deg
                temperature_celsius = winds_band.temperature_celsius
                turbulence = winds_band.turbulence

                # Apply sensor noise to wind speed and direction
                noised_wind_speed = int(round(apply_noise(wind_speed_kts)))
                noised_wind_speed = max(0, noised_wind_speed)
                noised_wind_direction = int(round(apply_noise(wind_direction))) % 360

                # Derive temperature if not provided by store
                if temperature_celsius is None:
                    temperature_celsius = round(
                        15.0 - (altitude_ft / 1000.0) * 2.0, 1
                    )
                else:
                    temperature_celsius = round(
                        apply_noise(temperature_celsius), 1
                    )

                # Derive icing from altitude and temperature
                freezing_level_ft = int(round(temperature_celsius / -2.0) * 1000) if temperature_celsius < 0 else altitude_ft + 2000
                icing = "none"
                if temperature_celsius <= 0 and altitude_ft <= 25000:
                    if temperature_celsius <= -5:
                        icing = random.choice(["light rime", "light mixed", "moderate rime"])
                    elif temperature_celsius <= 0:
                        icing = "light rime"

                # Derive density and pressure altitude from temperature
                # ISA temp at altitude: 15 - 2*alt/1000
                isa_temp = 15.0 - (altitude_ft / 1000.0) * 2.0
                temp_deviation = temperature_celsius - isa_temp
                density_altitude_ft = altitude_ft + int(round(temp_deviation * 120))
                pressure_altitude_ft = altitude_ft + random.randint(-50, 50)

            else:
                # Fallback to random generation (backward compatibility)
                base_speed = 10 + (altitude_ft / 1000) * 2.5
                noised_wind_speed = max(0, int(base_speed + random.randint(-5, 5)))

                if altitude_ft < 10000:
                    noised_wind_direction = random.randint(240, 320)
                elif altitude_ft < 25000:
                    noised_wind_direction = random.randint(250, 290)
                else:
                    noised_wind_direction = random.randint(260, 280)

                temperature_celsius = round(
                    15.0 - (altitude_ft / 1000.0) * 2.0 + random.uniform(-1.5, 1.5), 1
                )

                turbulence_probability = min(
                    0.4, (altitude_ft / 45000) * 0.3 + random.uniform(0, 0.15)
                )
                if turbulence_probability > 0.3:
                    turbulence = "moderate"
                elif turbulence_probability > 0.15:
                    turbulence = "light"
                else:
                    turbulence = "none"

                freezing_level_ft = 8000 + random.randint(-500, 500)
                icing = "none"
                if freezing_level_ft <= altitude_ft <= 25000:
                    if random.random() > 0.5:
                        icing = random.choice(["light rime", "light mixed", "moderate rime"])

                density_altitude_ft = altitude_ft + random.randint(-200, 600)
                pressure_altitude_ft = altitude_ft + random.randint(-100, 100)

            data = {
                "altitude_ft": altitude_ft,
                "wind": {
                    "direction_deg": noised_wind_direction,
                    "speed_kts": noised_wind_speed,
                },
                "temperature_celsius": temperature_celsius,
                "turbulence": turbulence,
                "icing": icing,
                "freezing_level_ft": freezing_level_ft,
                "density_altitude_ft": density_altitude_ft,
                "pressure_altitude_ft": pressure_altitude_ft,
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
