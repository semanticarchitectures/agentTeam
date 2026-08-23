# Technical Design Document

## Overview

This design introduces an `EnvironmentStateStore` that serves as the single authoritative source of environmental truth for the simulation. The YAML scenario schema is extended with an `environment` section per phase. All tools (`weather.py`, `flight_model.py`, `aircraft_systems.py`, `navigation.py`) are refactored to read from the store instead of generating random values. Sensor noise is applied as a thin layer on top of authoritative values, bounded so it never contradicts GO/NO-GO decisions.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      Scenario YAML                           │
│  phases:                                                     │
│    - name: "Enroute"                                         │
│      environment:                                            │
│        weather: { dz: {...}, enroute: {...}, home_base: {...}}│
│        aircraft: { altitude_ft: 24000, fuel_lbs: 38000, ...} │
│        winds_aloft: [{ altitude_ft: 24000, ... }]            │
└──────────────────────────┬──────────────────────────────────┘
                           │ load/update on phase transition
                           ▼
┌─────────────────────────────────────────────────────────────┐
│              EnvironmentStateStore (core/environment.py)      │
│                                                              │
│  _weather: dict[str, WeatherState]    (keyed by location)    │
│  _aircraft: AircraftState                                    │
│  _winds_aloft: list[WindsAloftBand]                          │
│  _initialized: bool                                          │
│  _locked: bool  (locked during simulation steps)             │
│                                                              │
│  get_weather(location) -> WeatherState                       │
│  get_aircraft() -> AircraftState                             │
│  get_winds_aloft(altitude_ft) -> WindsAloftBand              │
│  update(phase_environment: dict) -> None                     │
│  lock() / unlock()                                           │
└──────────────────────────┬──────────────────────────────────┘
                           │ read (with sensor noise)
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                    Tools Layer                                │
│  weather.py:  get_dz_weather(), get_weather_at_position(),   │
│               get_winds_aloft()                               │
│  aircraft_systems.py: get_aircraft_status(),                 │
│               get_system_readings(), set_configuration()      │
│  flight_model.py: get_flight_parameters(),                   │
│               compute_descent_profile(), get_performance_data()│
│  navigation.py: get_position()                               │
└─────────────────────────────────────────────────────────────┘
```

## Components and Interfaces

### 1. EnvironmentStateStore (`core/environment.py`) — NEW

Central state container. Created once per simulation run and passed to tools via dependency injection.

```python
@dataclass
class WeatherState:
    wind_direction_deg: int
    wind_speed_kt: int
    gust_speed_kt: int | None
    visibility_sm: float
    ceiling_ft: int
    temperature_celsius: float
    altimeter_inhg: float
    precipitation: str = "none"
    hazards: list[str] = field(default_factory=list)

@dataclass
class AircraftState:
    altitude_ft: int
    airspeed_kias: int
    heading_deg: int
    fuel_lbs: int
    engines_status: str  # "off", "starting", "running"
    configuration: str   # "parked", "taxi", "clean", "airdrop", "approach", "landing"
    flap_deg: int = 0
    gear: str = "up"
    vertical_speed_fpm: int = 0

@dataclass
class WindsAloftBand:
    altitude_ft: int
    wind_direction_deg: int
    wind_speed_kt: int
    temperature_celsius: float | None = None
    turbulence: str = "none"

class EnvironmentStateStore:
    def __init__(self) -> None:
        self._weather: dict[str, WeatherState] = {}
        self._aircraft: AircraftState | None = None
        self._winds_aloft: list[WindsAloftBand] = []
        self._initialized: bool = False
        self._locked: bool = False
        self._noise_percent: float = 2.0  # default ±2%

    def initialize(self, environment: dict) -> None:
        """Load initial state from first phase environment section."""

    def update(self, environment: dict) -> None:
        """Merge new phase environment into current state (partial update)."""

    def get_weather(self, location: str = "dz") -> WeatherState:
        """Return authoritative weather for a location."""

    def get_aircraft(self) -> AircraftState:
        """Return authoritative aircraft state."""

    def get_winds_at_altitude(self, altitude_ft: int) -> WindsAloftBand:
        """Interpolate winds for the requested altitude from stored bands."""

    def lock(self) -> None:
        """Lock state for the duration of a simulation step."""

    def unlock(self) -> None:
        """Unlock state to allow updates between steps."""

    @property
    def is_initialized(self) -> bool:
        return self._initialized
