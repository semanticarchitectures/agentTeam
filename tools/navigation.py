"""Navigation tools for the C-130J airdrop simulation.

Provides simulated navigation capabilities including CARP computation,
position reporting, route planning, and heading calculation for airdrop missions.
"""

from __future__ import annotations

import asyncio
import sys
import math
import random

from langchain_core.tools import tool

from core.models import ToolResult
from core.environment import get_active_store
from core.sensor_noise import apply_noise


@tool
async def compute_carp(
    dz_latitude: float,
    dz_longitude: float,
    wind_speed_knots: float,
    wind_direction_deg: float,
    altitude_ft: int,
    airspeed_knots: int,
) -> ToolResult:
    """Compute the Computed Air Release Point (CARP) for an airdrop.

    Calculates the optimal release point based on drop zone coordinates,
    wind conditions, aircraft altitude, and airspeed. Returns the release
    point coordinates, estimated time to impact, and drift distance.

    Args:
        dz_latitude: Drop zone latitude in decimal degrees.
        dz_longitude: Drop zone longitude in decimal degrees.
        wind_speed_knots: Wind speed at drop altitude in knots.
        wind_direction_deg: Wind direction in degrees (where the wind is coming FROM).
        altitude_ft: Aircraft altitude above ground level in feet for the drop.
        airspeed_knots: Aircraft indicated airspeed in knots during the drop run.
    """
    try:
        async with asyncio.timeout(30):
            if not (-90 <= dz_latitude <= 90):
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid DZ latitude: {dz_latitude}. Must be between -90 and 90.",
                )
            if not (-180 <= dz_longitude <= 180):
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid DZ longitude: {dz_longitude}. Must be between -180 and 180.",
                )
            if altitude_ft < 500 or altitude_ft > 25000:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid altitude: {altitude_ft} ft. Must be between 500 and 25000 ft AGL.",
                )
            if airspeed_knots < 100 or airspeed_knots > 300:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid airspeed: {airspeed_knots} kts. Must be between 100 and 300 kts.",
                )

            # Simulate CARP computation
            # Time to impact based on altitude (simplified ballistic model)
            # Approximate fall time: t = sqrt(2 * h / g) with h in meters
            altitude_m = altitude_ft * 0.3048
            gravity = 9.81
            time_to_impact_s = math.sqrt(2 * altitude_m / gravity)

            # Add parachute drag factor for realistic descent (slows descent significantly)
            chute_drag_factor = 3.5 + random.uniform(-0.2, 0.2)
            time_to_impact_s *= chute_drag_factor

            # Wind drift during descent
            wind_speed_ms = wind_speed_knots * 0.514444
            drift_distance_m = wind_speed_ms * time_to_impact_s
            drift_distance_nm = drift_distance_m / 1852.0

            # Forward throw from aircraft speed
            airspeed_ms = airspeed_knots * 0.514444
            forward_throw_m = airspeed_ms * (time_to_impact_s * 0.15)  # initial momentum fraction

            # Compute release point offset from DZ (upwind and back from forward throw)
            wind_direction_rad = math.radians(wind_direction_deg)

            # Wind pushes cargo downwind, so release point must be upwind of DZ
            upwind_offset_lat = (drift_distance_m / 111320) * math.cos(wind_direction_rad)
            upwind_offset_lon = (drift_distance_m / (111320 * math.cos(math.radians(dz_latitude)))) * math.sin(wind_direction_rad)

            # Forward throw offset (release before DZ along track)
            # Assume aircraft is approaching from the upwind direction
            forward_offset_lat = (forward_throw_m / 111320) * math.cos(wind_direction_rad)
            forward_offset_lon = (forward_throw_m / (111320 * math.cos(math.radians(dz_latitude)))) * math.sin(wind_direction_rad)

            release_lat = dz_latitude + upwind_offset_lat + forward_offset_lat
            release_lon = dz_longitude + upwind_offset_lon + forward_offset_lon

            data = {
                "release_point": {
                    "latitude": round(release_lat, 6),
                    "longitude": round(release_lon, 6),
                },
                "drop_zone": {
                    "latitude": dz_latitude,
                    "longitude": dz_longitude,
                },
                "time_to_impact_seconds": round(time_to_impact_s, 1),
                "drift_distance_nm": round(drift_distance_nm, 2),
                "forward_throw_ft": round(forward_throw_m * 3.28084, 0),
                "wind_correction": {
                    "wind_speed_knots": wind_speed_knots,
                    "wind_direction_deg": wind_direction_deg,
                },
                "drop_parameters": {
                    "altitude_ft_agl": altitude_ft,
                    "airspeed_knots": airspeed_knots,
                },
                "confidence": "HIGH" if wind_speed_knots < 25 else "MEDIUM",
            }
            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="CARP computation timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to compute CARP: {e}",
        )


