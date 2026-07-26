"""Flight model tools for the C-130J airdrop simulation.

Provides simulated flight parameters, descent profile computation,
and aircraft performance data for various configurations.
"""

from __future__ import annotations

import asyncio
import random

from langchain_core.tools import tool

from core.models import ToolResult


@tool
async def get_flight_parameters() -> ToolResult:
    """Get current flight parameters for the C-130J aircraft.

    Returns real-time flight data including airspeed, altitude, heading,
    vertical speed, bank angle, pitch, angle of attack, and G-loading.
    """
    try:
        async with asyncio.timeout(30):
            data = {
                "airspeed_kias": 250 + random.randint(-5, 5),
                "airspeed_ktas": 280 + random.randint(-5, 5),
                "groundspeed_kts": 275 + random.randint(-10, 10),
                "mach_number": round(0.42 + random.uniform(-0.01, 0.01), 3),
                "altitude_ft_msl": 25000 + random.randint(-50, 50),
                "altitude_ft_agl": 24500 + random.randint(-50, 50),
                "heading_deg": 270 + random.randint(-2, 2),
                "track_deg": 268 + random.randint(-2, 2),
                "vertical_speed_fpm": 0 + random.randint(-50, 50),
                "bank_angle_deg": round(0.0 + random.uniform(-1.0, 1.0), 1),
                "pitch_deg": round(2.5 + random.uniform(-0.5, 0.5), 1),
                "angle_of_attack_deg": round(3.2 + random.uniform(-0.3, 0.3), 1),
                "g_loading": round(1.0 + random.uniform(-0.02, 0.02), 3),
                "outside_air_temp_celsius": -35 + random.randint(-3, 3),
                "wind_direction_deg": 240 + random.randint(-10, 10),
                "wind_speed_kts": 25 + random.randint(-5, 5),
                "fuel_flow_total_lbs_hr": 5200 + random.randint(-100, 100),
                "turbulence": "light",
            }
            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Flight parameters retrieval timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve flight parameters: {e}",
        )


@tool
async def compute_descent_profile(target_altitude: int, target_distance_nm: float) -> ToolResult:
    """Compute optimal descent profile for the C-130J.

    Calculates the recommended rate of descent, time to descend, and
    recommended speed for reaching the target altitude over the given distance.

    Args:
        target_altitude: Target altitude in feet MSL to descend to.
        target_distance_nm: Distance available for descent in nautical miles.
    """
    try:
        async with asyncio.timeout(30):
            current_altitude = 25000 + random.randint(-100, 100)
            altitude_to_lose = current_altitude - target_altitude

            if altitude_to_lose <= 0:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Target altitude ({target_altitude} ft) is at or above "
                        f"current altitude ({current_altitude} ft). No descent required."
                    ),
                )

            if target_distance_nm <= 0:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description="Distance must be greater than zero nautical miles.",
                )

            # Compute descent parameters
            # Typical C-130J groundspeed during descent: ~250 kts
            descent_groundspeed_kts = 250 + random.randint(-10, 10)
            time_available_min = (target_distance_nm / descent_groundspeed_kts) * 60
            required_rate_fpm = altitude_to_lose / time_available_min

            # C-130J max comfortable descent rate is ~3000 fpm
            max_descent_rate_fpm = 3000
            feasible = required_rate_fpm <= max_descent_rate_fpm

            # Recommend a slightly conservative rate
            recommended_rate_fpm = min(required_rate_fpm * 1.1, max_descent_rate_fpm)
            actual_time_min = altitude_to_lose / recommended_rate_fpm

            # Recommended speed varies by altitude band
            if target_altitude > 10000:
                recommended_speed_kias = 250 + random.randint(-5, 5)
            else:
                recommended_speed_kias = 200 + random.randint(-5, 5)

            data = {
                "current_altitude_ft": current_altitude,
                "target_altitude_ft": target_altitude,
                "altitude_to_lose_ft": altitude_to_lose,
                "distance_available_nm": target_distance_nm,
                "recommended_rate_of_descent_fpm": round(recommended_rate_fpm),
                "time_to_descend_min": round(actual_time_min, 1),
                "recommended_speed_kias": recommended_speed_kias,
                "descent_groundspeed_kts": descent_groundspeed_kts,
                "descent_angle_deg": round(
                    altitude_to_lose / (target_distance_nm * 6076.12) * 57.2958, 2
                ),
                "feasible": feasible,
                "max_descent_rate_fpm": max_descent_rate_fpm,
                "notes": (
                    "Profile computed for standard descent. "
                    "Adjust for icing conditions or turbulence as required."
                ),
            }
            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Descent profile computation timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to compute descent profile: {e}",
        )


