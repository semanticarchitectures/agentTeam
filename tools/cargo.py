"""Cargo management simulation tools for the C-130J airdrop mission.

These tools simulate realistic cargo bay operations including status monitoring,
release mechanism arming, airdrop execution, and manifest retrieval. They do not
connect to real systems — all data is simulated for training purposes.
"""

from __future__ import annotations

import asyncio
import sys
import random
from datetime import datetime, timezone

from langchain_core.tools import tool

from core.models import ToolResult


# --- Simulated cargo state ---

_CARGO_MANIFEST = {
    "mission_id": "AIRDROP-ALPHA-001",
    "aircraft": "C-130J",
    "total_weight_lbs": 28000,
    "loads": [
        {
            "load_number": 1,
            "description": "Humanitarian Relief Supplies - Food/Water",
            "weight_lbs": 12000,
            "destination_dz": "DZ BRAVO",
            "pallet_positions": ["A1", "A2"],
            "rigging_type": "CDS",
            "parachute_type": "G-12E",
        },
        {
            "load_number": 2,
            "description": "Medical Supplies and Equipment",
            "weight_lbs": 8000,
            "destination_dz": "DZ BRAVO",
            "pallet_positions": ["B1"],
            "rigging_type": "CDS",
            "parachute_type": "G-12E",
        },
        {
            "load_number": 3,
            "description": "Shelter Materials and Tools",
            "weight_lbs": 8000,
            "destination_dz": "DZ BRAVO",
            "pallet_positions": ["B2"],
            "rigging_type": "CDS",
            "parachute_type": "G-12E",
        },
    ],
}

_armed_loads: set[int] = set()
_dropped_loads: set[int] = set()


