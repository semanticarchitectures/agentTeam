"""ATC services tools for the LangChain Airdrop Simulation.

Provides simulated Air Traffic Control services including clearance requests,
traffic advisories, and position reporting. These tools simulate realistic ATC
responses and do not connect to real systems.
"""

from __future__ import annotations

import asyncio
import random
import sys
from datetime import datetime, timezone

from langchain_core.tools import tool

from core.models import ToolResult

# Timeout constant for all ATC tool operations
_TOOL_TIMEOUT_SECONDS = 30


async def _with_timeout(coro):
    """Run a coroutine with a 30-second timeout, compatible with Python 3.9+."""
    if sys.version_info >= (3, 11):
        async with asyncio.timeout(_TOOL_TIMEOUT_SECONDS):
            return await coro
    else:
        return await asyncio.wait_for(coro, timeout=_TOOL_TIMEOUT_SECONDS)


async def _request_clearance_impl(
    clearance_type: str,
    altitude: int,
    heading: int,
) -> ToolResult:
    """Internal implementation of request_clearance."""
    # Validate inputs
    if not clearance_type or not clearance_type.strip():
        return ToolResult(
            status="failure",
            data=None,
            error_description="clearance_type must be a non-empty string",
        )

    if altitude < 0 or altitude > 60000:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Invalid altitude {altitude}. Must be between 0 and 60000 feet.",
        )

    if heading < 0 or heading > 360:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Invalid heading {heading}. Must be between 0 and 360 degrees.",
        )

    # Simulate ATC processing delay
    await asyncio.sleep(random.uniform(0.1, 0.5))

    # Simulate clearance decision
    valid_types = {
        "takeoff",
        "landing",
        "altitude_change",
        "route_deviation",
        "airdrop",
        "approach",
        "departure",
        "enroute",
    }
    clearance_type_lower = clearance_type.strip().lower()

    if clearance_type_lower not in valid_types:
        approved = False
        reason = (
            f"Unrecognized clearance type '{clearance_type}'. "
            f"Valid types: {', '.join(sorted(valid_types))}"
        )
    else:
        # 90% approval rate for simulation realism
        approved = random.random() < 0.9
        reason = (
            "Cleared as requested"
            if approved
            else "Unable to approve due to traffic conflict. Stand by for revised clearance."
        )

    timestamp = datetime.now(timezone.utc).isoformat()

    return ToolResult(
        status="success",
        data={
            "approved": approved,
            "clearance_type": clearance_type_lower,
            "altitude": altitude,
            "heading": heading,
            "reason": reason,
            "timestamp": timestamp,
            "frequency": "124.85",
        },
        error_description=None,
    )


async def _get_traffic_advisory_impl(
    latitude: float,
    longitude: float,
    altitude: int,
) -> ToolResult:
    """Internal implementation of get_traffic_advisory."""
    # Validate inputs
    if latitude < -90 or latitude > 90:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Invalid latitude {latitude}. Must be between -90 and 90 degrees.",
        )

    if longitude < -180 or longitude > 180:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Invalid longitude {longitude}. Must be between -180 and 180 degrees.",
        )

    if altitude < 0 or altitude > 60000:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Invalid altitude {altitude}. Must be between 0 and 60000 feet.",
        )

    # Simulate ATC radar processing delay
    await asyncio.sleep(random.uniform(0.1, 0.3))

    # Generate simulated traffic (0-3 nearby aircraft)
    num_traffic = random.randint(0, 3)
    nearby_traffic = []

    for i in range(num_traffic):
        relative_alt = random.choice([-2000, -1000, 0, 1000, 2000])
        bearing = random.randint(0, 359)
        distance_nm = round(random.uniform(2.0, 15.0), 1)

        traffic_entry = {
            "callsign": f"TRAFFIC_{i + 1}",
            "bearing": bearing,
            "distance_nm": distance_nm,
            "altitude": altitude + relative_alt,
            "heading": random.randint(0, 359),
            "speed_knots": random.randint(150, 450),
            "aircraft_type": random.choice(
                ["C-130", "C-17", "B737", "A320", "GA"]
            ),
        }
        nearby_traffic.append(traffic_entry)

    # Determine advisory level
    if num_traffic == 0:
        advisory_level = "clear"
        advisory_message = "No traffic observed in your vicinity."
    elif any(t["distance_nm"] < 5 for t in nearby_traffic):
        advisory_level = "caution"
        advisory_message = "Traffic observed within 5 NM. Maintain visual separation."
    else:
        advisory_level = "normal"
        advisory_message = "Traffic observed, no conflict expected."

    timestamp = datetime.now(timezone.utc).isoformat()

    return ToolResult(
        status="success",
        data={
            "advisory_level": advisory_level,
            "advisory_message": advisory_message,
            "nearby_traffic": nearby_traffic,
            "traffic_count": num_traffic,
            "position": {
                "latitude": latitude,
                "longitude": longitude,
                "altitude": altitude,
            },
            "timestamp": timestamp,
        },
        error_description=None,
    )


