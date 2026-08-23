"""Aircraft systems tools for the C-130J airdrop simulation.

Provides simulated sensor readings and configuration management for
engines, hydraulics, electrical, fuel, pressurization, environmental,
and flight control systems.
"""

from __future__ import annotations

import asyncio
import random

from langchain_core.tools import tool

from core.environment import get_active_store
from core.models import ToolResult
from core.sensor_noise import apply_noise


def _build_engine_data_from_store(engines_status: str) -> dict:
    """Build engine readings based on the authoritative engines_status field.

    Args:
        engines_status: One of "running", "off", or "starting".

    Returns:
        Dict with engine_1 through engine_4 readings.
    """
    # Base values for a running C-130J engine
    base_rpms = [13820, 13820, 13815, 13825]
    base_torques = [1580, 1575, 1582, 1578]
    base_itts = [820, 818, 822, 819]
    base_oil_pressures = [55, 56, 54, 55]
    base_oil_temps = [72, 71, 73, 72]

    engines = {}
    for i in range(4):
        eng_num = i + 1
        if engines_status == "running":
            engines[f"engine_{eng_num}"] = {
                "status": "operational",
                "rpm": int(apply_noise(base_rpms[i])),
                "torque_psi": int(apply_noise(base_torques[i])),
                "itt_celsius": int(apply_noise(base_itts[i])),
                "oil_pressure_psi": int(apply_noise(base_oil_pressures[i])),
                "oil_temp_celsius": int(apply_noise(base_oil_temps[i])),
            }
        elif engines_status == "off":
            engines[f"engine_{eng_num}"] = {
                "status": "off",
                "rpm": 0,
                "torque_psi": 0,
                "itt_celsius": 0,
                "oil_pressure_psi": 0,
                "oil_temp_celsius": 0,
            }
        elif engines_status == "starting":
            # Starting: partial readings — engines spooling up
            engines[f"engine_{eng_num}"] = {
                "status": "starting",
                "rpm": int(apply_noise(base_rpms[i] * 0.4)),
                "torque_psi": int(apply_noise(base_torques[i] * 0.2)),
                "itt_celsius": int(apply_noise(base_itts[i] * 0.6)),
                "oil_pressure_psi": int(apply_noise(base_oil_pressures[i] * 0.5)),
                "oil_temp_celsius": int(apply_noise(base_oil_temps[i] * 0.7)),
            }
        else:
            # Unknown status — treat as off
            engines[f"engine_{eng_num}"] = {
                "status": engines_status,
                "rpm": 0,
                "torque_psi": 0,
                "itt_celsius": 0,
                "oil_pressure_psi": 0,
                "oil_temp_celsius": 0,
            }
    return engines


