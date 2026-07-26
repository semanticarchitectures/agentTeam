"""Aircraft systems tools for the C-130J airdrop simulation.

Provides simulated sensor readings and configuration management for
engines, hydraulics, electrical, fuel, pressurization, environmental,
and flight control systems.
"""

from __future__ import annotations

import asyncio
import random

from langchain_core.tools import tool

from core.models import ToolResult


@tool
async def get_aircraft_status() -> ToolResult:
    """Get overall aircraft systems status for the C-130J.

    Returns a summary of all major systems: engines, hydraulics, electrical, and fuel.
    Each system reports its operational status and key parameters.
    """
    try:
        async with asyncio.timeout(30):
            data = {
                "engines": {
                    "engine_1": {
                        "status": "operational",
                        "rpm": 13820 + random.randint(-50, 50),
                        "torque_psi": 1580 + random.randint(-20, 20),
                        "itt_celsius": 820 + random.randint(-10, 10),
                        "oil_pressure_psi": 55 + random.randint(-3, 3),
                        "oil_temp_celsius": 72 + random.randint(-5, 5),
                    },
                    "engine_2": {
                        "status": "operational",
                        "rpm": 13820 + random.randint(-50, 50),
                        "torque_psi": 1575 + random.randint(-20, 20),
                        "itt_celsius": 818 + random.randint(-10, 10),
                        "oil_pressure_psi": 56 + random.randint(-3, 3),
                        "oil_temp_celsius": 71 + random.randint(-5, 5),
                    },
                    "engine_3": {
                        "status": "operational",
                        "rpm": 13815 + random.randint(-50, 50),
                        "torque_psi": 1582 + random.randint(-20, 20),
                        "itt_celsius": 822 + random.randint(-10, 10),
                        "oil_pressure_psi": 54 + random.randint(-3, 3),
                        "oil_temp_celsius": 73 + random.randint(-5, 5),
                    },
                    "engine_4": {
                        "status": "operational",
                        "rpm": 13825 + random.randint(-50, 50),
                        "torque_psi": 1578 + random.randint(-20, 20),
                        "itt_celsius": 819 + random.randint(-10, 10),
                        "oil_pressure_psi": 55 + random.randint(-3, 3),
                        "oil_temp_celsius": 72 + random.randint(-5, 5),
                    },
                },
                "hydraulics": {
                    "system_1": {"status": "operational", "pressure_psi": 3000 + random.randint(-50, 50)},
                    "system_2": {"status": "operational", "pressure_psi": 2980 + random.randint(-50, 50)},
                    "auxiliary": {"status": "standby", "pressure_psi": 0},
                },
                "electrical": {
                    "generator_1": {"status": "online", "voltage": 115.0 + random.uniform(-0.5, 0.5), "frequency_hz": 400.0},
                    "generator_2": {"status": "online", "voltage": 115.0 + random.uniform(-0.5, 0.5), "frequency_hz": 400.0},
                    "battery": {"status": "charged", "voltage": 28.0 + random.uniform(-0.2, 0.2)},
                },
                "fuel": {
                    "total_lbs": 35000 + random.randint(-500, 500),
                    "tank_1_lbs": 8750 + random.randint(-200, 200),
                    "tank_2_lbs": 8750 + random.randint(-200, 200),
                    "tank_3_lbs": 8750 + random.randint(-200, 200),
                    "tank_4_lbs": 8750 + random.randint(-200, 200),
                    "flow_rate_lbs_hr": 5200 + random.randint(-100, 100),
                    "crossfeed": "closed",
                },
            }
            return ToolResult(status="success", data=data, error_description=None)
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description="Aircraft status retrieval timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve aircraft status: {e}",
        )


