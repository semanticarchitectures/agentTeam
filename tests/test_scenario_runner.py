"""Unit tests for the ScenarioRunner."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import pytest
import yaml

from core.message_bus import MessageBus
from core.models import AgentMessage, Priority
from core.scenario_runner import ScenarioRunner, ScenarioValidationError


REGISTERED_CALLSIGNS = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}


def _write_scenario(tmp_path: Path, data: dict) -> Path:
    """Helper to write a scenario dict to a YAML file."""
    file_path = tmp_path / "test_scenario.yaml"
    with open(file_path, "w") as f:
        yaml.dump(data, f)
    return file_path


def _valid_scenario() -> dict:
    """Return a minimal valid scenario dict."""
    return {
        "name": "Test Scenario",
        "description": "A test scenario",
        "seconds_per_minute": 0.0,
        "phases": [
            {
                "name": "Phase 1",
                "number": 1,
                "events": [
                    {
                        "at_time": 0.0,
                        "inject_to": "COMMANDER",
                        "type": "agent_message",
                        "content": "Begin mission",
                    },
                    {
                        "at_time": 1.0,
                        "inject_to": "ALL",
                        "type": "agent_message",
                        "content": "Phase update",
                    },
                ],
            }
        ],
    }


class TestScenarioRunnerLoad:
    """Tests for ScenarioRunner.load()."""

    async def test_load_valid_scenario(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)

        assert runner.scenario is not None
        assert runner.scenario.name == "Test Scenario"
        assert runner.scenario.seconds_per_minute == 0.0
        assert len(runner.scenario.phases) == 1
        assert len(runner.scenario.phases[0].events) == 2

    async def test_load_invalid_yaml(self, tmp_path: Path) -> None:
        file_path = tmp_path / "bad.yaml"
        file_path.write_text("{ invalid yaml: [")

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="Invalid YAML"):
            await runner.load(file_path, REGISTERED_CALLSIGNS)

    async def test_load_nonexistent_file(self, tmp_path: Path) -> None:
        file_path = tmp_path / "nonexistent.yaml"

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="Cannot read file"):
            await runner.load(file_path, REGISTERED_CALLSIGNS)

    async def test_load_not_a_mapping(self, tmp_path: Path) -> None:
        file_path = tmp_path / "list.yaml"
        file_path.write_text("- item1\n- item2\n")

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="must be a YAML mapping"):
            await runner.load(file_path, REGISTERED_CALLSIGNS)


class TestScenarioValidation:
    """Tests for ScenarioRunner._validate()."""

    async def test_missing_name_key(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        del data["name"]
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="Missing required key: 'name'"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_missing_phases_key(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        del data["phases"]
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="Missing required key: 'phases'"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_seconds_per_minute_too_high(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        data["seconds_per_minute"] = 61.0
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="seconds_per_minute.*must be in"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_seconds_per_minute_negative(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        data["seconds_per_minute"] = -1.0
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="seconds_per_minute.*must be in"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_seconds_per_minute_boundary_zero(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        data["seconds_per_minute"] = 0.0
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario.seconds_per_minute == 0.0

    async def test_seconds_per_minute_boundary_sixty(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        data["seconds_per_minute"] = 60.0
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario.seconds_per_minute == 60.0

    async def test_unregistered_callsign(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        data["phases"][0]["events"][0]["inject_to"] = "UNKNOWN_AGENT"
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="unregistered callsign 'UNKNOWN_AGENT'"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_invalid_event_type(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        data["phases"][0]["events"][0]["type"] = "invalid_type"
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="invalid event type 'invalid_type'"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_non_ascending_at_time(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        data["phases"][0]["events"] = [
            {"at_time": 5.0, "inject_to": "COMMANDER", "type": "agent_message", "content": "A"},
            {"at_time": 3.0, "inject_to": "COMMANDER", "type": "agent_message", "content": "B"},
        ]
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        with pytest.raises(ScenarioValidationError, match="not in ascending order"):
            await runner.load(path, REGISTERED_CALLSIGNS)

    async def test_equal_at_time_allowed(self, tmp_path: Path) -> None:
        """Equal at_time values should be valid (ascending, not strictly ascending)."""
        data = _valid_scenario()
        data["phases"][0]["events"] = [
            {"at_time": 1.0, "inject_to": "COMMANDER", "type": "agent_message", "content": "A"},
            {"at_time": 1.0, "inject_to": "COPILOT", "type": "agent_message", "content": "B"},
        ]
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert len(runner.scenario.phases[0].events) == 2

    async def test_phase_transition_event_type_valid(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        data["phases"][0]["events"] = [
            {"at_time": 0.0, "inject_to": "ALL", "type": "phase_transition", "content": "Advance"},
        ]
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert runner.scenario.phases[0].events[0].type == "phase_transition"

    async def test_multiple_phases(self, tmp_path: Path) -> None:
        data = _valid_scenario()
        data["phases"].append(
            {
                "name": "Phase 2",
                "number": 2,
                "events": [
                    {"at_time": 0.0, "inject_to": "NAVIGATOR", "type": "agent_message", "content": "Navigate"},
                ],
            }
        )
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)
        assert len(runner.scenario.phases) == 2


class TestScenarioRunnerRunPhase:
    """Tests for ScenarioRunner.run_phase()."""

    async def test_run_phase_dispatches_messages(self, tmp_path: Path) -> None:
        """Events are dispatched as AgentMessages to the bus."""
        data = _valid_scenario()
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)

        bus = MessageBus()
        dispatched: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            dispatched.append(msg)

        bus.subscribe(observer)

        # Register a dummy agent for COMMANDER
        class DummyAgent:
            callsign = "COMMANDER"

            async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
                return []

        bus.register(DummyAgent())

        await runner.run_phase(runner.scenario.phases[0], bus)

        # Should have dispatched messages (at least the first event to COMMANDER)
        assert len(dispatched) >= 1
        assert dispatched[0].from_callsign == "SCENARIO"
        assert dispatched[0].body == "Begin mission"

    async def test_run_phase_no_delay_at_zero_scale(self, tmp_path: Path) -> None:
        """With seconds_per_minute=0.0, events fire with no delay."""
        data = _valid_scenario()
        data["seconds_per_minute"] = 0.0
        data["phases"][0]["events"] = [
            {"at_time": 0.0, "inject_to": "COMMANDER", "type": "agent_message", "content": "A"},
            {"at_time": 100.0, "inject_to": "COMMANDER", "type": "agent_message", "content": "B"},
        ]
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)

        bus = MessageBus()
        dispatched: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            dispatched.append(msg)

        bus.subscribe(observer)

        class DummyAgent:
            callsign = "COMMANDER"

            async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
                return []

        bus.register(DummyAgent())

        import time

        start = time.monotonic()
        await runner.run_phase(runner.scenario.phases[0], bus)
        elapsed = time.monotonic() - start

        # Should be nearly instant with zero time scale
        assert elapsed < 1.0
        assert len(dispatched) == 2

    async def test_run_phase_with_delay(self, tmp_path: Path) -> None:
        """With non-zero seconds_per_minute, events are delayed proportionally."""
        data = _valid_scenario()
        data["seconds_per_minute"] = 1.0  # 1 sim minute = 1 second
        data["phases"][0]["events"] = [
            {"at_time": 0.0, "inject_to": "COMMANDER", "type": "agent_message", "content": "A"},
            {"at_time": 0.1, "inject_to": "COMMANDER", "type": "agent_message", "content": "B"},
        ]
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)

        bus = MessageBus()

        class DummyAgent:
            callsign = "COMMANDER"

            async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
                return []

        bus.register(DummyAgent())

        import time

        start = time.monotonic()
        await runner.run_phase(runner.scenario.phases[0], bus)
        elapsed = time.monotonic() - start

        # 0.1 minutes * 1 second/minute = 0.1 seconds delay
        assert elapsed >= 0.08  # Allow some tolerance

    async def test_run_phase_without_load_raises(self) -> None:
        """Calling run_phase without loading a scenario raises RuntimeError."""
        runner = ScenarioRunner()
        bus = MessageBus()

        from core.models import ScenarioPhase, ScenarioEvent

        phase = ScenarioPhase(name="Test", number=1, events=[])

        with pytest.raises(RuntimeError, match="No scenario loaded"):
            await runner.run_phase(phase, bus)

    async def test_run_phase_event_priority(self, tmp_path: Path) -> None:
        """Events respect priority from the YAML file."""
        data = _valid_scenario()
        data["phases"][0]["events"] = [
            {
                "at_time": 0.0,
                "inject_to": "COMMANDER",
                "type": "agent_message",
                "content": "Emergency!",
                "priority": "EMERGENCY",
            },
        ]
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)

        bus = MessageBus()
        dispatched: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            dispatched.append(msg)

        bus.subscribe(observer)

        class DummyAgent:
            callsign = "COMMANDER"

            async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
                return []

        bus.register(DummyAgent())

        await runner.run_phase(runner.scenario.phases[0], bus)

        assert dispatched[0].priority == Priority.EMERGENCY

    async def test_run_phase_phase_transition_broadcasts(self, tmp_path: Path) -> None:
        """Phase transition events are broadcast to ALL agents."""
        data = _valid_scenario()
        data["phases"][0]["events"] = [
            {
                "at_time": 0.0,
                "inject_to": "COMMANDER",
                "type": "phase_transition",
                "content": "Transition to Phase 2",
            },
        ]
        path = _write_scenario(tmp_path, data)

        runner = ScenarioRunner()
        await runner.load(path, REGISTERED_CALLSIGNS)

        bus = MessageBus()
        dispatched: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            dispatched.append(msg)

        bus.subscribe(observer)

        # Register multiple dummy agents
        class DummyAgent:
            def __init__(self, cs: str):
                self.callsign = cs

            async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
                return []

        for cs in REGISTERED_CALLSIGNS:
            bus.register(DummyAgent(cs))

        await runner.run_phase(runner.scenario.phases[0], bus)

        # Phase transition should be sent to ALL
        assert dispatched[0].to == "ALL"
        assert dispatched[0].body == "Transition to Phase 2"


class TestScenarioValidationError:
    """Tests for ScenarioValidationError attributes."""

    def test_error_contains_file_path_and_element(self) -> None:
        err = ScenarioValidationError("/path/to/file.yaml", "bad callsign 'X'")
        assert err.file_path == "/path/to/file.yaml"
        assert err.element == "bad callsign 'X'"
        assert "/path/to/file.yaml" in str(err)
        assert "bad callsign 'X'" in str(err)
