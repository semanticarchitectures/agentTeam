"""Unit tests for the refactored aircraft_systems.get_aircraft_status() tool.

Tests verify that the function reads from the EnvironmentStateStore when available,
falls back to random generation when the store is not initialized, and correctly
derives engine readings from the authoritative engines_status field.
"""

from __future__ import annotations

import asyncio

import core.compat  # noqa: F401 — patches asyncio.timeout for Python 3.9
import pytest

from core.environment import (
    AircraftState,
    EnvironmentStateStore,
    set_active_store,
)
from tools.aircraft_systems import get_aircraft_status


def _run(coro):
    """Helper to run an async function synchronously."""
    return asyncio.get_event_loop().run_until_complete(coro)


@pytest.fixture(autouse=True)
def reset_active_store():
    """Reset the active store after each test."""
    yield
    set_active_store(None)


def _create_initialized_store(
    engines_status: str = "running",
    fuel_lbs: int = 40000,
) -> EnvironmentStateStore:
    """Create and initialize a store with aircraft state."""
    store = EnvironmentStateStore()
    store.initialize({
        "weather": {
            "dz": {
                "wind_direction_deg": 270,
                "wind_speed_kt": 10,
                "gust_speed_kt": None,
                "visibility_sm": 7.0,
                "ceiling_ft": 5000,
                "temperature_celsius": 15.0,
                "altimeter_inhg": 29.92,
            }
        },
        "aircraft": {
            "altitude_ft": 24000,
            "airspeed_kias": 290,
            "heading_deg": 180,
            "fuel_lbs": fuel_lbs,
            "engines_status": engines_status,
            "configuration": "clean",
        },
        "winds_aloft": [
            {
                "altitude_ft": 24000,
                "wind_direction_deg": 280,
                "wind_speed_kt": 45,
            }
        ],
    })
    set_active_store(store)
    return store


class TestGetAircraftStatusFromStore:
    """Tests for get_aircraft_status reading from the store."""

    def test_returns_success_with_store_data(self):
        """When store is initialized, returns success status."""
        _create_initialized_store(engines_status="running", fuel_lbs=40000)
        result = _run(get_aircraft_status.ainvoke({}))
        assert result["status"] == "success"
        assert result["data"] is not None

    def test_engine_running_status(self):
        """Running engines produce 'operational' status with realistic readings."""
        _create_initialized_store(engines_status="running")
        result = _run(get_aircraft_status.ainvoke({}))
        data = result["data"]

        for i in range(1, 5):
            engine = data["engines"][f"engine_{i}"]
            assert engine["status"] == "operational"
            # RPM should be within ±2% of ~13820
            assert 13500 < engine["rpm"] < 14200
            assert engine["torque_psi"] > 1500
            assert engine["itt_celsius"] > 790
            assert engine["oil_pressure_psi"] > 50
            assert engine["oil_temp_celsius"] > 65

    def test_engine_off_status(self):
        """Engines off produces zero readings."""
        _create_initialized_store(engines_status="off")
        result = _run(get_aircraft_status.ainvoke({}))
        data = result["data"]

        for i in range(1, 5):
            engine = data["engines"][f"engine_{i}"]
            assert engine["status"] == "off"
            assert engine["rpm"] == 0
            assert engine["torque_psi"] == 0
            assert engine["itt_celsius"] == 0
            assert engine["oil_pressure_psi"] == 0
            assert engine["oil_temp_celsius"] == 0

    def test_engine_starting_status(self):
        """Starting engines produce partial readings."""
        _create_initialized_store(engines_status="starting")
        result = _run(get_aircraft_status.ainvoke({}))
        data = result["data"]

        for i in range(1, 5):
            engine = data["engines"][f"engine_{i}"]
            assert engine["status"] == "starting"
            # Starting RPM is ~40% of full RPM (~5528)
            assert 4500 < engine["rpm"] < 6500
            # Partial torque
            assert engine["torque_psi"] > 200
            assert engine["torque_psi"] < 500

    def test_fuel_from_store(self):
        """Fuel total and tank splits come from the store's fuel_lbs."""
        _create_initialized_store(engines_status="running", fuel_lbs=44000)
        result = _run(get_aircraft_status.ainvoke({}))
        fuel = result["data"]["fuel"]

        # Total should be within ±2% of 44000
        assert abs(fuel["total_lbs"] - 44000) < 44000 * 0.025
        # Each tank is ~11000 (44000/4), within ±2%
        for tank in ["tank_1_lbs", "tank_2_lbs", "tank_3_lbs", "tank_4_lbs"]:
            assert abs(fuel[tank] - 11000) < 11000 * 0.025
        assert fuel["crossfeed"] == "closed"

    def test_hydraulics_structure(self):
        """Hydraulics section has correct structure."""
        _create_initialized_store()
        result = _run(get_aircraft_status.ainvoke({}))
        hyd = result["data"]["hydraulics"]

        assert hyd["system_1"]["status"] == "operational"
        assert abs(hyd["system_1"]["pressure_psi"] - 3000) < 3000 * 0.025
        assert hyd["system_2"]["status"] == "operational"
        assert abs(hyd["system_2"]["pressure_psi"] - 2980) < 2980 * 0.025
        assert hyd["auxiliary"]["status"] == "standby"
        assert hyd["auxiliary"]["pressure_psi"] == 0

    def test_electrical_structure(self):
        """Electrical section has correct structure."""
        _create_initialized_store()
        result = _run(get_aircraft_status.ainvoke({}))
        elec = result["data"]["electrical"]

        assert elec["generator_1"]["status"] == "online"
        assert abs(elec["generator_1"]["voltage"] - 115.0) < 115.0 * 0.025
        assert elec["generator_1"]["frequency_hz"] == 400.0
        assert elec["battery"]["status"] == "charged"
        assert abs(elec["battery"]["voltage"] - 28.0) < 28.0 * 0.025

    def test_output_structure_preserved(self):
        """Output has exactly the expected top-level keys."""
        _create_initialized_store()
        result = _run(get_aircraft_status.ainvoke({}))
        data = result["data"]

        assert set(data.keys()) == {"engines", "hydraulics", "electrical", "fuel"}


