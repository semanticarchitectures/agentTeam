# Design Document: LangChain Airdrop Simulation

## Overview

This design recreates Operation AIRDROP ALPHA — a multi-agent humanitarian airdrop simulation — using LangChain and LangGraph instead of the raw Anthropic SDK. The simulation models a C-130J crew of five specialized agents (Aircraft Commander, Copilot, Navigator, Loadmaster, ATC) that communicate through a structured message bus, execute YAML-driven mission phases, and invoke domain-specific tools grounded in real-world SOP documents.

The key architectural decision is to preserve the original simulation's **message bus pattern** (explicit FROM/TO/PRIORITY addressing, observer subscriptions, depth-limited dispatch) while replacing the raw API calls and hand-rolled agentic loop with LangGraph's `create_react_agent` prebuilt and LangChain's tool abstractions. This gives us LangChain's multi-provider LLM support, structured tool schemas, and conversation memory management without discarding the original's observable, addressable communication model.

### Design Decisions

- **LangGraph `create_react_agent` per agent** rather than a single monolithic `StateGraph` covering all agents. Each agent runs its own compiled graph with its own tool set, system prompt, and `MessagesState`. The MessageBus sits *outside* LangGraph and coordinates turn-taking, message routing, and phase progression. This mirrors the original architecture and avoids forcing LangGraph's graph topology to model crew communication patterns it was not designed for.

- **Async-first throughout** — all agent processing, message bus dispatch, tool invocations, and scenario injection are `async`. The Python `asyncio` event loop ties everything together.

- **YAML scenario format preserved** — the original scenario YAML schema is retained verbatim so existing scenarios load without modification.

- **LangChain `init_chat_model` for provider abstraction** — a single factory call resolves the LLM from environment variables, supporting Anthropic, OpenAI, and any other LangChain-compatible provider without conditional imports.

---

## Architecture

The system decomposes into five layers: configuration, agents, message bus, scenario runner, and orchestration.

```mermaid
graph TD
    subgraph Configuration
        ENV[Environment Variables / config.yaml]
    end

    subgraph Orchestration
        ORCH[Orchestrator]
        SR[ScenarioRunner]
    end

    subgraph MessageBus
        MB[MessageBus]
        OBS[Observers / MessageLogger]
    end

    subgraph Agents
        AC[AircraftCommanderAgent]
        CP[CopilotAgent]
        NAV[NavigatorAgent]
        LM[LoadmasterAgent]
        ATC[ATCAgent]
    end

    subgraph Tools
        T_AC[aircraft_systems, weather, documents, flight_model]
        T_CP[aircraft_systems, documents, checklists]
        T_NAV[navigation, weather, documents, flight_model]
        T_LM[cargo, documents, aircraft_systems]
        T_ATC[atc_services, documents, weather]
    end

    subgraph Knowledge
        KD[knowledge/ SOP .md files]
    end

    ENV --> ORCH
    ORCH --> SR
    ORCH --> MB
    ORCH --> AC & CP & NAV & LM & ATC
    MB --> AC & CP & NAV & LM & ATC
    MB --> OBS
    AC --> T_AC
    CP --> T_CP
    NAV --> T_NAV
    LM --> T_LM
    ATC --> T_ATC
    KD --> AC & CP & NAV & LM & ATC
```

### Execution Flow

1. The `Orchestrator` reads configuration, instantiates all five agents (injecting LLM, tools, and SOP content), and registers them with the `MessageBus`.
2. The `ScenarioRunner` parses and validates the YAML scenario file.
3. The Orchestrator starts phase 1. The `ScenarioRunner` fires timed events as `AgentMessage` objects into the `MessageBus`.
4. The `MessageBus` routes each message to the target agent(s) by callsign. Registered `Observer` callbacks (including `MessageLogger`) receive a copy of every dispatched message.
5. Each receiving agent processes the message through its `create_react_agent` graph, may invoke tools, and produces a formatted reply. The reply is posted back to the `MessageBus`.
6. The Orchestrator coordinates round-robin turn-taking within each simulation step, advancing to the next phase when all messages are drained and events are complete.
7. On completion the Orchestrator produces a JSON summary log.

---

## Components and Interfaces

### BaseAgent

`BaseAgent` wraps a compiled `create_react_agent` graph and provides the message formatting, history management, and retry logic shared by all five crew agents.

