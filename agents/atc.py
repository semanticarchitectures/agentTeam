"""ATC (Air Traffic Control) agent — manages airspace clearances and traffic advisories."""

from __future__ import annotations

from pathlib import Path

from langchain_core.language_models import BaseChatModel

from agents.base_agent import BaseAgent
from tools.atc_services import request_clearance, get_traffic_advisory, report_position
from tools.documents import retrieve_sop_section, search_procedures, get_checklist
from tools.weather import get_weather_at_position, get_dz_weather, get_winds_aloft

_DEFAULT_KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge"

_KNOWLEDGE_FILES = [
    "sop_atc.md",
    "atc_phraseology.md",
]


class ATC(BaseAgent):
    """Air Traffic Control agent responsible for clearances, traffic advisories,
    and position reporting."""

    def __init__(
        self,
        llm: BaseChatModel,
        knowledge_dir: Path = _DEFAULT_KNOWLEDGE_DIR,
    ) -> None:
        system_prompt = self._load_knowledge(knowledge_dir)

        tools = [
            request_clearance,
            get_traffic_advisory,
            report_position,
            retrieve_sop_section,
            search_procedures,
            get_checklist,
            get_weather_at_position,
            get_dz_weather,
            get_winds_aloft,
        ]

        super().__init__(
            callsign="ATC",
            role="ATC",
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