async def _report_position_impl(
    latitude: float,
    longitude: float,
    altitude: int,
    heading: int,
) -> ToolResult:
    """Internal implementation of report_position."""
    # Validate inputs
    if latitude < -90 or latitude > 90:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Invalid latitude {latitude}. Must be between -90 and 90 degrees.",
        )

    if longitude < -180 or longitude > 180:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Invalid longitude {longitude}. Must be between -180 and 180 degrees.",
        )

    if altitude < 0 or altitude > 60000:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Invalid altitude {altitude}. Must be between 0 and 60000 feet.",
        )

    if heading < 0 or heading > 360:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Invalid heading {heading}. Must be between 0 and 360 degrees.",
        )

    # Simulate ATC acknowledgement delay
    await asyncio.sleep(random.uniform(0.05, 0.2))

    timestamp = datetime.now(timezone.utc).isoformat()

    return ToolResult(
        status="success",
        data={
            "acknowledged": True,
            "radar_contact": True,
            "message": (
                f"Roger, radar contact. Position received at "
                f"{latitude:.4f}N, {longitude:.4f}W, altitude {altitude} feet, "
                f"heading {heading} degrees."
            ),
            "position": {
                "latitude": latitude,
                "longitude": longitude,
                "altitude": altitude,
                "heading": heading,
            },
            "timestamp": timestamp,
            "next_report": "Report reaching assigned altitude or 10 NM from DZ.",
        },
        error_description=None,
    )


@tool
async def request_clearance(
    clearance_type: str,
    altitude: int,
    heading: int,
) -> ToolResult:
    """Request ATC clearance for a specified maneuver.

    Args:
        clearance_type: Type of clearance requested (e.g., 'takeoff', 'landing',
            'altitude_change', 'route_deviation', 'airdrop').
        altitude: Requested altitude in feet MSL.
        heading: Requested heading in degrees (0-360).
    """
    try:
        return await _with_timeout(
            _request_clearance_impl(clearance_type, altitude, heading)
        )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="ATC clearance request timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"ATC clearance request failed: {str(e)}",
        )


@tool
async def get_traffic_advisory(
    latitude: float,
    longitude: float,
    altitude: int,
) -> ToolResult:
    """Get traffic advisory information for the given position.

    Args:
        latitude: Current aircraft latitude in decimal degrees (-90 to 90).
        longitude: Current aircraft longitude in decimal degrees (-180 to 180).
        altitude: Current altitude in feet MSL.
    """
    try:
        return await _with_timeout(
            _get_traffic_advisory_impl(latitude, longitude, altitude)
        )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Traffic advisory request timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Traffic advisory request failed: {str(e)}",
        )


@tool
async def report_position(
    latitude: float,
    longitude: float,
    altitude: int,
    heading: int,
) -> ToolResult:
    """Report current aircraft position to ATC.

    Args:
        latitude: Current aircraft latitude in decimal degrees (-90 to 90).
        longitude: Current aircraft longitude in decimal degrees (-180 to 180).
        altitude: Current altitude in feet MSL.
        heading: Current heading in degrees (0-360).
    """
    try:
        return await _with_timeout(
            _report_position_impl(latitude, longitude, altitude, heading)
        )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Position report timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Position report failed: {str(e)}",
        )