```python
class BaseAgent:
    callsign: str
    role: str
    llm: BaseChatModel          # resolved from config
    tools: list[BaseTool]       # role-assigned tools
    graph: CompiledGraph        # create_react_agent result
    history: list[BaseMessage]  # per-agent conversation history
    degraded: bool              # True after unrecoverable LLM failure

    async def process_message(self, msg: AgentMessage) -> list[AgentMessage]:
        """Run the agent graph on the incoming message, return reply messages."""

    def _build_graph(self) -> CompiledGraph:
        """Construct create_react_agent with system prompt and tools."""

    def _format_outgoing(self, raw: str, to: str, priority: Priority) -> AgentMessage:
        """Wrap raw LLM output in AgentMessage; fall back to ROUTINE/sender if malformed."""

    def _trim_history(self) -> None:
        """Truncate oldest messages beyond token budget, preserving system prompt + last 5."""
```

Each concrete agent subclass (`AircraftCommanderAgent`, `CopilotAgent`, `NavigatorAgent`, `LoadmasterAgent`, `ATCAgent`) sets `callsign`, `role`, the SOP system prompt text, and the tool list in its `__init__`.

**LangGraph agent graph per agent:**

```python
from langgraph.prebuilt import create_react_agent

graph = create_react_agent(
    model=llm,
    tools=tools,
    state_modifier=system_prompt,   # injects role SOP into every invocation
)
```

The graph's `MessagesState` tracks the tool-use loop for a single invocation. The `BaseAgent` maintains `self.history` externally (a list of `HumanMessage`/`AIMessage` pairs) and prepends it to each new `ainvoke` call so context persists across simulation turns.

### MessageBus

The `MessageBus` is a pure async routing layer — it holds no LLM state. It maintains an agent registry and a set of observer callbacks.

```python
class MessageBus:
    _agents: dict[str, BaseAgent]
    _observers: list[Callable[[AgentMessage], Awaitable[None]]]
    _dispatch_depth: int          # current recursion depth
    MAX_DISPATCH_DEPTH: int = 25

    async def dispatch(self, msg: AgentMessage) -> None:
        """Route msg to all matching registered agents; respect priority ordering."""

    def register(self, agent: BaseAgent) -> None:
    def subscribe(self, observer: Callable) -> None:
    def _resolve_recipients(self, to: str) -> list[BaseAgent]:
        """Expand callsign / comma-list / ALL into agent list."""
```

Priority ordering is enforced by the `Orchestrator`'s turn scheduling, not inside individual `dispatch` calls — EMERGENCY messages are placed at the head of the processing queue, followed by URGENT, then ROUTINE.

### ScenarioRunner

```python
class ScenarioRunner:
    scenario: Scenario            # parsed YAML dataclass
    time_scale: float             # seconds_per_minute (0.0–60.0)

    async def load(self, path: Path) -> None:
        """Parse YAML, validate callsigns and event types."""

    async def run_phase(self, phase: Phase, bus: MessageBus) -> None:
        """Fire timed events in at_time order; await delivery before proceeding."""

    def _validate(self, scenario: dict, registered: set[str]) -> None:
        """Raise ScenarioValidationError with line number on any violation."""
```

### Orchestrator

```python
class Orchestrator:
    agents: dict[str, BaseAgent]
    bus: MessageBus
    runner: ScenarioRunner
    observers: list[SimulationObserver]
    stats: SimulationStats

    async def run(self) -> SimulationSummary:
        """Top-level coroutine: initialize → load scenario → run phases → summarize."""

    async def _run_phase(self, phase: Phase) -> None:
    async def _simulation_step(self) -> None:
        """One round-robin pass: each agent processes one pending message."""
    async def _shutdown(self) -> None:
```

### MessageLogger / Observer

```python
class MessageLogger:
    """Observer that writes to the JSON log and the Rich console."""
    log_entries: list[LogEntry]

    async def on_message(self, msg: AgentMessage) -> None:
    async def on_tool_invocation(self, event: ToolEvent) -> None:
    async def flush(self, path: Path) -> None:
        """Write complete log to JSON file."""
```

---

## Data Models

All data models are `dataclass` or `pydantic.BaseModel` objects. Pydantic is already a LangChain transitive dependency, so both approaches are viable; `dataclass` is used for simple value types and `BaseModel` for validated inputs/outputs that cross the LangChain tool boundary.

### AgentMessage

```python
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime

class Priority(str, Enum):
    ROUTINE = "ROUTINE"
    URGENT = "URGENT"
    EMERGENCY = "EMERGENCY"

@dataclass
class AgentMessage:
    from_callsign: str          # non-empty, matches a registered agent callsign
    to: str                     # callsign | "CS1,CS2" | "ALL"
    body: str                   # 1–4096 characters
    priority: Priority = Priority.ROUTINE
    timestamp: datetime = field(default_factory=datetime.utcnow)
```

### Scenario YAML Schema (dataclasses)

