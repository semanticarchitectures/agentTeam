# Requirements Document

## Introduction

This feature recreates the multi-agent humanitarian airdrop simulation (Operation AIRDROP ALPHA) using LangChain as the agent framework instead of the raw Anthropic SDK. The system simulates a C-130J crew of five agents (Aircraft Commander, Copilot, Navigator, Loadmaster, and ATC) working together through a complete airdrop mission with realistic inter-agent communication, tool usage, and scenario-driven events.

## Glossary

- **Simulation**: The LangChain-based multi-agent system that models the airdrop mission
- **Agent**: A LangChain-powered autonomous entity representing a crew role with its own system prompt, tools, and conversation history
- **Aircraft_Commander**: The agent responsible for overall mission authority and decision-making (callsign: COMMANDER)
- **Copilot**: The agent responsible for assisting the Aircraft Commander with checklists and systems monitoring (callsign: COPILOT)
- **Navigator**: The agent responsible for route planning, CARP computation, and navigation (callsign: NAVIGATOR)
- **Loadmaster**: The agent responsible for cargo management and airdrop execution (callsign: LOADMASTER)
- **ATC**: The agent representing Air Traffic Control providing clearances and traffic advisories (callsign: ATC)
- **Message_Bus**: The routing infrastructure that delivers messages between agents based on addressing
- **Agent_Message**: A structured communication unit containing sender callsign, recipient addressing, message body, and priority level
- **Scenario_Runner**: The component that reads YAML scenario definitions and injects timed events into the simulation
- **Tool**: A LangChain tool (@tool decorator or BaseTool subclass) that provides domain-specific capabilities to agents
- **SOP**: Standard Operating Procedure documents providing domain knowledge to agents
- **CARP**: Computed Air Release Point for airdrop operations
- **DZ**: Drop Zone where cargo is delivered
- **Mission_Phase**: A discrete segment of the airdrop mission with specific objectives and events
- **Orchestrator**: The component that coordinates agent lifecycle, turn-taking, and simulation flow
- **LangChain**: The Python framework used for building agent abstractions, tool integrations, and LLM interactions
- **LangGraph**: The LangChain sub-framework for building stateful, multi-actor applications with graph-based workflows

## Requirements

### Requirement 1: Agent Architecture

**User Story:** As a developer, I want each crew member modeled as a LangChain agent with role-specific configuration, so that agents operate autonomously with domain knowledge and tools.

#### Acceptance Criteria

1. THE Simulation SHALL provide a base agent abstraction that all five role-specific agents (Aircraft_Commander, Copilot, Navigator, Loadmaster, ATC) extend
2. WHEN an Agent is initialized, THE Simulation SHALL configure the Agent with a role-specific system prompt, callsign, assigned tools, and SOP documents
3. THE Agent SHALL maintain a conversation history that persists across multiple interactions within a single simulation run and SHALL include this history as context when processing subsequent messages
4. WHEN an Agent receives a message, THE Agent SHALL process the message using LangChain's agent execution loop with access to assigned tools and SHALL produce a response within a configurable timeout (default: 120 seconds)
5. THE Agent SHALL use LangChain tool abstractions (the @tool decorator or BaseTool subclass) for all tool definitions
6. WHEN an Agent produces a response, THE Agent SHALL format outgoing messages using the structured Agent_Message format with FROM/TO/PRIORITY headers
7. IF an Agent produces a response that does not conform to the Agent_Message format, THEN THE Simulation SHALL log a formatting warning and wrap the raw response in a valid Agent_Message with the Agent's callsign as FROM, the original message sender as TO, and ROUTINE as PRIORITY
8. IF the conversation history exceeds the configured maximum token limit (default: 8000 tokens), THEN THE Agent SHALL truncate the oldest messages from history while preserving the system prompt and the most recent 5 messages

### Requirement 2: Inter-Agent Communication

**User Story:** As a developer, I want agents to communicate through a structured message bus, so that multi-agent coordination follows realistic crew communication patterns.

#### Acceptance Criteria