def _generate_random_aircraft_status() -> dict:
    """Generate random aircraft status data (fallback when store is unavailable)."""
    return {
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


@tool
async def get_aircraft_status() -> ToolResult:
    """Get overall aircraft systems status for the C-130J.

    Returns a summary of all major systems: engines, hydraulics, electrical, and fuel.
    Each system reports its operational status and key parameters.
    """
    try:
        async with asyncio.timeout(30):
            # Try reading from the authoritative environment state store
            try:
                store = get_active_store()
                aircraft = store.get_aircraft()
            except RuntimeError:
                # Store not initialized — fall back to random generation
                data = _generate_random_aircraft_status()
                return ToolResult(status="success", data=data, error_description=None)

            # If store returned a failure dict, propagate it
            if isinstance(aircraft, dict) and aircraft.get("status") == "failure":
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=aircraft.get(
                        "error_description", "Aircraft state not available"
                    ),
                )

            # Derive engine data from authoritative engines_status
            engines = _build_engine_data_from_store(aircraft.engines_status)

            # Hydraulics — apply noise to pressure readings
            hydraulics = {
                "system_1": {
                    "status": "operational",
                    "pressure_psi": int(apply_noise(3000)),
                },
                "system_2": {
                    "status": "operational",
                    "pressure_psi": int(apply_noise(2980)),
                },
                "auxiliary": {"status": "standby", "pressure_psi": 0},
            }

            # Electrical — apply noise to voltage and frequency
            electrical = {
                "generator_1": {
                    "status": "online",
                    "voltage": round(apply_noise(115.0), 1),
                    "frequency_hz": 400.0,
                },
                "generator_2": {
                    "status": "online",
                    "voltage": round(apply_noise(115.0), 1),
                    "frequency_hz": 400.0,
                },
                "battery": {
                    "status": "charged",
                    "voltage": round(apply_noise(28.0), 1),
                },
            }

            # Fuel — use authoritative fuel_lbs, split evenly across 4 tanks
            total_fuel = aircraft.fuel_lbs
            tank_fuel = total_fuel // 4
            fuel = {
                "total_lbs": int(apply_noise(total_fuel)),
                "tank_1_lbs": int(apply_noise(tank_fuel)),
                "tank_2_lbs": int(apply_noise(tank_fuel)),
                "tank_3_lbs": int(apply_noise(tank_fuel)),
                "tank_4_lbs": int(apply_noise(tank_fuel)),
                "flow_rate_lbs_hr": int(apply_noise(5200)),
                "crossfeed": "closed",
            }

            data = {
                "engines": engines,
                "hydraulics": hydraulics,
                "electrical": electrical,
                "fuel": fuel,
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


def _generate_random_system_readings() -> dict:
    """Generate random system readings (fallback when store is unavailable)."""
    return {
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


def _build_engine_readings_from_store(engines_status: str) -> dict:
    """Build flat engine readings for get_system_readings based on engines_status.

    Args:
        engines_status: One of "running", "off", or "starting".

    Returns:
        Dict with engine_N_rpm, engine_N_torque_psi, engine_N_itt_celsius keys.
    """
    base_rpms = [13820, 13820, 13815, 13825]
    base_torques = [1580, 1575, 1582, 1578]
    base_itts = [820, 818, 822, 819]

    readings = {}
    for i in range(4):
        eng_num = i + 1
        if engines_status == "running":
            readings[f"engine_{eng_num}_rpm"] = int(apply_noise(base_rpms[i]))
            readings[f"engine_{eng_num}_torque_psi"] = int(apply_noise(base_torques[i]))
            readings[f"engine_{eng_num}_itt_celsius"] = int(apply_noise(base_itts[i]))
        elif engines_status == "off":
            readings[f"engine_{eng_num}_rpm"] = 0
            readings[f"engine_{eng_num}_torque_psi"] = 0
            readings[f"engine_{eng_num}_itt_celsius"] = 0
        elif engines_status == "starting":
            readings[f"engine_{eng_num}_rpm"] = int(apply_noise(base_rpms[i] * 0.4))
            readings[f"engine_{eng_num}_torque_psi"] = int(apply_noise(base_torques[i] * 0.2))
            readings[f"engine_{eng_num}_itt_celsius"] = int(apply_noise(base_itts[i] * 0.6))
        else:
            readings[f"engine_{eng_num}_rpm"] = 0
            readings[f"engine_{eng_num}_torque_psi"] = 0
            readings[f"engine_{eng_num}_itt_celsius"] = 0

    # Propeller blade angle: full when running, 0 when off, partial when starting
    if engines_status == "running":
        readings["propeller_blade_angle_deg"] = round(apply_noise(30.5), 1)
    elif engines_status == "starting":
        readings["propeller_blade_angle_deg"] = round(apply_noise(30.5 * 0.5), 1)
    else:
        readings["propeller_blade_angle_deg"] = 0.0

    return readings


def _build_fuel_readings_from_store(fuel_lbs: int) -> dict:
    """Build fuel readings from authoritative fuel_lbs value.

    Args:
        fuel_lbs: Total fuel in pounds from the store.

    Returns:
        Dict matching the fuel readings structure.
    """
    tank_fuel = fuel_lbs // 4
    # Flow rate per engine scales roughly with fuel load
    flow_per_engine = 1300  # base flow rate lbs/hr per engine

    return {
        "total_fuel_lbs": int(apply_noise(fuel_lbs)),
        "fuel_flow_1_lbs_hr": int(apply_noise(flow_per_engine)),
        "fuel_flow_2_lbs_hr": int(apply_noise(flow_per_engine)),
        "fuel_flow_3_lbs_hr": int(apply_noise(flow_per_engine)),
        "fuel_flow_4_lbs_hr": int(apply_noise(flow_per_engine)),
        "fuel_temp_celsius": int(apply_noise(15)),
        "crossfeed_valve": "closed",
    }


def _build_flight_controls_from_store(flap_deg: int) -> dict:
    """Build flight control readings using authoritative flap_deg.

    Args:
        flap_deg: Flap position in degrees from the store.

    Returns:
        Dict matching the flight_controls readings structure.
    """
    return {
        "aileron_position_deg": round(apply_noise(0.0), 1),
        "elevator_position_deg": round(apply_noise(-2.0), 1),
        "rudder_position_deg": round(apply_noise(0.0), 1),
        "flap_position_deg": int(apply_noise(flap_deg)),
        "trim_aileron": round(apply_noise(0.0), 2),
        "trim_elevator": round(apply_noise(-1.5), 2),
        "trim_rudder": round(apply_noise(0.0), 2),
        "autopilot": "engaged",
    }


def _build_hydraulics_readings_from_store() -> dict:
    """Build hydraulics readings with sensible base values and noise."""
    return {
        "system_1_pressure_psi": int(apply_noise(3000)),
        "system_2_pressure_psi": int(apply_noise(2980)),
        "auxiliary_pressure_psi": 0,
        "system_1_temp_celsius": int(apply_noise(45)),
        "system_2_temp_celsius": int(apply_noise(44)),
        "fluid_level_percent": int(apply_noise(98)),
    }


def _build_electrical_readings_from_store() -> dict:
    """Build electrical readings with sensible base values and noise."""
    return {
        "generator_1_voltage": round(apply_noise(115.0), 1),
        "generator_2_voltage": round(apply_noise(115.0), 1),
        "generator_1_frequency_hz": round(apply_noise(400.0), 1),
        "generator_2_frequency_hz": round(apply_noise(400.0), 1),
        "battery_voltage": round(apply_noise(28.0), 1),
        "bus_1_load_percent": int(apply_noise(65)),
        "bus_2_load_percent": int(apply_noise(62)),
    }


def _build_pressurization_readings_from_store() -> dict:
    """Build pressurization readings with sensible base values and noise."""
    return {
        "cabin_altitude_ft": int(apply_noise(8000)),
        "cabin_rate_fpm": int(apply_noise(0)),
        "differential_psi": round(apply_noise(5.5), 1),
        "outflow_valve_percent": int(apply_noise(45)),
        "safety_valve": "normal",
    }


def _build_environmental_readings_from_store() -> dict:
    """Build environmental readings with sensible base values and noise."""
    return {
        "cabin_temp_celsius": int(apply_noise(22)),
        "cargo_bay_temp_celsius": int(apply_noise(18)),
        "cockpit_temp_celsius": int(apply_noise(21)),
        "bleed_air_1": "on",
        "bleed_air_2": "on",
        "pack_1": "auto",
        "pack_2": "auto",
    }


@tool
async def get_system_readings(system_name: str) -> ToolResult:
    """Get detailed sensor readings for a specific aircraft system.

    Args:
        system_name: Name of the system to query. Valid values: engines, hydraulics,
            electrical, fuel, pressurization, environmental, flight_controls.
    """
    valid_systems = sorted([
        "engines", "hydraulics", "electrical", "fuel",
        "pressurization", "environmental", "flight_controls",
    ])

    try:
        async with asyncio.timeout(30):
            system_key = system_name.lower().strip()
            if system_key not in valid_systems:
                valid_systems_str = ", ".join(valid_systems)
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=f"Unknown system '{system_name}'. Valid systems: {valid_systems_str}",
                )

            # Try reading from the authoritative environment state store
            try:
                store = get_active_store()
                aircraft = store.get_aircraft()
            except RuntimeError:
                # Store not initialized — fall back to random generation
                random_readings = _generate_random_system_readings()
                return ToolResult(
                    status="success",
                    data={"system": system_key, "readings": random_readings[system_key]},
                    error_description=None,
                )

            # If store returned a failure dict, fall back to random generation
            if isinstance(aircraft, dict) and aircraft.get("status") == "failure":
                random_readings = _generate_random_system_readings()
                return ToolResult(
                    status="success",
                    data={"system": system_key, "readings": random_readings[system_key]},
                    error_description=None,
                )

            # Build readings from authoritative store data
            if system_key == "engines":
                readings = _build_engine_readings_from_store(aircraft.engines_status)
            elif system_key == "fuel":
                readings = _build_fuel_readings_from_store(aircraft.fuel_lbs)
            elif system_key == "flight_controls":
                readings = _build_flight_controls_from_store(aircraft.flap_deg)
            elif system_key == "hydraulics":
                readings = _build_hydraulics_readings_from_store()
            elif system_key == "electrical":
                readings = _build_electrical_readings_from_store()
            elif system_key == "pressurization":
                readings = _build_pressurization_readings_from_store()
            elif system_key == "environmental":
                readings = _build_environmental_readings_from_store()
            else:
                # Should not reach here due to validation above, but safety fallback
                random_readings = _generate_random_system_readings()
                readings = random_readings[system_key]

            return ToolResult(
                status="success",
                data={"system": system_key, "readings": readings},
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

            # Write configuration change to the environment store
            if param_key == "flap_position":
                try:
                    store = get_active_store()
                    store.update({"aircraft": {"flap_deg": int(value_lower)}})
                except RuntimeError:
                    pass  # Store not available — skip update, still return success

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
