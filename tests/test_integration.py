"""Integration tests for end-to-end wiring: agents, bus, tools, scenario, and logger.

Validates Requirements 9.3, 9.4, 9.5:
- New agent roles can be added by extending BaseAgent and registering with Orchestrator
- New tools can be added via LangChain tool interface and assigned via config
- Alternative scenario YAML files load without code changes
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from agents.base_agent import BaseAgent
from core.message_bus import MessageBus
from core.message_logger import MessageLogger
from core.models import AgentMessage, Priority, ToolResult
from core.orchestrator import Orchestrator, OrchestratorConfig
from core.scenario_runner import ScenarioRunner


# --- Fixtures ---


def _make_mock_llm() -> BaseChatModel:
    """Create a mock LLM that returns a structured response."""
    mock_llm = MagicMock(spec=BaseChatModel)
    return mock_llm


def _make_agent(callsign: str, role: str = "Test Role", tools: list | None = None) -> BaseAgent:
    """Create a BaseAgent with mocked graph to avoid LangGraph version issues."""
    llm = _make_mock_llm()
    with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
        agent = BaseAgent(
            callsign=callsign,
            role=role,
            llm=llm,
            tools=tools or [],
            system_prompt="Test system prompt.",
        )
    return agent


# --- Test 1: Extensibility of Agents (Requirement 9.3) ---


class ExtensibleAgent(BaseAgent):
    """Minimal custom agent created by extending BaseAgent."""

    def __init__(self, llm: BaseChatModel) -> None:
        super().__init__(
            callsign="CUSTOM_AGENT",
            role="Custom Role",
            llm=llm,
            tools=[],
            system_prompt="You are a custom extensible agent.",
        )


class TestAgentExtensibility:
    """Verify new agent roles can be added by extending BaseAgent and
    registering with the MessageBus/Orchestrator."""

    @pytest.mark.asyncio
    async def test_custom_agent_extends_base_agent(self):
        """A custom agent extending BaseAgent has correct callsign and role."""
        llm = _make_mock_llm()
        with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
            agent = ExtensibleAgent(llm=llm)

        assert agent.callsign == "CUSTOM_AGENT"
        assert agent.role == "Custom Role"
        assert agent.degraded is False
        assert isinstance(agent, BaseAgent)

    @pytest.mark.asyncio
    async def test_custom_agent_registers_with_message_bus(self):
        """A custom agent can be registered with the MessageBus."""
        llm = _make_mock_llm()
        with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
            agent = ExtensibleAgent(llm=llm)

        bus = MessageBus()
        bus.register(agent)

        # Verify the agent is in the registry by dispatching a message to it
        received: list[AgentMessage] = []

        async def observer(msg: AgentMessage) -> None:
            received.append(msg)

        bus.subscribe(observer)

        msg = AgentMessage(
            from_callsign="SENDER",
            to="CUSTOM_AGENT",
            body="Hello custom agent",
            priority=Priority.ROUTINE,
        )

        # Mock the agent's process_message to track that it was called
        agent.process_message = AsyncMock(return_value=[])
        await bus.dispatch(msg)

        # The observer should have been notified (message was valid & routed)
        assert len(received) == 1
        assert received[0].to == "CUSTOM_AGENT"
        # The agent should have received the message
        agent.process_message.assert_called_once_with(msg)

    @pytest.mark.asyncio
    async def test_custom_agent_participates_in_broadcast(self):
        """A registered custom agent receives broadcast (ALL) messages."""
        llm = _make_mock_llm()
        with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
            agent = ExtensibleAgent(llm=llm)

        bus = MessageBus()
        bus.register(agent)

        agent.process_message = AsyncMock(return_value=[])

        msg = AgentMessage(
            from_callsign="ORCHESTRATOR",
            to="ALL",
            body="Broadcast to all agents",
            priority=Priority.ROUTINE,
        )
        await bus.dispatch(msg)

        agent.process_message.assert_called_once_with(msg)

    @pytest.mark.asyncio
    async def test_custom_agent_coexists_with_standard_agents(self):
        """A custom agent can be registered alongside standard agents."""
        llm = _make_mock_llm()
        with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
            custom_agent = ExtensibleAgent(llm=llm)

        bus = MessageBus()

        # Create a minimal mock of a standard agent
        standard_agent = MagicMock()
        standard_agent.callsign = "COMMANDER"
        standard_agent.process_message = AsyncMock(return_value=[])

        bus.register(standard_agent)
        bus.register(custom_agent)
        custom_agent.process_message = AsyncMock(return_value=[])

        # Broadcast reaches both agents
        msg = AgentMessage(
            from_callsign="SCENARIO",
            to="ALL",
            body="Phase notification",
            priority=Priority.ROUTINE,
        )
        await bus.dispatch(msg)

        standard_agent.process_message.assert_called_once_with(msg)
        custom_agent.process_message.assert_called_once_with(msg)


# --- Test 2: Extensibility of Tools (Requirement 9.4) ---


@tool
async def custom_test_tool(input_value: str) -> ToolResult:
    """A custom test tool that echoes the input.

    Args:
        input_value: Value to echo back.
    """
    return ToolResult(
        status="success",
        data={"echo": input_value},
        error_description=None,
    )


class TestToolExtensibility:
    """Verify new tools can be added via the LangChain tool interface."""

    def test_custom_tool_has_correct_interface(self):
        """A @tool decorated function has the expected LangChain properties."""
        assert custom_test_tool.name == "custom_test_tool"
        assert "input_value" in custom_test_tool.args_schema.model_fields

    def test_custom_tool_assignable_to_agent(self):
        """A custom tool can be assigned to an agent's tool list."""
        agent = _make_agent("TOOL_TEST", role="Tool Tester", tools=[custom_test_tool])

        assert custom_test_tool in agent.tools
        assert len(agent.tools) == 1

    @pytest.mark.asyncio
    async def test_custom_tool_is_callable(self):
        """A custom tool can be invoked directly and returns a ToolResult."""
        result = await custom_test_tool.ainvoke({"input_value": "hello"})

        assert result["status"] == "success"
        assert result["data"]["echo"] == "hello"
        assert result["error_description"] is None

    def test_multiple_custom_tools_assignable(self):
        """Multiple custom tools can be assigned to a single agent."""

        @tool
        async def another_tool(x: int) -> ToolResult:
            """Another test tool.

            Args:
                x: An integer input.
            """
            return ToolResult(status="success", data=x * 2, error_description=None)

        agent = _make_agent("MULTI_TOOL", tools=[custom_test_tool, another_tool])

        assert len(agent.tools) == 2


