"""Unit tests for the Orchestrator."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from core.message_bus import MessageBus
from core.models import (
    AgentMessage,
    Priority,
    ScenarioEvent,
    ScenarioPhase,
    Scenario,
    SimulationStats,
)
from core.orchestrator import Orchestrator, OrchestratorConfig, OrchestratorError


# --- Test helpers / fake agents ---


class FakeAgent:
    """Minimal agent implementation for testing orchestrator logic."""

    def __init__(self, callsign: str, *, degraded: bool = False) -> None:
        self.callsign = callsign
        self.degraded = degraded
        self.received_messages: list[AgentMessage] = []

    async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
        self.received_messages.append(msg)
        return []


class ReplyAgent(FakeAgent):
    """Agent that replies to messages with a fixed response."""

    def __init__(self, callsign: str, reply_to: str = "ALL") -> None:
        super().__init__(callsign)
        self.reply_to = reply_to

    async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
        self.received_messages.append(msg)
        return [
            AgentMessage(
                from_callsign=self.callsign,
                to=self.reply_to,
                body=f"ACK from {self.callsign}",
                priority=Priority.ROUTINE,
            )
        ]


def make_scenario_file(tmp_path: Path, content: str) -> Path:
    """Write a scenario YAML file and return its path."""
    scenario_file = tmp_path / "test_scenario.yaml"
    scenario_file.write_text(content)
    return scenario_file


MINIMAL_SCENARIO_YAML = """\
name: Test Scenario
description: A minimal test scenario
seconds_per_minute: 0.0
phases:
  - name: Phase One
    number: 1
    events:
      - at_time: 0.0
        inject_to: ALL
        type: agent_message
        content: "Test event injected"
        priority: ROUTINE
"""


# --- Tests ---


class TestOrchestratorInitialization:
    """Tests for agent registration and initialization."""

    @pytest.fixture
    def agents(self):
        return [
            FakeAgent("COMMANDER"),
            FakeAgent("COPILOT"),
            FakeAgent("NAVIGATOR"),
            FakeAgent("LOADMASTER"),
            FakeAgent("ATC"),
        ]

    @pytest.fixture
    def config(self, agents, tmp_path):
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        return OrchestratorConfig(
            agents=agents,
            scenario_path=scenario_file,
            phase_timeout=10.0,
        )

    async def test_registers_all_agents(self, config, agents):
        """Orchestrator registers all agents with the MessageBus."""
        orch = Orchestrator(config)
        await orch._initialize_agents()

        assert len(orch.agents) == 5
        for agent in agents:
            assert agent.callsign in orch.agents

    async def test_degraded_agent_halts_initialization(self, tmp_path):
        """If an agent is already degraded, initialization fails."""
        degraded = FakeAgent("COMMANDER", degraded=True)
        agents = [degraded, FakeAgent("COPILOT")]
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(agents=agents, scenario_path=scenario_file)

        orch = Orchestrator(config)
        with pytest.raises(OrchestratorError, match="COMMANDER"):
            await orch._initialize_agents()

    async def test_agent_order_preserved(self, config, agents):
        """Agent turn order matches registration order."""
        orch = Orchestrator(config)
        await orch._initialize_agents()

        expected_order = [a.callsign for a in agents]
        assert orch._agent_order == expected_order


class TestOrchestratorRun:
    """Tests for the full simulation run cycle."""

    @pytest.fixture
    def agents(self):
        return [
            FakeAgent("COMMANDER"),
            FakeAgent("COPILOT"),
            FakeAgent("NAVIGATOR"),
            FakeAgent("LOADMASTER"),
            FakeAgent("ATC"),
        ]

    @pytest.fixture
    def config(self, agents, tmp_path):
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        return OrchestratorConfig(
            agents=agents,
            scenario_path=scenario_file,
            phase_timeout=10.0,
        )

    async def test_run_produces_summary(self, config):
        """Full run() returns a SimulationSummary."""
        orch = Orchestrator(config)
        summary = await orch.run()

        assert summary is not None
        assert summary.stats.phases_completed == 1
        assert summary.duration_seconds > 0

    async def test_run_tracks_messages(self, config, agents):
        """Messages dispatched during run are tracked in stats."""
        orch = Orchestrator(config)
        summary = await orch.run()

        # At minimum, the phase-start message + scenario event message
        assert summary.stats.total_messages >= 1

    async def test_run_with_invalid_scenario_raises(self, agents, tmp_path):
        """Running with a bad scenario path raises OrchestratorError."""
        config = OrchestratorConfig(
            agents=agents,
            scenario_path=tmp_path / "nonexistent.yaml",
            phase_timeout=10.0,
        )
        orch = Orchestrator(config)
        with pytest.raises(OrchestratorError, match="Failed to load scenario"):
            await orch.run()


class TestPhaseExecution:
    """Tests for phase progression and timing."""

    @pytest.fixture
    def agents(self):
        return [
            FakeAgent("COMMANDER"),
            FakeAgent("COPILOT"),
            FakeAgent("NAVIGATOR"),
            FakeAgent("LOADMASTER"),
            FakeAgent("ATC"),
        ]

    async def test_phase_start_message_sent_to_all(self, agents, tmp_path):
        """Phase start sends a message to ALL agents."""
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=agents,
            scenario_path=scenario_file,
            phase_timeout=10.0,
        )

        orch = Orchestrator(config)
        await orch.run()

        # Each agent should have received the phase-start message
        for agent in agents:
            phase_msgs = [
                m for m in agent.received_messages if "PHASE 1" in m.body
            ]
            assert len(phase_msgs) >= 1, f"{agent.callsign} did not receive phase start"

    async def test_phase_timeout_advances(self, agents, tmp_path):
        """Phase that exceeds timeout is advanced with a warning."""
        # Scenario with an event far in the future (would never arrive at 0.0 time-scale)
        # But since time_scale is 0.0, events fire immediately.
        # Use a very short wall-clock timeout instead to test the timeout path.
        scenario_yaml = """\
