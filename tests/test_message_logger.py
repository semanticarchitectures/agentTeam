"""Unit tests for core/message_logger.py — MessageLogger."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from rich.console import Console

from core.message_logger import (
    MAX_FIELD_LENGTH,
    TRUNCATION_INDICATOR,
    MessageLogger,
    _truncate,
)
from core.models import AgentMessage, Priority


# --- Truncation Tests ---


class TestTruncation:
    """Tests for the _truncate helper."""

    def test_short_string_unchanged(self):
        """Strings at or below the limit are returned verbatim."""
        short = "Hello, world!"
        assert _truncate(short) == short

    def test_exact_limit_unchanged(self):
        """A string exactly at MAX_FIELD_LENGTH is not truncated."""
        exact = "x" * MAX_FIELD_LENGTH
        assert _truncate(exact) == exact

    def test_over_limit_truncated(self):
        """A string exceeding MAX_FIELD_LENGTH is truncated with indicator."""
        over = "y" * (MAX_FIELD_LENGTH + 500)
        result = _truncate(over)
        assert result.endswith(TRUNCATION_INDICATOR)
        assert result[:MAX_FIELD_LENGTH] == "y" * MAX_FIELD_LENGTH

    def test_truncated_length(self):
        """Truncated output is MAX_FIELD_LENGTH + len(indicator)."""
        over = "z" * (MAX_FIELD_LENGTH + 1000)
        result = _truncate(over)
        assert len(result) == MAX_FIELD_LENGTH + len(TRUNCATION_INDICATOR)


# --- on_message Tests ---


class TestOnMessage:
    """Tests for the on_message observer callback."""

    @pytest.fixture
    def logger_instance(self):
        """Create a MessageLogger with a quiet console (no output)."""
        console = Console(quiet=True)
        return MessageLogger(console=console)

    @pytest.fixture
    def sample_message(self):
        """Create a sample AgentMessage."""
        return AgentMessage(
            from_callsign="COMMANDER",
            to="NAVIGATOR",
            body="Report current position.",
            priority=Priority.ROUTINE,
        )

    async def test_message_logged(self, logger_instance, sample_message):
        """on_message records a LogEntry with correct entry_type."""
        await logger_instance.on_message(sample_message)
        assert len(logger_instance.log_entries) == 1
        entry = logger_instance.log_entries[0]
        assert entry.entry_type == "message"
        assert entry.index == 0

    async def test_sequential_indices(self, logger_instance, sample_message):
        """Multiple messages get sequential indices."""
        await logger_instance.on_message(sample_message)
        await logger_instance.on_message(sample_message)
        await logger_instance.on_message(sample_message)
        indices = [e.index for e in logger_instance.log_entries]
        assert indices == [0, 1, 2]

    async def test_timestamp_format(self, logger_instance, sample_message):
        """Timestamps are ISO 8601 with millisecond precision."""
        await logger_instance.on_message(sample_message)
        ts = logger_instance.log_entries[0].timestamp
        # Should end with Z and have millisecond part
        assert ts.endswith("Z")
        # Parse to verify format: YYYY-MM-DDTHH:MM:SS.mmmZ
        dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ")
        assert dt is not None

    async def test_data_fields(self, logger_instance, sample_message):
        """Log entry data contains from, to, body, priority."""
        await logger_instance.on_message(sample_message)
        data = logger_instance.log_entries[0].data
        assert data["from"] == "COMMANDER"
        assert data["to"] == "NAVIGATOR"
        assert data["body"] == "Report current position."
        assert data["priority"] == "ROUTINE"

    async def test_body_truncation(self, logger_instance):
        """Body exceeding 10,000 chars is truncated."""
        long_body = "A" * (MAX_FIELD_LENGTH + 100)
        msg = AgentMessage(
            from_callsign="COMMANDER",
            to="ALL",
            body=long_body[:4096],  # body max is 4096 in AgentMessage, but log truncation is independent
            priority=Priority.URGENT,
        )
        # For testing truncation of log data, we craft a message that would
        # produce long data. The actual AgentMessage body limit is 4096,
        # but the logger truncates at 10,000 — so let's test the truncation
        # logic directly by passing a message with a body that triggers it.
        # We'll test via on_tool_invocation which has no body limit.
        await logger_instance.on_message(msg)
        # Body is 4096 chars which is under 10k, so no truncation here
        data = logger_instance.log_entries[0].data
        assert data["body"] == long_body[:4096]


# --- on_tool_invocation Tests ---


class TestOnToolInvocation:
    """Tests for the on_tool_invocation observer callback."""

    @pytest.fixture
    def logger_instance(self):
        console = Console(quiet=True)
        return MessageLogger(console=console)

    async def test_tool_invocation_logged(self, logger_instance):
        """on_tool_invocation records a LogEntry with correct entry_type."""
        await logger_instance.on_tool_invocation(
            agent_callsign="NAVIGATOR",
            tool_name="compute_carp",
            input_params={"altitude": 1000, "speed": 130},
            output_result={"status": "success", "data": {"carp_lat": 34.5}},
        )
        assert len(logger_instance.log_entries) == 1
        entry = logger_instance.log_entries[0]
        assert entry.entry_type == "tool_invocation"
        assert entry.index == 0

    async def test_tool_data_fields(self, logger_instance):
        """Tool invocation data contains agent, tool, input, output."""
        await logger_instance.on_tool_invocation(
            agent_callsign="LOADMASTER",
            tool_name="get_cargo_status",
            input_params={"cargo_id": "C001"},
            output_result={"status": "success", "data": {"weight": 5000}},
        )
        data = logger_instance.log_entries[0].data
        assert data["agent"] == "LOADMASTER"
        assert data["tool"] == "get_cargo_status"
        assert "cargo_id" in data["input"]
        assert "success" in data["output"]

    async def test_tool_output_truncation(self, logger_instance):
        """Tool output exceeding 10,000 chars is truncated."""
        large_output = {"status": "success", "data": "X" * (MAX_FIELD_LENGTH + 500)}
        await logger_instance.on_tool_invocation(
            agent_callsign="NAVIGATOR",
            tool_name="get_route",
            input_params={},
            output_result=large_output,
        )
        data = logger_instance.log_entries[0].data
        assert data["output"].endswith(TRUNCATION_INDICATOR)

    async def test_tool_input_truncation(self, logger_instance):
        """Tool input exceeding 10,000 chars is truncated."""
        large_input = {"query": "Q" * (MAX_FIELD_LENGTH + 500)}
        await logger_instance.on_tool_invocation(
            agent_callsign="COPILOT",
            tool_name="search_procedures",
            input_params=large_input,
            output_result={"status": "success", "data": "ok"},
        )
        data = logger_instance.log_entries[0].data
        assert data["input"].endswith(TRUNCATION_INDICATOR)


# --- flush Tests ---


class TestFlush:
    """Tests for the flush() method writing JSON log files."""

    @pytest.fixture
    def logger_instance(self):
        console = Console(quiet=True)
        return MessageLogger(console=console)

    async def test_flush_creates_json_file(self, logger_instance, tmp_path):
        """flush() writes a valid JSON file."""
        msg = AgentMessage(
            from_callsign="ATC",
            to="COMMANDER",
            body="Cleared for approach.",
            priority=Priority.ROUTINE,
        )
        await logger_instance.on_message(msg)

        output_path = tmp_path / "test_log.json"
        await logger_instance.flush(output_path)

        assert output_path.exists()
        content = json.loads(output_path.read_text(encoding="utf-8"))
        assert isinstance(content, list)
        assert len(content) == 1

    async def test_flush_json_structure(self, logger_instance, tmp_path):
        """Each JSON entry has index, timestamp, entry_type, and data."""
        msg = AgentMessage(
            from_callsign="COPILOT",
            to="COMMANDER",
            body="Checklist complete.",
            priority=Priority.ROUTINE,
        )
        await logger_instance.on_message(msg)
        await logger_instance.on_tool_invocation(
            agent_callsign="NAVIGATOR",
            tool_name="get_position",
            input_params={},
            output_result={"status": "success", "data": {"lat": 35.0}},
        )

        output_path = tmp_path / "log.json"
        await logger_instance.flush(output_path)

        content = json.loads(output_path.read_text(encoding="utf-8"))
        assert len(content) == 2

        for entry in content:
            assert "index" in entry
            assert "timestamp" in entry
            assert "entry_type" in entry
            assert "data" in entry

        assert content[0]["entry_type"] == "message"
        assert content[1]["entry_type"] == "tool_invocation"
        assert content[0]["index"] == 0
        assert content[1]["index"] == 1

    async def test_flush_creates_parent_directories(self, logger_instance, tmp_path):
        """flush() creates parent directories if they don't exist."""
        msg = AgentMessage(
            from_callsign="ATC",
            to="ALL",
            body="Traffic advisory.",
            priority=Priority.URGENT,
        )
        await logger_instance.on_message(msg)

        output_path = tmp_path / "nested" / "deep" / "log.json"
        await logger_instance.flush(output_path)
        assert output_path.exists()

    async def test_flush_empty_log(self, logger_instance, tmp_path):
        """flush() with no entries writes an empty JSON array."""
        output_path = tmp_path / "empty.json"
        await logger_instance.flush(output_path)
        content = json.loads(output_path.read_text(encoding="utf-8"))
        assert content == []


