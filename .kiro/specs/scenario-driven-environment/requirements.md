# Requirements Document

## Introduction

This feature replaces the current random data generation in simulation tools (weather, aircraft systems, navigation, flight model) with an authoritative, scenario-driven environment state system. Environmental conditions are defined in the scenario YAML file and served consistently to all agents via a centralized state store. Conditions may evolve across mission phases but always remain deterministic and internally consistent.

## Glossary

- **Environment_State_Store**: A centralized in-memory object that holds the current authoritative state of all environmental conditions (weather, aircraft systems, navigation position, flight parameters) for the simulation.
- **Scenario_Definition**: The YAML file that defines mission phases, events, and environment conditions for a simulation run.
- **Tool**: A LangChain tool function that agents invoke to query simulation state (e.g., `get_dz_weather`, `get_position`, `get_aircraft_status`).
- **Phase**: A named stage of the mission (e.g., "Enroute", "DZ Approach and Airdrop") defined in the Scenario_Definition.
- **Agent**: An LLM-powered crew member (Aircraft Commander, Copilot, Navigator, Loadmaster, ATC) that participates in the simulation.
- **Orchestrator**: The central coordinator that manages agent lifecycle, turn-taking, and phase progression.
- **Scenario_Runner**: The component that parses YAML scenario files and fires timed events into the message bus.
- **CARP**: Computed Air Release Point — the optimal release point for an airdrop based on wind, altitude, and airspeed.
- **Sensor_Noise**: Small, bounded random perturbations applied to readings to simulate realistic instrument variation without contradicting the authoritative state.

## Requirements

### Requirement 1: Environment State Store

**User Story:** As a simulation developer, I want a single authoritative source of truth for all environmental state, so that all agents receive consistent data when they query the environment.

#### Acceptance Criteria

1. THE Environment_State_Store SHALL hold the current values for weather conditions, aircraft systems state, aircraft position, and flight parameters, where each domain contains at least one key-value pair and no domain is empty.
2. WHEN multiple Tools query the Environment_State_Store within the same simulation step, THE Environment_State_Store SHALL return the same authoritative values to each Tool for the duration of that step.
3. THE Environment_State_Store SHALL be initialized with values for all four state domains before the first simulation phase begins and after all agents have been registered.
4. IF the Environment_State_Store is queried before initialization is complete, THEN THE Environment_State_Store SHALL return a ToolResult with status "failure" and an error_description indicating the state is not yet available.
5. WHEN a new simulation step begins, THE Environment_State_Store SHALL accept state updates only between steps and hold all values constant for the duration of the active step.
6. IF any of the four state domains contains no data at the end of initialization, THEN THE Environment_State_Store SHALL return a ToolResult with status "failure" and an error_description indicating which domain failed to initialize.

### Requirement 2: Scenario-Defined Weather State

**User Story:** As a scenario author, I want to define weather conditions in the scenario YAML file, so that weather data returned by tools matches the mission narrative.

#### Acceptance Criteria

1. THE Scenario_Definition SHALL support a structured `environment` section within each phase that specifies weather conditions including wind direction (integer, 0–360 degrees), wind speed (integer, 0–199 knots), gust speed (integer, or null if no gusts), visibility (decimal, in statute miles), ceiling (integer, in feet AGL), temperature (decimal, in degrees Celsius), and altimeter setting (decimal, in inches of mercury).
2. WHEN a phase begins and that phase's `environment` section is present, THE Scenario_Runner SHALL load the weather conditions from that phase's `environment` section into the Environment_State_Store, replacing any previously stored weather state.
3. WHEN the `get_dz_weather` Tool is invoked, THE Tool SHALL return weather values that exactly match the corresponding fields currently held in the Environment_State_Store rather than randomly generated values.
4. WHEN the `get_weather_at_position` Tool is invoked, THE Tool SHALL return weather values that exactly match the corresponding fields currently held in the Environment_State_Store rather than randomly generated values.
5. WHEN the `get_winds_aloft` Tool is invoked, THE Tool SHALL return wind direction and wind speed values from the Environment_State_Store rather than randomly generated values, using the stored surface wind as the baseline for the requested altitude.
6. IF a phase begins and that phase does not contain an `environment` section, THEN THE Scenario_Runner SHALL retain the most recently loaded weather state in the Environment_State_Store without modification.
7. IF the first phase of a scenario does not contain an `environment` section, THEN THE Scenario_Runner SHALL report a validation error indicating that the initial phase requires weather definition.