@tool
async def get_position() -> ToolResult:
    """Get the current aircraft position, altitude, groundspeed, and track.

    Returns simulated GPS/INS position data representing the C-130J's
    current navigation state during the airdrop mission.
    """
    try:
        async with asyncio.timeout(30):
            # Try reading from the environment state store
            use_store = False
            try:
                store = get_active_store()
                aircraft = store.get_aircraft()
                # If get_aircraft() returned a failure dict, fall back to random
                if isinstance(aircraft, dict):
                    use_store = False
                else:
                    use_store = True
            except RuntimeError:
                use_store = False

            if use_store:
                # Derive position data from store's aircraft state
                altitude_ft_msl = apply_noise(aircraft.altitude_ft)
                # AGL approximation: assume terrain is ~800 ft below MSL
                altitude_ft_agl = apply_noise(aircraft.altitude_ft - 800)
                heading_deg = apply_noise(aircraft.heading_deg)
                vertical_speed_fpm = apply_noise(aircraft.vertical_speed_fpm)

                # Approximate TAS from IAS at altitude
                # TAS increases ~2% per 1000 ft above sea level
                altitude_correction = 1.0 + (aircraft.altitude_ft / 1000.0) * 0.02
                true_airspeed_knots = apply_noise(
                    aircraft.airspeed_kias * altitude_correction
                )

                # Groundspeed approximation (TAS with small wind effect)
                groundspeed_knots = apply_noise(
                    aircraft.airspeed_kias * altitude_correction * 0.95
                )

                # Track is close to heading (wind drift accounted for)
                track_deg = apply_noise(aircraft.heading_deg)

                # Lat/lon: base position with small noise (not in the store)
                latitude = 34.5000 + random.uniform(-0.01, 0.01)
                longitude = -117.8000 + random.uniform(-0.01, 0.01)

                data = {
                    "latitude": latitude,
                    "longitude": longitude,
                    "altitude_ft_msl": round(altitude_ft_msl),
                    "altitude_ft_agl": round(altitude_ft_agl),
                    "groundspeed_knots": round(groundspeed_knots),
                    "true_airspeed_knots": round(true_airspeed_knots),
                    "track_deg": round(track_deg, 1),
                    "heading_deg": round(heading_deg, 1),
                    "vertical_speed_fpm": round(vertical_speed_fpm),
                    "navigation_source": "INS/GPS",
                    "gps_satellites": random.randint(8, 12),
                    "position_accuracy_m": round(random.uniform(3.0, 8.0), 1),
                }
            else:
                # Fall back to random generation (backward compatibility)
                data = {
                    "latitude": 34.5000 + random.uniform(-0.01, 0.01),
                    "longitude": -117.8000 + random.uniform(-0.01, 0.01),
                    "altitude_ft_msl": 5000 + random.randint(-100, 100),
                    "altitude_ft_agl": 4200 + random.randint(-100, 100),
                    "groundspeed_knots": 210 + random.randint(-5, 5),
                    "true_airspeed_knots": 220 + random.randint(-5, 5),
                    "track_deg": 270.0 + random.uniform(-2.0, 2.0),
                    "heading_deg": 268.0 + random.uniform(-2.0, 2.0),
                    "vertical_speed_fpm": 0 + random.randint(-50, 50),
                    "navigation_source": "INS/GPS",
                    "gps_satellites": random.randint(8, 12),
                    "position_accuracy_m": round(random.uniform(3.0, 8.0), 1),
                }
            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Position retrieval timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve position: {e}",
        )


