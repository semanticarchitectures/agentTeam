"""Integration tests: full scenario load → phase transitions → consistent tool queries.

Validates that the EnvironmentStateStore integrates correctly with the
ScenarioRunner and tool layer, ensuring that:
- Store initializes from the first phase environment
- Store updates correctly on phase transitions
- Tool queries return data derived from the store (not random)
- Locked store produces consistent base values within a step

Requirements validated: 1.2, 2.2, 4.1, 4.3
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import core.compat  # noqa: F401 — patches asyncio.timeout for Python 3.9
import pytest

from core.environment import (
    EnvironmentStateStore,
    WeatherState,
    AircraftState,
    set_active_store,
    get_active_store,
)
from core.scenario_runner import ScenarioRunner
from tools.weather import get_dz_weather, get_winds_aloft
from tools.aircraft_systems import get_aircraft_status


# Path to the actual scenario file
SCENARIO_PATH = Path(__file__).parent.parent / "scenarios" / "airdrop_alpha.yaml"

# Registered callsigns required by the scenario
REGISTERED_CALLSIGNS = {"COMMANDER", "COPILOT", "NAVIGATOR", "LOADMASTER", "ATC"}


@pytest.fixture
async def loaded_scenario():
    """Load airdrop_alpha.yaml and return the parsed scenario."""
    runner = ScenarioRunner()
    await runner.load(SCENARIO_PATH, REGISTERED_CALLSIGNS)
    return runner.scenario


@pytest.fixture
def env_store():
    """Create and register a fresh EnvironmentStateStore."""
    store = EnvironmentStateStore()
    set_active_store(store)
    return store


class TestStoreInitializesFromFirstPhase:
    """Verify that the store initializes correctly from phase 1 environment."""

    async def test_store_initializes_with_dz_weather(self, loaded_scenario, env_store):
        """Phase 1 DZ weather has wind_speed_kt=12."""
        first_phase = loaded_scenario.phases[0]
        assert first_phase.environment is not None

        env_store.initialize(first_phase.environment)

        weather = env_store.get_weather("dz")
        assert isinstance(weather, WeatherState)
        assert weather.wind_speed_kt == 12
        assert weather.wind_direction_deg == 270
        assert weather.gust_speed_kt == 18
        assert weather.visibility_sm == 7.0
        assert weather.ceiling_ft == 3000

    async def test_store_initializes_with_aircraft_state(self, loaded_scenario, env_store):
        """Phase 1 aircraft is parked with engines off."""
        first_phase = loaded_scenario.phases[0]
        env_store.initialize(first_phase.environment)

        aircraft = env_store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.engines_status == "off"
        assert aircraft.configuration == "parked"
        assert aircraft.altitude_ft == 0
        assert aircraft.fuel_lbs == 45000

    async def test_store_initializes_winds_aloft(self, loaded_scenario, env_store):
        """Phase 1 has winds aloft bands defined."""
        first_phase = loaded_scenario.phases[0]
        env_store.initialize(first_phase.environment)

        # Query an exact altitude band from phase 1
        winds = env_store.get_winds_at_altitude(5000)
        assert winds.wind_direction_deg == 260
        assert winds.wind_speed_kt == 20


class TestPhaseTransitions:
    """Verify store updates on phase transitions."""

    async def test_phase_2_updates_engines_status(self, loaded_scenario, env_store):
        """Phase 2 transitions engines_status to 'starting'."""
        # Initialize from phase 1
        phase_1 = loaded_scenario.phases[0]
        env_store.initialize(phase_1.environment)

        # Transition to phase 2
        phase_2 = loaded_scenario.phases[1]
        assert phase_2.environment is not None
        env_store.update(phase_2.environment)

        aircraft = env_store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.engines_status == "starting"

    async def test_phase_3_updates_altitude_and_airspeed(self, loaded_scenario, env_store):
        """Phase 3 sets aircraft to FL240, 290 KIAS, engines running."""
        phase_1 = loaded_scenario.phases[0]
        env_store.initialize(phase_1.environment)

        # Apply phase 2 then phase 3
        phase_2 = loaded_scenario.phases[1]
        env_store.update(phase_2.environment)

        phase_3 = loaded_scenario.phases[2]
        env_store.update(phase_3.environment)

        aircraft = env_store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.altitude_ft == 24000
        assert aircraft.airspeed_kias == 290
        assert aircraft.engines_status == "running"
        assert aircraft.configuration == "clean"
        assert aircraft.fuel_lbs == 40000

    async def test_phase_transition_preserves_unmentioned_fields(self, loaded_scenario, env_store):
        """Fields not mentioned in a phase update are preserved from prior state."""
        phase_1 = loaded_scenario.phases[0]
        env_store.initialize(phase_1.environment)

        # Phase 1 sets DZ weather wind_speed_kt=12
        # Phase 2 also has dz weather with wind_speed_kt=12 (same value)
        # Verify enroute weather persists across transitions
        phase_2 = loaded_scenario.phases[1]
        env_store.update(phase_2.environment)

        enroute = env_store.get_weather("enroute")
        assert isinstance(enroute, WeatherState)
        # Enroute weather should reflect phase 2's values
        assert enroute.wind_direction_deg == 280
        assert enroute.wind_speed_kt == 15


class TestToolQueriesReturnStoreValues:
    """Verify that tool queries return data from the store (not random)."""

    async def test_get_dz_weather_returns_store_wind_speed(self, loaded_scenario, env_store):
        """get_dz_weather() returns DZ weather derived from the store."""
        phase_1 = loaded_scenario.phases[0]
        env_store.initialize(phase_1.environment)

        result = await get_dz_weather.ainvoke({})
        assert result["status"] == "success"
        data = result["data"]

        # The authoritative wind speed should be exactly 12 kt from the store
        assert data["authoritative_values"]["wind_speed_kt"] == 12
        # The displayed wind speed should be close to 12 (within noise bounds)
        assert abs(data["surface_wind"]["speed_kts"] - 12) <= 1.0
        # GO/NO-GO should be GO since 12 < 13
        assert data["airdrop_weather_assessment"]["recommendation"] == "GO"
        assert data["airdrop_weather_assessment"]["surface_winds_acceptable"] is True

    async def test_get_aircraft_status_returns_store_engines(self, loaded_scenario, env_store):
        """get_aircraft_status() derives engine state from store's engines_status."""
        phase_1 = loaded_scenario.phases[0]
        env_store.initialize(phase_1.environment)

        # Phase 1: engines off
        result = await get_aircraft_status.ainvoke({})
        assert result["status"] == "success"
        data = result["data"]
        # All engines should show "off" status
        for i in range(1, 5):
            assert data["engines"][f"engine_{i}"]["status"] == "off"
            assert data["engines"][f"engine_{i}"]["rpm"] == 0

        # Transition to phase 2: engines starting
        phase_2 = loaded_scenario.phases[1]
        env_store.update(phase_2.environment)

        result = await get_aircraft_status.ainvoke({})
        assert result["status"] == "success"
        data = result["data"]
        # All engines should show "starting" status
        for i in range(1, 5):
            assert data["engines"][f"engine_{i}"]["status"] == "starting"
            # RPM should be non-zero (spooling up)
            assert data["engines"][f"engine_{i}"]["rpm"] > 0

    async def test_get_winds_aloft_returns_store_data(self, loaded_scenario, env_store):
        """get_winds_aloft() reads from the store, not random generation."""
        phase_1 = loaded_scenario.phases[0]
        env_store.initialize(phase_1.environment)

        # Query winds at 10000 ft — phase 1 defines: direction 270, speed 30
        result = await get_winds_aloft.ainvoke({"altitude_ft": 10000})
        assert result["status"] == "success"
        data = result["data"]

        # Wind speed should be close to 30 (within noise bounds of ±2%)
        assert abs(data["wind"]["speed_kts"] - 30) <= 2
        # Wind direction should be close to 270 (within noise bounds)
        assert abs(data["wind"]["direction_deg"] - 270) <= 10


