"""Copilot agent for the C-130J airdrop simulation."""

from __future__ import annotations

from pathlib import Path

from langchain_core.language_models import BaseChatModel

from agents.base_agent import BaseAgent
from tools.aircraft_systems import get_aircraft_status, get_system_readings, set_configuration
from tools.documents import retrieve_sop_section, search_procedures, get_checklist


class CopilotAgent(BaseAgent):
    """Copilot agent responsible for systems monitoring, checklists, and
    supporting the Aircraft Commander during all phases of flight."""

    def __init__(
        self,
        llm: BaseChatModel,
        knowledge_dir: Path = Path(__file__).parent.parent / "knowledge",
    ) -> None:
        sop_path = knowledge_dir / "sop_copilot.md"
        checklists_path = knowledge_dir / "checklists.md"

        missing = [p for p in (sop_path, checklists_path) if not p.exists()]
        if missing:
            raise FileNotFoundError(
                f"Required knowledge files not found: {[str(p) for p in missing]}"
            )

        system_prompt = sop_path.read_text(encoding="utf-8") + "\n\n" + checklists_path.read_text(encoding="utf-8")

        super().__init__(
            callsign="COPILOT",
            role="Copilot",
            llm=llm,
            tools=[
                get_aircraft_status,
                get_system_readings,
                set_configuration,
                retrieve_sop_section,
                search_procedures,
                get_checklist,
            ],
            system_prompt=system_prompt,
        )