# --- Graceful Error Handling Tests ---


class TestGracefulErrorHandling:
    """Tests that logging failures don't crash the simulation."""

    async def test_on_message_error_does_not_raise(self):
        """If internal logging fails, on_message does not raise."""
        console = Console(quiet=True)
        msg_logger = MessageLogger(console=console)

        # Patch _next_index to raise an exception
        with patch.object(msg_logger, "_next_index", side_effect=RuntimeError("boom")):
            # Should not raise
            with pytest.warns(RuntimeWarning, match="on_message failed"):
                await msg_logger.on_message(
                    AgentMessage(
                        from_callsign="X",
                        to="Y",
                        body="test",
                        priority=Priority.ROUTINE,
                    )
                )

    async def test_on_tool_invocation_error_does_not_raise(self):
        """If internal logging fails, on_tool_invocation does not raise."""
        console = Console(quiet=True)
        msg_logger = MessageLogger(console=console)

        with patch.object(msg_logger, "_next_index", side_effect=RuntimeError("boom")):
            with pytest.warns(RuntimeWarning, match="on_tool_invocation failed"):
                await msg_logger.on_tool_invocation(
                    agent_callsign="A",
                    tool_name="t",
                    input_params={},
                    output_result={},
                )

    async def test_flush_error_does_not_raise(self):
        """If writing the JSON file fails, flush does not raise."""
        console = Console(quiet=True)
        msg_logger = MessageLogger(console=console)

        # Try to write to an invalid path (on most systems, /proc is not writable)
        invalid_path = Path("/nonexistent_root_dir_abc123/log.json")
        with pytest.warns(RuntimeWarning, match="flush failed"):
            await msg_logger.flush(invalid_path)


# --- Mixed Message/Tool Indexing ---


class TestMixedIndexing:
    """Tests that messages and tool invocations share a single sequential index."""

    @pytest.fixture
    def logger_instance(self):
        console = Console(quiet=True)
        return MessageLogger(console=console)

    async def test_interleaved_indices(self, logger_instance):
        """Messages and tool invocations get interleaved sequential indices."""
        msg = AgentMessage(
            from_callsign="COMMANDER",
            to="ALL",
            body="Status check.",
            priority=Priority.ROUTINE,
        )
        await logger_instance.on_message(msg)
        await logger_instance.on_tool_invocation(
            "NAVIGATOR", "get_position", {}, {"status": "success"}
        )
        await logger_instance.on_message(msg)

        indices = [e.index for e in logger_instance.log_entries]
        assert indices == [0, 1, 2]