```python
@dataclass
class ScenarioEvent:
    at_time: float              # simulated minutes, must be ascending within phase
    inject_to: str              # target callsign or "ALL"
    type: str                   # "agent_message" | "phase_transition"
    content: str                # message body or phase directive
    priority: Priority = Priority.ROUTINE

@dataclass
class ScenarioPhase:
    name: str
    number: int
    events: list[ScenarioEvent]
    initial_conditions: dict = field(default_factory=dict)

@dataclass
class Scenario:
    name: str
    description: str
    seconds_per_minute: float   # 0.0–60.0
    phases: list[ScenarioPhase]
```

### Tool Result

All tools return a `ToolResult` dict-like structure:

```python
class ToolResult(TypedDict):
    status: Literal["success", "failure", "timeout"]
    data: Any                        # domain payload on success; None otherwise
    error_description: str | None    # human-readable on failure/timeout
```

### SimulationStats / SimulationSummary

```python
@dataclass
class SimulationStats:
    total_messages: int = 0
    total_tool_invocations: int = 0
    messages_per_agent: dict[str, int] = field(default_factory=dict)
    phases_completed: int = 0

@dataclass
class SimulationSummary:
    stats: SimulationStats
    log_file_path: Path
    duration_seconds: float
```

### LogEntry

```python
@dataclass
class LogEntry:
    index: int
    timestamp: str              # ISO 8601 with milliseconds
    entry_type: Literal["message", "tool_invocation", "phase_transition", "warning"]
    data: dict                  # varies by entry_type
```

---

## Project Structure

```
langchain-airdrop-simulation/
├── pyproject.toml
├── README.md
├── scenarios/
│   └── airdrop_alpha.yaml
├── knowledge/
│   ├── sop_aircraft_commander.md
│   ├── sop_copilot.md
│   ├── sop_navigator.md
│   ├── sop_loadmaster.md
│   ├── sop_atc.md
│   ├── atc_phraseology.md
│   ├── checklists.md
│   ├── emergency_procedures.md
│   ├── cargo_manifest.md
│   └── mission_brief.md
├── agents/
│   ├── __init__.py
│   ├── base_agent.py
│   ├── aircraft_commander.py
│   ├── copilot.py
│   ├── navigator.py
│   ├── loadmaster.py
│   └── atc.py
├── core/
│   ├── __init__.py
│   ├── message_bus.py
│   ├── orchestrator.py
│   ├── scenario_runner.py
│   ├── message_logger.py
│   └── config.py
├── tools/
│   ├── __init__.py
│   ├── aircraft_systems.py
│   ├── atc_services.py
│   ├── cargo.py
│   ├── documents.py
│   ├── flight_model.py
│   ├── navigation.py
│   └── weather.py
└── tests/
    ├── test_message_bus.py
    ├── test_scenario_runner.py
    ├── test_agents.py
    └── test_tools.py
```

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Message Routing Completeness

*For any* `AgentMessage` dispatched to a `MessageBus` with N registered agents — whether addressed to a single callsign, a comma-separated list, or `"ALL"` — the set of agents that receive the message is exactly the set of agents whose callsigns appear in the resolved `to` field (or all N agents for `"ALL"`), with each receiving it exactly once.

**Validates: Requirements 2.1, 2.2**

### Property 2: Priority Ordering Invariant

*For any* queue of `AgentMessage` objects with mixed priorities, after sorting by the bus's priority comparator, all EMERGENCY messages appear before all URGENT messages, and all URGENT messages appear before all ROUTINE messages — with no cross-priority inversions.

**Validates: Requirements 2.6**

### Property 3: Message Validation Reject-or-Accept

*For any* candidate `AgentMessage`, the bus either accepts the message (non-empty body, body length ≤ 4096 characters, valid priority enum value, non-empty from_callsign and to fields) or rejects it with an observer validation-failure notification — there is no third outcome where an invalid message is silently delivered or a valid message is silently rejected.

**Validates: Requirements 2.3, 2.8**

### Property 4: Dispatch Depth Ceiling

*For any* sequence of messages that trigger recursive replies, the `MessageBus` dispatch depth counter never exceeds `MAX_DISPATCH_DEPTH` (25) — once the limit is reached, the triggering message is discarded and observers are notified with a depth-exceeded warning.

**Validates: Requirements 2.5**

### Property 5: Scenario Event Ordering

*For any* valid scenario with multiple phases and multiple timed events per phase, events are delivered to the `MessageBus` in strictly ascending `at_time` order within each phase, and phases execute in their defined sequential order.

**Validates: Requirements 3.1, 3.3, 3.5**