@tool
async def get_cargo_status() -> ToolResult:
    """Get the current cargo bay status including weight, load positions, and securing status.

    Returns the overall status of the cargo bay with details on each load's
    position, weight, securing mechanism status, and readiness state.
    """
    try:
        async with asyncio.timeout(30):

            loads_status = []
            for load in _CARGO_MANIFEST["loads"]:
                load_num = load["load_number"]
                if load_num in _dropped_loads:
                    status = "RELEASED"
                    securing = "N/A"
                elif load_num in _armed_loads:
                    status = "ARMED"
                    securing = "RELEASE_ARMED"
                else:
                    status = "SECURED"
                    securing = "LOCKED"

                loads_status.append({
                    "load_number": load_num,
                    "description": load["description"],
                    "weight_lbs": load["weight_lbs"],
                    "pallet_positions": load["pallet_positions"],
                    "securing_status": securing,
                    "load_status": status,
                    "rigging_type": load["rigging_type"],
                    "parachute_type": load["parachute_type"],
                })

            total_remaining = sum(
                load["weight_lbs"]
                for load in _CARGO_MANIFEST["loads"]
                if load["load_number"] not in _dropped_loads
            )

            return ToolResult(
                status="success",
                data={
                    "cargo_bay_status": "NOMINAL",
                    "total_weight_lbs": _CARGO_MANIFEST["total_weight_lbs"],
                    "remaining_weight_lbs": total_remaining,
                    "loads_remaining": len(_CARGO_MANIFEST["loads"]) - len(_dropped_loads),
                    "loads_armed": len(_armed_loads),
                    "ramp_door": "CLOSED",
                    "paratroop_doors": "CLOSED",
                    "loads": loads_status,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Cargo status retrieval timed out after 30 seconds.",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve cargo status: {e}",
        )


@tool
async def arm_release(load_number: int) -> ToolResult:
    """Arm the cargo release mechanism for a specific load number.

    This arms the extraction system for the specified load, preparing it
    for airdrop. The load must exist and not already be released.

    Args:
        load_number: The load number to arm (e.g., 1, 2, or 3).
    """
    try:
        async with asyncio.timeout(30):

            valid_load_numbers = [
                load["load_number"] for load in _CARGO_MANIFEST["loads"]
            ]

            if load_number not in valid_load_numbers:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Invalid load number {load_number}. "
                        f"Valid load numbers: {valid_load_numbers}"
                    ),
                )

            if load_number in _dropped_loads:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Load {load_number} has already been released and cannot be armed."
                    ),
                )

            if load_number in _armed_loads:
                return ToolResult(
                    status="success",
                    data={
                        "load_number": load_number,
                        "armed": True,
                        "message": f"Load {load_number} release mechanism already armed.",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                    error_description=None,
                )

            _armed_loads.add(load_number)

            load_info = next(
                l for l in _CARGO_MANIFEST["loads"]
                if l["load_number"] == load_number
            )

            return ToolResult(
                status="success",
                data={
                    "load_number": load_number,
                    "armed": True,
                    "description": load_info["description"],
                    "weight_lbs": load_info["weight_lbs"],
                    "rigging_type": load_info["rigging_type"],
                    "parachute_type": load_info["parachute_type"],
                    "message": (
                        f"Load {load_number} release mechanism ARMED. "
                        f"Ready for airdrop on command."
                    ),
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Arm release operation timed out after 30 seconds.",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to arm release for load {load_number}: {e}",
        )


@tool
async def execute_airdrop(load_number: int, dz_latitude: float, dz_longitude: float) -> ToolResult:
    """Execute the airdrop for a specific armed load at the given drop zone coordinates.

    The load must be armed before executing the airdrop. Simulates the extraction
    sequence and parachute deployment for the specified load.

    Args:
        load_number: The load number to drop (must be armed first).
        dz_latitude: Drop zone latitude in decimal degrees.
        dz_longitude: Drop zone longitude in decimal degrees.
    """
    try:
        async with asyncio.timeout(30):

            valid_load_numbers = [
                load["load_number"] for load in _CARGO_MANIFEST["loads"]
            ]

            if load_number not in valid_load_numbers:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Invalid load number {load_number}. "
                        f"Valid load numbers: {valid_load_numbers}"
                    ),
                )

            if load_number in _dropped_loads:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Load {load_number} has already been released."
                    ),
                )

            if load_number not in _armed_loads:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Load {load_number} is not armed. "
                        f"Arm the release mechanism before executing airdrop."
                    ),
                )

            # Simulate the airdrop
            _armed_loads.discard(load_number)
            _dropped_loads.add(load_number)

            load_info = next(
                l for l in _CARGO_MANIFEST["loads"]
                if l["load_number"] == load_number
            )

            # Simulate slight offset from target DZ
            offset_lat = random.uniform(-0.001, 0.001)
            offset_lon = random.uniform(-0.001, 0.001)

            return ToolResult(
                status="success",
                data={
                    "load_number": load_number,
                    "description": load_info["description"],
                    "weight_lbs": load_info["weight_lbs"],
                    "airdrop_result": "SUCCESS",
                    "extraction_sequence": "NOMINAL",
                    "parachute_deployment": "GOOD_CANOPY",
                    "target_dz": {
                        "latitude": dz_latitude,
                        "longitude": dz_longitude,
                    },
                    "estimated_impact": {
                        "latitude": dz_latitude + offset_lat,
                        "longitude": dz_longitude + offset_lon,
                    },
                    "time_of_release": datetime.now(timezone.utc).isoformat(),
                    "message": (
                        f"Load {load_number} successfully released. "
                        f"Good chute deployment observed. "
                        f"Estimated impact within DZ boundaries."
                    ),
                },
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Airdrop execution timed out after 30 seconds.",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to execute airdrop for load {load_number}: {e}",
        )


@tool
async def get_manifest() -> ToolResult:
    """Get the full cargo manifest including all items, weights, and destinations.

    Returns the complete manifest for the current mission showing all loads,
    their descriptions, weights, destination drop zones, and current status.
    """
    try:
        async with asyncio.timeout(30):

            manifest_items = []
            for load in _CARGO_MANIFEST["loads"]:
                load_num = load["load_number"]
                if load_num in _dropped_loads:
                    current_status = "RELEASED"
                elif load_num in _armed_loads:
                    current_status = "ARMED"
                else:
                    current_status = "SECURED"

                manifest_items.append({
                    "load_number": load_num,
                    "description": load["description"],
                    "weight_lbs": load["weight_lbs"],
                    "destination_dz": load["destination_dz"],
                    "pallet_positions": load["pallet_positions"],
                    "rigging_type": load["rigging_type"],
                    "parachute_type": load["parachute_type"],
                    "current_status": current_status,
                })

            return ToolResult(
                status="success",
                data={
                    "mission_id": _CARGO_MANIFEST["mission_id"],
                    "aircraft": _CARGO_MANIFEST["aircraft"],
                    "total_weight_lbs": _CARGO_MANIFEST["total_weight_lbs"],
                    "total_loads": len(_CARGO_MANIFEST["loads"]),
                    "loads_released": len(_dropped_loads),
                    "loads_remaining": len(_CARGO_MANIFEST["loads"]) - len(_dropped_loads),
                    "manifest": manifest_items,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Manifest retrieval timed out after 30 seconds.",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve cargo manifest: {e}",
        )
