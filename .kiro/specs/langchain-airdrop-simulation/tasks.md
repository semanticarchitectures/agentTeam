# Implementation Plan: LangChain Airdrop Simulation

## Overview

This plan implements the multi-agent humanitarian airdrop simulation using LangChain/LangGraph in Python. Tasks are organized to build foundational layers first (data models, config, message bus), then agents and tools, then orchestration and scenario execution, and finally logging/observability. Property-based tests validate correctness properties throughout.

## Tasks

- [x] 1. Set up project structure and dependencies
  - [x] 1.1 Create pyproject.toml with project metadata and dependencies
    - Define project metadata (name, version, Python >=3.11 requirement)
    - Add runtime dependencies: langchain, langgraph, langchain-anthropic, langchain-openai, pyyaml, rich
    - Add dev dependencies: pytest, pytest-asyncio, hypothesis
    - Configure pytest with `asyncio_mode = "auto"` and hypothesis `max_examples = 100`
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.7, 11.8_

  - [x] 1.2 Create directory structure and package init files
    - Create directories: `agents/`, `core/`, `tools/`, `knowledge/`, `scenarios/`, `tests/`
    - Create `__init__.py` files for `agents/`, `core/`, `tools/`
    - _Requirements: 11.6_

- [x] 2. Implement data models and configuration
  - [x] 2.1 Implement core data models in `core/models.py`
    - Create `Priority` enum (ROUTINE, URGENT, EMERGENCY)
    - Create `AgentMessage` dataclass with from_callsign, to, body, priority, timestamp fields
    - Create `ToolResult` TypedDict with status, data, error_description fields
    - Create `LogEntry` dataclass with index, timestamp, entry_type, data fields
    - Create `SimulationStats` and `SimulationSummary` dataclasses
    - _Requirements: 2.3, 4.2, 8.1, 8.3_

  - [x] 2.2 Implement scenario data models in `core/models.py`
    - Create `ScenarioEvent` dataclass with at_time, inject_to, type, content, priority
    - Create `ScenarioPhase` dataclass with name, number, events, initial_conditions
    - Create `Scenario` dataclass with name, description, seconds_per_minute, phases
    - _Requirements: 3.1_

  - [x] 2.3 Implement configuration module in `core/config.py`
    - Load config from YAML file and environment variables
    - Implement env var precedence over config file values
    - Validate required fields: provider, model, api_key
    - Raise `ConfigurationError` with descriptive message on missing/invalid config
    - Support scenario file path via CLI argument or config
    - _Requirements: 9.1, 9.2, 9.5, 9.6_

  - [ ]* 2.4 Write property test for configuration env var precedence
    - **Property 12: Configuration Environment Variable Precedence**
    - **Validates: Requirements 9.1**

- [x] 3. Implement message bus
  - [x] 3.1 Implement MessageBus in `core/message_bus.py`
    - Create `MessageBus` class with agent registry and observer subscriptions
    - Implement `register()` method for adding agents by callsign
    - Implement `subscribe()` method for observer callbacks
    - Implement `_resolve_recipients()` supporting single callsign, comma-list, and "ALL"
    - Implement `dispatch()` with message validation (body non-empty, ≤4096 chars, valid priority)
    - Implement priority-based ordering: EMERGENCY > URGENT > ROUTINE
    - Implement depth guard with MAX_DISPATCH_DEPTH = 25, discard on breach + observer notification
    - Handle unregistered recipients: discard message, notify observers
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8_

  - [ ]* 3.2 Write property test for message routing completeness
    - **Property 1: Message Routing Completeness**
    - **Validates: Requirements 2.1, 2.2**

  - [ ]* 3.3 Write property test for priority ordering invariant
    - **Property 2: Priority Ordering Invariant**
    - **Validates: Requirements 2.6**

  - [ ]* 3.4 Write property test for message validation reject-or-accept
    - **Property 3: Message Validation Reject-or-Accept**
    - **Validates: Requirements 2.3, 2.8**

  - [ ]* 3.5 Write property test for dispatch depth ceiling
    - **Property 4: Dispatch Depth Ceiling**
    - **Validates: Requirements 2.5**

  - [ ]* 3.6 Write property test for unregistered recipient discard
    - **Property 10: Unregistered Recipient Discard**
    - **Validates: Requirements 2.7, 10.5**