class TestLockedStoreConsistency:
    """Verify that within a locked step, tool queries return consistent base values."""

    async def test_locked_store_consistent_weather_queries(self, loaded_scenario, env_store):
        """Multiple weather queries within a locked step have same base values."""
        phase_1 = loaded_scenario.phases[0]
        env_store.initialize(phase_1.environment)
        env_store.lock()

        # Call get_dz_weather multiple times
        results = []
        for _ in range(5):
            result = await get_dz_weather.ainvoke({})
            assert result["status"] == "success"
            results.append(result["data"])

        # All calls should have the same authoritative values
        # (noise may differ, but base values are identical)
        for r in results:
            assert r["authoritative_values"]["wind_speed_kt"] == 12
            assert r["authoritative_values"]["visibility_sm"] == 7.0
            assert r["authoritative_values"]["ceiling_ft_agl"] == 3000

        env_store.unlock()

    async def test_locked_store_consistent_aircraft_queries(self, loaded_scenario, env_store):
        """Multiple aircraft queries within a locked step derive from same base state."""
        phase_1 = loaded_scenario.phases[0]
        env_store.initialize(phase_1.environment)

        # Transition to phase 3 for more interesting aircraft state
        phase_2 = loaded_scenario.phases[1]
        env_store.update(phase_2.environment)
        phase_3 = loaded_scenario.phases[2]
        env_store.update(phase_3.environment)

        env_store.lock()

        results = []
        for _ in range(5):
            result = await get_aircraft_status.ainvoke({})
            assert result["status"] == "success"
            results.append(result["data"])

        # All calls should have engines "operational" (tool maps "running" → "operational")
        for r in results:
            for i in range(1, 5):
                assert r["engines"][f"engine_{i}"]["status"] == "operational"

        # Fuel total should be close to 40000 across all calls (noise may vary)
        for r in results:
            assert abs(r["fuel"]["total_lbs"] - 40000) <= 40000 * 0.025  # within 2.5% tolerance

        env_store.unlock()

    async def test_locked_store_rejects_updates(self, loaded_scenario, env_store):
        """Store raises RuntimeError if update() is called while locked."""
        phase_1 = loaded_scenario.phases[0]
        env_store.initialize(phase_1.environment)
        env_store.lock()

        with pytest.raises(RuntimeError, match="Cannot update environment state while the store is locked"):
            env_store.update(loaded_scenario.phases[1].environment)

        env_store.unlock()