### Requirement 3: Scenario-Defined Aircraft State

**User Story:** As a scenario author, I want to define aircraft system states per phase, so that aircraft readings align with the mission phase (e.g., engines off during pre-mission, fuel decreasing during flight).

#### Acceptance Criteria

1. THE Scenario_Definition SHALL support aircraft state parameters within each phase's `environment` section including engine status, fuel quantity, altitude, airspeed, heading, and configuration.
2. WHEN a phase begins, THE Scenario_Runner SHALL load aircraft state from the phase definition into the Environment_State_Store, replacing any previously stored aircraft state values for the same parameters.
3. IF a phase definition omits one or more aircraft state parameters, THEN THE Scenario_Runner SHALL retain the last-loaded values for those parameters in the Environment_State_Store.
4. WHEN the `get_aircraft_status` Tool is invoked, THE Tool SHALL return aircraft system values that match the corresponding values in the Environment_State_Store within a tolerance of no more than 2% of the stored value.
5. WHEN the `get_flight_parameters` Tool is invoked, THE Tool SHALL return flight parameter values that match the corresponding values in the Environment_State_Store within a tolerance of no more than 2% of the stored value.
6. WHEN the `get_position` Tool is invoked, THE Tool SHALL return position data that matches the corresponding values in the Environment_State_Store within a tolerance of no more than 2% of the stored value.
7. IF a tool is invoked and no aircraft state has been loaded into the Environment_State_Store for the requested parameters, THEN THE Tool SHALL return a failure status with an error message indicating that aircraft state is not yet initialized.

### Requirement 4: Phase-Based State Transitions

**User Story:** As a scenario author, I want environmental conditions to change when the simulation transitions between phases, so that the environment evolves realistically with the mission (e.g., fuel burns off, weather changes at DZ).

#### Acceptance Criteria

1. WHEN the Orchestrator transitions from one phase to the next, THE Scenario_Runner SHALL update the Environment_State_Store with all key-value pairs defined in the new phase's `environment` section within 1 second of the transition event.
2. IF a phase's `environment` section omits a parameter that was set in a previous phase, THEN THE Environment_State_Store SHALL retain the most recently set value for that parameter.
3. WHEN a phase transition occurs, THE Environment_State_Store SHALL apply the new phase's values before any Agent takes a turn in the new phase.
4. IF the first phase omits a parameter that no prior phase has defined, THEN THE Environment_State_Store SHALL not contain an entry for that parameter and agents querying it SHALL receive a response indicating the parameter is undefined.
5. IF a phase's `environment` section contains a value that cannot be parsed or is of an unexpected type, THEN THE Scenario_Runner SHALL reject the phase transition and report a validation error indicating the invalid parameter name and reason for rejection.

### Requirement 5: Sensor Noise

**User Story:** As a simulation developer, I want tools to apply small bounded noise to readings, so that instrument displays appear realistic without contradicting the scenario's authoritative state.

#### Acceptance Criteria

1. WHEN a Tool returns a numeric value from the Environment_State_Store, THE Tool SHALL apply Sensor_Noise by adding a uniformly distributed random offset within a configurable bound (default ±2% of the authoritative value, configurable from 0% to 10%).
2. IF the authoritative value is within the acceptable range of a GO/NO-GO threshold, THEN THE Tool SHALL clamp the noised value so that it does not cross that threshold.
3. IF the authoritative value is zero, THEN THE Tool SHALL apply Sensor_Noise as an absolute offset within ±0.5 of the base unit for that parameter rather than a percentage.
4. WHEN two different Agents query the same Tool within the same simulation step, THE Tool MAY return different Sensor_Noise offsets but the authoritative base value retrieved from the Environment_State_Store SHALL be identical for both queries.

### Requirement 6: Scenario YAML Schema Extension

**User Story:** As a scenario author, I want a clear, validated schema for specifying environment state in YAML, so that I can author scenarios without ambiguity.

