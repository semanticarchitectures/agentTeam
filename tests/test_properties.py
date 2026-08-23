"""Property-based tests for EnvironmentStateStore correctness properties.

Uses Hypothesis to validate universal properties that must hold across all inputs.
"""

from hypothesis import given, strategies as st

from core.environment import (
    AircraftState,
    EnvironmentStateStore,
    WeatherState,
    WindsAloftBand,
)


# --- Strategies for generating valid environment data ---

weather_strategy = st.fixed_dictionaries(
    {
        "wind_direction_deg": st.integers(min_value=0, max_value=360),
        "wind_speed_kt": st.integers(min_value=0, max_value=199),
        "gust_speed_kt": st.one_of(st.none(), st.integers(min_value=0, max_value=199)),
        "visibility_sm": st.floats(min_value=0.0, max_value=50.0),
        "ceiling_ft": st.integers(min_value=0, max_value=99999),
        "temperature_celsius": st.floats(
            min_value=-60.0, max_value=60.0, allow_nan=False, allow_infinity=False
        ),
        "altimeter_inhg": st.floats(
            min_value=28.0, max_value=31.0, allow_nan=False, allow_infinity=False
        ),
    }
)

aircraft_strategy = st.fixed_dictionaries(
    {
        "altitude_ft": st.integers(min_value=0, max_value=60000),
        "airspeed_kias": st.integers(min_value=0, max_value=500),
        "heading_deg": st.integers(min_value=0, max_value=360),
        "fuel_lbs": st.integers(min_value=0, max_value=100000),
        "engines_status": st.sampled_from(["off", "starting", "running"]),
        "configuration": st.sampled_from(
            ["parked", "taxi", "clean", "airdrop", "approach", "landing"]
        ),
    }
)

environment_strategy = st.fixed_dictionaries(
    {
        "weather": st.fixed_dictionaries({"dz": weather_strategy}),
        "aircraft": aircraft_strategy,
    }
)

# --- Wind band and full environment strategies (includes winds_aloft) ---

wind_band_strategy = st.fixed_dictionaries(
    {
        "altitude_ft": st.integers(min_value=0, max_value=60000),
        "wind_direction_deg": st.integers(min_value=0, max_value=360),
        "wind_speed_kt": st.integers(min_value=0, max_value=199),
        "temperature_celsius": st.one_of(
            st.none(),
            st.floats(min_value=-80.0, max_value=60.0, allow_nan=False, allow_infinity=False),
        ),
        "turbulence": st.sampled_from(["none", "light", "moderate", "severe"]),
    }
)

# Generate 1-5 wind bands with distinct altitudes
winds_aloft_strategy = st.lists(
    wind_band_strategy, min_size=1, max_size=5
).map(
    lambda bands: sorted(
        [{**b, "altitude_ft": b["altitude_ft"] + i * 1000} for i, b in enumerate(bands)],
        key=lambda b: b["altitude_ft"],
    )
)

# Full environment strategy including winds_aloft for Property 1 tests
full_environment_strategy = st.fixed_dictionaries(
    {
        "weather": st.fixed_dictionaries(
            {"dz": weather_strategy, "enroute": weather_strategy}
        ),
        "aircraft": aircraft_strategy,
        "winds_aloft": winds_aloft_strategy,
    }
)


# --- Full aircraft strategy (includes optional fields) ---

ENGINES_STATUS_VALUES = ["off", "starting", "running"]
CONFIGURATION_VALUES = ["parked", "taxi", "clean", "airdrop", "approach", "landing"]
GEAR_VALUES = ["up", "down"]

AIRCRAFT_FIELDS = [
    "altitude_ft",
    "airspeed_kias",
    "heading_deg",
    "fuel_lbs",
    "engines_status",
    "configuration",
    "flap_deg",
    "gear",
    "vertical_speed_fpm",
]

full_aircraft_strategy = st.fixed_dictionaries(
    {
        "altitude_ft": st.integers(min_value=0, max_value=60000),
        "airspeed_kias": st.integers(min_value=0, max_value=500),
        "heading_deg": st.integers(min_value=0, max_value=360),
        "fuel_lbs": st.integers(min_value=0, max_value=100000),
        "engines_status": st.sampled_from(ENGINES_STATUS_VALUES),
        "configuration": st.sampled_from(CONFIGURATION_VALUES),
        "flap_deg": st.integers(min_value=0, max_value=40),
        "gear": st.sampled_from(GEAR_VALUES),
        "vertical_speed_fpm": st.integers(min_value=-6000, max_value=6000),
    }
)