- [x] 4. Checkpoint - Core infrastructure verified
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Implement tool modules
  - [x] 5.1 Implement aircraft systems tools in `tools/aircraft_systems.py`
    - Use LangChain `@tool` decorator with typed input schemas
    - Implement tools: get_aircraft_status, get_system_readings, set_configuration
    - Return `ToolResult` dict with status/data/error_description
    - Wrap with 30-second asyncio timeout; return timeout failure on breach
    - Catch all internal exceptions and return structured error
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.6, 4.7_

  - [x] 5.2 Implement ATC services tools in `tools/atc_services.py`
    - Implement tools: request_clearance, get_traffic_advisory, report_position
    - Follow same ToolResult pattern with timeout and error handling
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.6, 4.7_

  - [x] 5.3 Implement cargo management tools in `tools/cargo.py`
    - Implement tools: get_cargo_status, arm_release, execute_airdrop, get_manifest
    - Follow same ToolResult pattern with timeout and error handling
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.6, 4.7_

  - [x] 5.4 Implement document retrieval tools in `tools/documents.py`
    - Implement tools: retrieve_sop_section, search_procedures, get_checklist
    - Read from knowledge/ directory markdown files
    - Follow same ToolResult pattern with timeout and error handling
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.6, 4.7, 5.3_

  - [x] 5.5 Implement flight model tools in `tools/flight_model.py`
    - Implement tools: get_flight_parameters, compute_descent_profile, get_performance_data
    - Follow same ToolResult pattern with timeout and error handling
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.6, 4.7_

  - [x] 5.6 Implement navigation tools in `tools/navigation.py`
    - Implement tools: compute_carp, get_position, get_route, compute_heading
    - Follow same ToolResult pattern with timeout and error handling
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.6, 4.7_

  - [x] 5.7 Implement weather tools in `tools/weather.py`
    - Implement tools: get_weather_at_position, get_dz_weather, get_winds_aloft
    - Follow same ToolResult pattern with timeout and error handling
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.6, 4.7_

  - [ ]* 5.8 Write property test for tool result structure completeness
    - **Property 7: Tool Result Structure Completeness**
    - **Validates: Requirements 4.2, 4.4, 4.6, 4.7**

- [x] 6. Implement knowledge base
  - [x] 6.1 Create SOP and reference markdown documents in `knowledge/`
    - Create `sop_aircraft_commander.md` with commander decision authority, mission phases, emergency procedures
    - Create `sop_copilot.md` with systems monitoring, checklist execution, backup procedures
    - Create `sop_navigator.md` with route planning, CARP computation, position reporting
    - Create `sop_loadmaster.md` with cargo management, airdrop execution, load procedures
    - Create `sop_atc.md` with clearance procedures, traffic management, separation standards
    - Create shared reference docs: `atc_phraseology.md`, `checklists.md`, `emergency_procedures.md`, `cargo_manifest.md`, `mission_brief.md`
    - _Requirements: 5.1, 5.2, 5.4_