### Property 6: Scenario Validation Rejects Invalid Input

*For any* scenario YAML that contains at least one of: a callsign not in the registered agent set, an unsupported event type, non-ascending `at_time` values within a phase, or a `seconds_per_minute` value outside [0.0, 60.0], the `ScenarioRunner` raises a `ScenarioValidationError` before execution begins.

**Validates: Requirements 3.2, 3.4, 3.6**

### Property 7: Tool Result Structure Completeness

*For any* tool invocation (success, failure, or timeout), the returned dictionary always contains a `status` field and either a non-None `data` field (on success) or a non-empty `error_description` field (on failure/timeout) — the result is never missing a mandatory field, and no unhandled exception escapes to the caller.

**Validates: Requirements 4.2, 4.4, 4.6, 4.7**

### Property 8: History Token Budget Preservation

*For any* agent conversation history that exceeds the configured maximum token budget, after truncation the history always contains the system prompt at position zero and the most recent 5 messages — the system prompt is never evicted and at least 5 tail messages are always retained.

**Validates: Requirements 1.3, 1.8**

### Property 9: Agent Message Format Round-Trip

*For any* raw LLM output string, the agent formatting logic either parses it into a valid `AgentMessage` (when it contains correct FROM/TO/PRIORITY headers) or wraps it in a fallback `AgentMessage` with the agent's callsign as FROM, original sender as TO, body containing the raw content, and ROUTINE priority. In both cases the result is always a valid `AgentMessage`.

**Validates: Requirements 1.6, 1.7**

### Property 10: Unregistered Recipient Discard

*For any* `AgentMessage` addressed to a callsign that is not in the `MessageBus` registry, the message is discarded (not delivered to any agent) and observers receive exactly one undeliverable-message notification — the simulation continues without error.

**Validates: Requirements 2.7, 10.5**

### Property 11: Retry Backoff Ceiling

*For any* sequence of transient LLM failures with a configured `max_retries` value, the delay between consecutive retry attempts equals `min(2^attempt, 30)` seconds, and the total number of retry attempts never exceeds `max_retries`.

**Validates: Requirements 10.1**

### Property 12: Configuration Environment Variable Precedence

*For any* LLM configuration parameter (provider, model, api_key) that is specified in both an environment variable and a configuration file, the resolved value always equals the environment variable value.

**Validates: Requirements 9.1**

### Property 13: Degraded Agent Exclusion

*For any* agent marked as degraded (due to exhausted retries or non-transient LLM error), subsequent simulation steps do not invoke that agent's `process_message` and the `MessageBus` does not deliver new messages to it.

**Validates: Requirements 10.3**

### Property 14: Log Entry Truncation Invariant

*For any* log entry (message or tool invocation) where the body or output field exceeds 10,000 characters, the persisted log entry field is truncated to exactly 10,000 characters with a truncation indicator appended — and entries at or below the limit are stored verbatim.

**Validates: Requirements 8.1, 8.2**

---

## Error Handling

### LLM Failures

Transient errors (timeout, rate limit, HTTP 5xx) are retried with exponential backoff: delay = min(2^attempt, 30) seconds, up to `max_retries` attempts (default 3). The retry loop lives in `BaseAgent.process_message`. Non-transient errors (401, 400) skip retries and immediately mark the agent as `degraded = True`.

A degraded agent is excluded from the round-robin turn schedule and the `MessageBus` unregisters it. Other agents continue operating. The `Orchestrator` logs the failure with callsign and reason via `MessageLogger`.

### Tool Failures

All tool functions catch internal exceptions and return a `ToolResult` with `status = "failure"` and a descriptive `error_description`. A `asyncio.timeout(30)` context manager enforces the 30-second execution ceiling; breach returns `status = "timeout"`. No tool raises an unhandled exception to the agent graph.

### Message Validation

`MessageBus.dispatch` validates `AgentMessage` before routing:
- `body` is non-empty and ≤ 4096 characters → else `ValidationError` → notifies observers, discards message
- `priority` is a valid `Priority` enum member → else `ValidationError`
- `from_callsign` is non-empty → else `ValidationError`

### Scenario Validation

`ScenarioRunner.load` performs schema validation before execution:
- All `inject_to` callsigns must appear in the registered agent set
- All event `type` values must be `"agent_message"` or `"phase_transition"`
- `at_time` values within each phase must be strictly ascending
- Top-level required keys (`name`, `phases`) must be present

Any violation raises `ScenarioValidationError` with a message identifying the YAML key path and, where available, the line number from the PyYAML `Loader` mark.

### Knowledge Base Loading

