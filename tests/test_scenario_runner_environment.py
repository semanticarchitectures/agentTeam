"""Unit tests for ScenarioRunner environment validation (task 5.1)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from core.scenario_runner import ScenarioRunner, ScenarioValidationError


REGISTERED_CALLSIGNS = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}


def _write_scenario(tmp_path: Path, data: dict) -> Path:
    """Helper to write a scenario dict to a YAML file."""
    file_path = tmp_path / "test_scenario.yaml"
    with open(file_path, "w") as f:
        yaml.dump(data, f)
    return file_path


def _minimal_weather() -> dict:
    """Return a minimal valid weather location dict."""
    return {
        "wind_direction_deg": 270,
        "wind_speed_kt": 12,
        "ceiling_ft": 3000,
        "visibility_sm": 7.0,
    }


def _valid_scenario_with_environment() -> dict:
    """Return a valid scenario with environment section."""
    return {
        "name": "Test Scenario",
        "description": "A test scenario with environment",
        "seconds_per_minute": 0.0,
        "phases": [
            {
                "name": "Phase 1",
                "number": 1,
                "environment": {
                    "weather": {
                        "dz": _minimal_weather(),
                    },
                },
                "events": [
                    {
                        "at_time": 0.0,
                        "inject_to": "COMMANDER",
                        "type": "agent_message",
                        "content": "Begin mission",
                    },
                ],
            }
        ],
    }


class TestEnvironmentValidationAcceptsValid:
    """Tests that valid environment sections are accepted."""

    async def test_phase_without_environment_accepted(self, tmp_path: Path) -> None:
        """Phases without environment section are valid (Req 6.5)."""
        data = {
            "name": "Test",
            "phases": [
                {
                    "name": "Phase 1",
                    "events": [
                        {"at_time": 0.0, "inject_to": "COMMANDER", "type": "agent_message", "content": "Go"},
                    ],
                }
            ],
        }
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario is not None

    async def test_valid_weather_minimal(self, tmp_path: Path) -> None:
        """Valid weather with only required fields passes."""
        data = _valid_scenario_with_environment()
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario.phases[0].environment is not None

    async def test_valid_weather_all_locations(self, tmp_path: Path) -> None:
        """Weather with all three locations (dz, enroute, home_base) passes."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"] = {
            "dz": _minimal_weather(),
            "enroute": _minimal_weather(),
            "home_base": _minimal_weather(),
        }
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario is not None

    async def test_valid_weather_with_optional_fields(self, tmp_path: Path) -> None:
        """Weather with optional fields passes."""
        data = _valid_scenario_with_environment()
        weather = _minimal_weather()
        weather["gust_speed_kt"] = 18
        weather["temperature_celsius"] = 22.0
        weather["altimeter_inhg"] = 29.92
        weather["precipitation"] = "none"
        weather["hazards"] = ["turbulence"]
        data["phases"][0]["environment"]["weather"]["dz"] = weather
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario is not None

    async def test_valid_winds_aloft(self, tmp_path: Path) -> None:
        """Valid winds_aloft list passes."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["winds_aloft"] = [
            {"altitude_ft": 5000, "wind_direction_deg": 260, "wind_speed_kt": 20},
            {"altitude_ft": 10000, "wind_direction_deg": 270, "wind_speed_kt": 30},
        ]
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario is not None

    async def test_valid_aircraft(self, tmp_path: Path) -> None:
        """Valid aircraft section passes."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["aircraft"] = {
            "altitude_ft": 0,
            "airspeed_kias": 0,
            "heading_deg": 240,
            "fuel_lbs": 45000,
            "engines_status": "off",
            "configuration": "parked",
        }
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario is not None

    async def test_valid_full_environment(self, tmp_path: Path) -> None:
        """Full environment with weather, aircraft, and winds_aloft passes."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"] = {
            "weather": {"dz": _minimal_weather(), "enroute": _minimal_weather()},
            "aircraft": {"altitude_ft": 24000, "fuel_lbs": 38000, "engines_status": "running", "configuration": "clean"},
            "winds_aloft": [
                {"altitude_ft": 24000, "wind_direction_deg": 280, "wind_speed_kt": 45},
            ],
        }
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario is not None

    async def test_second_phase_without_environment_valid(self, tmp_path: Path) -> None:
        """Second phase without environment is valid if first has weather."""
        data = _valid_scenario_with_environment()
        data["phases"].append({
            "name": "Phase 2",
            "number": 2,
            "events": [
                {"at_time": 0.0, "inject_to": "ALL", "type": "agent_message", "content": "Phase 2"},
            ],
        })
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert len(runner.scenario.phases) == 2


class TestEnvironmentValidationRejectsInvalid:
    """Tests that invalid environment sections raise ScenarioValidationError."""

    async def test_unrecognized_top_level_key(self, tmp_path: Path) -> None:
        """Unrecognized top-level environment key raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["terrain"] = {"elevation": 500}
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="unrecognized environment key"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_weather_invalid_location(self, tmp_path: Path) -> None:
        """Unrecognized weather location raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"]["airport"] = _minimal_weather()
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="unrecognized weather location"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_weather_missing_required_field(self, tmp_path: Path) -> None:
        """Missing required weather field raises error."""
        data = _valid_scenario_with_environment()
        del data["phases"][0]["environment"]["weather"]["dz"]["wind_speed_kt"]
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="missing required field"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_weather_wrong_type_for_wind_direction(self, tmp_path: Path) -> None:
        """Wrong type for wind_direction_deg raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"]["dz"]["wind_direction_deg"] = "north"
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="expected type int.*got str"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_weather_out_of_range_wind_direction(self, tmp_path: Path) -> None:
        """Out-of-range wind_direction_deg raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"]["dz"]["wind_direction_deg"] = 361
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="out of range"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_weather_out_of_range_wind_speed(self, tmp_path: Path) -> None:
        """Wind speed above 199 raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"]["dz"]["wind_speed_kt"] = 200
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="out of range"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_weather_negative_visibility(self, tmp_path: Path) -> None:
        """Negative visibility raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"]["dz"]["visibility_sm"] = -1.0
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="out of range"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_winds_aloft_not_a_list(self, tmp_path: Path) -> None:
        """winds_aloft that is not a list raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["winds_aloft"] = {"altitude_ft": 5000}
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="must be a list"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_winds_aloft_empty_list(self, tmp_path: Path) -> None:
        """Empty winds_aloft list raises error (must be 1-20)."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["winds_aloft"] = []
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="must contain 1"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_winds_aloft_too_many_bands(self, tmp_path: Path) -> None:
        """More than 20 winds_aloft bands raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["winds_aloft"] = [
            {"altitude_ft": i * 3000, "wind_direction_deg": 270, "wind_speed_kt": 30}
            for i in range(21)
        ]
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="must contain 1"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_winds_aloft_missing_required_field(self, tmp_path: Path) -> None:
        """Missing required field in winds_aloft band raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["winds_aloft"] = [
            {"altitude_ft": 5000, "wind_direction_deg": 260},  # missing wind_speed_kt
        ]
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="missing required field"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_winds_aloft_out_of_range_altitude(self, tmp_path: Path) -> None:
        """Altitude above 60000 raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["winds_aloft"] = [
            {"altitude_ft": 70000, "wind_direction_deg": 270, "wind_speed_kt": 30},
        ]
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="out of range"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_aircraft_wrong_type(self, tmp_path: Path) -> None:
        """Wrong type for aircraft field raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["aircraft"] = {"fuel_lbs": "full"}
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="expected type int.*got str"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_aircraft_unrecognized_field(self, tmp_path: Path) -> None:
        """Unrecognized aircraft field raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["aircraft"] = {"weapons": "armed"}
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="unrecognized aircraft field"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_first_phase_missing_weather_when_env_exists(self, tmp_path: Path) -> None:
        """If any phase has environment, first phase must have weather (Req 2.7)."""
        data = {
            "name": "Test",
            "phases": [
                {
                    "name": "Phase 1",
                    "events": [
                        {"at_time": 0.0, "inject_to": "COMMANDER", "type": "agent_message", "content": "Go"},
                    ],
                },
                {
                    "name": "Phase 2",
                    "environment": {
                        "weather": {"dz": _minimal_weather()},
                    },
                    "events": [
                        {"at_time": 0.0, "inject_to": "COMMANDER", "type": "agent_message", "content": "Go"},
                    ],
                },
            ],
        }
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="first phase must have a weather"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_environment_not_a_mapping(self, tmp_path: Path) -> None:
        """Environment that is not a dict raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"] = "invalid"
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="must be a mapping"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_weather_not_a_mapping(self, tmp_path: Path) -> None:
        """Weather that is not a dict raises error."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"] = "clear"
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="must be a mapping"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_error_includes_phase_name(self, tmp_path: Path) -> None:
        """Error messages include the phase name for context."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["name"] = "Enroute"
        data["phases"][0]["environment"]["bad_key"] = {}
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="Enroute"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_error_includes_key_name_and_reason(self, tmp_path: Path) -> None:
        """Error messages include the offending key name and the reason for rejection."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["name"] = "DZ Approach"
        data["phases"][0]["environment"]["weather"]["dz"]["wind_speed_kt"] = "fast"
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError) as exc_info:
            await runner.load(path, REGISTERED_CALLSIGNS)
        msg = str(exc_info.value)
        # Phase name present
        assert "DZ Approach" in msg
        # Key name present
        assert "wind_speed_kt" in msg
        # Reason present (type mismatch info)
        assert "expected type" in msg and "got str" in msg

    async def test_gust_speed_null_accepted(self, tmp_path: Path) -> None:
        """gust_speed_kt of None (null in YAML) is valid."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"]["dz"]["gust_speed_kt"] = None
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario is not None

    async def test_boundary_values_accepted(self, tmp_path: Path) -> None:
        """Boundary values (0 and max) are accepted."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"]["dz"] = {
            "wind_direction_deg": 0,
            "wind_speed_kt": 0,
            "ceiling_ft": 0,
            "visibility_sm": 0,
        }
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario is not None

    async def test_max_boundary_values_accepted(self, tmp_path: Path) -> None:
        """Maximum boundary values are accepted."""
        data = _valid_scenario_with_environment()
        data["phases"][0]["environment"]["weather"]["dz"] = {
            "wind_direction_deg": 360,
            "wind_speed_kt": 199,
            "ceiling_ft": 99999,
            "visibility_sm": 50,
        }
        path = _write_scenario(tmp_path, data)
        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario is not None