partial_aircraft_strategy = st.fixed_dictionaries(
    {},
    optional={
        "altitude_ft": st.integers(min_value=0, max_value=60000),
        "airspeed_kias": st.integers(min_value=0, max_value=500),
        "heading_deg": st.integers(min_value=0, max_value=360),
        "fuel_lbs": st.integers(min_value=0, max_value=100000),
        "engines_status": st.sampled_from(ENGINES_STATUS_VALUES),
        "configuration": st.sampled_from(CONFIGURATION_VALUES),
        "flap_deg": st.integers(min_value=0, max_value=40),
        "gear": st.sampled_from(GEAR_VALUES),
        "vertical_speed_fpm": st.integers(min_value=-6000, max_value=6000),
    },
).filter(lambda d: 0 < len(d) < len(AIRCRAFT_FIELDS))


# --- Property 3: Phase Monotonicity ---
# State only changes between steps, never during a step. Transitions are atomic.
# Validates: Requirements 4.3, 1.5


@given(
    initial_env=environment_strategy,
    update_env=environment_strategy,
)
def test_phase_monotonicity_locked_store_rejects_updates(
    initial_env: dict,
    update_env: dict,
) -> None:
    """**Validates: Requirements 4.3, 1.5**

    Property 3: Once the store is locked (simulating a step in progress),
    calling update() raises RuntimeError — proving state cannot change during a step.
    Between steps (unlocked), update() succeeds and changes are applied atomically.
    """
    store = EnvironmentStateStore()
    store.initialize(initial_env)

    # Lock the store (simulating a simulation step in progress)
    store.lock()
    assert store.is_locked

    # While locked, update() must raise RuntimeError — state cannot change during a step
    raised = False
    try:
        store.update(update_env)
    except RuntimeError:
        raised = True
    assert raised, "update() must raise RuntimeError while the store is locked"

    # Verify state was NOT mutated by the rejected update
    weather_after_lock = store.get_weather("dz")
    assert weather_after_lock.wind_speed_kt == initial_env["weather"]["dz"]["wind_speed_kt"]
    assert weather_after_lock.ceiling_ft == initial_env["weather"]["dz"]["ceiling_ft"]

    aircraft_after_lock = store.get_aircraft()
    assert aircraft_after_lock.altitude_ft == initial_env["aircraft"]["altitude_ft"]
    assert aircraft_after_lock.fuel_lbs == initial_env["aircraft"]["fuel_lbs"]

    # Unlock the store (between steps)
    store.unlock()
    assert not store.is_locked

    # Between steps, update() succeeds
    store.update(update_env)

    # Verify the update was applied atomically — all fields changed together
    weather_after_update = store.get_weather("dz")
    assert weather_after_update.wind_direction_deg == update_env["weather"]["dz"]["wind_direction_deg"]
    assert weather_after_update.wind_speed_kt == update_env["weather"]["dz"]["wind_speed_kt"]
    assert weather_after_update.visibility_sm == update_env["weather"]["dz"]["visibility_sm"]
    assert weather_after_update.ceiling_ft == update_env["weather"]["dz"]["ceiling_ft"]
    assert weather_after_update.temperature_celsius == update_env["weather"]["dz"]["temperature_celsius"]
    assert weather_after_update.altimeter_inhg == update_env["weather"]["dz"]["altimeter_inhg"]

    aircraft_after_update = store.get_aircraft()
    assert aircraft_after_update.altitude_ft == update_env["aircraft"]["altitude_ft"]
    assert aircraft_after_update.airspeed_kias == update_env["aircraft"]["airspeed_kias"]
    assert aircraft_after_update.heading_deg == update_env["aircraft"]["heading_deg"]
    assert aircraft_after_update.fuel_lbs == update_env["aircraft"]["fuel_lbs"]
    assert aircraft_after_update.engines_status == update_env["aircraft"]["engines_status"]
    assert aircraft_after_update.configuration == update_env["aircraft"]["configuration"]


# --- Property 4: Merge Semantics ---
# Updating with partial environment preserves all unmentioned fields from prior state.
# Validates: Requirements 4.2, 2.6


