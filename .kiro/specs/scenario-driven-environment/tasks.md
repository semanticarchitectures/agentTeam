# Implementation Plan: Scenario-Driven Environment

## Overview

Replace random data generation in simulation tools with an authoritative, scenario-driven environment state system. Environmental conditions are defined in the scenario YAML file and served consistently to all agents via a centralized `EnvironmentStateStore`. This implementation creates the core state store, sensor noise utility, default values, extends the scenario schema, and refactors all tools to read from the store.

## Tasks

- [x] 1. Create core data models and environment state store
  - [x] 1.1 Create `core/environment.py` with dataclasses and EnvironmentStateStore
    - Define `WeatherState`, `AircraftState`, `WindsAloftBand` dataclasses
    - Implement `EnvironmentStateStore` class with `initialize()`, `update()`, `get_weather()`, `get_aircraft()`, `get_winds_at_altitude()`, `lock()`, `unlock()` methods
    - Implement module-level `set_active_store()` and `get_active_store()` accessor functions
    - Return `ToolResult` with status "failure" if queried before initialization
    - Raise `RuntimeError` if `update()` called while locked
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_

  - [x] 1.2 Write property test: Consistency (Property 1)
    - **Property 1: Within a single simulation step, all tool queries for the same parameter return the same authoritative base value**
    - **Validates: Requirements 1.2, 1.5**

  - [x] 1.3 Write property test: Phase Monotonicity (Property 3)
    - **Property 3: State only changes between steps, never during a step. Transitions are atomic.**
    - **Validates: Requirements 4.3, 1.5**

  - [x] 1.4 Write property test: Merge Semantics (Property 4)
    - **Property 4: Updating with partial environment preserves all unmentioned fields from prior state**
    - **Validates: Requirements 4.2, 2.6**

- [x] 2. Create sensor noise module
  - [x] 2.1 Create `core/sensor_noise.py` with `apply_noise()` function
    - Implement bounded noise: ±2% default (configurable 0–10%)
    - Implement threshold clamping logic to prevent crossing GO/NO-GO boundaries
    - Handle zero-value case with absolute offset ±0.5
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

  - [x] 2.2 Write property test: Threshold Clamping (Property 5)
    - **Property 5: Noise never moves a value across a GO/NO-GO boundary when the authoritative value is on the acceptable side**
    - **Validates: Requirements 5.2, 8.3**

  - [x] 2.3 Write unit tests for sensor noise edge cases
    - Test zero-value absolute offset behavior
    - Test noise within configurable bounds (0–10%)
    - Test clamping near threshold boundaries
    - _Requirements: 5.1, 5.3_

- [x] 3. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Create defaults and extend scenario models
  - [x] 4.1 Create `core/defaults.py` with default environment values
    - Implement `generate_default_weather()` returning values within existing random ranges (wind 5–20 kt, temp 10–20°C, vis 5–10 SM, wind dir 250–310°, altimeter 29.77–30.07 inHg)
    - Implement `generate_default_aircraft()` with sensible starting state
    - Implement `generate_default_winds_aloft()` with standard atmosphere bands
    - _Requirements: 7.1, 7.2_

  - [x] 4.2 Modify `core/models.py` to add `environment` field to `ScenarioPhase`
    - Add `environment: dict | None = None` field to `ScenarioPhase` dataclass
    - Preserve all existing fields and their defaults unchanged
    - _Requirements: 6.1, 7.3_

- [x] 5. Extend scenario runner with environment validation and parsing
  - [x] 5.1 Modify `core/scenario_runner.py` to validate environment sections
    - Add `_validate_environment()` method checking schema: only `weather`, `aircraft`, `winds_aloft` top-level keys allowed
    - Validate weather locations (`dz`, `enroute`, `home_base`) with required sub-fields and types
    - Validate winds_aloft as list of 1–20 band entries with required fields and ranges
    - Raise `ScenarioValidationError` with phase name, offending key, and reason on failure
    - Accept phases without `environment` section as valid
    - Require first phase to have weather definition if any environment sections exist
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 2.7, 4.5_

  - [x] 5.2 Modify `core/scenario_runner.py` `_parse()` to extract environment into ScenarioPhase
    - Parse `environment` key from each phase dict into `ScenarioPhase.environment`
    - Pass `None` when no environment section present
    - _Requirements: 6.1, 6.5_

  - [x] 5.3 Write unit tests for scenario runner environment validation
    - Test valid environment sections parse correctly
    - Test invalid keys raise ScenarioValidationError with proper message
    - Test missing required weather sub-fields raise errors
    - Test phases without environment sections accepted
    - Test out-of-range values rejected
    - _Requirements: 6.2, 6.3, 6.4, 6.5_

- [x] 6. Integrate environment store into orchestrator
  - [x] 6.1 Modify `core/orchestrator.py` to create and wire EnvironmentStateStore
    - Create `EnvironmentStateStore` in `__init__`
    - Call `set_active_store(store)` during initialization
    - In `_load_scenario()`: call `store.initialize()` with first phase environment (or defaults if none)
    - In `_run_phase()`: call `store.update(phase.environment)` before dispatching phase messages
    - In `_simulation_step()`: call `store.lock()` before round-robin loop and `store.unlock()` after
    - _Requirements: 1.3, 4.1, 4.3, 7.1_

