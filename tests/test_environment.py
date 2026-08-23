"""Unit tests for EnvironmentStateStore."""

import pytest

from core.environment import (
    AircraftState,
    EnvironmentStateStore,
    WeatherState,
    WindsAloftBand,
    get_active_store,
    set_active_store,
)


# --- Test Fixtures ---


def _sample_environment() -> dict:
    """Return a complete environment dict for testing."""
    return {
        "weather": {
            "dz": {
                "wind_direction_deg": 270,
                "wind_speed_kt": 12,
                "gust_speed_kt": 18,
                "visibility_sm": 7.0,
                "ceiling_ft": 3000,
                "temperature_celsius": 22.0,
                "altimeter_inhg": 29.92,
            },
            "enroute": {
                "wind_direction_deg": 280,
                "wind_speed_kt": 15,
                "gust_speed_kt": None,
                "visibility_sm": 10.0,
                "ceiling_ft": 25000,
                "temperature_celsius": -35.0,
                "altimeter_inhg": 29.92,
            },
        },
        "aircraft": {
            "altitude_ft": 24000,
            "airspeed_kias": 290,
            "heading_deg": 180,
            "fuel_lbs": 38000,
            "engines_status": "running",
            "configuration": "clean",
        },
        "winds_aloft": [
            {
                "altitude_ft": 5000,
                "wind_direction_deg": 260,
                "wind_speed_kt": 20,
            },
            {
                "altitude_ft": 10000,
                "wind_direction_deg": 270,
                "wind_speed_kt": 30,
            },
            {
                "altitude_ft": 24000,
                "wind_direction_deg": 280,
                "wind_speed_kt": 45,
                "temperature_celsius": -35.0,
                "turbulence": "light",
            },
        ],
    }


# --- Initialization Tests ---


