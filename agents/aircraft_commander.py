"""Aircraft Commander agent — responsible for overall mission authority."""

from __future__ import annotations

from pathlib import Path

from langchain_core.language_models import BaseChatModel

from agents.base_agent import BaseAgent
from tools.aircraft_systems import get_aircraft_status, get_system_readings, set_configuration
from tools.weather import get_weather_at_position, get_dz_weather, get_winds_aloft
from tools.documents import retrieve_sop_section, search_procedures, get_checklist
from tools.flight_model import get_flight_parameters, compute_descent_profile, get_performance_data

_DEFAULT_KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge"

_KNOWLEDGE_FILES = [
    "sop_aircraft_commander.md",
    "emergency_procedures.md",
    "mission_brief.md",
]


class AircraftCommander(BaseAgent):
    """Aircraft Commander agent with full mission authority."""

    def __init__(
        self,
        llm: BaseChatModel,
        knowledge_dir: Path = _DEFAULT_KNOWLEDGE_DIR,
    ) -> None:
        system_prompt = self._load_knowledge(knowledge_dir)

        tools = [
            get_aircraft_status,
            get_system_readings,
            set_configuration,
            get_weather_at_position,
            get_dz_weather,
            get_winds_aloft,
            retrieve_sop_section,
            search_procedures,
            get_checklist,
            get_flight_parameters,
            compute_descent_profile,
            get_performance_data,
        ]

        super().__init__(
            callsign="COMMANDER",
            role="Aircraft Commander",
            llm=llm,
            tools=tools,
            system_prompt=system_prompt,
        )

    @staticmethod
    def _load_knowledge(knowledge_dir: Path) -> str:
        """Read and concatenate knowledge files into a single system prompt."""
        parts: list[str] = []
        for filename in _KNOWLEDGE_FILES:
            filepath = knowledge_dir / filename
            if not filepath.exists():
                raise FileNotFoundError(
                    f"Required knowledge file not found: {filepath}"
                )
            parts.append(filepath.read_text())
        return "\n\n".join(parts)