```

### 2. Sensor Noise Module (`core/sensor_noise.py`) — NEW

A pure-function utility that applies bounded noise to numeric values.

```python
def apply_noise(
    value: float | int,
    noise_percent: float = 2.0,
    threshold: float | None = None,
    threshold_direction: str = "below",  # "below" means value must stay below threshold
) -> float:
    """Apply bounded sensor noise to a value.
    
    If threshold is set, clamps the result so it never crosses the threshold
    from the same side as the authoritative value.
    """
```

### 3. Scenario YAML Schema Extension

Each phase gains an optional `environment` key:

```yaml
phases:
  - name: "Pre-Mission Planning"
    number: 1
    environment:
      weather:
        dz:
          wind_direction_deg: 270
          wind_speed_kt: 12
          gust_speed_kt: 18
          visibility_sm: 7.0
          ceiling_ft: 3000
          temperature_celsius: 22.0
          altimeter_inhg: 29.92
        enroute:
          wind_direction_deg: 280
          wind_speed_kt: 15
          visibility_sm: 10.0
          ceiling_ft: 25000
          temperature_celsius: -35.0
          altimeter_inhg: 29.92
        home_base:
          wind_direction_deg: 250
          wind_speed_kt: 8
          visibility_sm: 5.0
          ceiling_ft: 2500
          temperature_celsius: 18.0
          altimeter_inhg: 29.92
      aircraft:
        altitude_ft: 0
        airspeed_kias: 0
        heading_deg: 240
        fuel_lbs: 45000
        engines_status: "off"
        configuration: "parked"
      winds_aloft:
        - altitude_ft: 5000
          wind_direction_deg: 260
          wind_speed_kt: 20
        - altitude_ft: 10000
          wind_direction_deg: 270
          wind_speed_kt: 30
        - altitude_ft: 24000
          wind_direction_deg: 280
          wind_speed_kt: 45
          temperature_celsius: -35.0
          turbulence: "none"
    initial_conditions:
      aircraft_state: "parked"
      engines: "off"
      location: "home_base"
    events:
      - ...
```

### 4. ScenarioRunner Modifications (`core/scenario_runner.py`)

- **Schema validation**: Add `_validate_environment()` method that checks the `environment` section against the defined schema (valid keys, types, ranges) during `load()`.
- **Parsing**: Extend `_parse()` to extract `environment` into `ScenarioPhase.environment: dict | None`.
- **Phase execution**: Before dispatching phase events, call `store.update(phase.environment)` if present.

### 5. ScenarioPhase Model Extension (`core/models.py`)

```python
@dataclass
class ScenarioPhase:
    name: str
    number: int
    events: list[ScenarioEvent]
    initial_conditions: dict = field(default_factory=dict)
    environment: dict | None = None  # NEW
```

### 6. Orchestrator Integration (`core/orchestrator.py`)

- Create `EnvironmentStateStore` in `__init__`.
- In `_load_scenario()`, after parsing, call `store.initialize()` with the first phase's environment.
- In `_run_phase()`, call `store.update(phase.environment)` before dispatching phase messages.
- In `_simulation_step()`, call `store.lock()` before the round-robin loop and `store.unlock()` after.
- Pass the store to agent tool constructors (see below).

### 7. Tool Refactoring

#### Dependency Injection Pattern

Tools need access to the `EnvironmentStateStore`. Since LangChain `@tool` functions are module-level, we use a module-level reference set during orchestrator init:

```python
# core/environment.py
_active_store: EnvironmentStateStore | None = None