@tool
async def get_route() -> ToolResult:
    """Get the planned route with waypoints, distances, and ETAs.

    Returns the full mission route for the airdrop mission including
    departure, enroute waypoints, the drop zone IP, and recovery routing.
    """
    try:
        async with asyncio.timeout(30):
            data = {
                "route_name": "AIRDROP ALPHA",
                "total_distance_nm": 185.4,
                "total_time_minutes": 62,
                "active_leg": 3,
                "waypoints": [
                    {
                        "name": "KDEP",
                        "type": "departure",
                        "latitude": 34.6500,
                        "longitude": -118.0000,
                        "altitude_ft": 0,
                        "distance_nm": 0.0,
                        "eta_minutes": 0,
                        "status": "passed",
                    },
                    {
                        "name": "CLIMB1",
                        "type": "enroute",
                        "latitude": 34.6000,
                        "longitude": -117.9500,
                        "altitude_ft": 3000,
                        "distance_nm": 15.2,
                        "eta_minutes": 5,
                        "status": "passed",
                    },
                    {
                        "name": "ENRT1",
                        "type": "enroute",
                        "latitude": 34.5500,
                        "longitude": -117.8500,
                        "altitude_ft": 5000,
                        "distance_nm": 42.8,
                        "eta_minutes": 14,
                        "status": "passed",
                    },
                    {
                        "name": "IP_ALPHA",
                        "type": "initial_point",
                        "latitude": 34.5200,
                        "longitude": -117.8200,
                        "altitude_ft": 5000,
                        "distance_nm": 68.5,
                        "eta_minutes": 22,
                        "status": "active",
                    },
                    {
                        "name": "DZ_ALPHA",
                        "type": "drop_zone",
                        "latitude": 34.5000,
                        "longitude": -117.8000,
                        "altitude_ft": 1000,
                        "distance_nm": 85.3,
                        "eta_minutes": 28,
                        "status": "pending",
                    },
                    {
                        "name": "ESCAPE1",
                        "type": "escape",
                        "latitude": 34.4800,
                        "longitude": -117.7500,
                        "altitude_ft": 2000,
                        "distance_nm": 105.7,
                        "eta_minutes": 35,
                        "status": "pending",
                    },
                    {
                        "name": "RECOV1",
                        "type": "recovery",
                        "latitude": 34.5500,
                        "longitude": -117.7000,
                        "altitude_ft": 3000,
                        "distance_nm": 145.2,
                        "eta_minutes": 48,
                        "status": "pending",
                    },
                    {
                        "name": "KARR",
                        "type": "arrival",
                        "latitude": 34.6500,
                        "longitude": -118.0000,
                        "altitude_ft": 0,
                        "distance_nm": 185.4,
                        "eta_minutes": 62,
                        "status": "pending",
                    },
                ],
                "distance_to_next_nm": round(22.5 + random.uniform(-1.0, 1.0), 1),
                "time_to_next_minutes": round(7.5 + random.uniform(-0.5, 0.5), 1),
            }
            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Route retrieval timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve route: {e}",
        )


@tool
async def compute_heading(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
) -> ToolResult:
    """Compute the heading/bearing between two geographic points.

    Uses the great-circle initial bearing formula to calculate the true
    heading from one point to another.

    Args:
        from_lat: Starting latitude in decimal degrees.
        from_lon: Starting longitude in decimal degrees.
        to_lat: Destination latitude in decimal degrees.
        to_lon: Destination longitude in decimal degrees.
    """
    try:
        async with asyncio.timeout(30):
            if not (-90 <= from_lat <= 90):
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid from_lat: {from_lat}. Must be between -90 and 90.",
                )
            if not (-180 <= from_lon <= 180):
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid from_lon: {from_lon}. Must be between -180 and 180.",
                )
            if not (-90 <= to_lat <= 90):
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid to_lat: {to_lat}. Must be between -90 and 90.",
                )
            if not (-180 <= to_lon <= 180):
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Invalid to_lon: {to_lon}. Must be between -180 and 180.",
                )

            # Great-circle initial bearing formula
            lat1 = math.radians(from_lat)
            lat2 = math.radians(to_lat)
            delta_lon = math.radians(to_lon - from_lon)

            x = math.sin(delta_lon) * math.cos(lat2)
            y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(delta_lon)

            bearing_rad = math.atan2(x, y)
            bearing_deg = (math.degrees(bearing_rad) + 360) % 360

            # Compute great-circle distance using haversine formula
            delta_lat = lat2 - lat1
            a = (
                math.sin(delta_lat / 2) ** 2
                + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
            )
            c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
            earth_radius_nm = 3440.065  # nautical miles
            distance_nm = earth_radius_nm * c

            data = {
                "true_bearing_deg": round(bearing_deg, 1),
                "magnetic_bearing_deg": round((bearing_deg + 13.5) % 360, 1),  # Simulated magnetic variation
                "distance_nm": round(distance_nm, 2),
                "from_position": {"latitude": from_lat, "longitude": from_lon},
                "to_position": {"latitude": to_lat, "longitude": to_lon},
            }
            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Heading computation timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to compute heading: {e}",
        )