1. THE Message_Bus SHALL route Agent_Messages to recipient agents based on the TO field, supporting a single callsign, a comma-separated list of callsigns, or the literal value ALL for broadcast to all registered agents
2. WHEN an Agent_Message is dispatched, THE Message_Bus SHALL deliver the message to all matching registered recipient agents within the same dispatch cycle
3. THE Agent_Message SHALL contain a from_callsign field (non-empty string matching a registered agent callsign), a to field (non-empty string), a body field (string with a maximum length of 4096 characters), and a priority field limited to one of ROUTINE, URGENT, or EMERGENCY
4. THE Message_Bus SHALL support observer subscriptions so that registered observers receive a copy of every dispatched message, including messages that trigger error conditions
5. IF recursive message dispatch exceeds a maximum depth of 25, THEN THE Message_Bus SHALL halt dispatch of the triggering message, discard that message, and notify observers with a depth-exceeded warning
6. WHEN multiple Agent_Messages are queued, THE Message_Bus SHALL deliver EMERGENCY messages before URGENT messages, and URGENT messages before ROUTINE messages
7. IF an Agent_Message references a TO callsign that is not registered with the Message_Bus, THEN THE Message_Bus SHALL discard the message for that unregistered recipient and notify observers with an undeliverable-message indication
8. IF an Agent_Message contains an empty body field or a body exceeding 4096 characters, THEN THE Message_Bus SHALL reject the message and notify observers with a validation-failure indication

### Requirement 3: Scenario-Driven Simulation

**User Story:** As a simulation operator, I want to define mission scenarios in YAML files, so that different mission profiles can be tested without code changes.

#### Acceptance Criteria

1. THE Scenario_Runner SHALL parse YAML scenario files that define an ordered list of mission phases, where each phase contains a name, a sequence of timed events with an at_time value specified in minutes, and an optional set of initial conditions defining starting agent states or simulation parameters
2. WHEN a scenario is loaded, THE Scenario_Runner SHALL validate that all referenced agent callsigns exist in the simulation's registered agents and that all event types map to a supported inject type (Agent_Message or phase-transition directive), rejecting the scenario before execution if validation fails
3. WHEN a timed event's at_time value is reached according to the scaled simulation clock, THE Scenario_Runner SHALL inject the event into the simulation as an Agent_Message addressed to the specified inject_to target agent or as a phase-transition directive processed by the Orchestrator
4. THE Scenario_Runner SHALL support a seconds_per_minute time-scale parameter with a value ranging from 0.0 to 60.0 inclusive, where 60.0 maps one simulated minute to 60 wall-clock seconds (real-time), 1.0 maps one simulated minute to 1 wall-clock second (60x speed), and 0.0 means no delay between events
5. THE Scenario_Runner SHALL execute mission phases sequentially, firing all timed events within a phase in at_time order and waiting for all injected messages to be delivered via the Message_Bus before advancing to the next phase
6. IF a YAML scenario file defines timed events within a phase that are not in ascending at_time order, THEN THE Scenario_Runner SHALL reject the scenario with a validation error indicating the out-of-order events before execution begins

### Requirement 4: Tool System

**User Story:** As a developer, I want domain-specific tools available to agents, so that agents can query aircraft systems, navigation data, weather, cargo status, and ATC services.

#### Acceptance Criteria

1. THE Simulation SHALL provide tool modules for aircraft systems, ATC services, cargo management, document retrieval, flight model, navigation, and weather
2. WHEN an Agent invokes a Tool, THE Tool SHALL return a dictionary containing at minimum a status field indicating success or failure and a data field containing the domain-specific result
3. THE Tool system SHALL use LangChain's tool interface (the @tool decorator or BaseTool subclass) so that each tool defines a typed input schema and is discoverable and schema-validated by the LangChain runtime
4. IF a Tool invocation fails due to invalid input or an internal error, THEN THE Tool SHALL return a dictionary with the status field set to indicate failure and an error_description field containing a human-readable explanation of the failure, rather than raising an unhandled exception
5. THE Simulation SHALL assign tools to agents based on role (e.g., navigation tools to Navigator, cargo tools to Loadmaster) such that each agent can only invoke tools assigned to its role
6. WHEN an Agent invokes a Tool, THE Tool SHALL complete execution and return a response within 30 seconds
7. IF a Tool invocation exceeds the 30-second timeout, THEN THE Tool SHALL return a timeout failure response following the same structured error format defined in criterion 4