- [x] 7. Implement base agent and role-specific agents
  - [x] 7.1 Implement BaseAgent in `agents/base_agent.py`
    - Create `BaseAgent` class wrapping `create_react_agent` from LangGraph
    - Implement `_build_graph()` using `create_react_agent(model, tools, state_modifier=system_prompt)`
    - Implement `process_message()` that invokes the graph with conversation history
    - Implement `_format_outgoing()` to parse FROM/TO/PRIORITY headers from LLM output
    - Implement fallback wrapping for malformed responses (agent callsign as FROM, original sender as TO, ROUTINE priority)
    - Implement `_trim_history()` truncating oldest messages beyond token budget (default 8000), preserving system prompt + last 5 messages
    - Implement exponential backoff retry for transient LLM errors (timeout, rate limit, 5xx): delay = min(2^attempt, 30)s, max 3 attempts
    - Mark agent as `degraded = True` on non-transient errors (401, 400) or exhausted retries
    - Configurable timeout for agent response (default 120 seconds)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 10.1, 10.2, 10.3_

  - [ ]* 7.2 Write property test for history token budget preservation
    - **Property 8: History Token Budget Preservation**
    - **Validates: Requirements 1.3, 1.8**

  - [ ]* 7.3 Write property test for agent message format round-trip
    - **Property 9: Agent Message Format Round-Trip**
    - **Validates: Requirements 1.6, 1.7**

  - [ ]* 7.4 Write property test for retry backoff ceiling
    - **Property 11: Retry Backoff Ceiling**
    - **Validates: Requirements 10.1**

  - [ ]* 7.5 Write property test for degraded agent exclusion
    - **Property 13: Degraded Agent Exclusion**
    - **Validates: Requirements 10.3**

  - [x] 7.6 Implement AircraftCommanderAgent in `agents/aircraft_commander.py`
    - Extend BaseAgent with callsign "COMMANDER", role "Aircraft Commander"
    - Assign tools: aircraft_systems, weather, documents, flight_model
    - Set system prompt from `sop_aircraft_commander.md` + `emergency_procedures.md` + `mission_brief.md`
    - _Requirements: 1.1, 1.2, 5.3_

  - [x] 7.7 Implement CopilotAgent in `agents/copilot.py`
    - Extend BaseAgent with callsign "COPILOT", role "Copilot"
    - Assign tools: aircraft_systems, documents
    - Set system prompt from `sop_copilot.md` + `checklists.md`
    - _Requirements: 1.1, 1.2, 5.3_

  - [x] 7.8 Implement NavigatorAgent in `agents/navigator.py`
    - Extend BaseAgent with callsign "NAVIGATOR", role "Navigator"
    - Assign tools: navigation, weather, documents, flight_model
    - Set system prompt from `sop_navigator.md` + `mission_brief.md`
    - _Requirements: 1.1, 1.2, 5.3_

  - [x] 7.9 Implement LoadmasterAgent in `agents/loadmaster.py`
    - Extend BaseAgent with callsign "LOADMASTER", role "Loadmaster"
    - Assign tools: cargo, documents, aircraft_systems
    - Set system prompt from `sop_loadmaster.md` + `cargo_manifest.md`
    - _Requirements: 1.1, 1.2, 5.3_

  - [x] 7.10 Implement ATCAgent in `agents/atc.py`
    - Extend BaseAgent with callsign "ATC", role "ATC"
    - Assign tools: atc_services, documents, weather
    - Set system prompt from `sop_atc.md` + `atc_phraseology.md`
    - _Requirements: 1.1, 1.2, 5.3_

- [x] 8. Checkpoint - Agents and tools verified
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Implement scenario runner
  - [x] 9.1 Implement ScenarioRunner in `core/scenario_runner.py`
    - Implement `load()` to parse YAML scenario files using PyYAML
    - Implement `_validate()` checking: all callsigns registered, event types valid ("agent_message" or "phase_transition"), at_time values ascending within each phase, seconds_per_minute in [0.0, 60.0]
    - Raise `ScenarioValidationError` with file location and specific invalid element on failure
    - Implement `run_phase()` that fires events at scaled time intervals
    - Support seconds_per_minute time-scale parameter: 0.0 = no delay, 60.0 = real-time
    - Wait for all injected messages to be delivered via MessageBus before advancing
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 10.4_

  - [ ]* 9.2 Write property test for scenario event ordering
    - **Property 5: Scenario Event Ordering**
    - **Validates: Requirements 3.1, 3.3, 3.5**

  - [ ]* 9.3 Write property test for scenario validation rejects invalid input
    - **Property 6: Scenario Validation Rejects Invalid Input**
    - **Validates: Requirements 3.2, 3.4, 3.6**

