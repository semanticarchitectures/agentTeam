"""Navigator agent — responsible for route planning, position tracking, and
timing computations during airdrop missions."""

from __future__ import annotations

from pathlib import Path

from langchain_core.language_models import BaseChatModel

from agents.base_agent import BaseAgent
from tools.navigation import compute_carp, get_position, get_route, compute_heading
from tools.weather import get_weather_at_position, get_dz_weather, get_winds_aloft
from tools.documents import retrieve_sop_section, search_procedures, get_checklist
from tools.flight_model import (
    get_flight_parameters,
    compute_descent_profile,
    get_performance_data,
)

_DEFAULT_KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge"

_KNOWLEDGE_FILES = [
    "sop_navigator.md",
    "mission_brief.md",
]


class Navigator(BaseAgent):
    """Navigator crew member agent.

    Computes CARP, manages route/timing, monitors winds aloft, and provides
    descent profiles for airdrop operations.
    """

    def __init__(
        self,
        llm: BaseChatModel,
        knowledge_dir: Path = _DEFAULT_KNOWLEDGE_DIR,
    ) -> None:
        system_prompt = self._load_knowledge(knowledge_dir)

        tools = [
            compute_carp,
            get_position,
            get_route,
            compute_heading,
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
            callsign="NAVIGATOR",
            role="Navigator",
            llm=llm,
            tools=tools,
            system_prompt=system_prompt,
        )

    @staticmethod
    def _load_knowledge(knowledge_dir: Path) -> str:
        """Read and concatenate knowledge files into a single system prompt."""
        sections: list[str] = []
        for filename in _KNOWLEDGE_FILES:
            filepath = knowledge_dir / filename
            if not filepath.exists():
                raise FileNotFoundError(
                    f"Required knowledge file not found: {filepath}"
                )
            sections.append(filepath.read_text())
        return "\n\n".join(sections)