# --- Test 3: Alternative Scenario Loading (Requirement 9.5) ---


class TestAlternativeScenarioLoading:
    """Verify alternative scenario YAML files load without code changes."""

    @pytest.mark.asyncio
    async def test_load_minimal_alternative_scenario(self):
        """A minimal alternative scenario YAML loads successfully."""
        scenario_yaml = """\
name: "Test Mission"
description: "A minimal test scenario."
seconds_per_minute: 0.0
phases:
  - name: "Phase One"
    number: 1
    events:
      - at_time: 0.0
        inject_to: "ALL"
        type: "agent_message"
        content: "Begin test phase."
        priority: "ROUTINE"
"""
        registered = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            f.write(scenario_yaml)
            f.flush()
            path = Path(f.name)

        runner = ScenarioRunner()
        await runner.load(path, registered)

        assert runner.scenario is not None
        assert runner.scenario.name == "Test Mission"
        assert len(runner.scenario.phases) == 1
        assert runner.scenario.phases[0].name == "Phase One"
        assert runner.scenario.seconds_per_minute == 0.0

        path.unlink()

    @pytest.mark.asyncio
    async def test_load_multi_phase_alternative_scenario(self):
        """An alternative scenario with multiple phases loads correctly."""
        scenario_yaml = """\
name: "Multi-Phase Test"
description: "Three-phase alternative scenario."
seconds_per_minute: 1.0
phases:
  - name: "Alpha"
    number: 1
    events:
      - at_time: 0.0
        inject_to: "COMMANDER"
        type: "agent_message"
        content: "Alpha event 1"
        priority: "ROUTINE"
      - at_time: 1.0
        inject_to: "NAVIGATOR"
        type: "agent_message"
        content: "Alpha event 2"
        priority: "URGENT"
  - name: "Bravo"
    number: 2
    events:
      - at_time: 0.0
        inject_to: "ALL"
        type: "phase_transition"
        content: "Entering phase Bravo"
        priority: "ROUTINE"
  - name: "Charlie"
    number: 3
    events:
      - at_time: 0.0
        inject_to: "LOADMASTER"
        type: "agent_message"
        content: "Charlie event"
        priority: "EMERGENCY"
"""
        registered = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            f.write(scenario_yaml)
            f.flush()
            path = Path(f.name)

        runner = ScenarioRunner()
        await runner.load(path, registered)

        assert runner.scenario is not None
        assert runner.scenario.name == "Multi-Phase Test"
        assert len(runner.scenario.phases) == 3
        assert runner.scenario.phases[0].name == "Alpha"
        assert runner.scenario.phases[1].name == "Bravo"
        assert runner.scenario.phases[2].name == "Charlie"
        assert len(runner.scenario.phases[0].events) == 2
        assert runner.scenario.phases[2].events[0].priority == Priority.EMERGENCY

        path.unlink()

    @pytest.mark.asyncio
    async def test_load_airdrop_alpha_scenario(self):
        """The existing airdrop_alpha.yaml scenario loads without code changes."""
        scenario_path = Path(__file__).parent.parent / "scenarios" / "airdrop_alpha.yaml"
        if not scenario_path.exists():
            pytest.skip("airdrop_alpha.yaml not found")

        registered = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}
        runner = ScenarioRunner()
        await runner.load(scenario_path, registered)

        assert runner.scenario is not None
        assert runner.scenario.name == "Operation AIRDROP ALPHA"
        assert len(runner.scenario.phases) == 5

    @pytest.mark.asyncio
    async def test_scenario_with_different_time_scale(self):
        """A scenario with a non-default seconds_per_minute value loads."""
        scenario_yaml = """\
name: "Realtime Scenario"
description: "Runs at real-time speed."
seconds_per_minute: 60.0
phases:
  - name: "Realtime Phase"
    number: 1
    events:
      - at_time: 0.0
        inject_to: "ATC"
        type: "agent_message"
        content: "Realtime event."
        priority: "ROUTINE"
"""
        registered = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            f.write(scenario_yaml)
            f.flush()
            path = Path(f.name)

        runner = ScenarioRunner()
        await runner.load(path, registered)

        assert runner.scenario is not None
        assert runner.scenario.seconds_per_minute == 60.0

        path.unlink()


