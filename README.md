# LangChain Airdrop Simulation

Multi-agent humanitarian airdrop simulation using LangChain and LangGraph. A team of five AI agents — Aircraft Commander, Copilot, Navigator, Loadmaster, and ATC — coordinate a C-130J cargo airdrop mission through realistic phases from planning to landing.

## Architecture

```
agents/          – Agent implementations (one per crew role)
core/            – Orchestrator, message bus, config, scenario runner
tools/           – LangChain tools (navigation, cargo, weather, ATC, etc.)
knowledge/       – SOPs, checklists, mission briefs fed to agents as context
scenarios/       – YAML mission scenario definitions
tests/           – Unit and integration tests
```

## Setup

Requires Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

For development (pytest, hypothesis):

```bash
pip install -e ".[dev]"
```

## Configuration

The simulation needs an LLM provider. Set environment variables or provide a `config.yaml`:

```bash
export LLM_PROVIDER=anthropic   # or openai
export LLM_MODEL=claude-sonnet-4-20250514
export LLM_API_KEY=sk-...
```

## Running

```bash
python __main__.py --scenario scenarios/airdrop_alpha.yaml
```

Or with an explicit config file:

```bash
python __main__.py --scenario scenarios/airdrop_alpha.yaml --config config.yaml
```

## Testing

```bash
pytest
```

Integration tests that hit a live LLM are marked and skipped by default:

```bash
pytest -m integration
```

## Mission Phases

The included `airdrop_alpha.yaml` scenario runs through:

1. Pre-Mission Planning
2. Engine Start and Departure
3. Enroute Navigation
4. DZ Approach and Airdrop
5. Recovery and Landing

Each phase injects time-sequenced events to the relevant agents, who collaborate via the message bus to complete the mission.
