"""Core data models for the LangChain Airdrop Simulation."""

from __future__ import annotations

from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, TypedDict
from pathlib import Path


class Priority(str, Enum):
    """Message priority levels for inter-agent communication."""

    ROUTINE = "ROUTINE"
    URGENT = "URGENT"
    EMERGENCY = "EMERGENCY"


@dataclass
class AgentMessage:
    """A structured communication unit between agents.

    Attributes:
        from_callsign: Non-empty string matching a registered agent callsign.
        to: Recipient addressing — a single callsign, comma-separated list, or "ALL".
        body: Message content, 1–4096 characters.
        priority: Message priority level, defaults to ROUTINE.
        timestamp: UTC timestamp of message creation.
    """

    from_callsign: str
    to: str
    body: str
    priority: Priority = Priority.ROUTINE
    timestamp: datetime = field(default_factory=datetime.utcnow)


class ToolResult(TypedDict):
    """Structured result returned by all tool invocations.

    Attributes:
        status: Outcome of the tool call — "success", "failure", or "timeout".
        data: Domain payload on success; None otherwise.
        error_description: Human-readable error message on failure/timeout; None on success.
    """

    status: Literal["success", "failure", "timeout"]
    data: Any
    error_description: str | None


@dataclass
class LogEntry:
    """A single entry in the simulation's chronological log.

    Attributes:
        index: Sequential index for ordering.
        timestamp: ISO 8601 with milliseconds.
        entry_type: Category of the log entry.
        data: Entry-type-specific payload.
    """

    index: int
    timestamp: str
    entry_type: Literal["message", "tool_invocation", "phase_transition", "warning"]
    data: dict


@dataclass
class SimulationStats:
    """Aggregate statistics collected during a simulation run."""

    total_messages: int = 0
    total_tool_invocations: int = 0
    messages_per_agent: dict[str, int] = field(default_factory=dict)
    phases_completed: int = 0


@dataclass
class SimulationSummary:
    """Final summary produced when the simulation completes.

    Attributes:
        stats: Aggregate simulation statistics.
        log_file_path: Path to the JSON log file produced.
        duration_seconds: Wall-clock duration of the simulation.
    """

    stats: SimulationStats
    log_file_path: Path
    duration_seconds: float


# --- Scenario Data Models ---


@dataclass
class ScenarioEvent:
    """A single timed event within a scenario phase.

    Attributes:
        at_time: Simulated minutes elapsed within the phase; must be ascending within phase.
        inject_to: Target agent callsign or "ALL" for broadcast.
        type: Event type — "agent_message" or "phase_transition".
        content: Message body or phase directive content.
        priority: Priority level for the injected message.
    """

    at_time: float
    inject_to: str
    type: str
    content: str
    priority: Priority = Priority.ROUTINE


@dataclass
class ScenarioPhase:
    """A discrete phase within a mission scenario.

    Attributes:
        name: Human-readable phase name.
        number: Sequential phase number.
        events: Ordered list of timed events to inject during this phase.
        initial_conditions: Optional dict of starting parameters for the phase.
        environment: Optional dict of environment state for this phase.
    """

    name: str
    number: int
    events: list[ScenarioEvent]
    initial_conditions: dict = field(default_factory=dict)
    environment: dict | None = None


@dataclass
class Scenario:
    """A complete mission scenario parsed from YAML.

    Attributes:
        name: Scenario identifier.
        description: Human-readable description of the mission.
        seconds_per_minute: Time-scale factor (0.0–60.0); 0.0 = no delay, 60.0 = real-time.
        phases: Ordered list of mission phases.
    """

    name: str
    description: str
    seconds_per_minute: float
    phases: list[ScenarioPhase]
