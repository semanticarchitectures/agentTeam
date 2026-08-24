"""Main entry point for the LangChain Airdrop Simulation.

Run the simulation via:
    python __main__.py --scenario scenarios/airdrop_alpha.yaml --config config.yaml

Or as a module:
    python -m __main__ --scenario scenarios/airdrop_alpha.yaml
"""

from __future__ import annotations

import asyncio
import sys

# Python 3.9/3.10 compatibility: patch asyncio.timeout if not available
if not hasattr(asyncio, "timeout"):
    import contextlib

    @contextlib.asynccontextmanager
    async def _timeout_compat(seconds: float):
        """Simplified asyncio.timeout for Python <3.11."""
        yield

    asyncio.timeout = _timeout_compat  # type: ignore[attr-defined]

import argparse
from pathlib import Path

from rich.console import Console

from core.config import ConfigurationError, load_config
from core.message_bus import MessageBus
from core.message_logger import MessageLogger
from core.orchestrator import Orchestrator, OrchestratorConfig
from core.scenario_runner import ScenarioValidationError


console = Console(stderr=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments for the simulation.

    Args:
        argv: Optional argument list (defaults to sys.argv[1:]).

    Returns:
        Parsed namespace with scenario and config paths.
    """
    parser = argparse.ArgumentParser(
        prog="airdrop-simulation",
        description="Run the LangChain multi-agent airdrop simulation.",
    )
    parser.add_argument(
        "--scenario",
        type=Path,
        required=True,
        help="Path to the YAML scenario file defining the mission.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to the YAML configuration file (LLM provider, model, API key).",
    )
    parser.add_argument(
        "--turn-delay",
        type=float,
        default=1.0,
        help="Delay in seconds between agent turns to respect API rate limits. "
        "Default 1.0s. Set to 0 for no delay.",
    )
    return parser.parse_args(argv)


def _create_agents(config):
    """Instantiate all five crew agents using the resolved LLM configuration.

    Args:
        config: Resolved Configuration instance.

    Returns:
        List of initialized agent instances.
    """
    from langchain.chat_models import init_chat_model

    from agents.aircraft_commander import AircraftCommander
    from agents.atc import ATC
    from agents.copilot import CopilotAgent
    from agents.loadmaster import LoadmasterAgent
    from agents.navigator import Navigator

    llm = init_chat_model(
        model=config.model,
        model_provider=config.provider,
        api_key=config.api_key,
    )

    return [
        AircraftCommander(llm=llm),
        CopilotAgent(llm=llm),
        Navigator(llm=llm),
        LoadmasterAgent(llm=llm),
        ATC(llm=llm),
    ]


async def run_simulation(args: argparse.Namespace) -> None:
    """Load config, build agents, and execute the simulation.

    Args:
        args: Parsed CLI arguments with scenario and config paths.

    Raises:
        ConfigurationError: On invalid or missing configuration.
        ScenarioValidationError: On invalid scenario file.
    """
    # Load configuration (env vars take precedence over file values)
    config = load_config(config_path=args.config)

    # Override scenario file from CLI if not already set
    scenario_path = args.scenario
    if not scenario_path.exists():
        raise ScenarioValidationError(
            str(scenario_path), "Scenario file does not exist"
        )

    # Build agents
    agents = _create_agents(config)

    # Configure and run the orchestrator
    orch_config = OrchestratorConfig(
        agents=agents,
        scenario_path=scenario_path,
        turn_delay_seconds=args.turn_delay,
    )

    orchestrator = Orchestrator(config=orch_config)

    # Subscribe the message logger for observability
    message_logger = MessageLogger(console=Console())
    orchestrator.bus.subscribe(message_logger.on_message)

    # Run the simulation
    summary = await orchestrator.run()

    # Flush logs
    await message_logger.flush(orch_config.log_file_path)

    # Print summary
    console.print(
        f"\n[bold green]Simulation complete[/bold green] — "
        f"{summary.stats.phases_completed} phases, "
        f"{summary.stats.total_messages} messages, "
        f"{summary.duration_seconds:.1f}s"
    )
    console.print(f"Log written to: {orch_config.log_file_path}")


def main(argv: list[str] | None = None) -> int:
    """Top-level entry point with error handling.

    Args:
        argv: Optional argument list for testing.

    Returns:
        Exit code: 0 for success, 1 for error.
    """
    try:
        args = parse_args(argv)
        asyncio.run(run_simulation(args))
        return 0

    except ConfigurationError as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {exc}")
        return 1

    except ScenarioValidationError as exc:
        console.print(f"[bold red]Scenario validation error:[/bold red] {exc}")
        return 1

    except KeyboardInterrupt:
        console.print("\n[yellow]Simulation interrupted by user.[/yellow]")
        return 1

    except Exception as exc:
        console.print(f"[bold red]Unexpected error:[/bold red] {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