class TestInitialization:
    def test_store_starts_uninitialized(self):
        store = EnvironmentStateStore()
        assert store.is_initialized is False

    def test_initialize_sets_initialized_flag(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        assert store.is_initialized is True

    def test_initialize_with_empty_environment(self):
        store = EnvironmentStateStore()
        store.initialize({})
        assert store.is_initialized is True


# --- Weather Tests ---


class TestGetWeather:
    def test_returns_failure_before_initialization(self):
        store = EnvironmentStateStore()
        result = store.get_weather("dz")
        assert isinstance(result, dict)
        assert result["status"] == "failure"
        assert "not yet initialized" in result["error_description"]

    def test_returns_weather_state_for_known_location(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        weather = store.get_weather("dz")
        assert isinstance(weather, WeatherState)
        assert weather.wind_direction_deg == 270
        assert weather.wind_speed_kt == 12
        assert weather.gust_speed_kt == 18
        assert weather.visibility_sm == 7.0
        assert weather.ceiling_ft == 3000
        assert weather.temperature_celsius == 22.0
        assert weather.altimeter_inhg == 29.92

    def test_returns_enroute_as_fallback_for_unknown_location(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        weather = store.get_weather("unknown_location")
        assert isinstance(weather, WeatherState)
        assert weather.wind_speed_kt == 15  # enroute value

    def test_returns_failure_for_unknown_location_without_enroute(self):
        store = EnvironmentStateStore()
        env = {"weather": {"dz": _sample_environment()["weather"]["dz"]}}
        store.initialize(env)
        result = store.get_weather("unknown_location")
        assert isinstance(result, dict)
        assert result["status"] == "failure"

    def test_default_location_is_dz(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        weather = store.get_weather()
        assert isinstance(weather, WeatherState)
        assert weather.wind_speed_kt == 12


# --- Aircraft Tests ---


class TestGetAircraft:
    def test_returns_failure_before_initialization(self):
        store = EnvironmentStateStore()
        result = store.get_aircraft()
        assert isinstance(result, dict)
        assert result["status"] == "failure"
        assert "not yet initialized" in result["error_description"]

    def test_returns_failure_when_no_aircraft_loaded(self):
        store = EnvironmentStateStore()
        store.initialize({"weather": _sample_environment()["weather"]})
        result = store.get_aircraft()
        assert isinstance(result, dict)
        assert result["status"] == "failure"
        assert "not been loaded" in result["error_description"]

    def test_returns_aircraft_state(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        aircraft = store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.altitude_ft == 24000
        assert aircraft.airspeed_kias == 290
        assert aircraft.heading_deg == 180
        assert aircraft.fuel_lbs == 38000
        assert aircraft.engines_status == "running"
        assert aircraft.configuration == "clean"
        assert aircraft.flap_deg == 0
        assert aircraft.gear == "up"
        assert aircraft.vertical_speed_fpm == 0


# --- Winds Aloft Tests ---


class TestGetWindsAtAltitude:
    def test_returns_failure_before_initialization(self):
        store = EnvironmentStateStore()
        result = store.get_winds_at_altitude(10000)
        assert isinstance(result, dict)
        assert result["status"] == "failure"

    def test_returns_failure_when_no_winds_loaded(self):
        store = EnvironmentStateStore()
        store.initialize({"weather": _sample_environment()["weather"]})
        result = store.get_winds_at_altitude(10000)
        assert isinstance(result, dict)
        assert result["status"] == "failure"

    def test_exact_altitude_match(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        band = store.get_winds_at_altitude(10000)
        assert isinstance(band, WindsAloftBand)
        assert band.altitude_ft == 10000
        assert band.wind_direction_deg == 270
        assert band.wind_speed_kt == 30

    def test_interpolation_between_bands(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        band = store.get_winds_at_altitude(7500)
        assert isinstance(band, WindsAloftBand)
        assert band.altitude_ft == 7500
        # Midpoint between 5000 (260°, 20kt) and 10000 (270°, 30kt)
        assert band.wind_direction_deg == 265
        assert band.wind_speed_kt == 25

    def test_extrapolation_below_lowest_band(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        band = store.get_winds_at_altitude(1000)
        assert isinstance(band, WindsAloftBand)
        assert band.altitude_ft == 1000
        # Uses lowest band values
        assert band.wind_direction_deg == 260
        assert band.wind_speed_kt == 20

    def test_extrapolation_above_highest_band(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        band = store.get_winds_at_altitude(30000)
        assert isinstance(band, WindsAloftBand)
        assert band.altitude_ft == 30000
        # Uses highest band values
        assert band.wind_direction_deg == 280
        assert band.wind_speed_kt == 45


# --- Lock/Unlock Tests ---


class TestLocking:
    def test_starts_unlocked(self):
        store = EnvironmentStateStore()
        assert store.is_locked is False

    def test_lock_sets_locked(self):
        store = EnvironmentStateStore()
        store.lock()
        assert store.is_locked is True

    def test_unlock_clears_locked(self):
        store = EnvironmentStateStore()
        store.lock()
        store.unlock()
        assert store.is_locked is False

    def test_update_raises_when_locked(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        store.lock()
        with pytest.raises(RuntimeError, match="locked"):
            store.update({"weather": _sample_environment()["weather"]})

    def test_update_succeeds_when_unlocked(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        store.lock()
        store.unlock()
        # Should not raise
        store.update({"aircraft": {"fuel_lbs": 30000}})


# --- Update/Merge Tests ---


class TestUpdate:
    def test_partial_aircraft_update_preserves_omitted_fields(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        store.update({"aircraft": {"fuel_lbs": 30000}})
        aircraft = store.get_aircraft()
        assert isinstance(aircraft, AircraftState)
        assert aircraft.fuel_lbs == 30000
        # Omitted fields preserved
        assert aircraft.altitude_ft == 24000
        assert aircraft.airspeed_kias == 290
        assert aircraft.engines_status == "running"

    def test_weather_update_replaces_location(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        store.update(
            {
                "weather": {
                    "dz": {
                        "wind_direction_deg": 180,
                        "wind_speed_kt": 5,
                        "gust_speed_kt": None,
                        "visibility_sm": 10.0,
                        "ceiling_ft": 5000,
                        "temperature_celsius": 25.0,
                        "altimeter_inhg": 30.01,
                    }
                }
            }
        )
        weather = store.get_weather("dz")
        assert isinstance(weather, WeatherState)
        assert weather.wind_speed_kt == 5
        assert weather.wind_direction_deg == 180

    def test_winds_aloft_update_replaces_all_bands(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        store.update(
            {
                "winds_aloft": [
                    {"altitude_ft": 3000, "wind_direction_deg": 250, "wind_speed_kt": 15}
                ]
            }
        )
        band = store.get_winds_at_altitude(3000)
        assert isinstance(band, WindsAloftBand)
        assert band.wind_speed_kt == 15


# --- Module-Level Accessor Tests ---


class TestModuleLevelAccessors:
    def test_get_active_store_raises_when_none(self):
        # Reset module-level state
        import core.environment as env_module

        env_module._active_store = None
        with pytest.raises(RuntimeError, match="not initialized"):
            get_active_store()

    def test_get_active_store_raises_when_not_initialized(self):
        import core.environment as env_module

        store = EnvironmentStateStore()
        env_module._active_store = store
        with pytest.raises(RuntimeError, match="not initialized"):
            get_active_store()

    def test_set_and_get_active_store(self):
        store = EnvironmentStateStore()
        store.initialize(_sample_environment())
        set_active_store(store)
        assert get_active_store() is store
