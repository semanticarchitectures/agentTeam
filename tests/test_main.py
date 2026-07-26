"""Tests for the main entry point (__main__.py)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

# Load __main__.py as a module (can't import __main__ directly)
_spec = importlib.util.spec_from_file_location(
    "entry_point", Path(__file__).parent.parent / "__main__.py"
)
_entry = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_entry)

parse_args = _entry.parse_args
main = _entry.main


class TestParseArgs:
    """Tests for CLI argument parsing."""

    def test_scenario_required(self):
        """--scenario is required; missing it causes SystemExit."""
        with pytest.raises(SystemExit):
            parse_args([])

    def test_scenario_and_config(self):
        """Both --scenario and --config are parsed correctly."""
        args = parse_args(["--scenario", "mission.yaml", "--config", "cfg.yaml"])
        assert args.scenario == Path("mission.yaml")
        assert args.config == Path("cfg.yaml")

    def test_config_optional(self):
        """--config is optional and defaults to None."""
        args = parse_args(["--scenario", "mission.yaml"])
        assert args.scenario == Path("mission.yaml")
        assert args.config is None


class TestMainErrorHandling:
    """Tests for top-level error handling in main()."""

    def test_missing_config_returns_exit_code_1(self):
        """Missing LLM config (no env vars, no config file) returns exit 1."""
        exit_code = main(["--scenario", "scenarios/nonexistent.yaml"])
        assert exit_code == 1

    def test_missing_scenario_arg_returns_exit_code_2(self):
        """Missing required --scenario arg exits with code 2 (argparse default)."""
        with pytest.raises(SystemExit) as exc_info:
            main([])
        assert exc_info.value.code == 2