name: Timeout Test
description: Test phase timeout
seconds_per_minute: 1.0
phases:
  - name: Long Phase
    number: 1
    events:
      - at_time: 0.0
        inject_to: ALL
        type: agent_message
        content: "Start"
        priority: ROUTINE
      - at_time: 500.0
        inject_to: ALL
        type: agent_message
        content: "This should timeout"
        priority: ROUTINE
"""
        scenario_file = make_scenario_file(tmp_path, scenario_yaml)
        config = OrchestratorConfig(
            agents=agents,
            scenario_path=scenario_file,
            phase_timeout=0.5,  # Very short timeout for testing
        )

        orch = Orchestrator(config)
        summary = await orch.run()

        # Phase should still complete (via timeout)
        assert summary.stats.phases_completed == 1


class TestEmergencyHandling:
    """Tests for emergency pause/resume behavior."""

    async def test_emergency_message_pauses_phase(self, tmp_path):
        """EMERGENCY priority message sets emergency_active flag."""
        agents = [
            FakeAgent("COMMANDER"),
            FakeAgent("COPILOT"),
        ]
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=agents,
            scenario_path=scenario_file,
            phase_timeout=10.0,
        )

        orch = Orchestrator(config)
        await orch._initialize_agents()

        # Simulate an emergency message
        emergency_msg = AgentMessage(
            from_callsign="ATC",
            to="ALL",
            body="TRAFFIC ALERT — immediate evasion required",
            priority=Priority.EMERGENCY,
        )
        await orch._message_observer(emergency_msg)

        assert orch._emergency_active is True

    async def test_commander_resolves_emergency(self, tmp_path):
        """COMMANDER message with 'EMERGENCY RESOLVED' clears flag."""
        agents = [
            FakeAgent("COMMANDER"),
            FakeAgent("COPILOT"),
        ]
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=agents,
            scenario_path=scenario_file,
            phase_timeout=10.0,
        )

        orch = Orchestrator(config)
        await orch._initialize_agents()

        # Trigger emergency
        orch._emergency_active = True

        # Commander resolves it
        resolve_msg = AgentMessage(
            from_callsign="COMMANDER",
            to="ALL",
            body="All clear. EMERGENCY RESOLVED. Resume normal operations.",
            priority=Priority.ROUTINE,
        )
        await orch._message_observer(resolve_msg)

        assert orch._emergency_active is False

    async def test_non_commander_cannot_resolve_emergency(self, tmp_path):
        """Only COMMANDER can resolve an emergency."""
        agents = [FakeAgent("COMMANDER"), FakeAgent("COPILOT")]
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=agents, scenario_path=scenario_file, phase_timeout=10.0,
        )

        orch = Orchestrator(config)
        await orch._initialize_agents()
        orch._emergency_active = True

        # COPILOT tries to resolve
        msg = AgentMessage(
            from_callsign="COPILOT",
            to="ALL",
            body="EMERGENCY RESOLVED",
            priority=Priority.ROUTINE,
        )
        await orch._message_observer(msg)

        assert orch._emergency_active is True


class TestObserverHooks:
    """Tests for observer callback registration and invocation."""

    async def test_phase_transition_observer_called(self, tmp_path):
        """Registered phase transition observers are called."""
        agents = [FakeAgent("COMMANDER"), FakeAgent("COPILOT")]
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=agents, scenario_path=scenario_file, phase_timeout=10.0,
        )

        transitions: list[tuple[str, int]] = []

        async def on_transition(name: str, number: int) -> None:
            transitions.append((name, number))

        orch = Orchestrator(config)
        orch.on_phase_transition(on_transition)
        await orch.run()

        assert len(transitions) == 1
        assert transitions[0] == ("Phase One", 1)

    async def test_message_observer_called(self, tmp_path):
        """Registered message observers receive dispatched messages."""
        agents = [FakeAgent("COMMANDER"), FakeAgent("COPILOT")]
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=agents, scenario_path=scenario_file, phase_timeout=10.0,
        )

        observed_messages: list[AgentMessage] = []

        async def on_msg(msg: AgentMessage) -> None:
            observed_messages.append(msg)

        orch = Orchestrator(config)
        orch.on_message(on_msg)
        await orch.run()

        assert len(observed_messages) >= 1

    async def test_turn_complete_observer_called(self, tmp_path):
        """Registered turn-complete observers are called for each agent turn."""
        agents = [FakeAgent("COMMANDER"), FakeAgent("COPILOT")]
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=agents, scenario_path=scenario_file, phase_timeout=10.0,
        )

        turns: list[str] = []

        async def on_turn(callsign: str) -> None:
            turns.append(callsign)

        orch = Orchestrator(config)
        orch.on_turn_complete(on_turn)
        await orch.run()

        # Should have at least one turn per agent
        assert "COMMANDER" in turns
        assert "COPILOT" in turns


class TestDegradedAgentExclusion:
    """Tests for excluding degraded agents from turn-taking."""

    async def test_degraded_agent_skipped_in_simulation_step(self, tmp_path):
        """A degraded agent does not get turns in simulation steps."""
        commander = FakeAgent("COMMANDER")
        copilot = FakeAgent("COPILOT")

        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=[commander, copilot],
            scenario_path=scenario_file,
            phase_timeout=10.0,
        )

        turns: list[str] = []

        async def on_turn(callsign: str) -> None:
            turns.append(callsign)

        orch = Orchestrator(config)
        orch.on_turn_complete(on_turn)
        await orch._initialize_agents()

        # Mark copilot as degraded
        copilot.degraded = True

        await orch._simulation_step()

        # Only COMMANDER should have had a turn
        assert "COMMANDER" in turns
        assert "COPILOT" not in turns


class TestStatsTracking:
    """Tests for simulation statistics collection."""

    async def test_messages_counted(self, tmp_path):
        """Total messages counter increments on dispatch."""
        agents = [FakeAgent("COMMANDER"), FakeAgent("COPILOT")]
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=agents, scenario_path=scenario_file, phase_timeout=10.0,
        )

        orch = Orchestrator(config)
        summary = await orch.run()

        assert summary.stats.total_messages >= 1

    async def test_per_agent_message_counts(self, tmp_path):
        """Per-agent message counts track who sent messages."""
        agents = [FakeAgent("COMMANDER"), FakeAgent("COPILOT")]
        scenario_file = make_scenario_file(tmp_path, MINIMAL_SCENARIO_YAML)
        config = OrchestratorConfig(
            agents=agents, scenario_path=scenario_file, phase_timeout=10.0,
        )

        orch = Orchestrator(config)
        summary = await orch.run()

        # ORCHESTRATOR sends the phase-start message, SCENARIO sends event
        assert "COMMANDER" in summary.stats.messages_per_agent
        assert "COPILOT" in summary.stats.messages_per_agent