### Requirement 5: Knowledge Base Integration

**User Story:** As a developer, I want agents to have access to SOP documents and mission briefings, so that agents make decisions grounded in realistic procedures.

#### Acceptance Criteria

1. THE Simulation SHALL include SOP markdown documents for each agent role (Aircraft Commander, Copilot, Navigator, Loadmaster, ATC)
2. THE Simulation SHALL include reference documents for ATC phraseology, checklists, emergency procedures, cargo manifest, and mission brief
3. WHEN an Agent is initialized, THE Simulation SHALL provide the agent with its role-specific SOP document and any shared reference documents applicable to that role (such as checklists, emergency procedures, or mission brief) by injecting the content into the Agent's system prompt or making it accessible via a document retrieval tool
4. THE knowledge base documents SHALL be stored as markdown files in a dedicated knowledge directory
5. IF a required knowledge base document is missing or unreadable at Agent initialization, THEN THE Simulation SHALL report an error indicating which document could not be loaded and prevent the agent from starting without its required knowledge base

### Requirement 6: Mission Phase Execution

**User Story:** As a simulation operator, I want the simulation to progress through realistic mission phases, so that the full airdrop mission lifecycle is modeled.

#### Acceptance Criteria

1. THE Simulation SHALL support the five standard mission phases in sequential order: Pre-Mission Planning, Engine Start and Departure, Enroute, DZ Approach and Airdrop, and Recovery and Landing
2. WHEN a Mission_Phase begins, THE Orchestrator SHALL send an Agent_Message via the Message_Bus to all agents indicating the new phase name and phase number
3. WHEN all events within a Mission_Phase are completed and no Agent_Messages remain pending delivery or processing in the Message_Bus, THE Orchestrator SHALL advance to the next Mission_Phase
4. IF an EMERGENCY event occurs during any Mission_Phase, THEN THE Orchestrator SHALL pause normal phase progression until the Aircraft_Commander agent sends an explicit message declaring the emergency resolved
5. IF a Mission_Phase does not complete within a configurable timeout (default: 300 seconds of simulated mission time), THEN THE Orchestrator SHALL log a phase-timeout warning and advance to the next Mission_Phase

### Requirement 7: Orchestration and Turn Management

**User Story:** As a developer, I want a central orchestrator managing agent interactions, so that the simulation progresses in a controlled and observable manner.

#### Acceptance Criteria

1. WHEN a simulation run begins, THE Orchestrator SHALL register all five agents (Aircraft_Commander, Copilot, Navigator, Loadmaster, ATC) with the Message_Bus under their callsigns and confirm each agent is ready to receive messages before proceeding
2. THE Orchestrator SHALL coordinate turn-taking using a fixed round-robin order across all registered agents within each simulation step, where a simulation step completes when every agent has had exactly one opportunity to process its pending messages
3. WHEN the simulation starts, THE Orchestrator SHALL initialize all agents, load the scenario via the Scenario_Runner, and begin execution of the first Mission_Phase
4. THE Orchestrator SHALL expose callback hooks that notify registered observers of simulation state changes including phase transitions, messages dispatched, and agent turn completions
5. WHEN all mission phases are complete, THE Orchestrator SHALL wait for all in-flight messages to be delivered and processed, shut down all agents, and produce a simulation summary containing total phases completed, total messages exchanged, total tool invocations, and per-agent message counts
6. IF an agent fails to initialize during simulation startup, THEN THE Orchestrator SHALL log the failure, halt the simulation, and report which agent failed and the reason for the failure

### Requirement 8: Message Logging and Observability

**User Story:** As a simulation operator, I want complete visibility into agent communications and decisions, so that I can analyze mission execution and agent behavior.

#### Acceptance Criteria