def set_active_store(store: EnvironmentStateStore) -> None:
    global _active_store
    _active_store = store

def get_active_store() -> EnvironmentStateStore:
    if _active_store is None or not _active_store.is_initialized:
        raise RuntimeError("Environment state not initialized")
    return _active_store
```

#### weather.py Changes

- `get_dz_weather()`: Read from `get_active_store().get_weather("dz")`, apply sensor noise, compute GO/NO-GO from authoritative values (not noised values).
- `get_weather_at_position(lat, lon)`: Map position to nearest defined location or use "enroute" as default. Apply sensor noise.
- `get_winds_aloft(altitude_ft)`: Read from `get_active_store().get_winds_at_altitude(altitude_ft)`, interpolate between bands, apply noise.

#### aircraft_systems.py Changes

- `get_aircraft_status()`: Read engine status, fuel, etc. from `get_active_store().get_aircraft()`. Apply noise to numeric readings. Use aircraft `engines_status` to determine if engines are "operational" vs "off".
- `get_system_readings(system)`: Same pattern — derive from store state.
- `set_configuration()`: Write to the store (updates configuration state).

#### flight_model.py Changes

- `get_flight_parameters()`: Derive all values from `get_active_store().get_aircraft()` and weather. Apply noise.
- `compute_descent_profile()`: Use store's current altitude as starting point.
- `get_performance_data()`: Static reference data, noise on speeds/fuel flow only.

#### navigation.py Changes

- `get_position()`: Return position derived from store's aircraft state (altitude, heading, airspeed + computed lat/lon from route).

### 8. Backward Compatibility (`core/defaults.py`) — NEW

When no `environment` section exists, generate sensible defaults matching current random ranges:

```python
def generate_default_weather() -> dict:
    """Generate weather defaults matching current random ranges."""
    return {
        "dz": {
            "wind_direction_deg": 270,
            "wind_speed_kt": 10,
            "gust_speed_kt": None,
            "visibility_sm": 7.0,
            "ceiling_ft": 5000,
            "temperature_celsius": 15.0,
            "altimeter_inhg": 29.92,
        },
        "enroute": { ... },
        "home_base": { ... },
    }

def generate_default_aircraft() -> dict:
    """Generate aircraft state defaults."""
    return {
        "altitude_ft": 0,
        "airspeed_kias": 0,
        "heading_deg": 0,
        "fuel_lbs": 35000,
        "engines_status": "off",
        "configuration": "parked",
    }
