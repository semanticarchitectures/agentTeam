"""Orchestrator for coordinating multi-agent simulation lifecycle.

The Orchestrator manages agent initialization, turn-taking, phase
progression, emergency handling, and simulation summary production.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from core.message_bus import MessageBus
from core.models import (
    AgentMessage,
    Priority,
    ScenarioPhase,
    SimulationStats,
    SimulationSummary,
)
from core.scenario_runner import ScenarioRunner
from core.environment import EnvironmentStateStore, set_active_store
from core.defaults import (
    generate_default_weather,
    generate_default_aircraft,
    generate_default_winds_aloft,
)

logger = logging.getLogger(__name__)


@dataclass
class OrchestratorConfig:
    """Configuration for the Orchestrator.

    Attributes:
        agents: List of agent instances to register.
        scenario_path: Path to the YAML scenario file.
        phase_timeout: Maximum simulated seconds per phase before forced advance.
        log_file_path: Path for the output JSON log file.
        turn_delay_seconds: Delay in seconds between agent turns to respect API rate limits.
            Set to 0.0 for no delay (fastest execution). Default is 1.0 second.
    """

    agents: list[Any]
    scenario_path: Path
    phase_timeout: float = 600.0
    log_file_path: Path = field(default_factory=lambda: Path("simulation_log.json"))
    turn_delay_seconds: float = 0.0


class OrchestratorError(Exception):
    """Raised when the orchestrator encounters a fatal error."""


class Orchestrator:
    """Coordinates agent lifecycle, turn-taking, and simulation flow.

    The Orchestrator:
    - Initializes and registers agents with the MessageBus
    - Loads and validates the scenario
    - Executes phases sequentially with round-robin turn-taking
    - Handles emergency state (pause/resume)
    - Tracks simulation statistics
    - Produces a SimulationSummary at completion
    - Exposes observer hooks for external monitoring
    """

    def __init__(self, config: OrchestratorConfig) -> None:
        self._config = config
        self._bus = MessageBus()
        self._runner = ScenarioRunner()
        self._agents: dict[str, Any] = {}
        self._agent_order: list[str] = []
        self._stats = SimulationStats()
        self._emergency_active: bool = False
        self._phase_events_complete: bool = False
        self._start_time: float = 0.0

        # Environment state store
        self._env_store = EnvironmentStateStore()
        set_active_store(self._env_store)

        # Observer callback hooks
        self._on_phase_transition: list[Callable[[str, int], Awaitable[None]]] = []
        self._on_message: list[Callable[[AgentMessage], Awaitable[None]]] = []
        self._on_turn_complete: list[Callable[[str], Awaitable[None]]] = []

    @property
    def bus(self) -> MessageBus:
        """Access the message bus (useful for external observer subscriptions)."""
        return self._bus

    @property
    def stats(self) -> SimulationStats:
        """Access current simulation statistics."""
        return self._stats

    @property
    def agents(self) -> dict[str, Any]:
        """Access registered agents by callsign."""
        return self._agents

    def on_phase_transition(
        self, callback: Callable[[str, int], Awaitable[None]]
    ) -> None:
        """Register a callback for phase transition events.

        Args:
            callback: Async callable receiving (phase_name, phase_number).
        """
        self._on_phase_transition.append(callback)

    def on_message(self, callback: Callable[[AgentMessage], Awaitable[None]]) -> None:
        """Register a callback for message dispatch events.

        Args:
            callback: Async callable receiving the dispatched AgentMessage.
        """
        self._on_message.append(callback)

    def on_turn_complete(self, callback: Callable[[str], Awaitable[None]]) -> None:
        """Register a callback for agent turn completion events.

        Args:
            callback: Async callable receiving the agent callsign.
        """
        self._on_turn_complete.append(callback)

    async def run(self) -> SimulationSummary:
        """Top-level async coroutine: initialize → load scenario → run phases → summarize.

        Returns:
            SimulationSummary with stats, log file path, and duration.

        Raises:
            OrchestratorError: If agent initialization fails or scenario cannot be loaded.
        """
        self._start_time = time.time()

        # Phase 1: Initialize agents
        await self._initialize_agents()

        # Phase 2: Load scenario
        await self._load_scenario()

        # Phase 3: Run all phases
        scenario = self._runner.scenario
        if scenario is None:
            raise OrchestratorError("Scenario not loaded")

        for phase in scenario.phases:
            await self._run_phase(phase)

        # Phase 4: Shutdown and summarize
        return await self._shutdown()

    async def _initialize_agents(self) -> None:
        """Register all agents with the MessageBus and confirm readiness.

        Raises:
            OrchestratorError: If any agent fails to initialize.
        """
        for agent in self._config.agents:
            callsign = agent.callsign

            # Check if agent is already degraded (initialization failure)
            if hasattr(agent, "degraded") and agent.degraded:
                logger.error(
                    "Agent '%s' failed initialization (already degraded)", callsign
                )
                raise OrchestratorError(
                    f"Agent '{callsign}' failed to initialize: agent is in degraded state"
                )

            try:
                self._bus.register(agent)
                self._agents[callsign] = agent
                self._agent_order.append(callsign)
                self._stats.messages_per_agent[callsign] = 0
                logger.info("Registered agent '%s' — ready", callsign)
            except Exception as exc:
                logger.error(
                    "Agent '%s' failed to register: %s", callsign, exc
                )
                raise OrchestratorError(
                    f"Agent '{callsign}' failed to initialize: {exc}"
                ) from exc

        # Subscribe the orchestrator's message observer to the bus
        self._bus.subscribe(self._message_observer)

        logger.info(
            "All %d agents registered and ready: %s",
            len(self._agents),
            ", ".join(self._agent_order),
        )

    async def _load_scenario(self) -> None:
        """Load and validate the scenario file via ScenarioRunner.

        Raises:
            OrchestratorError: If scenario loading or validation fails.
        """
        registered_callsigns = set(self._agents.keys())

        try:
            await self._runner.load(self._config.scenario_path, registered_callsigns)
        except Exception as exc:
            raise OrchestratorError(
                f"Failed to load scenario '{self._config.scenario_path}': {exc}"
            ) from exc

        logger.info(
            "Scenario '%s' loaded: %d phases",
            self._runner.scenario.name,
            len(self._runner.scenario.phases),
        )

        # Initialize environment state store from first phase or defaults
        scenario = self._runner.scenario
        first_phase = scenario.phases[0] if scenario.phases else None
        if first_phase and first_phase.environment:
            self._env_store.initialize(first_phase.environment)
        else:
            # Use default values for backward compatibility
            default_env = {
                "weather": generate_default_weather(),
                "aircraft": generate_default_aircraft(),
                "winds_aloft": generate_default_winds_aloft(),
            }
            self._env_store.initialize(default_env)

        logger.info("Environment state store initialized")

    async def _run_phase(self, phase: ScenarioPhase) -> None:
        """Execute a single mission phase with round-robin turn-taking.

        Coordinates ScenarioRunner event injection with agent turns.
        Handles emergency pausing and phase timeout.

        Args:
            phase: The ScenarioPhase to execute.
        """
        logger.info(
            "Starting phase %d: '%s'", phase.number, phase.name
        )

        # Update environment state store for this phase (before agents act)
        if phase.environment is not None:
            self._env_store.update(phase.environment)
            logger.info(
                "Environment state updated for phase %d: '%s'",
                phase.number,
                phase.name,
            )

        # Notify phase transition observers
        for callback in self._on_phase_transition:
            try:
                await callback(phase.name, phase.number)
            except Exception:
                logger.exception("Phase transition observer error")

        # Send phase-start message to ALL agents
        phase_msg = AgentMessage(
            from_callsign="ORCHESTRATOR",
            to="ALL",
            body=f"PHASE {phase.number}: {phase.name} — Beginning phase execution.",
            priority=Priority.ROUTINE,
        )
        await self._bus.dispatch(phase_msg)

        # Run scenario events for this phase in a background task
        self._phase_events_complete = False
        events_task = asyncio.create_task(self._run_phase_events(phase))

        # Phase timeout tracking
        scenario = self._runner.scenario
        time_scale = scenario.seconds_per_minute if scenario else 1.0
        # Convert simulated seconds timeout to wall-clock seconds
        if time_scale > 0:
            wall_clock_timeout = self._config.phase_timeout * (time_scale / 60.0)
        else:
            # With no delay (time_scale=0), use a generous wall-clock timeout
            wall_clock_timeout = self._config.phase_timeout
        phase_start = time.time()

        # Run simulation steps until phase is complete
        while True:
            # Check phase timeout
            elapsed = time.time() - phase_start
            if elapsed > wall_clock_timeout:
                logger.warning(
                    "Phase '%s' timed out after %.1f seconds — advancing",
                    phase.name,
                    elapsed,
                )
                break

            # If emergency is active, wait before continuing
            if self._emergency_active:
                await asyncio.sleep(0.1)
                continue

            # Run one simulation step (round-robin turn)
            await self._simulation_step()

            # Check if phase is complete:
            # All events fired AND no pending messages
            if self._phase_events_complete and not self._has_pending_work():
                break

            # Small yield to allow event loop progress
            await asyncio.sleep(0.01)

        # Wait for the events task to finish if still running
        if not events_task.done():
            events_task.cancel()
            try:
                await events_task
            except asyncio.CancelledError:
                pass

        self._stats.phases_completed += 1
        logger.info(
            "Phase %d '%s' complete", phase.number, phase.name
        )

    async def _run_phase_events(self, phase: ScenarioPhase) -> None:
        """Run scenario events for a phase via ScenarioRunner.

        This runs in a background task so that simulation steps can
        proceed concurrently with timed event injection.
        """
        try:
            await self._runner.run_phase(phase, self._bus)
        except Exception:
            logger.exception("Error running phase events for '%s'", phase.name)
        finally:
            self._phase_events_complete = True

    async def _simulation_step(self) -> None:
        """Execute one round-robin pass: each active agent gets one turn.

        Degraded agents are excluded from turn-taking. Each agent processes
        any pending messages in its queue during its turn. A configurable
        delay is inserted between turns to respect API rate limits.
        """
        self._env_store.lock()
        try:
            turn_delay = self._config.turn_delay_seconds
            first_turn = True

            for callsign in self._agent_order:
                agent = self._agents.get(callsign)
                if agent is None:
                    continue

                # Skip degraded agents
                if hasattr(agent, "degraded") and agent.degraded:
                    continue

                # Insert delay between agent turns (not before the first)
                if turn_delay > 0 and not first_turn:
                    await asyncio.sleep(turn_delay)
                first_turn = False

                # Notify turn completion observers
                for callback in self._on_turn_complete:
                    try:
                        await callback(callsign)
                    except Exception:
                        logger.exception("Turn completion observer error for '%s'", callsign)
        finally:
            self._env_store.unlock()

    async def _message_observer(self, msg: AgentMessage) -> None:
        """Internal observer callback for tracking messages and handling emergencies.

        Registered with the MessageBus to:
        - Track message statistics
        - Detect EMERGENCY messages
        - Detect "EMERGENCY RESOLVED" from COMMANDER
        - Notify external message observers
        """
        # Track stats
        self._stats.total_messages += 1
        sender = msg.from_callsign
        if sender in self._stats.messages_per_agent:
            self._stats.messages_per_agent[sender] += 1

        # Emergency handling
        if msg.priority == Priority.EMERGENCY:
            if not self._emergency_active:
                self._emergency_active = True
                logger.warning(
                    "EMERGENCY declared by '%s' — pausing phase progression",
                    msg.from_callsign,
                )

        # Check for emergency resolution from commander
        if (
            msg.from_callsign == "COMMANDER"
            and "EMERGENCY RESOLVED" in msg.body.upper()
        ):
            if self._emergency_active:
                self._emergency_active = False
                logger.info("Emergency resolved by COMMANDER — resuming phase progression")

        # Notify external message observers
        for callback in self._on_message:
            try:
                await callback(msg)
            except Exception:
                logger.exception("Message observer callback error")

    def _has_pending_work(self) -> bool:
        """Check if there is any pending work in the message bus.

        Returns True if the bus dispatch depth > 0 (messages in flight).
        This is a heuristic; the bus processes messages synchronously
        within a dispatch call, so depth > 0 means we're mid-dispatch.
        """
        return self._bus._dispatch_depth > 0

    async def _shutdown(self) -> SimulationSummary:
        """Wait for in-flight messages and produce the SimulationSummary.

        Returns:
            SimulationSummary with final stats, log path, and duration.
        """
        # Allow any remaining async tasks to settle
        await asyncio.sleep(0.1)

        duration = time.time() - self._start_time

        summary = SimulationSummary(
            stats=self._stats,
            log_file_path=self._config.log_file_path,
            duration_seconds=duration,
        )

        logger.info(
            "Simulation complete — %d phases, %d messages, %.1fs",
            self._stats.phases_completed,
            self._stats.total_messages,
            duration,
        )

        return summary
