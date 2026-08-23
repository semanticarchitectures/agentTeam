"""Centralized environment state store for the simulation.

Provides the single authoritative source of truth for all environmental state
(weather, aircraft systems, winds aloft). All tools read from this store
rather than generating random values.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class WeatherState:
    """Authoritative weather conditions for a location."""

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
    """Authoritative aircraft systems and flight parameters."""

    altitude_ft: int
    airspeed_kias: int
    heading_deg: int
    fuel_lbs: int
    engines_status: str  # "off", "starting", "running"
    configuration: str  # "parked", "taxi", "clean", "airdrop", "approach", "landing"
    flap_deg: int = 0
    gear: str = "up"
    vertical_speed_fpm: int = 0


@dataclass
class WindsAloftBand:
    """Wind conditions at a specific altitude band."""

    altitude_ft: int
    wind_direction_deg: int
    wind_speed_kt: int
    temperature_celsius: float | None = None
    turbulence: str = "none"


class EnvironmentStateStore:
    """Central state container for the simulation environment.

    Created once per simulation run. Holds authoritative values for weather,
    aircraft state, and winds aloft. Supports locking during simulation steps
    to ensure consistency across all tool queries within a step.
    """

    def __init__(self) -> None:
        self._weather: dict[str, WeatherState] = {}
        self._aircraft: AircraftState | None = None
        self._winds_aloft: list[WindsAloftBand] = []
        self._initialized: bool = False
        self._locked: bool = False
        self._noise_percent: float = 2.0  # default ±2%

    @property
    def is_initialized(self) -> bool:
        """Whether the store has been initialized with environment data."""
        return self._initialized

    @property
    def noise_percent(self) -> float:
        """Current noise percentage bound."""
        return self._noise_percent

    def initialize(self, environment: dict) -> None:
        """Load initial state from first phase environment section.

        Args:
            environment: Dict with optional keys 'weather', 'aircraft', 'winds_aloft'.
                - weather: dict mapping location names to weather field dicts
                - aircraft: dict of aircraft state fields
                - winds_aloft: list of wind band dicts

        Raises:
            ValueError: If environment dict is missing required data.
        """
        self._load_weather(environment.get("weather", {}))
        self._load_aircraft(environment.get("aircraft"))
        self._load_winds_aloft(environment.get("winds_aloft", []))
        self._initialized = True

    def update(self, environment: dict) -> None:
        """Merge new phase environment into current state (partial update).

        Only updates fields present in the new environment dict. Omitted fields
        retain their current values.

        Args:
            environment: Dict with optional keys 'weather', 'aircraft', 'winds_aloft'.

        Raises:
            RuntimeError: If called while the store is locked (during a simulation step).
        """
        if self._locked:
            raise RuntimeError(
                "Cannot update environment state while the store is locked. "
                "Updates are only allowed between simulation steps."
            )

        if "weather" in environment:
            self._load_weather(environment["weather"])
        if "aircraft" in environment:
            self._merge_aircraft(environment["aircraft"])
        if "winds_aloft" in environment:
            self._load_winds_aloft(environment["winds_aloft"])

    def get_weather(self, location: str = "dz") -> WeatherState | dict:
        """Return authoritative weather for a location.

        Args:
            location: Location key (e.g. 'dz', 'enroute', 'home_base').

        Returns:
            WeatherState if available, or a dict with status 'failure' if
            the store is not initialized or the location is not found.
        """
        if not self._initialized:
            return {
                "status": "failure",
                "error_description": "Environment state not yet initialized. "
                "Weather data is not available.",
            }

        if location in self._weather:
            return self._weather[location]

        # Fall back to "enroute" if the requested location is unknown
        if "enroute" in self._weather:
            return self._weather["enroute"]

        return {
            "status": "failure",
            "error_description": f"Weather data not available for location '{location}' "
            "and no fallback location found.",
        }

    def get_aircraft(self) -> AircraftState | dict:
        """Return authoritative aircraft state.

        Returns:
            AircraftState if available, or a dict with status 'failure' if
            the store is not initialized or aircraft state has not been loaded.
        """
        if not self._initialized:
            return {
                "status": "failure",
                "error_description": "Environment state not yet initialized. "
                "Aircraft data is not available.",
            }

        if self._aircraft is None:
            return {
                "status": "failure",
                "error_description": "Aircraft state has not been loaded into "
                "the environment store.",
            }

        return self._aircraft

    def get_winds_at_altitude(self, altitude_ft: int) -> WindsAloftBand | dict:
        """Interpolate winds for the requested altitude from stored bands.

        If the exact altitude matches a stored band, returns that band directly.
        Otherwise, linearly interpolates between the two nearest bands.
        If the altitude is outside the range of stored bands, extrapolates
        from the nearest band.

        Args:
            altitude_ft: The altitude in feet to query winds for.

        Returns:
            WindsAloftBand with interpolated values, or a dict with status
            'failure' if the store is not initialized or no bands are stored.
        """
        if not self._initialized:
            return {
                "status": "failure",
                "error_description": "Environment state not yet initialized. "
                "Winds aloft data is not available.",
            }

        if not self._winds_aloft:
            return {
                "status": "failure",
                "error_description": "No winds aloft data has been loaded into "
                "the environment store.",
            }

        # Sort bands by altitude for interpolation
        sorted_bands = sorted(self._winds_aloft, key=lambda b: b.altitude_ft)

        # Exact match
        for band in sorted_bands:
            if band.altitude_ft == altitude_ft:
                return band

        # Below lowest band - extrapolate from lowest
        if altitude_ft < sorted_bands[0].altitude_ft:
            return WindsAloftBand(
                altitude_ft=altitude_ft,
                wind_direction_deg=sorted_bands[0].wind_direction_deg,
                wind_speed_kt=sorted_bands[0].wind_speed_kt,
                temperature_celsius=sorted_bands[0].temperature_celsius,
                turbulence=sorted_bands[0].turbulence,
            )

        # Above highest band - extrapolate from highest
        if altitude_ft > sorted_bands[-1].altitude_ft:
            return WindsAloftBand(
                altitude_ft=altitude_ft,
                wind_direction_deg=sorted_bands[-1].wind_direction_deg,
                wind_speed_kt=sorted_bands[-1].wind_speed_kt,
                temperature_celsius=sorted_bands[-1].temperature_celsius,
                turbulence=sorted_bands[-1].turbulence,
            )

        # Interpolate between two nearest bands
        lower_band = sorted_bands[0]
        upper_band = sorted_bands[-1]
        for i in range(len(sorted_bands) - 1):
            if sorted_bands[i].altitude_ft <= altitude_ft <= sorted_bands[i + 1].altitude_ft:
                lower_band = sorted_bands[i]
                upper_band = sorted_bands[i + 1]
                break

        # Linear interpolation factor
        alt_range = upper_band.altitude_ft - lower_band.altitude_ft
        if alt_range == 0:
            factor = 0.0
        else:
            factor = (altitude_ft - lower_band.altitude_ft) / alt_range

        interp_direction = int(
            lower_band.wind_direction_deg
            + factor * (upper_band.wind_direction_deg - lower_band.wind_direction_deg)
        )
        interp_speed = int(
            lower_band.wind_speed_kt
            + factor * (upper_band.wind_speed_kt - lower_band.wind_speed_kt)
        )

        # Interpolate temperature if both bands have it
        interp_temp: float | None = None
        if lower_band.temperature_celsius is not None and upper_band.temperature_celsius is not None:
            interp_temp = (
                lower_band.temperature_celsius
                + factor * (upper_band.temperature_celsius - lower_band.temperature_celsius)
            )

        # Use more severe turbulence of the two bands
        turbulence_severity = {"none": 0, "light": 1, "moderate": 2, "severe": 3}
        lower_sev = turbulence_severity.get(lower_band.turbulence, 0)
        upper_sev = turbulence_severity.get(upper_band.turbulence, 0)
        interp_turbulence = (
            upper_band.turbulence if upper_sev > lower_sev else lower_band.turbulence
        )

        return WindsAloftBand(
            altitude_ft=altitude_ft,
            wind_direction_deg=interp_direction,
            wind_speed_kt=interp_speed,
            temperature_celsius=interp_temp,
            turbulence=interp_turbulence,
        )

    def lock(self) -> None:
        """Lock state for the duration of a simulation step.

        While locked, calls to update() will raise RuntimeError.
        """
        self._locked = True

    def unlock(self) -> None:
        """Unlock state to allow updates between steps."""
        self._locked = False

    @property
    def is_locked(self) -> bool:
        """Whether the store is currently locked."""
        return self._locked

    # --- Private helpers ---

    def _load_weather(self, weather_dict: dict) -> None:
        """Parse weather dict into WeatherState objects keyed by location."""
        for location, fields in weather_dict.items():
            self._weather[location] = WeatherState(
                wind_direction_deg=fields["wind_direction_deg"],
                wind_speed_kt=fields["wind_speed_kt"],
                gust_speed_kt=fields.get("gust_speed_kt"),
                visibility_sm=fields["visibility_sm"],
                ceiling_ft=fields["ceiling_ft"],
                temperature_celsius=fields["temperature_celsius"],
                altimeter_inhg=fields["altimeter_inhg"],
                precipitation=fields.get("precipitation", "none"),
                hazards=fields.get("hazards", []),
            )

    def _load_aircraft(self, aircraft_dict: dict | None) -> None:
        """Parse aircraft dict into AircraftState."""
        if aircraft_dict is None:
            return
        self._aircraft = AircraftState(
            altitude_ft=aircraft_dict["altitude_ft"],
            airspeed_kias=aircraft_dict["airspeed_kias"],
            heading_deg=aircraft_dict["heading_deg"],
            fuel_lbs=aircraft_dict["fuel_lbs"],
            engines_status=aircraft_dict["engines_status"],
            configuration=aircraft_dict["configuration"],
            flap_deg=aircraft_dict.get("flap_deg", 0),
            gear=aircraft_dict.get("gear", "up"),
            vertical_speed_fpm=aircraft_dict.get("vertical_speed_fpm", 0),
        )

    def _merge_aircraft(self, aircraft_dict: dict) -> None:
        """Merge partial aircraft updates into existing state.

        Only updates fields present in aircraft_dict. Preserves current
        values for omitted fields.
        """
        if self._aircraft is None:
            # No existing state - load fresh
            self._load_aircraft(aircraft_dict)
            return

        # Update only provided fields
        if "altitude_ft" in aircraft_dict:
            self._aircraft.altitude_ft = aircraft_dict["altitude_ft"]
        if "airspeed_kias" in aircraft_dict:
            self._aircraft.airspeed_kias = aircraft_dict["airspeed_kias"]
        if "heading_deg" in aircraft_dict:
            self._aircraft.heading_deg = aircraft_dict["heading_deg"]
        if "fuel_lbs" in aircraft_dict:
            self._aircraft.fuel_lbs = aircraft_dict["fuel_lbs"]
        if "engines_status" in aircraft_dict:
            self._aircraft.engines_status = aircraft_dict["engines_status"]
        if "configuration" in aircraft_dict:
            self._aircraft.configuration = aircraft_dict["configuration"]
        if "flap_deg" in aircraft_dict:
            self._aircraft.flap_deg = aircraft_dict["flap_deg"]
        if "gear" in aircraft_dict:
            self._aircraft.gear = aircraft_dict["gear"]
        if "vertical_speed_fpm" in aircraft_dict:
            self._aircraft.vertical_speed_fpm = aircraft_dict["vertical_speed_fpm"]

    def _load_winds_aloft(self, winds_list: list) -> None:
        """Parse winds aloft list into WindsAloftBand objects."""
        self._winds_aloft = [
            WindsAloftBand(
                altitude_ft=band["altitude_ft"],
                wind_direction_deg=band["wind_direction_deg"],
                wind_speed_kt=band["wind_speed_kt"],
                temperature_celsius=band.get("temperature_celsius"),
                turbulence=band.get("turbulence", "none"),
            )
            for band in winds_list
        ]


# --- Module-level dependency injection ---

_active_store: EnvironmentStateStore | None = None


def set_active_store(store: EnvironmentStateStore) -> None:
    """Set the active environment state store for tool access.

    Called by the orchestrator during initialization.
    """
    global _active_store
    _active_store = store


def get_active_store() -> EnvironmentStateStore:
    """Get the active environment state store.

    Used by tool functions to access the authoritative environment state.

    Returns:
        The active EnvironmentStateStore.

    Raises:
        RuntimeError: If no store has been set or the store is not initialized.
    """
    if _active_store is None or not _active_store.is_initialized:
        raise RuntimeError("Environment state not initialized")
    return _active_store