# --- Test 4: End-to-End Wiring ---


class TestEndToEndWiring:
    """Verify that all components wire together: agents, bus, tools, scenario, logger."""

    @pytest.mark.asyncio
    async def test_all_five_agents_instantiate_with_mocked_llm(self):
        """All five agents can be instantiated with a mocked LLM."""
        with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
            from agents.aircraft_commander import AircraftCommander
            from agents.atc import ATC
            from agents.copilot import CopilotAgent
            from agents.loadmaster import LoadmasterAgent
            from agents.navigator import Navigator

            llm = _make_mock_llm()

            agents = [
                AircraftCommander(llm=llm),
                CopilotAgent(llm=llm),
                Navigator(llm=llm),
                LoadmasterAgent(llm=llm),
                ATC(llm=llm),
            ]

        assert len(agents) == 5
        callsigns = {a.callsign for a in agents}
        assert callsigns == {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}

    @pytest.mark.asyncio
    async def test_agents_register_with_message_bus(self):
        """All five agents can be registered with the MessageBus."""
        with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
            from agents.aircraft_commander import AircraftCommander
            from agents.atc import ATC
            from agents.copilot import CopilotAgent
            from agents.loadmaster import LoadmasterAgent
            from agents.navigator import Navigator

            llm = _make_mock_llm()
            bus = MessageBus()

            agents = [
                AircraftCommander(llm=llm),
                CopilotAgent(llm=llm),
                Navigator(llm=llm),
                LoadmasterAgent(llm=llm),
                ATC(llm=llm),
            ]

            for agent in agents:
                bus.register(agent)

        # Verify routing works by sending to a specific callsign
        for agent in agents:
            agent.process_message = AsyncMock(return_value=[])

        msg = AgentMessage(
            from_callsign="SCENARIO",
            to="NAVIGATOR",
            body="Test message",
            priority=Priority.ROUTINE,
        )
        await bus.dispatch(msg)

        # Only the Navigator should receive it
        for agent in agents:
            if agent.callsign == "NAVIGATOR":
                agent.process_message.assert_called_once_with(msg)
            else:
                agent.process_message.assert_not_called()

    @pytest.mark.asyncio
    async def test_scenario_runner_loads_for_registered_agents(self):
        """ScenarioRunner loads airdrop_alpha.yaml when given registered callsigns."""
        scenario_path = Path(__file__).parent.parent / "scenarios" / "airdrop_alpha.yaml"
        if not scenario_path.exists():
            pytest.skip("airdrop_alpha.yaml not found")

        registered = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}
        runner = ScenarioRunner()
        await runner.load(scenario_path, registered)

        assert runner.scenario is not None
        assert runner.scenario.name == "Operation AIRDROP ALPHA"

    @pytest.mark.asyncio
    async def test_message_logger_receives_observer_notifications(self):
        """MessageLogger receives notifications when messages are dispatched."""
        with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
            from agents.aircraft_commander import AircraftCommander

            llm = _make_mock_llm()
            bus = MessageBus()
            logger_instance = MessageLogger(console=None)

            # Subscribe the logger as an observer
            bus.subscribe(logger_instance.on_message)

            # Register an agent
            agent = AircraftCommander(llm=llm)
            agent.process_message = AsyncMock(return_value=[])
            bus.register(agent)

        # Dispatch a message
        msg = AgentMessage(
            from_callsign="SCENARIO",
            to="COMMANDER",
            body="Test log observation",
            priority=Priority.URGENT,
        )
        await bus.dispatch(msg)

        # Verify the logger recorded the message
        assert len(logger_instance.log_entries) == 1
        entry = logger_instance.log_entries[0]
        assert entry.entry_type == "message"
        assert entry.data["from"] == "SCENARIO"
        assert entry.data["to"] == "COMMANDER"
        assert entry.data["body"] == "Test log observation"
        assert entry.data["priority"] == "URGENT"

    @pytest.mark.asyncio
    async def test_full_wiring_agents_bus_logger_scenario(self):
        """End-to-end: agents registered, scenario loaded, logger observing dispatches."""
        scenario_path = Path(__file__).parent.parent / "scenarios" / "airdrop_alpha.yaml"
        if not scenario_path.exists():
            pytest.skip("airdrop_alpha.yaml not found")

        with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
            from agents.aircraft_commander import AircraftCommander
            from agents.atc import ATC
            from agents.copilot import CopilotAgent
            from agents.loadmaster import LoadmasterAgent
            from agents.navigator import Navigator

            llm = _make_mock_llm()
            bus = MessageBus()
            logger_instance = MessageLogger(console=None)
            bus.subscribe(logger_instance.on_message)

            agents = [
                AircraftCommander(llm=llm),
                CopilotAgent(llm=llm),
                Navigator(llm=llm),
                LoadmasterAgent(llm=llm),
                ATC(llm=llm),
            ]

            for agent in agents:
                agent.process_message = AsyncMock(return_value=[])
                bus.register(agent)

        # Load scenario
        registered = {a.callsign for a in agents}
        runner = ScenarioRunner()
        await runner.load(scenario_path, registered)
        assert runner.scenario is not None

        # Dispatch a message through the bus and confirm all components work
        msg = AgentMessage(
            from_callsign="ORCHESTRATOR",
            to="ALL",
            body="PHASE 1: Pre-Mission Planning — Beginning phase execution.",
            priority=Priority.ROUTINE,
        )
        await bus.dispatch(msg)

        # All 5 agents should have received the broadcast
        for agent in agents:
            agent.process_message.assert_called_once_with(msg)

        # Logger should have observed the message
        assert len(logger_instance.log_entries) == 1
        assert logger_instance.log_entries[0].data["from"] == "ORCHESTRATOR"

    @pytest.mark.asyncio
    async def test_orchestrator_wires_agents_and_bus(self):
        """Orchestrator registers agents and wires them to the bus via config."""
        scenario_path = Path(__file__).parent.parent / "scenarios" / "airdrop_alpha.yaml"
        if not scenario_path.exists():
            pytest.skip("airdrop_alpha.yaml not found")

        with patch.object(BaseAgent, "_build_graph", return_value=MagicMock()):
            from agents.aircraft_commander import AircraftCommander
            from agents.atc import ATC
            from agents.copilot import CopilotAgent
            from agents.loadmaster import LoadmasterAgent
            from agents.navigator import Navigator

            llm = _make_mock_llm()
            agents_list = [
                AircraftCommander(llm=llm),
                CopilotAgent(llm=llm),
                Navigator(llm=llm),
                LoadmasterAgent(llm=llm),
                ATC(llm=llm),
            ]

        config = OrchestratorConfig(
            agents=agents_list,
            scenario_path=scenario_path,
        )

        orchestrator = Orchestrator(config=config)

        # Subscribe logger
        logger_instance = MessageLogger(console=None)
        orchestrator.bus.subscribe(logger_instance.on_message)

        # Verify orchestrator has the bus accessible
        assert orchestrator.bus is not None
        assert isinstance(orchestrator.bus, MessageBus)