@given(
    initial_aircraft=full_aircraft_strategy,
    partial_update=partial_aircraft_strategy,
)
def test_merge_semantics_partial_update_preserves_omitted_fields(
    initial_aircraft: dict,
    partial_update: dict,
) -> None:
    """**Validates: Requirements 4.2, 2.6**

    Property 4: When update() is called with a partial aircraft dict,
    all fields not present in the update retain their prior values,
    and updated fields take the new values.
    """
    # Initialize store with full aircraft state
    store = EnvironmentStateStore()
    store.initialize(
        {
            "weather": {
                "dz": {
                    "wind_direction_deg": 270,
                    "wind_speed_kt": 10,
                    "gust_speed_kt": None,
                    "visibility_sm": 7.0,
                    "ceiling_ft": 3000,
                    "temperature_celsius": 15.0,
                    "altimeter_inhg": 29.92,
                }
            },
            "aircraft": initial_aircraft,
        }
    )

    # Capture state before partial update
    aircraft_before = store.get_aircraft()
    assert isinstance(aircraft_before, AircraftState)

    # Record all field values before update
    values_before = {field: getattr(aircraft_before, field) for field in AIRCRAFT_FIELDS}

    # Apply partial update
    store.update({"aircraft": partial_update})

    # Get state after update
    aircraft_after = store.get_aircraft()
    assert isinstance(aircraft_after, AircraftState)

    # Assert: updated fields have new values
    for field_name, new_value in partial_update.items():
        actual = getattr(aircraft_after, field_name)
        assert actual == new_value, (
            f"Updated field '{field_name}' should be {new_value}, got {actual}"
        )

    # Assert: omitted fields retain their original values
    omitted_fields = set(AIRCRAFT_FIELDS) - set(partial_update.keys())
    for field_name in omitted_fields:
        original_value = values_before[field_name]
        actual = getattr(aircraft_after, field_name)
        assert actual == original_value, (
            f"Omitted field '{field_name}' should remain {original_value}, got {actual}"
        )


# =============================================================================
# Property 1: Consistency
# Within a single simulation step, all tool queries for the same parameter
# return the same authoritative base value.
# **Validates: Requirements 1.2, 1.5**
# =============================================================================


@given(env_data=full_environment_strategy)
def test_consistency_weather_queries_return_same_value_when_locked(
    env_data: dict,
) -> None:
    """**Validates: Requirements 1.2, 1.5**

    Property 1: Multiple get_weather() calls for the same location return
    identical WeatherState within a locked (active) simulation step.
    """
    store = EnvironmentStateStore()
    store.initialize(env_data)
    store.lock()

    # Query weather multiple times for the same location
    result_1 = store.get_weather("dz")
    result_2 = store.get_weather("dz")
    result_3 = store.get_weather("dz")

    assert isinstance(result_1, WeatherState)
    assert result_1 == result_2
    assert result_2 == result_3


@given(env_data=full_environment_strategy)
def test_consistency_aircraft_queries_return_same_value_when_locked(
    env_data: dict,
) -> None:
    """**Validates: Requirements 1.2, 1.5**

    Property 1: Multiple get_aircraft() calls return identical AircraftState
    within a locked (active) simulation step.
    """
    store = EnvironmentStateStore()
    store.initialize(env_data)
    store.lock()

    result_1 = store.get_aircraft()
    result_2 = store.get_aircraft()
    result_3 = store.get_aircraft()

    assert isinstance(result_1, AircraftState)
    assert result_1 == result_2
    assert result_2 == result_3


@given(env_data=full_environment_strategy)
def test_consistency_winds_at_altitude_return_same_value_when_locked(
    env_data: dict,
) -> None:
    """**Validates: Requirements 1.2, 1.5**

    Property 1: Multiple get_winds_at_altitude() calls for the same altitude
    return identical WindsAloftBand within a locked (active) simulation step.
    """
    store = EnvironmentStateStore()
    store.initialize(env_data)
    store.lock()

    # Use the altitude of the first defined band for a deterministic query
    query_altitude = env_data["winds_aloft"][0]["altitude_ft"]

    result_1 = store.get_winds_at_altitude(query_altitude)
    result_2 = store.get_winds_at_altitude(query_altitude)
    result_3 = store.get_winds_at_altitude(query_altitude)

    assert isinstance(result_1, WindsAloftBand)
    assert result_1 == result_2
    assert result_2 == result_3


@given(
    env_data=full_environment_strategy,
    altitude=st.integers(min_value=0, max_value=60000),
)
def test_consistency_winds_interpolation_deterministic_when_locked(
    env_data: dict, altitude: int
) -> None:
    """**Validates: Requirements 1.2, 1.5**

    Property 1: Winds interpolation for any arbitrary altitude is deterministic
    within a locked step — repeated calls yield identical results.
    """
    store = EnvironmentStateStore()
    store.initialize(env_data)
    store.lock()

    result_1 = store.get_winds_at_altitude(altitude)
    result_2 = store.get_winds_at_altitude(altitude)

    assert result_1 == result_2


