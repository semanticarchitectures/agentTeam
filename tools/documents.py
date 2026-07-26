"""Document retrieval tools for the C-130J airdrop simulation.

Provides access to SOP documents, procedures, and checklists stored
as markdown files in the knowledge/ directory.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from langchain_core.tools import tool

from core.models import ToolResult

# Resolve the knowledge directory relative to this module
KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge"


def _read_markdown_file(filename: str) -> str:
    """Read a markdown file from the knowledge directory.

    Args:
        filename: Name of the file (with or without .md extension).

    Returns:
        The file content as a string.

    Raises:
        FileNotFoundError: If the file does not exist.
    """
    if not filename.endswith(".md"):
        filename = f"{filename}.md"
    filepath = KNOWLEDGE_DIR / filename
    if not filepath.exists():
        raise FileNotFoundError(f"Document not found: {filename}")
    return filepath.read_text(encoding="utf-8")


def _extract_section(content: str, section_name: str) -> str | None:
    """Extract a named section from markdown content.

    Finds the section by matching heading text (any level: #, ##, ###, etc.)
    and returns all content until the next heading of equal or higher level.

    Args:
        content: Full markdown content.
        section_name: The heading text to search for (case-insensitive).

    Returns:
        The section content including the heading, or None if not found.
    """
    lines = content.split("\n")
    section_start: int | None = None
    section_level: int = 0

    for i, line in enumerate(lines):
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading_match:
            level = len(heading_match.group(1))
            heading_text = heading_match.group(2).strip()

            if section_start is None:
                # Looking for the target section
                if heading_text.lower() == section_name.lower():
                    section_start = i
                    section_level = level
            else:
                # Found section already; stop at next heading of same or higher level
                if level <= section_level:
                    return "\n".join(lines[section_start:i]).strip()

    # If section was found but runs to end of file
    if section_start is not None:
        return "\n".join(lines[section_start:]).strip()

    return None


def _search_content(content: str, query: str, filename: str) -> list[dict]:
    """Search markdown content for sections matching a query.

    Splits content into sections by headings and returns sections
    whose heading or body contains the query string (case-insensitive).

    Args:
        content: Full markdown content.
        query: Search string (case-insensitive).
        filename: Source filename for attribution.

    Returns:
        List of dicts with 'source', 'heading', and 'content' keys.
    """
    results: list[dict] = []
    lines = content.split("\n")
    query_lower = query.lower()

    sections: list[tuple[str, int, int]] = []  # (heading_text, start_line, level)
    for i, line in enumerate(lines):
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading_match:
            sections.append((heading_match.group(2).strip(), i, len(heading_match.group(1))))

    for idx, (heading, start, level) in enumerate(sections):
        # Determine section end
        end = len(lines)
        for next_heading, next_start, next_level in sections[idx + 1:]:
            if next_level <= level:
                end = next_start
                break

        section_text = "\n".join(lines[start:end]).strip()

        # Check if query matches heading or content
        if query_lower in section_text.lower():
            results.append({
                "source": filename,
                "heading": heading,
                "content": section_text,
            })

    return results


@tool
async def retrieve_sop_section(document_name: str, section_name: str) -> ToolResult:
    """Retrieve a specific section from an SOP or knowledge document.

    Reads from the knowledge/ directory and extracts the named section
    from the specified markdown file.

    Args:
        document_name: Name of the document file (e.g., 'sop_aircraft_commander',
            'emergency_procedures', 'checklists'). The .md extension is optional.
        section_name: The heading text of the section to retrieve
            (e.g., 'Emergency Procedures', 'Decision Authority').
    """
    try:
        async with asyncio.timeout(30):
            content = _read_markdown_file(document_name)
            section = _extract_section(content, section_name)

            if section is None:
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Section '{section_name}' not found in document '{document_name}'. "
                        "Check the section heading name and try again."
                    ),
                )

            return ToolResult(
                status="success",
                data={
                    "document": document_name,
                    "section": section_name,
                    "content": section,
                },
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description=(
                f"Document retrieval for '{document_name}' section '{section_name}' "
                "timed out after 30 seconds"
            ),
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve section: {e}",
        )


@tool
async def search_procedures(query: str) -> ToolResult:
    """Search across all knowledge documents for content matching a query.

    Scans all markdown files in the knowledge/ directory and returns
    sections whose headings or body text contain the query string.

    Args:
        query: The search term to look for across all documents (case-insensitive).
    """
    try:
        async with asyncio.timeout(30):
            if not query or not query.strip():
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description="Search query cannot be empty.",
                )

            if not KNOWLEDGE_DIR.exists():
                return ToolResult(
                    status="failure",
                    data=None,
                    error_description="Knowledge directory not found.",
                )

            all_results: list[dict] = []
            md_files = sorted(KNOWLEDGE_DIR.glob("*.md"))

            for filepath in md_files:
                content = filepath.read_text(encoding="utf-8")
                matches = _search_content(content, query, filepath.name)
                all_results.extend(matches)

            if not all_results:
                return ToolResult(
                    status="success",
                    data={"query": query, "results": [], "total_matches": 0},
                    error_description=None,
                )

            return ToolResult(
                status="success",
                data={
                    "query": query,
                    "results": all_results,
                    "total_matches": len(all_results),
                },
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description=f"Procedure search for '{query}' timed out after 30 seconds",
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to search procedures: {e}",
        )


@tool
async def get_checklist(checklist_name: str) -> ToolResult:
    """Retrieve a specific checklist from the checklists document.

    Looks up the named checklist in knowledge/checklists.md and returns
    its full content including all items and actions.

    Args:
        checklist_name: Name of the checklist to retrieve (e.g., 'Before Takeoff Checklist',
            'Airdrop Checklist', 'Engine Start Checklist'). Case-insensitive.
    """
    try:
        async with asyncio.timeout(30):
            content = _read_markdown_file("checklists")
            section = _extract_section(content, checklist_name)

            if section is None:
                # Provide a list of available checklists to help the user
                available = []
                for line in content.split("\n"):
                    heading_match = re.match(r"^##\s+(.+)$", line)
                    if heading_match:
                        available.append(heading_match.group(1).strip())

                return ToolResult(
                    status="failure",
                    data=None,
                    error_description=(
                        f"Checklist '{checklist_name}' not found. "
                        f"Available checklists: {', '.join(available)}"
                    ),
                )

            return ToolResult(
                status="success",
                data={
                    "checklist_name": checklist_name,
                    "content": section,
                },
                error_description=None,
            )
    except (asyncio.TimeoutError, TimeoutError):
        return ToolResult(
            status="timeout",
            data=None,
            error_description=(
                f"Checklist retrieval for '{checklist_name}' timed out after 30 seconds"
            ),
        )
    except Exception as e:
        return ToolResult(
            status="failure",
            data=None,
            error_description=f"Failed to retrieve checklist: {e}",
        )
