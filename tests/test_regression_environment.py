"""Regression tests: scenario without environment sections still works.

Verifies backward compatibility — loading a scenario YAML with NO environment
sections should not raise errors, and all tools should still return valid data
with correct structure using defaults from core/defaults.py.

Requirements validated: 7.1, 7.2, 7.3, 7.4
"""

from __future__ import annotations

from pathlib import Path

import core.compat  # noqa: F401 — patches asyncio.timeout for Python 3.9
import pytest
import yaml

from core.defaults import (
    generate_default_aircraft,
    generate_default_weather,
    generate_default_winds_aloft,
)
from core.environment import (
    EnvironmentStateStore,
    set_active_store,
)
from core.scenario_runner import ScenarioRunner
from tools.aircraft_systems import get_aircraft_status
from tools.navigation import get_position
from tools.weather import get_dz_weather, get_weather_at_position, get_winds_aloft


# Registered callsigns required for scenario loading
REGISTERED_CALLSIGNS = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}


@pytest.fixture
def no_env_scenario_yaml(tmp_path: Path) -> Path:
    """Write a minimal scenario YAML with NO environment sections."""
    scenario = {
        "name": "Regression Test Mission",
        "description": "A scenario without any environment sections.",
        "seconds_per_minute": 0.0,
        "phases": [
            {
                "name": "Phase One",
                "number": 1,
                "events": [
                    {
                        "at_time": 0.0,
                        "inject_to": "ALL",
                        "type": "agent_message",
                        "content": "Begin regression test phase.",
                        "priority": "ROUTINE",
                    }
                ],
            },
            {
                "name": "Phase Two",
                "number": 2,
                "events": [
                    {
                        "at_time": 0.0,
                        "inject_to": "COMMANDER",
                        "type": "agent_message",
                        "content": "Phase two event.",
                        "priority": "ROUTINE",
                    }
                ],
            },
        ],
    }
    yaml_path = tmp_path / "no_env_scenario.yaml"
    yaml_path.write_text(yaml.dump(scenario, default_flow_style=False))
    return yaml_path


@pytest.fixture
def env_store_with_defaults():
    """Create an EnvironmentStateStore initialized with defaults from core/defaults.py."""
    store = EnvironmentStateStore()
    default_env = {
        "weather": generate_default_weather(),
        "aircraft": generate_default_aircraft(),
        "winds_aloft": generate_default_winds_aloft(),
    }
    store.initialize(default_env)
    set_active_store(store)
    return store


class TestScenarioWithoutEnvironmentLoads:
    """Verify a scenario YAML without environment sections loads without errors."""

    async def test_no_validation_error_on_load(self, no_env_scenario_yaml: Path):
        """Loading a scenario with no environment sections raises no errors.

        Validates: Requirements 7.2
        """
        runner = ScenarioRunner()
        # Should not raise any exception
        await runner.load(no_env_scenario_yaml, REGISTERED_CALLSIGNS)

        assert runner.scenario is not None
        assert runner.scenario.name == "Regression Test Mission"
        assert len(runner.scenario.phases) == 2

    async def test_phases_have_no_environment(self, no_env_scenario_yaml: Path):
        """Parsed phases have environment=None when not specified.

        Validates: Requirements 7.2
        """
        runner = ScenarioRunner()
        await runner.load(no_env_scenario_yaml, REGISTERED_CALLSIGNS)

        for phase in runner.scenario.phases:
            assert phase.environment is None