During `BaseAgent.__init__`, each required SOP file is read from disk. A missing or unreadable file raises `KnowledgeBaseError` identifying the missing document path. The `Orchestrator` catches this during agent initialization and halts startup, logging which document failed.

### Emergency Phase Handling

When an EMERGENCY `AgentMessage` is dispatched, the `Orchestrator` sets an `emergency_active` flag and suspends normal phase advancement. Phase progression resumes only when the `AircraftCommanderAgent` sends a message with the keyword `EMERGENCY RESOLVED` in the body. A watchdog timeout (configurable, default 300 simulated seconds) force-clears the flag and logs a warning if the commander never responds.

### Configuration Errors

`core/config.py` validates required fields (`provider`, `model`, `api_key`) at startup. Missing or empty values raise `ConfigurationError` with a descriptive message before any agent is constructed.

---

## Testing Strategy

### Unit Tests

Unit tests use `pytest` and `pytest-asyncio` (async test support). `unittest.mock.AsyncMock` patches LLM calls and external dependencies.

Focus areas:
- `MessageBus` routing logic: single callsign, comma-list, ALL broadcast, unregistered recipient, depth limit
- `AgentMessage` validation: boundary lengths, invalid priority values, empty fields
- `ScenarioRunner` validation: out-of-order events, missing callsigns, invalid YAML, time-scale bounds
- `BaseAgent` history truncation: token count boundary conditions
- Tool modules: error return structure, timeout handling, input schema validation
- Retry logic: correct backoff delays, max attempt limit, degraded state transition
- Configuration loading: env var precedence, required field validation
- Observer notification: verify callbacks invoked on dispatch, errors, and phase transitions
- Logging: truncation at 10,000 chars, JSON structure, Rich console output

### Property-Based Tests

Property-based tests use [Hypothesis](https://hypothesis.readthedocs.io/en/latest/) with minimum 100 iterations per property.

Each property test is tagged:

```python
# Feature: langchain-airdrop-simulation, Property N: <property text>
```

| Property | Test Focus | Hypothesis Strategy |
|---|---|---|
| 1: Message Routing Completeness | Single/list/ALL routing resolves correctly | `st.integers(min_value=1, max_value=10)` agents, `st.sampled_from` for to-field format |
| 2: Priority Ordering Invariant | Sorted queue has no cross-priority inversions | `st.lists(st.sampled_from(Priority), min_size=2)` |
| 3: Message Validation Reject-or-Accept | Invalid messages rejected, valid accepted | `st.text(min_size=0, max_size=5000)` bodies |
| 4: Dispatch Depth Ceiling | Recursive dispatch never exceeds 25 | Agents programmed to re-dispatch on receipt, `st.integers(min_value=1, max_value=50)` chain depth |
| 5: Scenario Event Ordering | Events delivered in at_time order per phase | `st.lists(st.floats(min_value=0, max_value=1000))` sorted event times |
| 6: Scenario Validation Rejects Invalid | Bad callsigns/types/ordering/scale rejected | `st.text()` callsigns, `st.floats()` time-scales |
| 7: Tool Result Structure | Result always has status + data/error_description | `st.sampled_from(["success", "failure", "timeout"])` outcomes |
| 8: History Token Budget | Truncation preserves system prompt + last 5 | `st.lists(st.text(min_size=10), min_size=10)` messages |
| 9: Message Format Round-Trip | Format always produces valid AgentMessage | `st.text(min_size=1, max_size=4096)` raw responses |
| 10: Unregistered Recipient Discard | Unknown callsign discards + notifies observer | `st.text(min_size=1)` callsigns not in registry |
| 11: Retry Backoff Ceiling | Delay ≤ 30s, attempts ≤ max_retries | `st.integers(min_value=1, max_value=10)` attempt counts |
| 12: Config Env Var Precedence | Env always overrides config file | `st.text(min_size=1)` for env and config values |
| 13: Degraded Agent Exclusion | Degraded agents never receive messages | `st.sampled_from(callsigns)` for degraded agent selection |
| 14: Log Entry Truncation | Fields truncated at 10,000 chars | `st.text(min_size=9000, max_size=12000)` content |

### Integration Tests

Integration tests (marked `@pytest.mark.integration`) require a real LLM API key and are excluded from CI by default. They verify:
- End-to-end agent response with tool invocations (single agent, one message)
- Full single-phase scenario execution with all five agents
- Complete multi-phase simulation run with JSON log output
- Phase transition announcements received by all agents
- Emergency pause/resume behavior with live agents

### Test Configuration

```toml
# pyproject.toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
markers = ["integration: requires LLM API key"]

[tool.hypothesis]
max_examples = 100
```