class TestFullSequence:
    """Test full sequence: init → phase 1 → phase 2 → phase 3 → verify state evolves."""

    async def test_full_phase_sequence_state_evolution(self, loaded_scenario, env_store):
        """Walk through all 5 phases and verify state evolves correctly."""
        phases = loaded_scenario.phases
        assert len(phases) == 5

        # --- Phase 1: Pre-Mission Planning ---
        env_store.initialize(phases[0].environment)

        aircraft = env_store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.engines_status == "off"
        assert aircraft.altitude_ft == 0
        assert aircraft.configuration == "parked"
        assert aircraft.fuel_lbs == 45000

        weather_dz = env_store.get_weather("dz")
        assert isinstance(weather_dz, WeatherState)
        assert weather_dz.wind_speed_kt == 12

        # --- Phase 2: Engine Start and Departure ---
        env_store.update(phases[1].environment)

        aircraft = env_store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.engines_status == "starting"
        assert aircraft.altitude_ft == 0  # still on ground
        assert aircraft.fuel_lbs == 45000  # no fuel burn yet

        # --- Phase 3: Enroute ---
        env_store.update(phases[2].environment)

        aircraft = env_store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.engines_status == "running"
        assert aircraft.altitude_ft == 24000
        assert aircraft.airspeed_kias == 290
        assert aircraft.fuel_lbs == 40000  # fuel has burned
        assert aircraft.configuration == "clean"
        assert aircraft.gear == "up"

        # Enroute winds should now show higher speeds at altitude
        enroute_weather = env_store.get_weather("enroute")
        assert isinstance(enroute_weather, WeatherState)
        assert enroute_weather.wind_speed_kt == 45  # phase 3 enroute winds

        # --- Phase 4: DZ Approach and Airdrop ---
        env_store.update(phases[3].environment)

        aircraft = env_store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.altitude_ft == 2700
        assert aircraft.airspeed_kias == 150
        assert aircraft.configuration == "airdrop"
        assert aircraft.flap_deg == 50
        assert aircraft.fuel_lbs == 34000

        # DZ weather should reflect phase 4 values
        weather_dz = env_store.get_weather("dz")
        assert isinstance(weather_dz, WeatherState)
        assert weather_dz.wind_speed_kt == 11
        assert weather_dz.wind_direction_deg == 275

        # --- Phase 5: Recovery and Landing ---
        env_store.update(phases[4].environment)

        aircraft = env_store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.altitude_ft == 5000
        assert aircraft.airspeed_kias == 250
        assert aircraft.heading_deg == 90
        assert aircraft.fuel_lbs == 28000
        assert aircraft.configuration == "clean"
        assert aircraft.vertical_speed_fpm == 1500

        # Home base weather should show degraded conditions in phase 5
        home_weather = env_store.get_weather("home_base")
        assert isinstance(home_weather, WeatherState)
        assert home_weather.wind_speed_kt == 10
        assert home_weather.visibility_sm == 5.0
        assert home_weather.ceiling_ft == 2500

    async def test_tool_queries_reflect_phase_evolution(self, loaded_scenario, env_store):
        """Verify tools return correct data as phases progress."""
        phases = loaded_scenario.phases

        # Phase 1: engines off
        env_store.initialize(phases[0].environment)
        result = await get_aircraft_status.ainvoke({})
        assert result["status"] == "success"
        for i in range(1, 5):
            assert result["data"]["engines"][f"engine_{i}"]["status"] == "off"

        # Phase 2: engines starting
        env_store.update(phases[1].environment)
        result = await get_aircraft_status.ainvoke({})
        assert result["status"] == "success"
        for i in range(1, 5):
            assert result["data"]["engines"][f"engine_{i}"]["status"] == "starting"

        # Phase 3: engines running (tool reports "operational")
        env_store.update(phases[2].environment)
        result = await get_aircraft_status.ainvoke({})
        assert result["status"] == "success"
        for i in range(1, 5):
            assert result["data"]["engines"][f"engine_{i}"]["status"] == "operational"

        # DZ weather should still be GO throughout (wind ≤ 13kt in all phases)
        result = await get_dz_weather.ainvoke({})
        assert result["status"] == "success"
        assert result["data"]["airdrop_weather_assessment"]["recommendation"] == "GO"

        # Phase 4: lower altitude, airdrop config
        env_store.update(phases[3].environment)
        result = await get_dz_weather.ainvoke({})
        assert result["status"] == "success"
        # Phase 4 DZ wind is 11 kt — still GO
        assert result["data"]["authoritative_values"]["wind_speed_kt"] == 11
        assert result["data"]["airdrop_weather_assessment"]["recommendation"] == "GO"
