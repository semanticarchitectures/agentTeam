"""Configuration module for the LangChain Airdrop Simulation.

Loads configuration from a YAML file and environment variables, with
environment variables taking precedence over file values. Validates
required fields and raises ConfigurationError on missing or invalid config.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class ConfigurationError(Exception):
    """Raised when configuration is missing, incomplete, or invalid."""


@dataclass
class Configuration:
    """Resolved simulation configuration.

    Attributes:
        provider: LLM provider name (e.g. "anthropic", "openai").
        model: LLM model identifier (e.g. "claude-3-5-sonnet-20241022").
        api_key: API key for the configured LLM provider.
        scenario_file: Path to the scenario YAML file to execute.
        extra: Additional configuration values from the YAML file.
    """

    provider: str
    model: str
    api_key: str
    scenario_file: Path | None = None
    extra: dict[str, Any] = field(default_factory=dict)


# Environment variable names that override config file values
ENV_PROVIDER = "SIMULATION_LLM_PROVIDER"
ENV_MODEL = "SIMULATION_LLM_MODEL"
ENV_API_KEY = "SIMULATION_API_KEY"


def load_config(
    config_path: Path | str | None = None,
    cli_args: list[str] | None = None,
) -> Configuration:
    """Load and validate configuration from YAML file, env vars, and CLI args.

    Resolution order (highest precedence first):
      1. Environment variables (SIMULATION_LLM_PROVIDER, SIMULATION_LLM_MODEL, SIMULATION_API_KEY)
      2. CLI arguments (--scenario)
      3. YAML config file values

    Args:
        config_path: Path to a YAML configuration file. If None, only env vars
            and CLI args are used.
        cli_args: Optional list of CLI arguments to parse. If None, sys.argv is
            used when a CLI parser is invoked.

    Returns:
        A validated Configuration instance.

    Raises:
        ConfigurationError: If required fields are missing or invalid.
    """
    # Load YAML config file values
    file_values: dict[str, Any] = {}
    if config_path is not None:
        file_values = _load_yaml_file(Path(config_path))

    # Parse CLI arguments for scenario file
    cli_scenario = _parse_cli_scenario(cli_args)

    # Resolve each field with env var precedence
    provider = os.environ.get(ENV_PROVIDER) or file_values.get("provider") or ""
    model = os.environ.get(ENV_MODEL) or file_values.get("model") or ""
    api_key = os.environ.get(ENV_API_KEY) or file_values.get("api_key") or ""

    # Resolve scenario file: CLI arg > config file value
    scenario_file_str = cli_scenario or file_values.get("scenario_file")
    scenario_file = Path(scenario_file_str) if scenario_file_str else None

    # Collect extra keys (anything beyond the known fields)
    known_keys = {"provider", "model", "api_key", "scenario_file"}
    extra = {k: v for k, v in file_values.items() if k not in known_keys}

    # Validate required fields
    _validate_required(provider=provider, model=model, api_key=api_key)

    return Configuration(
        provider=provider,
        model=model,
        api_key=api_key,
        scenario_file=scenario_file,
        extra=extra,
    )


def _load_yaml_file(path: Path) -> dict[str, Any]:
    """Read and parse a YAML configuration file.

    Args:
        path: Path to the YAML file.

    Returns:
        A dictionary of configuration values.

    Raises:
        ConfigurationError: If the file cannot be read or parsed.
    """
    if not path.exists():
        raise ConfigurationError(
            f"Configuration file not found: {path}"
        )

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as exc:
        raise ConfigurationError(
            f"Failed to parse YAML configuration file '{path}': {exc}"
        ) from exc

    if data is None:
        return {}

    if not isinstance(data, dict):
        raise ConfigurationError(
            f"Configuration file '{path}' must contain a YAML mapping at the top level, "
            f"got {type(data).__name__}"
        )

    return data


def _parse_cli_scenario(cli_args: list[str] | None) -> str | None:
    """Parse the --scenario CLI argument if provided.

    Args:
        cli_args: List of CLI arguments, or None to skip parsing.

    Returns:
        The scenario file path string, or None if not provided.
    """
    if cli_args is None:
        return None

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--scenario", type=str, default=None)
    args, _ = parser.parse_known_args(cli_args)
    return args.scenario


def _validate_required(provider: str, model: str, api_key: str) -> None:
    """Validate that all required configuration fields are present and non-empty.

    Raises:
        ConfigurationError: With a descriptive message listing all missing fields.
    """
    missing: list[str] = []

    if not provider or not provider.strip():
        missing.append(
            f"provider (set via '{ENV_PROVIDER}' environment variable or 'provider' in config file)"
        )
    if not model or not model.strip():
        missing.append(
            f"model (set via '{ENV_MODEL}' environment variable or 'model' in config file)"
        )
    if not api_key or not api_key.strip():
        missing.append(
            f"api_key (set via '{ENV_API_KEY}' environment variable or 'api_key' in config file)"
        )

    if missing:
        fields_desc = "; ".join(missing)
        raise ConfigurationError(
            f"Missing required configuration: {fields_desc}"
        )