#### Acceptance Criteria

1. WHEN a scenario file is loaded, THE Scenario_Runner SHALL validate the `environment` section of each phase against the defined schema, accepting only the recognized top-level keys: `weather` and `winds_aloft`.
2. IF the `environment` section contains a key other than `weather` or `winds_aloft`, or a required sub-field is missing or of the wrong type, THEN THE Scenario_Runner SHALL raise a ScenarioValidationError whose message includes the phase name, the offending key or field name, and the reason for rejection.
3. THE Scenario_Definition SHALL support specifying weather for each of the following locations within the same phase: `dz`, `enroute`, and `home_base`. Each location entry SHALL require at minimum: `wind_direction_deg` (integer 0–360), `wind_speed_kt` (integer 0–199), `ceiling_ft` (integer 0–99999), and `visibility_sm` (number 0–50).
4. THE Scenario_Definition SHALL support specifying winds aloft as a list of 1 to 20 altitude band entries within the same phase. Each band entry SHALL require: `altitude_ft` (integer 0–60000), `wind_direction_deg` (integer 0–360), and `wind_speed_kt` (integer 0–199).
5. IF the `environment` section is absent from a phase, THEN THE Scenario_Runner SHALL accept the phase as valid and apply no environment state for that phase.

### Requirement 7: Backward Compatibility

**User Story:** As a simulation developer, I want existing scenarios without an `environment` section to continue working, so that the system does not break existing scenario files.

#### Acceptance Criteria

1. IF a phase in the Scenario_Definition does not contain an `environment` section, THEN THE Environment_State_Store SHALL use default values that fall within the random generation ranges already defined by the tool implementations (e.g., wind speed 5–20 knots, temperature 10–20 °C, visibility 5–10 statute miles, wind direction 250–310 degrees, altimeter 29.77–30.07 inHg).
2. WHEN a scenario file that contains only the required top-level keys (`name`, `phases`) and valid phase structures but no `environment` sections is loaded, THE Scenario_Runner SHALL not raise a validation error and SHALL parse the file into a valid Scenario object.
3. THE Tool function signatures (function names, parameter names, parameter order, parameter types, and return type structure) SHALL remain unchanged from their pre-environment-feature definitions so that existing agent prompts and tool bindings continue to function without modification.
4. WHEN a scenario file without `environment` sections is executed, THE simulation tools SHALL produce output whose structure and field names are identical to the output produced before the environment feature was introduced.

### Requirement 8: Airdrop GO/NO-GO Consistency

**User Story:** As a scenario author, I want the GO/NO-GO weather assessment to always align with the scenario-defined conditions, so that agents never receive contradictory guidance about mission feasibility.

#### Acceptance Criteria

1. WHEN the `get_dz_weather` Tool computes the airdrop weather assessment, THE Tool SHALL derive the GO/NO-GO determination by comparing the authoritative wind speed, visibility, and ceiling values from the Environment_State_Store against the fixed thresholds (surface wind ≤ 13 knots, visibility ≥ 3.0 statute miles, ceiling ≥ 1500 ft AGL).
2. IF the Scenario_Definition specifies DZ surface winds of 12 knots (below the 13-knot limit), THEN THE `get_dz_weather` Tool SHALL return a GO recommendation for the wind criterion, and the reported wind speed value SHALL be 12 knots.
3. THE Sensor_Noise applied to wind speed SHALL be constrained such that the displayed wind value never crosses a GO/NO-GO threshold boundary when the authoritative wind speed is at least 1 knot below or above that threshold; specifically, the maximum noise magnitude SHALL NOT exceed ±0.9 knots.
4. IF the authoritative wind speed from the Environment_State_Store is within 1 knot of the 13-knot GO/NO-GO threshold (12.1 to 13.9 knots inclusive), THEN THE `get_dz_weather` Tool SHALL use the authoritative value without applying Sensor_Noise for the GO/NO-GO determination, even if a noised value is displayed separately.
5. WHEN the `get_dz_weather` Tool returns a GO or NO-GO recommendation, THE Tool SHALL include in its response the authoritative values used for the determination (wind speed in knots, visibility in statute miles, ceiling in feet AGL) and the threshold each was compared against.