- [x] 7. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Refactor weather tools to read from store
  - [x] 8.1 Modify `tools/weather.py` `get_dz_weather()` to read from store
    - Read weather from `get_active_store().get_weather("dz")`
    - Apply sensor noise to displayed numeric values (wind speed clamped ±0.9 kt near threshold)
    - Compute GO/NO-GO from authoritative values only (not noised values)
    - Include authoritative values and thresholds in response
    - Preserve existing function signature and return structure
    - _Requirements: 2.3, 8.1, 8.2, 8.3, 8.4, 8.5, 7.3, 7.4_

  - [x] 8.2 Modify `tools/weather.py` `get_weather_at_position()` to read from store
    - Read from `get_active_store().get_weather("enroute")` as default location
    - Apply sensor noise to numeric values
    - Preserve existing function signature and return structure
    - _Requirements: 2.4, 7.3, 7.4_

  - [x] 8.3 Modify `tools/weather.py` `get_winds_aloft()` to read from store
    - Read from `get_active_store().get_winds_at_altitude(altitude_ft)`
    - Apply sensor noise to wind speed and direction
    - Preserve existing function signature and return structure
    - _Requirements: 2.5, 7.3, 7.4_

  - [x] 8.4 Write property test: GO/NO-GO Integrity (Property 2)
    - **Property 2: If authoritative wind speed < 13 kt, `get_dz_weather()` always returns GO for wind criterion, regardless of noise**
    - **Validates: Requirements 8.1, 8.2**

- [x] 9. Refactor aircraft systems tools to read from store
  - [x] 9.1 Modify `tools/aircraft_systems.py` `get_aircraft_status()` to read from store
    - Read from `get_active_store().get_aircraft()`
    - Derive engine readings from `engines_status` field
    - Apply sensor noise (within ±2% tolerance)
    - Return failure if aircraft state not initialized
    - Preserve existing function signature and return structure
    - _Requirements: 3.2, 3.4, 3.7, 7.3, 7.4_

  - [x] 9.2 Modify `tools/aircraft_systems.py` `get_system_readings()` to read from store
    - Read from `get_active_store().get_aircraft()` for fuel/engine/flight control data
    - Apply sensor noise to numeric readings
    - Preserve existing function signature and return structure
    - _Requirements: 3.4, 7.3, 7.4_

  - [x] 9.3 Modify `tools/aircraft_systems.py` `set_configuration()` to write to store
    - Update aircraft state in the store when configuration changes
    - Maintain existing validation logic for allowed parameters and values
    - _Requirements: 3.2_

- [x] 10. Refactor flight model and navigation tools
  - [x] 10.1 Modify `tools/flight_model.py` `get_flight_parameters()` to read from store
    - Read altitude, airspeed, heading, vertical speed from `get_active_store().get_aircraft()`
    - Read wind data from `get_active_store().get_winds_at_altitude()`
    - Apply sensor noise to numeric values
    - Preserve existing function signature and return structure
    - _Requirements: 3.5, 7.3, 7.4_

  - [x] 10.2 Modify `tools/flight_model.py` `compute_descent_profile()` to use store altitude
    - Use `get_active_store().get_aircraft().altitude_ft` as current altitude
    - Apply noise to speed and fuel flow values
    - Preserve existing function signature and return structure
    - _Requirements: 3.5, 7.3, 7.4_

  - [x] 10.3 Modify `tools/navigation.py` `get_position()` to read from store
    - Read altitude, heading, airspeed from `get_active_store().get_aircraft()`
    - Apply sensor noise to numeric position data
    - Preserve existing function signature and return structure
    - _Requirements: 3.6, 7.3, 7.4_

- [x] 11. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 12. Add environment sections to scenario YAML
  - [x] 12.1 Modify `scenarios/airdrop_alpha.yaml` to add environment sections to all 5 phases
    - Phase 1 (Pre-Mission): Aircraft parked, engines off, DZ weather GO conditions (wind 12 kt)
    - Phase 2 (Engine Start): Engines starting/running, fuel 45000 lbs
    - Phase 3 (Enroute): FL240, 290 KIAS, fuel burning, winds aloft bands defined
    - Phase 4 (DZ Approach): Low level 2700 ft, 150 KIAS, airdrop config, DZ weather for GO/NO-GO
    - Phase 5 (Recovery): Post-drop climb, reduced fuel, home base weather
    - _Requirements: 2.1, 2.2, 3.1, 3.2, 4.1, 6.3, 6.4_

- [x] 13. Write integration and regression tests
  - [x] 13.1 Write integration test: full scenario load → phase transitions → consistent tool queries
    - Load airdrop_alpha.yaml with environment sections
    - Verify store initializes from first phase
    - Verify store updates on phase transitions
    - Verify tool queries return store values (not random)
    - _Requirements: 1.2, 2.2, 4.1, 4.3_

  - [x] 13.2 Write regression test: scenario without environment sections still works
    - Load a scenario YAML without any `environment` keys
    - Verify no validation errors raised
    - Verify tools return valid data with correct structure and field names
    - Verify defaults are used from `core/defaults.py`
    - _Requirements: 7.1, 7.2, 7.3, 7.4_

- [x] 14. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- All tool refactoring preserves existing function signatures for backward compatibility (Requirement 7.3)
- The `set_active_store()` / `get_active_store()` pattern is used because LangChain `@tool` functions are module-level and cannot accept constructor parameters

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1", "4.1"] },
    { "id": 1, "tasks": ["1.2", "1.3", "1.4", "2.2", "2.3", "4.2"] },
    { "id": 2, "tasks": ["5.1", "5.2"] },
    { "id": 3, "tasks": ["5.3", "6.1"] },
    { "id": 4, "tasks": ["8.1", "8.2", "8.3", "9.1", "9.2", "9.3", "10.1", "10.2", "10.3"] },
    { "id": 5, "tasks": ["8.4", "12.1"] },
    { "id": 6, "tasks": ["13.1", "13.2"] }
  ]
}
```