- [x] 10. Implement orchestrator
  - [x] 10.1 Implement Orchestrator in `core/orchestrator.py`
    - Implement `run()` as top-level async coroutine: initialize agents → load scenario → run phases → summarize
    - Register all five agents with MessageBus, confirm each is ready
    - Implement `_simulation_step()` with fixed round-robin turn-taking across agents
    - Implement `_run_phase()` coordinating ScenarioRunner events with agent turns
    - Send phase-start AgentMessage to ALL agents with phase name and number
    - Implement phase advancement when all events complete and message bus drains
    - Implement emergency handling: pause phase progression on EMERGENCY, resume on commander "EMERGENCY RESOLVED"
    - Implement phase timeout (default 300 simulated seconds): log warning and advance
    - Implement `_shutdown()`: wait for in-flight messages, produce SimulationSummary
    - Expose observer callback hooks for phase transitions, messages, turn completions
    - Handle agent initialization failure: log, halt simulation, report which agent failed
    - Exclude degraded agents from turn-taking and message delivery
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 9.3, 10.3_

- [x] 11. Implement logging and observability
  - [x] 11.1 Implement MessageLogger in `core/message_logger.py`
    - Implement `on_message()` observer callback logging all AgentMessages
    - Implement `on_tool_invocation()` observer callback logging tool usage
    - Record ISO 8601 millisecond-precision timestamps and sequential index
    - Truncate fields exceeding 10,000 characters with truncation indicator
    - Implement `flush()` to write complete JSON log file
    - Implement Rich console output within 1 second of dispatch: distinguish sender, recipients, priority, body
    - Handle logging failures gracefully: continue execution, warn on console
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5_

  - [ ]* 11.2 Write property test for log entry truncation invariant
    - **Property 14: Log Entry Truncation Invariant**
    - **Validates: Requirements 8.1, 8.2**

- [x] 12. Checkpoint - Full system integration verified
  - Ensure all tests pass, ask the user if questions arise.

- [x] 13. Create scenario file and wire entry point
  - [x] 13.1 Create airdrop_alpha.yaml scenario file
    - Define all 5 mission phases: Pre-Mission Planning, Engine Start and Departure, Enroute, DZ Approach and Airdrop, Recovery and Landing
    - Add timed events with at_time values in ascending order per phase
    - Include agent-specific injects and phase-transition directives
    - Set seconds_per_minute time-scale parameter
    - _Requirements: 3.1, 6.1_

  - [x] 13.2 Create main entry point (`__main__.py` or `main.py`)
    - Parse command-line arguments (scenario path, config path)
    - Load configuration, initialize Orchestrator, run simulation
    - Handle top-level errors with descriptive output
    - _Requirements: 9.5, 11.1_

- [x] 14. Final integration and extensibility verification
  - [x] 14.1 Wire all components together and verify extensibility
    - Verify new agent roles can be added by extending BaseAgent and registering with Orchestrator
    - Verify new tools can be added via LangChain tool interface and assigned via config
    - Verify alternative scenario YAML files load without code changes
    - Write integration test confirming end-to-end wiring of agents, bus, tools, scenario, and logger
    - _Requirements: 9.3, 9.4, 9.5_

  - [ ]* 14.2 Write unit tests for orchestrator and scenario integration
    - Test phase transitions, emergency handling, round-robin scheduling
    - Test degraded agent exclusion from turn-taking
    - Test simulation summary stats accuracy
    - _Requirements: 6.2, 6.3, 6.4, 6.5, 7.2, 7.5_

- [x] 15. Final checkpoint - All tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties using Hypothesis with 100 iterations minimum
- Unit tests validate specific examples and edge cases
- All tool modules follow the same ToolResult pattern for consistency
- The design uses Python explicitly with LangChain/LangGraph, pytest, and Hypothesis

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["2.1", "2.2", "6.1"] },
    { "id": 2, "tasks": ["2.3", "3.1", "5.1", "5.2", "5.3", "5.4", "5.5", "5.6", "5.7"] },
    { "id": 3, "tasks": ["2.4", "3.2", "3.3", "3.4", "3.5", "3.6", "5.8"] },
    { "id": 4, "tasks": ["7.1"] },
    { "id": 5, "tasks": ["7.2", "7.3", "7.4", "7.5", "7.6", "7.7", "7.8", "7.9", "7.10"] },
    { "id": 6, "tasks": ["9.1"] },
    { "id": 7, "tasks": ["9.2", "9.3", "10.1"] },
    { "id": 8, "tasks": ["11.1"] },
    { "id": 9, "tasks": ["11.2", "13.1", "13.2"] },
    { "id": 10, "tasks": ["14.1", "14.2"] }
  ]
}
```
