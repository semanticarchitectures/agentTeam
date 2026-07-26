"""Message logger providing observability into agent communications and tool usage.

Implements the MessageLogger observer that:
- Logs all AgentMessages and tool invocations with sequential indices and timestamps
- Truncates fields exceeding 10,000 characters
- Writes a complete JSON log file on flush()
- Displays formatted Rich console output within 1 second of dispatch
- Handles logging failures gracefully without crashing the simulation
"""

from __future__ import annotations

import json
import logging
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from core.models import AgentMessage, LogEntry

logger = logging.getLogger(__name__)

# Maximum field length before truncation
MAX_FIELD_LENGTH: int = 10_000
TRUNCATION_INDICATOR: str = "... [TRUNCATED]"


def _truncate(value: str) -> str:
    """Truncate a string to MAX_FIELD_LENGTH, appending an indicator if truncated.

    Args:
        value: The string to potentially truncate.

    Returns:
        The original string if within limits, or a truncated version with indicator.
    """
    if len(value) <= MAX_FIELD_LENGTH:
        return value
    return value[:MAX_FIELD_LENGTH] + TRUNCATION_INDICATOR


def _now_iso() -> str:
    """Return the current UTC time as an ISO 8601 string with millisecond precision."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class MessageLogger:
    """Observer that logs agent messages and tool invocations.

    Subscribes to the MessageBus as an observer and provides:
    - Chronological log entries with sequential index and ISO 8601 timestamps
    - Rich console output distinguishing sender, recipients, priority, and body
    - JSON log file output via flush()
    - Graceful error handling that never crashes the simulation

    Usage:
        logger = MessageLogger(console=Console())
        bus.subscribe(logger.on_message)
        # ... simulation runs ...
        await logger.flush(Path("simulation_log.json"))
    """

    def __init__(self, console: Console | None = None) -> None:
        """Initialize the MessageLogger.

        Args:
            console: Rich Console instance for formatted output.
                     Defaults to a new Console() if not provided.
        """
        self._console = console or Console()
        self._log_entries: list[LogEntry] = []
        self._index: int = 0

    @property
    def log_entries(self) -> list[LogEntry]:
        """Access the list of recorded log entries."""
        return self._log_entries

    def _next_index(self) -> int:
        """Return the next sequential index and increment the counter."""
        idx = self._index
        self._index += 1
        return idx

    async def on_message(self, msg: AgentMessage) -> None:
        """Observer callback for AgentMessage dispatch events.

        Records a log entry and displays formatted Rich console output.
        Failures are caught and warned on console without crashing.

        Args:
            msg: The dispatched AgentMessage.
        """
        try:
            timestamp = _now_iso()
            index = self._next_index()

            # Build data payload with truncation
            data = {
                "from": _truncate(msg.from_callsign),
                "to": _truncate(msg.to),
                "body": _truncate(msg.body),
                "priority": msg.priority.value if hasattr(msg.priority, "value") else str(msg.priority),
            }

            entry = LogEntry(
                index=index,
                timestamp=timestamp,
                entry_type="message",
                data=data,
            )
            self._log_entries.append(entry)

            # Rich console output
            self._render_message(msg, index, timestamp)

        except Exception as exc:
            self._warn_logging_failure("on_message", exc)

    async def on_tool_invocation(
        self,
        agent_callsign: str,
        tool_name: str,
        input_params: dict[str, Any],
        output_result: Any,
    ) -> None:
        """Observer callback for tool invocation events.

        Records a log entry for the tool usage with truncation applied
        to all string fields.

        Args:
            agent_callsign: Callsign of the agent that invoked the tool.
            tool_name: Name of the tool that was invoked.
            input_params: Input parameters passed to the tool.
            output_result: Result returned by the tool.
        """
        try:
            timestamp = _now_iso()
            index = self._next_index()

            # Serialize inputs/outputs to string for truncation check
            input_str = json.dumps(input_params, default=str)
            output_str = json.dumps(output_result, default=str)

            data = {
                "agent": _truncate(agent_callsign),
                "tool": _truncate(tool_name),
                "input": _truncate(input_str),
                "output": _truncate(output_str),
            }

            entry = LogEntry(
                index=index,
                timestamp=timestamp,
                entry_type="tool_invocation",
                data=data,
            )
            self._log_entries.append(entry)

            # Rich console output for tool invocations
            self._render_tool_invocation(agent_callsign, tool_name, index, timestamp)

        except Exception as exc:
            self._warn_logging_failure("on_tool_invocation", exc)

    async def flush(self, path: Path) -> None:
        """Write the complete JSON log file containing all recorded entries.

        Each entry is serialized as a dict with index, timestamp, entry_type,
        and data fields.

        Args:
            path: File path for the JSON output.
        """
        try:
            entries_dicts = [
                {
                    "index": entry.index,
                    "timestamp": entry.timestamp,
                    "entry_type": entry.entry_type,
                    "data": entry.data,
                }
                for entry in self._log_entries
            ]

            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(entries_dicts, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

        except Exception as exc:
            self._warn_logging_failure("flush", exc)

    def _render_message(self, msg: AgentMessage, index: int, timestamp: str) -> None:
        """Render a formatted Rich console panel for an AgentMessage.

        Distinguishes sender, recipients, priority, and body visually.

        Args:
            msg: The AgentMessage to display.
            index: Sequential log index.
            timestamp: ISO 8601 timestamp string.
        """
        try:
            # Choose style based on priority
            priority_styles = {
                "EMERGENCY": "bold red",
                "URGENT": "bold yellow",
                "ROUTINE": "green",
            }
            priority_val = msg.priority.value if hasattr(msg.priority, "value") else str(msg.priority)
            style = priority_styles.get(priority_val, "white")

            # Build display text
            header = Text()
            header.append(f"[{index}] ", style="dim")
            header.append(f"{msg.from_callsign}", style="bold cyan")
            header.append(" → ", style="dim")
            header.append(f"{msg.to}", style="bold magenta")
            header.append(f"  [{priority_val}]", style=style)

            # Truncate body for display (show first 200 chars on console)
            display_body = msg.body[:200]
            if len(msg.body) > 200:
                display_body += "..."

            body_text = Text(display_body)

            self._console.print(
                Panel(
                    body_text,
                    title=header,
                    subtitle=Text(timestamp, style="dim"),
                    border_style=style,
                    expand=False,
                )
            )
        except Exception as exc:
            self._warn_logging_failure("_render_message", exc)

    def _render_tool_invocation(
        self, agent_callsign: str, tool_name: str, index: int, timestamp: str
    ) -> None:
        """Render a compact Rich console line for a tool invocation.

        Args:
            agent_callsign: The invoking agent's callsign.
            tool_name: The tool that was called.
            index: Sequential log index.
            timestamp: ISO 8601 timestamp string.
        """
        try:
            text = Text()
            text.append(f"[{index}] ", style="dim")
            text.append("🔧 ", style="")
            text.append(f"{agent_callsign}", style="bold cyan")
            text.append(" invoked ", style="dim")
            text.append(f"{tool_name}", style="bold white")
            text.append(f"  {timestamp}", style="dim")
            self._console.print(text)
        except Exception as exc:
            self._warn_logging_failure("_render_tool_invocation", exc)

    def _warn_logging_failure(self, operation: str, exc: Exception) -> None:
        """Warn about a logging failure without raising.

        Ensures the simulation continues even if logging breaks.

        Args:
            operation: Name of the operation that failed.
            exc: The exception that was raised.
        """
        warning_msg = (
            f"MessageLogger: {operation} failed — {type(exc).__name__}: {exc}. "
            f"Simulation continues."
        )
        warnings.warn(warning_msg, RuntimeWarning, stacklevel=2)
        logger.warning(warning_msg)