class TestGetAircraftStatusFallback:
    """Tests for fallback behavior when store is not available."""

    def test_fallback_to_random_when_no_store(self):
        """When store is not initialized, falls back to random generation."""
        # Don't set any store — get_active_store() will raise RuntimeError
        result = _run(get_aircraft_status.ainvoke({}))
        assert result["status"] == "success"
        assert result["data"] is not None
        # Should still have expected structure
        assert "engines" in result["data"]
        assert "hydraulics" in result["data"]
        assert "electrical" in result["data"]
        assert "fuel" in result["data"]

    def test_failure_when_aircraft_not_loaded(self):
        """When store is initialized but aircraft state is missing, returns failure."""
        store = EnvironmentStateStore()
        # Initialize without aircraft data
        store.initialize({
            "weather": {
                "dz": {
                    "wind_direction_deg": 270,
                    "wind_speed_kt": 10,
                    "gust_speed_kt": None,
                    "visibility_sm": 7.0,
                    "ceiling_ft": 5000,
                    "temperature_celsius": 15.0,
                    "altimeter_inhg": 29.92,
                }
            },
        })
        set_active_store(store)

        result = _run(get_aircraft_status.ainvoke({}))
        assert result["status"] == "failure"
        assert result["error_description"] is not None
        assert "Aircraft" in result["error_description"] or "aircraft" in result["error_description"]


class TestNoiseWithinBounds:
    """Tests verifying noise is within ±2% tolerance."""

    def test_engine_rpm_noise_bounded(self):
        """Engine RPM noise stays within ±2% of base value."""
        _create_initialized_store(engines_status="running")
        # Run multiple times to check noise bounds
        for _ in range(20):
            result = _run(get_aircraft_status.ainvoke({}))
            rpm = result["data"]["engines"]["engine_1"]["rpm"]
            # Base is 13820, ±2% = [13543, 14096]
            assert 13540 <= rpm <= 14100, f"RPM {rpm} out of ±2% bounds of 13820"

    def test_fuel_noise_bounded(self):
        """Fuel readings noise stays within ±2% of authoritative value."""
        _create_initialized_store(engines_status="running", fuel_lbs=40000)
        for _ in range(20):
            result = _run(get_aircraft_status.ainvoke({}))
            total = result["data"]["fuel"]["total_lbs"]
            # Base is 40000, ±2% = [39200, 40800]
            assert 39200 <= total <= 40800, f"Fuel {total} out of ±2% bounds of 40000"