@tool
async def get_performance_data(configuration: str) -> ToolResult:
    """Get aircraft performance data for a given configuration.

    Returns speeds, fuel flow, range, and operational limits for the
    specified C-130J configuration.

    Args:
        configuration: Aircraft configuration to query. Valid values:
            clean, combat, airdrop, approach, landing.
    """
    try:
        async with asyncio.timeout(30):
            performance_configs = {
                "clean": {
                    "description": "Clean cruise configuration, flaps 0, gear up",
                    "speeds": {
                        "v_max_kias": 300,
                        "v_cruise_kias": 260 + random.randint(-3, 3),
                        "v_long_range_kias": 240 + random.randint(-3, 3),
                        "v_maneuvering_kias": 195,
                        "v_stall_kias": 115,
                    },
                    "fuel_flow_lbs_hr": 5200 + random.randint(-100, 100),
                    "range_nm": 2050 + random.randint(-50, 50),
                    "endurance_hr": round(6.7 + random.uniform(-0.2, 0.2), 1),
                    "service_ceiling_ft": 28000,
                    "max_bank_angle_deg": 60,
                    "max_g_loading": 3.0,
                    "flap_setting_deg": 0,
                    "gear": "up",
                },
                "combat": {
                    "description": "Combat delivery configuration, tactical profile",
                    "speeds": {
                        "v_max_kias": 290,
                        "v_cruise_kias": 250 + random.randint(-3, 3),
                        "v_maneuvering_kias": 195,
                        "v_stall_kias": 118,
                    },
                    "fuel_flow_lbs_hr": 5800 + random.randint(-100, 100),
                    "range_nm": 1800 + random.randint(-50, 50),
                    "endurance_hr": round(5.8 + random.uniform(-0.2, 0.2), 1),
                    "service_ceiling_ft": 28000,
                    "max_bank_angle_deg": 60,
                    "max_g_loading": 3.0,
                    "flap_setting_deg": 0,
                    "gear": "up",
                },
                "airdrop": {
                    "description": "Airdrop configuration, flaps 50%, ramp open, 1000ft AGL",
                    "speeds": {
                        "v_airdrop_kias": 130 + random.randint(-2, 2),
                        "v_min_airdrop_kias": 125,
                        "v_max_airdrop_kias": 150,
                        "v_stall_kias": 105,
                    },
                    "fuel_flow_lbs_hr": 6800 + random.randint(-150, 150),
                    "range_nm": None,
                    "endurance_hr": None,
                    "service_ceiling_ft": None,
                    "max_bank_angle_deg": 15,
                    "max_g_loading": 2.0,
                    "flap_setting_deg": 50,
                    "gear": "up",
                    "ramp": "open",
                    "recommended_altitude_ft_agl": 1000,
                    "min_altitude_ft_agl": 500,
                    "max_altitude_ft_agl": 2500,
                },
                "approach": {
                    "description": "Approach configuration, flaps 50%, gear down",
                    "speeds": {
                        "v_approach_kias": 140 + random.randint(-3, 3),
                        "v_ref_kias": 125 + random.randint(-2, 2),
                        "v_stall_kias": 100,
                    },
                    "fuel_flow_lbs_hr": 6200 + random.randint(-100, 100),
                    "range_nm": None,
                    "endurance_hr": None,
                    "service_ceiling_ft": None,
                    "max_bank_angle_deg": 30,
                    "max_g_loading": 2.5,
                    "flap_setting_deg": 50,
                    "gear": "down",
                    "glideslope_deg": 3.0,
                },
                "landing": {
                    "description": "Landing configuration, full flaps, gear down",
                    "speeds": {
                        "v_threshold_kias": 120 + random.randint(-2, 2),
                        "v_touchdown_kias": 110 + random.randint(-3, 3),
                        "v_stall_kias": 95,
                    },
                    "fuel_flow_lbs_hr": 5800 + random.randint(-100, 100),
                    "range_nm": None,
                    "endurance_hr": None,
                    "service_ceiling_ft": None,
                    "max_bank_angle_deg": 15,
                    "max_g_loading": 2.0,
                    "flap_setting_deg": 100,
                    "gear": "down",
                    "landing_distance_ft": 3500 + random.randint(-200, 200),
                    "go_around_altitude_ft": 200,
                },
            }

            config_key = configuration.lower().strip()
            if config_key not in performance_configs:
                valid_configs = ", ".join(sorted(performance_configs.keys()))
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Unknown configuration '{configuration}'. "
                        f"Valid configurations: {valid_configs}"
                    ),
                )

            return ToolResult(
                status="success",
                data={
                    "configuration": config_key,
                    "performance": performance_configs[config_key],
                },
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description=(
                f"Performance data retrieval for '{configuration}' timed out after 30 seconds"
            ),
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve performance data for '{configuration}': {e}",
        )