class TestToolsWithDefaults:
    """Verify tools return valid data with correct structure using default env state."""

    async def test_get_dz_weather_returns_success(self, env_store_with_defaults):
        """get_dz_weather returns success with proper fields from defaults.

        Validates: Requirements 7.1, 7.3, 7.4
        """
        result = await get_dz_weather.ainvoke({})

        assert result["status"] == "success"
        assert result["data"] is not None

        data = result["data"]
        # Verify structural fields exist (Req 7.4)
        assert "drop_zone" in data
        assert "location" in data
        assert "surface_wind" in data
        assert "visibility_statute_miles" in data
        assert "ceiling_ft_agl" in data
        assert "temperature_celsius" in data
        assert "dewpoint_celsius" in data
        assert "altimeter_inhg" in data
        assert "precipitation" in data
        assert "hazards" in data
        assert "airdrop_weather_assessment" in data

        # Verify surface_wind sub-structure
        assert "direction_deg" in data["surface_wind"]
        assert "speed_kts" in data["surface_wind"]
        assert "gust_kts" in data["surface_wind"]

        # Verify assessment sub-structure
        assessment = data["airdrop_weather_assessment"]
        assert "recommendation" in assessment
        assert "surface_winds_acceptable" in assessment
        assert "visibility_acceptable" in assessment
        assert "ceiling_acceptable" in assessment

        # Default DZ wind is 10 kt (< 13 kt threshold) → GO
        assert assessment["recommendation"] == "GO"
        assert assessment["surface_winds_acceptable"] is True

    async def test_get_aircraft_status_returns_success_engines_off(
        self, env_store_with_defaults
    ):
        """get_aircraft_status returns success with engines off from default state.

        Validates: Requirements 7.1, 7.3, 7.4
        """
        result = await get_aircraft_status.ainvoke({})

        assert result["status"] == "success"
        assert result["data"] is not None

        data = result["data"]
        # Verify top-level structure (Req 7.4)
        assert "engines" in data
        assert "hydraulics" in data
        assert "electrical" in data
        assert "fuel" in data

        # Verify all 4 engines are "off" (default aircraft is parked)
        for i in range(1, 5):
            engine = data["engines"][f"engine_{i}"]
            assert engine["status"] == "off"
            assert engine["rpm"] == 0
            assert engine["torque_psi"] == 0
            assert engine["itt_celsius"] == 0

        # Verify fuel structure
        assert "total_lbs" in data["fuel"]
        assert "tank_1_lbs" in data["fuel"]
        assert "flow_rate_lbs_hr" in data["fuel"]
        assert "crossfeed" in data["fuel"]

    async def test_get_weather_at_position_returns_success(self, env_store_with_defaults):
        """get_weather_at_position returns success with correct structure.

        Validates: Requirements 7.1, 7.3, 7.4
        """
        result = await get_weather_at_position.ainvoke(
            {"latitude": 34.5, "longitude": 69.1}
        )

        assert result["status"] == "success"
        assert result["data"] is not None

        data = result["data"]
        # Verify structural fields (Req 7.4)
        assert "position" in data
        assert "latitude" in data["position"]
        assert "longitude" in data["position"]
        assert "temperature_celsius" in data
        assert "dewpoint_celsius" in data
        assert "wind" in data
        assert "direction_deg" in data["wind"]
        assert "speed_kts" in data["wind"]
        assert "gust_kts" in data["wind"]
        assert "visibility_statute_miles" in data
        assert "clouds" in data
        assert "precipitation" in data
        assert "altimeter_inhg" in data
        assert "flight_conditions" in data

    async def test_get_winds_aloft_returns_success(self, env_store_with_defaults):
        """get_winds_aloft returns success with correct structure.

        Validates: Requirements 7.1, 7.3, 7.4
        """
        result = await get_winds_aloft.ainvoke({"altitude_ft": 10000})

        assert result["status"] == "success"
        assert result["data"] is not None

        data = result["data"]
        # Verify structural fields (Req 7.4)
        assert "altitude_ft" in data
        assert data["altitude_ft"] == 10000
        assert "wind" in data
        assert "direction_deg" in data["wind"]
        assert "speed_kts" in data["wind"]
        assert "temperature_celsius" in data
        assert "turbulence" in data
        assert "icing" in data
        assert "freezing_level_ft" in data
        assert "density_altitude_ft" in data
        assert "pressure_altitude_ft" in data

        # Wind speed should be close to default value of 35 kt at 10000 ft
        assert abs(data["wind"]["speed_kts"] - 35) <= 2

    async def test_get_position_returns_success(self, env_store_with_defaults):
        """get_position returns success with correct structure.

        Validates: Requirements 7.1, 7.3, 7.4
        """
        result = await get_position.ainvoke({})

        assert result["status"] == "success"
        assert result["data"] is not None

        data = result["data"]
        # Verify structural fields (Req 7.4)
        assert "latitude" in data
        assert "longitude" in data
        assert "altitude_ft_msl" in data
        assert "altitude_ft_agl" in data
        assert "groundspeed_knots" in data
        assert "true_airspeed_knots" in data
        assert "track_deg" in data
        assert "heading_deg" in data
        assert "vertical_speed_fpm" in data
        assert "navigation_source" in data
        assert "gps_satellites" in data
        assert "position_accuracy_m" in data

        # Default aircraft is at altitude 0, airspeed 0 — position should reflect that
        assert data["altitude_ft_msl"] <= 50  # near ground level with noise