```

## Data Models

### WeatherState

| Field | Type | Description |
|-------|------|-------------|
| wind_direction_deg | int (0–360) | Wind direction in degrees true |
| wind_speed_kt | int (0–199) | Sustained wind speed in knots |
| gust_speed_kt | int \| None | Gust speed, null if no gusts |
| visibility_sm | float (0–50) | Visibility in statute miles |
| ceiling_ft | int (0–99999) | Cloud ceiling in feet AGL |
| temperature_celsius | float | Surface temperature |
| altimeter_inhg | float | Altimeter setting in inches Hg |
| precipitation | str | "none", "light rain", "mist", etc. |
| hazards | list[str] | Active hazards list |

### AircraftState

| Field | Type | Description |
|-------|------|-------------|
| altitude_ft | int | Current altitude MSL |
| airspeed_kias | int | Indicated airspeed |
| heading_deg | int (0–360) | Magnetic heading |
| fuel_lbs | int | Total fuel remaining |
| engines_status | str | "off", "starting", "running" |
| configuration | str | "parked", "taxi", "clean", "airdrop", "approach", "landing" |
| flap_deg | int | Flap setting in degrees |
| gear | str | "up" or "down" |
| vertical_speed_fpm | int | Vertical speed in feet per minute |

### WindsAloftBand

| Field | Type | Description |
|-------|------|-------------|
| altitude_ft | int (0–60000) | Altitude of the band |
| wind_direction_deg | int (0–360) | Wind direction at altitude |
| wind_speed_kt | int (0–199) | Wind speed at altitude |
| temperature_celsius | float \| None | Temperature at altitude |
| turbulence | str | "none", "light", "moderate", "severe" |

## Correctness Properties

Property 1: Consistency — Within a single simulation step, all tool queries for the same parameter return the same authoritative base value (noise may differ).
**Validates: Requirements 1.2, 1.5**

Property 2: GO/NO-GO Integrity — If authoritative wind speed < 13 kt, `get_dz_weather()` always returns GO for wind criterion, regardless of noise.
**Validates: Requirements 8.1, 8.2**

Property 3: Phase Monotonicity — State only changes between steps, never during a step. Transitions are atomic.
**Validates: Requirements 4.3, 1.5**

Property 4: Merge Semantics — Updating with partial environment preserves all unmentioned fields from prior state.
**Validates: Requirements 4.2, 2.6**

Property 5: Threshold Clamping — Noise never moves a value across a GO/NO-GO boundary when the authoritative value is on the acceptable side.
**Validates: Requirements 5.2, 8.3**

## Error Handling

| Condition | Behavior |
|-----------|----------|
| Tool called before store initialized | Return ToolResult with status="failure", error describing uninitialized state |
| Invalid environment schema in YAML | Raise ScenarioValidationError during load with phase name and field details |
| Unknown location key in weather query | Fall back to "enroute" weather; if none, return failure |
| Altitude requested outside defined bands | Extrapolate from nearest band with warning in data |
| Phase environment has invalid type for field | Raise ScenarioValidationError during load with field name and expected type |
| Store update called while locked | Raise RuntimeError (programming error — should never occur in correct orchestration) |

## Data Flow

1. **Startup**: Orchestrator creates `EnvironmentStateStore`, calls `set_active_store(store)`.
2. **Scenario load**: First phase `environment` → `store.initialize()`.
3. **Phase transition**: New phase `environment` → `store.update()` (merges, preserves omitted fields).
4. **Simulation step**: `store.lock()` → agents take turns → tools call `get_active_store()` → read + noise → `store.unlock()`.
5. **GO/NO-GO**: `get_dz_weather()` reads authoritative wind speed from store, compares against 13 kt threshold. Noise is applied to the *displayed* value only; the determination uses the raw authoritative value.

## File Changes Summary

| File | Action | Description |
|------|--------|-------------|
| `core/environment.py` | CREATE | EnvironmentStateStore class, state dataclasses, module-level accessor |
| `core/sensor_noise.py` | CREATE | Noise application utility with threshold clamping |
| `core/defaults.py` | CREATE | Default environment values for backward compatibility |
| `core/models.py` | MODIFY | Add `environment: dict \| None` to ScenarioPhase |
| `core/scenario_runner.py` | MODIFY | Add environment validation and parsing |
| `core/orchestrator.py` | MODIFY | Create store, wire phase transitions, lock/unlock per step |
| `tools/weather.py` | MODIFY | Replace random with store reads + noise |
| `tools/aircraft_systems.py` | MODIFY | Replace random with store reads + noise |
| `tools/flight_model.py` | MODIFY | Replace random with store reads + noise |
| `tools/navigation.py` | MODIFY | Position reads from store |
| `scenarios/airdrop_alpha.yaml` | MODIFY | Add `environment` sections to all 5 phases |
| `tests/test_environment.py` | CREATE | Unit tests for EnvironmentStateStore |
| `tests/test_sensor_noise.py` | CREATE | Unit tests for noise clamping behavior |

## Testing Strategy

- **Unit tests**: EnvironmentStateStore initialization, update/merge, lock semantics, error on uninitialized access.
- **Sensor noise tests**: Boundary clamping, zero-value handling, threshold protection.
- **Integration tests**: Full scenario load → phase transitions → tool queries return consistent values.
- **Regression tests**: Run existing scenario without `environment` sections — verify tools still return valid data with same structure.
- **GO/NO-GO property test**: For any wind speed < 13 kt defined in scenario, `get_dz_weather()` must always return GO regardless of noise.
