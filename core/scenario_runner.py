"""Scenario runner for parsing and executing YAML mission scenarios."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from core.models import (
    AgentMessage,
    Priority,
    Scenario,
    ScenarioEvent,
    ScenarioPhase,
)

if TYPE_CHECKING:
    from core.message_bus import MessageBus


class ScenarioValidationError(Exception):
    """Raised when a scenario file fails validation.

    Attributes:
        file_path: Path to the invalid scenario file.
        element: Description of the specific invalid element.
    """

    def __init__(self, file_path: str | Path, element: str) -> None:
        self.file_path = str(file_path)
        self.element = element
        super().__init__(f"{self.file_path}: {element}")


# Supported event types in scenario YAML
_VALID_EVENT_TYPES = {"agent_message", "phase_transition"}


class ScenarioRunner:
    """Parses YAML scenario files and fires timed events into the MessageBus.

    The runner validates scenario structure before execution and delivers
    events at scaled time intervals according to the seconds_per_minute
    time-scale parameter.
    """

    def __init__(self) -> None:
        self.scenario: Scenario | None = None
        self._file_path: Path | None = None

    async def load(self, path: Path, registered_callsigns: set[str]) -> None:
        """Parse and validate a YAML scenario file.

        Args:
            path: Path to the YAML scenario file.
            registered_callsigns: Set of agent callsigns registered with the simulation.

        Raises:
            ScenarioValidationError: If the file is invalid YAML or fails validation.
        """
        self._file_path = path

        try:
            with open(path, "r") as f:
                raw = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ScenarioValidationError(path, f"Invalid YAML: {e}") from e
        except OSError as e:
            raise ScenarioValidationError(path, f"Cannot read file: {e}") from e

        if not isinstance(raw, dict):
            raise ScenarioValidationError(path, "Scenario file must be a YAML mapping")

        self._validate(raw, registered_callsigns)
        self.scenario = self._parse(raw)

    def _validate(self, raw: dict, registered_callsigns: set[str]) -> None:
        """Validate scenario structure before parsing into dataclasses.

        Checks:
            - Required top-level keys present (name, phases)
            - seconds_per_minute in [0.0, 60.0]
            - All referenced callsigns are registered
            - All event types are supported
            - at_time values are ascending within each phase

        Raises:
            ScenarioValidationError: On any validation failure.
        """
        path = self._file_path

        # Required top-level keys
        if "name" not in raw:
            raise ScenarioValidationError(path, "Missing required key: 'name'")
        if "phases" not in raw:
            raise ScenarioValidationError(path, "Missing required key: 'phases'")

        # Validate seconds_per_minute
        seconds_per_minute = raw.get("seconds_per_minute", 1.0)
        if not isinstance(seconds_per_minute, (int, float)):
            raise ScenarioValidationError(
                path,
                f"'seconds_per_minute' must be a number, got: {type(seconds_per_minute).__name__}",
            )
        if seconds_per_minute < 0.0 or seconds_per_minute > 60.0:
            raise ScenarioValidationError(
                path,
                f"'seconds_per_minute' must be in [0.0, 60.0], got: {seconds_per_minute}",
            )

        # Validate phases
        phases = raw["phases"]
        if not isinstance(phases, list):
            raise ScenarioValidationError(path, "'phases' must be a list")

        for phase_idx, phase in enumerate(phases):
            if not isinstance(phase, dict):
                raise ScenarioValidationError(
                    path, f"Phase {phase_idx + 1}: must be a mapping"
                )

            phase_name = phase.get("name", f"phase_{phase_idx + 1}")
            events = phase.get("events", [])

            if not isinstance(events, list):
                raise ScenarioValidationError(
                    path, f"Phase '{phase_name}': 'events' must be a list"
                )

            prev_at_time: float | None = None

            for event_idx, event in enumerate(events):
                if not isinstance(event, dict):
                    raise ScenarioValidationError(
                        path,
                        f"Phase '{phase_name}', event {event_idx + 1}: must be a mapping",
                    )

                # Validate event type
                event_type = event.get("type")
                if event_type not in _VALID_EVENT_TYPES:
                    raise ScenarioValidationError(
                        path,
                        f"Phase '{phase_name}', event {event_idx + 1}: "
                        f"invalid event type '{event_type}', "
                        f"must be one of {sorted(_VALID_EVENT_TYPES)}",
                    )

                # Validate inject_to callsign
                inject_to = event.get("inject_to", "")
                if event_type == "agent_message":
                    # For agent_message events, validate callsigns
                    targets = (
                        list(registered_callsigns)
                        if inject_to.strip().upper() == "ALL"
                        else [cs.strip() for cs in inject_to.split(",")]
                    )
                    for target in targets:
                        if target.strip().upper() == "ALL":
                            continue
                        if target not in registered_callsigns:
                            raise ScenarioValidationError(
                                path,
                                f"Phase '{phase_name}', event {event_idx + 1}: "
                                f"unregistered callsign '{target}'",
                            )

                # Validate at_time ascending
                at_time = event.get("at_time")
                if at_time is None:
                    raise ScenarioValidationError(
                        path,
                        f"Phase '{phase_name}', event {event_idx + 1}: "
                        f"missing required field 'at_time'",
                    )
                if not isinstance(at_time, (int, float)):
                    raise ScenarioValidationError(
                        path,
                        f"Phase '{phase_name}', event {event_idx + 1}: "
                        f"'at_time' must be a number, got: {type(at_time).__name__}",
                    )

                if prev_at_time is not None and at_time < prev_at_time:
                    raise ScenarioValidationError(
                        path,
                        f"Phase '{phase_name}', event {event_idx + 1}: "
                        f"'at_time' ({at_time}) is not in ascending order "
                        f"(previous was {prev_at_time})",
                    )
                prev_at_time = at_time

    def _parse(self, raw: dict) -> Scenario:
        """Parse validated raw YAML dict into Scenario dataclass hierarchy."""
        phases: list[ScenarioPhase] = []

        for phase_idx, phase_data in enumerate(raw["phases"]):
            events: list[ScenarioEvent] = []
            for event_data in phase_data.get("events", []):
                priority_str = event_data.get("priority", "ROUTINE").upper()
                try:
                    priority = Priority(priority_str)
                except ValueError:
                    priority = Priority.ROUTINE

                events.append(
                    ScenarioEvent(
                        at_time=float(event_data["at_time"]),
                        inject_to=event_data.get("inject_to", "ALL"),
                        type=event_data["type"],
                        content=event_data.get("content", ""),
                        priority=priority,
                    )
                )

            phases.append(
                ScenarioPhase(
                    name=phase_data.get("name", f"Phase {phase_idx + 1}"),
                    number=phase_data.get("number", phase_idx + 1),
                    events=events,
                    initial_conditions=phase_data.get("initial_conditions", {}),
                )
            )

        return Scenario(
            name=raw["name"],
            description=raw.get("description", ""),
            seconds_per_minute=float(raw.get("seconds_per_minute", 1.0)),
            phases=phases,
        )

    async def run_phase(self, phase: ScenarioPhase, bus: "MessageBus") -> None:
        """Execute a single scenario phase, firing events at scaled time intervals.

        Events are fired in at_time order. The time delay between events is
        calculated based on the scenario's seconds_per_minute time-scale:
        - 0.0 = no delay between events
        - 60.0 = real-time (1 simulated minute = 60 wall-clock seconds)
        - 1.0 = 60x speed (1 simulated minute = 1 wall-clock second)

        After each event is injected, waits for message delivery via the
        MessageBus before proceeding to the next event.

        Args:
            phase: The ScenarioPhase to execute.
            bus: The MessageBus to inject messages into.
        """
        if self.scenario is None:
            raise RuntimeError("No scenario loaded. Call load() first.")

        time_scale = self.scenario.seconds_per_minute
        prev_at_time: float = 0.0

        for event in phase.events:
            # Calculate delay based on time-scale
            if time_scale > 0.0:
                delta_minutes = event.at_time - prev_at_time
                delay_seconds = delta_minutes * time_scale
                if delay_seconds > 0.0:
                    await asyncio.sleep(delay_seconds)

            prev_at_time = event.at_time

            # Inject event into the message bus
            if event.type == "agent_message":
                msg = AgentMessage(
                    from_callsign="SCENARIO",
                    to=event.inject_to,
                    body=event.content,
                    priority=event.priority,
                )
                await bus.dispatch(msg)
            elif event.type == "phase_transition":
                # Phase transitions are dispatched as messages from SCENARIO
                msg = AgentMessage(
                    from_callsign="SCENARIO",
                    to="ALL",
                    body=event.content,
                    priority=event.priority,
                )
                await bus.dispatch(msg)