@given(env_data=full_environment_strategy)
def test_consistency_all_domains_stable_within_single_step(
    env_data: dict,
) -> None:
    """**Validates: Requirements 1.2, 1.5**

    Property 1: Within a single locked step, querying all three domains
    multiple times in any order always returns the same values — no domain
    changes mid-step.
    """
    store = EnvironmentStateStore()
    store.initialize(env_data)
    store.lock()

    # First round of queries
    weather_a = store.get_weather("dz")
    aircraft_a = store.get_aircraft()
    wind_alt = env_data["winds_aloft"][0]["altitude_ft"]
    winds_a = store.get_winds_at_altitude(wind_alt)

    # Second round of queries (interleaved order)
    winds_b = store.get_winds_at_altitude(wind_alt)
    weather_b = store.get_weather("dz")
    aircraft_b = store.get_aircraft()

    assert weather_a == weather_b
    assert aircraft_a == aircraft_b
    assert winds_a == winds_b


# =============================================================================
# Property 2: GO/NO-GO Integrity
# If authoritative wind speed < 13 kt, `get_dz_weather()` always returns GO
# for wind criterion, regardless of noise.
# **Validates: Requirements 8.1, 8.2**
# =============================================================================

import asyncio

from hypothesis import settings

from core.environment import set_active_store
from tools.weather import get_dz_weather


# Strategy for wind speeds strictly below the 13 kt threshold
go_wind_speed_strategy = st.integers(min_value=0, max_value=12)

# Strategy for DZ weather with wind below threshold and other criteria well above thresholds
# Visibility well above 3.0 SM minimum, ceiling well above 1500 ft minimum
go_dz_weather_strategy = st.fixed_dictionaries(
    {
        "wind_direction_deg": st.integers(min_value=0, max_value=360),
        "wind_speed_kt": go_wind_speed_strategy,
        "gust_speed_kt": st.one_of(st.none(), st.integers(min_value=0, max_value=30)),
        "visibility_sm": st.floats(min_value=5.0, max_value=50.0),
        "ceiling_ft": st.integers(min_value=3000, max_value=99999),
        "temperature_celsius": st.floats(
            min_value=-40.0, max_value=50.0, allow_nan=False, allow_infinity=False
        ),
        "altimeter_inhg": st.floats(
            min_value=28.5, max_value=31.0, allow_nan=False, allow_infinity=False
        ),
    }
)


@settings(max_examples=200)
@given(dz_weather=go_dz_weather_strategy)
def test_go_no_go_integrity_wind_below_threshold_always_go(
    dz_weather: dict,
) -> None:
    """**Validates: Requirements 8.1, 8.2**

    Property 2: If the authoritative wind speed is below 13 kt (range [0, 12]),
    and visibility and ceiling are well above their thresholds, then
    get_dz_weather() must always return GO for the wind criterion
    (surface_winds_acceptable=True) and the recommendation must contain "GO"
    (not "NO-GO"), regardless of any sensor noise applied.
    """
    # Set up EnvironmentStateStore with DZ weather having wind below threshold
    store = EnvironmentStateStore()
    store.initialize(
        {
            "weather": {"dz": dz_weather},
            "aircraft": {
                "altitude_ft": 0,
                "airspeed_kias": 0,
                "heading_deg": 270,
                "fuel_lbs": 40000,
                "engines_status": "off",
                "configuration": "parked",
            },
        }
    )
    set_active_store(store)

    # Call the actual tool function
    result = asyncio.run(get_dz_weather.ainvoke({}))

    # Validate the result
    assert result["status"] == "success", f"Expected success, got: {result}"
    data = result["data"]

    # Wind criterion must be GO
    assessment = data["airdrop_weather_assessment"]
    assert assessment["surface_winds_acceptable"] is True, (
        f"Wind speed {dz_weather['wind_speed_kt']} kt (below 13 kt threshold) "
        f"should be acceptable, but got surface_winds_acceptable=False. "
        f"Assessment: {assessment}"
    )

    # Overall recommendation must be GO (since visibility and ceiling are also above thresholds)
    assert "NO-GO" not in assessment["recommendation"], (
        f"Wind speed {dz_weather['wind_speed_kt']} kt with visibility "
        f"{dz_weather['visibility_sm']} SM and ceiling {dz_weather['ceiling_ft']} ft "
        f"should yield GO, but got: {assessment['recommendation']}"
    )
    assert assessment["recommendation"] == "GO", (
        f"Expected recommendation 'GO', got: '{assessment['recommendation']}'"
    )
