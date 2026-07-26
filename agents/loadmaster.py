"""Loadmaster agent for the C-130J airdrop simulation."""

from __future__ import annotations

from pathlib import Path

from langchain_core.language_models import BaseChatModel

from agents.base_agent import BaseAgent
from tools.cargo import get_cargo_status, arm_release, execute_airdrop, get_manifest
from tools.documents import retrieve_sop_section, search_procedures, get_checklist
from tools.aircraft_systems import get_aircraft_status, get_system_readings


class LoadmasterAgent(BaseAgent):
    """Loadmaster agent responsible for cargo management and airdrop operations.

    Loads SOP and manifest knowledge at init and exposes cargo, document,
    and aircraft system tools for mission execution.
    """

    def __init__(
        self,
        llm: BaseChatModel,
        knowledge_dir: Path | None = None,
    ) -> None:
        knowledge_dir = knowledge_dir or Path(__file__).parent.parent / "knowledge"

        sop_path = knowledge_dir / "sop_loadmaster.md"
        manifest_path = knowledge_dir / "cargo_manifest.md"

        missing = [p for p in (sop_path, manifest_path) if not p.exists()]
        if missing:
            missing_names = ", ".join(str(p) for p in missing)
            raise FileNotFoundError(
                f"Required knowledge files not found: {missing_names}"
            )

        system_prompt = sop_path.read_text(encoding="utf-8") + "\n\n" + manifest_path.read_text(encoding="utf-8")

        tools = [
            get_cargo_status,
            arm_release,
            execute_airdrop,
            get_manifest,
            retrieve_sop_section,
            search_procedures,
            get_checklist,
            get_aircraft_status,
            get_system_readings,
        ]

        super().__init__(
            callsign="LOADMASTER",
            role="Loadmaster",
            llm=llm,
            tools=tools,
            system_prompt=system_prompt,
        )