1. THE Simulation SHALL log all Agent_Messages with ISO 8601 millisecond-precision timestamps, sender, recipients, priority, and body content (truncated at 10,000 characters with a truncation indicator if exceeded), recorded in chronological order of dispatch
2. THE Simulation SHALL log all tool invocations with the invoking agent, tool name, input parameters, and output result, each field truncated at 10,000 characters with a truncation indicator if exceeded
3. WHEN the simulation completes, THE Simulation SHALL produce a JSON log file containing the complete communication and tool usage history, where each entry includes a sequential index and timestamp sufficient to reconstruct the chronological order of events
4. THE Simulation SHALL display agent communications to the console within 1 second of message dispatch, using the Rich library for formatted output that distinguishes sender, recipients, priority, and message body
5. IF a logging operation fails, THEN THE Simulation SHALL continue execution without data loss to the simulation state and SHALL write a warning to the console indicating which log entry could not be persisted

### Requirement 9: Configuration and Extensibility

**User Story:** As a developer, I want the simulation to be configurable and extensible, so that new scenarios, agents, or tools can be added without modifying core infrastructure.

#### Acceptance Criteria

1. THE Simulation SHALL allow the LLM provider and model to be configured via environment variables or a configuration file, where environment variables take precedence over configuration file values when both are present
2. THE Simulation SHALL require at minimum the following LLM configuration parameters: provider name, model name, and API key
3. WHEN a new agent role is added by extending the base agent class and registered with the Orchestrator, THE Orchestrator SHALL include the new agent in turn-taking, message routing, and phase notifications without modification to core infrastructure code
4. THE Simulation SHALL support adding new tools by implementing the LangChain tool interface and assigning them to agents via the configuration file, such that the assigned tools are available to the agent during execution
5. THE Simulation SHALL accept a scenario YAML file path via command-line argument or configuration file, enabling alternative scenarios to be loaded without code changes
6. IF a specified LLM provider or model configuration is missing or invalid, THEN THE Simulation SHALL report a descriptive error at startup before initializing agents

### Requirement 10: Error Handling and Resilience

**User Story:** As a simulation operator, I want the simulation to handle errors gracefully, so that transient failures do not crash the entire mission.

#### Acceptance Criteria

1. IF an Agent's LLM call fails with a transient error (timeout, rate limit, or server error), THEN THE Simulation SHALL retry the call with exponential backoff starting at 1 second base delay, doubling per attempt, up to a configurable maximum number of attempts (default: 3) and a maximum delay of 30 seconds between attempts
2. IF an Agent's LLM call fails with a non-transient error (authentication failure, invalid request), THEN THE Simulation SHALL not retry and SHALL immediately mark the agent as degraded
3. IF an Agent fails to respond after all retry attempts, THEN THE Simulation SHALL log the failure with the agent callsign and error reason, mark the agent as degraded, and continue the simulation with remaining agents where a degraded agent is excluded from turn-taking and does not receive new messages
4. IF a scenario file contains invalid YAML or references undefined agents, THEN THE Scenario_Runner SHALL report a validation error identifying the file location and the specific invalid element (line number or agent callsign) before simulation start and SHALL not begin execution
5. IF the Message_Bus encounters an undeliverable message (unknown recipient), THEN THE Message_Bus SHALL log a warning including the sender callsign and intended recipient, and discard the message without halting the simulation
6. IF a Tool invocation raises an exception during Agent execution, THEN THE Agent SHALL receive a structured error description containing the tool name and failure reason, and SHALL continue processing without terminating the simulation step

### Requirement 11: Project Structure and Dependencies

**User Story:** As a developer, I want a clean project structure with explicit dependencies, so that the project is easy to set up and maintain.

#### Acceptance Criteria

1. THE Simulation SHALL require Python 3.11 or higher and SHALL declare this minimum version constraint in pyproject.toml or setup metadata
2. IF a user attempts to install or run the Simulation with a Python version below 3.11, THEN THE Simulation SHALL fail with an error message indicating the minimum required Python version
3. THE Simulation SHALL use LangChain and LangGraph as the primary agent framework dependencies
4. THE Simulation SHALL use PyYAML for scenario file parsing
5. THE Simulation SHALL use the Rich library for formatted console output
6. THE Simulation SHALL organize source code into separate directories for agents, core infrastructure, knowledge, tools, and scenarios at the project root level
7. THE Simulation SHALL include a pyproject.toml or requirements.txt file specifying all runtime dependencies with minimum version bounds (using >= notation)
8. THE Simulation SHALL separate development and testing dependencies (such as pytest and pytest-asyncio) from runtime dependencies in the dependency specification file