@tool
async def get_system_readings(system_name: str) -> ToolResult:
    """Get detailed sensor readings for a specific aircraft system.

    Args:
        system_name: Name of the system to query. Valid values: engines, hydraulics,
            electrical, fuel, pressurization, environmental, flight_controls.
    """
    try:
        async with asyncio.timeout(30):
            readings = {
                "engines": {
                    "engine_1_rpm": 13820 + random.randint(-50, 50),
                    "engine_2_rpm": 13820 + random.randint(-50, 50),
                    "engine_3_rpm": 13815 + random.randint(-50, 50),
                    "engine_4_rpm": 13825 + random.randint(-50, 50),
                    "engine_1_torque_psi": 1580 + random.randint(-20, 20),
                    "engine_2_torque_psi": 1575 + random.randint(-20, 20),
                    "engine_3_torque_psi": 1582 + random.randint(-20, 20),
                    "engine_4_torque_psi": 1578 + random.randint(-20, 20),
                    "engine_1_itt_celsius": 820 + random.randint(-10, 10),
                    "engine_2_itt_celsius": 818 + random.randint(-10, 10),
                    "engine_3_itt_celsius": 822 + random.randint(-10, 10),
                    "engine_4_itt_celsius": 819 + random.randint(-10, 10),
                    "propeller_blade_angle_deg": 30.5 + random.uniform(-0.5, 0.5),
                },
                "hydraulics": {
                    "system_1_pressure_psi": 3000 + random.randint(-50, 50),
                    "system_2_pressure_psi": 2980 + random.randint(-50, 50),
                    "auxiliary_pressure_psi": 0,
                    "system_1_temp_celsius": 45 + random.randint(-5, 5),
                    "system_2_temp_celsius": 44 + random.randint(-5, 5),
                    "fluid_level_percent": 98 + random.randint(-2, 2),
                },
                "electrical": {
                    "generator_1_voltage": 115.0 + random.uniform(-0.5, 0.5),
                    "generator_2_voltage": 115.0 + random.uniform(-0.5, 0.5),
                    "generator_1_frequency_hz": 400.0 + random.uniform(-0.5, 0.5),
                    "generator_2_frequency_hz": 400.0 + random.uniform(-0.5, 0.5),
                    "battery_voltage": 28.0 + random.uniform(-0.2, 0.2),
                    "bus_1_load_percent": 65 + random.randint(-5, 5),
                    "bus_2_load_percent": 62 + random.randint(-5, 5),
                },
                "fuel": {
                    "total_fuel_lbs": 35000 + random.randint(-500, 500),
                    "fuel_flow_1_lbs_hr": 1300 + random.randint(-30, 30),
                    "fuel_flow_2_lbs_hr": 1300 + random.randint(-30, 30),
                    "fuel_flow_3_lbs_hr": 1300 + random.randint(-30, 30),
                    "fuel_flow_4_lbs_hr": 1300 + random.randint(-30, 30),
                    "fuel_temp_celsius": 15 + random.randint(-3, 3),
                    "crossfeed_valve": "closed",
                },
                "pressurization": {
                    "cabin_altitude_ft": 8000 + random.randint(-200, 200),
                    "cabin_rate_fpm": 0 + random.randint(-50, 50),
                    "differential_psi": 5.5 + random.uniform(-0.1, 0.1),
                    "outflow_valve_percent": 45 + random.randint(-5, 5),
                    "safety_valve": "normal",
                },
                "environmental": {
                    "cabin_temp_celsius": 22 + random.randint(-2, 2),
                    "cargo_bay_temp_celsius": 18 + random.randint(-3, 3),
                    "cockpit_temp_celsius": 21 + random.randint(-2, 2),
                    "bleed_air_1": "on",
                    "bleed_air_2": "on",
                    "pack_1": "auto",
                    "pack_2": "auto",
                },
                "flight_controls": {
                    "aileron_position_deg": 0.0 + random.uniform(-1.0, 1.0),
                    "elevator_position_deg": -2.0 + random.uniform(-0.5, 0.5),
                    "rudder_position_deg": 0.0 + random.uniform(-0.5, 0.5),
                    "flap_position_deg": 0,
                    "trim_aileron": 0.0 + random.uniform(-0.2, 0.2),
                    "trim_elevator": -1.5 + random.uniform(-0.3, 0.3),
                    "trim_rudder": 0.0 + random.uniform(-0.2, 0.2),
                    "autopilot": "engaged",
                },
            }

            system_key = system_name.lower().strip()
            if system_key not in readings:
                valid_systems = ", ".join(sorted(readings.keys()))
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Unknown system '{system_name}'. Valid systems: {valid_systems}",
                )

            return ToolResult(
                status="success",
                data={"system": system_key, "readings": readings[system_key]},
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description=f"System readings retrieval for '{system_name}' timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve system readings for '{system_name}': {e}",
        )


@tool
async def set_configuration(system: str, parameter: str, value: str) -> ToolResult:
    """Set a configuration parameter on an aircraft system.

    Args:
        system: The aircraft system to configure (e.g., 'fuel', 'electrical',
            'environmental', 'flight_controls', 'hydraulics', 'cargo').
        parameter: Name of the configuration parameter to set.
            Examples: crossfeed_valve, bleed_air_1, bleed_air_2, pack_1, pack_2,
            autopilot, flap_position, landing_lights, anti_ice.
        value: The value to set the parameter to.
            Examples: open/closed, on/off, auto/manual, engaged/disengaged.
    """
    try:
        async with asyncio.timeout(30):
            valid_params = {
                "crossfeed_valve": ["open", "closed"],
                "bleed_air_1": ["on", "off"],
                "bleed_air_2": ["on", "off"],
                "pack_1": ["auto", "manual", "off"],
                "pack_2": ["auto", "manual", "off"],
                "autopilot": ["engaged", "disengaged"],
                "flap_position": ["0", "15", "30", "50"],
                "landing_lights": ["on", "off"],
                "anti_ice": ["on", "off"],
                "auxiliary_hydraulics": ["on", "standby", "off"],
                "cargo_door": ["open", "closed", "locked"],
                "ramp": ["up", "down", "locked"],
            }

            param_key = parameter.lower().strip()
            value_lower = value.lower().strip()

            if param_key not in valid_params:
                valid_param_names = ", ".join(sorted(valid_params.keys()))
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Unknown configuration parameter '{parameter}'. "
                        f"Valid parameters: {valid_param_names}"
                    ),
                )

            allowed_values = valid_params[param_key]
            if value_lower not in allowed_values:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Invalid value '{value}' for parameter '{param_key}'. "
                        f"Allowed values: {', '.join(allowed_values)}"
                    ),
                )

            return ToolResult(
                status="success",
                data={
                    "system": system.lower().strip(),
                    "parameter": param_key,
                    "previous_value": _get_simulated_previous_value(param_key),
                    "new_value": value_lower,
                    "confirmed": True,
                },
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description=f"Configuration set for '{parameter}' timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to set configuration '{parameter}': {e}",
        )


def _get_simulated_previous_value(param_key: str) -> str:
    """Return a simulated 'previous' value for a configuration parameter."""
    defaults: dict[str, str] = {
        "crossfeed_valve": "closed",
        "bleed_air_1": "on",
        "bleed_air_2": "on",
        "pack_1": "auto",
        "pack_2": "auto",
        "autopilot": "engaged",
        "flap_position": "0",
        "landing_lights": "off",
        "anti_ice": "off",
        "auxiliary_hydraulics": "standby",
        "cargo_door": "closed",
        "ramp": "up",
    }
    return defaults.get(param_key, "unknown")
